"""What a task changed in the user's files, told the way a person would tell it: "moved 12 files to Taxes", "changed budget.xlsx",
and then exactly what: word by word in a text or a Word file, cell by cell in a spreadsheet, both versions of a picture.
Every change can be put back alone.

It compares the copy made before the task (rewind.py) with the files as they are now. No model is asked: the answer to "what did
you change?" comes at once, and from the disk, not from what somebody remembers."""
from __future__ import annotations

import bisect
import difflib
import functools
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import osp, reading
from .osp import os, shown
from .rewind import _above

MOST = 400                # lines of one file's difference that are kept
LONG = 20_000             # lines: a stretch longer than this that is different from its first to its last line is not compared line by line
SHORT = 1_500             # lines of both texts together: up to here difflib searches at once
WORK = 2_000_000          # pairs of equal lines that it would look at in a search: about half a second
ROWS = 50_000             # rows of a table, and
LOOK = 30_000_000         # bytes of a text, that are compared: a change below them is told, but not shown
NEAR = 0.5                # how alike two lines must be to be one line that was changed
AROUND = 1                # unchanged lines shown before and after a change
PREVIEW = 30              # lines shown of a new file
KINDS = ("edited", "new", "moved", "renamed", "trashed", "gone")


@dataclass
class Line:
    """One line of a difference. parts: (text, mark), mark "-" was there, "+" is there now, "" both. at: "line 12", "Costs B4"."""
    parts: list = field(default_factory=list)
    at: str = ""

    @property
    def changed(self) -> bool:
        return any(m for _, m in self.parts)

    def text(self) -> str:
        """For a terminal, and for tests: [-was-]{+is now+}."""
        return "".join(f"[-{t}-]" if m == "-" else f"{{+{t}+}}" if m == "+" else t for t, m in self.parts)


@dataclass
class Difference:
    lines: list[Line] = field(default_factory=list)
    more: int = 0                         # changed lines that did not fit
    pictures: tuple = ()                  # (before, now), either may be None
    note: str = ""                        # why there are no lines, or what they are

    def count(self) -> int:
        return sum(x.changed for x in self.lines) + self.more


@dataclass
class Change:
    kind: str                             # one of KINDS
    root: str
    path: str                             # inside root; after a move: where it is now
    was_root: str = ""                    # after a move: where it was
    was: str = ""
    folder: bool = False
    inside: int = 0                       # files in a folder that came or went as a whole
    before: Path | None = None            # the copy made before the task
    now: Path | None = None
    later: bool = False                   # somebody changed it again after the task: then it is not put back
    lost: bool = False                    # it was too large for the copy, or could not be read: what stood in it cannot come back

    @property
    def name(self) -> str:
        return shown(os.path.basename(self.path))

    @property
    def full(self) -> str:
        return os.path.join(self.root, *self.path.split("/"))

    @property
    def from_where(self) -> str:
        return _place(self.was_root, self.was) if self.was else ""

    def places(self) -> list[tuple[str, str]]:
        """(root, path) of all that has to do with it: where it is, and where it was."""
        return [(self.root, self.path)] + ([(self.was_root, self.was)] if self.was else [])

    @property
    def where(self) -> str:
        """The folder it is in: "Documents/Taxes"."""
        return _place(self.root, self.path)

    def words(self) -> str:
        """"moved report.pdf to Documents/Taxes"."""
        n, old = self.name, shown(os.path.basename(self.was))
        more = f" with {_many(self.inside, 'file')} in it" if self.inside else ""
        kind = "the folder " if self.folder else ""
        return {"new": f"made {kind}{n}{more}", "edited": f"changed {n}", "renamed": f"renamed {kind}{old} to {n}",
                "moved": f"moved {kind}{old} to {self.where}" + (f" as {n}" if old != n else ""),
                "trashed": f"put {kind}{n}{more} in the trash", "gone": f"deleted {kind}{n}{more}"}[self.kind]


def _place(root: str, path: str) -> str:
    return shown("/".join(p for p in (os.path.basename(root), os.path.dirname(path)) if p))


def _many(n: int, what: str) -> str:
    return f"{n:,} {what}{'s' * (n != 1)}"


