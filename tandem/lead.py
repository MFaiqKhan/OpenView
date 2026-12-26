"""Something that keeps moving (a ticker, a carousel, a list that scrolls by itself): follow it picture by picture and aim ahead.

The model may take seconds to decide. A live model that watches video is faster, but its answer still has to travel, and a
thing at 400 pixels a second is 100 pixels further after a quarter of a second. So the slow part and the fast part are
kept apart: the model says what it means, follow.py finds which one that is in the picture of now, and from there on a
small loop on this computer stays on it. Every new picture is searched only around the place where the thing should be
by now (a few milliseconds), its speed is read from the last places, and the click goes to where it will be when the
button is pressed. If it was at that place before, on the same way, it goes on as it did then: it turns at a wall again.
"""
from __future__ import annotations

import threading
import time

import numpy as np

SIZES = ((220, 60), (120, 36), (56, 24))     # w, h of the piece that is followed: the largest one that moves as a whole
ROOM, JUMP = 48, 8         # it is searched this far around the place where it should be, but only so much further than it can have come if it turned right back
HOLD, WHOLE = 0.80, 0.93   # correlation: still on it; this large piece moved as a whole
CLEAR = 0.88               # and in full size: a part of its surroundings is the same
STILL = 6                  # pixels a second: slower than this it stands still
LAST = 5                   # so many places say how fast it is, at least
LONG, SHORT = 0.35, 0.15   # those of so many seconds, and if it turned meanwhile only the newest
MIN_SPAN = 0.05            # seconds between the first and the last place, at least, to speak of a speed
SPARE = 0.06               # so many seconds early or late a click may be without hitting one that looks just like it
HALT = 0.35                # no picture for so long: it has come to rest, it is not the computer that is slow
LATE = 0.13                # a picture older than this is too old to aim from: on a busy computer they come late
OLDEST = 0.25              # unless its way so far shows that it can be foretold from one as old as this: some screens are always late
FORETOLD = 4               # pixels: so well
STEADY, SHAKE = 1.5, 0.010 # and they may be this many pixels off a straight, even way, or this many seconds early or late
LOOKS = np.linspace(-0.2, 0, 5)      # where it was so many seconds ago: that is how a way is known again
LEAD = 0.1                 # from the time of a picture to its contents, and from the call to the press, in seconds, unless this computer has shown how long it takes (Backend.lag)


def _size(n: int) -> int:
    """The next length that is quick to transform."""
    while True:
        m = n
        for p in (2, 3, 5):
            while m % p == 0:
                m //= p
        if m == 1:
            return n
        n += 1


class Piece:
    """A small picture that is searched in slightly larger ones."""

    def __init__(self, g: np.ndarray):
        self.h, self.w = g.shape
        self.z = g.astype(np.float32) - float(g.mean())
        self.e = float((self.z * self.z).sum())
        self._f: dict = {}

    def _alike(self, g: np.ndarray) -> np.ndarray:
        """How alike it is at each place, 0-1."""
        H, W = g.shape
        shape = _size(H), _size(W)
        if shape not in self._f:
            self._f[shape] = np.conj(np.fft.rfft2(self.z, shape))
        a = g.astype(np.float32) - 128
        num = np.fft.irfft2(np.fft.rfft2(a, shape) * self._f[shape], shape)[:H - self.h + 1, :W - self.w + 1]

        def box(v):
            c = np.pad(np.cumsum(np.cumsum(v, 0, dtype=np.float64), 1), ((1, 0), (1, 0)))
            return c[self.h:, self.w:] - c[:-self.h, self.w:] - c[self.h:, :-self.w] + c[:-self.h, :-self.w]

        s = box(a)
        v = np.maximum(box(a * a) - s * s / (self.h * self.w), 1.0)
        c = num / np.sqrt(v * max(self.e, 1.0))
        c[(v < 0.4 * self.e) | (v > 2.5 * self.e)] = 0
        return c

    def finds(self, g: np.ndarray, most: int = 6) -> list:
        """All the places that look like it: (how alike, x, y), the best first."""
        c, out = self._alike(g), []
        while len(out) < most:
            y, x = np.unravel_index(int(c.argmax()), c.shape)
            if c[y, x] < HOLD or (out and c[y, x] < out[0][0] - 0.12):
                break
            out.append(self._top(c, int(y), int(x)))
            c[max(0, y - 5):y + 6, max(0, x - 7):x + 8] = 0
        return out

    def find(self, g: np.ndarray, near: tuple[float, float]) -> tuple[float, float, float]:
        """(how alike 0-1, x, y of its top left corner), to a fraction of a pixel. Of several that are as good, the one near this place."""
        c = self._alike(g)
        ys, xs = np.nonzero(c >= c.max() - 0.03)
        k = int((np.abs(xs - near[0]) + np.abs(ys - near[1]) - 400 * (c[ys, xs] - c.max())).argmin())
        return self._top(c, int(ys[k]), int(xs[k]))

    @staticmethod
    def _top(c, y: int, x: int) -> tuple[float, float, float]:
        while True:                          # from there to the top of that hill
            y0, x0 = max(0, y - 1), max(0, x - 1)
            part = c[y0:y + 2, x0:x + 2]
            i, j = np.unravel_index(int(part.argmax()), part.shape)
            if c[y0 + i, x0 + j] <= c[y, x]:
                break
            y, x = y0 + int(i), x0 + int(j)

        def between(l, m, r):
            d = l - 2 * m + r
            return 0.0 if d >= -1e-9 else float(np.clip(0.5 * (l - r) / d, -0.5, 0.5))

        dx = between(c[y, x - 1], c[y, x], c[y, x + 1]) if 0 < x < c.shape[1] - 1 else 0.0
        dy = between(c[y - 1, x], c[y, x], c[y + 1, x]) if 0 < y < c.shape[0] - 1 else 0.0
        return float(c[y, x]), x + dx, y + dy


