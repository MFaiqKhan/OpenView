"""A list whose lines look alike where was pointed at: which of them is it now?

follow.py asks what is around a thing. In a list that can be too little: ten mails from GitHub, ten "Cancel" buttons, ten tick boxes, or the empty end of a
line; and after one new mail on top each of them stands where the next one was. What is in one line with it says which one it is: its number, its time.

So its line is read outward from it, word by word: at which heights are this word and the thing now, at which were they before? A word no other line had says
where the line is. Only the columns of this list have a say, those with something in every line of it: a menu, a chat, a film or a clock beside it has another
rhythm. Words are compared digit by digit, on any ground: every second line of a table is darker, and the one under the mouse is lit."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .follow import SPACE, Found, _runs, unframed

LINE, OTHER, NEW = "its line is there", "what is in one line with it is something else now", "its line says something else now"
CELL, CORE = 8, 9                # compared in cells so wide, and so far up and down from the point (one line of text), in pixels
HALF, EDGE, NEAR = 14, 6, 80     # so much of the thing itself, left and right of the point; so much around a word, that nothing may have been added to it; so near is right beside it
GAP = 4                          # letters reach a little further up and down than their line
AROUND, LINES, OFF = 12, 10, 3   # rows above and below a line, that tell its place; so many lines nearby are looked at; the same height, give or take so many pixels
STEP = 0.5, 0.75                 # in so many of those lines a column has what it has at the same height, or it is none of this list: right beside the thing, further away
ROUND = 72, 150, 320             # what is above and below it so far, or if nothing is drawn there, so far
SAYS = 4                         # rows that differ from the others there, to say anything about the height (a letter has more; a soft picture or a straight edge none)
LIT = 1.35                       # how much more or less letters stand out on another ground


def ink(lines: np.ndarray, c: int) -> np.ndarray:
    """Lines (n, h, w) in cells (n, h, w // c, c), each without its ground."""
    n, h, w = lines.shape
    cells = lines[:, :, :w // c * c].reshape(n, h, w // c, c).astype(np.int16)
    flat = np.partition(cells.transpose(0, 2, 1, 3).reshape(n, w // c, h * c), h * c // 2, axis=2)[:, :, h * c // 2]
    return cells - flat[:, None, :, None]


def differ(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    """For each of the lines q: is a cell of it another one than in the line p? Three pixels are enough, a digit is not much more.
    On a lit ground letters stand out less: that is no difference."""
    f, g = p.astype(np.float32), q.astype(np.float32)
    s = np.clip((f * g).sum((1, 3)) / np.maximum((f * f).sum((1, 3)), 1.0), 1 / LIT, LIT)[:, None, :, None]
    return ((np.abs(f * s - g) > np.maximum(24.0, np.abs(g) / 4)).sum((1, 3)) >= 3).any(1)


def drawn(g: np.ndarray, c: int) -> np.ndarray:
    """How much is drawn in each row of each cell. On a darker or a lit ground it is nearly the same.
    In strips, so that it stays in the processor's cache, and there column by column of all cells at once."""
    n = g.shape[1] // c
    out = np.zeros((len(g), n), np.int32)
    for y in range(0, len(g), 64):
        s, o = g[y:y + 64], out[y:y + 64]
        d = np.zeros_like(s)
        np.subtract(np.maximum(s[:, 1:], s[:, :-1]), np.minimum(s[:, 1:], s[:, :-1]), out=d[:, :-1])
        for i in range(c):
            o += d[:, i:n * c:c]
        o[:, -1] += d[:, n * c:].sum(1, dtype=np.int32)
    return out


def says(much: np.ndarray, k: int) -> bool:
    """Does what is drawn there say at which height it is? The edge of a picture looks the same at every height, and so does a blurred one."""
    mid = np.median(much, 0)
    return int((np.abs(much - mid) > (LIT - 1) * np.maximum(much, mid) + 60 * k).sum()) >= SAYS


def _one(at: np.ndarray, k: int) -> bool:
    """Is it one place?"""
    i = np.flatnonzero(at)
    return len(i) > 0 and i[-1] - i[0] <= 4 * k


def uncovered(g: np.ndarray, hands) -> np.ndarray:
    """The picture without the columns a mouse pointer (x, y, w, h) covers in one of the two pictures, from top to bottom: covered in one line only,
    they would set that line apart from all others, and say it is still there when another one has taken its place."""
    for q in hands:
        l, r = (max(0, int(q[0])), min(g.shape[1], int(q[0] + q[2]) + 1)) if q else (0, 0)
        if l < r and q[1] < g.shape[0] and q[1] + q[3] > 0:
            g = g.copy()
            g[:, l:r] = g[:, l - 1 if l else min(r, g.shape[1] - 1), None]
    return g


def _about(at: np.ndarray | None, k: int) -> np.ndarray | None:
    """These heights, and one pixel more or less: a browser rounds the height of every word for itself."""
    if at is None:
        return None
    out = at.copy()
    for i in range(1, k + 1):
        out[i:] |= at[:-i]
        out[:-i] |= at[i:]
    return out


@dataclass
class _Word:
    """Something drawn in the line. Each array says it for every height of the window."""
    far: int                     # pixels from the point
    now: np.ndarray              # is it in the picture of now, there?
    then: np.ndarray             # was it in the one before, there?
    above: np.ndarray | None     # is what stood above it there now, as seen from this height? None: nothing did
    below: np.ndarray | None
    cells: slice = slice(0)
    text: bool = True            # does it say anything itself?
    mine: bool = True            # is its column one of this list?

    def around(self) -> np.ndarray | None:
        """Where what is above it is, or what is below it."""
        both = [q for q in (self.above, self.below) if q is not None]
        return np.logical_or.reduce(both) if both else None

    def with_it(self) -> np.ndarray:
        """Where it is, with something of what is around it."""
        round_ = self.around()
        return self.now if round_ is None else self.now & round_


class Line:
    """a: the window when the model looked, b: now, (x, y): the point in it. A height is that of the first row of a line."""

    def __init__(self, a: np.ndarray, b: np.ndarray, x: float, y: float, k: int = 1):
        self.a, self.b, self.x, self.k, self.h, self.top = a, b, int(x), k, 2 * CORE * k, round(y) - CORE * k
        self.pa, self.pb, every = drawn(a, CELL * k), drawn(b, CELL * k), np.ones(len(a) - self.h + 1, bool)
        self.empty = not (self.pa[self.top:self.top + self.h, self.cells(self.x - HALF * k, self.x + HALF * k)] > 60 * k).any()
        self.now, self.then = (self.places(g, self.x - HALF * k, self.x + HALF * k, every) for g in (b, a))      # where something looks like the thing itself

    def places(self, g: np.ndarray, l: int, r: int, at: np.ndarray) -> np.ndarray:
        """At which of the heights `at` of the picture g is what is between l and r in the line?"""
        c, h, k, out = CELL * self.k, self.h, self.k, np.zeros(len(at), bool)
        l = max(0, min(l, g.shape[1] - c))
        cols = slice(l, min(g.shape[1] // c * c, l + max(c, -(-(r - l) // c) * c)))
        p, t = ink(self.a[None, self.top:self.top + h, cols], c), np.flatnonzero(at)
        add = lambda d: np.vstack((np.zeros((1, d.shape[1]), np.int64), np.cumsum(d, 0)))      # noqa: E731
        if int((np.abs(p) > 24).sum()) < 3:          # nothing: then there is nothing there either
            n = add(np.abs(np.diff(g[:, cols].astype(np.int16), axis=1)).sum(1, dtype=np.int64)[:, None])[:, 0]
            out[t] = n[t + h] - n[t] <= 40 * k
            return out
        inner = slice(-(-cols.start // c), cols.stop // c)
        if len(t) > 8 and inner.stop > inner.start:  # a quick look first: is about as much drawn in every cell?
            d = add((self.pb if g is self.b else self.pa)[:, inner])
            much, want = d[t + h] - d[t], self.pa[self.top:self.top + h, inner].sum(0)
            t = t[(np.abs(much - want) <= (LIT - 1) * np.maximum(much, want) + 60 * k).all(1)]
        i = int(np.abs(p).sum((0, 1, 3)).argmax())
        for i, j in ((i, i + 1), (0, p.shape[2])):   # the cell with the most in it first: hardly any height is left for the others
            some = slice(cols.start + i * c, cols.start + j * c)
            t = np.concatenate([part[~differ(p[:, :, i:j], ink(g[part[:, None] + np.arange(h), some], c))] for part in np.array_split(t, len(t) // 64 + 1)])
        out[t] = True
        return out

    def cells(self, l: int, r: int) -> slice:
        return slice(max(0, l) // (CELL * self.k), -(-r // (CELL * self.k)))

    def beside(self, cells: slice, up: bool, at: np.ndarray) -> np.ndarray | None:
        """At which of the heights `at` is what stands above this part of the line now, or what stands below it? None: nothing does."""
        k, near = self.k, GAP * self.k
        for n in ROUND:
            n = min(n * k, self.top - near if up else len(self.a) - self.top - self.h - near)
            off = -near - n if up else self.h + near
            mine = self.pa[self.top + off:self.top + off + n, cells]
            if n < self.h or not says(mine, k):
                continue
            t = np.flatnonzero(at)
            t = t[(t + off >= 0) & (t + off + n <= len(self.pb))]
            i = int(mine.sum(0).argmax())            # row by row in every cell: in a lit line all of it stands out less, another digit has a stroke more
            for some in (slice(i, i + 1), slice(None)):        # (the cell with the most in it first, and every fifth row first: most heights are out then)
                for few in (5, 1):
                    there, want = self.pb[:, cells][(t + off)[:, None] + np.arange(0, n, few), some], mine[::few, some]
                    t = t[((np.abs(there - want) > (LIT - 1) * np.maximum(there, want) + 60 * k).sum(1) <= 1).all(1)]
            out = np.zeros(len(at), bool)
            out[t] = True
            return out
        return None

    def rows(self, cells: slice) -> np.ndarray | None:
        """How much of what is drawn in this column is at the same rows, seen from every height, as seen from here: 1 is all of it, -1 there is nothing.
        None: it is no text (there is nothing here, or no gap above or below it)."""
        m = AROUND * self.k
        ink_ = np.pad((self.pa[:, cells] > 60 * self.k).any(1), m).astype(np.float32)
        here = ink_[self.top:self.top + self.h + 2 * m]
        if not here.any() or here.mean() > 0.95:
            return None
        both, there = np.correlate(ink_, here, "valid"), np.convolve(ink_, np.ones(len(here), np.float32), "valid")
        return np.where(there > 0, both / np.maximum(here.sum() + there - both, 1), -1.0)

    def lines(self) -> np.ndarray:
        """The heights of the other lines of this list, when the model looked: where something looks like the thing itself, or in its column (or, if it is
        empty, in the next one with text) something is at the same rows of a line."""
        def tops(at, by):
            i = np.flatnonzero(at)
            return [g[np.argmax(by[g])] for g in np.split(i, np.flatnonzero(np.diff(i) > 1) + 1)] if len(i) else []
        i = np.flatnonzero(self.then)
        out = tops(self.then, self.then) if len(i) and np.diff(np.flatnonzero(np.diff(i, prepend=-9, append=len(self.then) + 9) > 1)).max() <= 4 * self.k + 1 else []
        for c in (self.own, *self.words) if len(out) < 2 else ():
            if (q := self.rows(c.cells)) is not None and len(out := tops(q >= 0.7, q)) > 1:
                break
        out = np.array([t for t in out if abs(t - self.top) > 4 * self.k], int)
        return out[np.argsort(np.abs(out - self.top))][:LINES]

    def in_step(self, q: np.ndarray | None, others: np.ndarray) -> float:
        """In how many of the other lines of the list is what this column has there at the same height? (Something is nearly everywhere in a long text; so: is
        there no place nearby where it would fit much better?) 0.5: none of them has anything there, or there are no others."""
        if q is None or not len(others):
            return 0.5
        k, d = self.k, max(OFF * self.k + 1, min(24 * self.k, int(np.abs(others - self.top).min()) // 2))
        near = np.pad(q, d, constant_values=-1.0)[others[:, None] + np.arange(2 * d + 1)]
        there = near.max(1) >= 0.3
        return float((near[there, d - OFF * k:d + OFF * k + 1].max(1) >= 0.9 * near[there].max(1)).mean()) if there.any() else 0.5

    def read(self):
        """All words of the line, the nearest first."""
        k, e, x, m = self.k, EDGE * self.k, self.x, HALF * self.k
        about = lambda at: _about(at, k)     # noqa: E731
        col = self.cells(x - m, x + m)
        self.own = _Word(0, self.now, self.then, *(about(self.beside(col, up, np.ones(len(self.now), bool))) for up in (True, False)), col)
        round_ = self.own.around()
        could = self.now if round_ is None else self.now | round_       # its column may have gone there, only the thing itself is gone
        self.at = self.now if round_ is None or not (self.now & round_).any() else self.now & round_
        ask = about(could)
        ask[self.top - k:self.top + k + 1] = True
        runs = _runs((np.abs(ink(self.a[None, self.top:self.top + self.h], 2 * CELL * k)[0]) > 40).any(0).ravel(), SPACE * k)
        self.words = []
        for l, r in runs:
            c = self.cells(l, r)
            self.words.append(_Word(max(0, l - x, x - r), about(self.places(self.b, l - e, r + e, ask)), about(self.places(self.a, l - e, r + e, about(self.then))),
                                    about(self.beside(c, True, ask)), about(self.beside(c, False, ask)), c, says(self.pa[self.top:self.top + self.h, c], k)))
        # the soft corner of a button: two pixels, too few to be something and too many to be nothing. What is not found even where it was says nothing
        self.words = sorted((w for w in self.words if w.then[self.top]), key=lambda w: w.far)
        others, beside = self.lines(), set()
        for w in self.words:
            q = self.rows(w.cells)
            w.mine = not w.far or self.in_step(q, others) >= STEP[w.far > NEAR * k]       # right beside it can be the edge of another pane
            if q is not None and self.empty:         # the empty end of a line may belong to what is left of it or to what is right of it
                w.mine |= (left := w.cells.stop * CELL * k <= x) not in beside
                beside.add(left)
        self.alone = [w for w in self.words if w.mine and w.text and _one(w.then, k)]        # no other line had these

    def known(self) -> np.ndarray | None:
        """Where the words right beside it are, or the one it stands on, as soon as no other line had them. None: other lines had them, too."""
        at, was = self.at.copy(), self.then.copy()
        for w in (w for w in self.words if w.mine and w.far <= NEAR * self.k):
            at &= w.with_it()
            was &= w.then
            if _one(was, self.k):
                return _about(at, self.k)
        return None

    def gone_to(self) -> np.ndarray | None:
        """The heights at which the words are that no other line had. None: there were no such words. If some stand where they stood and others do not,
        it is nowhere for sure: ten minutes ago has become eleven, and that stands in the next line now."""
        if not self.alone:
            return None
        away = [w for w in self.alone if not w.now[self.top] and w.now.any()]
        if len(self.alone) > len(away) and any(w.now[self.top] for w in self.alone):
            at = np.zeros(len(self.now), bool)
            at[self.top] = not away
            return at
        went = [q for w in away if (q := w.with_it()).any()]
        return np.logical_and.reduce(went) if went else np.zeros(len(self.now), bool)

    def along(self) -> np.ndarray:
        """Where all is that was above these words, and below them. Two cards with the same buttons differ only in the name above one of them."""
        qs = [q for w in (self.own, *(w for w in self.words if w.mine and w.text)) for q in (w.above, w.below) if q is not None]
        return np.logical_and.reduce(qs) if qs else np.ones(len(self.now), bool)

    def right(self, d: int) -> bool:
        """Is this line at the height d now, as far as its words say?"""
        if (at := self.known()) is not None and at[d]:
            return True
        at = self.gone_to()
        if at is None:                               # nothing in it is its own: then what is above it and below it has to be there, too
            return all(w.now[d] for w in self.words if w.mine) and bool(self.along()[d])
        return bool(at[d]) and all(w.now[d] for w in self.words if w.mine and (w.text or w.far <= NEAR * self.k))

    def find(self) -> int | None:
        """The only height at which nothing speaks against it."""
        k, words, went = self.k, [w for w in self.words if w.mine], self.gone_to()
        at = self.at.copy()
        if (known := self.known()) is not None and _one(at & known, k):
            at &= known
        elif went is not None:
            at &= went
            for w in words:
                if w.text or w.far <= NEAR * k:
                    at &= w.now
            if not _one(at, k):
                return None
        else:
            was, moved = self.then.copy(), np.zeros(len(self.now), bool)
            for w in words:
                at &= w.now
                was &= w.then
                for q in (w.above, w.below):
                    if q is not None and not q[self.top]:
                        moved |= q & w.now
            moved[self.top] = True                   # to be somewhere else it must have gone there, with what is around it
            at &= moved & self.along()
            if at.any() and not (_one(at, k) and _one(was, k)):      # two lines with the same words: what is above and below them?
                for w in words:
                    round_ = w.around()
                    if round_ is not None and (round_ & at).any():
                        at &= round_
                if at[self.top] or not _one(at, k):  # (or did its neighbours go there, too, and only there?)
                    return None
        i = np.flatnonzero(at & self.now)
        return int(i[len(i) // 2]) if len(i) else None


def dimmed(a: np.ndarray, b: np.ndarray) -> bool:
    """Is hardly anything of the window as light as it was? Then a dialog has come up, and nothing behind it can be clicked."""
    p, q = a[::9, ::9].astype(np.int16), b[::9, ::9].astype(np.int16)
    return float((np.abs(p - q) <= 5).mean()) < 0.2


def another(a: np.ndarray, b: np.ndarray, x: float, y: float, v: float, k: int = 1) -> bool:
    """Something went from (x, y) to the height v. Does anything in its line say that this is another line?"""
    top, d, last = round(y) - CORE * k, round(v) - CORE * k, a.shape[0] - 2 * CORE * k
    if a.shape != b.shape or not (0 <= top <= last and 0 <= d <= last and 0 <= x < a.shape[1]) or a.shape[1] < 8 * CELL * k:
        return False
    q = Line(a, b, x, y, k)
    q.read()
    return not q.right(d)


def which(a: np.ndarray, b: np.ndarray, x: float, y: float, f: Found, k: int = 1, again: bool = False) -> Found:
    """f: where the thing is, by what is around it. Its line has the last word: it cannot mistake Order #4708 for #4709.
    k: 2 on a screen set to 200 %. again: the model has seen the line as it is now, and still means this one."""
    top, h = round(y) - CORE * k, 2 * CORE * k
    if a.shape != b.shape or top < 0 or top + h > a.shape[0] or a.shape[1] < 8 * CELL * k or not 0 <= x < a.shape[1] or (f.say != "changed" and abs(f.x - x) >= 1):
        return f
    d = None if f.say == "changed" else top + round(f.y - y)
    if d is None and dimmed(a, b):
        return f
    if d is not None and not 0 <= d <= a.shape[0] - h:
        return f
    q = Line(a, unframed(a, b, int(x), int(y)), x, y, k)
    if d is not None and _one(q.then, k) and (_one(q.now, k) or not q.now.any()):
        return f                                     # nothing above or below it looks like it: there is nothing it could be taken for
    q.read()
    if d is not None and q.right(d):
        return f
    t = q.find()
    if t is not None:
        return Found("moved" if t != top else "same", x, y + t - top, LINE, 0.99, 1)
    if d is None:
        return f
    against = [w for w in q.words if w.mine and not w.now[d]]
    if d == top and all(p is None or p[d] for w in against for p in (w.above, w.below)):       # what is around it stands where it stood: only the line itself changed
        return f if again else Found("changed", x, y, NEW, f.sure, f.candidates)
    return Found("changed", x, y, OTHER, f.sure, f.candidates)
