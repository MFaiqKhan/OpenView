"""Key combinations on the Mac. The rest of OpenView, and the models, say ctrl+s, Home and alt+Left as on Linux and Windows. Here that
becomes what a Mac expects. Nothing in here needs a Mac."""
from __future__ import annotations

from .backends.base import normalize_combo, split_combo

CODES = {"a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19,
         "3": 20, "4": 21, "6": 22, "5": 23, "=": 24, "9": 25, "7": 26, "-": 27, "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33, "i": 34, "p": 35, "return": 36,
         "enter": 36, "l": 37, "j": 38, "'": 39, "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46, ".": 47, "tab": 48, "space": 49, " ": 49, "`": 50,
         "backspace": 51, "escape": 53, "esc": 53, "delete": 117, "home": 115, "end": 119, "pageup": 116, "page_up": 116, "pagedown": 121, "page_down": 121,
         "left": 123, "right": 124, "down": 125, "up": 126, "insert": 114, "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101,
         "f10": 109, "f11": 103, "f12": 111, "cmd": 55, "shift": 56, "alt": 58, "ctrl": 59}
FLAGS = {"cmd": 1 << 20, "shift": 1 << 17, "alt": 1 << 19, "ctrl": 1 << 18}
FN = 1 << 23            # real keyboards set it with these keys
FN_KEYS = {"left", "right", "up", "down", "home", "end", "pageup", "page_up", "pagedown", "page_down", "delete", "insert", *(f"f{i}" for i in range(1, 13))}
MEDIA = {"volumeup": 0, "volumedown": 1, "volumemute": 7, "playpause": 16, "medianext": 17, "mediaprevious": 18}        # NX_KEYTYPE_...
SHIFTED = {"!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8", "(": "9", ")": "0", "_": "-", "+": "=", "{": "[", "}": "]", ":": ";", '"': "'",
           "~": "`", "|": "\\", "<": ",", ">": ".", "?": "/"}
TERMINALS = ("terminal", "iterm", "warp", "ghostty", "kitty", "alacritty", "wezterm", "hyper")
BROWSERS = ("chrome", "chromium", "firefox", "safari", "edge", "brave", "arc", "opera", "vivaldi")
MODS = ("ctrl", "alt", "shift", "cmd")

# (what is asked for) -> (what a Mac calls it); ctrl has become cmd by then
WHOLE = {("cmd", "home"): ("cmd", "up"), ("cmd", "end"): ("cmd", "down"), ("home",): ("cmd", "left"), ("end",): ("cmd", "right"),
         ("cmd", "left"): ("alt", "left"), ("cmd", "right"): ("alt", "right"), ("cmd", "backspace"): ("alt", "backspace"), ("cmd", "delete"): ("alt", "delete"),
         ("cmd", "y"): ("shift", "cmd", "z"), ("cmd", "tab"): ("ctrl", "tab"), ("alt", "f4"): ("cmd", "w"), ("f11",): ("ctrl", "cmd", "f"),
         ("alt", "tab"): ("cmd", "tab"), ("cmd", "pageup"): ("ctrl", "pageup"), ("cmd", "pagedown"): ("ctrl", "pagedown")}
IN_BROWSER = {("alt", "left"): ("cmd", "["), ("alt", "right"): ("cmd", "]"), ("f5",): ("cmd", "r"), ("f12",): ("alt", "cmd", "i"), ("alt", "d"): ("cmd", "l"), ("f6",): ("cmd", "l"),
              ("cmd", "h"): ("cmd", "y")}
IN_FINDER = {("f2",): ("return",), ("delete",): ("cmd", "backspace"), ("return",): ("cmd", "down"), ("alt", "up"): ("cmd", "up"), ("alt", "left"): ("cmd", "["),
             ("alt", "right"): ("cmd", "]"), ("cmd", "l"): ("shift", "cmd", "g"), ("cmd", "h"): ("shift", "cmd", "."), ("alt", "return"): ("cmd", "i")}


def on_mac(combo: str, app: str = "", typing: bool = False) -> list[str]:
    """The keys to press, modifiers first. app: the program in front; typing: a text field has the keyboard, where alt+Left is a word back and Return is a new line or the end of a name.
    Whoever writes cmd means it, and control (not ctrl) is the Mac's own control key."""
    said = split_combo(combo)
    if len(said) > 1 and said[0] in ("cmd", "command", "super", "meta", "win") or "control" in said:
        keys = ["cmd" if p in ("cmd", "command", "super", "meta", "win") else "ctrl" if p == "control" else normalize_combo(p)[0] for p in said]
        return _sorted(keys)
    keys, app = normalize_combo(combo), app.lower()
    keys = ["cmd" if k in ("super", "meta") else k for k in keys]
    if any(t in app for t in TERMINALS):
        if set(keys) in ({"ctrl", "shift", "c"}, {"ctrl", "shift", "v"}):
            keys.remove("shift")
        elif "ctrl" in keys:
            return _sorted(keys)                  # ctrl+c ends a program there, as everywhere
    keys = _sorted(["cmd" if k == "ctrl" else k for k in keys])
    shift = "shift" in keys and len(keys) > 1 and keys[-1] in ("home", "end", "left", "right")
    bare = tuple(k for k in keys if not (shift and k == "shift"))
    own = IN_BROWSER if any(b in app for b in BROWSERS) else IN_FINDER if app == "finder" else {}
    got = (own.get(bare) if not typing or bare in (("f5",), ("f12",), ("alt", "d"), ("f6",)) else None) or WHOLE.get(bare)
    return _sorted([*got, *(["shift"] if shift and "shift" not in got else [])]) if got else keys


def _sorted(keys: list[str]) -> list[str]:
    return [m for m in MODS if m in keys] + [k for k in keys if k not in MODS]


def code_of(key: str) -> tuple[int, bool]:
    """(key code on the American layout, with shift)"""
    if key in SHIFTED:
        return CODES[SHIFTED[key]], True
    if key not in CODES:
        raise ValueError(f"unknown key {key!r}")
    return CODES[key], False