# ---------------- which files ----------------
def gather(rw, n: int = 0) -> list[Change]:
    """What this task changed and what is still so. A file that went to another folder is one change, not two, and a folder
    that came or went is one change with everything in it. What somebody changed only after the task is not in it."""
    if n >= len(rw.snaps):
        return []
    ended, copies = rw.ended(), {r["root"]: Path(r["path"]) for r in rw.snaps[n]["roots"] if "path" in r}
    items = [c for c in rw.changes(n) if ended is None or c["root"] + "\0" + c["path"].rstrip("/") in ended]
    came, went, edited = ([(c["root"], c["path"]) for c in items if c["change"] == k] for k in ("added", "removed", "modified"))
    lost, moves = {(c["root"], c["path"]) for c in items if c.get("unsaved")}, rw.moves(items, n)

    def made(kind: str, new: tuple, old: tuple | None = None, inside: int = 0) -> Change:
        root, path = new[0], new[1].rstrip("/")
        c = Change(kind, root, path, old[0] if old else "", old[1].rstrip("/") if old else "", new[1].endswith("/"), inside)
        was = copies[old[0]] / c.was if old else copies[root] / path
        c.before, c.now = (p if os.path.lexists(p) else None for p in (was, Path(root) / path))
        c.later = ended is not None and any(rw._since_end(r, p) for r, p in c.places())
        c.lost = old is None and new in lost
        return c
    out, binned = [], {osp.slashes(p): spot for p, spot in rw.binned.items()}        # Windows: C:/x and C:\\x are one file
    for old, new in moves:
        same = old[0] == new[0] and os.path.dirname(old[1].rstrip("/")) == os.path.dirname(new[1].rstrip("/"))
        out.append(made("renamed" if same else "moved", new, old, _files_in(copies[old[0]] / old[1]) if old[1].endswith("/") else 0))
    for kind, some, told in (("new", came, {b for _, b in moves}), ("gone", went, {a for a, _ in moves})):
        rest = [x for x in some if x not in told and _outermost(x, told) is None]
        folders = {x for x in rest if x[1].endswith("/")}
        top = {x: _outermost(x, folders) for x in rest}
        inside = Counter(f for x, f in top.items() if f and not x[1].endswith("/"))
        for x in rest:
            if top[x]:                    # its folder tells it
                continue
            c = made(kind, x, inside=inside[x])
            spot = binned.get(osp.slashes(c.full)) if kind == "gone" else None
            if spot and os.path.lexists(spot):
                c.kind, c.lost = "trashed", False
            out.append(c)
    out += [made("edited", x) for x in edited if not x[1].endswith("/")]
    return sorted(out, key=lambda c: (KINDS.index(c.kind), c.root, _by_number(c.path)))


def _outermost(x: tuple[str, str], folders: set[tuple[str, str]]) -> tuple[str, str] | None:
    """Of these folders the outermost one that x lies in."""
    return next((f for f in ((x[0], p + "/") for p in reversed([*_above(x[1].rstrip("/"))])) if f in folders), None)


def _in(x: tuple[str, str], y: tuple[str, str]) -> bool:
    """Is x this very thing, or inside this folder?"""
    return x[0] == y[0] and (x[1] == y[1] or y[1].endswith("/") and x[1].startswith(y[1]))


def _files_in(folder: Path) -> int:
    return sum(len(files) for _, _, files in os.walk(folder))


def _by_number(name: str) -> list:
    """photo 2 before photo 10."""
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"(\d+)", name.lower()) if p]


# ---------------- what is different in one of them ----------------
def difference(c: Change, most: int = MOST) -> Difference:
    """What a person would want to see of this change. Never an error: one damaged file must not take the others along."""
    if c.folder or c.was:
        return Difference(note=f"It was in {c.from_where}." if c.kind == "moved" else "")
    if c.lost:
        return Difference(note="It was too large to be saved before the task, or could not be read. What stood in it cannot be put back from here.")
    old, new = (c.before, c.now) if c.kind == "edited" else (None, c.now) if c.kind == "new" else (c.before, None)
    if not old and not new:
        return Difference(note="It is no longer there.")
    if (new or old).is_symlink():
        return Difference(note=" → ".join(f"A link to {shown(os.readlink(p))}" if p.is_symlink() else _size(p) for p in (old, new) if p) + ".")
    if (new or old).suffix.lower() in reading.PICTURES:
        return Difference(pictures=(old, new), note=_picture_note(old, new))
    try:
        return _compared(old, new, most)
    except Exception as e:  # noqa: BLE001  a file with a password, half of a file, a link that leads nowhere
        sizes = " → ".join(_size(p) for p in (old, new) if p)
        why = f"{e}" if isinstance(e, reading.Unreadable) else "it could not be read"
        return Difference(note=f"{sizes}. The difference cannot be shown here: {why}.")


