"""A Tetris game drawn into pixels like a web page, for testing tandem.reflex without a desktop.

It acts like a backend: frame() gives the picture, key() plays. Gravity, line clears, a ghost piece, a preview
of the next piece and some page clutter around the well are there on purpose: the player must ignore them."""
from __future__ import annotations

import random
import threading
import time

import numpy as np

SHAPES = {
    "I": [(0, 0), (0, 1), (0, 2), (0, 3)], "O": [(0, 0), (0, 1), (1, 0), (1, 1)], "T": [(0, 1), (1, 0), (1, 1), (1, 2)],
    "S": [(0, 1), (0, 2), (1, 0), (1, 1)], "Z": [(0, 0), (0, 1), (1, 1), (1, 2)], "J": [(0, 0), (1, 0), (1, 1), (1, 2)],
    "L": [(0, 2), (1, 0), (1, 1), (1, 2)],
}
COLORS = {"I": (0, 220, 230), "O": (240, 210, 0), "T": (170, 60, 220), "S": (60, 210, 60), "Z": (230, 50, 50),
          "J": (40, 90, 240), "L": (245, 140, 20)}


class TetrisSim:
    def __init__(self, cell=22, x0=300, y0=120, size=(1280, 800), gravity=0.8, seed=1, hard_drop=True,
                 rotate_key="up", ghost=True, ghost_alpha=0.0, bg=(18, 20, 30), page=(235, 235, 240), gap=1, strip=0, ads=False, grid=14):
        self.cell, self.x0, self.y0, self.size = cell, x0, y0, size
        self.gravity, self.hard_drop, self.rotate_key, self.ghost = gravity, hard_drop, rotate_key, ghost
        self.ghost_alpha = ghost_alpha          # 0: an outline; above 0: a faint filled block like many web games
        self.bg, self.page = np.array(bg, np.uint8), np.array(page, np.uint8)
        self.grid_light = grid                # how much brighter the lines between cells are than empty cells
        self.ads, self.ad_n = ads, 0            # ads: two picture carousels beside the well that change all the time
        self.gap, self.strip = gap, strip      # gap: empty pixels around every block; strip: a dark band under the floor
        self.rng = random.Random(seed)
        self.grid = [[None] * 10 for _ in range(20)]
        self.lock = threading.Lock()
        self.over = False
        self.lines = self.pieces = 0
        self.next = self.rng.choice(list(SHAPES))
        self._spawn()
        self.last_fall = time.time()
        self.keys = []

    # ---- rules
    def _spawn(self):
        self.kind, self.next = self.next, self.rng.choice(list(SHAPES))
        self.cells = [(r, c + 3) for r, c in SHAPES[self.kind]]
        self.pieces += 1
        if not self._fits(self.cells):
            self.over = True

    def _fits(self, cells):
        return all(0 <= r < 20 and 0 <= c < 10 and self.grid[r][c] is None for r, c in cells)

    def _lock(self):
        for r, c in self.cells:
            self.grid[r][c] = self.kind
        full = [r for r in range(20) if all(self.grid[r])]
        for r in full:
            del self.grid[r]
            self.grid.insert(0, [None] * 10)
        self.lines += len(full)
        self._spawn()

    def _fall(self):
        down = [(r + 1, c) for r, c in self.cells]
        if self._fits(down):
            self.cells = down
            return True
        self._lock()
        return False

    def tick(self):
        with self.lock:
            while not self.over and time.time() - self.last_fall >= self.gravity:
                self.last_fall += self.gravity
                self._fall()

    def key(self, k):
        k = k.lower()
        self.keys.append(k)
        with self.lock:
            if self.over:
                return
            if k in ("left", "right"):
                d = -1 if k == "left" else 1
                moved = [(r, c + d) for r, c in self.cells]
                if self._fits(moved):
                    self.cells = moved
            elif k == self.rotate_key:
                r0 = min(r for r, _ in self.cells)
                c0 = min(c for _, c in self.cells)
                rel = [(r - r0, c - c0) for r, c in self.cells]
                h = max(r for r, _ in rel)
                rot = [(c + r0, h - r + c0) for r, c in rel]
                for kick in (0, -1, 1, -2):
                    cand = [(r, c + kick) for r, c in rot]
                    if self._fits(cand):
                        self.cells = cand
                        break
            elif k == "down":
                self._fall()
                self.last_fall = time.time()
            elif k == "space" and self.hard_drop:
                while self._fall():
                    pass
                self.last_fall = time.time()

    # ---- pixels
    def _block(self, img, r, c, color, x0=None, y0=None, hollow=False):
        s = self.cell
        x = (self.x0 if x0 is None else x0) + c * s
        y = (self.y0 if y0 is None else y0) + r * s
        col = np.array(color, np.uint8)
        if hollow:
            img[y:y + s, x:x + 2] = col
            img[y:y + s, x + s - 2:x + s] = col
            img[y:y + 2, x:x + s] = col
            img[y + s - 2:y + s, x:x + s] = col
            return
        g = self.gap
        img[y + g:y + s - g, x + g:x + s - g] = col
        img[y + g:y + g + 3, x + g:x + s - g] = np.minimum(col.astype(int) + 60, 255)
        img[y + s - g - 3:y + s - g, x + g:x + s - g] = (col * 0.6).astype(np.uint8)

    def render(self):
        W, H = self.size
        img = np.empty((H, W, 3), np.uint8)
        img[:] = self.page
        img[20:60, 40:600] = (60, 60, 70)                       # page clutter: a title bar, text lines
        for i in range(8):
            img[200 + i * 30:212 + i * 30, 700:1100 - i * 20] = (120, 120, 130)
        s = self.cell
        if self.ads:
            self.ad_n += 1
            for ax in (max(0, self.x0 - 330), self.x0 + 10 * s + 120):
                tone = np.array([(self.ad_n * 37 + ax) % 255, (self.ad_n * 91) % 255, (self.ad_n * 53 + 80) % 255], np.uint8)
                img[self.y0 + 30:self.y0 + 280, ax:ax + 300] = tone
                img[self.y0 + 300:self.y0 + 330, ax + (self.ad_n * 13) % 200:ax + (self.ad_n * 13) % 200 + 90] = 255 - tone
        img[self.y0 - 6:self.y0 + 20 * s + self.strip + 6, self.x0 - 6:self.x0 + 10 * s + 6] = (90, 90, 100)   # frame
        img[self.y0:self.y0 + 20 * s, self.x0:self.x0 + 10 * s] = self.bg
        if self.strip:                                            # like tetris.com: a darker band below the last row
            img[self.y0 + 20 * s:self.y0 + 20 * s + self.strip, self.x0:self.x0 + 10 * s] = np.clip(self.bg.astype(int) + (-7, -18, -10), 0, 255)
        for c in range(1, 10):                                    # faint grid lines
            img[self.y0:self.y0 + 20 * s, self.x0 + c * s] = np.clip(self.bg.astype(int) + self.grid_light, 0, 255)
        for r in range(1, 20):
            img[self.y0 + r * s, self.x0:self.x0 + 10 * s] = np.clip(self.bg.astype(int) + self.grid_light, 0, 255)
        with self.lock:
            for r in range(20):
                for c in range(10):
                    if self.grid[r][c]:
                        self._block(img, r, c, COLORS[self.grid[r][c]])
            if self.ghost and not self.over:
                g = list(self.cells)
                while self._fits([(r + 1, c) for r, c in g]):
                    g = [(r + 1, c) for r, c in g]
                if g != self.cells:
                    for r, c in g:
                        if self.ghost_alpha:
                            faint = (np.array(COLORS[self.kind]) * self.ghost_alpha + self.bg * (1 - self.ghost_alpha)).astype(np.uint8)
                            self._block(img, r, c, faint)
                        else:
                            self._block(img, r, c, COLORS[self.kind], hollow=True)
            for r, c in self.cells:
                self._block(img, r, c, COLORS[self.kind])
            for r, c in SHAPES[self.next]:                       # next piece preview, right of the well
                self._block(img, r, c, COLORS[self.next], x0=self.x0 + 10 * s + 40, y0=self.y0 + 30)
        return img

    # ---- backend face
    def frame(self):
        self.tick()
        return self.render(), time.time()

    def user_moved_since(self, t0):
        return False
