"""What a step did, in a few words for the model: the elements on the screen before and after it are compared.

Without this a model that cannot see well repeats steps that already worked ("click Green" again and again), because
"clicked" says only that the mouse button went down."""
from __future__ import annotations

import re
from collections import Counter

FLAGS = {"checked": ("is now ticked", "is no longer ticked"), "selected": ("is now selected", "is no longer selected"),
         "expanded": ("is now open", "is now closed"), "disabled": ("cannot be used now", "can be used now")}
QUIET = ("frame", "window", "filler", "panel", "document web", "menu bar", "list area", "sheet")     # their titles are shown elsewhere


def _key(e) -> tuple:
    return e.role, e.name, e.value, _flags(e)


def _flags(e) -> frozenset:
    return frozenset(f for f in e.states & FLAGS.keys() if not (f == "checked" and "drop-down" in e.states))


def _what(e) -> str:
    return "drop-down" if "drop-down" in e.states else e.role


def _q(text: str, n: int = 45) -> str:
    text = " ".join((text or "").split())
    return repr(text if len(text) <= n else text[:n] + "…")


def _read_again(a, b) -> bool:
    """Words read from the picture: the same ones, read slightly differently this time."""
    return a.role == b.role == "seen text" and re.findall(r"\w\w+|\d", a.name.lower()) == re.findall(r"\w\w+|\d", b.name.lower())


def _near(a, b) -> bool:
    return abs(a.box[0] - b.box[0]) <= 6 and abs(a.box[1] - b.box[1]) <= 6


