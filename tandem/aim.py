"""A click by position: is that place still what the model pointed at, and if the thing moved, where is it now?

follow.py answers this from two pictures. Here is what goes around it: keeping the picture the model decided on, comparing
only the window it is about, waiting for a page that is still moving, telling colors apart, and the places that never
stand still (a video, a game), which have no look of their own.
"""
from __future__ import annotations

import time

import numpy as np

from . import follow, lead, lines

WAIT, PAUSE = 1.2, 0.12      # so long a place that changed gets to come to rest, and how often it is looked at
HUNT = 0.6                   # something that is on its way is aimed at for so long
TRIES, SLOW = 3, 4.0         # but so often at least: on a slow computer one try can take all of that time. After so many seconds no new one begins
RESTS = 0.4                  # most things that move come to rest by then (a banner that slides in); the others are followed
BLIND = 0.3                  # what the screen showed is kept from so long after the picture was taken at the latest, in seconds
ONTIME = 0.06                # seconds: a click on something that moves is made so soon after the last aim, and the picture that was aimed from is at most this much older than lead.LATE by then, or it is not made at all
MOST = 2.0                   # and all of this together takes no longer
APART = 12                   # pixels: further from each other, the film and the two pictures do not mean the same thing
SPOT = (48, 28)              # the place itself, in pixels
LINE = (960, 32)             # what is in one line with it, in pixels
AGAIN = 3                    # so often it is judged anew if that changed while it was being judged
TINT = 26                    # its color may differ this much (0-255)
STILL = "nothing changed around it"


class Still:
    """A picture of the screen in its full size, as it came, with where the windows were. It is read only if a click needs it."""

    def __init__(self, pixels, order: str = "RGB", ts: float | None = None, size: tuple | None = None, some=None):
        self._pixels, self.order, self._gray = pixels, order, None
        self.taken = time.monotonic()                         # on a screen that stands still the newest picture may be old, and still be right now
        self.ts = self.taken if ts is None else ts            # when it came
        self._size, self._some = size, some                   # some(l, t, w, h): only this part of it, without copying all of it
        self.win, self.box, self.parts, self.own = None, None, [], []
        self._twins = {}
        self.hand = self.tip = None      # the box of the mouse pointer, if it is in the picture, and what it points at

    @property
    def pixels(self) -> np.ndarray:
        if callable(self._pixels):
            self._pixels = self._pixels()
        return self._pixels

    @property
    def gray(self) -> np.ndarray:
        if self._gray is None:
            self._gray = follow.gray(self.rgb(self.pixels))
        return self._gray

    def twins(self, x: float, y: float) -> list:
        """How far away what looks just like the thing at (x, y) is."""
        if (x, y) not in self._twins:
            self._twins[x, y] = lead.twins(self.gray, x, y)
        return self._twins[x, y]

    @property
    def size(self) -> tuple[int, int]:
        return self._size or self.pixels.shape[1::-1]

    def part(self, l: int, t: int, w: int, h: int) -> np.ndarray:
        """This part of it, in gray."""
        if self._gray is not None:
            return self._gray[t:t + h, l:l + w]
        return follow.gray(self.rgb(self._some(l, t, w, h) if self._some and callable(self._pixels) else self.pixels[t:t + h, l:l + w]))

    def rgb(self, p: np.ndarray) -> np.ndarray:
        return p if p.ndim == 2 or self.order[:3] == "RGB" else p[..., [self.order.index(c) for c in "RGB"]]


def take(b, fresh: bool = False) -> Still | None:
    """The picture that belongs to the frame the model gets, or (fresh) the newest one there is."""
    s = b.still(fresh)
    if s is None:
        return None
    a = b.active_window() if hasattr(b, "active_window") else None
    s.win = (a or {}).get("id")
    s.box = next((tuple(w["box"]) for w in b.windows() if a and w.get("id") == a["id"]), None)
    s.parts = [tuple(p) for p in b.focus_boxes()]
    s.hand, s.tip = b.pointer_box(), b.cursor()
    s.own = [] if b.overlay_hidden else [tuple(o) for o in b.overlay_boxes()]
    return s


