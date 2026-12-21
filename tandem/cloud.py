"""Optional cloud model: DeepSeek, or another service with the same kind of API (openview key --api-url).
Used only when the user asks for it; the default stays on this machine.

What leaves the computer with every step: the task, the text and picture of the window in front (other
windows greyed out, password fields and blacked-out apps painted over), and the names of the files in
the folders OpenView may use. Speech stays local: only the words it heard are sent."""
from __future__ import annotations

import contextlib
import getpass
import http.client
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import vision
from .brain import Brain, parse_json
from .osp import config_dir

URL = "https://api.deepseek.com/chat/completions"
KEY_FILE = config_dir() / "deepseek-key"
# name the user types -> (DeepSeek's name, can it see pictures)
MODELS = {"deepseek": ("deepseek-flash", True), "deepseek-flash": ("deepseek-flash", True), "deepseek-pro": ("deepseek-v4-pro", False),
          "deepseek-v4-pro": ("deepseek-v4-pro", False),
          "cloud": ("deepseek-flash", True)}     # any saved service: the first that answers
PROBLEMS = {401: "{who} refused the API key. Set it again: openview key", 402: "the account at {who} has no balance left",
            403: "{who} refused access", 404: "{who} does not know this address or model",
            400: "{who} did not accept the request", 422: "{who} did not accept the request", 429: "too many requests to {who}",
            413: "one step is larger than what {who} allows per minute on this key (free tiers are small; a paid tier or another service is needed)"}


_ENV: dict[str, str] = {}


