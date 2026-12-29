"""The places a task names ("lines 2 to 13", "B1:E30", "slide 4"), held against the places that changed.

On 29 December 2026 the last check wrote down "lines 2-14 begin with 4 more spaces" under the wish "lines 2 to 13", and ticked it. A model reads over that, a
program does not. Only plain English wording and cell names are understood, and only while the numbers still mean the same as in GOAL (nothing was put in above).
In every other case nothing is said: a wrong remark here would talk somebody into spoiling good work."""
from __future__ import annotations

import re
from collections import Counter

FAR = 10 ** 6                     # "column D" goes down to here
ORDINAL = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)}
COUNT = {w: i for i, w in enumerate("two three four five six seven eight nine ten".split(), 2)}
_TO = r"(?:to|through|thru|until|till|up to|[-–—])"
_AND = r"(?:,\s*and\b|,|and\b|&)"
_THING = r"(?!\s*(?:more|new|empty|blank|extra|spaces?|tabs?|characters?|letters?|words?|digits?|points?|pt|px|cm|mm|%|times|copies|cells?|columns?|items?|percent|minutes?|hours?|days?|people)\b)"
# a place that is only a landmark, or the exception: then GOAL means other places than those it names
_BESIDE = re.compile(r"\b(?:after|before|behind|below|above|under|underneath|beneath|beyond|past|following|preceding|next to|beside|in front of|left of|right of|between|except|but|not|without|like|unlike|as|than|until|till|since|instead of)"
                     r"\s+(?:for\s+|on\s+|in\s+|of\s+|to\s+|from\s+|that\s+of\s+|those\s+(?:on|in|of)\s+)?(?:the\s+)?(?:cells?\s+|ones?\s+(?:on|in)\s+)?$", re.I)
_ONWARDS = re.compile(r"^\s*(?:on\b(?!\s+(?:the|slide|sheet|page|my|a|desktop)\b)|onwards?\b|down(?:wards?)?\b|(?:and|or)\s+(?:all\s+|everything\s+|the\s+(?:rest|ones?)\s+)?(?:below|after|above|later|earlier|down|up|following)\b|(?:to|until|till|through)\s+(?:the\s+)?(?:end|last|bottom)\b|of\s+(?:each|every|all|any)\b)", re.I)
_ORDER = re.compile(r"\b(?:sort\w*|reorder\w*|order(?:ed|ing)?|re-?arrang\w+|shuffl\w+|revers\w+|alphabeti\w+|mov(?:e|ed|es|ing)|swap\w*|exchang\w+|switch\s+(?:the\s+)?(?:places|positions|lines|rows|slides|round|around)|bring\w*|shift\w*)\b", re.I)
_OUT = re.compile(r"\b(?:delet\w+|remov\w+|tak(?:e|ing)\s+(?:\S+\s+){0,6}out|drop\w*|eras\w+|cut\w*|clear\w*|get\s+rid)\b", re.I)
_OVER = re.compile(r"\b(?:cop(?:y|ies|ied|ying)|mov(?:e|ed|es|ing)|transfer\w*|paste\w*|swap\w*|exchang\w+|compar\w+|link\w*)\b[^.;\n]*$", re.I)
_QUOTED = re.compile(r"\"[^\"\n]*\"|“[^”\n]*”|„[^“”\n]*[“”]|«[^»\n]*»|`[^`\n]*`|(?<![\w])'[^'\n]*'(?!\w)")
_REF = r"\$?[A-Z]{1,2}\$?[1-9]\d{0,5}"
_RANGE = re.compile(rf"(?<![\w.$'!-])(?:(\w+|'[^'\n]+')!)?({_REF})\s*(:|[-–—]|\bto\b|\bthrough\b|\bthru\b)\s*({_REF})(?!\w)")
_CELLS = re.compile(rf"\b[Cc]ells?\s+(?:no\.?\s*)?({_REF}(?:\s*(?:,\s*and|,|and|&|or)\s*{_REF})*)(?!\w)")
_CELL = re.compile(rf"(?<![\w.$'!:-])({_REF})(?![\w:!])")
_COLUMNS = re.compile(rf"\b[Cc]ol(?:umn)?s?\s+([A-Z]{{1,2}}(?:\s*(?:{_TO}|{_AND})\s*(?:[Cc]olumns?\s+)?[A-Z]{{1,2}}(?![\w'’]))*)(?![\w'’])")