def _followed(b, was: Still, x: float, y: float, screen) -> lead.Track:
    """The thing's way through everything the screen showed since `was`: (time, x, y) in pixels of the picture, or nothing."""
    m = b.memory
    shots = m.since(was.ts) if m is not None and m.begin - was.taken < BLIND else []
    if not shots:
        return lead.Track()
    p = was.pixels
    g = lead.shrink(p[..., was.order.index("G")] if p.ndim == 3 else p)
    s = p.shape[1] / screen[0], p.shape[0] / screen[1]
    small = lead.replay(g, shots, (x * s[0] - 0.5) / 2, (y * s[1] - 0.5) / 2, min(was.taken, shots[0][0] - 1e-3)) or lead.Track()
    path = lead.Track((t, 2 * u + 0.5, 2 * v + 0.5) for t, u, v in small)
    path.cut = small.cut
    return path


def drifts(b, was: Still | None, x: float, y: float) -> bool:
    """Is what was drawn at this place still on its way? Chrome goes on listing a button where it stood seconds ago while it slides over the screen."""
    if was is None or b.memory is None:
        return False
    with b.film() as film:
        path = _followed(b, was, x, y, b.screen_size())
        if len(path) < 3 or lead.way(path, path[-1][0])[2] <= lead.STILL:
            return False
        return all(film.next(0.1) for _ in range(2))         # a screen that stands still sends no more pictures: then it came to rest there


def restless(b, x: float, y: float, wait: float = 0.07) -> bool:
    """Does the picture at this place change right now? A screen that stands still sends no pictures at all."""
    screen, last = b.screen_size(), None
    with b.film() as film:
        for _ in range(4):
            s = film.next(wait)
            if s is None:
                return False
            spot = _spot(s, x, y, screen)
            if last is not None and not np.array_equal(spot, last):
                return True
            last = spot
    return False


def fits(g: np.ndarray, box, others=(), k: int = 1) -> bool | None:
    """Is this piece of text drawn exactly in the box it is listed in (in pixels of the gray picture g; k: 2 on a screen set to 200 %)?
    others: the boxes of the texts around it. None: that cannot be told (a photo behind it, one of the others touches it)."""
    (x, y, w, h), m = box, 5 * k
    if x < m or y < 0 or x + w + m > g.shape[1] or y + h > g.shape[0] or w < 5 * k or not 8 * k <= h <= 90 * k:
        return None
    c = g[y:y + h, x - m:x + w + m].astype(np.int16)
    n = np.bincount(c.ravel(), minlength=256)
    ground = int(n.argmax())
    d = np.abs(c - ground)
    top = d.max()
    if top < 24:
        return False                             # nothing is written there
    if n[max(0, ground - 6):ground + 7].sum() < 0.45 * c.size:
        return None
    ink = d > max(16, 0.3 * top)
    cols, rows = ink.any(0), np.flatnonzero(ink.any(1))
    inside, near = np.flatnonzero(cols[m:m + w]), 3 * k + 0.05 * h
    if not len(inside):
        return False
    gap = int(np.diff(inside).max()) - 1 if len(inside) > 1 else 0
    if inside[0] > near or w - 1 - inside[-1] > near or gap > 0.6 * h + 2 * k or rows[-1] < 0.6 * h or rows[0] > 0.5 * h:
        return False                             # it begins or ends somewhere else, or there is a hole in it
    left, right = cols[k:4 * k].any(), cols[m + w + k:m + w + 4 * k].any()
    if not (left or right):
        return True
    line = [q for q in others if q[1] < y + h and q[1] + q[3] > y]      # it goes on, and nothing is listed there: that is a longer word
    return None if (left and any(abs(q[0] + q[2] - x) < 14 * k for q in line)) or (right and any(abs(q[0] - x - w) < 14 * k for q in line)) else False