def _compared(old: Path | None, new: Path | None, most: int) -> Difference:
    kind, some = (new or old).suffix.lower(), [p for p in (old, new) if p]
    try:
        a, b = (reading.cells(str(p), ROWS, LOOK) if p and os.path.getsize(p) else {} for p in (old, new))
        if a is not None and b is not None and (a or b):
            return _cut(list(_tables(a, b, kind in (".csv", ".tsv"))), most, "" if not old or not new else
                        f"The first {ROWS:,} rows are the same as before; the change is below them." if any(len(s) >= ROWS for x in (a, b) for s in x.values()) else
                        "The cells show the same as before; how they look, or something else in the file, was changed.")
    except Exception:  # noqa: BLE001
        if kind not in (".csv", ".tsv"):
            raise                             # a table that is none after all: then line by line
    if old and new and kind in reading.OFFICE and not same_program(old, new):
        from . import office
        a, b = (office.words(str(p)) for p in (old, new))
        return _cut(list(_texts([t for *_, t in a], [t for *_, t in b], [[f"{what} {n}" for what, n, _ in side] for side in (a, b)])), most,
                    "The words are the same as before; how they look, or something else in the file, was changed.")
    a, b = ([] if p is None else _lines(p) for p in (old, new))
    if old is None or new is None:
        lines = [Line([(t, "+" if old is None else "-")], f"line {i}") for i, t in enumerate((b or a)[:PREVIEW], 1)]
        return Difference([_short(x) for x in lines], max(0, len(b or a) - PREVIEW), note="" if lines else "It is empty.")
    if a == b and kind in (".html", ".htm", ".xhtml"):
        a, b = (reading._plain(str(p), LOOK)[0].splitlines() for p in some)        # the words of the page are the same: then its code
    i, j = _same_ends(a, b)
    if max(len(a), len(b)) - i - j > LONG:
        return Difference(note=f"{_many(len(a), 'line')} → {_many(len(b), 'line')}: too much of it is different to compare it here.")
    return _cut(list(_texts(a, b)), most, f"The first {LOOK // 1_000_000} MB are the same as before; the change is after them." if kind not in reading.READ and max(map(os.path.getsize, some)) > LOOK
                else "The words are the same as before; how they look, or something else in the file, was changed.")


def same_program(old: Path, new: Path) -> bool:
    """Were both versions of this document written by the same program? Another one names styles, sizes and fonts in its own way: a letter from Word that
    LibreOffice had only opened and saved seemed changed in every line."""
    from .office import program
    return bool(who := program(str(old))) and who == program(str(new))


def _lines(p: Path) -> list[str]:
    """The text of a file for comparing. A text document has its paragraphs numbered for the model: with the numbers, one new paragraph
    changed all that follow."""
    lines = reading.read(str(p), look=LOOK)[0].splitlines()
    return [re.sub(r"^\s*\d+\. ", "", x) for x in lines] if p.suffix.lower() in reading.OFFICE else lines


def _size(p: Path) -> str:
    n = p.lstat().st_size
    return f"{n} bytes" if n < 1000 else f"{n / 1000:.0f} KB" if n < 1_000_000 else f"{n / 1e6:.1f} MB"


def _picture_note(old: Path | None, new: Path | None) -> str:
    def one(p):
        try:
            from PIL import Image
            with Image.open(p, formats=reading.FORMATS) as im:
                return f"{im.size[0]} × {im.size[1]}, {_size(p)}"
        except Exception:  # noqa: BLE001  a damaged picture is still a file with a size
            return _size(p)
    return " → ".join(one(p) for p in (old, new) if p)


def _cut(lines: list[Line], most: int, same: str) -> Difference:
    n = sum(x.changed for x in lines)
    return Difference([_short(x) for x in lines[:most]], sum(x.changed for x in lines[most:]), note="" if n else same)


def _short(line: Line, near: int = 60, most: int = 400) -> Line:
    """Of a very long line (a file without line breaks) only what changed and a little around it."""
    if sum(len(t) for t, _ in line.parts) <= most:
        return line
    out, last = [], len(line.parts) - 1
    for i, (t, mark) in enumerate(line.parts):
        if mark or last == 0:
            t = t[:most // 2] + "…" if len(t) > most // 2 else t
        else:
            head, tail = t[:near] if i else "", t[-near:] if i < last else ""
            t = head + " … " + tail if len(t) > 2 * near + 5 else t
        out.append((t, mark))
        if len(out) > 40:
            out.append((" …", ""))
            break
    return Line(out, line.at)


def _same_ends(a: list, b: list) -> tuple[int, int]:
    """How many lines are the same at the beginning, and how many at the end."""
    i, few = 0, min(len(a), len(b))
    while i < few and a[i] == b[i]:
        i += 1
    j = 0
    while j < few - i and a[-1 - j] == b[-1 - j]:
        j += 1
    return i, j


def _in_place(a: list, b: list) -> list[int] | None:
    """Where two texts of the same length differ, if every line that differs from the one at the same place is found nowhere in the other text: nothing was moved."""
    if len(a) != len(b):
        return None
    apart = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    return apart if len(apart) == (Counter(a) - Counter(b)).total() else None


def _blocks(a: list, b: list):
    """difflib's list of what to do, but what is the same at both ends is set aside first: most of a long file. And if nothing was moved, the places already are
    the answer (difflib needed 8 s for 20,000 lines of which every seventh was changed)."""
    if (apart := _in_place(a, b)) is not None:
        k = n = 0
        while n < len(apart):
            i = e = apart[n]
            while n < len(apart) and apart[n] == e:
                n, e = n + 1, e + 1
            if i > k:
                yield "equal", k, i, k, i
            yield "replace", i, e, i, e
            k = e
        if k < len(a):
            yield "equal", k, len(a), k, len(a)
        return
    i, j = _same_ends(a, b)
    if i:
        yield "equal", 0, i, 0, i
    if holes := _holes(a, b, i, j):
        yield from _around(a, b, holes)
    else:                                        # autojunk leaves out lines that stand there often: quick, but in a file full of "}," or "yes" it told eight times as many changes as there were
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a[i:len(a) - j], b[i:len(b) - j], autojunk=_work(a, b) > WORK).get_opcodes():
            yield tag, i + i1, i + i2, i + j1, i + j2
    if j:
        yield "equal", len(a) - j, len(a), len(b) - j, len(b)


