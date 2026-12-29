"""Honest last words: what OpenView says at the end of a task is held against what is really there.

"I checked the result" was right 184 times of 235, "I could not check this one" 27 times of 38 (saved runs, 28 December 2026): the
words told the user nothing. A doubt of the second look that the model overruled was never told at all, and then only 12 results of 27 were right.
Now the user hears facts: which files were written, a file the report names but that is not there or cannot be opened, a doubt that
is still open, and a part of the task that nothing showed. Plain code, no question to a model."""
from __future__ import annotations

import contextlib
import re
import zipfile

from . import osp
from .osp import os

_PATH = r"(?:[\"'\u201c\u2018`](?P<q{0}>(?:~|/|[A-Za-z]:[\\/])[^\"'\u201d\u2019`\n]+)[\"'\u201d\u2019`]|(?P<p{0}>(?:~[\\/]|/(?=\w+/)|[A-Za-z]:[\\/])[^\s,;\"'()\u201c\u201d`]+))"
_WAY = r"(?:(?!\.\s)[^;\n]){0,120}?"
MADE = re.compile(r"\b(?:saved|created|wrote|written|exported|made)\s+(?:(?:it|the|a|an|new|file|folder)\s+){0,3}" + _PATH.format(1) +
                  r"|\b(?:saved|created|wrote|written|exported|made|stored|moved|copied|put|placed|converted|extracted|downloaded)\b" + _WAY +
                  r"\b(?:as|to|at|in|into|under)\s+(?:(?:the|a|new|file|folder)\s+){0,3}" + _PATH.format(2), re.I)
NOT_MADE = re.compile(r"(?:\bnot|n['\u2019]t|\bnever|\bcannot|\bwithout|\bcould have|\bcan be|\bwill be|\bto be)\s+(?:\w+\s+){0,2}$", re.I)
ZIPS = (".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp", ".zip", ".epub", ".xlsm", ".docm")
HEADS = {".pdf": (b"%PDF",), ".png": (b"\x89PNG",), ".jpg": (b"\xff\xd8",), ".jpeg": (b"\xff\xd8",), ".gif": (b"GIF8",), ".xcf": (b"gimp xcf",)}


def claimed(said: str) -> list[str]:
    """The files and folders the report says were made, by their full path. Only a full path can be looked up without guessing."""
    out = []
    for m in MADE.finditer(said or ""):
        if NOT_MADE.search(said[:m.start()]):
            continue
        p = m["q1"] or m["p1"] or m["q2"] or m["p2"]
        p = p if m["q1"] or m["q2"] else p.rstrip(".:!?")
        if not re.search(r"[*?{}<>|$\u2026]|\.\.\.", p):
            out.append(p)
    return list(dict.fromkeys(out))


def absent(said: str, home: str) -> list[str]:
    """What the report says was made and is not there."""
    out = []
    for p in claimed(said):
        full = osp.expand(p, home).rstrip("/\\")
        if os.path.lexists(full):
            continue
        try:                       # "~/Desktop/My report.pdf" without quotes ends at the space: something there begins like that
            if any(n.startswith(os.path.basename(full)) for n in os.listdir(os.path.dirname(full))):
                continue
        except FileNotFoundError:
            pass
        except OSError:            # a place that may not be looked into: nothing is known
            continue
        out.append(p)
    return out


def broken(path: str) -> str:
    """Why this file cannot be what it is called, or "". Only the kinds whose first bytes or table tell it."""
    kind = os.path.splitext(path)[1].lower()
    if kind not in ZIPS and kind not in HEADS:
        return ""
    try:
        if not os.path.isfile(path):
            return ""
        if os.path.getsize(path) == 0:
            return "is empty"
        if kind in ZIPS:
            return "" if zipfile.is_zipfile(path) else "cannot be opened: it is no real " + kind[1:]
        with open(path, "rb") as f:
            head = f.read(1024)
    except OSError:
        return ""
    good = HEADS[kind][0] in head if kind == ".pdf" else head.startswith(HEADS[kind])
    return "" if good else "cannot be opened: it is no real " + kind[1:]


