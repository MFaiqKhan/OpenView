"""Reflexes: fast local loops that act on the screen without asking the model for every move.

The model is too slow for things that change faster than its 1-3 seconds per step. A reflex is started by one
model step ("play tetris for 90 seconds", "watch until the words 'Export finished' show"), looks at the screen
several times a second, acts by itself, and gives the model a short report when it ends.

Every reflex ends at once when the user presses Stop, and hands back when the user takes the mouse or keyboard.

  Tetris   finds the well by moving the falling piece to both walls, reads the cells from the pixels, scores
           every place the piece could land (Dellacherie's features with El-Tetris weights) and steers it there.
  watch    waits until words show up or go away, until the screen stops changing, or until it changes;
           it may click the words when they show (only words the user's own task names: the caller checks that).
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field

import numpy as np

# ---------------------------------------------------------------------------------------------- the board

COLS = 10
ROTATE_KEYS = ["Up", "x", "z", "w"]


@dataclass
class Well:
    """Where the game's well is, in frame pixels."""
    x0: float
    y0: float
    cw: float
    ch: float
    rows: int
    cols: int = COLS
    bg: np.ndarray = field(default_factory=lambda: np.zeros(3))

    def box(self):
        return (int(self.x0), int(self.y0), int(self.cols * self.cw), int(self.rows * self.ch))


def cell_colors(frame: np.ndarray, w: Well) -> np.ndarray:
    """Mean colour of the middle of every cell: rows x cols x 3."""
    out = np.zeros((w.rows, w.cols, 3))
    m = 0.3
    for r in range(w.rows):
        y0, y1 = int(w.y0 + (r + m) * w.ch), int(w.y0 + (r + 1 - m) * w.ch) + 1
        for c in range(w.cols):
            x0, x1 = int(w.x0 + (c + m) * w.cw), int(w.x0 + (c + 1 - m) * w.cw) + 1
            out[r, c] = frame[y0:y1, x0:x1].reshape(-1, frame.shape[2])[:, :3].mean(axis=0)
    return out


def occupied(frame: np.ndarray, w: Well, tol: float = 55.0) -> np.ndarray:
    """True where a cell holds a block: its colour is far from the empty well's. Many games draw a faint
    "ghost" where the piece would land; it is far less far from the empty colour than real blocks, so the
    line moves up to half of what the real blocks reach."""
    d = np.linalg.norm(cell_colors(frame, w) - w.bg, axis=2)
    strong = d[d > tol]
    if strong.size >= 4:
        tol = max(tol, 0.5 * float(np.percentile(strong, 75)))
    return d > tol


def components(grid: np.ndarray) -> list[list[tuple[int, int]]]:
    seen = np.zeros_like(grid, bool)
    out = []
    R, C = grid.shape
    for r in range(R):
        for c in range(C):
            if grid[r, c] and not seen[r, c]:
                stack, comp = [(r, c)], []
                seen[r, c] = True
                while stack:
                    a, b = stack.pop()
                    comp.append((a, b))
                    for da, db in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        x, y = a + da, b + db
                        if 0 <= x < R and 0 <= y < C and grid[x, y] and not seen[x, y]:
                            seen[x, y] = True
                            stack.append((x, y))
                out.append(comp)
    return out


def norm(cells) -> tuple:
    r0 = min(r for r, _ in cells)
    c0 = min(c for _, c in cells)
    return tuple(sorted((r - r0, c - c0) for r, c in cells))


def rotations(cells) -> list[tuple]:
    """The distinct shapes of a piece under rotation, each with its cells from the top left."""
    out, cur = [], norm(cells)
    for _ in range(4):
        if cur not in out:
            out.append(cur)
        cur = norm([(c, -r) for r, c in cur])
    return out


