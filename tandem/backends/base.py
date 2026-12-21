"""Backend interface shared by the real desktop (Wayland portals) and the sandbox (X11)."""
from __future__ import annotations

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
          "insert": "Insert", "menu": "Menu", **{f"f{i}": f"F{i}" for i in range(1, 13)}}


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


class Backend:
    name = "base"
    frame_size = (1280, 800)
    glide = MOUSE_SPEEDS["fast"]

    def set_mouse_speed(self, speed: str | None):
        """deliberate, balanced or fast; anything else is fast."""
        self.glide = MOUSE_SPEEDS.get((speed or "fast").lower(), MOUSE_SPEEDS["fast"])
        return self

    def share_lost(self) -> str:
        """Does the picture of the screen no longer come? "stopped" (the user ended the share), "broken" or ""."""
        return ""

    def share_again(self):
        pass

    def glide_for(self, steps: int, duration: float) -> tuple[int, float]:
        """A move asked for without a path of its own glides at the chosen mouse speed."""
        return (steps, duration) if steps != 1 or duration else self.glide

    def start(self):
        return self

    def stop(self):
        pass

    def screen_size(self) -> tuple[int, int]:
        raise NotImplementedError

    def frame(self):
        """(numpy RGB frame at frame_size, timestamp)"""
        raise NotImplementedError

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

    def move(self, x, y, steps=1, duration=0.0): raise NotImplementedError
    def click(self, x, y, button="left", count=1, steps=1, duration=0.0): raise NotImplementedError
    def scroll(self, x, y, dy: int): raise NotImplementedError
    def key(self, combo: str): raise NotImplementedError
    def move_by(self, dx: float, dy: float, steps: int = 12, duration: float = 0.25): raise NotImplementedError
    def key_hold(self, combo: str, seconds: float, stop=None): raise NotImplementedError
    def type_text(self, text: str, delay: float = 0.004, hold=None): raise NotImplementedError

    def drag(self, x1, y1, x2, y2, add=False):
        raise NotImplementedError
