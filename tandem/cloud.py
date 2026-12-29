"""Optional cloud model: DeepSeek, or another service with the same kind of API (openview key --api-url).
Used only when the user asks for it; the default stays on this machine.

What leaves the computer with every step: the task, the text and picture of the window in front (other
windows greyed out, password fields and blacked-out apps painted over), and the names of the files in
the folders OpenView may use. Speech stays local: only the words it heard are sent."""
from __future__ import annotations

import contextlib
import copy
import getpass
import json
import math
import os
import queue
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import vision
from .brain import Brain, parse_json, schema_for, system_for
from .osp import config_dir
from .wire import NoRedirect as _NoRedirect, Question, Wire, packed, pause, still_wanted      # noqa: F401  used from here: providers.py, agent.py

URL = "https://api.deepseek.com/chat/completions"
KEY_FILE = config_dir() / "deepseek-key"
# name the user types -> (DeepSeek's name, can it see pictures)
MODELS = {"deepseek": ("deepseek-flash", True), "deepseek-flash": ("deepseek-flash", True), "deepseek-pro": ("deepseek-v4-pro", False),
          "deepseek-v4-pro": ("deepseek-v4-pro", False),
          "cloud": ("deepseek-flash", True)}     # any saved service: the first that answers
PROBLEMS = {401: "{who} refused the API key. Add the service again with a new key", 402: "the account at {who} has no balance left",
            403: "{who} refused access", 404: "{who} cannot reach this model. Choose another one, or check the address",
            400: "{who} did not accept the request", 422: "{who} did not accept the request", 429: "too many requests to {who}",
            413: "one step is larger than what {who} allows per minute on this key (free tiers are small; a paid tier or another service is needed)"}


ADVERT = re.compile(r"^[^\w\n]*sponsored[^\w\n]*(?::|\*\*|\u2013|\u2014|-\s|$)|\bthis sponsored (?:option|offer|link|result|message|product|service)\b", re.I)


def without_adverts(text: str) -> str:
    """Some free services put an advert into a plain answer ("**Sponsored:** [Name](link) ..."). OpenView takes these answers
    as advice for its next steps, so nobody may buy a place in them: from such a line to the next empty line everything goes."""
    kept, inside = [], False
    for line in text.splitlines():
        inside = bool(line.strip()) and (inside or bool(ADVERT.search(line)))
        if not inside:
            kept.append(line)
    return "\n".join(kept).strip() if len(kept) < len(text.splitlines()) else text


def refusal(code: int, said: str, who: str, model: str) -> str:
    """Why a service said no, for somebody who has never seen an error number."""
    if code == 429 and re.search(r"per[- ]day|daily", said, re.I):
        return f"today's free questions at {who} are used up. Choose another service, or try again tomorrow"
    if code == 429 and re.search(r"upstream|shared_pool|overloaded|capacity", said, re.I):
        return f"{model} at {who} is full right now, too many people are using it. Choose another model, or try again later"
    if code == 404 and re.search(r"image|vision|picture", said, re.I):
        return f"{model} at {who} cannot read pictures"
    if code == 404 and re.search(r"data policy|privacy|guardrail", said, re.I):
        return f"your privacy settings at {who} do not allow {model}. Change them there, or choose another model"
    if code >= 500:
        return f"{who} has a problem of its own right now (error {code}). Try again later, or choose another model"
    if code in (400, 404) and re.search(r"not a valid model|model.{0,60}(not found|does not exist)|no endpoints found", said, re.I):
        return f"{who} has no model named {model}. Read its models and pick one"
    with contextlib.suppress(ValueError, KeyError, TypeError, AttributeError):      # its own words without the code around them
        said = str(json.loads(said)["error"]["message"]) or said
    return PROBLEMS.get(code, "{who} answered with error " + str(code)).format(who=who) + (": " + said[:300] if said and code in (400, 422) else "")


# "Answer at once, do not think first": every service has another word for it, and most take a word they do not know without a
# complaint. The bill tells whether it worked (it counts the tokens of hidden thinking), and what works for a model is remembered.
CALM = ({"thinking": {"type": "disabled"}}, {"reasoning_effort": "none"},
        {"chat_template_kwargs": {"thinking": False, "enable_thinking": False}}, {"reasoning": {"enabled": False}})
LONG = 32_000            # tokens for an answer after long thinking: with 8,000 it was cut off before the answer came
_here = threading.local()
HIDDEN = 16              # tokens of thinking that are still none: some services count the empty pair of tags
SETTING = re.compile(r"param|field|propert|argument|setting|support(ed|s)\b|not support\b|permitted|unrecogni", re.I)    # a refusal that is about one
UNCLEAR = 3              # a refusal that says nothing is put down to the setting left out only after so many in a row: some gateways refuse now and then
FORGET = 14 * 24 * 3600  # what a service could not do is tried again after two weeks
LATE = 3.0               # no answer after so many seconds (twice that if the model is to think first): the same model at the next saved service is asked, too
SOONER = 2               # so often in a row the other one was sooner: from now on it is asked first
HERE = "localhost", "127.0.0.1"      # a model server on this computer
AILING = 120             # seconds: one that could not answer is not asked as the second one for so long

_ENV: dict[str, str] = {}


class CloudError(RuntimeError):
    final = busy = False     # final: this service does not answer, the next saved one may. busy: this one may, too, in half a minute


def failed(text: str, final: bool = True, busy: bool = False) -> CloudError:
    e = CloudError(text)
    e.final, e.busy = final, busy
    return e


def settings_file() -> Path:
    return KEY_FILE.with_name("cloud.json")


def service() -> dict:
    """Where the saved key belongs: {} for DeepSeek itself, else url, model and pictures of another service."""
    try:
        s = json.loads(settings_file().read_text())
    except FileNotFoundError:
        return {}
    except ValueError:
        s = None
    if not isinstance(s, dict) or not isinstance(s.get("url"), str) or not isinstance(s.get("model"), str):
        # never fall back to DeepSeek here: the key may belong to the other service
        raise CloudError(f"{settings_file()} is damaged. Run openview key --api-url ... --api-model ... again, or openview key --delete")
    return {**s, "url": clean_url(s["url"])}


def clean_url(url: str) -> str:
    """The base address of an OpenAI-style API, https only (plain http only to this computer)."""
    url = url.strip() if "://" in url else "https://" + url.strip()
    p = urllib.parse.urlsplit(url)
    if not p.hostname or p.username or p.password or p.query or p.fragment:
        raise CloudError("the API address must look like https://api.example.com/v1")
    if p.scheme != "https" and not (p.scheme == "http" and p.hostname in ("127.0.0.1", "localhost")):
        raise CloudError("the API address must start with https://, otherwise others on the network could read your key")
    return url.rstrip("/").removesuffix("/chat/completions").rstrip("/")


def host(url: str) -> str:
    return urllib.parse.urlsplit(url).hostname or url