def split_piece(grid: np.ndarray):
    """(falling piece cells, the rest) or (None, grid). The piece is the highest group of exactly 4 cells that
    floats free of the rest; a ghost piece (same shape straight below it) is not part of the stack."""
    comps = components(grid)
    top = [k for k in comps if len(k) == 4]       # anywhere: a game that runs already has its piece half way down
    if not top:
        return None, grid
    piece = min(top, key=lambda k: min(r for r, _ in k))
    rest = grid.copy()
    for r, c in piece:
        rest[r, c] = False
    shape, cols = norm(piece), sorted({c for _, c in piece})
    for k in comps:
        if k is not piece and len(k) == 4 and norm(k) == shape and sorted({c for _, c in k}) == cols \
                and min(r for r, _ in k) > max(r for r, _ in piece):
            for r, c in k:
                rest[r, c] = False
    return piece, rest


# ---------------------------------------------------------------------------------------------- choosing a place

W_LAND, W_ERODE, W_ROWT, W_COLT, W_HOLES, W_WELLS = (-4.500158825082766, 3.4181268101392694, -3.2178882868487753,
                                                    -9.348695305445199, -7.899265427351652, -3.3855972247263626)


def drop_row(stack: np.ndarray, shape, x: int) -> int | None:
    """The row offset where the shape comes to rest with its left column at x."""
    R, C = stack.shape
    if x < 0 or x + max(c for _, c in shape) >= C:
        return None
    y = -min(r for r, _ in shape)
    if any(stack[r + y, c + x] for r, c in shape if r + y >= 0):
        return None
    while all(r + y + 1 < R and (r + y + 1 < 0 or not stack[r + y + 1, c + x]) for r, c in shape):
        y += 1
    return y


def score(stack: np.ndarray, shape, x: int, y: int) -> tuple[float, np.ndarray, int]:
    R, C = stack.shape
    g = stack.copy()
    for r, c in shape:
        if r + y < 0:
            return -1e9, g, 0
        g[r + y, c + x] = True
    full = [r for r in range(R) if g[r].all()]
    eroded = len(full) * sum(1 for r, _ in shape if r + y in full)
    land = R - (y + (min(r for r, _ in shape) + max(r for r, _ in shape)) / 2) - 0.5
    if full:
        g = np.vstack([np.zeros((len(full), C), bool), np.delete(g, full, axis=0)])
    padded = np.hstack([np.ones((R, 1), bool), g, np.ones((R, 1), bool)])
    rowt = int((padded[:, 1:] != padded[:, :-1]).sum())
    vert = np.vstack([np.zeros((1, C), bool), g, np.ones((1, C), bool)])
    colt = int((vert[1:] != vert[:-1]).sum())
    holes, wells = 0, 0
    for c in range(C):
        col = g[:, c]
        filled = np.flatnonzero(col)
        if filled.size:
            holes += int((~col[filled[0]:]).sum())
        depth = 0
        for r in range(R):
            left = c == 0 or g[r, c - 1]
            right = c == C - 1 or g[r, c + 1]
            if not g[r, c] and left and right:
                depth += 1
                wells += depth
            else:
                depth = 0
    s = W_LAND * land + W_ERODE * eroded + W_ROWT * rowt + W_COLT * colt + W_HOLES * holes + W_WELLS * wells
    return s, g, len(full)


def best_place(stack: np.ndarray, piece) -> tuple[tuple, int] | None:
    """(shape to turn the piece into, its left column)."""
    best = None
    for shape in rotations(piece):
        for x in range(stack.shape[1]):
            y = drop_row(stack, shape, x)
            if y is None:
                continue
            s = score(stack, shape, x, y)[0] - 0.01 * abs(x - min(c for _, c in piece))
            if best is None or s > best[0]:
                best = (s, shape, x)
    return (best[1], best[2]) if best else None


# ---------------------------------------------------------------------------------------------- running

class Reflex:
    """The common part: frames, keys, the stop button and the user's hands."""

    def __init__(self, b, stop: threading.Event | None = None, status=None, hands=None, deadline: float | None = None):
        self.b = b
        self.stop = stop or threading.Event()
        self.status = status or (lambda text: None)
        self.hands = hands or (lambda since: False)          # True: the user took the mouse or keyboard after `since`
        self.deadline = deadline
        self.t0 = time.time()
        self.why = ""

    def frame(self, after: float = 0.0, timeout: float = 1.0) -> np.ndarray:
        """A frame taken after the given time (so it shows what a key just did)."""
        end = time.time() + timeout
        while True:
            f, ts = self.b.frame()
            if f is not None and (ts or 0) >= after or time.time() > end:
                return f
            time.sleep(0.01)

    def key(self, k: str):
        self.b.key(k)

    def going(self) -> bool:
        if self.stop.is_set():
            self.why = "stopped"
        elif self.deadline is not None and time.time() >= self.deadline:
            self.why = "time is up"
        elif self.hands(self.t0):
            self.why = "the user took the mouse or keyboard"
        else:
            return True
        return False




