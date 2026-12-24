"""The real desktop on X11: GNOME on Xorg, Xfce, Cinnamon, MATE, LXQt, KDE on X11.

Windows come from the window manager (EWMH), pictures from XGetImage, input goes through XTEST.
Only libX11 and libXtst are needed, which every X11 desktop has."""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import threading
import time

import numpy as np

from .base import XNAMES, keysym_for, normalize_combo
from .polled import Polled
from .x11 import ALLPLANES, ZPIXMAP, _x11

_xtst = ctypes.CDLL(ctypes.util.find_library("Xtst") or "libXtst.so.6")
P, UL, I, U = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_uint
_x11.XInternAtom.restype = UL
_x11.XInternAtom.argtypes = [P, ctypes.c_char_p, I]
_x11.XGetWindowProperty.argtypes = [P, UL, UL, ctypes.c_long, ctypes.c_long, I, UL, ctypes.POINTER(UL), ctypes.POINTER(I),
                                    ctypes.POINTER(UL), ctypes.POINTER(UL), ctypes.POINTER(ctypes.POINTER(ctypes.c_ubyte))]
_x11.XGetGeometry.argtypes = [P, UL, ctypes.POINTER(UL)] + [ctypes.POINTER(I)] * 2 + [ctypes.POINTER(U)] * 4
_x11.XTranslateCoordinates.argtypes = [P, UL, UL, I, I, ctypes.POINTER(I), ctypes.POINTER(I), ctypes.POINTER(UL)]
_x11.XQueryTree.argtypes = [P, UL, ctypes.POINTER(UL), ctypes.POINTER(UL), ctypes.POINTER(ctypes.POINTER(UL)), ctypes.POINTER(U)]
_x11.XKeysymToKeycode.argtypes = [P, UL]
_x11.XKeysymToKeycode.restype = ctypes.c_ubyte
_x11.XStringToKeysym.argtypes = [ctypes.c_char_p]
_x11.XStringToKeysym.restype = UL
_x11.XkbKeycodeToKeysym.argtypes = [P, ctypes.c_ubyte, U, U]
_x11.XkbKeycodeToKeysym.restype = UL
_x11.XDisplayKeycodes.argtypes = [P, ctypes.POINTER(I), ctypes.POINTER(I)]
_x11.XChangeKeyboardMapping.argtypes = [P, I, I, ctypes.POINTER(UL), I]
_x11.XSendEvent.argtypes = [P, UL, I, ctypes.c_long, P]
for _f in ("XSync", "XFlush", "XRaiseWindow", "XGetWindowAttributes"):
    getattr(_x11, _f).argtypes = {"XSync": [P, I], "XFlush": [P], "XRaiseWindow": [P, UL], "XGetWindowAttributes": [P, UL, P]}[_f]
_xtst.XTestFakeKeyEvent.argtypes = [P, U, I, UL]
_xtst.XTestFakeButtonEvent.argtypes = [P, U, I, UL]
_xtst.XTestFakeMotionEvent.argtypes = [P, I, I, I, UL]


_x11.XGrabKey.argtypes = [P, I, U, UL, I, I, I]
_x11.XPending.argtypes = [P]
_x11.XNextEvent.argtypes = [P, P]


class _Attrs(ctypes.Structure):   # XWindowAttributes
    _fields_ = [("x", I), ("y", I), ("width", I), ("height", I), ("border_width", I), ("depth", I), ("visual", P), ("root", UL),
                ("cls", I), ("bit_gravity", I), ("win_gravity", I), ("backing_store", I), ("backing_planes", UL), ("backing_pixel", UL),
                ("save_under", I), ("colormap", UL), ("map_installed", I), ("map_state", I), ("all_event_masks", ctypes.c_long),
                ("your_event_mask", ctypes.c_long), ("do_not_propagate_mask", ctypes.c_long), ("override_redirect", I), ("screen", P)]


class _Client(ctypes.Structure):  # XClientMessageEvent
    _fields_ = [("type", I), ("serial", UL), ("send_event", I), ("display", P), ("window", UL), ("message_type", UL), ("format", I),
                ("data", ctypes.c_long * 5), ("pad", ctypes.c_long * 24)]


# A window can close between two questions about it. Xlib's own answer to that is to end the program.
_HANDLER = ctypes.CFUNCTYPE(I, P, P)(lambda d, e: 0)