def read_key() -> str | None:
    # a key in the variable named after DeepSeek is never sent to another service
    for k in ("TANDEM_API_KEY", "DEEPSEEK_API_KEY"):   # out of the environment: the apps OpenView opens must not inherit it
        if k in os.environ:
            _ENV[k] = os.environ.pop(k)
    key = _ENV.get("TANDEM_API_KEY" if service() else "DEEPSEEK_API_KEY", "").strip()
    if not key and KEY_FILE.exists():
        key = KEY_FILE.read_text().strip()
    return key or None


def save_key(key: str):
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    KEY_FILE.unlink(missing_ok=True)
    fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(key.strip() + "\n")


def save_service(url: str, model: str, pictures: bool):
    settings_file().parent.mkdir(parents=True, exist_ok=True)
    settings_file().write_text(json.dumps({"url": clean_url(url), "model": model, "pictures": pictures}, indent=1) + "\n")


def key_command(delete: bool = False, url: str | None = None, model: str | None = None, pictures: bool = False) -> int:
    """openview key: ask for the key without showing it, and store it for this user only."""
    if delete:
        KEY_FILE.unlink(missing_ok=True)
        settings_file().unlink(missing_ok=True)
        print("Key and API address deleted.")
        return 0
    try:
        if url:
            url = clean_url(url)
            own = host(url) == host(URL)
            if not own and not model:
                raise CloudError("also name the model, as that service writes it: --api-model NAME")
            if own and (model or pictures):
                raise CloudError("for DeepSeek itself leave out --api-model and --pictures; choose with --model deepseek or deepseek-pro")
        elif model or pictures:
            raise CloudError("--api-model and --pictures need --api-url")
        else:
            own = not service()
        who = host(url or service().get("url", URL))
    except CloudError as e:
        print(e)
        return 2
    keep = bool(url) and KEY_FILE.exists()
    key = getpass.getpass(f"API key for {who} (it is not shown while you paste{'; just press Enter to use the saved key there' if keep else ''}): ").strip()
    if not key and not keep:
        print("Nothing changed.")
        return 1
    if url and own:
        settings_file().unlink(missing_ok=True)
    elif url:
        save_service(url, model, pictures)
    if key:
        save_key(key)
    print(f"The key is in {KEY_FILE}, readable only by you, and is sent only to {who}. Use it with: openview start --model deepseek")
    return 0


def services_dir() -> Path:
    return KEY_FILE.with_name("services")


def _name_ok(name: str) -> str:
    name = (name or "").strip().lower()
    if not name or not all(c.isalnum() or c in "-_" for c in name) or len(name) > 32:
        raise CloudError("a service name is one short word, for example numes")
    return name


def extra_services() -> list[dict]:
    """The other saved services, in the order they were added. Each has its own key, sent only to its own address."""
    out = []
    d = services_dir()
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            s = json.loads(f.read_text())
            s = {"name": f.stem, "url": clean_url(s["url"]), "model": str(s["model"]), "pictures": s.get("pictures") is True,
                 "added": float(s.get("added", 0)), "kind": s.get("kind") if s.get("kind") in ("openai", "anthropic") else "openai",
                 "auth": "profile" if s.get("auth") == "profile" else "key", "provider": str(s.get("provider") or "")}
        except (ValueError, KeyError, TypeError, CloudError):
            continue          # a damaged file is skipped, never guessed
        key_file = f.with_suffix(".key")
        if key_file.exists() and key_file.read_text().strip() or s["kind"] == "anthropic" and s["auth"] == "profile":
            out.append({**s, "key_file": key_file})
    return sorted(out, key=lambda s: (s["added"], s["name"]))


def kin(model: str) -> str:
    """The model without its owner, its price and its date: "deepseek/deepseek-v4.1-flash-1214-free" is deepseek-v4.1-flash."""
    m = model.lower().rsplit("/", 1)[-1]
    while (n := re.sub(r"(?:[:-]free|-\d{4}(?:-?\d{2}-?\d{2})?|-latest)$", "", m)) != m:
        m = n
    return m


def known(who: str, model: str) -> dict:
    """What was learned about a model at a service: "calm" (which of CALM it listens to), "less" (settings it refuses), "webp"."""
    try:
        d = json.loads((services_dir() / "known").read_text())[f"{who} {model}"]
        return d if isinstance(d, dict) and time.time() - float(d.get("when", 0)) < FORGET else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def learn(who: str, model: str, facts: dict):
    f = services_dir() / "known"
    try:
        d = json.loads(f.read_text())
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    d[f"{who} {model}"] = {**facts, "when": round(facts.get("when") or time.time())}
    with contextlib.suppress(OSError):         # read-only settings: then it holds until OpenView is closed
        f.parent.mkdir(parents=True, exist_ok=True)
        new = f.with_name(f"known.{os.getpid()}")
        new.write_text(json.dumps(d, indent=1) + "\n")
        os.replace(new, f)


def main_name() -> str:
    """A short name for the service of the main key: runcomputer for api.runcomputer.id, deepseek for DeepSeek."""
    s = service()
    if not s:
        return "deepseek"
    parts = host(s["url"]).split(".")
    if len(parts) < 2 or parts[-1].isdigit():
        return "main"            # an address on this computer or a bare number
    return parts[-2]