def _holes(a: list, b: list, i: int, j: int) -> list[tuple[int, int, int, int]]:
    """A long text, the same up to i and in the last j lines: the lines that stand exactly once in both texts, in the same order, are fixed points (Bram
    Cohen's "patience diff"). What lies between them is all that is left to search. [] if the text is short, or has no such lines."""
    if len(a) + len(b) - 2 * (i + j) <= SHORT:
        return []
    many, there = Counter(a), Counter(b)
    at = {t: n for n, t in enumerate(b) if there[t] == 1}
    pairs = [(n, at[t]) for n, t in enumerate(a[i:len(a) - j], i) if many[t] == 1 and t in at]
    ends, last, back = [], [], []                # the longest row of pairs that goes on in both texts
    for n, (_, y) in enumerate(pairs):
        k = bisect.bisect_left(ends, y)
        back.append(last[k - 1] if k else -1)
        ends[k:k + 1], last[k:k + 1] = [y], [n]
    out, n, (x2, y2) = [], last[-1] if last else -1, (len(a) - j, len(b) - j)
    if n < 0:
        return []
    while n >= 0:
        x, y = pairs[n]
        out.append((x + 1, x2, y + 1, y2))
        x2, y2, n = x, y, back[n]
    return [(i, x2, i, y2), *out[::-1]]


def _around(a: list, b: list, holes: list[tuple[int, int, int, int]]):
    """difflib's list, hole by hole; one line that is the same lies between two holes."""
    x, y = holes[0][0], holes[0][2]              # from here on: the same, and not told yet
    for i1, i2, j1, j2 in holes:
        for tag, p1, p2, q1, q2 in _blocks(a[i1:i2], b[j1:j2]) if i2 > i1 and j2 > j1 else [("insert" if i2 == i1 else "delete", 0, i2 - i1, 0, j2 - j1)] if i2 > i1 or j2 > j1 else ():
            if tag != "equal":
                if i1 + p1 > x:
                    yield "equal", x, i1 + p1, y, j1 + q1
                yield tag, i1 + p1, i1 + p2, j1 + q1, j1 + q2
                x, y = i1 + p2, j1 + q2
    if holes[-1][1] > x:
        yield "equal", x, holes[-1][1], y, holes[-1][3]


def _work(a: list, b: list) -> int:
    many = Counter(b)
    return sum(n * many[t] for t, n in Counter(a).items() if t in many)


def work(a: list, b: list) -> int:
    """How much is there to search to compare these two texts? In pairs of equal lines (see WORK)."""
    if _in_place(a, b) is not None:
        return 0
    i, j = _same_ends(a, b)
    if min(len(a), len(b)) == i + j:             # one piece came or went: no search
        return 0
    if holes := _holes(a, b, i, j):
        return sum(work(a[i1:i2], b[j1:j2]) for i1, i2, j1, j2 in holes)
    return _work(a[i:len(a) - j], b[i:len(b) - j])


def _paired(a: list, b: list, alike) -> list[tuple[int | None, int | None]]:
    """Which line of a changed block became which: in order, and the most alike ones together."""
    n, m = len(a), len(b)
    if n * m > 10_000:                    # too many to try all: the first with the first
        return [x for i in range(max(n, m)) for x in ([(i, i)] if i < min(n, m) and alike(a[i], b[i]) >= NEAR else
                                                      [(i, None)] * (i < n) + [(None, i)] * (i < m))]
    like = [[s if (s := alike(x, y)) >= NEAR else 0.0 for y in b] for x in a]
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            best[i][j] = max(best[i + 1][j], best[i][j + 1], like[i][j] and like[i][j] + best[i + 1][j + 1])
    out, i, j = [], 0, 0
    while i < n or j < m:
        if i < n and j < m and like[i][j] and best[i][j] == like[i][j] + best[i + 1][j + 1]:
            out.append((i, j))
            i, j = i + 1, j + 1
        elif i < n and (j >= m or best[i][j] == best[i + 1][j]):
            out.append((i, None))
            i += 1
        else:
            out.append((None, j))
            j += 1
    return out


WORDS = re.compile(r"\w+|\s+|[^\w\s]")


@functools.lru_cache(maxsize=512)
def _bag(x: str) -> Counter:
    return Counter(re.findall(r"\w+", x.lower()))


def _alike(x: str, y: str) -> float:
    p, q = _bag(x), _bag(y)
    if not p or not q:
        return difflib.SequenceMatcher(None, x, y).ratio()
    return 2 * sum((p & q).values()) / (sum(p.values()) + sum(q.values()))


