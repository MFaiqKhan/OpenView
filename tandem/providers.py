"""Model services OpenView knows by name, so adding one is: pick it, paste a key, pick a model from its live list.

Most services speak the OpenAI chat format at their own address; Claude goes through Anthropic's own SDK.
`tested` says whether OpenView has run real tasks through that service. The others use the same code path,
but nobody has tried them with a real key yet, and the app says so.
"""
from __future__ import annotations

import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from .cloud import HERE, CloudError, _NoRedirect, clean_url, save_extra, _name_ok
from .wire import still_wanted

# id -> label, address, kind, where to get a key, tested with real tasks, models suggested before the live list is read
CATALOG: dict[str, dict] = {
    "anthropic": {"label": "Anthropic (Claude)", "url": "https://api.anthropic.com", "kind": "anthropic",
                  "key_from": "sign in once with `ant auth login`, or paste an API key from the Claude Console",
                  "suggest": ["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"], "tested": False},
    "openai": {"label": "OpenAI", "url": "https://api.openai.com/v1", "kind": "openai",
               "key_from": "platform.openai.com, API keys", "tested": False},
    "gemini": {"label": "Google Gemini", "url": "https://generativelanguage.googleapis.com/v1beta/openai", "kind": "openai",
               "key_from": "aistudio.google.com, Get API key",
               "suggest": ["gemini-3-flash-preview", "gemini-3.1-flash-lite", "gemini-3.8-flash"],   # the first two answered in 1 second on a free key, the third one not at all (2026-12-27)
               "tested": False},
    "openrouter": {"label": "OpenRouter (many models, some free)", "url": "https://openrouter.ai/api/v1", "kind": "openai",
                   "key_from": "openrouter.ai, Keys", "tested": False},
    "groq": {"label": "Groq (fast)", "url": "https://api.groq.com/openai/v1", "kind": "openai",
             "key_from": "console.groq.com, API Keys", "tested": False},
    "mistral": {"label": "Mistral", "url": "https://api.mistral.ai/v1", "kind": "openai",
                "key_from": "console.mistral.ai, API keys", "tested": False},
    "deepseek": {"label": "DeepSeek", "url": "https://api.deepseek.com", "kind": "openai",
                 "key_from": "platform.deepseek.com, API keys", "tested": False},
    "xai": {"label": "xAI (Grok)", "url": "https://api.x.ai/v1", "kind": "openai", "key_from": "console.x.ai", "tested": False},
    "together": {"label": "Together AI", "url": "https://api.together.xyz/v1", "kind": "openai",
                 "key_from": "api.together.ai, API keys", "tested": False},
    "fireworks": {"label": "Fireworks AI", "url": "https://api.fireworks.ai/inference/v1", "kind": "openai",
                  "key_from": "fireworks.ai, API keys", "tested": False},
    "runcomputer": {"label": "runcomputer.id", "url": "https://api.runcomputer.id/v1", "kind": "openai",
                    "key_from": "runcomputer.id dashboard", "suggest": ["deepseek-v4.1-flash-1214-free"], "tested": True},
    "numes": {"label": "numes.ai", "url": "https://api.numes.ai/api/v1", "kind": "openai",
              "key_from": "numes.ai dashboard", "suggest": ["deepseek/deepseek-v4.1-flash:free"], "tested": True},
    "freepi": {"label": "freepi.ai", "url": "https://inference.freepi.ai/v1", "kind": "openai",
               "key_from": "freepi.ai dashboard", "suggest": ["deepseek-v4.1-flash"], "tested": False},
    "tokenrouter": {"label": "TokenRouter", "url": "https://api.tokenrouter.com/v1", "kind": "openai",
                    "key_from": "tokenrouter.com dashboard", "suggest": ["deepseek/deepseek-v4.1-flash-1214-free"], "tested": False},
    "aimlapi": {"label": "AI/ML API", "url": "https://api.aimlapi.com/v1", "kind": "openai",
                "key_from": "aimlapi.com dashboard", "suggest": ["aimlapi/muse-glimmer-1.5-30b-uncensored"], "tested": False},
    "empero": {"label": "Empero", "url": "https://api.empero.org/v1", "kind": "openai",
               "key_from": "empero.org dashboard", "suggest": ["empero/Muse-Glimmer-1.5-30B", "empero/otter-alpha", "empero/NemoChonk-Nano-95B-A7B-Preview"], "tested": False},
    "ollama": {"label": "Ollama on this computer", "url": "http://localhost:11434/v1", "kind": "openai", "local": True,
               "key_from": "no key needed", "tested": False},
    "lmstudio": {"label": "LM Studio on this computer", "url": "http://localhost:1234/v1", "kind": "openai", "local": True,
                 "key_from": "no key needed", "tested": False},
    "custom": {"label": "Another service (OpenAI-style address)", "url": "", "kind": "openai",
               "key_from": "that service's dashboard; none for a server on this computer", "tested": False},
}