def _fit(p: np.ndarray, n: int) -> tuple[np.ndarray, float]:
    """The even (n 2) or evenly bent (n 3) way through (time, x, y), the newest count most: (its numbers, how far off the worst place is)."""
    A, w = np.vander(p[:, 0], n, increasing=True), np.sqrt(np.linspace(0.4, 1, len(p)))[:, None]
    f = np.linalg.lstsq(A * w, p[:, 1:] * w, rcond=None)[0]
    return f, float(np.abs(p[:, 1:] - A @ f).max())


def way(track: list, t: float) -> tuple[float, float, float, float]:
    """(x, y, speed in pixels a second, how far off the last places are) at the time t, going on as in the last ones (time, x, y)."""
    p = np.array(track[-24:], float)
    t0 = p[-1, 0]
    p[:, 0] -= t0
    if p[0, 0] > -MIN_SPAN:                              # pictures that came in a bunch say nothing about its speed
        return float(p[-1, 1]), float(p[-1, 2]), 0.0, 0.0
    q = p[(p[:, 0] >= -LONG) | (np.arange(len(p)) >= len(p) - 3)]
    f, off = _fit(q, 2)
    most = STEADY + SHAKE * float(np.hypot(*f[1]))
    if off > most and len(q) >= 6:                       # a bend
        f, off = _fit(q, 3)
    if off > most:                                       # it turned, started or stopped: only the newest places tell where it goes
        f, off = _fit(p[(p[:, 0] >= -SHORT) | (np.arange(len(p)) >= len(p) - 3)], 2)
    at = (t - t0) ** np.arange(len(f))
    return float(at @ f[:, 0]), float(at @ f[:, 1]), float(np.hypot(*f[1])), off


def before(track: list, t: float) -> list:
    """It was here before, on the same way: where did it go from there? [x, y] at the time t, each None if it never was.
    For left/right and up/down by themselves: what bounces around a box is hardly ever twice at one place, but it turns at the same walls."""
    p = np.array(track, float)
    T, end, out = p[:, 0], p[-1, 0], []
    then = np.arange(T[0] - LOOKS[0], 2 * end - t - MIN_SPAN, 0.008)      # what came after it has to be known, too
    if len(then) < 3:
        return [None, None]
    for q in (p[:, 1], p[:, 2]):
        now, was = np.interp(end + LOOKS, T, q), np.interp(then[:, None] + LOOKS, T, q)
        off = np.abs(was - now).max(1)
        i, fast = int(off.argmin()), float(np.abs(np.diff(now)).max()) / (LOOKS[1] - LOOKS[0])
        out.append(float(np.interp(then[i] + t - end, T, q) + (now - was[i])[-3:].mean()) if off[i] <= 2 * (STEADY + SHAKE * fast) else None)
    return out


def ahead(track: list, t: float) -> tuple | None:
    """(x, y, speed) at the time t, or None if that cannot be told just now."""
    x, y, speed, off = way(track, t)
    good, (u, v) = off <= 1.5 * (STEADY + SHAKE * speed), before(track, t)
    if u is None and v is None:
        return (x, y, speed) if good else None
    a, b = x if u is None else u, y if v is None else v
    if good and max(abs(a - x), abs(b - y)) <= 4 + 0.02 * speed:
        return (a + x) / 2, (b + y) / 2, speed
    return None if u is None or v is None else (u, v, speed)      # it is about to turn, or just did