class CloudError(RuntimeError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # the key must never follow a redirect to another address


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
    picture = (60, 1280)      # services make a picture smaller anyway; at full size it took up to 40 s to send over a slow line
    groq, max_out = False, 8000

    def __init__(self, model: str = "deepseek", key: str | None = None, temperature: float = 0.0, first: str | None = None):
        self.routes, self.switches = [], []
        names = [] if key else order(first)
        extras = {e["name"]: e for e in extra_services()}
        if names and names[0] in extras:
            # the first service is a saved extra: start there, the main key (if any) comes later in the list
            e = extras[names[0]]
            super().__init__(model=e["model"], temperature=temperature)
            self._use(e)
            self._route, self._busy = e, []
            self.routes = [self._route_of(n, extras, model) for n in names[1:]]
            return
        s = service()
        if s and model not in ("deepseek", "cloud"):
            raise CloudError(f"your key is set up for {host(s['url'])} with the model {s['model']}: use --model deepseek")
        name, self.sees = (os.environ.get("TANDEM_API_MODEL") or s["model"], s.get("pictures") is True) if s else MODELS[model]
        if os.environ.get("TANDEM_API_PICTURES") in ("0", "1"):      # for one run; the saved answer (openview key --pictures) stays as it is
            self.sees = os.environ["TANDEM_API_PICTURES"] == "1"
        super().__init__(model=name, temperature=temperature)
        self.url = s["url"] + "/chat/completions" if s else URL
        self.who = host(self.url) if s else "DeepSeek"
        self.other = bool(s)
        self.plain = False  # True once another service refused DeepSeek's extra settings
        self._key = key or read_key()
        if not self._key:
            raise CloudError(f"no API key for {self.who}. Set it with: openview key   (or the variable {'TANDEM_API_KEY' if s else 'DEEPSEEK_API_KEY'})")
        self.name = main_name() if not key else "given"
        self._route, self._busy = {"name": self.name, "main": True, "model_arg": model}, []
        self.routes = [self._route_of(n, extras, model) for n in names[1:]]

    def _route_of(self, name, extras, model):
        """What to switch to: a saved extra, or the main key (always in its own settings)."""
        if name in extras:
            return extras[name]
        return {"name": name, "main": True, "model_arg": model}

    def _use(self, e: dict):
        """Switch every request from now on to the saved extra service e."""
        self.name, self.model, self.sees = e["name"], e["model"], e["pictures"]
        if os.environ.get("TANDEM_API_PICTURES") in ("0", "1"):
            self.sees = os.environ["TANDEM_API_PICTURES"] == "1"
        self.kind, self.local = e.get("kind", "openai"), host(e["url"]) in ("localhost", "127.0.0.1")
        self.url = e["url"] if self.kind == "anthropic" else e["url"] + "/chat/completions"
        self.who, self.other, self.plain = host(self.url), True, False
        self._key = e["key_file"].read_text().strip() if e["key_file"].exists() else ""
        self._claude = None
        self.gemini = e.get("provider") == "gemini" or self.who == "generativelanguage.googleapis.com"
        self.groq = e.get("provider") == "groq" or self.who == "api.groq.com"
        self.openrouter = e.get("provider") == "openrouter" or self.who == "openrouter.ai"
        # Groq's free tier refuses any request that could pass 1,000 output tokens a minute; a step's reply is a few hundred
        self.max_out = 900 if self.groq else 8000
        self._load_sdk()

    def _load_sdk(self):
        """Reading Anthropic's package takes from one second to minutes (4,000 files on a slow disk): start now, not at the first step."""
        if self.kind == "anthropic":
            def load():
                with contextlib.suppress(Exception):       # missing: said when it is needed
                    import anthropic  # noqa: F401
            threading.Thread(target=load, daemon=True).start()

    def _next(self, why: str, busy: bool = False) -> bool:
        """The service refused: go on with the next saved one. False if there is none.
        One that was only full (busy) is tried once more at the end, after a longer wait, because free models
        often have room again within a minute, while one without balance or with a refused key will not."""
        if busy and self._route not in self._busy:
            self._busy.append(self._route)
        if not self.routes and self._busy and not getattr(self, "_second_round", False):
            self._second_round = True
            self.routes = [r for r in self._busy if r is not self._route] + ([self._route] if busy else [])
            print(f"openview: every saved service refused or is full; trying {', '.join(r['name'] for r in self.routes)} again in {BUSY_PAUSE} s",
                  file=sys.stderr, flush=True)
            if self.on_busy:
                self.on_busy(f"The free model is full. Waiting {BUSY_PAUSE} s and trying again.")
            time.sleep(BUSY_PAUSE)
        while self.routes:
            r, was = self.routes.pop(0), self.who
            try:
                if r.get("main"):
                    fresh = DeepSeek(r["model_arg"], first=r["name"], temperature=self.temperature)
                    self.name, self.model, self.sees, self.url, self.who, self.other, self.plain, self._key = (
                        fresh.name, fresh.model, fresh.sees, fresh.url, fresh.who, fresh.other, False, fresh._key)
                    self.kind, self.local, self.gemini, self.openrouter = "openai", False, False, False
                    self.groq, self.max_out = fresh.groq, fresh.max_out       # not the limits of the service before
                else:
                    self._use(r)
                self._route = r
            except (CloudError, OSError):
                continue
            self.switches.append({"t": time.time(), "from": was, "to": self.who, "why": why})
            print(f"openview: {why}; going on with {self.model} at {self.who}", file=sys.stderr, flush=True)
            self._noted = False
            return True
        return False

    kind, local, gemini = "openai", False, False

    def notice(self) -> str:
        if self.local:
            return f"Using {self.model} at {self.who}, a model server on this computer: nothing leaves the PC."
        what = "the text and picture of the window in front" if self.sees else "the text of the window in front"
        return (f"Using the cloud model {self.model} at {self.who}: your task, {what}, the titles of the open windows, and file names are sent there. " +
                ("That service is not DeepSeek itself: it can read all of this, and so can whoever runs the model for it. " if self.other else "") +
                "Hide windows with --blackout-app or --blackout-title. Without --model deepseek everything stays on this computer.")

    def _tell_busy(self, text: str):
        """Every wait shows on the island, so an old status (such as "paused") does not stay up meanwhile."""
        if self.on_busy:
            try:
                self.on_busy(text)
            except Exception:  # noqa: BLE001  a status line never stops the request
                pass

    def _post(self, body: dict, timeout: float, busy=None) -> dict:
        if self.plain:
            body = {k: v for k, v in body.items() if k not in ("thinking", "response_format")}
        req = urllib.request.Request(self.url, json.dumps(body).encode(), {
            "Content-Type": "application/json", "Authorization": "Bearer " + self._key, "User-Agent": "api-client/1.0"})
        busy = busy or iter((2, 4, 8, 15))       # a free model that is full often has room again within half a minute
        for wait in (1, 3, None):
            try:
                with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    said = e.read(600).decode("utf-8", "replace")
                    cap = re.search(r"Request too large.*?output tokens.*?Limit (\d+)", said, re.S)
                    if cap and body.get("max_tokens", 0) > int(cap.group(1)) // 2:
                        # the service caps output per minute below what we asked for: ask for less, at once
                        self.max_out = body["max_tokens"] = max(200, int(cap.group(1)) - 100)
                        return self._post(body, timeout, busy)
                    try:
                        told = float(e.headers.get("retry-after") or 0)
                    except ValueError:
                        told = 0
                    if 0 < told <= 30:            # the service says when it has room again
                        print(f"openview: {self.who} has room again in {told:.0f} s", file=sys.stderr, flush=True)
                        self._tell_busy(f"The model service is busy. Trying again in {told:.0f} s.")
                        time.sleep(told)
                        if next(busy, None):
                            return self._post(body, timeout, busy)
                    w = next(busy, None)
                    if w:
                        print(f"openview: {self.who} is busy, trying again in {w} s", file=sys.stderr, flush=True)
                        self._tell_busy(f"The model service is busy. Trying again in {w} s.")
                        time.sleep(w)
                        return self._post(body, timeout, busy)
                if e.code >= 500 and wait:
                    time.sleep(wait)
                    continue
                if e.code in (400, 422) and self.other and not self.plain:
                    self.plain = True
                    return self._post(body, timeout)
                err = CloudError(PROBLEMS.get(e.code, "{who} answered with error " + str(e.code)).format(who=self.who) +
                                 (": " + e.read(300).decode("utf-8", "replace") if e.code in (400, 422) else ""))
                err.final = e.code in (401, 402, 403, 404, 413, 429) or e.code >= 500   # 413: it will not fit later either
                err.busy = e.code == 429 or e.code >= 500
                raise err from None
            except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException, ValueError) as e:
                if wait:
                    time.sleep(wait)
                    continue
                err = CloudError(f"could not reach {self.who} ({getattr(e, 'reason', e)})")
                err.final = err.busy = True
                raise err from None
        err = CloudError(f"could not reach {self.who}")
        err.final = err.busy = True
        raise err

    def _chat(self, messages, schema=None, timeout=90):
        try:
            out = self._chat_once(messages, schema, timeout)
        except CloudError as e:
            if not getattr(e, "final", False) or not (self.routes or self._busy or getattr(e, "busy", False)) or \
                    not self._next(str(e), busy=getattr(e, "busy", False)):
                raise
            return self._chat(messages, schema, timeout)
        self._second_round, self._busy = False, []      # it answered: the next full spell gets its own second round
        if self.switches and getattr(self, "name", "") not in ("", "given") and not getattr(self, "_noted", False):
            self._noted = True
            try:
                services_dir().mkdir(parents=True, exist_ok=True)
                (services_dir() / "last-ok").write_text(self.name + "\n")
            except OSError:
                pass
        return out

    def _chat_once(self, messages, schema=None, timeout=90):
        if self.kind == "anthropic":
            return self._chat_claude(messages, schema, timeout)
        msgs = []
        for m in messages:
            pics = (m.get("images") or []) if self.sees else []
            msgs.append({"role": m["role"], "content": m["content"] if not pics else
                         [{"type": "text", "text": m["content"]}] +
                         [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + p}} for p in pics]})
        if schema:
            rule = "Reply with one JSON object and nothing else. It must fit this JSON schema:\n" + json.dumps(schema)
            if msgs[0]["role"] == "system":
                msgs[0]["content"] += "\n\n" + rule
            else:
                msgs.insert(0, {"role": "system", "content": rule})
        body = {"model": self.model, "messages": msgs, "stream": False, "max_tokens": self.max_out, "temperature": self.temperature,
                "thinking": {"type": "disabled"}}
        if schema:
            body["response_format"] = {"type": "json_object"}
        if self.gemini:
            # Google's OpenAI-style layer (aistudio.google.com/docs/openai, read 2026-12-17): thinking is set with reasoning_effort;
            # "none" exists only for 2.5 models, Gemini 3 and 4 always think. JSON mode is not documented there, so the prompt asks for it.
            body.pop("thinking", None)
            body.pop("response_format", None)
            body["reasoning_effort"] = "none" if re.search(r"gemini-2\.5", self.model) else "low"
        if self.groq:
            # Groq (console.groq.com/docs, OpenAI-style): reasoning models take reasoning_effort; JSON mode is supported
            body.pop("thinking", None)
            body["reasoning_effort"] = "none"
        if getattr(self, "openrouter", False) or getattr(self, "who", "") == "openrouter.ai":
            # OpenRouter takes its own "reasoning" object (openrouter.ai/docs, reasoning tokens); each step is a fresh request,
            # so reasoning_details never need to be sent back. TANDEM_REASONING=low|medium|high switches thinking on.
            body.pop("thinking", None)
            # Thinking stays low: some free models (z-ai/glm-5.3:free) refuse "enabled": false with
            # "Reasoning is mandatory" (checked 2026-12-18). TANDEM_REASONING=off|medium|high changes it.
            eff = os.environ.get("TANDEM_REASONING", "").strip().lower() or "low"
            body["reasoning"] = {"enabled": False} if eff in ("off", "none") else \
                {"effort": eff if eff in ("minimal", "low", "medium", "high") else "low", "exclude": True}
        t, text = time.time(), ""
        for attempt in range(2):
            t1 = time.time()
            r = self._post(body, timeout)
            r = r if isinstance(r, dict) else {}
            use = r.get("usage") or {}
            self.calls.append({"t": round(time.time() - t1, 3), "prompt_tokens": use.get("prompt_tokens"), "out_tokens": use.get("completion_tokens"),
                               "cached_tokens": use.get("prompt_cache_hit_tokens")})
            text = ((r.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            if r.get("error") and not text:      # some gateways answer 200 and put the failure into the reply
                said = r["error"].get("message") if isinstance(r["error"], dict) else r["error"]
                raise self._no_answer(str(said)[:200])
            if not schema:
                break
            why = fits(json_or_none(text), schema) if text.strip() else "the reply was empty"
            if not why:
                break
            if attempt == 0:
                body["messages"] = msgs + ([{"role": "assistant", "content": text}] if text.strip() else []) + \
                    [{"role": "user", "content": f"That does not fit the JSON schema: {why}. Reply again with one correct JSON object."}]
        if schema and json_or_none(text) is None or not text.strip():
            raise self._no_answer(why if schema else "the reply was empty")
        return text, time.time() - t

    def _no_answer(self, why: str) -> CloudError:
        """An answer that cannot be used, twice: the next saved service gets the question, as with a refused one."""
        err = CloudError(f"{self.who} gave no usable answer ({why})")
        err.final = err.busy = True
        return err

    # ---------- Claude, through Anthropic's own SDK ----------
    FALLBACK_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5")   # these may hand a refused step to another Claude model
    effort = "low"            # one screen step is a small decision; low keeps each step quick

    def _chat_claude(self, messages, schema=None, timeout=90):
        from .providers import claude_client
        import anthropic
        if self._claude is None:
            self._claude = claude_client(self._key or None, timeout)
        system, msgs = [], []
        for m in messages:
            if m["role"] == "system":
                system.append(m["content"])
                continue
            pics = (m.get("images") or []) if self.sees else []
            blocks = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": p}} for p in pics] + \
                     [{"type": "text", "text": m["content"] or "."}]
            if msgs and msgs[-1]["role"] == m["role"]:          # Claude wants user and assistant turns in turn
                msgs[-1]["content"] += blocks
            else:
                msgs.append({"role": m["role"], "content": blocks})
        if not msgs or msgs[0]["role"] != "user":
            msgs.insert(0, {"role": "user", "content": [{"type": "text", "text": "Go on."}]})
        if schema:
            system.append("Reply with one JSON object and nothing else. It must fit this JSON schema:\n" + json.dumps(schema))
        kw = {"model": self.model, "max_tokens": 8000, "system": "\n\n".join(system), "messages": msgs, "timeout": timeout}
        if self.effort:
            kw["output_config"] = {"effort": self.effort}
        t, text = time.time(), ""
        for attempt in range(2):
            t1 = time.time()
            try:
                if self.model.startswith(self.FALLBACK_MODELS):
                    r = self._claude.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)
                else:
                    r = self._claude.messages.create(**kw)
            except anthropic.BadRequestError as e:
                if "effort" in str(e) and "output_config" in kw:      # an older Claude without effort levels
                    kw.pop("output_config")
                    self.effort = None
                    continue
                raise CloudError(f"Anthropic did not accept the request: {str(e)[:300]}") from None
            except anthropic.APIStatusError as e:
                code = e.status_code
                err = CloudError(PROBLEMS.get(code, "{who} answered with error " + str(code)).format(who="Anthropic")
                                 if code != 529 else "Anthropic is overloaded")
                err.final = code in (401, 402, 403, 404, 429, 529) or code >= 500
                err.busy = code in (429, 529) or code >= 500
                raise err from None
            except (anthropic.APIConnectionError, anthropic.APITimeoutError) as e:
                err = CloudError(f"could not reach Anthropic ({type(e).__name__})")
                err.final = err.busy = True
                raise err from None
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
            raise self._no_answer(why if schema else "the reply was empty")
        return text, time.time() - t

    def warm(self):
        pass  # nothing to load


class Pointer:
    """Finds a thing by its look with a cloud model that sees well and aims badly: it points, and points again in the part around
    that place. Slow (two pictures), so only for things without a name in the list, and only if no finder runs on this computer."""
    SCHEMA = {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}}, "required": ["x", "y"]}
    ASK = "Where on this screenshot must one click to do this: {what}\nx and y are on a 0-1000 grid over the whole picture, 0,0 is the top left corner."

    def __init__(self, brain):
        self.brain, self.seconds = brain, 0.0

    def once(self, img, what: str) -> tuple[float, float] | None:
        said, _ = self.brain._chat([{"role": "user", "images": [vision.jpeg_b64(img, *self.brain.picture)], "content": self.ASK.format(what=what)}], self.SCHEMA)
        d = json_or_none(said) or {}
        x, y = d.get("x"), d.get("y")
        if not all(isinstance(v, (int, float)) and 0 <= v <= 1000 for v in (x, y)):
            return None
        return x / 1000 * img.shape[1], y / 1000 * img.shape[0]

    def find(self, img, what: str, zoom: bool = True) -> tuple[float, float] | None:
        """The point in pixels of this picture (rows, columns, colors)."""
        t0, p = time.time(), self.once(img, what)
        H, W = img.shape[:2]
        if p is not None and zoom and W * H > 200_000:
            w, h = W // 2, H // 2
            x, y = min(max(0, int(p[0]) - w // 2), W - w), min(max(0, int(p[1]) - h // 2), H - h)
            q = self.once(img[y:y + h, x:x + w], what)
            p = p if q is None else (x + q[0], y + q[1])
        self.seconds = time.time() - t0
        return p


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


def cloud_names() -> str:
    return ", ".join(order()) if (read_key() or extra_services()) else ""


def is_cloud(brain) -> bool:
    return isinstance(brain, DeepSeek)