# Not chat models: these names come back from /models too
_NOT_CHAT = re.compile(r"embed|tts|whisper|dall-e|davinci|babbage|moderation|audio|realtime|transcri|image|rerank|guard|search|computer-use", re.I)
# A guess from the name alone; the user can switch pictures on or off
_SEES = re.compile(r"claude|gpt-4o|gpt-4\.1|gpt-5|\bo[34]\b|o[34]-|gemini|vision|[-_]vl\b|vl[-_]|llava|pixtral|llama-4|gemma-?[3-9]|qwen.*vl|grok-[2-9].*vision|mistral-(small|medium)", re.I)


def sees_guess(model: str) -> bool:
    return bool(_SEES.search(model))


BEGINS = {"AIza": "gemini", "AQ.": "gemini", "sk-or-": "openrouter", "sk-ant-": "anthropic", "gsk_": "groq", "xai-": "xai"}     # how the keys of some services begin


def other_owner(key: str, url: str) -> str:
    """The service in the catalog that this key belongs to by its first letters, if that is not the one at this address."""
    p = next((CATALOG[i] for b, i in BEGINS.items() if (key or "").startswith(b)), None)
    return p["label"].split(" (")[0] if p and p["url"] != url else ""


def provider(pid: str) -> dict:
    p = CATALOG.get((pid or "").strip().lower())
    if not p:
        raise CloudError(f"unknown service {pid!r}. Known: {', '.join(CATALOG)}")
    return {**p, "id": pid.strip().lower()}


def needs_key(p: dict) -> bool:
    return not p.get("local") and p["kind"] != "anthropic"     # Claude may use the `ant auth login` sign-in instead


def claude_client(key: str | None, timeout: float = 90):
    """The official SDK. Without a key it finds ANTHROPIC_API_KEY or the `ant auth login` profile by itself."""
    try:
        import anthropic
    except ImportError:
        raise CloudError("Claude needs the anthropic package: pip install anthropic") from None
    more = {"api_key": key} if key else {}
    try:         # the SDK closes a line after 5 s without a question, and a step takes about that long: keep it open for the next one
        try:
            from httpx2 import Limits
        except ImportError:
            from httpx import Limits
        more["http_client"] = anthropic.DefaultHttpxClient(limits=Limits(max_connections=20, max_keepalive_connections=4, keepalive_expiry=55),
                                                           event_hooks={"request": [lambda request: still_wanted()]})     # it tries again by itself
    except (ImportError, AttributeError, TypeError):
        pass     # another version of the SDK: its own way
    return anthropic.Anthropic(**more, timeout=timeout, max_retries=2)


def fetch_models(p: dict, key: str | None, url: str | None = None, timeout: float = 15) -> list[str]:
    """The chat models this service offers right now, read from the service itself."""
    if p["kind"] == "anthropic":
        try:
            return [m.id for m in claude_client(key, timeout).models.list(limit=100)]
        except CloudError:
            raise
        except Exception as e:  # noqa: BLE001  (the SDK's own errors: no sign-in, refused key, no network)
            raise CloudError(f"Anthropic did not list its models ({type(e).__name__}: {str(e)[:160]})") from None
    base = clean_url(url or p["url"])
    req = urllib.request.Request(base + "/models", headers={"User-Agent": "api-client/1.0", **({"Authorization": "Bearer " + key} if key else {})})
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        raise CloudError(f"{base} answered {e.code} when asked for its models" + (" (the key was refused)" if e.code in (401, 403) else "")) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError, http.client.HTTPException) as e:      # the last one: a list that breaks off
        raise CloudError(f"could not reach {base} ({getattr(e, 'reason', e)})") from None
    rows = d.get("data", d.get("models", [])) if isinstance(d, dict) else d
    ids = [(r.get("id") or r.get("name") or "") if isinstance(r, dict) else str(r) for r in rows or []]
    ids = [i.removeprefix("models/") for i in ids if i and not _NOT_CHAT.search(i)]
    return sorted(set(ids), key=lambda i: (":free" not in i and "-free" not in i, i))     # free models first