def in_words(x: str, y: str) -> list[tuple[str, str]]:
    """One line that became another: the parts that stayed, went and came, in whole words."""
    p, q, steps = WORDS.findall(x), WORDS.findall(y), []
    i, j = _same_ends(p, q)
    if max(len(p), len(q)) - i - j > 3000:       # a file without line breaks: only its beginning is shown anyway
        parts = ("".join(p[:i]), ""), ("".join(p[i:len(p) - j]), "-"), ("".join(q[i:len(q) - j]), "+"), ("".join(p[len(p) - j:]), "")
        return [x for x in parts if x[0]]
    for tag, i1, i2, j1, j2 in _blocks(p, q):
        steps.append(["".join(p[i1:i2]), "".join(q[j1:j2]), tag == "equal"])
    for k in range(1, len(steps) - 1):    # "the quick" -> "a slow" and not "the" -> "a", "quick" -> "slow"
        if steps[k][2] and not steps[k][0].strip() and not steps[k - 1][2] and not steps[k + 1][2]:
            steps[k][2] = False
    out: list[list] = []
    for was, now, same in steps:
        if same:
            out.append([was, "", True])
        elif out and not out[-1][2]:
            out[-1][0] += was
            out[-1][1] += now
        else:
            out.append([was, now, False])
    return [part for was, now, same in out for part in ([(was, "")] if same else [(was, "-"), (now, "+")]) if part[0]]


def _texts(a: list[str], b: list[str], places: list | None = None):
    """places: where each line stands, before and now, if "line 12" says nothing."""
    p, q = places or ([f"line {i + 1}" for i in range(len(x))] for x in (a, b))
    blocks = list(_blocks(a, b))
    for k, (tag, i1, i2, j1, j2) in enumerate(blocks):
        if tag == "equal":                # only what stands next to a change
            near = [*(range(j1, min(j2, j1 + AROUND)) if k else ()), *(range(max(j1, j2 - AROUND), j2) if k < len(blocks) - 1 else ())]
            yield from (Line([(b[j], "")], q[j]) for j in sorted(set(near)) if b[j].strip())
            continue
        for i, j in _paired(a[i1:i2], b[j1:j2], _alike):
            if i is None:
                yield Line([(b[j1 + j], "+")], q[j1 + j])
            elif j is None:
                yield Line([(a[i1 + i], "-")], p[i1 + i])
            else:
                yield Line(in_words(a[i1 + i], b[j1 + j]), q[j1 + j])


_CELL = re.compile(r"(?:(.*) )?\((=.*)\)|(=.*)", re.S)
_AMOUNT = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")


def cell_parts(text: str) -> tuple[str, str]:
    """"12 (=B2*3)" -> what a cell shows, and the formula behind it."""
    m = _CELL.fullmatch(text)
    return (m[1] or "", m[2] or m[3]) if m else (text, "")


def cell_key(text: str, row: int = 0, col: int = 0) -> tuple[str, str]:
    """What a cell holds, without the way in which one program or another writes it down: 0.1 and 0.10000000000000001, FALSE and FALSE(). Formulas as seen
    from their own row: =B2*C2 in row 2 is the same as =B3*C3 in row 3, after a row was put in above. With col (A is 1) from their own column as well: then all
    cells that a formula was pulled over hold the same."""
    def ref(m):
        return (m[1] + m[2] if m[1] or not col else f"[{reading._column(m[2]) + 1 - col}]") + (m[3] + m[4] if m[3] else f"[{int(m[4]) - row}]")
    shows, f = cell_parts(text)
    n = shows.removesuffix("%")
    if _AMOUNT.fullmatch(n):
        shows = f"{float(n):.9g}" + shows[len(n):]
    if f:
        f = "".join(x if x[:1] == '"' else re.sub(r"\s+|_xlfn\.|'|(?<=TRUE)\(\)|(?<=FALSE)\(\)", "", reading.CELL_IN.sub(ref, x).upper())
                    for x in re.split(r'("(?:[^"]|"")*")', f))
    return re.sub(r"\s+", " ", shows).strip(), f


def _tables(old: dict, new: dict, exact: bool = True):
    """Cell by cell. A row that was put in between is one new row, and not a change of everything below it. exact: what stands in a cell is what stands in the
    file (CSV); in the files of an office program only what it means counts."""
    key = (lambda t, r: t) if exact else cell_key
    for name in [*old, *(s for s in new if s not in old)]:
        a, b = ([(r, {c: t for c, t in row.items() if t}) for r, row in sorted((side.get(name) or {}).items())] for side in (old, new))
        a, b = ([x for x in rows if x[1]] for rows in (a, b))
        p, q = ([(r, {c: key(t, r) for c, t in row.items()}) for r, row in rows] for rows in (a, b))
        at = f"{name} " if name and len({*old, *new}) > 1 else ""
        if name not in new or name not in old:
            if name and old and new:
                yield Line([(f"the sheet {name}", "+" if name in new else "-")], "")
            if name not in new:
                continue
        for tag, i1, i2, j1, j2 in _blocks([tuple(sorted(c.items())) for _, c in p], [tuple(sorted(c.items())) for _, c in q]):
            if tag == "equal":
                continue
            for i, j in _paired(p[i1:i2], q[j1:j2], _rows_alike):
                if i is not None and j is not None:
                    was, now = a[i1 + i][1], b[j1 + j]
                    for c in sorted({*was, *now[1]}):
                        x, y = was.get(c, ""), now[1].get(c, "")
                        if p[i1 + i][1].get(c) != q[j1 + j][1].get(c):
                            yield Line([p for p in ((x, "-"), (y, "+")) if p[0]], f"{at}{reading.letters(c)}{now[0]}")
                else:
                    row, mark = (a[i1 + i], "-") if j is None else (b[j1 + j], "+")
                    yield Line([(" | ".join(row[1].get(c, "") for c in range(max(row[1]) + 1)), mark)], f"{at}row {row[0]}")


