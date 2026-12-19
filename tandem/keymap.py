"""Which keys give a sign on the keyboard layout that is in use (Wayland).

Keys are pressed by their place. On a French keyboard the place of A gives Q, so "ctrl+a" sent as on a US keyboard would quit
the program. The compositor hands its key map to every client that asks for the keyboard, so this is a client of a few
messages that asks, takes the map and leaves. libxkbcommon, which every Wayland desktop has, explains the map."""
from __future__ import annotations

import array
import ctypes
import ctypes.util
import mmap
import os
import socket
import struct
import time

from .backends.base import KEYCODES, SHIFTED

# the keys in the middle of a keyboard that write signs: not the number pad, not the extra keys of some keyboards (a key for "("
# alone, say), which many programs do not know
WRITING = {*range(2, 14), *range(16, 28), *range(30, 42), 43, *range(44, 54), 57, 86, 89, 124}
LEVEL3, RIGHT_ALT = 0xFE03, 100                     # ISO_Level3_Shift, usually on the right Alt key
# a dead key waits for the next letter; with the space bar it gives its own sign
DEAD = {0xFE50: "`", 0xFE51: "'", 0xFE52: "^", 0xFE53: "~", 0xFE57: '"'}
Press = tuple[int, bool, bool, bool]                # key, with shift, with AltGr, then the space bar


def fetch(timeout: float = 1.0) -> bytes | None:
    """The key map of the compositor, as text. None if there is none to be had."""
    name = os.environ.get("WAYLAND_DISPLAY")
    if not name:
        return None
    path = name if name.startswith("/") else os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), name)
    fds: list[int] = []
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(timeout)
        s.connect(path)
        send = lambda obj, op, body=b"": s.sendall(struct.pack("=II", obj, (8 + len(body)) << 16 | op) + body)  # noqa: E731
        send(1, 1, struct.pack("=I", 2))                # wl_display.get_registry -> 2
        buf, end, seat = b"", time.time() + timeout, False
        while time.time() < end:
            data, anc, _, _ = s.recvmsg(65536, socket.CMSG_SPACE(16))
            if not data:
                return None
            for level, kind, raw in anc:
                if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
                    got = array.array("i")
                    got.frombytes(raw[:len(raw) - len(raw) % got.itemsize])
                    fds += got
            buf += data
            while len(buf) >= 8:
                obj, word = struct.unpack_from("=II", buf)
                size = word >> 16
                if size < 8 or len(buf) < size:
                    break
                op, body, buf = word & 0xFFFF, buf[8:size], buf[size:]
                if obj == 2 and op == 0 and not seat:   # wl_registry.global: number, name of the interface, version
                    num, n = struct.unpack_from("=II", body)
                    if body[8:8 + n - 1] == b"wl_seat":
                        seat = True
                        send(2, 0, struct.pack("=II", num, 8) + b"wl_seat\0" + struct.pack("=II", 1, 3))      # bind -> 3
                        send(3, 1, struct.pack("=I", 4))                                                       # get_keyboard -> 4
                elif obj == 4 and op == 0 and fds:      # wl_keyboard.keymap: format, (file), size
                    kind, size = struct.unpack("=II", body)
                    if kind != 1 or not 0 < size < 4_000_000:
                        return None
                    with mmap.mmap(fds[0], size, mmap.MAP_PRIVATE, mmap.PROT_READ) as m:
                        return m[:size].rstrip(b"\0")
                elif obj == 1 and op == 0:              # wl_display.error
                    return None
    except (OSError, struct.error, ValueError):
        pass
    finally:
        for fd in fds:
            os.close(fd)
        s.close()
    return None


_lib = None


def _xkb():
    global _lib
    if _lib is None:
        x = ctypes.CDLL(ctypes.util.find_library("xkbcommon") or "libxkbcommon.so.0")
        p, u, i = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int
        for name, back, *args in (("xkb_context_new", p, i), ("xkb_keymap_new_from_string", p, p, ctypes.c_char_p, i, i), ("xkb_keymap_unref", None, p), ("xkb_context_unref", None, p),
                                  ("xkb_keymap_min_keycode", u, p), ("xkb_keymap_max_keycode", u, p), ("xkb_keymap_num_layouts", u, p), ("xkb_keymap_num_layouts_for_key", u, p, u),
                                  ("xkb_keymap_num_levels_for_key", u, p, u, u), ("xkb_keymap_mod_get_index", u, p, ctypes.c_char_p), ("xkb_keysym_to_utf32", u, u),
                                  ("xkb_keymap_key_get_syms_by_level", i, p, u, u, u, ctypes.POINTER(ctypes.POINTER(u))),
                                  ("xkb_keymap_key_get_mods_for_level", ctypes.c_size_t, p, u, u, u, ctypes.POINTER(u), ctypes.c_size_t)):
            f = getattr(x, name)
            f.restype, f.argtypes = back, args
        _lib = x
    return _lib


