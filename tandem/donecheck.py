"""Done-check (X2): the agent states how success can be checked before it acts; this
module checks the real state afterwards, without the model."""
from __future__ import annotations

import re

from . import osp
from .osp import os


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def _expand(path: str, home: str) -> str | None:
    p = (path or "").strip().strip("'\"")
    if not p:
        return None
    p = os.path.realpath(osp.expand(p, home))
    homes = [os.path.realpath(h) for h in (home, *osp.PLACES.values())]   # OneDrive may keep Documents, and not always below the home folder
    return p if any(osp.same(p, h) or osp.inside(p, h) for h in homes) else None


def evaluate(checks: list[dict], home: str, window_titles: list[str], screen_texts: list[str]) -> dict:
    """Returns {"status": checked|failed|unchecked, "results": [...]}."""
    results = []
    for c in checks or []:
        t = c.get("type")
        res = {"check": c, "ok": None, "why": ""}
        if t in ("file_exists", "file_absent", "file_contains", "file_not_contains"):
            p = _expand(c.get("path", ""), home)
            if p is None:
                res["why"] = "path missing or outside the home folder"
            elif t == "file_exists":
                res["ok"] = os.path.exists(p)
                res["why"] = "exists" if res["ok"] else "not found"
            elif t == "file_absent":
                res["ok"] = not os.path.exists(p)
                res["why"] = "gone" if res["ok"] else "still there"
            else:
                want = _norm(c.get("text", ""))
                if not want:
                    res["why"] = "no text to look for"
                elif not os.path.isfile(p):
                    res["ok"], res["why"] = False, "file not found"
                else:
                    with open(p, "rb") as f:
                        data = f.read(2_000_000).decode("utf-8", "replace")
                    found = want in _norm(data)
                    res["ok"] = found if t == "file_contains" else not found
                    res["why"] = "text found" if found else "text not in file"
        elif t == "window_title_contains":
            want = _norm(c.get("text", ""))
            res["ok"] = bool(want) and any(want in _norm(w) for w in window_titles)
            res["why"] = "title matches" if res["ok"] else "no window title has it"
        elif t == "text_on_screen":
            want = _norm(c.get("text", ""))
            res["ok"] = bool(want) and any(want in _norm(s) for s in screen_texts)
            res["why"] = "on screen" if res["ok"] else "not on screen"
        else:
            res["why"] = "unknown check type"
        results.append(res)
    usable = [r for r in results if r["ok"] is not None]
    weak = ("window_title_contains", "text_on_screen")
    if not usable:
        status = "unchecked"
    elif all(r["ok"] for r in usable):
        # what was true before anything was done proves nothing
        status = "checked" if any(not r["check"].get("was") for r in usable) else "unchecked"
    elif all(r["ok"] for r in usable if r["check"]["type"] not in weak):
        status = "unchecked"   # only wording on the screen did not match: no proof either way
    else:
        status = "failed"
    return {"status": status, "results": results}


def describe(checks: list[dict]) -> str:
    parts = []
    for c in checks or []:
        t = c.get("type")
        if t in ("file_exists", "file_absent"):
            parts.append(f"{t.replace('_', ' ')}: {c.get('path')}")
        elif t in ("file_contains", "file_not_contains"):
            parts.append(f"{c.get('path')} {'contains' if t == 'file_contains' else 'no longer contains'} {c.get('text')!r}")
        else:
            parts.append(f"{t.replace('_', ' ')}: {c.get('text')!r}")
    return "; ".join(parts) or "none"