def _rows_alike(x: tuple, y: tuple) -> float:
    """Two rows of a table are one row that was changed if they have half of their cells in common, or at least stand in the same
    place. What stands in them counts more: a new row above "Total" is a new row, and "Total" did not become "Phone"."""
    p, q = x[1], y[1]
    same = sum(q.get(c) == t for c, t in p.items()) / max(len(p), len(q))
    return max(same + 0.1 if same else 0.0, NEAR if x[0] == y[0] else 0.0)


# ---------------- telling it, and putting it back ----------------
def not_saved(rw, do: str = "tell") -> str:
    """Folders that could not be copied before the task: what happened in them is not known, and that is not "nothing"."""
    left = [r for r in (rw.skipped() if rw is not None else ()) if os.path.isdir(r["root"])]
    if not left:
        return ""
    names, why = [_spoken(os.path.basename(osp.slashes(r["root"]).rstrip("/")) or r["root"]) for r in left], {r.get("why") for r in left}
    where = " and ".join(names) if len(names) < 4 else f"{len(names)} folders"
    return (f"I cannot undo what I did in {where}" if do == "undo" else f"I cannot tell what changed in {where}") + \
        ": there was no copy from before the task" + (f", {why.pop()}." if len(why) == 1 and None not in why else ".")


def together(changes: list[Change], least: int = 4) -> list[list[Change]]:
    """Changes that belong together stand together: "7 files moved from Downloads to Taxes" is one row and not seven."""
    groups: dict[tuple, list[Change]] = {}
    for c in changes:
        groups.setdefault((c.kind, c.where, c.from_where) if c.kind in ("moved", "trashed", "gone", "new") and not c.folder else (id(c),), []).append(c)
    return [g for some in groups.values() for g in ([some] if len(some) >= least else [[c] for c in some])]


def tell(changes: list[Change]) -> str:
    """For the ear: "I changed budget.xlsx and moved 12 files to Taxes.\""""
    if not changes:
        return "I changed no files."
    said = []
    for kind in KINDS:
        some = [c for c in changes if c.kind == kind]
        if not some:
            continue
        if len(some) == 1:
            said.append(some[0].words())
            continue
        files = _many(sum(not c.folder for c in some), "file") if any(not c.folder for c in some) else ""
        folders = _many(sum(c.folder for c in some), "folder") if any(c.folder for c in some) else ""
        what = " and ".join(p for p in (files, folders) if p)
        places = {c.where for c in some}
        said.append({"new": f"made {what}", "edited": "changed " + _named(some), "renamed": f"renamed {what}",
                     "moved": f"moved {what} to {places.pop() if len(places) == 1 else _many(len(places), 'folder')}",
                     "trashed": f"put {what} in the trash", "gone": f"deleted {what}"}[kind])
    return "I " + (", ".join(said[:-1]) + " and " if len(said) > 1 else "") + said[-1] + "."


def _named(some: list[Change]) -> str:
    names = [c.name for c in some]
    return ", ".join(names[:2]) + f" and {len(names) - 2} more" if len(names) > 3 else ", ".join(names[:-1]) + " and " + names[-1]


# ---------------- asked for in words: no model is needed for these
_FIRST = r"^\s*(?:(?:please|so|and|but|ok|okay|now|no|wait|just|only|can you|could you)[\s,]+)*"
_LAST = r"(?:\s+(?:just now|so far|now|exactly|again|(?:in|on|to|with) (?:my|the) (?:files?|computer|folders?|documents)|(?:in|during|with) (?:the|that|your) last (?:task|one)))*[\s.?!]*$"
_DID = r"(?:chang(?:e|ed)|edit(?:ed)?|modif(?:y|ied)|touch(?:ed)?)"
_WHAT = rf"(?:what|which files?|what files?)(?:(?: did| have)? you(?:['’]ve| have)?|['’]s| has| have| was| were| is| got)?(?: just)? {_DID}"
ASKED = re.compile(rf"{_FIRST}(?:{_WHAT}|(?:what|which) changes (?:did|have) you (?:make|made|do|done)|what (?:are|were) (?:the|your) changes){_LAST}", re.I)
SHOWN = re.compile(rf"{_FIRST}(?:show|open|list|let me see|display)(?: me)? (?:{_WHAT}|(?:all |the |your |all the |all your )changes(?: you(?:['’]ve| have)? (?:made|did|done))?){_LAST}", re.I)
_BACK = re.compile(rf"{_FIRST}(?:(?:put|bring|get)(?: only| just)? (?:back (?P<a>.+?)|(?P<b>.+?) back)|(?:undo|restore|revert|rewind)(?: only| just)? (?P<c>.+?))"
                   r"(?: (?:as|the way|how|to how|like) it (?:was|used to be)(?: before)?| to (?:the |its )?(?:old|earlier|previous|last|original) (?:version|state|place))?[\s.!?]*$", re.I)