def entry(pid: str, key: str | None, model: str, pictures: bool | None = None, name: str | None = None, url: str | None = None) -> dict:
    """A service as it would be saved. Says what is missing."""
    p = provider(pid)
    name = _name_ok(name or p["id"])
    url = clean_url(url or p["url"]) if (url or p["url"]) else None
    if not url:
        raise CloudError("this service needs its address: --api-url https://...")
    if not model:
        raise CloudError("pick a model")
    here = p.get("local") or p["id"] == "custom" and urllib.parse.urlsplit(url).hostname in HERE      # llama.cpp, vLLM ... on this computer: no key either
    if needs_key(p) and not key and not here:
        raise CloudError(f"{p['label']} needs an API key ({p['key_from']})")
    return {"name": name, "url": url, "model": model, "kind": p["kind"], "provider": p["id"], "pictures": sees_guess(model) if pictures is None else pictures,
            "auth": "profile" if p["kind"] == "anthropic" and not key else "key", "key": key or ("local" if here else "")}


def add(pid: str, key: str | None, model: str, pictures: bool | None = None, name: str | None = None, url: str | None = None) -> dict:
    """Save a service from the catalog; it is used after the ones saved before it (or first with --service NAME)."""
    r = entry(pid, key, model, pictures, name, url)
    save_extra(r["name"], r["url"], r["model"], r["pictures"], r["key"] or None, kind=r["kind"], auth=r["auth"], provider=r["provider"])
    return {k: r[k] for k in ("name", "url", "model", "kind")}


def try_out(r: dict, timeout: float = 45) -> tuple[bool, str]:
    """Ask the service one small question, the way a step of a task is asked (JSON, and a picture if it is to get them), before anybody
    relies on it. Nothing of the screen is sent. (does it work, what to tell the user)"""
    import base64
    import io

    from PIL import Image

    from .cloud import DeepSeek
    b = DeepSeek("deepseek", key="-")          # no saved service: only this one is asked, once
    b.routes, b.waits = [], ((), ())
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
    pic = io.BytesIO()
    Image.new("RGB", (256, 256), "white").save(pic, "JPEG")

    def ask(sees: bool) -> float:
        b._use({**r, "pictures": sees})
        said = {"role": "user", "content": 'This is a test of the connection. Reply with {"ok": true}.'}
        return b._chat_once([{**said, "images": [base64.b64encode(pic.getvalue()).decode()]} if sees else said], schema, timeout)[1]
    try:
        return True, f"It works: {r['model']} answered in {ask(r['pictures']):.1f} seconds."
    except Exception as e:  # noqa: BLE001  (Anthropic's own errors, too)
        why = e
    finally:
        b.rest()
    if r["pictures"] and not getattr(why, "busy", False):
        try:
            ask(False)
            return False, f"{r['model']} answers, but it cannot read pictures. Switch “Send pictures” off."
        except Exception:  # noqa: BLE001, S110
            pass
        finally:
            b.rest()
    if owner := other_owner(r["key"], r["url"]) if "API key" in str(why) or "refused access" in str(why) else "":
        return False, f"This looks like a key for {owner}. Choose {owner} as the service, or paste a key for the one you chose."
    return False, f"It does not work yet: {in_plain_words(str(why))}."


def in_plain_words(error: str) -> str:
    if re.search(r"CERTIFICATE_VERIFY_FAILED|certificate verify", error, re.I):
        return "the connection could not be proven safe (certificate). Check the date of this computer, and whether a filter or antivirus reads your traffic"
    if re.search(r"name resolution|not known|nodename nor servname|getaddrinfo|unreachable|No route", error, re.I):
        return "this computer is offline, or the address is wrong"
    return error.rstrip(".")
