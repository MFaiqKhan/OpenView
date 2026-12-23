"""When is the screen ready to be shown to the model, and is it still the same one when the answer comes?

After every step OpenView used to wait until nothing had moved for a quarter of a second, to read the screen (a new window three times),
and only then to ask. Now it asks as soon as what the step did can be seen and has come to rest. The model needs a second or more
anyway, and all that time the screen is looked at again. If it has become another one, the answer would be about something that is gone:
the model is asked anew, about what is there now. So the wait costs nothing where it was not needed, and nobody acts on an old screen
where it was.
"""
from __future__ import annotations

import re
import time
from collections import Counter

import numpy as np

from . import vision
from .elements import INTERACTIVE, PROSE

SOON = 0.1            # seconds: what the step did is visible and has been at rest for so long
NOTHING = 0.35        # nothing at all has happened for so long: the step did nothing, as far as one can see
MOVING = 0.6          # it still moves after so long: then what is listed decides, not the picture
QUIET = 0.25          # so long without a movement: now the screen is read for the second time
STILL = 0.15          # the answer is here: so long without a movement will do
EVERY = 0.7           # a picture that never rests (a video) is read this often
TWICE = 2             # so often a step may be asked anew
ENDLESS = 1.0         # moving for so long without a pause: it will not come to rest
SKIP = {"frame", "window", "filler", "panel", "document web", "menu bar", "scroll bar", "list area", "progress bar", "tool tip"}
CLOCK = re.compile(r"\d{1,2}:\d{2}|\b(ago|second|minute|sec|min|online|watching|views?|left)s?\b|\d\s*%", re.I)       # these change by themselves
FLAGS = ("checked", "selected", "expanded", "disabled")


class Look:
    """The picture of the screen after a step: when did it last move, and is it another one than before the step?"""

    def __init__(self, frame, before=None, own=lambda: (), thr: int = 25, clock=time.monotonic, sleep=time.sleep):
        """frame(): the newest picture. before: the one from before the step. own(): boxes that do not count now (OpenView's island)."""
        self.frame, self.where, self.own, self.thr, self.clock, self.sleep = frame, own, list(own()), thr, clock, sleep
        self.before = None if before is None else vision.mask(before, self.own)
        self.t0 = self.moved = self.began = clock()
        self.raw = frame()
        self.last = vision.mask(self.raw, self.own)

    def see(self) -> bool:
        """One look. True: something moved since the last one."""
        cur = self.frame()
        if cur is self.raw:         # no new picture came
            return False
        if new := [b for b in self.where() if b not in self.own]:        # the island grew or went aside: neither its old nor its new place counts
            self.own += new
            self.last = vision.mask(self.last, self.own)
            self.before = None if self.before is None else vision.mask(self.before, self.own)
        self.raw, cur = cur, vision.mask(cur, self.own)
        moved = vision.changed_pixels(cur, self.last) > self.thr
        self.last = cur
        if moved:
            now = self.clock()
            if now - self.moved >= QUIET:
                self.began = now
            self.moved = now
        return moved

    @property
    def quiet(self) -> float:
        return self.clock() - self.moved

    @property
    def endless(self) -> bool:
        """Something moves all the time (a video, a spinner): nobody waits for the end of that."""
        return self.quiet < QUIET and self.moved - self.began > ENDLESS

    def changed(self) -> bool:
        return self.before is not None and vision.another(self.before, self.last, self.thr)

    def wait(self, soon: float = SOON, stop=None) -> tuple:
        """Until the model can be asked. -> (picture, changed, seconds, how it ended: soon, nothing, moving or stopped)"""
        while True:
            self.sleep(0.02)
            self.see()
            gone, how = self.clock() - self.t0, None
            if stop is not None and stop.is_set():
                how = "stopped"
            elif self.quiet >= soon and self.changed():
                how = "soon"
            elif self.quiet >= NOTHING:
                how = "nothing"
            elif gone >= MOVING:
                how = "moving"
            if how:
                return self.raw, self.changed(), gone, how

    def rest(self, quiet: float = QUIET, timeout: float = 1.5, stop=None):
        """Until nothing has moved for so long, or it is clear that this will not happen."""
        t = self.clock()
        while self.quiet < quiet and not self.endless and self.clock() - t < timeout and not (stop is not None and stop.is_set()):
            self.sleep(0.03)
            self.see()