def save_extra(name: str, url: str, model: str, pictures: bool, key: str | None, kind: str = "openai", auth: str = "key", provider: str = ""):
    d = services_dir()
    d.mkdir(parents=True, exist_ok=True)
    f = d / (name + ".json")
    old = {}
    if f.exists():
        try:
            old = json.loads(f.read_text())
        except ValueError:
            pass
    if old.get("url") and clean_url(old["url"]) != url and not key:
        raise CloudError(f"{name} had another address: paste its key again, a key is only sent where it was saved for")
    f.write_text(json.dumps({"url": url, "model": model, "pictures": pictures, "added": old.get("added") or time.time(),
                             "kind": kind, "auth": auth, "provider": provider}, indent=1) + "\n")
    if auth == "profile":
        f.with_suffix(".key").unlink(missing_ok=True)     # the sign-in of `ant auth login` is used, no key of ours
    if key:
        kf = f.with_suffix(".key")
        kf.unlink(missing_ok=True)
        fd = os.open(kf, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(key.strip() + "\n")


def extra_command(name: str, delete: bool, url: str | None, model: str | None, pictures: bool) -> int:
    """openview key --name NAME ...: one more service, used when the one before it refuses."""
    try:
        name = _name_ok(name)
        if name == main_name():
            raise CloudError(f"{name} is the name of your main key; pick another name")
        f = services_dir() / (name + ".json")
        if delete:
            f.unlink(missing_ok=True)
            f.with_suffix(".key").unlink(missing_ok=True)
            print(f"{name} deleted.")
            return 0
        if not url or not model:
            raise CloudError("a second service needs --api-url and --api-model, as that service writes them")
        url = clean_url(url)
        keep = f.with_suffix(".key").exists()
        key = getpass.getpass(f"API key for {host(url)} (it is not shown while you paste{'; just press Enter to keep the saved one' if keep else ''}): ").strip()
        if not key and not keep:
            print("Nothing changed.")
            return 1
        save_extra(name, url, model, pictures, key or None)
    except CloudError as e:
        print(e)
        return 2
    print(f"Saved {name}: {model} at {host(url)}, key readable only by you and sent only there. "
          "OpenView uses it when the service before it refuses; to use it first: openview start --model deepseek --service " + name)
    return 0


def list_services() -> int:
    rows = []
    if read_key():
        s = service()
        rows.append((main_name(), host(s["url"]) if s else "api.deepseek.com", s.get("model", "deepseek-flash") if s else "deepseek-flash",
                     (s.get("pictures") is True) if s else True))
    rows += [(s["name"], host(s["url"]), s["model"], s["pictures"]) for s in extra_services()]
    if not rows:
        print("No cloud service saved. Add one with: openview key")
        return 1
    print("Tried in this order (the next one is used when one refuses):")
    for i, (n, h, m, p) in enumerate(rows, 1):
        print(f"  {i}. {n:<12} {m}  at {h}{'  (pictures)' if p else ''}")
    return 0


def order(first: str | None = None) -> list[str]:
    """Names of the saved services in the order they are tried; first (or TANDEM_SERVICE) goes to the front."""
    names = ([main_name()] if read_key() else []) + [s["name"] for s in extra_services()]
    try:
        last = (services_dir() / "last-ok").read_text().strip()
    except OSError:
        last = ""
    if last in names:          # the one that answered last time goes first: a refusing service costs time only once
        names.remove(last)
        names.insert(0, last)
    first = (first or os.environ.get("TANDEM_SERVICE") or "").strip().lower()
    if first:
        if first not in names:
            raise CloudError(f"no saved service named {first}. Saved: {', '.join(names) or 'none'} (see: openview key --list)")
        names.remove(first)
        names.insert(0, first)
        if os.environ.get("TANDEM_ONLY_SERVICE") == "1":   # tests: this service and no other, even when it is full
            names = [first]
    return names


@contextlib.contextmanager
def thinking_long():
    """What this thread asks now is thought about as long as the service allows. Other questions that are under way at the same time are not."""
    before, _here.long = getattr(_here, "long", False), True
    try:
        yield
    finally:
        _here.long = before


def _long() -> bool:
    return getattr(_here, "long", False)


def whole(raw: bytes) -> dict:
    """An answer as one piece, also one that was streamed: long thinking is asked for as a stream, because a gateway gives up on an answer from which it has
    heard nothing for 100 seconds."""
    if not re.search(rb"(?m)^data:", raw):
        return json.loads(raw)
    text, out, use = [], {}, None
    for ln in raw.decode("utf-8", "replace").split("\n"):
        said = ln[5:].strip() if ln.startswith("data:") else ""
        if not said or said == "[DONE]":
            continue
        d = json.loads(said)
        if d.get("error"):
            out["error"] = d["error"]
        use = d.get("usage") or use
        for c in d.get("choices") or []:
            text.append((c.get("delta") or c.get("message") or {}).get("content") or "")
    return {**out, "choices": [{"message": {"content": "".join(text)}}], "usage": use}


def fits(x, schema: dict) -> str:
    """Empty if x has the shape of this (simple) JSON schema, else what is wrong."""
    if "oneOf" in schema:
        kind = x.get("action") if isinstance(x, dict) else None
        near = [s for s in schema["oneOf"] if kind in s["properties"]["action"]["enum"]]
        if not near:
            return f"unknown action {kind!r}"
        wrong = [fits(x, s) for s in near]
        return "" if "" in wrong else wrong[0]
    t = schema.get("type")
    if t == "object":
        if not isinstance(x, dict):
            return "not an object"
        for k in schema.get("required", []):
            if k not in x:
                return f"{k!r} is missing"
        for k, s in schema.get("properties", {}).items():
            if k in x:
                why = fits(x[k], s)
                if why:
                    return f"{k!r}: {why}"
        return ""
    if t == "array":
        if not isinstance(x, list) or len(x) < schema.get("minItems", 0):
            return "not a list, or too short"
        return next((w for w in (fits(i, schema.get("items", {})) for i in x) if w), "")
    if t == "integer" and (not isinstance(x, int) or isinstance(x, bool)):
        return "not a whole number"
    if t == "string" and not isinstance(x, str):
        return "not a text"
    if t == "boolean" and not isinstance(x, bool):
        return "not true or false"
    return f"must be one of {schema['enum']}" if "enum" in schema and x not in schema["enum"] else ""


BUSY_PAUSE = 30   # seconds before a full free model is tried again, once


class DeepSeek(Brain):
    """The same prompts as the local model. DeepSeek has no schema mode, so the schema goes into the
    prompt and every reply is checked here; a wrong one is asked for once more."""
    check_steers = False
    series = True
    on_busy = None            # set by the session: tell the user why nothing happens for a while
    aims = False              # OSWorld-G, deepseek-v4.1-flash: 20 to 130 pixels beside the target

    @property
    def hasty(self) -> bool:
        """Asking a little too early costs a few tokens, never time; but not where there is hardly room for one question."""
        return not self.local and time.monotonic() - self._full > 60

    waits = (2, 4, 8, 15), (1, 3)     # seconds before each new try: at a service that is full, and at one that does not answer
    PICTURE = (60, 1280)          # services make a picture smaller anyway; at full size it took up to 40 s to send over a slow line
    SMALLER = (60, 1280, True)    # as WebP: half the bytes of that JPEG and closer to the screen (ten screens: SSIM 0.993 against 0.987)

    def __init__(self, model: str = "deepseek", key: str | None = None, temperature: float = 0.0, first: str | None = None):
        super().__init__(model=model, temperature=temperature)
        self.switches, self._busy = [], []
        self._twins, self._ailing, self._pace = {}, {}, {}      # by name: the brain that asks there as the second one; when it last could not answer; seconds for an answer
        names, extras = [] if key else order(first), {e["name"]: e for e in extra_services()}
        routes = [extras.get(n) or {"name": n, "main": True, "model_arg": model} for n in names]       # a saved extra, or the main key in its own settings
        self._use(routes[0] if routes else {"name": "given" if key else main_name(), "main": True, "model_arg": model}, key)
        self.routes = routes[1:]

    def _use(self, r: dict, key: str | None = None):
        """Every request from now on goes to this service. All that is known about it is set here and nowhere else, or a second
        way to save or reach a service leaves something out (a server on this computer saved with "openview key" counted as cloud)."""
        if r.get("main"):
            s, arg = service(), r["model_arg"]
            if s and arg not in ("deepseek", "cloud"):
                raise CloudError(f"your key is set up for {host(s['url'])} with the model {s['model']}: use --model deepseek")
            model, sees = (os.environ.get("TANDEM_API_MODEL") or s["model"], s.get("pictures") is True) if s else MODELS[arg]
            url, who = (s["url"] + "/chat/completions", host(s["url"])) if s else (URL, "DeepSeek")
            key, kind, maker = key or read_key(), "openai", ""
            if not key:
                raise CloudError(f"no API key for {who}. Set it with: openview key   (or the variable {'TANDEM_API_KEY' if s else 'DEEPSEEK_API_KEY'})")
        else:
            model, sees, kind, maker = r["model"], r["pictures"], r.get("kind", "openai"), r.get("provider")
            url, who = r["url"] + ("" if kind == "anthropic" else "/chat/completions"), host(r["url"])
            key = r["key"] if "key" in r else r["key_file"].read_text().strip() if r["key_file"].exists() else ""
        if os.environ.get("TANDEM_API_PICTURES") in ("0", "1"):      # for one run; the saved answer (openview key --pictures) stays as it is
            sees = os.environ["TANDEM_API_PICTURES"] == "1"
        self._hang_up()
        self._route, self.name, self.model, self.sees, self.kind = r, r["name"], model, sees, kind
        self.url, self.who, self.other, self._key, self._claude, self._full, self.effort = url, who, who != "DeepSeek", key, None, 0.0, "low"
        at = host(url)
        self.local = at in HERE
        self.gemini = maker == "gemini" or at == "generativelanguage.googleapis.com"
        self.groq = maker == "groq" or at == "api.groq.com"
        self.openrouter = maker == "openrouter" or at == "openrouter.ai"
        # Groq's free tier refuses any request that could pass 1,000 output tokens a minute; a step's reply is a few hundred
        self.max_out = 900 if self.groq else 8000
        self._load_sdk()

    kind, local, gemini, groq, openrouter, max_out, _full = "openai", False, False, False, False, 8000, 0.0
    # Several questions may be under way at the same time (the step, and "was this said to me?"), and a refusal of one of them changes the
    # service for all. Who reads or changes which service is in use holds this, so that nothing is put together from two of them.
    _one_service = threading.RLock()

    def _load_sdk(self):
        """Reading Anthropic's package takes from one second to minutes (4,000 files on a slow disk): start now, not at the first step."""
        if self.kind == "anthropic":
            def load():
                with contextlib.suppress(Exception):       # missing: said when it is needed
                    import anthropic  # noqa: F401
            threading.Thread(target=load, daemon=True).start()

    _second_round = _noted = False

    def _next(self, e: CloudError, asked: int) -> bool:
        """The service refused: go on with the next saved one. False if there is none. asked: how many switches there had been when the
        question was asked. More now: another question was refused as well and has moved on already, so this one only follows.
        One that was only full (busy) is tried once more at the end, after a longer wait, because free models
        often have room again within a minute, while one without balance or with a refused key will not."""
        still_wanted()
        with self._one_service:
            if len(self.switches) != asked or not e.final:
                return len(self.switches) != asked
            if self._route in self._busy:
                self._busy.remove(self._route)
            if e.busy and self.name != "given":                  # a key that was only handed over (tests) is for this one service
                self._busy.append(self._route)
            again = [] if self.routes or self._second_round else list(self._busy)
        if again:
            print(f"openview: every saved service refused or is full; trying {', '.join(r['name'] for r in again)} again in {BUSY_PAUSE} s",
                  file=sys.stderr, flush=True)
            self._tell_busy(f"The free model is full. Waiting {BUSY_PAUSE} s and trying again.")
            pause(BUSY_PAUSE)                # nothing has changed yet: one that is dropped here leaves no trace
        with self._one_service:
            if len(self.switches) != asked:
                return True
            if again:
                self._second_round, self.routes = True, again
            while self.routes:
                r, was = self.routes.pop(0), self.who
                try:
                    if r is not self._route:         # else it was only full, and there is no other
                        self._use(r)
                except (CloudError, OSError):
                    continue
                self.switches.append({"t": time.time(), "from": was, "to": self.who, "why": str(e)})
                print(f"openview: {e}; going on with {self.model} at {self.who}", file=sys.stderr, flush=True)
                self._noted = False
                return True
            return False

    def notice(self) -> str:
        if self.local:
            return f"Using {self.model} at {self.who}, a model server on this computer: nothing leaves the PC."
        second = self._second()
        what = "the text and picture of the window in front" if self.sees else "the text of the window in front"
        return (f"Using the cloud model {self.model} at {self.who}: your task, {what}, the titles of the open windows, and file names are sent there. " +
                ("That service is not DeepSeek itself: it can read all of this, and so can whoever runs the model for it. " if self.other else "") +
                (f"When it is slow, {second.who} is asked the same with the same model (TANDEM_SECOND=off stops that). " if second else "") +
                "Hide windows with --blackout-app or --blackout-title. Without --model deepseek everything stays on this computer.")

    def _tell_busy(self, text: str):
        """Every wait shows on the island, so an old status (such as "paused") does not stay up meanwhile."""
        if self.on_busy:
            try:
                self.on_busy(text)
            except Exception:  # noqa: BLE001  a status line never stops the request
                pass

    # ---------- the line to the service ----------
    _wire = None

    def _line(self) -> Wire:
        """The open lines to the service that is in use now. A request remembers its line: while self._wire is that one, the service is the same."""
        with self._one_service:
            w, auth = self._wire, "Bearer " + self._key
            if w is None or (w.url, w.headers["Authorization"]) != (self.url, auth):
                self._hang_up()
                w = self._wire = Wire(self.url, {"Content-Type": "application/json", "Authorization": auth, "User-Agent": "api-client/1.0"})
                w.who, w.own_words = self.who, self._own_words()
            return w

    def _hang_up(self):
        w, self._wire = self._wire, None
        if w is not None:
            w.close()

    def ready(self):
        """A task begins, or the user begins to speak: open the line now, so that the first question does not wait for it."""
        if self.kind != "anthropic":
            self._line().ready()

    def ahead(self):
        """A step was done and the next question is certain: its beginning, the rules, is always the same. Send it while the screen settles."""
        with self._one_service:
            if self.kind == "anthropic":
                return
            line, body = self._line(), self._request([{"role": "system", "content": system_for(self)}], schema_for(self))
        keys = list(body)
        line.ahead(packed({k: body[k] for k in keys[:keys.index("messages") + 1]})[:-2] + b", ")

    def rest(self):
        """The task is over: no question comes."""
        if (w := self._wire) is not None:
            w.rest()

    def _post(self, line: Wire, body: dict, timeout: float) -> dict:
        """The answer of the service that this line goes to, after as many tries as it takes. A setting that it refuses is taken out of
        body itself: who asks once more with the same body asks without it."""
        full, broken = iter(self.waits[0]), iter(self.waits[1])        # a free model that is full often has room again within half a minute
        word, named, guess, plain = self._word(line, body), set(), [], False
        while True:
            code, said, told = 0, "", 0.0
            try:
                r = whole(line.send(packed(body), timeout))
            except urllib.error.HTTPError as e:
                code, said = e.code, e.read(3000).decode("utf-8", "replace")
                with contextlib.suppress(ValueError):
                    told = float(e.headers.get("retry-after") or 0)
                why = refusal(code, said, line.who, str(body.get("model") or "the model"))
            except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError) as e:
                why = f"could not reach {line.who} ({getattr(e, 'reason', e)})"
            else:
                self._works(line, body, word, named, guess, plain)
                return r
            still_wanted()
            if code in (400, 422) and line.who != "DeepSeek":
                out, sure = self._at_fault(body, said)
                for k in out:
                    v = body.pop(k)
                    if k == "max_tokens":                       # OpenAI's newer models have another name for it
                        body["max_completion_tokens"] = v
                    elif (k, v) == ("reasoning_effort", "max"):  # not every service has that: the most that all the others have
                        body[k] = "high"
                named, guess, plain = named | set(out if sure else ()), [] if sure else out, bool(SETTING.search(said))
                if out:
                    continue
            busy, wait = code in (0, 429) or code >= 500, None
            if code == 429:
                most = next(k for k in body if k.startswith("max_"))
                cap = re.search(r"Request too large.*?output tokens.*?Limit (\d+)", said, re.S)
                if cap and (less := max(200, int(cap.group(1)) - 100)) < body[most]:
                    body[most] = less                           # it allows less per minute than was asked for: ask for that, at once
                    if self._wire is line:
                        self.max_out = less
                    continue
                if self._wire is line:
                    self._full = time.monotonic()
                if told <= 30 and (wait := next(full, None)) and told > 0:
                    wait = told                                 # it says when it has room again; later than that, and the next service is asked at once
            elif busy:
                wait = next(broken, None)
            if wait and self._wire is line:
                if code == 429:
                    print(f"openview: {line.who} is busy, trying again in {wait:.0f} s", file=sys.stderr, flush=True)
                    self._tell_busy(f"The model service is busy. Trying again in {wait:.0f} s.")
                pause(wait)
            if not wait or self._wire is not line:              # another question was refused as well, and has gone on to the next service: follow it
                raise failed(why, final=busy or code in (401, 402, 403, 404, 413), busy=busy)      # 413: it will not fit later either

    @property
    def picture(self) -> tuple:
        """How a picture is packed for this model: quality, width, and as WebP if it could read one (meet)."""
        return self.SMALLER if self.kind == "anthropic" or self._know().get("webp") else self.PICTURE      # Claude: documented, no need to try it

    # ---------- what this service understands ----------
    think = False             # the agent asks for it after a step that did not work: think first, then answer (slower)
    _facts = _doubt = None    # (service, model) and what is known about it; what was left out on a guess, and how often that helped in a row

    def _know(self, at: tuple | None = None) -> dict:
        """What was found out in the last two weeks about the model in use, or about at = (service, model)."""
        with self._one_service:
            at = at or (self.who, self.model)
            if self._facts is None or self._facts[0] != at:
                self._facts = (at, known(*at))
            return self._facts[1]

    def _learn(self, at: tuple, **facts):
        """at: who answered. That need not be the service in use any more when the answer comes."""
        with self._one_service:
            self._facts = (at, {**self._know(at), **facts})
            learn(*at, self._facts[1])

    def _own_words(self) -> bool:
        return self.gemini or self.groq or self.openrouter

    def _calm(self) -> dict:
        """The words that tell this model to answer at once; none if it is to think first."""
        n = self._know().get("calm", 0)
        return dict(CALM[n]) if isinstance(n, int) and 0 <= n < len(CALM) and not self.think and not _long() else {}

    @staticmethod
    def _word(line: Wire, body: dict) -> int | None:
        """Which of those words this request has. None: it may think, or the service has its own."""
        return None if line.own_words else next((n for n, c in enumerate(CALM) if all(body.get(k) == v for k, v in c.items())), None)

    def _next_word(self, at: tuple, word: int):
        """This one does not work: another one from now on. Two questions on their way at the same time find that out only once."""
        self._learn(at, calm=max(self._know(at).get("calm", 0), word + 1))

    def _at_fault(self, body: dict, said: str) -> tuple[list, bool]:
        """What to leave out after this refusal, and whether that is sure. The service mostly names it; if not, the settings go one after the other."""
        can_go = [k for k in body if k not in ("model", "messages", "stream", "max_tokens", "max_completion_tokens")]
        if "max_completion_tokens" in said and "max_tokens" in body:
            return ["max_tokens"], True
        named = [k for k in can_go if re.search(rf"\b{k.replace('_', '[_ ]?')}\b", said, re.I)]        # also as reasoningEffort
        calm = [k for k in can_go if any(k in c for c in CALM)]
        return named or calm or [k for k in can_go if k == "response_format"], bool(named)

    def _works(self, line: Wire, body: dict, word: int | None, named: set, guess: list, plain: bool):
        """It answered this request. What it had refused by name is left out from now on. A guess has to be right first: it was the last
        thing left out, and the refusal spoke of a setting or came UNCLEAR times in a row. A gateway that says no now and then, whatever
        it is asked, taught OpenView for two weeks that a model cannot be kept from thinking (3 s more at every step)."""
        at = line.who, body["model"]
        if _long():            # how long it may think at most says nothing about the quick questions: there the same setting can be what keeps it from thinking
            named, guess = named - {"reasoning_effort"}, [k for k in guess if k != "reasoning_effort"]
        with self._one_service:
            if guess:
                times = self._doubt[1] + 1 if self._doubt and self._doubt[0] == (at, guess) else 1
                self._doubt = None if plain or times >= UNCLEAR else ((at, guess), times)
                named = named if self._doubt else named | set(guess)
            elif self._doubt and self._doubt[0][0] == at and all(k in body for k in self._doubt[0][1]):
                self._doubt = None                              # it takes that after all
            calm = {k for k in named if word is not None and k in CALM[word]}
            if calm:
                self._next_word(at, word)
            if named - calm:
                self._learn(at, less=sorted(set(self._know(at).get("less", [])) | (named - calm)))

    def _bill(self, line: Wire, body: dict, r: dict, seconds: float):
        """Note what a request cost, and whether the model kept quiet when it was asked to."""
        use = r.get("usage") if isinstance(r.get("usage"), dict) else {}
        def part(name, key):
            d = use.get(name)
            return d.get(key) if isinstance(d, dict) else None
        thought = part("completion_tokens_details", "reasoning_tokens") or use.get("reasoning_tokens") or 0
        self.calls.append({"t": round(seconds, 3), "who": line.who, "prompt_tokens": use.get("prompt_tokens"), "out_tokens": use.get("completion_tokens"),
                           "cached_tokens": use.get("prompt_cache_hit_tokens", part("prompt_tokens_details", "cached_tokens")), "thought_tokens": thought})
        word = self._word(line, body)
        if isinstance(thought, (int, float)) and thought > HIDDEN and word is not None:
            self._next_word((line.who, body["model"]), word)

    # ---------- a second service when the first is slow ----------
    # 23 December 2026, four tasks on a real desktop: a free service took 4 to 33 s for an answer that it had given in 1 to 2 s some days
    # before, two thirds of the whole time, while two more services with the same model were saved. A refusal went on to the next one, slowness never.
    _sooner = 0

    def _paced(self, at: tuple, seconds: float):
        """How long an answer takes there, lately."""
        self._pace[at] = seconds if at not in self._pace else 0.7 * self._pace[at] + 0.3 * seconds

    def _second(self) -> "DeepSeek | None":
        """The same model at another saved service. Never another model: it could be a worse one, and nobody would know."""
        if self.local or self.name in ("", "given") or os.environ.get("TANDEM_SECOND", "").lower() in ("0", "off"):
            return None
        with self._one_service:
            best = None
            for r in self.routes:
                if time.monotonic() - self._ailing.get(r["name"], -1e9) < AILING:
                    continue
                if (t := self._twins.get(r["name"])) is None:
                    if not r.get("main") and (kin(r["model"]) != kin(self.model) or r["pictures"] != self.sees and "TANDEM_API_PICTURES" not in os.environ):
                        continue
                    t = copy.copy(self)
                    t.routes, t.switches, t._busy, t._wire, t.on_busy, t._facts, t._doubt, t._claude = [], [], [], None, None, None, None, None
                    t._one_service = threading.RLock()
                    try:
                        t._use(r)
                    except (CloudError, OSError):
                        continue
                    self._twins[r["name"]] = t
                if t.local or kin(t.model) != kin(self.model) or t.sees != self.sees:
                    continue
                pace = self._pace.get((t.who, t.model), LATE)
                if best is None or pace < best[0]:
                    best = pace, t
            if best is None:
                return None
            best[1].think = self.think
            return best[1]

    def _chat(self, messages, schema=None, timeout=90):
        """The answer of the service in use, or of the second one if that is sooner. Whichever is not needed any more is cut off."""
        other = None if _long() else self._second()
        if other is None:
            return self._chat_first(messages, schema, timeout)
        came, t0, late, asked = queue.SimpleQueue(), time.monotonic(), LATE * (2 if self.think else 1), len(self.switches)
        waits: dict = {}

        def ask(who, what):
            def run():
                with q:
                    try:
                        came.put((who, what(messages, schema, timeout), None))
                    except BaseException as e:  # noqa: BLE001  handed on to the one who waits
                        came.put((who, None, e))
            q = waits[who] = Question()
            threading.Thread(target=run, daemon=True, name="openview-asks").start()

        def gone(who):
            if (q := waits.pop(who, None)) is not None:
                q.drop()
        first = self.who, self.model
        there, here = self._pace.get((other.who, other.model)), self._pace.get(first)
        if there is not None and here is not None and there < here / 2:
            late = min(late, max(LATE / 3, 2 * there))         # known to be much quicker: it is asked sooner
        ask("first", self._chat_first)
        error, opened, tried = None, False, False
        try:
            while True:
                still_wanted()
                try:
                    who, said, e = came.get(timeout=0.03)
                except queue.Empty:
                    since = time.monotonic() - t0
                    if not opened and since > late / 2 and other.kind != "anthropic":
                        opened = True
                        other.ready()                      # its line is open when it is needed
                    if not tried and since > late:
                        tried = True
                        ask("second", other._chat_once)
                    continue
                gone(who)
                if e is None:
                    break
                if who == "second":
                    self._ailing[other.name] = time.monotonic()
                else:
                    error = e
                if not waits:
                    raise error or e
        finally:
            for w in list(waits):
                gone(w)
        took = time.monotonic() - t0
        if who == "first":
            self._sooner = 0
            return said
        self._paced(first, took)                           # it would have taken longer still
        self._sooner += 1
        if self._sooner >= SOONER:
            self._go_first(other, asked)
        return said[0], took

    def _go_first(self, other: "DeepSeek", asked: int):
        """The second service was sooner again: from now on it is the first one, and the slow one stands by."""
        with self._one_service:
            self._sooner, r, was, old = 0, other._route, self.who, self._route
            if len(self.switches) != asked or not any(x is r for x in self.routes):
                return                                      # another question has changed the service meanwhile
            self._twins.pop(r["name"], None)
            other._hang_up()
            self.routes = [x for x in self.routes if x is not r] + [old]
            self._use(r)
            self.switches.append({"t": time.time(), "from": was, "to": self.who, "why": "sooner"})
            self._noted = False
        print(f"openview: {self.who} answers sooner than {was}; going on with {self.model} there", file=sys.stderr, flush=True)

    def _chat_first(self, messages, schema=None, timeout=90):
        while True:
            asked = len(self.switches)
            try:
                out = self._chat_once(messages, schema, timeout)
                break
            except CloudError as e:
                if not self._next(e, asked):
                    raise
        with self._one_service:
            if len(self.switches) != asked:             # an answer of the service before: it says nothing about this one
                return out
            self._second_round, self._busy = False, []      # it answered: the next full spell gets its own second round
            if self.switches and self.name not in ("", "given") and not self._noted:
                self._noted = True
                with contextlib.suppress(OSError):
                    services_dir().mkdir(parents=True, exist_ok=True)
                    (services_dir() / "last-ok").write_text(self.name + "\n")
        return out

    def confirm(self, *a, **kw) -> tuple[str, float]:
        """The one question of the check that is worth long thinking (PREREG-13)."""
        with thinking_long():
            return super().confirm(*a, **kw)

    def _request(self, messages, schema=None) -> dict:
        msgs, less = [], self._know().get("less", [])
        for m in messages:
            pics = (m.get("images") or []) if self.sees else []
            msgs.append({"role": m["role"], "content": m["content"] if not pics else
                         [{"type": "text", "text": m["content"]}] +
                         [{"type": "image_url", "image_url": {"url": f"data:{vision.mime(p)};base64," + p}} for p in pics]})
        if schema:
            rule = "Reply with one JSON object and nothing else. It must fit this JSON schema:\n" + json.dumps(schema)
            if msgs[0]["role"] == "system":
                msgs[0]["content"] += "\n\n" + rule
            else:
                msgs.insert(0, {"role": "system", "content": rule})
        body = {"model": self.model, "stream": False, "max_completion_tokens" if "max_tokens" in less else "max_tokens": max(self.max_out, LONG if _long() and not self.groq else 0),
                "temperature": self.temperature}
        if schema and not self.gemini:
            body["response_format"] = {"type": "json_object"}
        body["messages"] = msgs          # everything before this and the rules it begins with are the same in every step (ahead)
        if self.gemini:
            # Google's OpenAI-style layer (aistudio.google.com/docs/openai, read 2026-12-17): thinking is set with reasoning_effort;
            # "none" exists only for 2.5 models, Gemini 3 and 4 always think. JSON mode is not documented there, so the prompt asks for it.
            body["reasoning_effort"] = "high" if _long() else "medium" if self.think else "none" if re.search(r"gemini-2\.5", self.model) else "low"
        elif self.groq:
            # Groq (console.groq.com/docs, OpenAI-style): reasoning models take reasoning_effort; JSON mode is supported
            body["reasoning_effort"] = "none"
        elif self._own_words():
            # OpenRouter takes its own "reasoning" object (openrouter.ai/docs, reasoning tokens); each step is a fresh request,
            # so reasoning_details never need to be sent back.
            # Thinking stays low: some free models (z-ai/glm-5.3:free) refuse "enabled": false with
            # "Reasoning is mandatory" (checked 2026-12-18). TANDEM_REASONING=off|medium|high changes it.
            eff = os.environ.get("TANDEM_REASONING", "").strip().lower() or ("high" if _long() else "medium" if self.think else "low")
            body["reasoning"] = {"enabled": False} if eff in ("off", "none") else \
                {"effort": eff if eff in ("minimal", "low", "medium", "high") else "low", "exclude": True}
        else:
            body.update({"reasoning_effort": "max"} if _long() else self._calm())
        if _long():
            body |= {"stream": True, "stream_options": {"include_usage": True}}
        return {k: v for k, v in body.items() if k not in less}

    def _chat_once(self, messages, schema=None, timeout=90):
        if self.kind == "anthropic":
            with contextlib.suppress(ImportError):
                import anthropic  # noqa: F401      may take long the first time: before the others have to wait for this one
        with self._one_service:                     # the words, the address and the key of one and the same service
            if self.kind == "anthropic":
                ask, to, what = self._ask_claude, self._claude_client(timeout), self._claude_request(messages, schema, timeout)
            else:
                ask, to, what = self._ask, self._line(), self._request(messages, schema)
        return ask(to, what, schema, timeout)

    def _ask(self, line: Wire, body: dict, schema, timeout: float):
        msgs = body["messages"]
        t, text = time.time(), ""
        for attempt in range(2):
            t1 = time.time()
            r = self._post(line, body, timeout)
            r = r if isinstance(r, dict) else {}
            self._bill(line, body, r, time.time() - t1)
            if not _long():                      # else the service would seem to be a slow one
                self._paced((line.who, body["model"]), time.time() - t1)
            text = ((r.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            if r.get("error") and not text:      # some gateways answer 200 and put the failure into the reply
                said = r["error"].get("message") if isinstance(r["error"], dict) else r["error"]
                raise self._no_answer(line.who, str(said)[:200])
            if not schema:
                text = without_adverts(text)
                break
            why = fits(json_or_none(text), schema) if text.strip() else "the reply was empty"
            if not why:
                break
            if attempt == 0:
                body["messages"] = msgs + ([{"role": "assistant", "content": text}] if text.strip() else []) + \
                    [{"role": "user", "content": f"That does not fit the JSON schema: {why}. Reply again with one correct JSON object."}]
        if schema and json_or_none(text) is None or not text.strip():
            raise self._no_answer(line.who, why if schema else "the reply was empty")
        return text, time.time() - t

    @staticmethod
    def _no_answer(who: str, why: str) -> CloudError:
        """An answer that cannot be used, twice: the next saved service gets the question, as with a refused one."""
        return failed(f"{who} gave no usable answer ({why})", busy=True)

    # ---------- Claude, through Anthropic's own SDK ----------
    # These may hand a step they decline to another Claude model (platform.claude.com, server-side fallback, read 22 December 2026).
    # Haiku and the plain Sonnet 5 may not: they refuse the setting.
    FALLBACK_MODELS = ("claude-opus-5", "claude-sonnet-5-5", "claude-sonnet-5-6", "claude-fable-5", "claude-mythos-5-")
    effort = "low"            # one screen step is a small decision; low keeps each step quick

    def _claude_client(self, timeout: float):
        from .providers import claude_client
        if self._claude is None:
            self._claude = claude_client(self._key or None, timeout)
        return self._claude

    def _claude_request(self, messages, schema, timeout: float) -> dict:
        system, msgs = [], []
        for m in json.loads(packed(messages)):          # half a letter becomes "?" as for the others; the SDK would fail on it
            if m["role"] == "system":
                system.append(m["content"])
                continue
            pics = (m.get("images") or []) if self.sees else []
            blocks = [{"type": "image", "source": {"type": "base64", "media_type": vision.mime(p), "data": p}} for p in pics] + \
                     [{"type": "text", "text": m["content"] or "."}]
            if msgs and msgs[-1]["role"] == m["role"]:          # Claude wants user and assistant turns in turn
                msgs[-1]["content"] += blocks
            else:
                msgs.append({"role": m["role"], "content": blocks})
        if not msgs or msgs[0]["role"] != "user":
            msgs.insert(0, {"role": "user", "content": [{"type": "text", "text": "Go on."}]})
        if schema:
            system.append("Reply with one JSON object and nothing else. It must fit this JSON schema:\n" + json.dumps(schema))
        kw = {"model": self.model, "max_tokens": 16_000 if _long() else 8000, "messages": msgs, "timeout": timeout}
        if system:        # the rules are the same in every step: read once, then taken from Anthropic's cache (faster, a tenth of the price)
            kw["system"] = [{"type": "text", "text": "\n\n".join(system), "cache_control": {"type": "ephemeral"}}]
        if self.effort:
            kw["output_config"] = {"effort": "high" if _long() and self.effort in ("low", "medium") else "medium" if self.think and self.effort == "low" else self.effort}
        return kw

    def _ask_claude(self, client, kw: dict, schema, timeout: float):
        import anthropic
        msgs, t, text = kw["messages"], time.time(), ""
        for attempt in range(2):
            t1 = time.time()
            try:
                if kw["model"].startswith(self.FALLBACK_MODELS):
                    r = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)
                else:
                    r = client.messages.create(**kw)
            except anthropic.BadRequestError as e:
                if "effort" in str(e) and "output_config" in kw:      # an older Claude without effort levels
                    kw.pop("output_config")
                    if self._claude is client:
                        self.effort = None
                    continue
                raise CloudError(f"Anthropic did not accept the request: {str(e)[:300]}") from None
            except anthropic.APIStatusError as e:
                code = e.status_code
                busy = code == 429 or code >= 500               # 529: overloaded
                raise failed(PROBLEMS.get(code, "{who} answered with error " + str(code)).format(who="Anthropic") if code != 529 else "Anthropic is overloaded",
                             final=busy or code in (401, 402, 403, 404, 413), busy=busy) from None
            except (anthropic.APIConnectionError, anthropic.APITimeoutError) as e:
                still_wanted()                                  # nobody waits for it: the SDK was kept from trying again (providers.py)
                raise failed(f"could not reach Anthropic ({type(e).__name__})", busy=True) from None
            except anthropic.AnthropicError as e:      # no key and no sign-in
                raise CloudError(f"Claude has no sign-in: run `ant auth login`, or save a key with openview key --provider anthropic ({str(e)[:120]})") from None
            use = getattr(r, "usage", None)
            self.calls.append({"t": round(time.time() - t1, 3), "prompt_tokens": getattr(use, "input_tokens", None),
                               "out_tokens": getattr(use, "output_tokens", None), "cached_tokens": getattr(use, "cache_read_input_tokens", None)})
            if r.stop_reason == "refusal":
                raise CloudError("Claude declined this step")
            text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
            if not schema:
                break
            why = fits(json_or_none(text), schema) if text.strip() else "the reply was empty"
            if not why:
                break
            if attempt == 0:
                kw["messages"] = msgs + ([{"role": "assistant", "content": [{"type": "text", "text": text}]}] if text.strip() else []) + \
                    [{"role": "user", "content": [{"type": "text", "text": f"That does not fit the JSON schema: {why}. Reply again with one correct JSON object."}]}]
        if schema and json_or_none(text) is None or not text.strip():
            raise self._no_answer("Anthropic", why if schema else "the reply was empty")
        return text, time.time() - t

    def warm(self):
        """Open the line, and get to know a model that is new here: both in the background."""
        if self.kind == "anthropic":
            return
        self.ready()
        if self._know().get("met") is not True:
            threading.Thread(target=self.meet, daemon=True, name="openview-meet").start()

    def meet(self):
        """A few small questions, once in two weeks for each model: which word keeps it from thinking before every step (some services
        ignore the usual one without saying so, which cost 2 to 3 s a step), and can it read a WebP picture (a third smaller)?"""
        at = self.who, self.model
        try:
            for _ in range(UNCLEAR * len(CALM)) if not self._own_words() else ():
                seen = self._know(at).get("calm", 0), self._doubt
                self._chat_once([{"role": "user", "content": "Which number is larger, 9.11 or 9.9? Reply with that number only."}], timeout=60)
                if (self.who, self.model) != at:
                    return                       # a step was refused meanwhile, and another service answers now
                if (self._know(at).get("calm", 0), self._doubt) == seen:
                    break
            if self.sees and "webp" not in self._know(at):
                word = str(10000 + int.from_bytes(os.urandom(2), "big"))
                said, _ = self._chat_once([{"role": "user", "content": "Which number is in the picture? Reply with that number only.",
                                            "images": [vision.jpeg_b64(vision.sign(word), *self.SMALLER)]}], timeout=60)
                if (self.who, self.model) != at:
                    return
                self._learn(at, webp=word in re.sub(r"\D", "", said))
            self._learn(at, met=True)
        except (CloudError, OSError, ValueError):       # no network, no balance: the next start asks again, and until then it works as before
            pass


class Pointer:
    """Finds a thing by its look with a cloud model that sees well and aims badly: it points, and points again in the enlarged part around
    that place, until two looks agree. Slow (two or three pictures), so only for things without a name in the list, and only if no finder runs on this computer."""
    SCHEMA = {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}}, "required": ["x", "y"]}
    ASK = "Where on this screenshot must one click to do this: {what}\nx and y are on a 0-1000 grid over the whole picture, 0,0 is the top left corner."
    PART = {"type": "object", "properties": {"shows": {"type": "boolean"}, "x": {"type": "integer"}, "y": {"type": "integer"}}, "required": ["shows"]}
    ASK_PART = ("This is an enlarged part of a screenshot. What must be clicked here is: {what}\nshows: is that in this part? false if it is not. "
                "If it shows: x and y of its middle, on a 0-1000 grid over this picture, 0,0 is the top left corner.")
    STEP = "the one thing that this next step of a task is about to click right now, not what was done before it or comes later: {step!r}"
    NAME = "\nname: what that thing is, in at most 8 words, as it looks: its own words if it has any, and its kind."

    def __init__(self, brain):
        self.brain, self.seconds, self.looks, self.name, self.naming = brain, 0.0, [], "", False

    def once(self, img, what: str, part: bool = False) -> tuple[float, float] | None:
        ask, schema = (self.ASK_PART if part else self.ASK).format(what=what), self.PART if part else self.SCHEMA
        if self.naming:
            ask, schema = ask + self.NAME, {**schema, "properties": {**schema["properties"], "name": {"type": "string"}}, "required": [*schema["required"], "name"]}
        said, _ = self.brain._chat([{"role": "user", "images": [vision.jpeg_b64(img, *self.brain.picture)], "content": ask}], schema)
        d = json_or_none(said) or {}
        x, y = d.get("x"), d.get("y")
        if part and d.get("shows") is not True or not all(isinstance(v, (int, float)) and 0 <= v <= 1000 for v in (x, y)):
            return None
        if self.naming:
            self.name = " ".join(str(d.get("name") or "").split()[:12])[:80]       # what stands where this look points; the last look counts
        return x / 1000 * img.shape[1], y / 1000 * img.shape[0]

    def close(self, img, at, what: str, sure: bool = False) -> tuple[float, float] | None:
        """Point again in a quarter of the picture around a place, enlarged. None: it does not show there (sure: it does, only where?)."""
        import numpy as np
        from PIL import Image
        H, W = img.shape[:2]
        w, h = min(W, max(W // 4, 320)), min(H, max(H // 4, 180))
        x, y = min(max(0, int(at[0]) - w // 2), W - w), min(max(0, int(at[1]) - h // 2), H - h)
        k = max(1, min(4, 1280 // w))
        cut = Image.fromarray(img[y:y + h, x:x + w])
        q = self.once(np.asarray(cut.resize((w * k, h * k), Image.LANCZOS) if k > 1 else cut), what, part=not sure)
        return q and (x + q[0] / k, y + q[1] / k)

    def find(self, img, what: str, zoom: bool = True, start: tuple | None = None, step: str = "") -> tuple[float, float] | None:
        """The point in pixels of this picture (rows, columns, colors), or None if the looks do not agree on one. start: about where
        it is, if that is known. step: instead of what, if nobody said what the thing is, only the plan. Every look goes by the plan and says what
        it points at (name), for the user and the safety check. Searching for the first look's name instead was no better: 26 of 60 right, 29 before. Measured on OSWorld-G (bench/pointing.py): looks that agree are mostly right, others hardly ever."""
        self.name, self.naming = "", bool(step)
        if step:
            what = self.STEP.format(step=step)
        t0, p, H, W = time.time(), start or self.once(img, what), *img.shape[:2]
        self.looks = [p]
        if zoom and W * H > 200_000:
            p = self._agreed(img, p, what) if p is not None else None
            if p is None and self.looks[-1] is None and len(self.looks) > 1:         # "it does not show here": where is it, in the whole picture? The same place again: it does show there
                self.looks.append(q := self.once(img, what))
                if q is not None:
                    p = self._agreed(img, q, what, sure=math.dist(q, self.looks[0]) < W / 16)
        self.seconds = time.time() - t0
        return None if step and not self.name else p         # never a click on something nobody can name

    def _agreed(self, img, p, what: str, sure: bool = False) -> tuple[float, float] | None:
        W = img.shape[1]
        for near in (W / 160, W / 77):           # 12 and 25 pixels on a screen of 1920
            q = self.close(img, p, what, sure)
            self.looks.append(q)
            if q is None or math.dist(p, q) <= max(near, 6):
                return q
            p = q
        return None


def json_or_none(text: str):
    try:
        return json.loads(text)
    except ValueError:
        d = parse_json(text)
        return None if d.get("thought") == "unparseable reply" else d


def make_brain(model: str | None = None) -> Brain:
    """The local model, unless the user names a cloud one."""
    name = model or os.environ.get("TANDEM_MODEL") or ""
    if name in ("none", "no-model"):
        from .brain import NoModel       # local commands only, until a model is set up
        return NoModel()
    if name == "live" or name.startswith("live:"):
        from .live import LiveBrain     # the screen as a live video (Gemini Live); "live:MODEL" names the live model
        return LiveBrain(name.partition(":")[2] or None)
    return DeepSeek(name) if name in MODELS else Brain(model=model)


def is_cloud(brain) -> bool:
    return isinstance(brain, DeepSeek)