_NOT_NAMES = re.compile(r"\b(?:the|my|your|a|an|this|that|only|just|changes?|edits?|files?|documents?|folders?|you made|to|in|of)\b", re.I)


def asked(words: str) -> str:
    """"what did you change?" -> "say"; "show me the changes" -> "show"; anything else -> ""."""
    return "say" if ASKED.match(words) else "show" if SHOWN.match(words) else ""


def wants_back(words: str) -> bool:
    """"put ... back", "undo ...", "restore ...": only then is it worth looking which files changed."""
    return bool(_BACK.match(words))


def count(changes: list[Change]) -> int:
    """How many files that is."""
    return sum(c.inside if c.folder else 1 for c in changes)


def why_left(done: list[str]) -> str:
    """For the ear: what rewind did not put back, and why."""
    some = [m for x in done if (m := re.match(r"(?s)(?:left (?P<a>.+) (?:alone|where it is)|could not put back (?P<b>.+?)) \((?P<why>.+)\)$", x))]
    if not some:
        return ""
    name, why = os.path.basename(some[0]["a"] or some[0]["b"]), re.sub(r"\bit was changed after the task\b", "you changed it after the task", some[0]["why"])
    more = f" The same goes for {_many(len(some) - 1, 'more file')}." if len({m["why"] for m in some}) == 1 and len(some) > 1 else f" {_many(len(some) - 1, 'more file')} stayed too." if len(some) > 1 else ""
    return (f"I left {name} as it is: {why}." if some[0]["a"] else f"I could not put back {name}: {why}.") + more


def _spoken(name: str) -> str:
    return " ".join(re.sub(r"[^\w]+|_", " ", name.lower()).split())


def named(words: str, changes: list[Change]) -> list[Change]:
    """"put budget.xlsx back", "undo the letter": the changes these words name. Empty: they name none, so they mean something else."""
    m = _BACK.match(words)
    said = next((g for g in m.groups() if g), "") if m else ""
    if not said:
        return []
    for what in (_spoken(said), _spoken(_NOT_NAMES.sub(" ", said))):        # a file may be called "The change.txt"
        if not what:
            continue
        for fits in (lambda c: what in (_spoken(c.name), _spoken(os.path.splitext(c.name)[0])), lambda c: set(what.split()) <= set(_spoken(c.name).split())):
            if some := [c for c in changes if fits(c)]:
                return some
    return []


def back_words(c: Change, done: list[str]) -> str:
    """For the ear, after put_back()."""
    if (why := stayed(c, done)).startswith("left "):
        return f"I left {c.name} as it is, because " + ("it was changed after the task." if "where it is" not in why else "there is a new file in its old place.")
    if why or not done:
        return f"I could not put {c.name} back."
    if c.kind == "new":
        return f"{c.name} is in the trash. It did not exist before."
    if c.kind == "renamed":
        return f"{c.name} is called {shown(os.path.basename(c.was))} again."
    if c.kind == "edited":
        return f"{c.name} is as it was before the task."
    return f"{c.name} is back in {c.from_where if c.was else c.where}."


def put_back(rw, some: Change | list[Change], every: list[Change] = (), n: int = 0) -> list[str]:
    """Only this one (or these) as before the task. every: all changes. A new folder takes what was moved into it along:
    otherwise those files would go to the trash with it instead of back to where they were."""
    only = []
    for c in some if isinstance(some, list) else [some]:
        only += c.places()
        if c.kind == "new" and c.folder:
            only += [p for o in every if o.was and _in((o.root, o.path), (c.root, c.path + "/")) for p in o.places()]
    return rw.restore(n, only=only)


def pieces(c: Change) -> list:
    """The single changes inside one changed file that can be taken back alone (receipt.py): cells, lines. Empty where there is only one or where that cannot be done."""
    from . import receipt
    if c.kind != "edited" or c.folder or c.was or c.later or c.lost or not c.before or not c.now or c.now.is_symlink() or c.before.is_symlink():
        return []
    try:
        if max(p.stat().st_size for p in (c.before, c.now)) > 5_000_000:
            return []
        some = receipt.changes(c.before, c.now)
    except Exception:  # noqa: BLE001  a damaged file, a password: the file as a whole is still there to be put back
        return []
    return some if len(some) > 1 and any(p.parts for p in some) else []