def keys(els) -> list[tuple]:
    """What two looks are compared by. Taken at once: later the list is made nicer for the model, and that is no change on the screen."""
    return [(e.role, e.name, e.value, tuple(f for f in FLAGS if f in e.states), e.layer == 0) for e in els if e.role not in SKIP]


def differs(was: list, now: list, later: bool = False) -> str:
    """What the model was not told, in a few words for the log (never the texts themselves); empty if nothing that matters. was, now: keys().
    Right after a step everything counts. later: only what can be used or must be answered, or a lot of text."""
    a, b = Counter(was), Counter(now)
    fresh, gone = list((b - a).elements()), list((a - b).elements())
    if not fresh and not gone:
        return ""
    both = fresh + gone
    if later:
        use = [k for k in both if k[0] in INTERACTIVE and k[0] not in PROSE and k[0] != "link"]
        if not use and not any(k[4] for k in both) and len(both) < 8:
            return ""
    elif all(CLOCK.search(k[1] or "") for k in both) and len(both) <= 4:
        return ""
    kinds = Counter(k[0] for k in both).most_common(3)
    return f"{len(fresh)} new, {len(gone)} gone: " + ", ".join(f"{n} {role}" for role, n in kinds)


def repainted(a, b, box) -> bool:
    """Is one large thing new in this window (x, y, w, h in the picture): a photo, a page, a map? A place a third as wide and half as high as the
    window has to be another picture nearly everywhere. The small pictures of a web page come late as well, but the list told what they are."""
    if a.shape != b.shape:
        return True
    x, y, w, h = map(int, box)
    at = slice(max(0, y), max(0, y + h), 8), slice(max(0, x), max(0, x + w), 8)
    new = np.abs(a[at].astype(np.int16) - b[at].astype(np.int16)).max(axis=2) > 8
    n, m = new.shape[0] // 2, new.shape[1] // 3
    if not n or not m:
        return False
    s = np.pad(new.cumsum(0).cumsum(1), ((1, 0), (1, 0)))              # how many are new in every place of that size
    return bool((s[n:, m:] - s[:-n, m:] - s[n:, :-m] + s[:-n, :-m]).max() >= 0.8 * n * m)


class Second:
    """Called again and again while the model thinks. Says why it must be asked anew, or nothing."""

    def __init__(self, look: Look, read, was: list, front, sure: bool = False, picture=None, window=None):
        """read() -> (keys of what is listed now, which window is in front). was, front: what the model was told. sure: it had come to rest
        before it was asked. If it had not: picture: what it looked like then, if the list does not tell everything (the cells of a sheet);
        window: (what it looked like, where the window is in it), if the model was shown it."""
        self.look, self.read, self.was, self.front, self.sure = look, read, was, front, sure
        self.picture, self.window = (None, None) if sure else (picture, window)
        self.due, self.at, self.reads = not sure, look.clock(), 0

    def __call__(self) -> str:
        if self.look.see():
            self.due = True
        if not self.due or self.look.quiet < QUIET and self.look.clock() - max(self.at, self.look.began) < EVERY:
            return ""
        return self.compare()

    def compare(self) -> str:
        self.due, self.at = self.look.quiet < QUIET, self.look.clock()       # read while it moved: once more when it has come to rest
        self.reads += 1
        try:
            now, front = self.read()
        except Exception:  # noqa: BLE001  a window that is just closing: the next look tells
            self.due = True
            return ""
        why = "another window is in front" if front != self.front else differs(self.was, now, self.sure)
        if not why and self.look.quiet >= STILL and not self.look.endless:      # a video, or the running border around copied cells, is not another picture
            was = lambda p: vision.mask(p, self.look.own)  # noqa: E731
            if self.picture is not None and vision.another(was(self.picture), self.look.last, self.look.thr) or \
                    self.window is not None and repainted(was(self.window[0]), self.look.last, self.window[1]):
                why = "the picture is another one"
            self.picture = None             # it has come to rest: of what comes later only something large counts
        self.sure = self.sure or not why
        return why

    def last(self, stop=None) -> str:
        """The answer is here. Is it still about this screen? One more look if something has moved since the last one."""
        if self.look.see():
            self.due = True
        if not self.due:
            return ""
        self.look.rest(STILL, 0.6, stop)
        return self.compare()
