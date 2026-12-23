"""Finding and changing text: the part of the editor actions that needs no screen."""
from __future__ import annotations

import difflib
import re


def real_breaks(text: str, small_model: bool) -> str:
    """The small local model sometimes writes a line break as the two characters \\n. In a text that has real line breaks,
    or from any other model, they mean what they say: print("a\\nb"), C:\\new."""
    return text.replace("\\n", "\n") if small_model and "\n" not in text else text


def find_all(full: str, old: str) -> tuple[list[tuple[int, int]], str]:
    """Where `old` stands in `full`. Small models get spaces, line breaks and capitals slightly wrong,
    so try looser matches after the exact one. Returns the places and how they were found."""
    if not old.strip():
        return [], ""
    for how, pat, flags in (("exact", re.escape(old), 0),
                            ("without outer spaces", re.escape(old.strip()), 0),
                            ("line breaks", re.escape(old.strip().replace("\\n", "\n")), 0),
                            ("spacing", r"\s+".join(re.escape(w) for w in old.split()), 0),
                            ("capitals", r"\s+".join(re.escape(w) for w in old.split()), re.I)):
        hits = [m.span() for m in re.finditer(pat, full, flags)]
        if hits:
            return hits, how
    return [], ""


def whole_words(full: str, hits: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Of several places, keep those that are not inside a longer word, if there are any."""
    ok = [(a, b) for a, b in hits if not (a and full[a - 1].isalnum() and full[a].isalnum())
          and not (b < len(full) and full[b].isalnum() and full[b - 1].isalnum())]
    return ok or hits


def line_span(full: str, a: int, b: int) -> tuple[int, int] | None:
    """If full[a:b] is one or more complete lines: the span with their line break, so that deleting
    it leaves no empty line."""
    start = full.rfind("\n", 0, a) + 1
    end = full.find("\n", b)
    end = len(full) if end < 0 else end
    if full[b - 1:b] == "\n" and a < b:          # its line break was named along with it: the empty line behind it is not meant
        return None if full[start:a].strip() else (start, b)
    if full[start:a].strip() or full[b:end].strip():
        return None
    if end < len(full):
        return start, end + 1
    return (start - 1 if start else 0), end


def pick_option(options: list[str], want: str) -> int | None:
    """Which choice of a drop-down the model means; None if none or several fit."""
    def n(s):
        return " ".join(re.findall(r"\w+", s.lower()))
    w, opts = n(want), [n(o) for o in options]
    if not w:
        return None
    for fits in (lambda o: o == w, lambda o: o.startswith(w), lambda o: f" {w} " in f" {o} ", lambda o: o and f" {o} " in f" {w} ",
                 lambda o: o and set(w.split()) <= set(o.split())):
        hits = [i for i, o in enumerate(opts) if fits(o)]
        if len(hits) == 1:
            return hits[0]
    near = sorted(((difflib.SequenceMatcher(None, w, o).ratio(), i) for i, o in enumerate(opts)), reverse=True)[:2]      # one letter off
    return near[0][1] if near and near[0][0] > 0.95 and (len(near) < 2 or near[1][0] < 0.85) and re.findall(r"\d+", w) == re.findall(r"\d+", opts[near[0][1]]) else None


def closest_line(full: str, old: str) -> str:
    lines = [ln for ln in full.splitlines() if ln.strip()]
    near = difflib.get_close_matches(old.strip().splitlines()[0] if old.strip() else "", lines, 1, 0.4)
    return near[0] if near else ""


def line_changes(before: str, after: str) -> str:
    """What an edit did, line by line, so that the model need not guess it from its own words."""
    gone, new = [], []
    for ln in list(difflib.unified_diff(before.splitlines(), after.splitlines(), n=0, lineterm=""))[2:]:
        if ln[:1] in "+-" and ln[1:].strip():
            (gone if ln[0] == "-" else new).append(ln[1:].strip()[:100])
    parts = [f"{word}: " + " / ".join(map(repr, xs[:4])) + (f" and {len(xs) - 4} more" if len(xs) > 4 else "")
             for word, xs in (("Lines gone", gone), ("Lines new", new)) if xs]
    return "; ".join(parts) or "Only empty lines changed"


def to_append(full: str, text: str) -> str:
    """What to type at the very end so that `text` stands on its own line(s)."""
    text = text.strip("\n")
    return ("" if not full or full.endswith("\n") else "\n") + text + ("\n" if full.endswith("\n") else "")


KEEP_ORIGINAL = re.compile(
    r"\boriginal\b[^.]{0,60}\b(stay|stays|keep|as it is|as is|alone|untouched|unchanged|intact)|\b(keep|leave|don'?t (touch|change|overwrite))\b[^.]{0,30}\boriginal"
    r"|\bsave\b[^.]{0,40}\bas\s+(a\s+)?(new|separate|different|another)\b|\bsave (a|another) copy\b|\bunder (a|the) (new|different) name\b", re.I)


def keeps_original(goal: str) -> bool:
    """The user wants the result in a new file and the old file left alone."""
    return bool(KEEP_ORIGINAL.search(goal))