def printed(old: str, new: str, limit: int = 1500) -> str:
    """What was added to a terminal: kept in HISTORY, because the text itself scrolls away and the command would be run again.
    Nothing only if the terminal was really cleared."""
    old, new = old.rstrip(), new.rstrip()
    if old.endswith(new):
        return ""
    for n in (400, 150, 60):          # the end of the old text, found again; the top of it may have scrolled out
        tail = old[-n:]
        at = new.find(tail) if tail else -1     # the first place: too much is better than nothing when a command is repeated
        if at >= 0 and (at == 0 or new[at + len(tail):].strip()):     # only the prompt at the end is the same: all of it is new
            new = new[at + len(tail):]
            break
    new = new.strip()
    return new if len(new) <= limit else new[:limit // 2] + f"\n[... {len(new) - limit} characters left out ...]\n" + new[-limit // 2:]


def _rows(sheet: str) -> list[tuple[int, str, dict]]:
    """[(3, 'A=Ann | C=12', {'A': 'Ann', 'C': '12'})] of the text of a sheet."""
    found = re.findall(r"^row (\d+): (.+)$", sheet or "", re.M)
    return [(int(n), text, dict(c.split("=", 1) for c in re.split(r" \| (?=[A-Z]+=)", text) if "=" in c)) for n, text in found]


def _rank(cell: str):
    try:
        return 0, float(cell), ""
    except ValueError:
        return 1, 0.0, cell.casefold()


def sorted_now(old: str, new: str) -> str:
    """The same rows of a sheet in another order. Which way they run is said, too: a model that had sorted the wrong way round
    took the wrong order for a sort that had not worked, and did it all again. Empty if anything else happened."""
    was, now = _rows(old), _rows(new)
    if len(now) < 3 or [r[1] for r in was] == [r[1] for r in now] or Counter(r[1] for r in was) != Counter(r[1] for r in now):
        return ""
    runs = []
    for col in now[-1][2]:
        for skip in ((1, 0) if was[0] == now[0] else (0,)):       # headings stay where they are
            part, before = [r for r in now[skip:]], [r[2].get(col, "") for r in was[skip:]]
            cells = [r[2].get(col, "") for r in part]
            keys = [_rank(c) for c in cells]
            if len(set(cells)) > 1 and all(cells) and before != cells and keys in (sorted(keys), sorted(keys, reverse=True)):
                up, date = keys == sorted(keys), all(re.match(r"\d{4}-\d\d-\d\d", c) for c in cells)
                first = ("oldest" if up else "newest") + " date" if date else ("smallest" if up else "largest") + " number" if all(k[0] == 0 for k in keys) else ""
                runs.append(f"column {col} runs from {_q(cells[0], 30)} (row {part[0][0]}) to {_q(cells[-1], 30)} (row {part[-1][0]})" + (f", the {first} on top" if first else ""))
                break
    return "the rows of the sheet are in another order now" + (": " + ", ".join(runs[:3]) if runs else "")


def rows_gone(old: str, new: str) -> str:
    """Rows that were taken out of a sheet: a model that did not see that it had worked took out the next rows, too. Empty if anything else
    happened, or if only a part of the sheet can be read."""
    if any("[there is more" in x for x in (old, new)):
        return ""
    was, now = Counter(r[1] for r in _rows(old)), Counter(r[1] for r in _rows(new))
    gone, fresh = was - now, now - was
    if not gone or fresh or not now:
        return ""
    names = [_q(text, 60) for text in gone]
    n, left = sum(gone.values()), sum(now.values())
    return f"{n} row{'s are' if n > 1 else ' is'} gone from the sheet: {'; '.join(names[:8])}{f' and {len(names) - 8} more' if len(names) > 8 else ''}. {left} rows are left, with the headings"


def changes(old: list, new: list, limit: int = 4) -> str:
    """Like: toggle button 'Light Blue 2' now reads 'Green'; gone: 'Red', 'Blue' and 70 more. Empty if nothing changed."""
    old, new = ([e for e in x if e.role not in QUIET and "untrusted-instruction" not in e.states and (e.name or e.value)] for x in (old, new))
    have, had = Counter(map(_key, new)), Counter(map(_key, old))
    gone, fresh = [], []
    for side, other, out in ((old, have.copy(), gone), (new, had.copy(), fresh)):
        for e in side:
            if other[_key(e)] > 0:
                other[_key(e)] -= 1
            else:
                out.append(e)
    said = []
    for e in list(fresh):       # the same thing in the same place, with another text or state
        was = next((g for g in gone if g.role == e.role and (g.name == e.name or _near(g, e)) and (g.name != e.name or g.value != e.value or _flags(g) != _flags(e))), None)
        if was is None or (was.name != e.name and not _near(was, e)) or e.role in ("list item", "menu item", "table cell", "tree item", "static", "paragraph") and was.name != e.name:
            continue
        gone.remove(was), fresh.remove(e)
        if _read_again(was, e):
            continue
        pages = [re.fullmatch(r"(.+) \d+ of (\d+)", x.name or "") for x in (was, e)]
        if all(pages) and pages[0][2] != pages[1][2]:       # "Slide 4 of 5": a whole slide is gone, and that must not be the fifth thing said
            said.insert(0, f"there are {pages[1][2]} {pages[1][1].lower()}s now, before there were {pages[0][2]}")
        elif was.name != e.name:
            said.append(f"{_what(e)} {_q(was.name)} now reads {_q(e.name)}")
        elif was.value != e.value and e.role == "terminal":
            new_text = printed(was.value or "", e.value or "")
            said.append(f"the terminal now shows {new_text!r}" if new_text else "the terminal was cleared")
        elif was.value != e.value and len(e.value or "") > 120:
            said.append(f"the text in {_what(e)} {_q(e.name)} changed")
        elif was.value != e.value:
            said.append(f"{_what(e)} {_q(e.name)} now holds {_q(e.value)}" if e.value else f"{_what(e)} {_q(e.name)} is now empty")
        else:
            for f in sorted(_flags(was) ^ _flags(e)):
                words = ("is now on", "is now off") if f == "checked" and "button" in e.role and "radio" not in e.role else FLAGS[f]
                said.append(f"{_what(e)} {_q(e.name)} {words[f not in e.states]}")
    for e in new:       # words in a picture and shapes have the same name after they moved
        was = [o for o in old if o.role == e.role and o.name == e.name] if e.place and e.name else []
        if len(was) == 1 and not _near(was[0], e) and sum(n.role == e.role and n.name == e.name for n in new) == 1:
            dx, dy = e.center[0] - was[0].center[0], e.center[1] - was[0].center[1]
            said.append(f"{_q(e.name)} moved " + " and ".join(w for w in (("left" if dx < 0 else "right") if abs(dx) > 6 else "", ("up" if dy < 0 else "down") if abs(dy) > 6 else "") if w))
    extra = len(said) - limit
    said = said[:limit] + ([f"{extra} more changes of this kind"] if extra > 0 else [])
    for word, part in (("new", fresh), ("gone", gone)):
        names = list(dict.fromkeys(_q(e.name or e.value, 30) for e in part))
        if names:
            said.append(f"{word}: " + ", ".join(names[:limit]) + (f" and {len(names) - limit} more" if len(names) > limit else ""))
    return "; ".join(said)


HOLDS_TEXT = ("text", "entry", "editbar", "combo box", "spin button", "date editor", "paragraph", "heading", "shape", "static", "section", "table cell", "label", "seen text")
SAME = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"})


def landed(old: list, new: list, text: str) -> str:
    """Where text that was typed without naming a field stands now, e.g.: table cell 'A1', which now reads 'Total'. Empty if it cannot be told:
    nothing shows it, or it stood there before."""
    plain = lambda t: " ".join((t or "").translate(SAME).lower().split())  # noqa: E731
    want, end = plain(max(text.split("\n"), key=len)), r"(?!\w)"
    if len(want) > 60:          # cut between two words: half a word is never found as a word
        want, end = (want[:61].rsplit(" ", 1)[0], end) if " " in want[:61].strip() else (want[:60], "")
    if not want:
        return ""
    had = Counter((e.role, plain(e.name), plain(e.value)) for e in old)
    there = re.compile(r"(?<!\w)" + re.escape(want) + end).search         # "T1" is not in "cart12"
    found = []
    for i, e in enumerate(new):
        key = (e.role, plain(e.name), plain(e.value))
        if had[key] > 0:
            had[key] -= 1
        elif e.role in HOLDS_TEXT and "untrusted-instruction" not in e.states and (there(key[2]) or (there(key[1]) and not e.value)):
            found.append(i)
    found = [i for i in found if new[i].role != "seen text"] or found
    if len(found) != 1:         # a search box and the result it found: only the box is where it was typed
        found = [i for i in found if new[i].role in ("text", "entry", "editbar", "combo box", "spin button")]
    if len(found) != 1:
        return ""
    e, i = new[found[0]], found[0]
    now = _q(e.value or e.name, 80)
    if e.role in ("paragraph", "heading"):
        while i > 0 and new[i].role in ("paragraph", "heading"):
            i -= 1
        if new[i].role == "table cell" and new[i].name:
            return f"table cell {_q(new[i].name)}, which now reads {now}"
    if e.role == "seen text":
        return f"the place where one can read {now} now"
    return f"{e.role}{' ' + _q(e.name) if e.value and e.name else ''}, which now {'holds' if e.value else 'reads'} {now}"
