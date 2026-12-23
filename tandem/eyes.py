"""Seeing a window that does not tell what is in it: games, canvases, remote desktops, and a browser that was
started without accessibility.

Two parts, both on this computer:
- reading: the words in the picture and their places (ocr.py, on the processor)
- finding: a thing without words ("the gear icon"), by a small model that answers with a point (Ollama)
Pictures that arrive here are covered already where the user hides something.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import threading
import time
import urllib.request

import numpy as np
from PIL import Image

from . import ocr
from .elements import Element

MODEL = os.environ.get("TANDEM_EYES", "hf.co/mradermacher/Holo-3.1-4B-GGUF:Q4_K_M")
POINT = {"type": "object", "title": "VisualLocalizerOutput", "required": ["x", "y"], "properties": {
    "x": {"description": "X coordinate as integer in [0, 1000]", "maximum": 1000, "minimum": 0, "title": "X", "type": "integer"},
    "y": {"description": "Y coordinate as integer in [0, 1000]", "maximum": 1000, "minimum": 0, "title": "Y", "type": "integer"}}}
ASK = ("Localize an element on the GUI image according to the provided target and output a click position.\n"
       " * You must output a valid JSON following the format: {schema}\n Your target is:\n{what}")
MARGIN = 24        # pixels around a change that are read again
SURE = 0.6         # below this the words are too uncertain


class Reader:
    """Words and their boxes. Only what changed since the last picture is read again."""
    def __init__(self, threads: int = 4):
        self.threads, self.engine, self.lock = threads, None, threading.Lock()
        self.last, self.items = None, []
        self.seconds = 0.0

    @staticmethod
    def ready() -> bool:
        return os.environ.get("TANDEM_EYES") != "off" and ocr.ready()

    def _run(self, img: np.ndarray) -> list[tuple[str, tuple, float]]:
        if self.engine is None:
            self.engine = ocr.Ocr(self.threads)
        return [(t, b, s) for t, b, s in self.engine(img) if s >= (SURE if len(t) > 1 or t.isdigit() else 0.95)]   # single letters are mostly icons

    def once(self, img: np.ndarray) -> list[tuple[str, tuple, float]]:
        """Read a small picture that has nothing to do with the last one."""
        with self.lock:
            return self._run(img)

    def read(self, img: np.ndarray) -> list[tuple[str, tuple, float]]:
        with self.lock:
            t0 = time.time()
            if self.last is not None and self.last.shape == img.shape:
                rows = (np.abs(self.last.astype(np.int16) - img.astype(np.int16)).max(axis=2) > 24).any(axis=1).nonzero()[0]
                if not len(rows):
                    return list(self.items)
                y0, y1 = max(0, int(rows[0]) - MARGIN), min(img.shape[0], int(rows[-1]) + MARGIN)
                for _, (x, y, w, h), _ in self.items:      # never cut through a line
                    if y < y0 < y + h:
                        y0 = max(0, y - 4)
                    if y < y1 < y + h:
                        y1 = min(img.shape[0], y + h + 4)
                if y1 - y0 < 0.6 * img.shape[0]:
                    new = [(t, (x, y + y0, w, h), s) for t, (x, y, w, h), s in self._run(img[y0:y1])]
                    self.items = sorted([i for i in self.items if i[1][1] + i[1][3] <= y0 or i[1][1] >= y1] + new, key=lambda i: (i[1][1] // 12, i[1][0]))
                    self.last, self.seconds = img.copy(), time.time() - t0
                    return list(self.items)
            self.items = sorted(self._run(img), key=lambda i: (i[1][1] // 12, i[1][0]))
            self.last, self.seconds = img.copy(), time.time() - t0
            return list(self.items)


class Finder:
    """A point for a description, from a small vision model."""
    def __init__(self, url: str | None = None, model: str | None = None, keep_alive: str = "5m"):
        self.url = (url or os.environ.get("TANDEM_OLLAMA", "http://127.0.0.1:11436")).rstrip("/")
        self.model, self.keep_alive = model or MODEL, keep_alive
        self._asked, self._there = 0.0, False
        self.seconds = 0.0

    def ready(self) -> bool:
        """Is the model server on, and does it have the model? Asked once a minute."""
        if self.model == "off":
            return False
        if time.time() - self._asked > 60:
            self._asked = time.time()
            try:
                with urllib.request.urlopen(self.url + "/api/tags", timeout=1) as r:
                    self._there = any(m.get("name", "").lower() == self.model.lower() for m in json.load(r).get("models", []))
            except (OSError, ValueError):
                self._there = False
        return self._there

    def _ask(self, img: Image.Image, what: str) -> tuple[float, float] | None:
        buf = io.BytesIO()
        img.save(buf, "PNG")
        # The picture must come first, in a message of its own: after the words the answers are mostly wrong.
        body = {"model": self.model, "stream": False, "think": False, "keep_alive": self.keep_alive, "format": POINT,
                "options": {"temperature": 0, "num_predict": 64, "num_ctx": 8192},
                "messages": [{"role": "user", "content": "", "images": [base64.b64encode(buf.getvalue()).decode()]},
                             {"role": "user", "content": ASK.format(schema=json.dumps(POINT), what=what)}]}
        req = urllib.request.Request(self.url + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            said = json.load(r)["message"]["content"]
        m = re.search(r"\{[^{}]*\}", said)
        try:
            d = json.loads(m.group()) if m else {}
            x, y = float(d["x"]), float(d["y"])
        except (ValueError, KeyError, TypeError):
            return None
        return (x / 1000 * img.width, y / 1000 * img.height) if 0 <= x <= 1000 and 0 <= y <= 1000 else None

    def find(self, img: np.ndarray | Image.Image, what: str, zoom: bool | None = None) -> tuple[float, float] | None:
        """The point in pixels of this picture. A second look at the part around the first answer, only on very large pictures: on
        ordinary screens it took four times as long and was hardly better (OSWorld-G: 33 won, 25 lost, p = 0.36)."""
        t0 = time.time()
        pic = img if isinstance(img, Image.Image) else Image.fromarray(img)
        W, H = pic.size
        p = self._ask(pic, what)
        if p is not None and (zoom if zoom is not None else W * H > 2_600_000):
            cw, ch = W // 2, H // 2
            x1, y1 = min(max(0, int(p[0]) - cw // 2), W - cw), min(max(0, int(p[1]) - ch // 2), H - ch)
            q = self._ask(pic.crop((x1, y1, x1 + cw, y1 + ch)).resize((W, H), Image.LANCZOS), what)
            if q is not None:
                p = (x1 + q[0] * cw / W, y1 + q[1] * ch / H)
        self.seconds = time.time() - t0
        return p


class Eyes:
    def __init__(self, reader: Reader | None = None, finder: Finder | None = None):
        self.reader, self.finder = reader or Reader(), finder or Finder()

    def can_read(self) -> bool:
        return self.reader.ready()

    def can_find(self) -> bool:
        return self.finder.ready()

    def elements(self, frame: np.ndarray, box, scale, win: dict) -> list[Element]:
        """The words inside this window (box in screen units), as elements that can be clicked."""
        sx, sy = scale
        x0, y0 = max(0, int(box[0] * sx)), max(0, int(box[1] * sy))
        x1, y1 = min(frame.shape[1], int((box[0] + box[2]) * sx)), min(frame.shape[0], int((box[1] + box[3]) * sy))
        if x1 - x0 < 20 or y1 - y0 < 20:
            return []
        out = []
        for text, (x, y, w, h), _ in self.reader.read(frame[y0:y1, x0:x1]):
            b = (round((x + x0) / sx), round((y + y0) / sy), round(w / sx), round(h / sy))
            out.append(Element(0, "seen text", text, b, win.get("app") or win.get("cls") or "", win.get("pid") or 0, {"seen"}, win=win.get("title") or ""))
        join_blocks(out)
        return out


AROUND = {"frame", "window", "filler", "panel", "document web", "menu bar", "scroll pane", "split pane", "layered pane", "root pane", "image", "canvas", "drawing area", "icon"}


def silent_area(els: list[Element], box, part: float = 0.2, side: int = 220, cell: int = 20) -> tuple[int, int, int, int] | None:
    """The largest rectangle of a window in which no element stands: a canvas, a photo, a drawing. None if there is no
    large one. Programs like GIMP tell all their buttons and nothing about the picture between them."""
    X, Y, W, H = (int(v) for v in box)
    nx, ny = W // cell, H // cell
    if nx < 4 or ny < 4:
        return None
    full = np.zeros((ny, nx), bool)
    for e in els:
        x, y, w, h = e.box
        if "offscreen" in e.states or w < 1 or h < 1 or e.role in AROUND or (w * h > 0.25 * W * H and not (e.name or e.value)):
            continue
        if e.role in ("check box", "radio button") and w < 40:      # its box is the little square; the words are right of it, and no element of their own
            w = max(w, min(w + 12 + 8 * len(e.name or ""), X + W - x))
        full[max(0, (y - Y) // cell):max(0, -(-(y + h - Y) // cell)), max(0, (x - X) // cell):max(0, -(-(x + w - X) // cell))] = True
    best, high = (0, None), np.zeros(nx, int)
    for r in range(ny):     # the largest empty rectangle that ends in this row
        high = np.where(full[r], 0, high + 1)
        stack: list[tuple[int, int]] = []
        for c in range(nx + 1):
            h, start = int(high[c]) if c < nx else 0, c
            while stack and stack[-1][1] >= h:
                start, hh = stack.pop()
                if hh * (c - start) > best[0]:
                    best = (hh * (c - start), (start, r - hh + 1, c - start, hh))
            stack.append((start, h))
    if best[1] is None:
        return None
    x, y, w, h = (v * cell for v in best[1])
    return (X + x, Y + y, w, h) if w * h >= part * W * H and min(w, h) >= side else None


def is_told(seen: list[Element], els: list[Element]) -> bool:
    """Do the elements say all the words that were read in an area? Then it is no picture, only a wide text whose element is narrow."""
    words = lambda s: set(re.findall(r"[^\W_]{3,}", (s or "").lower()))  # noqa: E731
    read = set().union(*(words(e.name) for e in seen)) if seen else set()
    told = set().union(*(words(e.name) | words(e.value) for e in els)) if els else set()
    return len(read - told) <= len(read) // 5


def _longest(on: np.ndarray) -> np.ndarray:
    """The longest run of True, small gaps closed."""
    at = np.flatnonzero(on)
    return max(np.split(at, np.flatnonzero(np.diff(at) > 3) + 1), key=len) if len(at) else at


def sheet_in(img: np.ndarray) -> tuple[int, int, int, int] | None:
    """The paper inside a canvas: where most of a row and of a column is not the color of the surroundings."""
    small = img[::4, ::4].astype(int)
    h, w = small.shape[:2]
    if h < 20 or w < 20:
        return None
    m = max(2, min(h, w) // 12)
    rim = np.concatenate([small[m, m:-m], small[-m, m:-m], small[m:-m, m], small[m:-m, -m]])
    other = np.abs(small - np.median(rim, axis=0)).max(axis=2) > 12
    rows, cols = _longest(other[:, m:-m].mean(axis=1) > 0.3), _longest(other[m:-m].mean(axis=0) > 0.3)     # not the rulers
    if len(rows) < 8 or len(cols) < 8:
        return None
    x, y, x2, y2 = cols[0] * 4, rows[0] * 4, cols[-1] * 4 + 4, rows[-1] * 4 + 4
    return (int(x), int(y), int(x2 - x), int(y2 - y)) if (x2 - x) * (y2 - y) < 0.95 * img.shape[0] * img.shape[1] else None


def join_blocks(els: list[Element]):
    """Lines that belong together get the whole paragraph as context: an order to the agent that runs over
    several lines is then still recognised."""
    blocks: list[list[Element]] = []
    for e in els:
        x, y, w, h = e.box
        for b in blocks:
            lx, ly, lw, lh = b[-1].box
            if 0 <= y - (ly + lh) < 0.9 * max(h, lh) and abs(x - lx) < 2.5 * h and 0.6 < h / max(1, lh) < 1.7:
                b.append(e)
                break
        else:
            blocks.append([e])
    for b in blocks:
        if len(b) > 1:
            text = " ".join(e.name for e in b)
            for e in b:
                e.near = text


_one: Eyes | None = None


def shared() -> Eyes:
    """One for the whole program: loading the reader takes about a second."""
    global _one
    if _one is None:
        _one = Eyes()
    return _one