class X11Desktop(Polled):
    name = "desktop"

    def __init__(self, frame_width: int = 1280, on_stop=None, stop_shortcut: str | None = None, **_):
        super().__init__()
        self.frame_width = frame_width
        self.on_stop = on_stop or (lambda: None)
        self.stop_shortcut = self.stop_key = stop_shortcut
        self.own_pids: set[int] = {os.getpid()}
        self._dpy = None
        self._lock = threading.RLock()     # one question to the X server at a time
        self._atoms: dict[str, int] = {}
        self._cursor = (0, 0)
        self._cursor_events: list[tuple[float, int, int]] = []
        self._our_moves: list[tuple[float, float, float]] = []
        self._free: list[int] | None = None    # keys the layout leaves unused
        self._spare: dict[int, int] = {}         # sign -> the unused key it has got, oldest first
        self._on = False

    def start(self, **_):
        _x11.XInitThreads()
        self._dpy = _x11.XOpenDisplay(None)
        if not self._dpy:
            raise RuntimeError("cannot open the X11 display")
        _x11.XSetErrorHandler(_HANDLER)
        self._root = _x11.XDefaultRootWindow(self._dpy)
        W, H = self.size = self._geometry(self._root)[2:]
        self.frame_size = (W, H) if W <= self.frame_width else (self.frame_width, round(H * self.frame_width / W / 2) * 2)
        self._cursor = self._pointer()
        self._on = True
        threading.Thread(target=self._watch_pointer, daemon=True).start()
        if self.stop_shortcut:
            threading.Thread(target=self._watch_key, args=(self.stop_shortcut,), daemon=True).start()
        return self

    def _watch_key(self, combo: str):
        """The stop key, on a connection of its own: it must work while the other one is busy."""
        d = _x11.XOpenDisplay(None)
        if not d:
            return
        mods, key = {"shift": 1, "ctrl": 4, "alt": 8, "super": 64}, normalize_combo(combo)
        code = _x11.XKeysymToKeycode(d, _x11.XStringToKeysym(XNAMES.get(key[-1], key[-1]).encode()))
        mask = sum(mods.get("super" if k == "meta" else k, 0) for k in key[:-1])
        for lock in (0, 2, 16, 18):     # also with Caps Lock or Num Lock on
            _x11.XGrabKey(d, code, mask | lock, _x11.XDefaultRootWindow(d), 1, 1, 1)
        _x11.XSync(d, 0)
        event = ctypes.create_string_buffer(192)
        while self._on:
            while self._on and _x11.XPending(d):
                _x11.XNextEvent(d, event)
                if ctypes.cast(event, ctypes.POINTER(I))[0] == 2:    # KeyPress
                    self.on_stop()
            time.sleep(0.03)
        _x11.XCloseDisplay(d)

    def stop(self):
        from .. import a11y
        a11y.before_exit()
        super().stop()
        self._on = False
        time.sleep(0.05)
        with self._lock:
            if self._dpy:
                for code in self._spare.values():
                    self._map(code, 0)
                _x11.XCloseDisplay(self._dpy)
                self._dpy = None

    # ---------- questions to the X server ----------
    def _atom(self, name: str) -> int:
        if name not in self._atoms:
            self._atoms[name] = _x11.XInternAtom(self._dpy, name.encode(), 0)
        return self._atoms[name]

    def _prop(self, wid: int, name: str) -> tuple[int, bytes | list[int]]:
        """(format, data): whole numbers for 32-bit properties, bytes for text."""
        kind, fmt, n, left = UL(), I(), UL(), UL()
        data = ctypes.POINTER(ctypes.c_ubyte)()
        with self._lock:
            if _x11.XGetWindowProperty(self._dpy, wid, self._atom(name), 0, 65536, 0, 0, ctypes.byref(kind), ctypes.byref(fmt), ctypes.byref(n),
                                       ctypes.byref(left), ctypes.byref(data)) or not data:
                return 0, b""
            try:
                if fmt.value == 32:
                    return 32, list(ctypes.cast(data, ctypes.POINTER(UL))[:n.value])
                return fmt.value, ctypes.string_at(data, n.value * max(1, fmt.value // 8))
            finally:
                _x11.XFree(data)

    def _numbers(self, wid: int, name: str) -> list[int]:
        f, d = self._prop(wid, name)
        return d if f == 32 else []

    def _text(self, wid: int, *names: str) -> str:
        for n in names:
            f, d = self._prop(wid, n)
            if f == 8 and d:
                return d.decode("utf-8", "replace").rstrip("\0")
        return ""

    def _geometry(self, wid: int) -> tuple[int, int, int, int]:
        root, x, y, w, h, b, d, child = UL(), I(), I(), U(), U(), U(), U(), UL()
        with self._lock:
            if not _x11.XGetGeometry(self._dpy, wid, *map(ctypes.byref, (root, x, y, w, h, b, d))):
                return 0, 0, 0, 0
            rx, ry = I(), I()
            _x11.XTranslateCoordinates(self._dpy, wid, root.value, 0, 0, ctypes.byref(rx), ctypes.byref(ry), ctypes.byref(child))
        return rx.value, ry.value, w.value, h.value

    def _describe(self, wid: int, norm: bool = True) -> dict:
        x, y, w, h = client = self._geometry(wid)
        shadow = self._numbers(wid, "_GTK_FRAME_EXTENTS")   # the window draws its own shadow
        if len(shadow) == 4:
            l, r, t, b = shadow
            x, y, w, h = x + l, y + t, w - l - r, h - t - b
        else:
            edge = self._numbers(wid, "_NET_FRAME_EXTENTS")  # the window manager draws the title bar around it
            if len(edge) == 4:
                l, r, t, b = edge
                x, y, w, h = x - l, y - t, w + l + r, h + t + b
        cls = [c for c in self._text(wid, "WM_CLASS").split("\0") if c]
        state = self._numbers(wid, "_NET_WM_STATE")
        kinds = self._numbers(wid, "_NET_WM_WINDOW_TYPE")
        title = self._text(wid, "_NET_WM_NAME", "WM_NAME")
        app = (cls[-1] if cls else "").lower()
        return {"id": wid, "title": title, "c": title, "app": app, "cls": app, "pid": (self._numbers(wid, "_NET_WM_PID") or [0])[0],
                "box": (x, y, w, h), "client": client, "min": self._atom("_NET_WM_STATE_HIDDEN") in state, "norm": norm and
                not any(self._atom("_NET_WM_WINDOW_TYPE_" + k) in kinds for k in ("DOCK", "DESKTOP", "SPLASH", "TOOLTIP", "NOTIFICATION"))}

    def _all(self) -> list[dict]:
        front = (self._numbers(self._root, "_NET_ACTIVE_WINDOW") or [0])[0]
        here = (self._numbers(self._root, "_NET_CURRENT_DESKTOP") or [0])[0]
        out = []
        for wid in self._numbers(self._root, "_NET_CLIENT_LIST_STACKING") or self._numbers(self._root, "_NET_CLIENT_LIST"):
            w = self._describe(wid)
            at = (self._numbers(wid, "_NET_WM_DESKTOP") or [here])[0]
            if w["box"][2] > 1 and at & 0xFFFFFFFF in (here, 0xFFFFFFFF):
                w["active"] = wid == front
                out.append(w)
        return out

    def _popups(self) -> list[dict]:
        """Menus and lists that programs open on their own, past the window manager."""
        root, parent, kids, n, out = UL(), UL(), ctypes.POINTER(UL)(), U(), []
        with self._lock:
            if not _x11.XQueryTree(self._dpy, self._root, ctypes.byref(root), ctypes.byref(parent), ctypes.byref(kids), ctypes.byref(n)):
                return []
            ids = kids[:n.value] if n.value else []
            if kids:
                _x11.XFree(kids)
            for wid in ids:
                a = _Attrs()
                if _x11.XGetWindowAttributes(self._dpy, wid, ctypes.byref(a)) and a.map_state == 2 and a.override_redirect and \
                        a.cls == 1 and a.width > 4 and a.height > 4:
                    out.append(wid)
        W, H = self.size
        found = [{**self._describe(wid, norm=False), "active": False} for wid in out]
        return [w for w in found if w["pid"] and w["box"][2] * w["box"][3] < W * H * 0.9]

    # ---------- eyes ----------
    def screen_size(self):
        return self.size

    def snap(self, box=None):
        x, y, W, H = box or (0, 0, *self.size)
        with self._lock:
            if not self._dpy:
                raise OSError("the connection to the screen is closed")      # asking without one ends the whole program
            img = _x11.XGetImage(self._dpy, self._root, x, y, W, H, ALLPLANES, ZPIXMAP)
            if not img:
                raise OSError("no picture of the screen")
            im = img.contents
            line, bits = im.bytes_per_line, im.bits_per_pixel
            buf = ctypes.string_at(im.data, line * H)
            _x11.XFree(im.data)
            _x11.XFree(img)
        n = 4 if bits == 32 else 3
        return np.frombuffer(buf, np.uint8).reshape(H, line)[:, : W * n].reshape(H, W, n)[:, :, 2::-1]

    def frame(self):
        self._full = self.look()
        arr = self._full[1]
        if self.frame_size != self.size:
            from PIL import Image
            return np.asarray(Image.fromarray(np.ascontiguousarray(arr)).resize(self.frame_size, Image.BILINEAR)), time.time()
        return arr.copy(), time.time()

    def windows(self) -> list[dict]:
        return [w for w in self._all() if w["norm"] and w["pid"] not in self.own_pids and w["title"] != "OpenView panel"]

    def active_window(self) -> dict | None:
        return next((w for w in self.windows() if w["active"] and not w["min"]), None)

    def scope_pids(self):
        a = self.active_window()
        return {a["pid"]} if a else set()

    def overlay_boxes(self):
        W, H = self.size
        return [w["box"] for w in self._all() + self._popups() if w["pid"] in self.own_pids and w["box"][2] * w["box"][3] < W * H / 2]

    def focus_boxes(self):
        """The window in front with its own dialogs and menus: the only part of the screen the model sees."""
        ws, pops = self._all(), self._popups()
        a = next((w for w in ws if w["active"] and w["norm"] and not w["min"] and w["pid"] not in self.own_pids), None)
        if a is None:
            return []
        return [a["box"]] + [w["box"] for w in pops if w["pid"] == a["pid"]]

    def snapshot(self, max_elems: int = 400):
        from .. import a11y
        a = self.active_window()
        if a is None:
            return []
        mine = [w for w in self.windows() if w["pid"] == a["pid"] and not w["min"]]

        def origin(pid, title, size, role):
            """Only the window in front and its menus. Newer programs (GTK 4) give positions inside their own window,
            so the place always comes from the window manager."""
            if role == "popup menu":
                return 0, 0, title
            if role == "window":            # the list of a button or drop-down; LibreOffice gives it a name and often a wrong place
                at = next(((*w["box"][:2], a["title"]) for w in self._popups() if w["pid"] == pid and w["box"][2:] == size), None)
                if at or not title.strip():
                    return at
            same = [w for w in mine if w["title"] == title] or [w for w in mine if w["title"] and (title.startswith(w["title"] + " - ") or w["title"].startswith(title))] \
                or [w for w in mine if w["client"][2:] == size or w["box"][2:] == size] or (mine if len(mine) == 1 else [])
            if not same:
                return None
            w = next((w for w in same if w["active"]), same[-1])
            x, y = (w["box"] if w["box"][2:] == size and w["client"][2:] != size else w["client"])[:2]
            return x, y, w["title"] if role in ("frame", "window") else title
        return a11y.snapshot(screen=self.size, max_elems=max_elems, pids={a["pid"]}, origin=origin, popups=[w["box"] for w in self._popups() if w["pid"] == a["pid"]])

    def wake(self) -> bool:
        """The window in front tells nothing: ask its program once (a11y.wake). True: now it can be read."""
        from .. import a11y
        a = self.active_window()
        return a is not None and a11y.wake(a["pid"], lambda: len(self.snapshot(max_elems=20)) > 3)

    def focus_window(self, title: str, wid=None) -> bool:
        t = title.lower().strip()
        ws = self.windows()
        hit = next((w for w in ws if w["id"] == wid), None) if wid is not None else \
            next((w for k in ("title", "app") for w in reversed(ws) if t and t in w[k].lower()), None)
        if hit is None:
            return False
        ev = _Client(type=33, send_event=1, display=self._dpy, window=hit["id"], message_type=self._atom("_NET_ACTIVE_WINDOW"), format=32)
        ev.data[0] = 2   # asked for by the user, so the window manager does not only blink
        with self._lock:
            _x11.XSendEvent(self._dpy, self._root, 0, (1 << 19) | (1 << 20), ctypes.byref(ev))
            _x11.XSync(self._dpy, 0)
        t0 = time.time()
        while time.time() - t0 < 1.0:
            a = self.active_window()
            if a and a["id"] == hit["id"]:
                return True
            time.sleep(0.02)
        return False

    def clipboard(self) -> str | None:
        from ..router import clipboard_text
        return clipboard_text()

    def close_window(self, wid) -> None:
        """Ask a window to close, as its X button does."""
        self._ask(wid, "_NET_CLOSE_WINDOW", 0, 2)     # 2: asked for by the user, not by the program itself

    def _ask(self, wid, what: str, *data: int):
        """Tell the window manager what should happen to this window."""
        ev = _Client(type=33, send_event=1, display=self._dpy, window=wid or self._root, message_type=self._atom(what), format=32)
        for i, d in enumerate(data):
            ev.data[i] = d
        with self._lock:
            _x11.XSendEvent(self._dpy, self._root, 0, (1 << 19) | (1 << 20), ctypes.byref(ev))
            _x11.XSync(self._dpy, 0)

    def window_op(self, op: str, wid=None):
        off, on, other = 0, 1, 2                      # what _NET_WM_STATE shall do with the states behind it
        tall, wide, full = (self._atom("_NET_WM_STATE_" + s) for s in ("MAXIMIZED_VERT", "MAXIMIZED_HORZ", "FULLSCREEN"))
        if op == "close":
            self.close_window(wid)
        elif op == "minimize":
            self._ask(wid, "WM_CHANGE_STATE", 3)      # IconicState
        elif op == "fullscreen":
            self._ask(wid, "_NET_WM_STATE", other, full, 0, 2)
        elif op == "desktop":
            self._shown_desktop = not getattr(self, "_shown_desktop", False)
            self._ask(None, "_NET_SHOWING_DESKTOP", int(self._shown_desktop))
        else:
            if op == "restore":
                self._ask(wid, "_NET_WM_STATE", off, full, 0, 2)
            self._ask(wid, "_NET_WM_STATE", on if op == "maximize" else off, tall, wide, 2)

    def _pointer(self) -> tuple[int, int]:
        r, c, m = UL(), UL(), U()
        x, y, wx, wy = I(), I(), I(), I()
        with self._lock:
            if self._dpy:
                _x11.XQueryPointer(self._dpy, self._root, *map(ctypes.byref, (r, c, x, y, wx, wy, m)))
        return x.value, y.value

    def _watch_pointer(self):
        while self._on:
            now = self._pointer()
            if now != self._cursor:
                self._cursor = now
                self._cursor_events.append((time.time(), *now))
                del self._cursor_events[:-200]
            time.sleep(0.03)

    def cursor(self):
        return self._pointer()

    def user_moved_since(self, t0: float, tol: float = 6.0, min_px: float = 40.0, min_events: int = 3) -> bool:
        """True if a person moved the mouse after t0 (see the Wayland backend)."""
        path, n, last = 0.0, 0, None
        for ts, x, y in list(self._cursor_events):
            if ts < t0:
                continue
            if not any(abs(ts - mt) < 0.35 and abs(x - mx) <= tol and abs(y - my) <= tol for mt, mx, my in self._our_moves[-50:]):
                n += 1
                if last is not None:
                    path += abs(x - last[0]) + abs(y - last[1])
            last = (x, y)
        return n >= min_events and path >= min_px

    # ---------- hands ----------
    def move(self, x, y, steps: int = 1, duration: float = 0.0):
        x0, y0 = self._cursor
        steps, duration = self.glide_for(steps, duration)
        for i in range(1, steps + 1):
            xi, yi = round(x0 + (x - x0) * i / steps), round(y0 + (y - y0) * i / steps)
            self._our_moves.append((time.time(), xi, yi))
            with self._lock:
                _xtst.XTestFakeMotionEvent(self._dpy, -1, xi, yi, 0)
                _x11.XFlush(self._dpy)
            if duration and steps > 1:
                time.sleep(duration / steps)
        del self._our_moves[:-200]

    def button(self, button="left", down=True):
        n = button if isinstance(button, int) else {"left": 1, "middle": 2, "right": 3}[button]
        with self._lock:
            _xtst.XTestFakeButtonEvent(self._dpy, n, int(down), 0)
            _x11.XFlush(self._dpy)

    def click(self, x, y, button="left", count=1, steps=1, duration=0.0, add=False):
        by = self.hurry
        self._echo(x, y, self.way if by else None)
        self.move(*self.aim(x, y), steps, duration)
        time.sleep(0.02)
        self._on_time(by, aimed=True)
        if add:
            self._press(self._code("Control_L")[0], True)
        for _ in range(count):
            self.button(button, True)
            self.button(button, False)
            if count > 1:
                time.sleep(0.04)
        if add:
            self._press(self._code("Control_L")[0], False)

    def scroll(self, x, y, dy: int):
        self.move(x, y)
        for _ in range(abs(int(dy))):
            self.button(5 if dy > 0 else 4, True)
            self.button(5 if dy > 0 else 4, False)
            time.sleep(0.008)

    def _press(self, code: int, down: bool):
        with self._lock:
            _xtst.XTestFakeKeyEvent(self._dpy, code, int(down), 0)
            _x11.XFlush(self._dpy)

    def _map(self, code: int, sym: int):
        _x11.XChangeKeyboardMapping(self._dpy, code, 2, (UL * 2)(sym, sym), 1)
        _x11.XSync(self._dpy, 0)

    def _code(self, sym: int | str) -> tuple[int, bool]:
        """(key, with shift) for this sign on the user's keyboard layout. A sign that is not on the keyboard gets a
        key that the layout leaves unused, for as long as OpenView runs."""
        if isinstance(sym, str):
            sym = _x11.XStringToKeysym(sym.encode())
        with self._lock:
            code = _x11.XKeysymToKeycode(self._dpy, sym)
            if code:
                for shift in (0, 1):
                    if _x11.XkbKeycodeToKeysym(self._dpy, code, 0, shift) == sym:
                        return code, bool(shift)
            if sym in self._spare:
                return self._spare[sym], False
            if self._free is None:
                lo, hi = I(), I()
                _x11.XDisplayKeycodes(self._dpy, ctypes.byref(lo), ctypes.byref(hi))
                self._free = [c for c in range(hi.value, lo.value, -1) if not any(_x11.XkbKeycodeToKeysym(self._dpy, c, 0, s) for s in (0, 1))][:24]
            if self._free:
                code = self._free.pop()
            elif self._spare:
                time.sleep(0.25)     # the sign that had this key must have arrived: programs look up its meaning late
                code = self._spare.pop(next(iter(self._spare)))
            else:
                raise ValueError("no free key for this sign")
            self._spare[sym] = code
            self._map(code, sym)
        time.sleep(0.05)   # programs read the new layout first
        return code, False

    def key(self, combo: str):
        parts = normalize_combo(combo)
        names = {"ctrl": "Control_L", "shift": "Shift_L", "alt": "Alt_L", "super": "Super_L"}
        codes = []
        for p in parts:
            name = names.get(XNAMES.get(p, p), XNAMES.get(p))
            if name is None and len(p) != 1:
                raise ValueError(f"unknown key {p!r}")
            code, shift = self._code(name if name is not None else keysym_for(p))
            codes += ([self._code("Shift_L")[0]] if shift and "shift" not in parts else []) + [code]
        for c in codes:
            self._press(c, True)
        for c in reversed(codes):
            self._press(c, False)

    def type_text(self, text: str, delay: float = 0.004, hold=None) -> int:
        """hold() is asked before every character; True ends the typing. Returns how many were typed."""
        up = self._code("Shift_L")[0]
        for n, ch in enumerate(text):
            if hold is not None and hold():
                return n
            if ch in "\n\t":
                self.key("Return" if ch == "\n" else "Tab")
                continue
            code, shift = self._code(keysym_for(ch))
            if shift:
                self._press(up, True)
            self._press(code, True)
            self._press(code, False)
            if shift:
                self._press(up, False)
            if delay:
                time.sleep(delay)
        return len(text)

    def drag(self, x1, y1, x2, y2, add=False):
        """add: with ctrl held, so that a selection grows."""
        self.move(x1, y1)
        if add:
            self._press(self._code("Control_L")[0], True)
        self.button("left", True)
        time.sleep(0.05)
        self.move(x2, y2, steps=12, duration=0.25)
        self.button("left", False)
        if add:
            self._press(self._code("Control_L")[0], False)