NAMED = re.compile(r"\b(?:lines?|rows?|slides?)\b|\bcol(?:umn)?s?\s+[A-Z]{1,2}\b|(?<![\w.])\$?[A-Z]{1,2}\$?[1-9]\d{0,5}(?!\w)", re.I)          # only what has one of these can name a place


def _runs(numbers) -> list[list[int]]:
    out: list[list[int]] = []
    for n in sorted(set(numbers)):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def spans(numbers) -> str:
    """2, 3, 4, 9 -> "2-4, 9"."""
    said = [f"{a}-{b}" if b > a else f"{a}" for a, b in _runs(numbers)]
    return ", ".join(said[:12]) + (f" and {len(said) - 12} more place{'s' * (len(said) > 13)}" if len(said) > 12 else "")


def plain(goal: str) -> str:
    """GOAL without what stands in quotation marks: "line 5" may be the words that are to be written. And without "starting in row 2": that is no place, only its edge."""
    goal = re.sub(r"\b(?:start|begin|commenc)\w*\s+(?:in|at|with|from|on)\s+(?:the\s+)?(?:rows?|cells?|lines?|slides?)\s+[A-Z]{0,2}\d+\b", lambda m: " " * len(m[0]), goal, flags=re.I)
    return _QUOTED.sub(lambda m: " " * len(m[0]) if not re.fullmatch(r"'[^']+'", m[0]) or goal[m.end():m.end() + 1] != "!" else m[0], goal)


def quoted(goal: str) -> list[str]:
    """What GOAL puts between quotation marks, if it is not the name of a file: "replace 'Rose' by 'Dawn'", "remove the `duplicate` methods"."""
    some = [m[0][1:-1].strip() for m in _QUOTED.finditer(goal)]
    return [t for t in dict.fromkeys(some) if 2 <= len(t) <= 60 and re.search(r"\w", t) and not re.fullmatch(r"\S*\.[A-Za-z]\w{0,4}|[~/].*", t)][:5]


def anything(goal: str) -> bool:
    """Does GOAL name a place or words that a file can be held against?"""
    return bool(NAMED.search(goal) or quoted(goal))


def _numbers(text: str, unit: str) -> list[set[int]] | None:
    """"2 to 10, 12 and 14" -> [{2..10}, {12, 14}]. None if it makes no sense."""
    out, last, one = [], None, set()
    for m in re.finditer(rf"({_TO}|{_AND})?\s*(?:{unit}\s+)?(\d+)", text, re.I):
        n = int(m[2])
        if m[1] and re.fullmatch(_TO, m[1], re.I) and last is not None:
            if not last < n <= last + 20_000:
                return None
            one.discard(last)
            out.append(set(range(last, n + 1)))
            last = None
        else:
            one.add(n)
            last = n
    return out + ([one] if one else [])


def numbered(goal: str, unit: str, total: int) -> list[set[int]] | None:
    """The lines (rows, slides) that GOAL names, group by group. [] if it names none, None if its wording is not clear enough. unit: a pattern like "lines?"."""
    goal, out = plain(goal), []
    if re.search(rf"\b(?:every|each|all|any|odd|even|alternate)\s+(?:(?:the|of|other|single|second|third|fourth|fifth|\d+(?:st|nd|rd|th))\s+)*{unit}\b", goal, re.I) and re.search(rf"\b{unit}\s+\d", goal, re.I):
        return None
    found = [(m, m[1]) for m in re.finditer(rf"\b{unit}\s+(?:no\.?\s*|numbers?\s+|#\s*)?(\d{{1,6}}(?:\s*(?:{_TO}|{_AND})\s*(?:{unit}\s+)?\d{{1,6}}{_THING}(?![\w%]|[.:]\d|,\d{{3}}(?!\d)))*)(?![\w%]|[.:]\d|,\d{{3}}(?!\d))", goal, re.I)]
    for m, text in found:
        if _BESIDE.search(goal[:m.start()]) or _ONWARDS.search(goal[m.end():]) or re.match(r"\s*(?:[,;/&+–—-]|and\b|or\b|to\b)\s*\d", goal[m.end():]) or (groups := _numbers(text, unit)) is None:
            return None
        out += groups
    words = "|".join([*ORDINAL, "last"])
    for m in re.finditer(rf"\b((?:{words})(?:\s*{_AND}\s*(?:the\s+)?(?:{words}))*)(?:\s+({'|'.join(COUNT)}|\d+))?\s+{unit}\b(?!\s+\d)", goal, re.I):
        before = goal[:m.start()]
        if _BESIDE.search(before) or re.search(r"\b(?:every|each|a|an|another|one|and|&)\s+(?:the\s+)?$", before, re.I) or _ONWARDS.search(goal[m.end():]) or re.match(r"\s+(?:break|of\s+(?:the\s+)?(?:\w+\s+)?(?:paragraph|section|table|list|address|poem|verse|page|column|text))\b", goal[m.end():], re.I):
            return None
        some = [w.lower() for w in re.findall(rf"\b(?:{words})\b", m[1], re.I)]
        n = COUNT.get((m[2] or "").lower()) or (int(m[2]) if m[2] else 0)
        if n:
            if len(some) > 1 or some[0] not in ("first", "last") or n > total or total == FAR:
                return None
            out.append(set(range(1, n + 1)) if some[0] == "first" else set(range(total - n + 1, total + 1)))
        elif len(some) == 1 and m[0].endswith("s") or "last" in some and total == FAR:          # "the first lines": how many?
            return None
        else:
            out.append({ORDINAL.get(w) or total for w in some})
    out = [{n for n in g if 1 <= n <= total} for g in out]
    return [g for g in out if g]