def piece_path(moved, steps=(), block: int = 8):
    """Of everything that changed while the piece was swept left and right, keep the piece's own path: the connected
    patch whose changes move left after Left and right after Right, plus the patches in the same columns (the ghost
    piece). Carousels, videos and tickers beside the game change too, but not with the keys."""
    h, w = moved.shape
    H, W = h // block, w // block
    if H == 0 or W == 0:
        return moved
    g = moved[:H * block, :W * block].reshape(H, block, W, block).any(axis=(1, 3))
    lab = np.zeros((H, W), np.int32)
    boxes = []
    for y0, x0 in zip(*np.nonzero(g)):
        if lab[y0, x0]:
            continue
        n = len(boxes) + 1
        lab[y0, x0] = n
        todo, cnt = [(y0, x0)], 0
        y_lo = y_hi = y0
        x_lo = x_hi = x0
        while todo:
            y, x = todo.pop()
            cnt += 1
            y_lo, y_hi, x_lo, x_hi = min(y_lo, y), max(y_hi, y), min(x_lo, x), max(x_hi, x)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    yy, xx = y + dy, x + dx
                    if 0 <= yy < H and 0 <= xx < W and g[yy, xx] and not lab[yy, xx]:
                        lab[yy, xx] = n
                        todo.append((yy, xx))
        boxes.append((n, y_lo, y_hi, x_lo, x_hi, cnt))
    if len(boxes) <= 1:
        return moved
    big = [b for b in boxes if b[5] >= 4] or boxes

    def follows_keys(b):
        """How often the middle of this patch's change moved the way the key said, minus how often it went the other way."""
        y0, y1, x0, x1 = b[1] * block, (b[2] + 1) * block, b[3] * block, (b[4] + 1) * block
        mids = []
        for m, d in steps:
            xs = np.nonzero(m[y0:y1, x0:x1].any(axis=0))[0]
            mids.append((xs.mean() if xs.size else None, d))
        score = 0
        for (a, _), (c, d) in zip(mids, mids[1:]):
            if a is not None and c is not None and abs(c - a) >= 2:
                score += 1 if (c - a) * d > 0 else -1
        return score

    best = max(big, key=lambda b: (follows_keys(b), (b[4] - b[3] + 1) / (b[2] - b[1] + 1))) if steps else \
        max(big, key=lambda b: ((b[4] - b[3] + 1) / (b[2] - b[1] + 1), b[4] - b[3]))
    bx0, bx1 = best[3], best[4]
    keep = [b[0] for b in boxes
            if min(b[4], bx1) - max(b[3], bx0) + 1 >= 0.8 * (b[4] - b[3] + 1)]   # lies within the path's columns
    mask = np.isin(lab, keep).repeat(block, axis=0).repeat(block, axis=1)
    out = np.zeros_like(moved)
    out[:H * block, :W * block] = moved[:H * block, :W * block] & mask
    return out