def piece_lines(p) -> list[Line]:
    """One of them, to be shown."""
    x, y = (s.rstrip("\r\n") for s in p.raw)
    cut = lambda s: s if len(s) <= 1500 else s[:1500] + " …"  # noqa: E731
    if not p.parts:
        return [Line([(p.before, "-"), (p.now, "+")], p.where)]
    if x.strip() and y.strip() and "\n" not in x + y:
        return [_short(Line(in_words(x, y), p.where))]
    if "\n" not in x + y or not x or not y:
        return [Line([(cut(x or y) or "an empty line", "-" if x or not y and p.kind == "gone" else "+")], p.where)]
    return [Line([(cut(x), "-")], p.where), Line([(cut(y), "+")])]


def take_back(rw, c: Change, p) -> str:
    """One change inside a file, taken back alone. Empty: done. Otherwise why not; then the file is as it was."""
    from . import receipt
    if rw._since_end(c.root, c.path):
        return f"{c.name} was changed after the task, so I left it as it is."
    if p not in pieces(c):
        return f"{c.name} is not as this list shows it any more."
    try:
        receipt.undo(c.before, c.now, p)
    except receipt.CannotUndo as e:
        return f"This one cannot go back alone: {e}."
    except PermissionError:
        return f"{c.name} is open in another program, or I may not write to it."
    except OSError as e:
        return e.strerror or "That could not be put back."
    rw.left_as_it_is(c.root, c.path)
    return ""


def open_in_office(c: Change) -> bool:
    """LibreOffice lays such a file beside a document it has open."""
    return bool(c.now) and (c.now.parent / f".~lock.{c.now.name}#").exists()


def stayed(c: Change, done: list[str]) -> str:
    """Why this one is not as it was, after put_back(). Empty: it is."""
    for x in done:
        if x.startswith(("left ", "could not")) and any(x.startswith((f"left {p} alone (", f"left {p} where it is (", f"could not put back {p} (")) for p in (shown(p) for _, p in c.places())):
            return x
    return ""


def tasks(store: Path | None = None, most: int = 20) -> list[dict]:
    """The last tasks that changed something, the newest first: {"session", "goal", "t"}."""
    from . import rewind
    return [{"session": r["dir"].name, "goal": shown(r["snaps"][0].get("label") or ""), "t": r["t"]}
            for r in rewind._runs(Path(store or rewind.DATA / "rewind")) if r["did"] and r["snaps"]][:most]


def ago(t: float, now: float | None = None) -> str:
    s = (now or time.time()) - t
    if s < 90:
        return "just now"
    if s < 5400:
        return f"{s / 60:.0f} minutes ago"
    day = time.strftime("%Y-%m-%d", time.localtime(t))
    if day == time.strftime("%Y-%m-%d", time.localtime(now or time.time())):
        return time.strftime("today at %H:%M", time.localtime(t))
    return time.strftime("%d %B at %H:%M", time.localtime(t)).lstrip("0")


def as_json(changes: list[Change], lines: bool = True, most: int = 40) -> dict:
    """For the phone. lines=False: only which files, not what is in them."""
    items, start = [], time.time()
    for c in changes[:most]:
        d = Difference() if not lines else difference(c, 60) if time.time() - start < 5 else Difference(note="Open the list on the computer to see what is different.")
        items.append({"path": c.full, "name": c.name, "what": c.words()[:1].upper() + c.words()[1:], "kind": c.kind, "where": c.where, "later": c.later, "lost": c.lost,
                      "note": d.note, "more": d.more, "lines": [{"at": x.at, "parts": [list(p) for p in x.parts]} for x in d.lines[:80]]})
    return {"said": tell(changes), "items": items, "more": max(0, len(changes) - most)}


def as_text(changes: list[Change], colour: bool = False, most: int = 12) -> str:
    """For the terminal."""
    red, green, dim, off = ("\033[31;9m", "\033[32m", "\033[2m", "\033[0m") if colour else ("[-", "{+", "", "")
    ends = {"-": off or "-]", "+": off or "+}"}
    out = []
    for some in together(changes):
        c = some[0]
        sign = "·" if c.kind == "edited" else "+" if c.kind == "new" else ">" if c.was else "-"
        if len(some) > 1:
            names = ", ".join(c.name for c in some[:most]) + (f" and {len(some) - most} more" if len(some) > most else "")
            out.append(f"{sign} {tell(some)[2:-1]}" + (f" (from {c.from_where})" if c.was else ""))
            out.append(f"    {dim}{names}{off}")
            continue
        out.append(f"{sign} {c.words()}" + ("  (changed again since)" if c.later else ""))
        d = difference(c, most)
        if d.note:
            out.append(f"    {dim}{d.note}{off}")
        for x in d.lines[:most]:
            out.append(f"    {dim}{shown(x.at):>9}{off}  " + "".join({"-": red, "+": green}.get(m, "") + shown(t.replace("\t", "    ").replace("\n", " ⏎ ")) + ends.get(m, "") for t, m in x.parts))
        left = d.more + sum(x.changed for x in d.lines[most:])
        if left:
            out.append(f"    {dim}and {_many(left, 'more line')}{off}")
    return "\n".join(out)