def _col(s: str) -> int:
    n = 0
    for c in s:
        n = n * 26 + ord(c) - 64
    return n


def _at(ref: str) -> tuple[int, int]:
    m = re.fullmatch(r"\$?([A-Z]+)\$?(\d+)", ref)
    return _col(m[1]), int(m[2])


def region(goal: str, sheet: str = "") -> list[tuple[int, int, int, int, str]] | None:
    """The cells GOAL names, as (first column, first row, last column, last row, its own words). [] if it names none, None if that is not clear enough."""
    goal, out, used = plain(goal), [], []
    beside = lambda m: _BESIDE.search(goal[:m.start()])  # noqa: E731
    for m in _RANGE.finditer(goal):
        if beside(m):
            return None
        a, b = _at(m[2]), _at(m[4])
        used.append(m.span())
        if m[1] and sheet and m[1].strip("'").lower() != sheet.lower():
            continue
        if m[3] != ":" and (_OVER.search(goal[:m.start()]) or a[0] > b[0] or a[1] > b[1]):              # "copy B2 to B10" are two cells
            out += [(*a, *a, m[2]), (*b, *b, m[4])]
        else:
            out.append((min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]), f"{m[2]}:{m[4]}".replace("$", "")))
    if (named := list(_CELLS.finditer(goal))) or out:
        if any(map(beside, named)):
            return None
        for m in _CELL.finditer(goal):
            if not any(a <= m.start() < b for a, b in used):
                if beside(m):
                    return None
                out.append((*_at(m[1]), *_at(m[1]), m[1].replace("$", "")))
    for m in _COLUMNS.finditer(goal):
        if re.search(r"\b(?:by|according\s+to|based\s+on|depending\s+on|using|on|with|from|of)\s+(?:the\s+)?(?:\w+\s+in\s+)?$", goal[:m.start()], re.I):        # sorted by column B: that is not where something changes
            continue
        if beside(m):
            return None
        text = re.sub(rf"\s*{_AND}\s*I$", "", m[1]) if re.match(r"\s+[a-z]", goal[m.end():]) else m[1]           # "column B and I want ..."
        last = None
        for t in re.finditer(rf"({_TO}|{_AND})?\s*(?:[Cc]olumns?\s+)?\b([A-Z]{{1,2}})\b", text):
            c = _col(t[2])
            if t[1] and re.fullmatch(_TO, t[1]) and last is not None and last < c:
                out[-1] = (last, 1, c, FAR, f"columns {out[-1][4].split()[-1]}-{t[2]}")
            else:
                out.append((c, 1, c, FAR, f"column {t[2]}"))
            last = c
    rows = numbered(goal, "rows?", FAR) if re.search(r"\brows?\s+(?:no\.?\s*|numbers?\s+|#\s*)?\d", goal, re.I) else []
    if rows is None:
        return None
    return out + [(1, a, FAR, b, f"row{'s' * (b > a)} {a}" + f"-{b}" * (b > a)) for g in rows for a, b in _runs(g)]


def _s(some) -> str:
    return "s" * (len(some) != 1)