class Tetris(Reflex):
    settle = 0.06        # seconds a game needs to draw what a key did

    def __init__(self, *a, trace_dir=None, **k):
        super().__init__(*a, **k)
        self.trace_dir = trace_dir
        self.well: Well | None = None
        self.rotate_key, self.drop_key = "Up", "space"
        self.rotate_ok = False
        self.trace = [] if os.environ.get("TANDEM_REFLEX_TRACE") or trace_dir else None
        self.fixes = 0                              # second tries at the column: high = frames lag behind the keys
        self.pieces = self.lines = 0
        self.notes: list[str] = []

    # ---- finding the well
    def _moving(self, f0, f1) -> np.ndarray:
        return np.abs(f0[..., :3].astype(np.int16) - f1[..., :3].astype(np.int16)).sum(axis=2) > 60

    @staticmethod
    def _step(seen, ys, xs, x0, x1, cw) -> float | None:
        """The cell size from how far the piece moves per key press (median of the moves near the band's guess)."""
        lo, hi = int(np.quantile(ys, 0.02)), int(np.quantile(ys, 0.98)) + 1
        xa, xb = max(0, int(x0 - cw)), int(x1 + cw) + 1
        crops = [f[lo:hi, xa:xb, :3].astype(np.int16) for f in seen]
        ref = np.median(np.stack(crops), axis=0)
        lefts = []
        for c in crops:
            prof = (np.abs(c - ref).sum(axis=2) > 60).sum(axis=0)
            on = np.nonzero(prof > max(2, prof.max() * 0.3))[0]
            lefts.append(on[0] if on.size else None)
        moves = [abs(b - a) for a, b in zip(lefts, lefts[1:]) if a is not None and b is not None and 0.6 * cw <= abs(b - a) <= 1.6 * cw]
        if len(moves) < 4:
            return None
        rights = []
        for c in crops:
            prof = (np.abs(c - ref).sum(axis=2) > 60).sum(axis=0)
            on = np.nonzero(prof > max(2, prof.max() * 0.3))[0]
            rights.append(on[-1] if on.size else None)
        moves += [abs(b - a) for a, b in zip(rights, rights[1:]) if a is not None and b is not None and 0.6 * cw <= abs(b - a) <= 1.6 * cw]
        # the left wall and the right wall: the distance the piece's left edge travels, over the steps it took
        good = [x for x in lefts if x is not None]
        far = max(good) - min(good)
        n = round(far / float(np.median(moves))) if moves else 0
        step = far / n if n >= 3 else float(np.median(moves))
        return step if abs(step - cw) <= 0.15 * cw else None

    def find(self) -> Well | None:
        """Sweep the falling piece to both walls and back; the pixels that changed are the band it moved in.
        Its width is the well's (10 columns); the well's empty colour above and below gives its height."""
        before = self.frame()
        moved = np.zeros(before.shape[:2], bool)
        prev = before
        seen, steps = [before], []
        for k in ["Left"] * 6 + ["Right"] * 12 + ["Left"] * 6:
            t = time.time()
            self.key(k)
            cur = self.frame(after=t + self.settle)
            m = self._moving(prev, cur)
            moved |= m
            steps.append((m, -1 if k == "Left" else 1))
            prev = cur
            seen.append(cur)
            if self.stop.is_set():
                return None
        moved = piece_path(moved, steps)
        ys, xs = np.nonzero(moved)
        if xs.size < 50:
            self.notes.append("nothing moved when I pressed Left and Right")
            return None
        # the band: the biggest block of rows with movement; outliers (an ad, a clock) are cut by the quantiles
        x0, x1 = np.quantile(xs, 0.002), np.quantile(xs, 0.998) + 1
        cw = (x1 - x0) / COLS
        if cw < 4:
            self.notes.append("the moving part is too small to be a Tetris well")
            return None
        rows_moving = ys[(xs >= x0) & (xs <= x1)]
        yc = float(np.median(rows_moving))
        # the band misses the thin gaps at the outer edges of the cells, so its width / 10 is a little short (on
        # tetris.com 20.4 instead of 20.85 px: half a row wrong by the bottom). One key press moves the piece by
        # exactly one cell: that step is the cell size.
        step = self._step(seen, ys, xs, x0, x1, cw)
        if step is not None:
            mid = (x0 + x1) / 2
            cw = step
            x0, x1 = mid - COLS / 2 * cw, mid + COLS / 2 * cw
        f = self.frame()
        band = f[:, int(x0 + cw * 0.3):int(x1 - cw * 0.3), :3].astype(np.int16)
        # the empty colour: the most common colour in the band near the piece
        near = band[max(0, int(yc - 6 * cw)):int(yc + 6 * cw)].reshape(-1, 3)
        q = (near // 16).astype(np.int32)
        keys = q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2]
        bgk = np.bincount(keys).argmax()
        bg = near[keys == bgk].mean(axis=0)
        # the top: walk up from the piece while the row is mostly the empty colour
        def empty_share(y):
            return (np.linalg.norm(band[y] - bg, axis=1) < 40).mean()
        line = max(1, int(cw * 0.2))       # a line between cells is thin: step over it when empty cells go on beyond
        top = int(yc)
        while top > 0:
            if empty_share(top - 1) > 0.35:
                top -= 1
                continue
            k = next((k for k in range(1, line + 1) if top - 1 - k >= 0 and empty_share(top - 1 - k) > 0.35), None)
            if k is None:
                break
            top -= k + 1
        # the bottom: walk down while the row is empty colour or blocks; a frame around the well also counts as
        # "not empty", so a height far from the usual 20 rows falls back to 20 square cells
        def goes_on(y):
            d = np.linalg.norm(band[y] - bg, axis=1)
            return (d < 40).mean() > 0.35 or (d > 55).mean() > 0.9 and (d < 40).mean() > 0.0
        bot = int(yc)
        while bot < band.shape[0] - 1:
            if goes_on(bot + 1):
                bot += 1
                continue
            k = next((k for k in range(1, line + 1) if bot + 1 + k < band.shape[0] and empty_share(bot + 1 + k) > 0.35), None)
            if k is None:
                break
            bot += k + 1
        # a dark strip under the floor of the well can look empty too: a part of a row does not make a row
        rows = int((bot - top + 1) / cw + 0.3)
        if bot >= band.shape[0] - 2:
            self.notes.append("the well reaches the bottom edge of the screen, so its lowest rows may be cut off: scroll the page so the whole game shows")
        if not 18 <= rows <= 24:
            self.notes.append(f"the well's bottom was unclear ({rows} rows), so I take 20")
            rows = 20
        if top + rows * cw > f.shape[0] + cw / 2:
            self.notes.append("the well does not fit on the screen")
            return None
        ch = cw
        return Well(float(x0), float(top), float(cw), float(ch), rows, COLS, bg)

    def _save(self, tag):
        """For finding out why a real game went wrong: the picture, where the well was taken to be, the trace."""
        if not self.trace_dir:
            return
        import json
        from pathlib import Path
        d = Path(self.trace_dir)
        n = len(list(d.glob("reflex-*-start.png")))
        n = n - 1 if tag == "end" else n
        f = self.frame().copy()
        if self.well is not None:
            x, y, w, h = self.well.box()
            f[max(0, y - 2):y, x:x + w] = (255, 0, 255)
            f[y + h:y + h + 2, x:x + w] = (255, 0, 255)
            f[y:y + h, max(0, x - 2):x] = (255, 0, 255)
            f[y:y + h, x + w:x + w + 2] = (255, 0, 255)
        from . import vision
        vision.save_png(f, d / f"reflex-{n}-{tag}.png")
        if tag == "end" or self.well is None:
            (d / f"reflex-{n}.json").write_text(json.dumps({"notes": self.notes, "well": self.well and self.well.box(),
                                                            "rows": self.well and self.well.rows, "trace": self.trace}))

    # ---- reading
    def read(self, after=0.0):
        g = occupied(self.frame(after=after), self.well)
        return split_piece(g)

    def read_stable(self, after=0.0, limit=0.5):
        """The piece once two new frames in a row agree: a frame taken just after a key can still show the old place."""
        end, last, ts0 = time.time() + limit, None, after
        while True:
            f, ts = self.b.frame()
            if f is not None and (ts or 0) > ts0:
                ts0 = ts
                piece, stack = split_piece(occupied(f, self.well))
                key = tuple(sorted(piece)) if piece else None
                if last is not None and key == last[0]:
                    return piece, stack
                last = (key, piece, stack)
            if time.time() > end:
                return (last[1], last[2]) if last else self.read()
            time.sleep(0.01)

    def wait_piece(self, timeout=3.0, after=0.0):
        end = time.time() + timeout
        while time.time() < end and self.going():
            piece, stack = self.read(after)
            # a full row never stays: the game is still flashing it before it goes (tetris.com takes ~0.5 s)
            if piece is not None and not (stack.all(axis=1).any() and time.time() < end - timeout + 1.0):
                return piece, stack
            time.sleep(0.02)
        return None, None

    # ---- one piece
    def place(self, piece, stack) -> bool:
        plan = best_place(stack, piece)
        if plan is None:
            return False
        shape, x = plan
        if self.trace is not None:
            self.trace.append({"t": round(time.time() - self.t0, 2), "piece": sorted(piece), "plan": [list(shape), x],
                               "stack": ["".join("#" if v else "." for v in row) for row in stack]})
        turns = 0
        while norm(piece) != shape and turns < 4 and self.going():
            t = time.time()
            self.key(self.rotate_key)
            turns += 1
            p2, s2 = self.read_stable(after=t + self.settle)
            if p2 is None:
                return True                        # it locked meanwhile
            if norm(p2) == norm(piece) and len(rotations(piece)) > 1:
                if not self.rotate_ok:                     # this game turns with another key: try the usual ones
                    i = ROTATE_KEYS.index(self.rotate_key)
                    self.rotate_key = ROTATE_KEYS[(i + 1) % len(ROTATE_KEYS)]
                    self.notes.append(f"trying {self.rotate_key} to turn")
            elif norm(p2) != norm(piece) and not self.rotate_ok:
                self.rotate_ok = True
                if self.rotate_key != "Up":
                    self.notes.append(f"turning with {self.rotate_key}")
            piece = p2
        for i in range(3):
            dx = x - min(c for _, c in piece)
            if dx == 0 or not self.going():
                break
            self.fixes += i > 0
            t = time.time()
            for _ in range(abs(dx)):
                self.key("Right" if dx > 0 else "Left")
                time.sleep(0.012)
            p2, _ = self.read_stable(after=t + self.settle)
            if p2 is None:
                return True
            piece = p2
        if self.drop_key == "Down":
            self.soft_drop(piece, stack)
            return True
        t = time.time()
        self.key(self.drop_key)
        # dropped: the piece is gone from where it was, or a new one came
        end = time.time() + 0.6
        r0, cols0, shape0 = min(r for r, _ in piece), sorted({c for _, c in piece}), norm(piece)
        while time.time() < end:
            p2, _ = self.read(after=t + self.settle)
            if p2 is None or norm(p2) != shape0 or sorted({c for _, c in p2}) != cols0:
                return True                        # gone, or a new piece came
            r = min(rr for rr, _ in p2)
            if r >= r0 + 2 or r < r0:
                return True                        # fell far at once, or a new one of the same shape at the top
            time.sleep(0.02)
        if self.drop_key == "space":
            self.drop_key = "Down"                 # no hard drop here: fall fast with Down instead
            self.notes.append("no hard drop with Space; using Down")
        self.soft_drop(piece, stack)
        return True

    def soft_drop(self, piece, stack):
        """Down as often as the piece has rows left to fall, and once more to lock it: never into the next piece."""
        p2, _ = self.read()
        piece = p2 or piece
        shape, x = norm(piece), min(c for _, c in piece)
        y = drop_row(stack, shape, x)
        if y is None:
            return
        for _ in range(max(0, y - min(r for r, _ in piece)) + 1):
            self.key("Down")
            time.sleep(0.012)

    def run(self, seconds: float = 60.0) -> str:
        if self.deadline is None:
            self.deadline = time.time() + seconds
        self.status("Finding the Tetris well")
        self.well = self.find()
        self._save("start")
        if self.well is None:
            return ("I could not find a Tetris well: " + "; ".join(self.notes) +
                    ". The game has to be running and have the keyboard: click into it or press its start button, then try again")
        self.status(f"Playing Tetris ({self.well.rows}x{self.well.cols} well)")
        start_stack = None
        missing = 0
        expect = None
        while self.going():
            piece, stack = self.wait_piece()
            if piece is None:
                if not self.why:
                    missing += 1
                    if missing >= 3:
                        self.why = "no falling piece for 9 s: the game is over or paused"
                        break
                continue
            missing = 0
            if start_stack is None:
                start_stack = stack.sum()
            # lines: counted when the next piece shows, because games flash a full row for a moment before it goes
            if expect is not None and stack.sum() <= expect - COLS + 1:
                self.lines += int(round((expect - stack.sum()) / COLS))
            expect = None
            self.place(piece, stack)
            self.pieces += 1
            if self.pieces % 3 == 0:
                self.status(f"Playing Tetris: {self.pieces} pieces, {self.lines} lines")
            expect = stack.sum() + 4
        self._save("end")
        height = 0
        _, stack = self.read()
        if stack is not None and stack.any():
            height = self.well.rows - int(np.argmax(stack.any(axis=1)))
        return (f"played Tetris for {time.time() - self.t0:.0f} s: {self.pieces} pieces placed, about {self.lines} lines cleared, "
                f"stack {height} of {self.well.rows} rows high, {self.fixes} column corrections; ended because {self.why or 'it was done'}"
                + (f" (notes: {'; '.join(self.notes)})" if self.notes else ""))


