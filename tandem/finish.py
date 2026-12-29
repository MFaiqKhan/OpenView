"""The finish line: what a page must hold before it goes out.

Before Post, Send or Submit, OpenView compares the page with the finished result the user asked for: every
text that belongs in it is there, once; no box of a row of boxes (a thread, a list) is left empty; nothing
is in it twice. The model is told what is still different and may not send until nothing is. This is plain
code reading the page, so it holds even when the model loses track (20 December 2026: a thread went out with
2 of 5 posts, and a draft had an empty box and the same post twice)."""
from __future__ import annotations

import re

from .quick import FILE_NAME

SKIP = re.compile(r"\bsearch\b|enter address|address and search|\boptional\b|\bmessage\b|\bchat\b", re.I)
QUOTED = re.compile(r"\"([^\"\n]*)\"|\u201c([^\u201d\n]*)\u201d")
MENTIONED = re.compile(r"\b(?:remove|delete|replace|erase|change|cut|take out|instead of|about|press|click|open|button|link|tab|called|named|find|look(?:ing)? for|search(?:ing)? for|"
                       r"(?:start|begin|end)(?:s|ing)? with)\s+(?:(?:the|on|this|a|line|lines|words?|text|sentence|part|button|link|tab)\s+)*$", re.I)       # what is quoted after this only says which one is meant


def norm(s: str) -> str:
    s = (s or "").replace("\ufffc", " ").replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", s).strip().lower()


def quoted(goal: str) -> list[str]:
    """The texts the user put in quotes: they must be on the page word for word. "letter to Rossi.docx" is where to save it."""
    out = []
    for line in (goal or "").split("\n"):
        if line.count('"') % 2:              # 5" or a lost one: what belongs together cannot be told
            line = line.replace('"', " ")
        end = 0
        for m in QUOTED.finditer(line):
            t = m[1] or m[2] or ""
            if 12 <= len(t) <= 600 and not FILE_NAME.fullmatch(t.strip()) and not MENTIONED.search(line[end:m.start()]):
                out.append(t)
            end = m.end()
    return out


def whole(e) -> str:
    """All of what is in this box: the list of elements holds only its beginning."""
    v = e.value or ""
    if len(v) >= 400 and e.acc is not None:
        from . import a11y
        full = a11y.full_text(e.acc)
        return full if full and "\ufffc" not in full else v
    return v


def boxes(elements, win=None) -> list:
    """The text boxes of a web page, top to bottom, without search, address and chat fields."""
    out = [e for e in elements if e.role == "entry" and getattr(e, "page", False) and (win is None or e.win == win)
           and not SKIP.search(e.name or "")]
    return sorted(out, key=lambda e: (e.box[1], e.box[0]))


def rows(elements, win=None) -> list[list]:
    """Boxes of the same kind (same name) when there are two or more of them: a thread, a list of answers."""
    by: dict[str, list] = {}
    for e in boxes(elements, win):
        by.setdefault(norm(e.name), []).append(e)
    return [g for g in by.values() if len(g) >= 2]


def short(s: str, n: int = 60) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[:n - 3] + "..."


def differences(elements, want: list[str] | None = None, exact: bool = False, win=None) -> list[str]:
    """What is still different from the finished result. Empty list = ready to go out.
    want: texts that must be on the page; exact: they are ALL the boxes of the row, in this order."""
    out = []
    every = boxes(elements, win)
    values = [norm(whole(e)) for e in every]
    want = [w for w in (want or []) if norm(w)]
    for i, w in enumerate(want):
        n = sum(norm(w) in v for v in values)
        label = f"post {i + 1}" if exact else "the text"
        if n == 0:
            out.append(f"{label} {short(w)!r} is not on the page")
        elif n > 1:
            out.append(f"{label} {short(w)!r} is there {n} times")
    for g in rows(elements, win):
        for k, e in enumerate(g, 1):
            if not norm(e.value):
                out.append(f"box {k} of {len(g)} ({e.name or 'text box'!r}, id {e.id}) is empty: fill it or remove it")
        seen: dict[str, int] = {}
        for k, e in enumerate(g, 1):
            v = norm(e.value)
            if len(v) >= 15:
                if v in seen and not want:
                    out.append(f"boxes {seen[v]} and {k} hold the same text {short(e.value)!r}: remove one")
                seen.setdefault(v, k)
        if exact and want and any(norm(want[0]) in norm(e.value) for e in g):
            have = [norm(e.value) for e in g if norm(e.value)]
            extra = [e for e in g if norm(e.value) and not any(norm(w) in norm(e.value) for w in want)]
            for e in extra:
                out.append(f"box {g.index(e) + 1} holds text that is not one of the posts: {short(e.value)!r}")
            order = [next((i for i, w in enumerate(want) if norm(w) in v), -1) for v in have]
            order = [i for i in order if i >= 0]
            if order != sorted(order):
                out.append("the posts are not in the order asked for")
    return list(dict.fromkeys(out))