def against_numbers(goal: str, unit: str, a: list[str], b: list[str], look: set[int] = frozenset()) -> str:
    """unit: "line", "row" or "slide". a, b: what stands in each of them, before and now. look: numbers of those that changed only in how they look."""
    groups = numbered(goal, unit + "s?", len(a))
    if not groups:
        return ""
    names = set().union(*groups)
    x, y = ([re.sub(r"\s+", " ", t).strip() for t in side] for side in (a, b))
    other_order = _ORDER.search(goal) is not None
    if len(a) == len(b):
        if Counter(x) != Counter(y) and sum(p != q for p, q in zip(x, y)) != (Counter(x) - Counter(y)).total() or Counter(x) == Counter(y) and x != y and other_order and not re.search(r"\b(?:sort|swap|exchang)", goal, re.I):
            return ""                              # one came and another went, or something moved: the numbers in GOAL may mean the time before or after
        did, as_well, left_word = {i for i, (p, q) in enumerate(zip(a, b), 1) if p != q} | set(look), "Changed as well", "Not changed"
    elif len(b) < len(a):
        if [t for i, t in enumerate(a, 1) if i not in names] == b:
            return ""                              # exactly those are gone
        did, j = set(), 0
        for i, t in enumerate(a, 1):               # b must be a without some of its lines
            if j < len(b) and t == b[j]:
                j += 1
            else:
                did.add(i)
        if j < len(b) or len(did) != len(a) - len(b):
            return ""
        as_well, left_word = "Taken out as well", "Still there"
    else:
        return ""
    if not did:
        return ""
    head = f"GOAL names {unit}{_s(names)} {spans(names)}."
    inside, outside = did & names, did - names
    if not inside:
        if len(outside) > max(2, len(names)) or other_order or len(a) != len(b) and not _OUT.search(goal):
            return ""
        return f"{head} Nothing changed there; changed: {unit}{_s(outside)} {spans(outside)}." if len(a) == len(b) else f"{head} Still there: {unit}{_s(names)} {spans(names)}. Taken out: {unit}{_s(outside)} {spans(outside)}."
    out = []
    if len(outside) <= len(inside):
        if outside:
            out.append(f"{as_well}: {unit}{_s(outside)} {spans(outside)}.")
        left = {n for g in groups if len(g) > 1 and 2 * len(g & did) >= len(g) for n in g - did if a[n - 1].strip()}
        if left and not (other_order and len(a) == len(b)):
            out.append(f"{left_word}: {unit}{_s(left)} {spans(left)}.")
    return " ".join([head, *out]) if out else ""


def against_cells(goal: str, sheet: str, changed: set[tuple[int, int]], filled: set[tuple[int, int]], now: dict[int, dict[int, str]], areas) -> str:
    """changed, filled (they were empty before): (column, row), counted from 1. now: row -> column (from 0) -> what stands there. areas: writes cells as "D2:D5"."""
    where = region(goal, sheet)
    if not where or not changed:
        return ""
    within = lambda x, w: w[0] <= x[0] <= w[2] and w[1] <= x[1] <= w[3]  # noqa: E731
    outside = {x for x in changed if not any(within(x, w) for w in where)}
    if len(outside) > len(changed) - len(outside) or _ORDER.search(goal) and all(w[3] == FAR for w in where):       # most of it is somewhere else: then GOAL only names where the
        return ""                                                                                                    # numbers come from. And who sorts column A moves the rows
    out = [f"Changed as well: {areas(outside)}."] if outside else []
    for w in where:
        size = (w[2] - w[0] + 1) * (w[3] - w[1] + 1)
        if size > 20_000:
            continue
        shows = lambda x: str(now.get(x[1], {}).get(x[0] - 1, "")).strip()  # noqa: E731
        every = {(c, r) for r in range(w[1], w[3] + 1) for c in range(w[0], w[2] + 1)}
        if (n := len(every & filled)) > 2 and 0 < len(empty := {x for x in every if not shows(x)}) < n:           # A2:B2 merged into one cell: then B2 stays empty for good
            out.append(f"Still empty in {w[4]}: {areas(empty)}.")
        if not _ORDER.search(goal) and (n := len(every & changed)) > 4 and 0 < len(same := {x for x in every - changed if shows(x)}) <= max(1, n // 5):       # it may have been right before: its words say it
            out.append(f"Not changed in {w[4]}: " + ", ".join(f"{areas({x})} ({shows(x)[:60]!r})" for x in sorted(same)[:4]) + (f" and {len(same) - 4} more" if len(same) > 4 else "") + ".")
    return " ".join([f"GOAL names {', '.join(dict.fromkeys(w[4] for w in where))}.", *out]) if out else ""