def belied(b, own, around) -> bool | None:
    """Does the picture contradict what is listed? own, around: the boxes in which the words of a thing and the ones next to it are
    listed. Measured on 1,723 things of real pages: wrong for 7 of 100 that are listed right (then the browser presses them, that
    is all), and right for 98 of 100 with words of their own if the list is off by exactly one lookalike (88 without)."""
    s = b.still(True) if own or around else None
    if s is None:
        return None
    screen = b.screen_size()
    f = s.size[0] / screen[0], s.size[1] / screen[1]
    boxes = [tuple(round(v * f[i % 2]) for i, v in enumerate(q)) for q in (*own, *around)]
    k = max(1, round(f[0]))                      # a screen set to 200 % has twice the pixels
    l, t = (max(0, min(q[i] for q in boxes) - 5 * k) for i in (0, 1))
    r, d = (min(s.size[i], max(q[i] + q[i + 2] for q in boxes) + 5 * k) for i in (0, 1))
    if r <= l or d <= t:
        return None
    g = s.part(l, t, r - l, d - t)
    boxes = [(q[0] - l, q[1] - t, *q[2:]) for q in boxes]
    says = [fits(g, q, [p for p in boxes if p != q], k) for q in boxes]
    same = lambda p, q: all(min(p[i] + p[i + 2], q[i] + q[i + 2]) - max(p[i], q[i]) > 0.3 * min(p[i + 2], q[i + 2]) for i in (0, 1))      # noqa: E731
    # two words cannot be drawn at one place: the other one is meant for screen readers only
    says = [None if v is not True and any(u is True and same(p, q) for u, q in zip(says, boxes)) else v for v, p in zip(says, boxes)]
    mine, no, yes = says[:len(own)], says[len(own):].count(False), says[len(own):].count(True)
    if True in mine:
        return no >= 2 and no >= yes             # a lookalike stands there: its own word fits, but not what is around it
    if False in mine or no > yes:
        return True
    return False if yes else None


def _in(box, x, y) -> bool:
    return box[0] <= x < box[0] + box[2] and box[1] <= y < box[1] + box[3]


def _cut(g: np.ndarray, x: int, y: int, w: int, h: int) -> np.ndarray:
    """This box of the picture; what hangs over the edge of the screen is black."""
    H, W = g.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if (x0, y0, x1, y1) == (x, y, x + w, y + h):
        return g[y:y + h, x:x + w]
    out = np.zeros((h, w, *g.shape[2:]), g.dtype)
    if x1 > x0 and y1 > y0:
        out[y0 - y:y1 - y, x0 - x:x1 - x] = g[y0:y1, x0:x1]
    return out