# ---------- the time while the model was thinking ----------
def foretold(track: list, lead: float) -> bool:
    """Could its last places have been told so many seconds ahead, each from what came before it?"""
    p, n = [q for q in track if q[0] >= track[-1][0] - 0.5], 0
    for i in range(len(track) - 1, 0, -max(1, len(p) // 6)):
        t, x, y = track[i]
        old = [q for q in track[max(0, i - 60):i] if q[0] <= t - lead]
        if t < track[-1][0] - 0.5 or len(old) < LAST or old[-1][0] - old[0][0] < 2 * MIN_SPAN:
            break
        go = ahead(old, t)
        if go is None or max(abs(go[0] - x), abs(go[1] - y)) > FORETOLD:
            return False
        n += 1
    return n >= 4


def shrink(p: np.ndarray) -> np.ndarray:
    """Half the size, in gray (green alone will do: only pictures of the same screen are compared with each other)."""
    q = p[..., 1] if p.ndim == 3 else p
    q = q[:q.shape[0] // 2 * 2, :q.shape[1] // 2 * 2]
    a = q[0::2, 0::2].astype(np.uint16)
    a += q[1::2, 0::2]
    a += q[0::2, 1::2]
    a += q[1::2, 1::2]
    return (a >> 2).astype(np.uint8)


LOAD = 0.25                # keeping the pictures takes at most this share of one processor core (a 4K screen: 10 ms for each)


class Memory:
    """What the screen showed since the picture the model got, small. A screen that stands still sends no pictures and costs nothing."""

    def __init__(self, most: int = 240, every: float = 0.028, room: float = 130e6):
        self.most, self.every, self.shots, self._last, self._lock = most, every, [], None, threading.Lock()
        self.room = room                                 # and no more than so many bytes: pictures of a large screen are large
        self._cost = 9.0                                 # what one takes if nothing is in the way, in seconds
        self.begin = time.monotonic()

    def add(self, ts: float, small):
        """small(): the picture in half its size, only asked for if it is wanted."""
        if self.shots and ts - self.shots[-1][0] < max(self.every, self._cost / LOAD):
            self._last = ts, small                       # too soon after the one before, but perhaps nothing comes after it, and then this is how things are
            return
        t0, g = time.perf_counter(), small()
        self._cost = min(self._cost, time.perf_counter() - t0)
        with self._lock:
            self.shots.append((ts, g))
            self._last = None
            if len(self.shots) > min(self.most, self.room / g.nbytes):      # a long thought: twice as far apart from now on
                self.shots, self.every = self.shots[::2], 2 * self.every

    def newest(self) -> float:
        """When the last picture was taken that came."""
        last, shots = self._last, self.shots
        return last[0] if last else shots[-1][0] if shots else self.begin

    def since(self, ts: float) -> list:
        last = self._last
        last = last and (last[0], last[1]())
        with self._lock:
            shots = list(self.shots)
        if last and last[0] > shots[-1][0]:
            shots.append(last)
        return [s for s in shots if s[0] > ts]


CUT = 0.02                 # so much of what is around it may become another in one step, if the thing stands still, or jumps and does not go on from there
ALONG = 0.25               # and if it jumped, at least so much of that goes along
HALF = ((56, 24), (32, 16))    # w, h of the piece that is followed through the small pictures; the smaller one if it was pointed at the edge of something
NEAR = 80                  # the further away something is, the less it says about it
AROUND = (480, 55)         # so far around it other things may go along with it (left/right, up/down): the name can be at the other end of the line
ROOMS = (((14, 14), 0.1), ((48, 48), 0.2), ((200, 120), 0.2))      # looked for near the place where it should be, further away, and all around, until no more than this share speaks against it
SURELY = 6, 0.4            # so close to the place where it should be, or alone on a page that stands still, it may be so much
TWINS = (200, 120)         # so far around it its lookalikes are counted
BLOCK = (16, 11)
STEP = 0.045               # so far apart the pictures are looked at, in seconds


def _soft(b: np.ndarray) -> np.ndarray:
    """Slightly blurred (one pixel smaller on each side): half a pixel more or less no longer changes a thin line."""
    b = b[..., :-2] + 2 * b[..., 1:-1] + b[..., 2:]
    return (b[..., :-2, :] + 2 * b[..., 1:-1, :] + b[..., 2:, :]) / 16


def _own(b: np.ndarray) -> np.ndarray:
    """What is left of blocks (n, h, w) without their rows' and columns' averages: letters and drawings, not lines, edges or "there is a line of text"."""
    b = b - b.mean(2, keepdims=True)
    return (b - b.mean(1, keepdims=True)).reshape(len(b), -1)


def _frame(a: np.ndarray, b: np.ndarray, x: float, y: float, u: float, v: float, around=AROUND) -> tuple | None:
    """The frame in which things move (l, t, r, d), as far as it can be told near these two places: all around it nothing has changed."""
    H, W = a.shape
    (mx, my), box = around, []
    l, r, t, d = (max(0, int(min(x, u)) - mx), min(W, int(max(x, u)) + mx), max(0, int(min(y, v)) - my), min(H, int(max(y, v)) + my))
    for part, axis in ((np.s_[t:d, :], 0), (np.s_[:, l:r], 1)):
        p, q = a[part], b[part]
        at = np.nonzero((np.maximum(p, q) - np.minimum(p, q) > 12).any(axis))[0]
        if not len(at):
            return None
        box.append((int(at[0]), int(at[-1]) + 1))
    return box[0][0], box[1][0], box[0][1], box[1][1]


def _changed(a: np.ndarray, b: np.ndarray, l: int, t: int, w: int, h: int) -> bool:
    """Does this box look different in the two pictures (however light it is)?"""
    box = np.s_[max(0, t):t + h, max(0, l):l + w]
    return bool(np.ptp(a[box].astype(np.int16) - b[box]) >= 24)


class _Group:
    """The target's surroundings, in blocks: which of them go along with it, which stay behind?"""

    def __init__(self, g, x: int, y: int, half=HALF[0], twins=(), around=AROUND, near=NEAR):
        """twins: how far away its lookalikes are. What the same place next to them looks like too says nothing about which one it is."""
        H, W = g.shape
        l, t = max(1, x - around[0]), max(1, y - around[1])
        bw, bh = BLOCK
        nx, ny = (min(W - 1, x + around[0]) - l) // bw, (min(H - 1, y + around[1]) - t) // bh
        self.at = np.array([(l + i * bw, t + j * bh) for j in range(ny) for i in range(nx)], int).reshape(-1, 2)
        z = _soft(g[t - 1:t + ny * bh + 1, l - 1:l + nx * bw + 1].astype(np.float32)).reshape(ny, bh, nx, bw).swapaxes(1, 2).reshape(-1, bh, bw)
        z = _own(z)
        n = np.sqrt((z * z).sum(1))
        off = np.abs(self.at + (bw / 2 - x, bh / 2 - y))
        inside = (off < ((half[0] + bw) / 2, (half[1] + bh) / 2)).all(1)
        keep = (n > 5 * np.sqrt(bw * bh)) & ~inside      # something can be seen in it, and it is not the piece itself
        self.at, self.z = self.at[keep], (z / np.maximum(n, 1)[:, None])[keep]
        line = off[:, 1] < (half[1] + bh) / 2             # in one line with it: that says the most about which one it is
        self.weight = (np.where(line, 5.0, 1.0) * np.exp(-np.hypot(*off.T) / near))[keep]
        self.line = line[keep]
        self.misses, self.mate = np.zeros(len(self.at), int), np.zeros(len(self.at), bool)
        if twins:
            self.weight *= 1.02 - np.max([self.match(g, *q)[0] for q in twins], 0)
        self.weight /= max(1e-6, self.weight.sum())       # all of them together: 1
        self.alone = False
        self.left = self.gone = 0.0                       # so much of it stayed behind, or went along and is another now

    def keep(self, along, seen, behind, far: bool):
        """What stayed behind does not belong to it. What is another now may have been covered for a moment. far: it has come away from where it was."""
        self.mate |= along & far             # this one travels with it: it cannot be found where both of them started
        self.misses = np.where(along, 0, self.misses + (seen & ~behind))
        stays = ~behind & (self.misses < 4)
        self.left += self.weight[behind].sum()
        if self.left > 0.3:                              # it came away from the page: what does neither is half of this and half of that
            stays &= along
            self.alone = True
        else:
            self.gone += self.weight[~stays & (self.mate if far else ~behind)].sum()
        self.at, self.z, self.weight, self.misses, self.mate, self.line = (v[stays] for v in (self.at, self.z, self.weight, self.misses, self.mate, self.line))

    def says(self, along, seen, behind) -> tuple[float, float]:
        """(for this place: 1 all of it to -1, what share of it neither goes along nor stays)"""
        bad = seen & ~along & ~behind
        a, b, c = (self.weight[q].sum() for q in (along, bad, behind))
        if self.alone and ((along | bad).sum() < 5 or a > 0.25 * (a + b)):       # a thing on its own way is known by that way; at its edges it covers now this, now that
            return a - b, 0.0
        return a - b, b / max(a + b + c, 0.1)

    def hidden(self, box, x: float, y: float, dx: float, dy: float) -> np.ndarray:
        """Which of the blocks are not all inside this frame, here or where they would be by now? What slides out of it did not
        become another. Only if the thing itself, at (x, y), would have moved inside of it."""
        if box is None or abs(dx) + abs(dy) < 1:
            return np.zeros(len(self.at), bool)
        l, t, r, d = box
        if not (l <= x < r and l <= x + dx < r and t <= y < d and t <= y + dy < d):
            return np.zeros(len(self.at), bool)
        p, q = self.at + np.minimum(0, (dx, dy)), self.at + BLOCK + np.maximum(0, (dx, dy))
        return (p[:, 0] < l) | (p[:, 1] < t) | (q[:, 0] > r) | (q[:, 1] > d)

    def match(self, g, dx: float, dy: float, least: float = 0.78):
        """For each block: does it look the same this far from where it was? None of those that would be outside count (inside: bool)."""
        H, W = g.shape
        bw, bh = BLOCK
        ix, iy = int(np.floor(dx)), int(np.floor(dy))
        fx, fy = dx - ix, dy - iy
        p = self.at + (ix, iy)
        inside = (p[:, 0] >= 1) & (p[:, 1] >= 1) & (p[:, 0] + bw + 2 <= W) & (p[:, 1] + bh + 2 <= H)
        same = np.zeros(len(p), bool)
        if inside.any():
            q = p[inside]
            r, c = q[:, 1, None, None] + np.arange(-1, bh + 2)[None, :, None], q[:, 0, None, None] + np.arange(-1, bw + 2)[None, None, :]
            b = _soft(g[r, c].astype(np.float32))
            b = (1 - fx) * b[:, :, :-1] + fx * b[:, :, 1:]
            b = _own((1 - fy) * b[:, :-1] + fy * b[:, 1:])
            same[inside] = (b * self.z[inside]).sum(1) >= least * np.maximum(np.sqrt((b * b).sum(1)), 3 * np.sqrt(bw * bh))
        return same, inside


class Track(list):
    """Where it was: (time, x, y). cut: at one place the film does not show how it got there. A list lost a line from one picture to
    the next, and now a button that looks just like it is in its place: two pictures tell as much as such a film."""
    cut = False


def replay(first: np.ndarray, shots: list, x: float, y: float, ts: float):
    """Where did the thing at (x, y) in the small picture `first` go in the pictures that came after it? Picture by picture, so that
    ten equal buttons cannot be mixed up: it moves only a little from one to the next, and what is around it goes along or stays
    where it was. A list of (time, x, y), or None as soon as neither is true (the page jumped, it was covered, its text is another)."""
    for half in HALF:
        if track := _replay(first, shots, x, y, ts, half):
            return track
    return None


def _replay(first, shots, x, y, ts, half):
    (w, h), (H, W) = half, first.shape
    l, t = round(x) - w // 2, round(y) - h // 2
    if l < 0 or t < 0 or l + w > W or t + h > H or np.ptp(first[t:t + h, l:l + w]) < 24:
        return None
    piece, track, before = Piece(first[t:t + h, l:l + w]), Track([(ts, float(x), float(y))]), 0.0
    ox, oy, last = x - l, y - t, len(shots) - 1
    a, b = max(0, l - TWINS[0]), max(0, t - TWINS[1])
    twins = [(a + px - l, b + py - t) for _, px, py in piece.finds(first[b:t + h + TWINS[1], a:l + w + TWINS[0]], 9)]
    group, leapt = _Group(first, round(x), round(y), half, [q for q in twins if abs(q[0]) + abs(q[1]) > 3]), False
    for k, (at, g) in enumerate(shots):
        if k < last and len(track) > 3 and at - track[-1][0] < STEP:
            continue
        if len(track) > 1:
            ex, ey, _, _ = way(track, at)
        else:
            _, ex, ey = track[-1]
        bx, by = track[-1][1] - x, track[-1][2] - y          # how far it had come
        stay, box = {}, _frame(first, g, x, y, ex, ey)
        l, t, r, d = box or (0, 0, W, H)
        gone = len(track) > 2 and not (l <= ex < r and t <= ey < d)      # it slid out of its frame: what looks like it elsewhere is another one
        for (rx, ry), most in ROOMS[0 if len(track) > 1 else 1:]:
            (_, qx, qy) = track[-1]                      # it may have stopped, too: where it was last is always looked at
            a, b, r, d = round(min(ex, qx) - ox) - rx, round(min(ey, qy) - oy) - ry, round(max(ex, qx) - ox) + w + rx, round(max(ey, qy) - oy) + h + ry
            a, b, r, d = max(0, a), max(0, b), min(W, r), min(H, d)
            best = None
            if r - a >= w and d - b >= h:
                for how, px, py in piece.finds(g[b:d, a:r]):
                    dx, dy = a + px + ox - x, b + py + oy - y
                    along, seen = group.match(g, dx, dy)
                    if abs(dx) + abs(dy) > 3 and not _changed(first, g, a + round(px), b + round(py), w, h) and group.weight[along & ~group.match(first, dx, dy)[0]].sum() <= 0.05 * group.weight.sum():
                        continue             # this one stood there before, and nothing around it is more like the target than it was then
                    near = max(abs(dx + x - ex), abs(dy + y - ey)) <= ROOMS[1][0][0]
                    if (group.alone or gone) and not near:
                        continue             # a thing on its own way does not jump; a page or a list may
                    if near and group.weight[along].sum() >= 0.1 * group.weight.sum():
                        seen &= along | ~group.hidden(box, x, y, dx, dy)
                    behind = np.zeros(len(along), bool)
                    for back in {(0.0, 0.0), (bx, by)}:      # what never went along, and what stopped just now
                        if (~along).any() and abs(dx - back[0]) + abs(dy - back[1]) > 0.3:
                            if back not in stay:
                                stay[back] = group.match(g, *back)[0]
                            behind |= stay[back] & ~along & ~(group.mate & (back == (0.0, 0.0)))
                    fit, torn = group.says(along, seen, behind)
                    fit += 0.4 * how - min(0.15, 0.004 * (abs(dx + x - ex) + abs(dy + y - ey)))      # of equals the one near the way; more than that a jump does not count against it
                    if best is None or fit > best[0]:
                        a_, b_ = group.weight[along].sum(), group.weight[behind].sum()
                        sure = max(abs(dx + x - ex), abs(dy + y - ey)) <= SURELY[0] or (near and a_ > 0.03 and b_ > 0.5)
                        best = fit, dx, dy, torn, (along, seen, behind), SURELY[1] if sure else 0
            if best is not None and best[3] <= max(most, best[5]):
                break
        else:
            return None
        (_, qx, qy), (along, seen, behind) = track[-1], best[4]
        a, b, c = (float(group.weight[q].sum()) for q in (along, seen & ~along & ~behind, behind))
        sx, sy = x + best[1] - qx, y + best[2] - qy
        jumped, stood = max(abs(x + best[1] - ex), abs(y + best[2] - ey)) > 3, abs(sx) + abs(sy) < 1
        other = b / max(a + b + c, 0.1) - before > CUT       # around it something is neither here nor there any more
        if leapt and not jumped:
            leapt, track.cut = False, stood                  # it goes on: that was where its way began, or a turn
        if jumped and (other or a < ALONG * (a + b + c)):
            leapt, track.cut = leapt or not track.cut, True  # (or: it went all alone)
        elif stood and other:
            track.cut = True
        before = b / max(a + b + c, 0.1)
        track.append((at, x + best[1], y + best[2]))
        if group.gone > 0.4 * (1 - group.left):
            return None                      # bit by bit it became another page
        group.keep(*best[4], abs(best[1]) + abs(best[2]) > 3)
    return track


def same(was, now, x: float, y: float, u: float, v: float, m: int = 6):
    """Is what is at (u, v) in `now` what was at (x, y) in `was`, in full size? (the piece, where it is in `now`, and the
    place in it that was pointed at, to a fraction of a pixel), or None. As large a piece as goes along as a whole. (u, v) may be m pixels off."""
    W, H = now.size
    for w, h in SIZES:
        l, t, a, b = round(u) - w // 2, round(v) - h // 2, round(x) - w // 2 - m, round(y) - h // 2 - m
        if min(l, t, a, b) < 0 or l + w > W or t + h > H or a + w + 2 * m > W or b + h + 2 * m > H:
            continue
        new = now.part(l, t, w, h)
        if np.ptp(new) < 24:
            continue
        piece = Piece(new)
        how, px, py = piece.find(was.part(a, b, w + 2 * m, h + 2 * m), (m, m))
        if how >= WHOLE:
            return piece, (l, t), (x - a - px, y - b - py)
    return None


def twins(a: np.ndarray, x: float, y: float) -> list:
    """How far away the lookalikes of what is at (x, y) are, in full size: looked for in half the size, and then right there.
    A straight edge looks the same a bit further along: that is still the same thing."""
    w, h = SIZES[2]
    l, t = round(x) - w // 2, round(y) - h // 2
    if l < 0 or t < 0 or l + w > a.shape[1] or t + h > a.shape[0]:
        return []
    g, piece = shrink(a[max(0, t - 2 * TWINS[1]) // 2 * 2:t + h + 2 * TWINS[1], max(0, l - 2 * TWINS[0]) // 2 * 2:l + w + 2 * TWINS[0]]), Piece(a[t:t + h, l:l + w])
    l0, t0, (H, W), out = max(0, l - 2 * TWINS[0]) // 2 * 2, max(0, t - 2 * TWINS[1]) // 2 * 2, a.shape, []
    i, j = (t - t0 + 1) // 2, (l - l0 + 1) // 2
    for _, px, py in Piece(g[i:i + h // 2, j:j + w // 2]).finds(g, 9):
        x, y = round(l + 2 * (px - j)), round(t + 2 * (py - i))
        if abs(x - l) + abs(y - t) > 6 and x >= 3 and y >= 3 and x + w + 3 <= W and y + h + 3 <= H:
            how, qx, qy = piece.find(a[y - 3:y + h + 3, x - 3:x + w + 3], (3, 3))
            if how >= HOLD and not (abs(x - l) < w and abs(y - t) < h and piece._alike(a[(y + t) // 2:(y + t) // 2 + h, (x + l) // 2:(x + l) // 2 + w])[0, 0] >= HOLD):
                out.append((x - 3 + qx - l, y - 3 + qy - t))
    return out


def spare(now, x: float, y: float, vx: float, vy: float) -> bool:
    """It moves, and its lookalikes with it: is there time between it and the next one, if the click is a little early or late?"""
    speed = float(np.hypot(vx, vy))
    if speed <= STILL:
        return True
    for dx, dy in now.twins(x, y):
        along, beside = abs(dx * vx + dy * vy) / speed, abs(dx * vy - dy * vx) / speed
        if beside < 20 and along - 20 < SPARE * speed:
            return False
    return True


def kept(was, now, x: float, y: float, u: float, v: float) -> bool:
    """In full size, where one name does not look like the next: is what was around (x, y) in `was` around (u, v) in `now`?
    What is in one line with it decides, if there is anything: the button of another line stands in just such a line."""
    a, b, (w, h) = was.gray, now.gray, SIZES[2]
    X, Y, (H, W) = round(x), round(y), a.shape
    l, t = X - w // 2, Y - h // 2
    if l < 0 or t < 0 or l + w > W or t + h > H:
        return False
    twins = was.twins(x, y)
    group = _Group(a, X, Y, (w, h), twins, (2 * AROUND[0], 2 * AROUND[1]), 2 * NEAR)
    dx, dy = u - x, v - y
    along, seen = group.match(b, dx, dy, CLEAR)
    behind = group.match(b, 0.0, 0.0, CLEAR)[0] & ~along if abs(dx) + abs(dy) > 1 else np.zeros(len(along), bool)
    if abs(dx) + abs(dy) > 3 and not _changed(a, b, round(u) - w // 2, round(v) - h // 2, w, h) and group.weight[along & ~group.match(a, dx, dy, CLEAR)[0]].sum() <= 0.05:
        return False                     # this one stood there before, and nothing around it is more like the target than it was then
    bad = seen & ~along & ~behind
    if bad.any() and (out := bad & group.hidden(_frame(a, b, x, y, u, v), x, y, dx, dy)).any():
        bad &= ~out
        if twins and along.sum() < 4:
            return False
    in_line = lambda q: float(group.weight[q & group.line].sum())      # noqa: E731
    if in_line(behind) > 0.4 * in_line(bad) + 0.05:           # what stood in its line stands there still: it goes its own way, and only at its edges may something be another
        return bool((along | bad).sum() < 4 or bad.sum() < 0.25 * (along | bad).sum())
    for q, most in (group.line, 0.3), (slice(None), 0.5):
        yes, no = group.weight[q][along[q]].sum(), group.weight[q][bad[q]].sum()
        if (along | bad)[q].sum() >= 4 and no > most * (yes + no):
            return False
    return True


class Way:
    """Something that moves, as far as it was followed, and a click that goes to it now. Most things get another color under the
    pointer, and when that shows is how far ahead the next click has to be aimed."""

    def __init__(self, track: list, piece: Piece, off: tuple[float, float]):
        (w, h), z = SIZES[-1], piece.z             # its middle will do, near the place where it must be, and what is around it stays as it is
        l, t = (min(max(0, round(o) - n // 2), m - n) for o, n, m in zip(off, (w, h), (piece.w, piece.h)))
        if np.ptp(z[t:t + h, l:l + w]) >= 24:
            piece, off = Piece(z[t:t + h, l:l + w]), (off[0] - l, off[1] - t)
        self.track, self.piece, self.off, self.light = track, piece, off, None
        self.scale = 1.0, 1.0                      # pixels of the picture for one of the screen

    def at(self, t: float) -> tuple[float, float] | None:
        """Where it is on the screen at the time t."""
        go = ahead(self.track, t)
        return go and (go[0] / self.scale[0], go[1] / self.scale[1])

    def seen(self, p) -> bool:
        """Look for it in the picture p, right where it should be: from there it is aimed at more exactly."""
        if p.ts <= self.track[-1][0] or (at := ahead(self.track, p.ts)) is None:
            return False
        (W, H), (ox, oy), (w, h) = p.size, self.off, (self.piece.w + 2 * JUMP, self.piece.h + 2 * JUMP)
        l, t = round(at[0] - ox) - JUMP, round(at[1] - oy) - JUMP
        if l < 0 or t < 0 or l + w > W or t + h > H:
            return False
        how, x, y = self.piece.find(p.part(l, t, w, h), (at[0] - ox - l, at[1] - oy - t))
        if how < HOLD or min(x, y) < 0.5 or x > 2 * JUMP - 0.5 or y > 2 * JUMP - 0.5:
            return False
        self.track.append((p.ts, l + x + ox, t + y + oy))
        return True

    def other(self, p) -> bool | None:
        """Is it lighter or darker in the picture p than the first time this was asked? None: it is not where it should be."""
        at, (W, H), (ox, oy) = ahead(self.track, p.ts), p.size, self.off
        if at is None:
            return None
        l, t, w, h = round(at[0] - ox) - JUMP, round(at[1] - oy) - JUMP, self.piece.w + 2 * JUMP, self.piece.h + 2 * JUMP
        if l < 0 or t < 0 or l + w > W or t + h > H:
            return None
        g = p.part(l, t, w, h)
        c = np.abs(self.piece._alike(g))         # dark letters on a light button may be light ones on a dark button now
        y, x = np.unravel_index(int(c.argmax()), c.shape)
        if c[y, x] < HOLD:
            return None
        x, y = round(x + ox), round(y + oy)
        light = float(np.median(g[max(0, y - 10):y + 10, max(0, x - 24):x + 24]))
        self.light = light if self.light is None else self.light
        return abs(light - self.light) >= 2


def lock(film, now, found, path: list | None = None, stop=None, limit: float = 1.0, lead: float = LEAD):
    """film: the pictures as they come; found: what same() said about `now`; path: where it was before, (time, x, y).
    (x, y, speed, its Way) in pixels of the picture for a click right away, or None if it cannot be followed. No Way: it stands still now."""
    W, H = now.size
    piece, (l, t), (ox, oy) = found
    w, h, t0, lost = piece.w, piece.h, time.monotonic(), 0
    track = [q for q in path or [] if q[0] < now.ts] + [(now.ts, l + ox, t + oy)]
    fresh = 1                                # places seen in full size: those before are only good enough to know where to look
    while time.monotonic() - t0 < limit and not (stop is not None and stop.is_set()):
        s = film.next(0.12)
        if s is None and len(track) > 1 and way(track, track[-1][0])[2] > STILL:
            s = film.next(HALT - 0.12)
        if s is None:                        # no new picture: it stands still now, where it was last, or the whole desktop hangs
            return (*track[-1][1:], 0.0, None) if film.alive() else None
        if s.ts <= track[-1][0]:
            continue
        if len(track) > 1:
            ex, ey, speed, _ = way(track, s.ts)
        else:
            (_, ex, ey), speed = track[-1], 0.0
        room = ROOM + 32
        if len(track) > 2:                   # a lookalike that is further away than it can have come is another one
            q = np.array(track[-6:])
            room = min(ROOM, JUMP + round(2 * (s.ts - track[-1][0] + SHAKE) * float((np.hypot(*np.diff(q[:, 1:], axis=0).T) / np.maximum(np.diff(q[:, 0]), 0.01)).max())))
        l, t = round(ex - ox) - room, round(ey - oy) - room
        r, d = min(W, l + w + 2 * room), min(H, t + h + 2 * room)
        l, t = max(0, l), max(0, t)
        if r - l < w or d - t < h:
            return None                      # it went out of the picture
        how, px, py = piece.find(s.part(l, t, r - l, d - t), (ex - ox - l, ey - oy - t))
        if how < HOLD or (px < 0.5 and l) or (py < 0.5 and t) or (px > r - l - w - 0.5 and r < W) or (py > d - t - h - 0.5 and d < H):
            lost += 1                        # (at the edge of what was searched: it goes on being more alike outside, and what is there is another one)
            if lost > 2:
                return None
            continue
        track.append((s.ts, l + px + ox, t + py + oy))
        fresh += 1
        if film.waiting() or fresh < (3 if path else LAST):
            continue
        at = time.monotonic()
        if at - s.ts > LATE and (at - s.ts > OLDEST or not foretold(track, at - s.ts + lead)):
            continue
        if go := ahead(track, at + lead):
            return (*go, Way(track, piece, (ox, oy))) if 0 <= go[0] < W and 0 <= go[1] < H else None
    return None
