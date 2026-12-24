"""Backend interface shared by the real desktop (Wayland portals) and the sandbox (X11)."""
from __future__ import annotations

import time
from statistics import median

# Linux evdev key codes (input-event-codes.h); layout-dependent for symbols, so text goes
# through keysyms or the US map below only for plain ASCII.
KEYCODES = {
    "esc": 1, "escape": 1, "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9, "9": 10,
    "0": 11, "-": 12, "=": 13, "backspace": 14, "tab": 15, "q": 16, "w": 17, "e": 18, "r": 19,
    "t": 20, "y": 21, "u": 22, "i": 23, "o": 24, "p": 25, "[": 26, "]": 27, "return": 28,
    "enter": 28, "ctrl": 29, "control": 29, "a": 30, "s": 31, "d": 32, "f": 33, "g": 34, "h": 35,
    "j": 36, "k": 37, "l": 38, ";": 39, "'": 40, "`": 41, "shift": 42, "\\": 43, "z": 44, "x": 45,
    "c": 46, "v": 47, "b": 48, "n": 49, "m": 50, ",": 51, ".": 52, "/": 53, "alt": 56, " ": 57,
    "space": 57, "f1": 59, "f2": 60, "f3": 61, "f4": 62, "f5": 63, "f6": 64, "f7": 65, "f8": 66,
    "f9": 67, "f10": 68, "f11": 87, "f12": 88, "home": 102, "up": 103, "pageup": 104,
    "page_up": 104, "left": 105, "right": 106, "end": 107, "down": 108, "pagedown": 109,
    "page_down": 109, "insert": 110, "delete": 111, "super": 125, "meta": 125, "menu": 127,
    "volumemute": 113, "volumedown": 114, "volumeup": 115, "medianext": 163, "playpause": 164, "mediaprevious": 165,
}
SHIFTED = {"!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8",
           "(": "9", ")": "0", "_": "-", "+": "=", "{": "[", "}": "]", ":": ";", '"': "'",
           "~": "`", "|": "\\", "<": ",", ">": ".", "?": "/"}

# xdotool / X keysym names for the same keys
XNAMES = {"esc": "Escape", "escape": "Escape", "return": "Return", "enter": "Return", "tab": "Tab",
          "backspace": "BackSpace", "delete": "Delete", "ctrl": "ctrl", "control": "ctrl",
          "shift": "shift", "alt": "alt", "super": "super", "meta": "super", "space": "space",
          "home": "Home", "end": "End", "pageup": "Prior", "page_up": "Prior", "pagedown": "Next",
          "page_down": "Next", "up": "Up", "down": "Down", "left": "Left", "right": "Right",
          "insert": "Insert", "menu": "Menu", "volumemute": "XF86AudioMute", "volumedown": "XF86AudioLowerVolume", "volumeup": "XF86AudioRaiseVolume",
          "medianext": "XF86AudioNext", "playpause": "XF86AudioPlay", "mediaprevious": "XF86AudioPrev", **{f"f{i}": f"F{i}" for i in range(1, 13)}}


def keysym_for(ch: str) -> int:
    cp = ord(ch)
    if 0x20 <= cp <= 0x7E or 0xA0 <= cp <= 0xFF:
        return cp
    return 0x01000000 + cp


# signs by their names: a combination like ctrl+comma opens the settings of many programs
SIGNS = {"comma": ",", "period": ".", "dot": ".", "slash": "/", "backslash": "\\", "semicolon": ";", "minus": "-", "hyphen": "-", "equal": "=", "equals": "=",
         "apostrophe": "'", "quote": "'", "grave": "`", "backtick": "`", "bracketleft": "[", "bracketright": "]", "plus": "="}


def split_combo(combo: str) -> list[str]:
    """'ctrl++' is ctrl and the plus key, which needs no shift in a combination."""
    c = (combo or "").lower().replace(" ", "")
    return [p for p in (c[:-1] + "plus" if c.endswith("++") else c).split("+") if p]


def normalize_combo(combo: str) -> list[str]:
    parts = split_combo(combo)
    aliases = {"cmd": "ctrl", "command": "ctrl", "win": "super", "del": "delete", "ret": "return",
               "esc": "escape", "pgup": "pageup", "pgdn": "pagedown", "option": "alt", **SIGNS}
    return [aliases.get(p, p) for p in parts]


# How the pointer travels to where it clicks (Settings, General; --mouse-speed): steps and seconds per move.
# fast jumps at once, as OpenView always did; the slower ones glide, so a person can follow the pointer.
MOUSE_SPEEDS = {"fast": (1, 0.0), "balanced": (12, 0.18), "deliberate": (30, 0.6)}