class Watch(Reflex):
    """Wait for something on the screen. until: 'text' (the words show), 'gone' (they go away),
    'calm' (nothing changes for 2 s), 'change' (anything changes)."""

    def __init__(self, *a, read_text=None, click=None, busy=None, **k):
        super().__init__(*a, **k)
        self.read_text = read_text          # frame -> [(text, (x, y, w, h))] in frame pixels
        self.busy = busy or (lambda: "")    # what is still going on although the screen stands still
        self.click = click                  # (x, y) in frame pixels -> None

    @staticmethod
    def _coarse(f):
        s = f[: f.shape[0] // 16 * 16, : f.shape[1] // 16 * 16, :3]
        return (s.reshape(s.shape[0] // 16, 16, s.shape[1] // 16, 16, 3).mean(axis=(1, 3)) // 12).astype(np.uint8)

    def find_words(self, f, words):
        want = " ".join(words.lower().split())
        for text, box in self.read_text(f) if self.read_text else []:
            if want in " ".join(text.lower().split()):
                return box
        return None

    def find_all(self, f, words):
        want = " ".join(words.lower().split())
        return [box for text, box in (self.read_text(f) if self.read_text else []) if want in " ".join(text.lower().split())]

    def run(self, until="text", words="", seconds=120.0, click=False) -> str:
        if self.deadline is None or self.deadline > time.time() + seconds:
            self.deadline = time.time() + seconds
        if until in ("text", "gone") and not words:
            return "watch needs the words to look for"
        f0 = self.frame()
        first = self._coarse(f0)
        # words already on the screen do not count (an old prompt in a terminal): only a new place, or more of them
        before = self.find_all(f0, words) if until == "text" and words else []
        calm_since = time.time()
        last = first
        self.status(f"Watching for {words!r}" if words else f"Watching the screen ({until})")
        while self.going():
            f = self.frame(after=time.time())
            c = self._coarse(f)
            if until == "change" and (c != first).mean() > 0.003:
                return f"the screen changed after {time.time() - self.t0:.1f} s"
            if until == "calm":
                if (c != last).mean() > 0.001:
                    calm_since = time.time()
                elif time.time() - calm_since >= 2.0 and self.busy():
                    calm_since = time.time() - 1.0
                elif time.time() - calm_since >= 2.0:
                    return f"the screen has been still for 2 s (after {time.time() - self.t0:.1f} s)"
            last = c
            if until in ("text", "gone"):
                boxes = self.find_all(f, words) if until == "text" else []
                new = [b for b in boxes if not any(abs(b[0] - o[0]) < 12 and abs(b[1] - o[1]) < 8 for o in before)]
                box = (new[0] if new else (boxes[-1] if len(boxes) > len(before) else None)) if until == "text" else self.find_words(f, words)
                if until == "text" and box is not None:
                    if click and self.click is not None:
                        x, y, w, h = box
                        self.click(x + w / 2, y + h / 2)
                        return f"{words!r} showed after {time.time() - self.t0:.1f} s; clicked it"
                    return f"{words!r} showed after {time.time() - self.t0:.1f} s"
                if until == "gone" and box is None:
                    return f"{words!r} is gone after {time.time() - self.t0:.1f} s"
                time.sleep(0.4)
            else:
                time.sleep(0.1)
        return f"watched for {time.time() - self.t0:.0f} s; ended because {self.why}"
