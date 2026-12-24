"""Desktop backend for Windows 10 and 11: the same jobs as backends/wayland.py.

Eyes: pictures of the main screen, the window list, and UI Automation for what is inside the front
window. Hands: SendInput. A mouse hook tells the user's own mouse from OpenView's, and a hot key stops
the task. Windows asks for no permission here, so nothing is stored either."""
from __future__ import annotations

import ctypes
import os
import threading
import time
from ctypes import wintypes as wt

import numpy as np
from PIL import Image, ImageGrab

from .. import a11y
from .. import win32 as w32
from .base import normalize_combo
from .polled import Polled

u32 = w32.user32
ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", wt.POINT), ("mouseData", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


MOVE, ABSOLUTE, WHEEL = 0x1, 0x8000, 0x800
BUTTONS = {"left": (0x2, 0x4), "right": (0x8, 0x10), "middle": (0x20, 0x40)}
KEY_EXTENDED, KEY_UP, KEY_UNICODE = 0x1, 0x2, 0x4
VK = {"backspace": 0x08, "tab": 0x09, "return": 0x0D, "enter": 0x0D, "shift": 0x10, "ctrl": 0x11, "control": 0x11, "alt": 0x12, "escape": 0x1B, "esc": 0x1B,
      "space": 0x20, "pageup": 0x21, "page_up": 0x21, "pagedown": 0x22, "page_down": 0x22, "end": 0x23, "home": 0x24, "left": 0x25, "up": 0x26,
      "right": 0x27, "down": 0x28, "insert": 0x2D, "delete": 0x2E, "super": 0x5B, "meta": 0x5B, "menu": 0x5D,
      "volumemute": 0xAD, "volumedown": 0xAE, "volumeup": 0xAF, "medianext": 0xB0, "mediaprevious": 0xB1, "playpause": 0xB3, **{f"f{i}": 0x6F + i for i in range(1, 13)}}