def read(text: bytes) -> list[dict[str, Press]]:
    """One table per layout in the map: sign -> how to press it."""
    x = _xkb()
    ctx = x.xkb_context_new(1)      # 1: no folders of its own are needed
    km = x.xkb_keymap_new_from_string(ctx, text, 1, 0)
    if not km:
        x.xkb_context_unref(ctx)
        raise ValueError("the key map could not be read")
    try:
        bit = lambda name: 0 if (n := x.xkb_keymap_mod_get_index(km, name)) > 31 else 1 << n  # noqa: E731
        shift, level3 = bit(b"Shift"), bit(b"Mod5")
        syms, masks = ctypes.POINTER(ctypes.c_uint32)(), (ctypes.c_uint32 * 16)()
        found: list[dict[str, list[tuple]]] = [{} for _ in range(x.xkb_keymap_num_layouts(km))]
        altgr = [None] * len(found)
        for key in range(max(9, x.xkb_keymap_min_keycode(km)), min(255, x.xkb_keymap_max_keycode(km)) + 1):
            code, many = key - 8, x.xkb_keymap_num_layouts_for_key(km, key)
            if not many:
                continue
            for g, table in enumerate(found):
                g2 = g if g < many else 0
                for level in range(x.xkb_keymap_num_levels_for_key(km, key, g2)):
                    if x.xkb_keymap_key_get_syms_by_level(km, key, g2, level, ctypes.byref(syms)) != 1:
                        continue
                    sym = syms[0]
                    if sym == LEVEL3 and (altgr[g] is None or code == RIGHT_ALT):
                        altgr[g] = code
                    if code not in WRITING:
                        continue
                    n = x.xkb_keymap_key_get_mods_for_level(km, key, g2, level, masks, 16)
                    fits = [m for m in masks[:n] if not m & ~(shift | level3)]
                    if not fits:
                        continue
                    m = min(fits, key=lambda v: (bool(v & level3), bool(v & shift)))
                    sign = DEAD.get(sym) or (chr(u) if (u := x.xkb_keysym_to_utf32(sym)) >= 32 and u != 127 else None)
                    if sign:
                        table.setdefault(sign, []).append((sym in DEAD, bool(m & level3), bool(m & shift), code))
        out = []
        for g, table in enumerate(found):
            best = {}
            for sign, ways in table.items():
                ways = [w for w in ways if not w[1] or altgr[g]]
                if ways:
                    dead, third, up, code = min(ways)
                    best[sign] = (code, up, third, dead)
            best["AltGr"] = (altgr[g] or RIGHT_ALT, False, False, False)
            out.append(best)
        return out
    finally:
        x.xkb_keymap_unref(km)
        x.xkb_context_unref(ctx)


US: dict[str, Press] = {**{c: (k, False, False, False) for c, k in KEYCODES.items() if len(c) == 1}, **{c.upper(): (k, True, False, False) for c, k in KEYCODES.items() if len(c) == 1 and c.isalpha()},
                        **{c: (KEYCODES[k], True, False, False) for c, k in SHIFTED.items()}, "AltGr": (RIGHT_ALT, False, False, False)}


class Layout:
    """The layout in use. `group` tells which one of several it is; both are asked again before every text, because people switch."""

    def __init__(self, group=lambda: 0, get=fetch):
        self.group, self.get, self._text, self._tables = group, get, None, [US]

    def table(self) -> dict[str, Press]:
        text = self.get()
        if text and text != self._text:
            try:
                self._tables, self._text = read(text) or [US], text
            except (OSError, AttributeError, ValueError):       # no library, or a map it cannot read
                self._tables, self._text = [US], text
        g = self.group() if len(self._tables) > 1 else 0
        return self._tables[g if g < len(self._tables) else 0]

    def shortcut(self, sign: str) -> tuple[int, bool]:
        """(key, with shift) for one letter or sign of a key combination."""
        now = self.table()
        for t in (now, *self._tables, US):      # a Cyrillic or Arabic layout has no Latin letters: programs then go by another layout, or by the place of the key
            if sign in t and not t[sign][2] and not t[sign][3]:
                code, up = t[sign][:2]
                return code, up and not sign.isdigit()      # French digits need shift for writing, not in a shortcut
        raise ValueError(f"unknown key {sign!r}")