REST = 0.02                # seconds between the move and the press: a program has to notice the mouse first


class Late(ValueError):
    """The click was for something that moves, and by now it is somewhere else."""


class Film:
    """with b.film() as f: f.next() is the next picture of the screen (aim.Still), or None if none came in time."""

    def __init__(self, b):
        self.b = b

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def next(self, timeout: float):
        return self.b.still(True)

    def waiting(self) -> bool:
        """Is there a newer one already?"""
        return False

    def alive(self) -> bool:
        """No new picture: does nothing move, or does the desktop hang?"""
        return True


LONGEST = 90.0             # what the screen shows while the model thinks is kept for so long at most, in seconds: a question may stay open for half an hour


def _common(a, b) -> float:
    """The area that two boxes have in common."""
    return max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))


class Backend:
    name = "base"
    hurry = 0.0            # the next move goes there at once, and a click there is made by then (time.monotonic) or not at all: what it is meant for does not stand still
    _aimed = 0.0           # when the last aim was worked out
    rested = 0.0           # so much of lag() is the pause between the move and the press: right before the press it is over
    way = None             # and that is how it goes on (lead.Way)
    memory = None          # lead.Memory: what the screen showed since remember(), if this backend can tell
    echoes: dict = {}      # program: how long its last clicks took to show, in seconds
    frame_size = (1280, 800)
    glide = MOUSE_SPEEDS["fast"]
    on_ask = staticmethod(lambda text: None)       # start() waits for the user: the desktop asks them which screen to share
    give_up = staticmethod(lambda: False)          # and start() need not go on: the user has closed OpenView

    def set_mouse_speed(self, speed: str | None):
        """deliberate, balanced or fast; anything else is fast."""
        self.glide = MOUSE_SPEEDS.get((speed or "fast").lower(), MOUSE_SPEEDS["fast"])
        return self

    def lag(self) -> float:
        """How long it takes from telling the mouse to click until a picture shows it, in seconds. So far ahead has to be aimed at something
        that moves: a picture is just as old as a click is late. The last clicks in this program tell, on whatever they were."""
        from ..lead import LEAD
        e = self.echoes and self.echoes.get((self.active_window() or {}).get("cls") or "")
        return float(median(e)) if e else LEAD

    def aim(self, x, y, lag: float | None = None, rest: float = REST) -> tuple:
        """Right before the mouse goes to (x, y). What moves has gone a bit further since that was worked out: a slow disk under the
        log is enough to be late. Too late already: then the mouse stays where it is."""
        if not self.hurry:
            return x, y
        lag = self.lag() if lag is None else lag        # first: it asks which window is in front, and that takes time, too
        if self.way and (p := self.newest()) is not None and self.way.seen(p):
            from ..aim import ONTIME
            from ..lead import LATE
            self.hurry = max(self.hurry, p.ts + LATE + ONTIME)
        self._on_time(self.hurry - rest)
        self._aimed = time.monotonic()
        return self.way and self.way.at(self._aimed + lag) or (x, y)

    def newest(self):
        """The last picture that came by itself, if there is one at once and for nothing."""
        return None

    def _go(self, x, y, steps: int = 1, duration: float = 0.0) -> tuple:
        """The mouse to where a click is made next. Something that moves is aimed at twice: the program has to notice the mouse first, and
        on a slow computer that takes a while. Too late: the mouse goes back, for a button under it looks different, and the next try
        would take it for another one."""
        by, back = self.hurry, self.cursor()
        try:
            lag = self.lag() if by else None
            at = self.aim(x, y, lag)
            by = self.hurry
            self.move(*at, steps, duration)
            time.sleep(REST)
            if by:
                self.hurry = by
                try:
                    at = self.aim(*at, max(0.0, lag - self.rested), 0.0)
                    self.move(*at)
                    self._on_time(by, aimed=True)
                except Late:
                    if back:
                        self.move(*back)
                    raise
        finally:
            self.hurry = 0.0                 # refused or not: the next click is not in a hurry because of this one
        return at

    def _on_time(self, by: float, aimed: bool = False):
        """by: a click on something that moves is made by then, or not at all. aimed: the press comes next, and only the last aim counts."""
        from ..aim import ONTIME
        now = time.monotonic()
        if by and now > (self._aimed + ONTIME if aimed else by):
            raise Late("NOT clicked: it moves, and this computer was too slow to hit it just now. Try again")

    def remember(self, on: bool = True):
        """From now on keep small copies of what the screen shows (self.memory), if this backend gets every picture of it."""

    def menu_open(self) -> bool:
        """Is a menu or the list of a drop-down open? Only the Mac asks."""
        return False

    def share_lost(self) -> str:
        """Does the picture of the screen no longer come? "stopped" (the user ended the share), "broken" or ""."""
        return ""

    def share_again(self):
        pass

    def glide_for(self, steps: int, duration: float) -> tuple[int, float]:
        """A move asked for without a path of its own glides at the chosen mouse speed."""
        if self.hurry:
            self.hurry = 0.0
            return 1, 0.0
        return (steps, duration) if steps != 1 or duration else self.glide

    def start(self):
        return self

    def stop(self):
        pass

    def screen_size(self) -> tuple[int, int]:
        raise NotImplementedError

    def monitors(self) -> list[tuple]:
        """Every monitor as a box (x, y, w, h) on the screen."""
        return [(0, 0, *self.screen_size())]

    def monitor_of(self, box) -> tuple:
        """The monitor that shows the largest part of this box."""
        return max(self.monitors(), key=lambda m: _common(m, box))

    def view(self) -> tuple:
        """The part of the screen the model gets as a picture. With several monitors: those the window in front is on."""
        ms = self.monitors()
        if len(ms) < 2:
            return (0, 0, *self.screen_size())
        boxes = [b for b in self.focus_boxes() if b[2] > 0 and b[3] > 0]
        on = [m for m in ms if any(_common(m, b) >= 0.1 * b[2] * b[3] for b in boxes)]
        if not on:
            at = self.pointer() or self.cursor()
            on = [self.monitor_of((*at, 1, 1)) if at else ms[0]]
        x, y = min(m[0] for m in on), min(m[1] for m in on)
        return x, y, max(m[0] + m[2] for m in on) - x, max(m[1] + m[3] for m in on) - y

    def frame(self):
        """(numpy RGB frame at frame_size, timestamp)"""
        raise NotImplementedError

    def still(self, fresh: bool = False):
        """The screen in its full size (aim.Still): what frame() gave last was made from it, or (fresh) the newest one.
        The check right before a click by position compares two of them."""
        from ..aim import Still
        return Still(self.frame()[0])

    def film(self):
        """The pictures as they come, one by one, for something that keeps moving (lead.py)."""
        return Film(self)

    def pointer_box(self) -> tuple | None:
        """Where the mouse pointer covers the picture of the screen; None if it is not in the picture."""
        return None

    def cursor(self) -> tuple | None:
        """Where the mouse points."""
        return None

    def pointer(self) -> tuple | None:
        """Where to draw a pointer for the model, if the picture has none."""
        return None

    def windows(self) -> list[dict]:
        return []

    def snapshot(self, max_elems: int = 400):
        from .. import a11y
        return a11y.snapshot(screen=self.screen_size(), max_elems=max_elems)

    def locked(self) -> bool:
        return False

    def scope_pids(self) -> set[int] | None:
        """Processes whose windows count right now; None = all."""
        return None

    overlay_hidden = False   # True: pictures of the screen do not show OpenView's own panel and drawings

    def add_overlay(self, pid: int, in_pictures: bool = False):
        self.own_pids.add(pid)

    def overlay_boxes(self) -> list[tuple]:
        return []

    def focus_boxes(self) -> list[tuple]:
        """Screen boxes the model may see; empty = the whole screen."""
        return []

    def user_moved_since(self, t0: float) -> bool:
        return False

    def hands_busy(self, on: bool):
        """OpenView acts now (on=True) or has finished (False): text that appears meanwhile is its own."""

    def to_screen(self, fx: float, fy: float):
        fw, fh = self.frame_size
        W, H = self.screen_size()
        return fx * W / fw, fy * H / fh

    def window_op(self, op: str, wid=None):
        """close, minimize, maximize, restore or fullscreen (on, then off) for one window; desktop: all of them out of the way, then back."""
        raise NotImplementedError

    def move(self, x, y, steps=1, duration=0.0): raise NotImplementedError
    def click(self, x, y, button="left", count=1, steps=1, duration=0.0): raise NotImplementedError
    def scroll(self, x, y, dy: int): raise NotImplementedError
    def key(self, combo: str): raise NotImplementedError
    def move_by(self, dx: float, dy: float, steps: int = 12, duration: float = 0.25): raise NotImplementedError
    def key_hold(self, combo: str, seconds: float, stop=None): raise NotImplementedError
    def type_text(self, text: str, delay: float = 0.004, hold=None): raise NotImplementedError

    def drag(self, x1, y1, x2, y2, add=False):
        raise NotImplementedError