OEM = {";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF, "`": 0xC0, "[": 0xDB, "\\": 0xDC, "]": 0xDD, "'": 0xDE}     # on the American layout
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5D, 0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB3}
NOT_WINDOWS = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow", "TopLevelWindowForOverflowXamlIsland",
               "XamlExplorerHostIslandWindow", "#32768", "#32769", "ComboLBox", "tooltips_class32", "IME", "MSCTFIME UI"}
MENUS = {"#32768", "ComboLBox", "Xaml_WindowedPopupClass", "MozillaDropShadowWindowClass", "Chrome_WidgetWin_2"}


class WindowsDesktop(Polled):
    name = "desktop"

    def __init__(self, frame_width: int = 1280, stop_shortcut: str | None = None, on_stop=None):
        super().__init__()
        w32.be_dpi_aware()
        self.on_stop = on_stop or (lambda: None)
        self.frame_width = frame_width
        self.stop_shortcut = stop_shortcut
        self.stop_key = ""   # the one Windows gave us
        self.own_pids: set[int] = {os.getpid()}   # add the panel's process id here
        self._moved: list[tuple[float, int, int]] = []   # the user's own mouse
        self._hook_id = 0
        self._last = None

    def start(self, restore=True, remember=True):
        W, H = self.screen_size()
        self.frame_size = (min(self.frame_width, W), round(H * min(self.frame_width, W) / W))
        ready = threading.Event()
        threading.Thread(target=self._listen, args=(ready,), daemon=True).start()
        ready.wait(3)
        return self

    def stop(self):
        super().stop()
        if self._hook_id:
            u32.PostThreadMessageW(self._hook_id, 0x12, 0, 0)   # WM_QUIT
            self._hook_id = 0

    def _listen(self, ready):
        """Own thread with a message loop: the user's mouse and the stop key arrive here."""
        def mouse(code, w, l):
            if code == 0 and w == 0x200:   # moved
                s = ctypes.cast(l, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                if not s.flags & 3:   # not made by a program
                    self._moved.append((time.time(), s.pt.x, s.pt.y))
                    del self._moved[:-200]
            return u32.CallNextHookEx(None, code, w, l)
        self._cb = w32.HOOKPROC(mouse)
        hook = u32.SetWindowsHookExW(14, self._cb, w32.kernel32.GetModuleHandleW(None), 0)   # WH_MOUSE_LL
        if self.stop_shortcut:
            for label, mods in ((self.stop_shortcut, self._mods(self.stop_shortcut)), ("Ctrl+Alt+Esc", 0x3)):
                if u32.RegisterHotKey(None, 1, mods | 0x4000, 0x1B):
                    self.stop_key = label
                    break
        self._hook_id = w32.kernel32.GetCurrentThreadId()
        ready.set()
        m = wt.MSG()
        while u32.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
            if m.message == 0x312:   # WM_HOTKEY
                self.on_stop()
        if hook:
            u32.UnhookWindowsHookEx(hook)

    @staticmethod
    def _mods(combo: str) -> int:
        return sum({"alt": 1, "ctrl": 2, "shift": 4, "super": 8, "meta": 8}.get(p, 0) for p in normalize_combo(combo))

    # ---------- eyes ----------
    def screen_size(self):
        return u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)

    def snap(self, box=None):
        return np.asarray(ImageGrab.grab(box and (box[0], box[1], box[0] + box[2], box[1] + box[3]), include_layered_windows=True).convert("RGB"))

    def frame(self):
        try:
            self._full = self.look()
            p = self._full[1]
            if p.shape[1::-1] != self.frame_size:
                p = np.asarray(Image.fromarray(p).resize(self.frame_size, Image.BILINEAR, reducing_gap=2.0))
            self._last = p
        except OSError:   # the password screen, or a question of Windows itself: nothing may look at those
            if self._last is None:
                self._last = np.zeros((self.frame_size[1], self.frame_size[0], 3), np.uint8)
            self._full = None
        return self._last, time.time()

    def _describe(self, h: int, front: int) -> dict:
        pid, cls = w32.pid_of(h), w32.class_of(h)
        if cls == "ApplicationFrameWindow":   # a store app lives in a frame that belongs to another program
            pid = next((p for k in w32.child_windows(h) if (p := w32.pid_of(k)) != pid), pid)
        return {"id": h, "title": w32.title_of(h), "app": w32.app_of(pid), "cls": cls, "pid": pid, "box": w32.box_of(h), "active": h == front}

    def _is_window(self, h: int) -> bool:
        if not u32.IsWindowVisible(h) or u32.IsIconic(h) or w32.class_of(h) in NOT_WINDOWS or w32.cloaked(h):
            return False
        ex = w32.style_of(h, ex=True)
        if ex & w32.WS_EX_TOOLWINDOW and not ex & w32.WS_EX_APPWINDOW or ex & w32.WS_EX_NOACTIVATE:
            return False
        return bool(w32.title_of(h)) and w32.pid_of(h) not in self.own_pids

    def windows(self):
        """Back to front, like a pile."""
        front = self._front()
        return [self._describe(h, front) for h in reversed(w32.top_windows()) if self._is_window(h)]

    def _front(self) -> int:
        h = u32.GetForegroundWindow() or 0
        h = u32.GetAncestor(h, w32.GA_ROOT) or h if h else 0
        if h and w32.pid_of(h) in self.own_pids:   # our own panel: the window below it is meant
            h = next((x for x in w32.top_windows() if self._is_window(x)), 0)
        return h

    def active_window(self) -> dict | None:
        h = self._front()
        if not h or w32.class_of(h) in NOT_WINDOWS or u32.IsIconic(h):
            return None
        return self._describe(h, h)

    def locked(self) -> bool:
        """The password screen and Windows' own security questions are another desktop: nothing is done there."""
        d = u32.OpenInputDesktop(0, False, 0x1)
        if not d:
            return True
        try:
            here = w32.desktop_name(u32.GetThreadDesktop(w32.kernel32.GetCurrentThreadId()))
            if here and w32.desktop_name(d) != here:
                return True
        finally:
            u32.CloseDesktop(d)
        return w32.app_of(w32.pid_of(u32.GetForegroundWindow() or 0)) in ("lockapp.exe", "logonui.exe")

    def scope_pids(self):
        a = self.active_window()
        return {a["pid"], w32.pid_of(a["id"])} if a else set()

    def overlay_boxes(self) -> list[tuple]:
        """Screen boxes of OpenView's own panel: hidden from the model, and never clicked by the agent."""
        W, H = self.screen_size()
        boxes = [w32.box_of(h) for h in w32.top_windows() if u32.IsWindowVisible(h) and w32.pid_of(h) in self.own_pids and w32.class_of(h) not in ("ConsoleWindowClass",)]
        return [b for b in boxes if b[2] > 1 and b[3] > 1 and b[2] * b[3] < W * H / 2]

    def _belongs(self, a: dict) -> list[int]:
        """Open menus, drop-downs and dialogs of the front window, the top one first."""
        out = []
        for h in w32.top_windows():
            if h == a["id"]:
                break   # what lies below it is another window
            if not u32.IsWindowVisible(h) or w32.pid_of(h) in self.own_pids or w32.cloaked(h):
                continue
            owner = u32.GetWindow(h, w32.GW_OWNER) or 0
            if w32.pid_of(h) == w32.pid_of(a["id"]) and (w32.class_of(h) in MENUS or owner and (owner == a["id"] or u32.GetAncestor(h, w32.GA_ROOTOWNER) == a["id"])):
                out.append(h)
        return out

    def focus_boxes(self) -> list[tuple]:
        """The front window with its dialogs and menus: the only part of the screen the model sees."""
        a = self.active_window()
        if a is None:
            return []
        return [tuple(a["box"])] + [b for h in self._belongs(a) if (b := w32.box_of(h))[2] > 1 and b[3] > 1]

    def snapshot(self, max_elems: int = 400):
        a = self.active_window()
        if a is None:
            return []
        dialog = w32.class_of(a["id"]) == "#32770"
        ws = [{"hwnd": h, "title": w32.title_of(h) or a["title"], "app": a["app"], "pid": a["pid"], "layer": 0} for h in self._belongs(a)]
        return a11y.snapshot(ws + [{"hwnd": a["id"], "title": a["title"], "app": a["app"], "pid": a["pid"], "layer": 0 if dialog else 1}],
                             screen=self.screen_size(), max_elems=max_elems)

    def focus_window(self, title: str, wid=None) -> bool:
        """wid: exactly this window, when several have the same title."""
        if wid is not None:
            return self._raise(wid)
        t = title.lower().strip()
        ws = self.windows()
        hit = next((w for w in reversed(ws) if t and t in w["title"].lower()), None) or next((w for w in reversed(ws) if t and t in w["app"]), None)
        return hit is not None and self._raise(hit["id"])

    def _raise(self, h: int) -> bool:
        t0 = time.time()
        while time.time() - t0 < 1.2:
            if u32.IsIconic(h):
                u32.ShowWindow(h, 9)
            # Windows lets a program bring a window forward only right after it made some input: an empty one may do.
            # If not, join the input of the program in front for a moment.
            self._send([INPUT(0, _U(mi=MOUSEINPUT()))])
            if not u32.SetForegroundWindow(h):
                # the usual way around the foreground lock: a tap of Alt counts as the user's own key
                self._send([INPUT(1, _U(ki=KEYBDINPUT(0x12, 0, 0, 0, 0))), INPUT(1, _U(ki=KEYBDINPUT(0x12, 0, 2, 0, 0)))])
                if u32.SetForegroundWindow(h):
                    time.sleep(0.05)
                    continue
                now = u32.GetForegroundWindow() or 0
                me, other = w32.kernel32.GetCurrentThreadId(), u32.GetWindowThreadProcessId(now, None) if now else 0
                if other and other != me and not u32.IsHungAppWindow(wt.HWND(now)) and u32.AttachThreadInput(me, other, True):
                    try:
                        u32.SetForegroundWindow(h)
                    finally:
                        u32.AttachThreadInput(me, other, False)
            time.sleep(0.05)
            f = u32.GetForegroundWindow()
            if f == h or u32.GetAncestor(f or 0, w32.GA_ROOTOWNER) == h:   # its open dialog counts
                return True
        return False

    def close_window(self, wid) -> None:
        """Ask a window to close, as its X button does. The program may ask about unsaved work first."""
        u32.PostMessageW(wt.HWND(wid), 0x0010, 0, 0)

    def window_op(self, op: str, wid=None):
        if op == "close":
            self.close_window(wid)
        elif op == "desktop":
            self.key("super+d")
        elif op == "fullscreen":
            self.key("f11")                  # Windows has no full screen of its own; browsers, folders and players take this key
        else:
            u32.ShowWindow(wt.HWND(wid), {"minimize": 6, "maximize": 3, "restore": 9}[op])

    def cursor(self):
        p = wt.POINT()
        u32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def user_moved_since(self, t0: float, min_px: float = 40.0, min_events: int = 3) -> bool:
        """True if a person moved the mouse after t0. Windows marks the moves that programs make."""
        ev = [(x, y) for t, x, y in list(self._moved) if t >= t0]
        return len(ev) >= min_events and sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(ev, ev[1:])) >= min_px

    # ---------- hands ----------
    @staticmethod
    def _send(inputs: list[INPUT]):
        n = u32.SendInput(len(inputs), (INPUT * len(inputs))(*inputs), ctypes.sizeof(INPUT))
        if n != len(inputs):
            raise OSError("Windows refused the input: a program that runs as administrator is in front, or the screen is locked")

    def _mouse(self, flags: int, x=0, y=0, data=0) -> INPUT:
        W, H = self.screen_size()
        return INPUT(0, _U(mi=MOUSEINPUT(int((x * 65536 + 32768) / W), int((y * 65536 + 32768) / H), data & 0xFFFFFFFF, flags, 0, 0)))

    def move(self, x, y, steps: int = 1, duration: float = 0.0):
        x0, y0 = self.cursor()
        steps, duration = self.glide_for(steps, duration)
        for i in range(1, steps + 1):
            self._send([self._mouse(MOVE | ABSOLUTE, int(x0 + (x - x0) * i / steps), int(y0 + (y - y0) * i / steps))])
            if duration and steps > 1:
                time.sleep(duration / steps)

    def button(self, button="left", down=True):
        if u32.GetSystemMetrics(23) and button != "middle":   # the user swapped the buttons; Windows swaps ours too
            button = "right" if button == "left" else "left"
        self._send([self._mouse(BUTTONS[button][0 if down else 1])])

    def click(self, x, y, button="left", count=1, steps=1, duration=0.0, add=False):
        by, t0 = self.hurry, time.monotonic()
        if not by:
            self._echo(x, y)
        self.move(*self.aim(x, y), steps, duration)
        time.sleep(0.02)
        self._on_time(by, aimed=True)
        if add:
            self._key(VK["ctrl"], True)
        for _ in range(count):
            self.button(button, True)
            self.button(button, False)
            if count > 1:
                time.sleep(0.04)
        if add:
            self._key(VK["ctrl"], False)
        if by:                           # only now: a picture is always one of the whole screen, and until it is done nothing else runs here. This click had to be on time
            self._echo(x, y, self.way, t0)

    def scroll(self, x, y, dy: int):
        self.move(x, y)
        time.sleep(0.02)
        self._send([self._mouse(WHEEL, data=-120 * int(dy))])   # Windows counts up as positive

    def _key(self, vk: int, down: bool):
        flags = (KEY_EXTENDED if vk in EXTENDED else 0) | (0 if down else KEY_UP)
        self._send([INPUT(1, _U(ki=KEYBDINPUT(vk, u32.MapVirtualKeyW(vk, 0), flags, 0, 0)))])

    def key(self, combo: str):
        """combo like 'ctrl+s', 'Return', 'shift+Delete'."""
        codes = []
        for p in normalize_combo(combo):
            c = VK.get(p)
            if c is None and len(p) == 1:
                # letters and digits have a key of their own name on every layout, a Russian one too
                c = ord(p.upper()) if p.isascii() and p.isalnum() else u32.VkKeyScanW(ctypes.c_wchar(p))
                if c not in (-1, 0xFFFF) and c >> 8 & 1 and VK["shift"] not in codes:
                    codes.append(VK["shift"])
                c = OEM.get(p) if c in (-1, 0xFFFF) else c & 0xFF
            if c is None:
                raise ValueError(f"unknown key {p!r}")
            codes.append(c)
        for c in codes:
            self._key(c, True)
        for c in reversed(codes):
            self._key(c, False)

    def _codes(self, combo: str) -> list[int]:
        codes = []
        for p in normalize_combo(combo):
            c = VK.get(p)
            if c is None and len(p) == 1:
                c = ord(p.upper()) if p.isascii() and p.isalnum() else u32.VkKeyScanW(ctypes.c_wchar(p))
                if c not in (-1, 0xFFFF) and c >> 8 & 1 and VK["shift"] not in codes:
                    codes.append(VK["shift"])
                c = OEM.get(p) if c in (-1, 0xFFFF) else c & 0xFF
            if c is None:
                raise ValueError(f"unknown key {p!r}")
            codes.append(c)
        return codes

    def move_by(self, dx: float, dy: float, steps: int = 12, duration: float = 0.25):
        """Relative mouse moves (no ABSOLUTE flag): a game that captured the mouse turns its view."""
        done_x = done_y = 0
        for i in range(1, steps + 1):
            nx, ny = int(dx * i / steps), int(dy * i / steps)
            self._send([INPUT(0, _U(mi=MOUSEINPUT(nx - done_x, ny - done_y, 0, MOVE, 0, 0)))])
            done_x, done_y = nx, ny
            time.sleep(duration / steps)

    def key_hold(self, combo: str, seconds: float, stop=None):
        """Hold keys down for some seconds (walk in a game); stop() True lets go early."""
        codes = self._codes(combo)
        for c in codes:
            self._key(c, True)
        try:
            end = time.time() + seconds
            while time.time() < end:
                if stop is not None and stop():
                    break
                time.sleep(min(0.05, max(0.0, end - time.time())))
        finally:
            for c in reversed(codes):
                self._key(c, False)

    def type_text(self, text: str, delay: float = 0.004, hold=None) -> int:
        """hold() is asked before every character; True ends the typing. Returns how many were typed.
        Characters go as characters, not as keys, so the keyboard layout does not matter."""
        for n, ch in enumerate(text):
            if hold is not None and hold():
                return n
            if ch in "\n\t":
                self.key("return" if ch == "\n" else "tab")
            else:
                raw = ch.encode("utf-16-le", "surrogatepass")
                units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
                self._send([INPUT(1, _U(ki=KEYBDINPUT(0, c, KEY_UNICODE | up, 0, 0))) for c in units for up in (0, KEY_UP)])
            if delay:
                time.sleep(delay)
        return len(text)

    def drag(self, x1, y1, x2, y2, add=False):
        """add: with ctrl held, so that a selection grows."""
        self.move(x1, y1)
        if add:
            self._key(VK["ctrl"], True)
        self.button("left", True)
        time.sleep(0.05)
        self.move(x2, y2, steps=12, duration=0.25)
        self.button("left", False)
        if add:
            self._key(VK["ctrl"], False)
