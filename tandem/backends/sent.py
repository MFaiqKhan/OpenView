"""A screen that sends its pictures by itself, each with its time (Wayland's screen share, a Mac's capture stream): followed picture
by picture, and how long a click takes to show is read from them. The other ones are asked again and again (polled.py)."""
from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np

from .base import REST, Film

ECHO = (48, 20)              # so large is the place that is watched after a click, in pixels


class SentFilm(Film):
    """Every picture of the screen, in full size, as it comes."""

    def __enter__(self):
        self.shots, self.came = deque(maxlen=10), threading.Event()
        self.b._watch(self._take)
        return self

    def __exit__(self, *_):
        self.b._watch(self._take, False)
        self.shots.clear()

    def _take(self, s):
        self.shots.append(s)
        self.came.set()

    def next(self, timeout: float):
        if not self.shots:
            self.came.clear()
            if not self.shots and not self.came.wait(timeout):
                return None
        return self.b._still(self.shots.popleft())

    def waiting(self) -> bool:
        return bool(self.shots)


class Sent:
    """Needs _watch(take, on): take(sample) gets every picture as it comes, and _still(sample): the picture as aim.Still."""
    cursor_embedded = False
    ECHOES = 0.04, 0.16      # a click shows within this time, in seconds: what takes longer is the program's work, not the way there and back
    rested = REST            # _echo counts from the move, and what moves mostly shows the press, not the mouse over it

    def _echo(self, x, y, way=None):
        """The mouse goes to (x, y) now. How long until the picture changes there? Most programs show in their next picture that the
        pointer is over a button, so this is what it takes, on this computer and now, from telling the mouse to seeing it.
        way: what is there moves, and it is watched where it goes."""
        was = None if self.cursor_embedded else self.still(True)
        if was is None:
            return
        s, app, (least, most) = was.size[0] / self.screen_size()[0], (self.active_window() or {}).get("cls") or "", self.ECHOES
        (W, H), (w, h) = was.size, ECHO
        l, t = min(max(0, round(x * s) - w // 2), W - w), min(max(0, round(y * s) - h // 2), H - h)
        spot, t0 = was.part(l, t, w, h).astype(np.int16), time.monotonic()

        def take(sample):
            p = self._still(sample)
            if p is not None and p.ts < t0 + most:
                soon = p.ts < t0 + least
                if way and p.ts > t0 + least / 2:                # not before the button is pressed: that must not wait
                    new = way.other(p)
                else:
                    new = not (way or soon) and bool((np.abs(p.part(l, t, w, h) - spot) > 1).mean() >= 0.05)
                if new is False:
                    return
                if new and not soon:                             # so soon it is not because of the pointer
                    self.echoes.setdefault(app, deque(maxlen=5)).append(p.ts - t0)
            self._watch(take, False)
        self._watch(take)
