"""Text of several lines, typed into a box that helps along: GitHub's editor begins the next line of a list with "- " by itself, a
code editor repeats the indentation. Typed as it stands, every such line would have its beginning twice."""
from __future__ import annotations

import re
import time

BEGINS = re.compile(r"[ \t]*(?:(?:[-*+•]|\d{1,3}[.)])[ \t]+(?:\[[ xX]\][ \t]+)?|>[ \t]?)|[ \t]+")      # what an editor may repeat


def _even(s: str) -> str:
    return s.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")


def pieces(text: str) -> list[str]:
    """Cut after every line after which an editor may write something by itself."""
    out, rest = [], ""
    for line in text.splitlines(keepends=True):
        rest += line
        if line.endswith("\n") and BEGINS.match(line):
            out.append(rest)
            rest = ""
    return out + [rest] if rest else out


MOST = 6.0          # seconds a browser may take to catch up with what was typed


def put(text: str, write, read, key, wait: float = 0.3) -> int:
    """write(text): types it, and returns how many characters. read(): what is in the box now, or None. key(name).
    Returns how many characters of the text are there."""
    todo, done = pieces(text), 0
    if len(todo) < 2 and not (todo and todo[0].endswith("\n") and BEGINS.match(todo[0].splitlines()[-1])) or (old := read()) is None:
        return write(text)
    old = _even(old).replace("\t", " ")
    skip, behind = 0, None                   # behind: what stands after the place where it is typed
    for piece in todo:
        n = write(piece[skip:])
        if n < len(piece) - skip:
            return done + skip + n
        done += len(piece)
        skip = 0
        if not piece.endswith("\n") or behind == "?":
            continue
        have, extra, t0 = text[:done].replace("\t", " "), None, time.monotonic()
        last, end = None, t0 + MOST
        while time.monotonic() - t0 < wait and time.monotonic() < end:      # the box tells about it a moment later
            now = _even(read() or "").replace("\t", " ")
            if now != last:                      # it is still catching up
                last, t0 = now, time.monotonic()
            at = now.rfind(have)
            if at >= 0:
                after = now[at + len(have):]
                m = BEGINS.match(after)
                new, k = m[0] if m else "", len(now) - len(old) - len(have)
                if behind is None and 0 <= k < len(new) and (after != new or old.endswith(after)):
                    new = after[:k]          # what stood behind it before begins like a line of a list, too
                if behind is None and new and time.monotonic() - t0 < 0.08:
                    time.sleep(0.02)
                    continue
                if behind is not None:
                    new = after[:len(after) - len(behind)] if after.endswith(behind) else "?"
                extra = new if not new or BEGINS.fullmatch(new) else None
                if extra is not None:
                    behind = after[len(extra):] if behind is None else behind
                    if extra or time.monotonic() - t0 > 0.06:
                        break
            time.sleep(0.02)
        if extra is None:                        # it cannot be followed here: the rest as it is
            behind = "?"
        elif extra:
            if text[done:].replace("\t", " ").startswith(extra):
                skip = len(extra)
            else:
                for _ in extra:
                    key("BackSpace")
    return done


def settled(read, wait: float = 0.3) -> str | None:
    """What is in the box once it has caught up."""
    last, t0, end = read(), time.monotonic(), time.monotonic() + MOST
    while time.monotonic() - t0 < wait and time.monotonic() < end:
        time.sleep(0.03)
        if (now := read()) != last:
            last, t0 = now, time.monotonic()
    return last


def wrong(text: str, now: str | None) -> str:
    """Which line of the text is not in the box as it was meant ("" if all are, or if the box does not tell)."""
    if now is None:
        return ""
    flat = lambda s: "\n".join(" ".join(x.split()) for x in _even(s).split("\n") if x.strip())      # noqa: E731
    want, have = flat(text), flat(now)
    if not have or want in have:
        return ""
    lines = have.split("\n")
    bad = next((x for x in want.split("\n") if x not in lines), None)
    if bad is None:
        return "its lines are there, but not one after the other"
    near = next((x for x in lines if bad in x), None) or next((x for x in lines if x[:12] == bad[:12]), None)
    return f"the line {bad[:80]!r} " + (f"reads {near[:90]!r}" if near else "is missing")
