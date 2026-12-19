"""Blur what lies behind the island (KDE Plasma 6.7+ and other compositors with ext-background-effect-v1).

GTK 3 has no call for this, so a tiny native library (native/island_blur.c) talks the protocol on GTK's own
Wayland connection. Built once with gcc + wayland-scanner into the data folder, like the keyboard watch's helper.
Without them, or on X11 and Windows, the island simply has no blur (its body is then drawn less transparent)."""
from __future__ import annotations

import ctypes
import math
import os
import shutil
import subprocess
from pathlib import Path

NATIVE = Path(__file__).with_name("native")


def lib_path() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "tandem" / "bin" / "island_blur.so"


def build() -> Path | None:
    out = lib_path()
    src, xml = NATIVE / "island_blur.c", NATIVE / "ext-background-effect-v1.xml"
    if out.exists() and out.stat().st_mtime >= max(src.stat().st_mtime, xml.stat().st_mtime):
        return out
    gcc, scanner = shutil.which("gcc") or shutil.which("cc"), shutil.which("wayland-scanner")
    if not gcc or not scanner:
        return None
    try:
        flags = subprocess.run(["pkg-config", "--cflags", "--libs", "wayland-client"], capture_output=True, text=True, check=True).stdout.split()
        tmp = out.parent / "build"
        tmp.mkdir(parents=True, exist_ok=True)
        subprocess.run([scanner, "client-header", str(xml), str(tmp / "ext-background-effect-v1-client-protocol.h")], check=True)
        subprocess.run([scanner, "private-code", str(xml), str(tmp / "ext-background-effect-v1-protocol.c")], check=True)
        subprocess.run([gcc, "-O2", "-shared", "-fPIC", f"-I{tmp}", "-o", str(out) + ".new", str(src),
                        str(tmp / "ext-background-effect-v1-protocol.c"), *flags], check=True, capture_output=True)
        os.replace(str(out) + ".new", out)
        return out
    except (OSError, subprocess.CalledProcessError):
        return None


def rounded_rects(x: int, y: int, w: int, h: int, r: int, step: int = 2) -> list[tuple[int, int, int, int]]:
    """A rounded rectangle as rectangles (a Wayland region has no curves): thin rows at the corners."""
    r = int(min(r, w // 2, h // 2))
    if r <= 0:
        return [(x, y, w, h)]
    out = []
    for dy in range(0, r, step):
        yc = r - (dy + step / 2)                       # distance from the corner circle's centre to this row's middle
        inset = int(round(r - math.sqrt(max(0.0, r * r - yc * yc))))
        hh = min(step, r - dy)
        out.append((x + inset, y + dy, w - 2 * inset, hh))
        out.append((x + inset, y + h - dy - hh, w - 2 * inset, hh))
    if h - 2 * r > 0:
        out.append((x, y + r, w, h - 2 * r))
    return out


class Blur:
    """Blur behind one GTK 3 window on Wayland. `ok` is True when the compositor said it can blur."""

    def __init__(self):
        self.ok = False
        self._lib = self._gtk = None
        self._last = None
        if os.environ.get("TANDEM_NO_BLUR") == "1" or not os.environ.get("WAYLAND_DISPLAY"):
            return
        so = build()
        if so is None:
            return
        try:
            self._lib = ctypes.CDLL(str(so))
            self._gtk = ctypes.CDLL("libgtk-3.so.0")
        except OSError:
            return
        g = self._gtk
        g.gdk_wayland_display_get_wl_display.restype = ctypes.c_void_p
        g.gdk_wayland_display_get_wl_display.argtypes = [ctypes.c_void_p]
        g.gdk_wayland_window_get_wl_surface.restype = ctypes.c_void_p
        g.gdk_wayland_window_get_wl_surface.argtypes = [ctypes.c_void_p]
        self._lib.island_blur_init.argtypes = [ctypes.c_void_p]
        self._lib.island_blur_set.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int32), ctypes.c_int]
        from gi.repository import Gdk
        d = Gdk.Display.get_default()
        if "Wayland" not in type(d).__name__:
            return
        self.ok = self._lib.island_blur_init(g.gdk_wayland_display_get_wl_display(_ptr(d))) == 2

    def set(self, gdk_window, rects):
        """Blur behind these rectangles (surface coordinates); [] removes it. Shows after the next redraw."""
        if not self.ok or gdk_window is None:
            return False
        surf = self._gtk.gdk_wayland_window_get_wl_surface(_ptr(gdk_window))
        key = (surf, tuple(rects))
        if not surf or key == self._last:
            return False
        self._last = key
        flat = [v for r in rects for v in r]
        arr = (ctypes.c_int32 * len(flat))(*flat)
        return bool(self._lib.island_blur_set(surf, arr, len(rects)))

    def forget(self):
        if self.ok:
            self._lib.island_blur_forget()
            self._last = None


def _ptr(gobj) -> int:
    """The C pointer behind a PyGObject object."""
    get = ctypes.pythonapi.PyCapsule_GetPointer
    get.restype = ctypes.c_void_p
    get.argtypes = [ctypes.py_object, ctypes.c_char_p]
    return get(gobj.__gpointer__, None)
