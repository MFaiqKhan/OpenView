"""Is the thing the model pointed at still there, and where did it go? From two pictures of the screen only.

The model answers seconds after it looked. For a listed button the program is asked again (a11y.now_at); for a place in
the picture there is nobody to ask. So the picture itself is the witness:

1. Where could it be? On a screen a thing that only moved is the same pixels at another place. A rolling hash gives
   every place of the picture of now a fingerprint in one pass, so the piece under the point and the pieces around it are
   found wherever they are, however far they went. (Video codecs find scrolled text this way.) Where letters fell on
   another fraction of a pixel, the lines the neighbours went to are searched by correlation.
2. Which of them is it? In a list with ten "Follow" buttons the piece is found ten times. The neighbours decide: the
   name in the same line, the text above and below. Two things count for each of them: how likely it belongs to the target
   (same line, close, no long edge between them, so that a sidebar has little to say), and what it tells apart: one
   that fits every lookalike, now or in the picture from before, tells nothing. Only one that is the same pixel by pixel
   speaks for a place ("CORE-662" and "CORE-252" are 85 % the same), and those that always come together are hardly more
   than one witness. Things all over the window that there is only one of tell where the page went. Bayes' rule makes
   one number of it.
3. Is it sure enough? Every lookalike and "it is gone" compete. Below SURE nothing is clicked, and the model looks again.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

PATCH = (40, 20)         # w, h of the piece under the point and of the pieces around it, in pixels
REACH = (420, 90)        # how far around it is looked at, left/right and up/down; in the same line as far as the window goes
MOST = 140               # pieces at most
INK = 8                  # this much lighter or darker than its background is something drawn
FLAT = 5                 # fewer drawn pixels than this under the point: an empty place
SOME = 14                # a piece needs this many to say anything
LIKE = 0.93              # share of the drawn pixels that must be the same, for the thing itself
SAME, NEAR = 0.99, 0.85  # for a piece around it: from here on it is the same one; from here on it could be ("CORE-662", "CORE-252") and says nothing
TRY = 40                 # places looked at closely
OFTEN = 150              # a piece found at more places than this (a line, a pattern) leads nowhere
VEIL = 10                # everything this much darker or lighter: something lies over the page
SPACE, LABEL = 10, 130   # words this close belong together; a label is looked at this far to each side
REFLOW = 60              # columns of a table may get this much wider or narrower while the row stays a row
JITTER = [(0, 0), (0, 1), (0, -1), (1, 0), (-1, 0)]      # a browser rounds the place of every line for itself
# letters that fell on another fraction of a pixel: correlation of a piece around it, of the thing itself, of every part of it
CLOSE, WORD, PART = 0.88, 0.95, 0.60
ALONG, LINES, AGAIN = 200, 6, 8                 # how far along how many lines it is looked for that way, and for how many places the others are
# how likely a thing in the picture belongs to the target, that is, goes where it goes
ROW, ROW_FAR = 0.85, 700.0                      # in the same line, and how slowly that fades
ROUND, ROUND_X, ROUND_Y = 0.5, 200.0, 40.0      # above and below it
BOX, BOX_MIN = 0.93, 200                        # between the same two level lines (a row, a card), and how long these must be
EDGE_X, EDGE_Y = 0.2, 0.4                       # behind a long upright edge (another column of the page), behind a long level one
CHANGE = 0.08            # it belongs to it and still looks different now (a counter, a clock)
DAMP, AGAIN_SAID = 0.85, 0.5     # neighbours are not independent of each other; "Join" and "Edit" that always come together are hardly two witnesses
GONE = 0.15              # how likely it is gone or covered, before anything was asked
FAR, LEAST = 250.0, 0.02 # how slowly the word of a unique thing elsewhere in the window fades, and what is left for a place where nothing went
OTHERS = 0.15            # what moved to where the target would be in plain sight, and is not, is another part of the page (it scrolled under a fixed column): so much of what it says is left
RING, WITHIN = 6, (400, 130)     # a frame that is drawn around the thing when it has the keyboard: at most this thick, and this far from the point
SURE = 0.80              # click only if the place is this likely; otherwise the film of what happened in between may tell (aim.py)


@dataclass
class Found:
    say: str                    # "same", "moved" or "changed"
    x: float = 0.0
    y: float = 0.0
    why: str = ""
    sure: float = 0.0
    candidates: int = 0
    by: float = 0.0             # it moves: this place is right until then (time.monotonic)
    way: object = None          # and that is how it goes on (lead.Way)


LAST: dict = {}          # how the last answer came about, for the bench


def gray(frame: np.ndarray) -> np.ndarray:
    if frame.ndim == 2:
        return frame
    f = frame.astype(np.uint16)
    return ((f[..., 0] * 77 + f[..., 1] * 150 + f[..., 2] * 29) >> 8).astype(np.uint8)


_A, _B = 0x9E3779B1, 0xC2B2AE35           # any two odd numbers


def _chain(s: np.ndarray, n: int, base: int) -> np.ndarray:
    """s[x] + s[x + 1] * base + ... n of them, at every x of the last axis: runs of 1, 2, 4, 8 ... put together."""
    out, done, size = None, 0, 1
    while True:
        if n & size:
            out = s if out is None else out[..., :s.shape[-1] - done] + s[..., done:] * np.uint32(pow(base, done, 1 << 32))
            done += size
        if done == n:
            return out
        s = s[..., :-size] + s[..., size:] * np.uint32(pow(base, size, 1 << 32))
        size *= 2


def prints(g: np.ndarray, w: int = PATCH[0], h: int = PATCH[1], strip: int = 64) -> np.ndarray:
    """The fingerprint of the w x h patch at every place of g. In strips, so that it stays in the processor's cache.
    32 bits: in two million places about one of 2000 pieces is mistaken for another, and one vote decides nothing."""
    H, W = g.shape
    out = np.empty((H - h + 1, W - w + 1), np.uint32)
    for y in range(0, H - h + 1, strip):
        s = _chain(g[y:y + strip + h - 1].astype(np.uint32), w, _A)
        out[y:y + strip] = _chain(s.T, h, _B).T
    return out


def _cut(g: np.ndarray, at: np.ndarray) -> np.ndarray:
    """The patches at these places (x, y), as one array."""
    w, h = PATCH
    return g[at[:, 1, None, None] + np.arange(h)[:, None], at[:, 0, None, None] + np.arange(w)]


def _drawn(p: np.ndarray) -> np.ndarray:
    """What is drawn on the background: a line that is lit up because the mouse is over it is still the same line."""
    p = p.astype(np.int16)
    return p - np.median(p.reshape(len(p), -1), axis=1).astype(np.int16)[:, None, None]


def _alike(a: np.ndarray, b: np.ndarray, more: bool = False) -> np.ndarray:
    """Share of the drawn pixels that are the same in both. more: b may have something added (a frame around a button)."""
    ink = np.abs(a) > INK
    if not more:
        ink = ink | (np.abs(b) > INK)
    ok = np.abs(a - b) <= 5 + np.abs(a) // 5
    return (ink & ok).sum((1, 2)) / np.maximum(ink.sum((1, 2)), 1)


def _straight(m: np.ndarray, n: int) -> np.ndarray:
    """What of m lies on level lines at least n long."""
    out = np.zeros_like(m)
    if m.shape[1] >= n:
        full = np.lib.stride_tricks.sliding_window_view(m, n, axis=1).all(-1)
        for k in range(n):
            out[:, k:k + full.shape[1]] |= full
    return out


def _wider(m: np.ndarray, r: int) -> np.ndarray:
    seen = np.lib.stride_tricks.sliding_window_view      # up and down first, then left and right: the same, and ten times as fast
    return seen(seen(np.pad(m, r), 2 * r + 1, 0).any(-1), 2 * r + 1, 1).any(-1)


def _longer(a: np.ndarray, b: np.ndarray) -> bool:
    """Did the label get more letters where it stands? A ring drawn around it (it has the focus now) does not count: level
    lines longer than any letter has, and upright ones from there, or from the end of the piece, to the other end."""
    more = (np.abs(b) > INK) & (np.abs(a) <= INK) & (np.abs(a - b) > 3 * INK)
    if more.sum() < 8:
        return False
    ring = _wider(_straight(more, 16), 2)
    ring |= _wider(_straight(np.pad(more | ring, ((4, 4), (0, 0)), constant_values=True).T, 18).T[4:-4], 1)
    return int((more & ~ring).sum()) >= 8


def _reach(d: np.ndarray, at: int) -> tuple[np.ndarray, np.ndarray]:
    """In every line of d the nearest set place to the left of column `at` and to the right of it (-1 and the width: none)."""
    left, right = d[:, at::-1], d[:, at:]
    return np.where(left.any(1), at - left.argmax(1), -1), np.where(right.any(1), at + right.argmax(1), d.shape[1])


def unframed(a: np.ndarray, b: np.ndarray, x: int, y: int) -> np.ndarray:
    """b without the thin frame that was drawn around the thing at (x, y) since a, or taken away: it got the keyboard, or lost it.
    Inside of a frame there is something, and nothing of it has changed; the frame is closed, thin, and of one color."""
    H, W = a.shape
    x, y = min(max(x, 0), W - 1), min(max(y, 0), H - 1)
    box = np.s_[max(0, y - WITHIN[1]):y + WITHIN[1] + 1, max(0, x - WITHIN[0]):x + WITHIN[0] + 1]
    p, q, px, py = a[box], b[box], min(x, WITHIN[0]), min(y, WITHIN[1])
    d = np.maximum(p, q) - np.minimum(p, q) > INK
    if not d.any() or d[py, px]:
        return b
    h, w = d.shape
    (l, r), (t, u) = (np.ravel(_reach(m, at)) for m, at in ((d[py:py + 1], px), (d.T[px:px + 1], py)))
    if l < 0 or r >= w or t < 0 or u >= h or r - l < 14 or u - t < 10:
        return b
    (l_, r_), (t_, u_) = _reach(d[t + 1:u], px), _reach(d.T[l + 1:r], py)
    if l_.min() < 0 or r_.max() >= w or t_.min() < 0 or u_.max() >= h:
        return b                                # not closed
    L, R, T, U = int(l_.min()), int(r_.max()), int(t_.min()), int(u_.max())
    i, j = 3 * (U - T) // 10, 3 * (R - L) // 10        # its corners may be round
    if d[T + i:U - i + 1, L + RING + 1:R - RING].any() or d[T + RING + 1:U - RING, L + j:R - j + 1].any():
        return b                                # one more word in it: that is another button
    inner, xs, ys = np.zeros_like(d), np.arange(w), np.arange(h)
    inner[t + 1:u] |= (xs > l_[:, None]) & (xs < r_[:, None])
    inner[:, l + 1:r] |= ((ys > t_[:, None]) & (ys < u_[:, None])).T
    if np.ptp(p[inner]) <= INK:
        return b                                # nothing is in it: a gap between letters that came or went
    band = _wider(inner, RING)
    ring, beyond = d & band & ~inner, _wider(band, 2) & ~band
    if (d & beyond).sum() > 0.1 * beyond.sum():
        return b                                # not thin
    v = [g[ring].astype(np.int16) for g in (p, q)]
    if max((np.abs(c - np.median(c)) <= 24).mean() for c in v) < 0.6:
        return b
    b = b.copy()
    b[box][ring] = p[ring]
    return b


def _soft(g: np.ndarray) -> np.ndarray:
    """Slightly blurred (and 24 times as much): half a pixel more or less does not matter then."""
    f = np.pad(g, 1, "edge").astype(np.uint16)
    f = f[:, :-2] + 2 * f[:, 1:-1] + f[:, 2:]
    return f[:-2] + 4 * f[1:-1] + f[2:]


def _match(piece: np.ndarray, other: np.ndarray, low=0.7, high=1.4) -> np.ndarray:
    """Correlation over the last two axes; 0 where the contrast is not the same (a dimmed copy)."""
    piece, other = piece.astype(np.float32), other.astype(np.float32)
    a, b = piece - piece.mean((-2, -1), keepdims=True), other - other.mean((-2, -1), keepdims=True)
    e, v = (a * a).sum((-2, -1)), (b * b).sum((-2, -1))
    return np.where((v > low * e) & (v < high * e), (a * b).sum((-2, -1)) / np.sqrt(np.maximum(v * e, 1e-6)), 0.0)


def _runs(busy: np.ndarray, space: int) -> list[tuple[int, int]]:
    """Where something is drawn along a line, gaps smaller than space closed."""
    at = np.flatnonzero(busy)
    if not len(at):
        return []
    cut = np.flatnonzero(np.diff(at) > space)
    return list(zip(at[np.r_[0, cut + 1]].tolist(), (at[np.r_[cut, len(at) - 1]] + 1).tolist()))


def _busy(s: np.ndarray) -> np.ndarray:
    s = s.astype(np.int16)
    out = np.ptp(s, axis=0) > INK
    out[1:] |= (np.abs(np.diff(s, axis=1)) > INK).any(0)
    return out


def _edges(g: np.ndarray, at: int, a: int, m: int, b: int) -> np.ndarray:
    """How many long straight edges lie between column `at` and every other column; an edge is long if it goes all the way
    from row a to m or from m to b. (Turn the picture for level ones.)"""
    d = np.diff(g[a:b].astype(np.int16), axis=1)
    is_one = np.zeros(g.shape[1], bool)
    for part in (d[:m - a], d[m - a:]):
        if len(part) >= 30:
            is_one[1:] |= ((part >= 3).mean(0) >= 0.95) | ((part <= -3).mean(0) >= 0.95)
    n = np.zeros(g.shape[1], np.int16)
    for l, r in _runs(is_one, 6):
        if l > at:
            n[l:] += 1
        else:
            n[:r] += 1
    return n


def _box(g: np.ndarray, px: int, cy: int, h: int, least: int = BOX_MIN) -> tuple[int, int, int, int] | None:
    """The row or the card the point is in: between the next long level line above it and the next one below it."""
    H, W = g.shape
    y0, y1 = max(1, cy - REACH[1]), min(H, cy + h + REACH[1])
    d = np.diff(g[y0 - 1:y1].astype(np.int16), axis=0)
    s = np.where(d >= 3, 1, np.where(d <= -3, -1, 0)).astype(np.int8)
    here = s[:, px, None]
    other = (s != here) | (here == 0)
    left = np.where(other[:, :px + 1].any(1), px + 1 - other[:, px::-1].argmax(1), 0)
    right = np.where(other[:, px:].any(1), px + other[:, px:].argmax(1), W)
    long = np.flatnonzero(right - left >= least) + y0
    up, down = long[long <= cy + h // 4], long[long >= cy + h - h // 4]
    if not len(up) or not len(down):
        return None
    a, b = up[-1], down[0]
    l, r = max(left[a - y0], left[b - y0]), min(right[a - y0], right[b - y0])
    return (int(l), int(a), int(r), int(b)) if r - l >= least else None


class _Target:
    """The thing under the point, its label, and the pieces around it, from the picture the model saw."""

    def __init__(self, A: np.ndarray, marks: np.ndarray, px: int, cx: int, cy: int, hand=None, tip=None):
        self.A, self.cx, self.cy, self.hand = A, cx, cy, hand       # marks: the fingerprints of A
        (w, h), (H, W) = PATCH, A.shape
        x0, x1 = max(0, cx - REACH[0]), min(W, cx + w + REACH[0])
        y0, y1 = max(0, cy - REACH[1]), min(H, cy + h + REACH[1])
        upright = _edges(A, px, max(0, cy - 70), cy + h // 2, min(H, cy + h + 70))
        level = _edges(A[:, max(0, px - 150):px + 150].T, cy + h // 2, 0, min(px, 150), 300)
        box = _box(A, px, cy, h) or (0, 0, 0, 0)
        places, unit, self.belongs, own = [(cx, cy)], [-1], [], None
        for ty in [cy] + [t for t in range(cy - (cy - y0) // h * h, y1 - h + 1, h) if t != cy]:
            l0, r0 = (0, W) if ty == cy else (x0, x1)
            runs = [(l + l0, r + l0) for l, r in _runs(_busy(A[ty:ty + h, l0:r0]), SPACE)]
            near = [(max(l - px, px - r, 0), upright[min(l if l > px else r - 1 if r < px else px, W - 1)], l, r) for l, r in runs]
            if ty == cy and near:               # the words or the icon it belongs to: under the point, or else the nearest beside it
                away, _, l, r = min(near, key=lambda q: (q[0] + 1) * (1 + 9 * int(q[1])))
                if away < REACH[0]:
                    own = (max(l, px - LABEL - away), min(r, px + LABEL + away))
            for gap, edges, l, r in near:
                if ty == cy and own and l < own[1] and r > own[0]:
                    continue
                if ty == cy:
                    b = ROW * np.exp(-gap / ROW_FAR) * EDGE_X ** edges
                else:
                    b = ROUND * np.exp(-gap / ROUND_X - (abs(ty - cy) - h) / ROUND_Y) * EDGE_X ** edges * EDGE_Y ** level[ty + h // 2]
                if box[0] <= l and r <= box[2] and box[1] - 4 <= ty and ty + h <= box[3] + 4:
                    b = max(b, BOX)
                if b < 0.02:
                    continue
                for tx in range(l, min(r, l + 4 * w), w) if l >= px else range(max(l, r - 4 * w), r, w):
                    places.append((min(tx, W - w), ty))
                    unit.append(len(self.belongs))
                self.belongs.append(float(b))
        self.label = (max(0, own[0] - SPACE + 1), min(W, own[1] + SPACE - 1)) if own else None      # with its margin: "Delete" is not "Delete all"
        self.unseen = False
        if hand and self.under(cx, cy):         # the mouse pointer stands on it: go by a part of the label beside the pointer
            free = [q for q in range(self.label[0], self.label[1] - w + 1, 2) if not self.under(q, cy)] if own else []
            free = [q for q in free if (np.abs(_drawn(A[None, cy:cy + h, q:q + w])) > INK).sum() >= SOME]
            self.unseen = not free
            if free:
                self.cx = cx = min(free, key=lambda q: abs(q - cx))
                places[0] = (cx, cy)
        at, unit = np.array(places), np.array(unit)
        drawn = _drawn(_cut(A, at))
        ink = (np.abs(drawn) > INK).sum((1, 2))
        self.flat = bool(ink[0] < FLAT)
        weight = np.array([1.0] + [self.belongs[u] for u in unit[1:]])
        keep = ink >= SOME
        if hand:
            keep &= ~np.array([self.under(*q) for q in places])
        if tip and (lit := _box(A, tip[0], tip[1] - h // 2, h, 24)):       # the frame of what is lit up under the pointer goes with the pointer
            l, u, r, d = lit
            x, y = at[:, 0], at[:, 1]
            meets = (x < r + 3) & (x + w > l - 3) & (y < d + 3) & (y + h > u - 3)
            keep &= ~meets | (x > l + 3) & (x + w < r - 3) & (y > u + 3) & (y + h < d - 3)
        keep[0] = True
        if keep.sum() > MOST:
            keep &= weight >= np.sort(weight[keep])[-MOST]
        self.at, self.unit, self.drawn, self.weight = at[keep], unit[keep], drawn[keep], weight[keep]
        self.line = self.at[:, 1] == cy
        self.word = self.label or (None if self.flat else (cx, cx + w))
        self.fingers = marks[self.at[:, 1], self.at[:, 0]]
        # things all over the window: the ones there is only one of tell where the page went
        gx, gy = np.meshgrid(np.arange(cx % w, W - w + 1, w), np.arange(cy % h, H - h + 1, h))
        far = np.stack([gx.ravel(), gy.ravel()], 1)
        cut = _cut(A, far)
        some = np.ptp(cut.reshape(len(far), -1), axis=1) > 3 * INK
        self.far = far[some]
        self.far_fingers = marks[self.far[:, 1], self.far[:, 0]]
        self.far_weight = EDGE_X ** upright[self.far[:, 0] + w // 2] * np.exp(-np.abs(self.far[:, 1] - cy) / FAR)
        self.known = np.zeros(1 << 16, bool)
        for f in (self.fingers, self.far_fingers):
            self.known[f >> 16] = True

    def under(self, x: int, y: int) -> bool:
        """Does the pointer cover some of the piece at (x, y)?"""
        l, t, r, b = self.hand
        return x < r and x + PATCH[0] > l and y < b and y + PATCH[1] > t


class _Look:
    """The places in one picture (of now, or from before) where the target could be, and which of its neighbours are there."""

    def __init__(self, t: _Target, g: np.ndarray, p: np.ndarray, now: bool, hand=None):
        self.t, self.g, self.now, self.places, self.hand = t, g, now, [], hand      # p: the fingerprints of g
        spots = np.flatnonzero(t.known[p >> 16])
        marks, wide = p.ravel()[spots], p.shape[1]
        order = np.argsort(marks, kind="stable")
        marks, spots = marks[order], spots[order]
        a, b = np.searchsorted(marks, t.far_fingers), np.searchsorted(marks, t.far_fingers, "right")
        self.one = b - a == 1                   # there is one of it in this picture
        first = spots[np.minimum(a, max(0, len(spots) - 1))] if len(spots) else np.zeros(len(a), np.int64)
        self.far_moves = np.stack([first % wide - t.far[:, 0], first // wide - t.far[:, 1]], 1)
        self.moves, went, self.many = [], {}, np.zeros(len(t.at))       # where each piece is now, and so how far it went; is there more than one
        for i, m in enumerate(t.fingers):
            s = spots[np.searchsorted(marks, m):np.searchsorted(marks, m, "right")]
            self.many[i] = len(s) > 1
            if len(s) > OFTEN or i == 0 and t.flat:
                s = s[:0]
            self.moves.append(np.stack([s % wide - t.at[i, 0], s // wide - t.at[i, 1]], 1))
            for d in map(tuple, self.moves[-1].tolist()):
                went[d] = went.get(d, 0.0) + t.weight[i] / len(s)
        went.pop((0, 0), None)
        for dx, dy in ([(0, 0)] if now else []) + sorted(went, key=lambda d: -went[d])[:TRY]:
            if self.inside(t.cx + dx, t.cy + dy) and not self.near(dx, dy, 2):
                own = self.itself(dx, dy)
                if own >= LIKE or not dx and not dy:
                    self.places.append([(dx, dy), own, self.exact(dx, dy)])
        if now and max((float(t.weight @ q[2]) for q in self.places if q[1] >= LIKE), default=0.0) < 0.9 * float(t.weight.sum()):
            self.soft = _soft(g)
            self.along(went)
            for q in sorted(self.places, key=lambda q: -float(t.weight @ q[2]))[:AGAIN]:
                self.again(q)

    def in_sight(self, to) -> np.ndarray:
        """Would the target be in plain sight if it had moved this far? (dx, dy)"""
        return (self.t.cx + to[:, 0] >= 0) & (self.t.cy + to[:, 1] >= 0) & (self.t.cx + to[:, 0] <= self.g.shape[1] - PATCH[0]) & (self.t.cy + to[:, 1] <= self.g.shape[0] - PATCH[1])

    def layers(self, units) -> np.ndarray:
        """For each thing around it: does it belong to a part of the page that moved without the target (and which one), or not (-1)?"""
        t, out = self.t, np.full(len(units), -1)
        ways = {}
        for m, w in zip(self.moves, t.weight):
            for d in set(map(tuple, m.tolist())):
                ways[d] = ways.get(d, 0.0) + w / len(m)
        k = 0
        for d in sorted(ways, key=lambda d: -ways[d])[:LINES]:
            if any(max(abs(d[0] - q[0][0]), abs(d[1] - q[0][1])) <= 2 for q in self.places if q[1] >= LIKE) or not self.in_sight(np.array([d]))[0]:
                continue
            went = np.array([len(m) > 0 and bool((np.abs(m - d).max(1) <= 1).any()) for m in self.moves])
            for i, u in enumerate(units):
                if out[i] < 0 and went[t.unit == u].mean() >= 0.7:
                    out[i] = k
            k += 1
        return out

    def inside(self, x, y):
        return 0 <= x <= self.g.shape[1] - PATCH[0] and 0 <= y <= self.g.shape[0] - PATCH[1]

    def near(self, dx, dy, r):
        return any(max(abs(dx - q[0][0]), abs(dy - q[0][1])) <= r for q in self.places if q[1] >= LIKE)

    def empty(self, dx, dy) -> bool:
        """An empty place: is it empty there too, on the same ground (or lit up where it is)?"""
        t, (w, h) = self.t, PATCH
        a, b = t.A[t.cy:t.cy + h, t.cx:t.cx + w], self.g[t.cy + dy:t.cy + dy + h, t.cx + dx:t.cx + dx + w]
        return (np.abs(_drawn(b[None])) > INK).sum() < 2 * FLAT and (not dx and not dy or abs(float(np.median(a)) - float(np.median(b))) < 24)

    def itself(self, dx, dy) -> float:
        """How much the thing itself is there."""
        t, (w, h) = self.t, PATCH
        stay = not dx and not dy
        b = _drawn(self.g[None, t.cy + dy:t.cy + dy + h, t.cx + dx:t.cx + dx + w])
        if t.unseen:                            # nothing of it was to be seen but its place: the others decide
            own = 1.0
        elif not t.flat:
            own = float(_alike(t.drawn[:1], b, stay)[0])
        else:
            own = float(self.empty(dx, dy))
        if t.label and own >= LIKE:
            l, r = t.label
            c = self.g[t.cy + dy:t.cy + dy + h, max(0, l + dx):max(0, r + dx)]
            if c.shape[1] != r - l:
                return 0.0
            a, b = _drawn(t.A[None, t.cy:t.cy + h, l:r]), _drawn(c[None])
            for q, x, y in ((t.hand, l, t.cy), (self.hand, max(0, l + dx), t.cy + dy)):       # what a pointer covers says nothing
                if q and y < q[3] and y + h > q[1]:
                    a[..., max(0, q[0] - x):max(0, q[2] - x)] = b[..., max(0, q[0] - x):max(0, q[2] - x)] = 0
            own = min(own, float(_alike(a, b, stay)[0]))
            if stay and _longer(a[0], b[0]):
                return 0.0
        return own

    def inside_all(self, to):
        return (to[:, 0] >= 0) & (to[:, 1] >= 0) & (to[:, 0] <= self.g.shape[1] - PATCH[0]) & (to[:, 1] <= self.g.shape[0] - PATCH[1])

    def exact(self, dx, dy) -> np.ndarray:
        """For every piece around it: 1 if it went along, 0.5 if that cannot be told, 0 if something else is there."""
        t = self.t
        fit = np.zeros(len(t.at))
        for i in np.flatnonzero(t.line):        # in its line: the same piece, a bit further left or right
            m = self.moves[i]
            fit[i] = len(m) > 0 and bool(((np.abs(m[:, 1] - dy) <= 1) & (np.abs(m[:, 0] - dx) <= REFLOW)).any())
        for jx, jy in JITTER:
            to = t.at + (dx + jx, dy + jy)
            ask = np.flatnonzero((fit < 1) & self.inside_all(to))
            if len(ask):
                like = _alike(t.drawn[ask], _drawn(_cut(self.g, to[ask])))
                fit[ask] = np.maximum(fit[ask], np.where(like >= SAME, 1.0, np.where(like >= NEAR, 0.5, 0.0)))
        return fit

    def along(self, went):
        """The thing itself, not the same pixels: along the lines its neighbours went to."""
        t, h = self.t, PATCH[1]
        if t.word is None:
            return
        l0, r0 = t.word
        if r0 - l0 < 24:
            l0, r0 = max(0, l0 - 12), min(self.g.shape[1], r0 + 12)
        piece = _soft(t.A[max(0, t.cy - 1):t.cy + h + 1, l0:r0])[t.cy - max(0, t.cy - 1):][:h, ::2]
        if np.ptp(piece) < 24 * 2 * INK:
            return
        n, lines = piece.shape[1], {0: 0.0}
        for d, v in went.items():
            lines[d[1]] = lines.get(d[1], 0.0) + v
        for dy in sorted(lines, key=lambda d: -lines[d])[:LINES]:
            if not 0 <= t.cy + dy <= self.g.shape[0] - h:
                continue
            l, r = max(0, l0 - ALONG), min(self.g.shape[1], r0 + ALONG)
            win = np.lib.stride_tricks.sliding_window_view(self.soft[t.cy + dy:t.cy + dy + h, l:r], 2 * n - 1, axis=1)[:, :, ::2].transpose(1, 0, 2)
            c = _match(piece, win)
            for _ in range(3):
                k = int(c.argmax())
                if c[k] < WORD:
                    break
                dx, part = l + k - l0, win[k]
                c[max(0, k - n):k + n + 1] = 0
                whole = True                    # every bit of the word, without the frame around it: "Report" is not "Delete"
                for j in range(0, n - 5, 10):
                    a, b = (v[:, j:j + 10] - v[:, j:j + 10].mean(1, keepdims=True) for v in (piece, part))
                    whole = whole and (a.std() <= 24 * 5 or float(_match(a, b, 0.5, 2.0)) >= PART)
                if whole and self.inside(t.cx + dx, t.cy + dy) and not self.near(dx, dy, 3) and (not t.flat or self.empty(dx, dy)):
                    self.places = [q for q in self.places if max(abs(dx - q[0][0]), abs(dy - q[0][1])) > 3]
                    self.places.append([(dx, dy), LIKE, self.exact(dx, dy), "soft"])

    def again(self, q):
        """The neighbours that are not there as the same pixels, once more by correlation."""
        t, (dx, dy), fit = self.t, q[0], q[2]
        full = 1.0 if len(q) > 3 else 0.5       # if the thing itself is there pixel by pixel, what belongs to it should be too
        if not hasattr(t, "soft"):
            t.soft = _soft(t.A)
            t.pieces = _cut(t.soft, t.at)[:, :, ::2]
        w, h = PATCH
        for jx in (0, 1, -1):
            to = t.at + (dx + jx, dy)
            ask = np.flatnonzero((fit < full) & ~t.line & self.inside_all(to))
            if len(ask):
                fit[ask] = np.maximum(fit[ask], full * (_match(t.pieces[ask], _cut(self.soft, to[ask])[:, :, ::2]) >= CLOSE))
        for jy in (0, 1, -1):                   # in its line, a bit further left or right
            ask = np.flatnonzero((fit < full) & t.line)
            y = t.cy + dy + jy
            if not len(ask) or not 0 <= y <= self.g.shape[0] - h:
                continue
            win = np.lib.stride_tricks.sliding_window_view(self.soft[y:y + h], w - 1, axis=1)[:, :, ::2]
            at = np.clip(t.at[ask, 0, None] + dx + np.arange(-REFLOW, REFLOW + 1), 0, win.shape[1] - 1)
            fit[ask] = np.maximum(fit[ask], full * (_match(t.pieces[ask][:, None], win[:, at].transpose(1, 2, 0, 3)).max(1) >= CLOSE))


WHICH = "several places look the same", "around it everything is different"      # it is there, but is it the same one? Pictures in between may tell
COVERED = "something lies over it"


def _changed(x, y, why, sure=0.0, n=0) -> Found:
    return Found("changed", x, y, why, sure, n)


def _without(g: np.ndarray, q) -> tuple[np.ndarray, tuple | None]:
    """The picture without the mouse pointer (box x, y, w, h): each line goes on as it was left of it."""
    l, t, r, b = max(0, int(q[0])), max(0, int(q[1])), min(g.shape[1], int(q[0] + q[2])), min(g.shape[0], int(q[1] + q[3]))
    if l >= r or t >= b:
        return g, None
    g = g.copy()
    g[t:b, l:r] = g[t:b, l - 1 if l else r - 1, None]
    return g, (l, t, r, b)


def follow(before: np.ndarray, now: np.ndarray, x: float, y: float, area=None, hands=(None, None), tip=None) -> Found:
    """before: the picture when the model looked, now: the picture of now (same size), (x, y) the point in it.
    area: (x, y, w, h) of the window, if other windows are around it. hands: the box of the mouse pointer where
    it is in the picture, for each of them; tip: the point it stood on when the model looked (things light up there)."""
    H, W = before.shape[:2]
    ax0, ay0, ax1, ay1 = (0, 0, W, H) if area is None else (max(0, int(area[0])), max(0, int(area[1])), min(W, int(area[0] + area[2])), min(H, int(area[1] + area[3])))
    w, h = PATCH
    LAST.clear()
    if ax1 - ax0 < w + 4 or ay1 - ay0 < h + 4:
        return Found("same", x, y, "too small to tell")
    cx, cy = int(min(max(ax0, round(x) - w // 2), ax1 - w)), int(min(max(ay0, round(y) - h // 2), ay1 - h))
    part = np.s_[max(ay0, cy - REACH[1]):min(ay1, cy + h + REACH[1]), max(ax0, cx - REACH[0]):min(ax1, cx + w + REACH[0])]
    line = np.s_[cy:cy + h, ax0:ax1]            # all of its line: ten rows may have the same buttons at their end
    if np.array_equal(before[part], now[part]) and np.array_equal(before[line], now[line]):
        return Found("same", x, y, "nothing changed around it", 1.0, 1)
    A, B = gray(before[ay0:ay1, ax0:ax1]), gray(now[ay0:ay1, ax0:ax1])
    if (np.abs(B[::8, ::8].astype(np.int16) - A[::8, ::8]) >= VEIL).mean() > 0.7:
        return _changed(x, y, COVERED)

    B = unframed(A, B, int(x) - ax0, int(y) - ay0)
    (A, hand), (B, hand_now) = (_without(g, (q[0] - ax0, q[1] - ay0, *q[2:])) if q else (g, None) for g, q in zip((A, B), hands))
    marks = prints(A)
    t = _Target(A, marks, min(max(int(x) - ax0, 0), A.shape[1] - 1), cx - ax0, cy - ay0, hand,
                (int(tip[0]) - ax0, int(tip[1]) - ay0) if tip and ax0 <= tip[0] < ax1 and ay0 + h <= tip[1] < ay1 - h else None)
    look = _Look(t, B, prints(B), True, hand_now)
    found = look.places
    if not any(q[1] >= LIKE for q in found):
        return _changed(x, y, "what was there is not there any more")
    past = _Look(t, A, marks, False, hand)
    twins = past.places                         # its lookalikes in the picture from before
    K, L, score, went = len(found), len(twins), 0.0, np.ones(len(found))

    units = [u for u in range(len(t.belongs)) if (t.unit == u).any()]
    if units:
        def share(of, least):                   # of every thing around it: are most of its pieces there?
            return np.array([[(q[2][t.unit == u] >= least).mean() >= 0.7 for u in units] for q in of], bool).reshape(len(of), len(units))

        fits, usual, maybe = share(found, 1.0), share(twins, 1.0), share(found, 0.5)
        b = np.array([t.belongs[u] for u in units])
        many = np.array([np.maximum(look.many, past.many)[t.unit == u].mean() for u in units])       # a line, a frame: every row has it
        common = (np.maximum(fits.sum(0) - 1, 0) + usual.sum(0) + 0.1 + 0.7 * many) / (K + L + many)      # so often it fits a wrong place
        other = np.maximum(common, np.clip(fits.mean(1), 0.02, 0.95)[:, None])        # so many went there, whether they belong to it or not
        yes = np.log(((1 - b) * other + b * (1 - CHANGE)) / ((1 - b) * other + b * np.minimum(common, 1 - CHANGE)))
        no = np.log(((1 - b) * (1 - other) + b * CHANGE) / ((1 - b) * (1 - other) + b * np.maximum(1 - common, CHANGE)))
        no, layer = np.where(maybe, 0.0, no), look.layers(units)
        score = no[:, layer < 0].sum(1)
        for k in set(layer[layer >= 0].tolist()):       # what went another way together is one witness
            score -= (-np.sort(no[:, layer == k], axis=1) * AGAIN_SAID ** np.arange((layer == k).sum())).sum(1)
        alike = np.unique(np.concatenate([fits, usual]), axis=1, return_inverse=True)[1].ravel()      # who is there at the same places
        for k in range(alike.max() + 1):
            said = -np.sort(-np.where(fits, yes, 0.0)[:, alike == k], axis=1)
            score += (said * AGAIN_SAID ** np.arange(said.shape[1])).sum(1)
        score *= DAMP
        if t.unseen:                            # a pointer hides it: all that surely belongs to it must be there
            score[~fits[:, b >= ROUND].all(1)] = -50.0
        went = (fits @ b / b.sum()) ** 2 + 1e-6         # it most likely went where most of what is around it went
    lost = 0.0
    only = look.one & past.one                  # and among them those speak clearly of which there is only one
    if only.sum() >= 3:
        to, v = look.far_moves[only], t.far_weight[only]
        there = np.array([v[np.abs(to - q[0]).max(1) <= 1].sum() for q in found])
        went = np.sqrt(went * ((there + LEAST * v.sum()) / v.sum()) ** 2) if units else (there / v.sum()) ** 2 + 1e-6
        away = np.abs(to[:, None] - np.array([q[0] for q in found])).max(2).min(1) > 1
        lost = float(v[away] @ np.where(look.in_sight(to[away]), OTHERS, 1.0) / v.sum()) ** 2      # they went to where the thing is not: out of the window, or something covers it
    if t.unseen and not units:
        return _changed(x, y, "the mouse pointer hides it")
    p = went / (went.sum() + lost) * np.array([1.0 if q[1] >= LIKE else 0.3 * q[1] ** 2 for q in found]) * np.exp(score)
    p = p / (p.sum() + (GONE if L or K > 1 or t.flat else GONE / 5) + lost / (went.sum() + lost))      # or it is gone; less likely if nothing else looks like it
    LAST.update(found=[(q[0], round(q[1], 2), round(float(v), 3)) for q, v in zip(found, p)], twins=L, flat=t.flat, n=len(units))
    i = int(p.argmax())
    (dx, dy), own = found[i][:2]
    if own < LIKE:
        return _changed(x, y, "it looks different now", float(p[i]), K)
    if p[i] < SURE:
        return _changed(x, y, WHICH[0] if np.sort(p)[-2:].sum() > 1.5 * p[i] else WHICH[1], float(p[i]), K)
    return Found("moved" if dx or dy else "same", x + dx, y + dy, "", float(p[i]), K)
