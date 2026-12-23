"""A screen that does not say when it changes (Windows, X11) is asked: again and again, but only while it matters, that is
while the model thinks and in the moment of a click. For the rest of OpenView it is then the same as on Wayland: a picture
that shows nothing new is no new picture, and each one has the time since when the screen has looked like that."""
from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np

from .base import LONGEST, Backend, Film, Late

EVERY, SHARE = 0.06, 0.2          # while the model thinks: a picture every so many seconds, but no more than this share of one processor core
ECHO, ECHOES = (48, 20), (0.008, 0.16)      # as in wayland.py: the place that is watched after a click, and how soon it shows


class _Asked(Film):
    def __enter__(self):
        self._last = self.b.look()[0]
        return self

    def next(self, timeout: float):
        end = time.monotonic() + timeout
        while True:
            ts, p = self.b.look()
            if ts > self._last:
                self._last = ts
                return self.b.as_still(ts, p)
            if time.monotonic() >= end:
                return None
            time.sleep(0.003)


class Polled(Backend):
    """Needs snap(box): the pixels (RGB) of the screen now, or of the box (x, y, w, h) of it. OSError: nothing may look at it now."""

    _busy = staticmethod(time.monotonic)       # what a picture costs is measured with this

    def __init__(self):
        self._eye, self._seen, self._full, self.echoes = threading.Lock(), None, None, {}

    def snap(self, box=None) -> np.ndarray:
        raise NotImplementedError

    def look(self) -> tuple[float, np.ndarray]:
        """(since when the screen looks like this, the picture)"""
        with self._eye:
            t, p = time.monotonic(), self.snap()
            if self._seen is None or not np.array_equal(p, self._seen[1]):
                self._seen = t, p
            return self._seen

    @staticmethod
    def as_still(ts, p):
        from ..aim import Still
        return Still(p, ts=ts)

    def still(self, fresh: bool = False):
        try:
            return self.as_still(*(self.look() if fresh or self._full is None else self._full))
        except OSError:
            return None

    def film(self):
        return _Asked(self)

    def remember(self, on: bool = True):
        from ..lead import Memory
        self.memory = m = Memory() if on else None
        if on:
            threading.Thread(target=self._keep, args=(m,), daemon=True).start()

    def stop(self):
        self.memory = None              # nobody looks at the screen any more

    def _keep(self, m):
        from ..lead import shrink
        last = 0.0
        while self.memory is m:
            t0, busy = time.monotonic(), self._busy()
            if t0 - m.begin > LONGEST:
                self.memory = None              # what comes after this would be missing
                return
            try:
                ts, p = self.look()
            except OSError:
                self.memory = None
                return
            if ts > last:
                last = ts
                m.add(ts, lambda p=p: shrink(p))
            time.sleep(max(EVERY - (time.monotonic() - t0), (self._busy() - busy) * (1 / SHARE - 1)))

    def _echo(self, x, y, way=None, since=None):
        """The mouse goes to (x, y) now, or it went there at the time `since`: how long until the picture changes there? (backends/wayland.py)"""
        from ..aim import Still
        (W, H), (w, h) = self.screen_size(), ECHO
        box, app = (min(max(0, round(x) - w // 2), W - w), min(max(0, round(y) - h // 2), H - h), w, h), (self.active_window() or {}).get("cls") or ""
        try:
            spot = None if way else self.snap(box).astype(np.int16)
        except OSError:
            return
        t0 = since or time.monotonic()

        def watch():
            while (t := time.monotonic()) < t0 + ECHOES[1]:
                try:
                    new = way.other(Still(lambda: None, ts=t, size=(W, H), some=lambda *q: self.snap(q))) if way else \
                        (np.abs(self.snap(box) - spot) > 1).any(2).mean() >= 0.05
                except OSError:
                    return
                if new is None or (new and way and t < t0 + ECHOES[0]):
                    return
                if new and t > t0 + ECHOES[0]:
                    self.echoes.setdefault(app, deque(maxlen=5)).append(t - t0)
                    return
                time.sleep(0.003)
        threading.Thread(target=watch, daemon=True).start()

    def _on_time(self, by: float):
        """Right before the press. by: a click on something that moves is made by then, or not at all."""
        if by and time.monotonic() > by:
            raise Late("NOT clicked: it moves, and this computer was too slow to hit it just now. Try again")
