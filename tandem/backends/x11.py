"""Sandbox backend: an X11 display (rootful Xwayland inside a headless KWin).

Capture with XGetImage through ctypes (no extra packages), input with xdotool.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import subprocess
import threading
import time

import numpy as np

from .base import Backend, XNAMES, normalize_combo

_x11 = ctypes.CDLL(ctypes.util.find_library("X11"))


class XImage(ctypes.Structure):
    _fields_ = [("width", ctypes.c_int), ("height", ctypes.c_int), ("xoffset", ctypes.c_int),
                ("format", ctypes.c_int), ("data", ctypes.POINTER(ctypes.c_ubyte)),
                ("byte_order", ctypes.c_int), ("bitmap_unit", ctypes.c_int),
                ("bitmap_bit_order", ctypes.c_int), ("bitmap_pad", ctypes.c_int),
                ("depth", ctypes.c_int), ("bytes_per_line", ctypes.c_int),
                ("bits_per_pixel", ctypes.c_int)]


_x11.XOpenDisplay.restype = ctypes.c_void_p
_x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
_x11.XDefaultRootWindow.restype = ctypes.c_ulong
_x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
_x11.XGetImage.restype = ctypes.POINTER(XImage)
_x11.XGetImage.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                           ctypes.c_uint, ctypes.c_uint, ctypes.c_ulong, ctypes.c_int]
_x11.XDestroyImage = None  # macro; free data via XFree on the struct members instead
_x11.XFree.argtypes = [ctypes.c_void_p]
_x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
_x11.XQueryPointer.argtypes = [ctypes.c_void_p, ctypes.c_ulong] + [ctypes.POINTER(ctypes.c_ulong)] * 2 + \
    [ctypes.POINTER(ctypes.c_int)] * 4 + [ctypes.POINTER(ctypes.c_uint)]
ALLPLANES = 0xFFFFFFFF
ZPIXMAP = 2


class X11Sandbox(Backend):
    name = "sandbox"

    def __init__(self, display: str = ":47", size=(1280, 800), env: dict | None = None):
        self.display = display
        self.size = size
        self.frame_size = size
        self.env = dict(os.environ, **(env or {}), DISPLAY=display)
        self._dpy = None
        self._lock = threading.Lock()

    def start(self):
        self._dpy = _x11.XOpenDisplay(self.display.encode())
        if not self._dpy:
            raise RuntimeError(f"cannot open X display {self.display}")
        self._root = _x11.XDefaultRootWindow(self._dpy)
        return self

    def stop(self):
        if self._dpy:
            _x11.XCloseDisplay(self._dpy)
            self._dpy = None

    def screen_size(self):
        return self.size

    def frame(self):
        W, H = self.size
        with self._lock:
            img = _x11.XGetImage(self._dpy, self._root, 0, 0, W, H, ALLPLANES, ZPIXMAP)
            if not img:
                raise RuntimeError("XGetImage failed")
            im = img.contents
            bpl, bpp = im.bytes_per_line, im.bits_per_pixel
            buf = ctypes.string_at(im.data, bpl * H)
            _x11.XFree(im.data)
            _x11.XFree(img)
        arr = np.frombuffer(buf, np.uint8).reshape(H, bpl)
        if bpp == 32:
            arr = arr[:, : W * 4].reshape(H, W, 4)[:, :, [2, 1, 0]].copy()  # BGRX -> RGB
        else:
            arr = arr[:, : W * 3].reshape(H, W, 3)[:, :, ::-1].copy()
        return arr, time.time()

    def windows(self):
        from .. import a11y
        return a11y.windows()

    def cursor(self):
        r = ctypes.c_ulong(); c = ctypes.c_ulong()
        rx, ry, wx, wy = (ctypes.c_int() for _ in range(4)); m = ctypes.c_uint()
        with self._lock:
            _x11.XQueryPointer(self._dpy, self._root, ctypes.byref(r), ctypes.byref(c), ctypes.byref(rx),
                               ctypes.byref(ry), ctypes.byref(wx), ctypes.byref(wy), ctypes.byref(m))
        return rx.value, ry.value

    # ---------- hands ----------
    def _xdo(self, *args):
        subprocess.run(["xdotool", *map(str, args)], env=self.env, check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def move(self, x, y, steps=1, duration=0.0):
        self._xdo("mousemove", int(round(x)), int(round(y)))

    def click(self, x, y, button="left", count=1, steps=1, duration=0.0, add=False):
        b = {"left": 1, "middle": 2, "right": 3}[button]
        if add:
            self._xdo("keydown", "ctrl")
        self._xdo("mousemove", int(round(x)), int(round(y)), "click", "--repeat", count, "--delay", 60, b)
        if add:
            self._xdo("keyup", "ctrl")

    def scroll(self, x, y, dy: int):
        b = 5 if dy > 0 else 4
        self._xdo("mousemove", int(round(x)), int(round(y)), "click", "--repeat", abs(int(dy)), "--delay", 20, b)

    def key(self, combo: str):
        parts = normalize_combo(combo)
        names = [XNAMES.get(p, (p if p.isalnum() else f"U{ord(p):04X}") if len(p) == 1 else p.capitalize()) for p in parts]   # xdotool does not know "=" as a key
        self._xdo("key", "--clearmodifiers", "+".join(names))

    def type_text(self, text: str, delay: float = 0.004, hold=None):
        self._xdo("type", "--delay", max(1, int(delay * 1000)), "--", text)

    def drag(self, x1, y1, x2, y2, add=False):
        self._xdo("mousemove", x1, y1, *(["keydown", "ctrl"] if add else []), "mousedown", 1, "mousemove", int((x1 + x2) / 2), int((y1 + y2) / 2),
                  "mousemove", x2, y2, "mouseup", 1, *(["keyup", "ctrl"] if add else []))

    def place_windows(self) -> int:
        """No window manager here: pull top-level windows back on-screen and shrink ones that are too big."""
        W, H = self.size
        ids = subprocess.run(["xdotool", "search", "--onlyvisible", "--maxdepth", "1", "--name", ""],
                             env=self.env, capture_output=True, text=True).stdout.split()
        moved = 0
        for wid in ids:
            g = subprocess.run(["xdotool", "getwindowgeometry", "--shell", wid], env=self.env,
                               capture_output=True, text=True).stdout
            d = dict(l.split("=", 1) for l in g.split() if "=" in l)
            try:
                x, y, w, h = int(d["X"]), int(d["Y"]), int(d["WIDTH"]), int(d["HEIGHT"])
            except (KeyError, ValueError):
                continue
            if w <= 2 or h <= 2:
                continue
            nw, nh = min(w, W), min(h, H)
            nx, ny = min(max(0, x), W - nw), min(max(0, y), H - nh)
            if (nw, nh) != (w, h):
                self._xdo("windowsize", wid, nw, nh)
            if (nx, ny) != (x, y):
                self._xdo("windowmove", wid, nx, ny)
            moved += (nw, nh, nx, ny) != (w, h, x, y)
        return moved

    def focus_window_at(self, x, y):
        self._xdo("mousemove", x, y, "click", 1)

    def raise_window(self, name_substring: str) -> bool:
        out = subprocess.run(["xdotool", "search", "--onlyvisible", "--name", name_substring],
                             env=self.env, capture_output=True, text=True).stdout.split()
        if not out:
            return False
        self._xdo("windowraise", out[-1], "windowfocus", "--sync", out[-1])
        return True