def _whole(said: str, p: str, home: str) -> str:
    """"~/Documents/letter to Rossi.docx" without quotes was cut at the first space: the longest name there that the report goes on with."""
    full = osp.expand(p, home)
    if os.path.lexists(full):
        return p
    folder = p[:len(p) - len(os.path.basename(full))]
    try:
        names = [n for n in os.listdir(os.path.dirname(full)) if n.startswith(os.path.basename(full)) and folder + n in said]
    except OSError:
        return p
    return folder + max(names, key=len) if names else p


def against(said: str, home: str) -> str:
    """What on the disk contradicts the report, for the model: "" if nothing does."""
    gone = absent(said, home)
    bad = [f"{p} {why}" for p in (_whole(said, p, home) for p in claimed(said)) if (why := broken(osp.expand(p, home)))]
    return "; ".join([f"there is no {p}" for p in gone] + bad)


def written(changes: list[dict], since: float) -> list[str]:
    """Names of the files that were written, made or removed during the task. A file that only looks different from its copy (a drive that
    keeps no permissions) has an old date and is not named. A file that was moved is there and gone at once: named one time."""
    out = []
    for c in changes or []:
        path = str(c.get("path") or "")
        if path.endswith(("/", "\\")):
            continue
        if c.get("change") == "modified":
            try:
                if os.path.getmtime(os.path.join(str(c.get("root") or ""), path)) < since - 3:
                    continue
            except OSError:
                pass
        out.append(re.split(r"[\\/]", path)[-1])
    return list(dict.fromkeys(out))


def facts(said: str, changes: list[dict], home: str, since: float, doubt: str = "", unseen=()) -> dict:
    files = written(changes, since)
    for p in claimed(said):            # a file directly in the home folder is in no restore point: its own date tells
        full = osp.expand(p, home)
        with contextlib.suppress(OSError):
            if os.path.isfile(full) and os.path.getmtime(full) >= since - 3 and (name := re.split(r"[\\/]", full)[-1]) not in files:
                files.append(name)
    bad = {}
    for p in [osp.expand(x, home) for x in claimed(said)] + [os.path.join(str(c.get("root") or ""), str(c["path"])) for c in changes or []
                                                              if c.get("change") != "removed" and not str(c["path"]).endswith("/")][:40]:
        name = re.split(r"[\\/]", p)[-1]
        if name in files and (why := broken(p)):
            bad[name] = why
    return {"files": files, "absent": absent(said, home), "broken": [f"{k} {v}" for k, v in bad.items()], "doubt": doubt, "unseen": list(unseen)[:2]}


def shorter(text: str, most: int = 260) -> str:
    """The first sentences that fit, or the first words."""
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= most:
        return text
    cut = [m.end() for m in re.finditer(r"[.!?](?=\s)", text[:most])]
    return text[:cut[-1]] if cut and cut[-1] > 60 else text[:most].rsplit(" ", 1)[0].rstrip(",;:") + " \u2026"


def open_points(f: dict) -> bool:
    return bool(f and (f.get("doubt") or f.get("absent") or f.get("broken")))


def last_words(f: dict, ended: bool = True) -> str:
    """The facts as sentences behind the model's report. What speaks against it comes first."""
    if not f:
        return ""
    out = []
    if f.get("absent"):
        out.append("But there is no " + " and no ".join(f["absent"][:3]) + ". Please look at it.")
    if f.get("broken"):
        out.append("But " + "; ".join(f["broken"][:3]) + ". Please look at it.")
    if f.get("doubt"):
        out.append(f"One doubt from my second look: \u201c{shorter(f['doubt']).rstrip('.')}\u201d.")
    elif f.get("unseen"):
        out.append("I saw nothing that shows this part: " + "; ".join(shorter(u, 110).rstrip(".") for u in f["unseen"]) + ".")
    files, how = f.get("files") or [], f.get("how") or {}
    if files:
        out.append((("Changed on the disk" if ended else "Changed on the disk so far") + ": " + ", ".join(n + (f" ({how[n]})" if how.get(n) else "") for n in files) + ".") if len(files) <= 2 else
                   f"{len(files)} files changed on the disk{'' if ended else ' so far'}.")
    return " ".join(out)