def _spot(s: Still, x: float, y: float, screen, size=SPOT) -> np.ndarray:
    p = s.pixels
    return _cut(p, round(x * p.shape[1] / screen[0]) - size[0] // 2, round(y * p.shape[0] / screen[1]) - size[1] // 2, *size)


def altered(b, was: Still | None, old, new) -> bool:
    """Does it look different from what the model saw? old, new: its box then and now."""
    now = b.still(True) if was is not None else None
    if now is None:
        return False
    screen, size = b.screen_size(), tuple(max(8, round(min(new[2 + i], most) * now.size[i] / b.screen_size()[i])) for i, most in enumerate((240, 80)))
    p, q = (_spot(s, k[0] + k[2] / 2, k[1] + k[3] / 2, screen, size).astype(np.int16) for s, k in ((was, old), (now, new)))
    d = np.abs(p - q)
    return bool(((d if d.ndim == 2 else d.max(-1)) > TINT).mean() > 0.3)


def hidden(b, was: Still, x: float, y: float) -> bool:
    """Is what the model saw at this place nowhere to be seen? Then it did not move away: something is in front of it."""
    now = take(b, True)
    return now is not None and compare(was, now, x, y, b.screen_size()).say == "changed"


def _old(b, now: Still, x: float, y: float, screen) -> bool:
    """Judging takes a moment, on a busy computer a third of a second: did its line change meanwhile?"""
    new = b.still(True)
    return new is not None and new.size == now.size and not np.array_equal(_spot(now, x, y, screen, LINE), _spot(new, x, y, screen, LINE))


def _other_tint(was: Still, x: float, y: float, now: Still, u: float, v: float, screen) -> bool:
    """Is it of another color now (however light it is), as far as no mouse pointer covers it?"""
    p, q = _spot(was, x, y, screen), _spot(now, u, v, screen)
    if p.ndim == 2 or q.ndim == 2:
        return False
    s, free = was.pixels.shape[1] / screen[0], np.ones(p.shape[:2], bool)
    for hand, a, b in ((was.hand, x, y), (now.hand, u, v)):
        if hand:
            l, t = round((hand[0] - a) * s) + SPOT[0] // 2, round((hand[1] - b) * s) + SPOT[1] // 2
            free[max(0, t):max(0, t + round(hand[3] * s)), max(0, l):max(0, l + round(hand[2] * s))] = False
    for r in (6, 14):                # the very middle, or a bit around it
        part = np.s_[SPOT[1] // 2 - r:SPOT[1] // 2 + r, max(0, SPOT[0] // 2 - 2 * r):SPOT[0] // 2 + 2 * r]
        if free[part].sum() >= 60:
            c, d = (o.rgb(k[part][free[part]]).astype(np.int16) for o, k in ((was, p), (now, q)))
            c, d = (np.sort(e[:, ::2] - e[:, 1:2], 0) for e in (c, d))
            return float((np.abs(c - d) > TINT).mean(0).max()) > 0.35      # how much of it has which color: letters may be a pixel further, and at an edge a part of it is what lies behind
    return False


def compare(was: Still, now: Still, x: float, y: float, screen, again: bool = False) -> follow.Found:
    """(x, y) on the screen when `was` was taken: where is it in `now`? again: this place was refused just now, and the model still means it."""
    A, B = was.pixels, now.pixels
    if A.shape != B.shape:
        return follow.Found("changed", x, y, "the screen has another size now")
    sx, sy = A.shape[1] / screen[0], A.shape[0] / screen[1]
    size = lambda q: q[2] * q[3]     # noqa: E731   an open menu or a dialog is smaller than the window it belongs to
    old = min((q for q in [*was.parts, was.box] if q and _in(q, x, y)), key=size, default=(0, 0, *screen))
    new = now.box if old == was.box and now.win == was.win and now.box else old
    (ax, ay, aw, ah), (bx, by, bw, bh) = ([round(v * s) for v, s in zip(q, (sx, sy, sx, sy))] for q in (old, new))
    w, h = max(aw, bw), max(ah, bh)
    a, b = was.gray, now.gray
    if was.own or now.own:           # OpenView's own panel is no part of the page
        b = b.copy()
        for q in was.own + now.own:
            l, t, r, u = max(0, int(q[0] * sx)), max(0, int(q[1] * sy)), int((q[0] + q[2]) * sx) + 1, int((q[1] + q[3]) * sy) + 1
            b[t:u, l:r] = a[t:u, l:r]
    hands = [(o.hand[0] * sx - l, o.hand[1] * sy - t, o.hand[2] * sx, o.hand[3] * sy) if o.hand else None for o, l, t in ((was, ax, ay), (now, bx, by))]
    a, b, u, v = _cut(a, ax, ay, w, h), _cut(b, bx, by, w, h), x * sx - ax, y * sy - ay
    f = follow.follow(a, b, u, v, hands=hands, tip=(was.tip[0] * sx - ax, was.tip[1] * sy - ay) if was.tip else None)
    if f.why not in (STILL, follow.COVERED):
        f = lines.which(*(lines.uncovered(g, hands) for g in (a, b)), u, v, f, max(1, round(sx)), again)
    if f.say == "changed":
        f.x, f.y = x, y
        return f
    if f.why == STILL and (ax, ay) == (bx, by):
        f.x, f.y = x, y
    else:
        f.x, f.y = (f.x + bx) / sx, (f.y + by) / sy
        if f.say == "same" and (ax, ay) != (bx, by):
            f.say = "moved"
    if _other_tint(was, x, y, now, f.x, f.y, screen):
        return follow.Found("changed", x, y, "it has another color now", f.sure, f.candidates)
    return f


def _same_line(was: Still, now: Still, x: float, y: float, u: float, v: float, k: float = 1) -> bool:
    """In pixels of the picture: is the line at (u, v) the one that was at (x, y)? Lines of a list may differ in one digit only, and that is far too
    little for the film to notice. k: 2 on a screen set to 200 %."""
    hands = [[n * k for n in o.hand] if o.hand else None for o in (was, now)]
    return abs(u - x) >= 1 or not lines.another(*(lines.uncovered(o.gray, hands) for o in (was, now)), x, y, v, max(1, round(k)))


def _is_it(found, was: Still, now: Still, x: float, y: float, screen) -> bool:
    """It looks the same in full size. Its color and what is around it, too?"""
    (_, (l, t), (ox, oy)), sx, sy = found, now.size[0] / screen[0], now.size[1] / screen[1]
    return (not _other_tint(was, x, y, now, (l + ox) / sx, (t + oy) / sy, screen) and lead.kept(was, now, x * sx, y * sy, l + ox, t + oy)
            and (not was.twins(x * sx, y * sy) or _same_line(was, now, x * sx, y * sy, l + ox, t + oy, sx)))


def _ahead(b, film, was: Still, x: float, y: float, screen, path: list, stop=None, now: Still | None = None, limit: float = 1.0) -> follow.Found | None:
    """It keeps moving: follow it in full size from here on, and say where it will be when the button is pressed."""
    sx, sy = was.size[0] / screen[0], was.size[1] / screen[1]
    was.twins(x * sx, y * sy)            # what takes long and needs only the old picture comes first: the new one is out of date soon
    now = now or b.still(True)
    if now is None or now.size != was.size:
        return None
    u, v, speed, _ = lead.way(path, now.ts) if len(path) > 1 else (*path[-1][1:], 0.0, 0.0)
    found = lead.same(was, now, x * sx, y * sy, u, v, 6 + min(14, round(0.02 * speed)))
    if found is None or not _is_it(found, was, now, x, y, screen):
        return None
    if len(path) > 1:
        (x0, y0, _, _), (x1, y1, _, _) = (lead.way(path, path[-1][0] + q) for q in (0, 0.05))
        if not lead.spare(now, found[1][0] + found[2][0], found[1][1] + found[2][1], (x1 - x0) / 0.05, (y1 - y0) / 0.05):
            return None
    go = lead.lock(film, now, found, path if len(path) > 1 else None, stop=stop, limit=limit, lead=b.lag())
    if go and go[3]:
        go[3].scale = sx, sy
    by = max(time.monotonic(), go[3].track[-1][0] + lead.LATE if go and go[3] else 0.0) + ONTIME      # a fresh picture leaves time to ask which window is in front
    return go and follow.Found("moves", go[0] / sx, go[1] / sy, f"{go[2]:.0f} pixels a second", 1.0, 1, by, go[3])


def _agrees(b, was: Still, now: Still, x: float, y: float, f: follow.Found, screen) -> bool:
    """Two pictures name a place. If there is a film of what happened in between, was the thing there when the second one was taken?"""
    film = _followed(b, was, x, y, screen)
    path = [q for q in film if q[0] <= now.ts + 0.02]
    if film.cut or len(path) < 2:
        return True
    u, v, speed, _ = lead.way(path, max(now.ts, path[-1][0]))
    sx, sy = was.size[0] / screen[0], was.size[1] / screen[1]
    return max(abs(f.x * sx - u), abs(f.y * sy - v)) <= APART + 0.1 * speed or not _same_line(was, now, x * sx, y * sy, u, v, sx)


def _by_film(b, was: Still, x: float, y: float, screen) -> follow.Found | None:
    """Two pictures cannot tell which of several it is, but the pictures in between show where it went. Only if it is the same in full size, and rests."""
    path, now = _followed(b, was, x, y, screen), b.still(True)
    if not path or path.cut or now is None or now.size != was.size or now.ts > path[-1][0] + 0.05:      # there is a newer picture than the film has
        return None
    (_, u, v), sx, sy = path[-1], now.size[0] / screen[0], now.size[1] / screen[1]
    found = lead.same(was, now, x * sx, y * sy, u, v)
    if found is None or not _is_it(found, was, now, x, y, screen) or not _same_line(was, now, x * sx, y * sy, found[1][0] + found[2][0], found[1][1] + found[2][1], sx):
        return None
    _, (l, t), (ox, oy) = found
    return follow.Found("moved", (l + ox) / sx, (t + oy) / sy, "followed picture by picture", 1.0, 1)


def check(b, was: Still, x: float, y: float, before: Still | None = None, again: bool = False, stop=None, wait: float = WAIT) -> follow.Found:
    """Right before the click. before: a picture from a moment before `was`; again: the same place was refused just now.
    "same" or "moved": click at Found.x, Found.y. "moves": there too, but at once, that is where it will be.
    "changed": do not click."""
    screen, t0, spots, places, more, tries = b.screen_size(), time.time(), [], [], AGAIN, 0
    rested = None                        # when the last picture came, if it seems to have come to rest for want of newer ones
    with b.film() as film:
        def hunt():
            """Is it on its way? Then there is no need to wait for it, nor to tell it from its lookalikes."""
            nonlocal tries, rested
            rested = None
            while True:
                asked = time.monotonic()     # following it can take longer than HALT on a slow computer: that is not the screen standing still
                path = _followed(b, was, x, y, screen)
                if len(path) < 3 or lead.way(path, path[-1][0])[2] <= lead.STILL:
                    return None
                if asked - path[-1][0] > lead.HALT and film.alive():
                    rested = path[-1][0]     # it came to rest long ago: a screen that stands still sends no more pictures. Or the next one is late
                    return None
                if go := _ahead(b, film, was, x, y, screen, path, stop, limit=max(0.35, HUNT - (time.time() - t0))):
                    return go
                tries += 1
                if time.time() - t0 > (HUNT if tries >= TRIES else SLOW) or (stop is not None and stop.is_set()):
                    return None
                time.sleep(0.04)             # it passes a lookalike just now, or something passes in front of it: once more in the next pictures
        if go := hunt():
            return go
        left = lambda: MOST - (time.time() - t0)     # noqa: E731
        while True:
            if rested is not None and b.memory is not None and b.memory.newest() > rested and time.time() - t0 < SLOW and (go := hunt()):
                return go                    # a picture came after all, only late: it had not come to rest
            now = take(b, True)
            if now is None:
                return follow.Found("same", x, y, "no picture")
            f = compare(was, now, x, y, screen, again)
            if f.say != "changed" and f.why != STILL and not _agrees(b, was, now, x, y, f, screen):
                f = follow.Found("changed", x, y, "it went another way", f.sure, f.candidates)
            if f.say != "changed":
                if f.why != STILL:
                    time.sleep(0.03)         # the same place must look the same twice, or it is still on its way
                if not _old(b, now, f.x, f.y, screen):
                    return f
                more -= 1                    # something in its line may never stand still: then the place itself is enough
                if more <= 0 and np.array_equal(_spot(now, f.x, f.y, screen), _spot(b.still(True), f.x, f.y, screen)):
                    return f
                if f.why == STILL and time.time() - t0 < wait:
                    continue
                places.append((f.x, f.y))
                if time.time() - t0 >= RESTS and len(places) > 1 and places[-1] != places[-2] and left() > 0.2:
                    sx, sy = now.size[0] / screen[0], now.size[1] / screen[1]
                    if go := _ahead(b, film, was, x, y, screen, [(now.ts, f.x * sx, f.y * sy)], stop, now, min(1.0, left())):
                        return go
                f = follow.Found("changed", x, y, "it is still moving", f.sure, f.candidates)
            elif f.why in follow.WHICH and (g := _by_film(b, was, x, y, screen)):
                time.sleep(0.03)
                if (h := _by_film(b, was, x, y, screen)) and max(abs(g.x - h.x), abs(g.y - h.y)) < 1:
                    return h
            spots.append(_spot(now, x, y, screen))
            if (time.time() - t0 >= wait and len(spots) > 1) or (stop is not None and stop.is_set()):
                break                    # (two looks at least: on a 4K screen one of them takes longer than all of `wait`)
            if not places:
                time.sleep(PAUSE)
    lives = len(spots) > 2 and all(not np.array_equal(p, q) for p, q in zip(spots, spots[1:]))
    moved_then = before is not None and before.pixels.shape == was.pixels.shape and not np.array_equal(_spot(before, x, y, screen), _spot(was, x, y, screen))
    if lives and (moved_then or again):
        return follow.Found("same", x, y, "it never stands still")      # a video, a game: the place itself was meant
    return f
