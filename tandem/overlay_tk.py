"""The island on Windows: the same messages, look and buttons as overlay.py (Linux).

The island is drawn by island_art.py (numpy + Pillow) and shown in a layered window with per-pixel transparency
(UpdateLayeredWindow): clicks go through where it is transparent. It never takes the keyboard, is left out of screen pictures
(so the model does not see it), can be dragged, and has a menu (settings button or right click). It follows Windows' own
light or dark look, high contrast and "show animations". Tk is only used for its event loop, the text bar and the drawing board
(marks, the ring around a target, the line around the screen). See overlay.py for the messages."""
from __future__ import annotations

import ctypes
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes as wt
from tkinter import font as tkfont

from . import draw
from . import win32 as w32
from .overlay import LOOK, colours, frame_level, load_pos, save_pos, theme_now

KEY = "#010203"
EXCLUDE_FROM_CAPTURE = 0x11   # Windows 10 version 2004 and later
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONUP, WM_MOUSELEAVE, WM_MOUSEACTIVATE = 0x200, 0x201, 0x202, 0x203, 0x205, 0x2A3, 0x21
WNDPROC = ctypes.WINFUNCTYPE(w32.LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte), ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD), ("biBitCount", wt.WORD),
                ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
                ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON), ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH),
                ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]


class TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("dwFlags", wt.DWORD), ("hwndTrack", wt.HWND), ("dwHoverTime", wt.DWORD)]


u32, g32 = w32.user32, w32.gdi32
for lib, name, args, res in (
        (u32, "RegisterClassExW", [ctypes.POINTER(WNDCLASSEXW)], wt.ATOM),
        (u32, "CreateWindowExW", [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  wt.HWND, wt.HMENU, wt.HINSTANCE, ctypes.c_void_p], wt.HWND),
        (u32, "DefWindowProcW", [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM], w32.LRESULT),
        (u32, "UpdateLayeredWindow", [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE), wt.HDC, ctypes.POINTER(wt.POINT),
                                      wt.COLORREF, ctypes.POINTER(BLENDFUNCTION), wt.DWORD], wt.BOOL),
        (u32, "GetDC", [wt.HWND], wt.HDC), (u32, "ReleaseDC", [wt.HWND, wt.HDC], ctypes.c_int),
        (u32, "SetCapture", [wt.HWND], wt.HWND), (u32, "ReleaseCapture", [], wt.BOOL),
        (u32, "TrackMouseEvent", [ctypes.POINTER(TRACKMOUSEEVENT)], wt.BOOL), (u32, "DestroyWindow", [wt.HWND], wt.BOOL),
        (u32, "LoadCursorW", [wt.HINSTANCE, ctypes.c_void_p], wt.HANDLE), (u32, "GetSystemMetrics", [ctypes.c_int], ctypes.c_int),
        (u32, "SystemParametersInfoW", [wt.UINT, wt.UINT, ctypes.c_void_p, wt.UINT], wt.BOOL),
        (u32, "CreatePopupMenu", [], wt.HMENU), (u32, "AppendMenuW", [wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR], wt.BOOL),
        (u32, "TrackPopupMenu", [wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, ctypes.c_void_p], wt.BOOL),
        (u32, "DestroyMenu", [wt.HMENU], wt.BOOL), (u32, "PostMessageW", [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM], wt.BOOL),
        (g32, "CreateCompatibleDC", [wt.HDC], wt.HDC), (g32, "DeleteDC", [wt.HDC], wt.BOOL),
        (g32, "CreateDIBSection", [wt.HDC, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD], wt.HBITMAP),
        (g32, "SelectObject", [wt.HDC, wt.HGDIOBJ], wt.HGDIOBJ), (g32, "DeleteObject", [wt.HGDIOBJ], wt.BOOL)):
    f = getattr(lib, name)
    f.argtypes, f.restype = args, res


def frame_of(win) -> int:
    win.update_idletasks()
    return w32.user32.GetAncestor(win.winfo_id(), w32.GA_ROOT) or win.winfo_id()


def make_quiet(win, through: bool = False):
    """On top, never the active window, not in the task bar. through: clicks go to what lies below."""
    h = frame_of(win)
    ex = w32.style_of(h, ex=True) | w32.WS_EX_NOACTIVATE | w32.WS_EX_TOOLWINDOW | (w32.WS_EX_TRANSPARENT | w32.WS_EX_LAYERED if through else 0)
    w32.user32.SetWindowLongW(h, w32.GWL_EXSTYLE, ex - 0x100000000 if ex & 0x80000000 else ex)
    w32.user32.SetWindowDisplayAffinity(h, EXCLUDE_FROM_CAPTURE)
    w32.user32.SetWindowPos(h, -1, 0, 0, 0, 0, 0x1 | 0x2 | 0x10)   # always on top; keep place and size, do not activate
    return h


def work_area() -> tuple[int, int, int, int]:
    r = wt.RECT()
    if u32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0):        # SPI_GETWORKAREA: the screen without the task bar
        return r.left, r.top, r.right - r.left, r.bottom - r.top
    return 0, 0, u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)


class HIGHCONTRAST(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwFlags", wt.DWORD), ("lpszDefaultScheme", wt.LPWSTR)]


def desktop_wishes() -> dict:
    """What Windows is set to: {"light": its look, "more": high contrast, "still": no animations}."""
    light = False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            light = bool(winreg.QueryValueEx(k, "AppsUseLightTheme")[0])
    except (OSError, ImportError):
        pass
    hc = HIGHCONTRAST(cbSize=ctypes.sizeof(HIGHCONTRAST))
    more = bool(u32.SystemParametersInfoW(0x42, hc.cbSize, ctypes.byref(hc), 0) and hc.dwFlags & 1)      # SPI_GETHIGHCONTRAST
    moves = wt.BOOL(1)
    ok = u32.SystemParametersInfoW(0x1042, 0, ctypes.byref(moves), 0)                                    # SPI_GETCLIENTAREAANIMATION
    return {"light": light, "more": more, "still": bool(ok) and not moves.value}


class Island:
    """The layered window. Drawn again only when something moves or changes."""

    def __init__(self, z: float, on_click, on_menu, on_moved):
        from .island_art import IslandArt, Shown
        self.art = IslandArt(z)
        self.z = z
        self.m = Shown()
        self.choice, self.wishes = theme_now(), desktop_wishes()      # the user's choice of a look, and what Windows is set to
        self.pointer = None              # where the pointer is inside the picture
        self.pointer_t = 0.0             # when it came or left
        self.dirty = True
        self.on_click, self.on_menu, self.on_moved = on_click, on_menu, on_moved
        self.pos = load_pos()            # {"cx": middle, "top": top}, or None: the top middle
        self.away = None                 # "top" or "bottom" while it is out of the way of a click of the agent
        self.size = (1, 1)
        self.layout: dict = {}
        self.visible = True
        self._dib = None
        self._down = None
        self._tracking = False
        self._proc = WNDPROC(self._wndproc)     # kept alive: Windows calls it
        hinst = w32.kernel32.GetModuleHandleW(None)
        wc = WNDCLASSEXW(cbSize=ctypes.sizeof(WNDCLASSEXW), style=0x8, lpfnWndProc=self._proc, hInstance=hinst,   # CS_DBLCLKS
                         hCursor=u32.LoadCursorW(None, ctypes.c_void_p(32512)), lpszClassName="OpenViewIsland")
        u32.RegisterClassExW(ctypes.byref(wc))
        ex = w32.WS_EX_LAYERED | w32.WS_EX_TOOLWINDOW | w32.WS_EX_NOACTIVATE | w32.WS_EX_TOPMOST
        self.hwnd = u32.CreateWindowExW(ex, "OpenViewIsland", "OpenView panel", 0x80000000, 0, 0, 1, 1, None, None, hinst, None)   # WS_POPUP
        u32.SetWindowDisplayAffinity(self.hwnd, EXCLUDE_FROM_CAPTURE)
        self.render()
        u32.ShowWindow(self.hwnd, 4)    # SW_SHOWNOACTIVATE

    @property
    def theme(self) -> str:
        return self.choice if self.choice in LOOK else "light" if self.wishes["light"] else "dark"

    # ---------- place ----------
    def place_xy(self, W, H):
        ax, ay, aw, ah = work_area()
        if self.away or self.pos is None:
            return ax + (aw - W) // 2, ay + ah - H if self.away == "bottom" else ay
        cx = min(max(self.pos["cx"], ax + W // 2), ax + aw - W + W // 2)
        top = min(max(self.pos["top"], ay), ay + ah - H)
        return cx - W // 2, top

    def box(self):
        x, y = self.place_xy(*self.size)
        return (x, y, self.size[0], self.size[1])

    # ---------- drawing ----------
    def render(self):
        self.dirty = False
        bgra, layout = self.art.frame(self.m, self.theme, self.wishes["more"], self.wishes["still"], self.pointer)
        H, W = bgra.shape[:2]
        if self._dib is None or self._dib[3] != (W, H):
            self._free()
            screen = u32.GetDC(None)
            mem = g32.CreateCompatibleDC(screen)
            bi = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=W, biHeight=-H, biPlanes=1, biBitCount=32, biCompression=0)
            bits = ctypes.c_void_p()
            bmp = g32.CreateDIBSection(screen, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
            old = g32.SelectObject(mem, bmp)
            u32.ReleaseDC(None, screen)
            self._dib = (mem, bmp, old, (W, H), bits)
        mem, bmp, old, _, bits = self._dib
        ctypes.memmove(bits, bgra.ctypes.data, W * H * 4)
        self.size = (W, H)
        x, y = self.place_xy(W, H)
        screen = u32.GetDC(None)
        blend = BLENDFUNCTION(0, 0, 255, 1)        # AC_SRC_OVER, per-pixel alpha
        u32.UpdateLayeredWindow(self.hwnd, screen, ctypes.byref(wt.POINT(x, y)), ctypes.byref(wt.SIZE(W, H)), mem,
                                ctypes.byref(wt.POINT(0, 0)), 0, ctypes.byref(blend), 2)       # ULW_ALPHA
        u32.ReleaseDC(None, screen)
        changed = layout != self.layout
        self.layout = layout
        return changed

    def _free(self):
        if self._dib is not None:
            mem, bmp, old = self._dib[:3]
            g32.SelectObject(mem, old)
            g32.DeleteObject(bmp)
            g32.DeleteDC(mem)
            self._dib = None

    def show(self, on: bool):
        self.visible = on
        u32.ShowWindow(self.hwnd, 4 if on else 0)

    # ---------- the hand ----------
    def hit(self, x, y):
        for name in ("yes", "no", "stop", "undo", "changes", "mic", "type", "gear", "close"):
            b = self.layout.get(name)
            if b and b[0] <= x <= b[0] + b[2] and b[1] <= y <= b[1] + b[3]:
                return name
        return None

    def _wndproc(self, hwnd, msg, wp, lp):
        try:
            x = ctypes.c_short(lp & 0xFFFF).value
            y = ctypes.c_short((lp >> 16) & 0xFFFF).value
            if msg == WM_MOUSEACTIVATE:
                return 3                                # MA_NOACTIVATE: never take the keyboard
            if msg == WM_MOUSEMOVE:
                if not self._tracking:
                    tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), 0x2, hwnd, 0)   # TME_LEAVE
                    u32.TrackMouseEvent(ctypes.byref(tme))
                    self._tracking = True
                d = self._down
                if d is not None and d["button"] is None:
                    sx, sy = d["screen"]
                    p = wt.POINT()
                    w32.user32.GetCursorPos(ctypes.byref(p))
                    if d["moved"] or abs(p.x - sx) + abs(p.y - sy) > 5:
                        d["moved"] = True
                        W, H = self.size
                        bx, by = d["box"]
                        self.away = None
                        self.pos = {"cx": bx + (p.x - sx) + W // 2, "top": by + (p.y - sy)}
                        self.render()
                if self.pointer is None:
                    self.pointer_t = time.time()
                was, self.pointer = self.hit(*self.pointer) if self.pointer else None, (x, y)
                self.dirty |= was != self.hit(x, y)
                return 0
            if msg == WM_MOUSELEAVE:
                self._tracking = False
                self.pointer, self.pointer_t, self.dirty = None, time.time(), True
                return 0
            if msg == WM_LBUTTONDOWN:
                p = wt.POINT()
                w32.user32.GetCursorPos(ctypes.byref(p))
                bx, by, _, _ = self.box()
                self._down = {"button": self.hit(x, y), "screen": (p.x, p.y), "box": (bx, by), "moved": False}
                u32.SetCapture(hwnd)
                return 0
            if msg == WM_LBUTTONUP:
                u32.ReleaseCapture()
                d, self._down = self._down, None
                if d is None:
                    return 0
                if d["moved"]:
                    save_pos(self.pos)
                    self.on_moved(self.pos)
                elif d["button"] and d["button"] == self.hit(x, y):
                    self.on_click(d["button"])
                return 0
            if msg == WM_LBUTTONDBLCLK:
                if self.hit(x, y) is None:
                    self.pos = self.away = None
                    save_pos(None)
                    self.render()
                    self.on_moved(None)
                return 0
            if msg == WM_RBUTTONUP:
                p = wt.POINT()
                w32.user32.GetCursorPos(ctypes.byref(p))
                self.on_menu(p.x, p.y)
                return 0
        except Exception:   # noqa: BLE001  never let an error escape into Windows' message loop
            pass
        return u32.DefWindowProcW(hwnd, msg, wp, lp)


def main():
    w32.be_dpi_aware()
    root = tk.Tk()
    root.withdraw()
    root.title("OpenView panel")
    try:                                   # the icon in Alt+Tab of the menu
        from pathlib import Path
        root.iconphoto(True, tk.PhotoImage(file=str(Path(__file__).with_name("icons") / "openview-48.png")))
    except Exception:
        pass
    z = max(1.0, root.winfo_fpixels("1i") / 96)   # 1.5 on a screen set to 150 %
    px = lambda n: round(n * z)   # noqa: E731
    family = "Segoe UI" if "Segoe UI" in tkfont.families(root) else "TkDefaultFont"
    state: dict = {"confirm": None, "tick": 0, "menu": False, "settings_mtime": None}
    inbox: queue.Queue = queue.Queue()

    def out(d):
        sys.stdout.write(json.dumps(d) + "\n")
        sys.stdout.flush()

    def close_now():
        show_ring(None)
        isl.show(False)   # at once: ending the task and the microphone takes a moment
        out({"close": True})

    def answer(ok, why):
        c = state["confirm"]
        if c:
            isl.m.asked()
            state["confirm"], isl.dirty = None, True
            if board["aim"] and board["aim"]["hold"]:
                board["aim"] = None
            redraw_board()
            out({"confirm": {"id": c["id"], "ok": ok, "why": why}})

    def clicked(name):
        if name == "stop":
            out({"stop": True})
        elif name == "close":
            close_now()
        elif name == "gear":
            b = isl.layout.get("gear")
            x, y, _, _ = isl.box()
            show_menu(x + b[0], y + b[1] + b[3] + px(4)) if b else show_menu(x, y)
        elif name in ("undo", "changes", "mic", "type"):
            pick(name)
        elif name == "yes":
            answer(True, "button")
        elif name == "no":
            answer(False, "button")

    def launch(sub):
        try:
            from .app import launch as app_launch
            app_launch(sub)
        except Exception:   # noqa: BLE001
            pass

    typer: dict = {"win": None}

    def close_typer(tell=True):
        w = typer["win"]
        if w is None:
            return
        typer["win"] = None
        try:
            w.destroy()
        except tk.TclError:
            pass
        if tell:
            out({"typing": False})

    def open_typer():
        """Typing instead of talking: a small box under the island that takes the keyboard until Enter or Esc
        (the island itself never takes it)."""
        if typer["win"] is not None or state["confirm"]:
            return
        w = tk.Toplevel(root)
        w.title("Type a task for OpenView")
        w.attributes("-topmost", True)
        x, y, bw, bh = isl.box()
        w.geometry(f"{max(px(420), bw)}x{px(40)}+{x}+{y + bh + px(6)}")
        e = tk.Entry(w, font=(family, -px(14)))
        e.pack(fill="both", expand=True, padx=px(6), pady=px(6))

        def submit(_ev=None):
            text = e.get().strip()
            if text:
                out({"typed": text})
            close_typer()
        e.bind("<Return>", submit)
        e.bind("<Escape>", lambda _ev: close_typer())
        w.protocol("WM_DELETE_WINDOW", close_typer)
        typer["win"] = w
        out({"typing": True})
        w.after(50, lambda: (w.focus_force(), e.focus_set()))

    def pick(key):
        out({"menu_pick": key})
        if key == "type":
            open_typer()
        elif key == "mic":
            isl.m.handle({"mic": not isl.m.mic})
            isl.dirty = True
            out({"mic": isl.m.mic})
        elif key == "undo":
            isl.m.can_undo, isl.dirty = False, True
            out({"undo": True})
        elif key == "changes":
            out({"changes": True})
        elif key == "settings":
            launch("settings")
        elif key == "phone":
            launch("phone")
        elif key == "log":
            try:
                from .app import LOG
                os.startfile(str(LOG))   # noqa: S606  the user's own log, in their editor
            except (OSError, AttributeError, ImportError):
                pass
        elif key == "top":
            isl.pos = isl.away = None
            save_pos(None)
            out({"island": None})
        elif key == "corner":
            next_place()
        elif key in ("light", "dark"):
            try:
                from .app import load, save
                s_ = load()
                s_["island_theme"] = key
                save(s_)
            except Exception:   # noqa: BLE001
                pass
            isl.choice, isl.dirty = key, True
        elif key == "quit":
            close_now()

    def show_menu(x, y):
        """Windows' own popup menu. It needs its owner in front while open (else a click elsewhere does not close it),
        so the island comes forward for the menu and the app the user was in gets the keyboard back afterwards."""
        if state["menu"]:
            return
        dark = isl.theme == "dark"
        items = (("type", "Type a task…"), *((("mic", "Turn the microphone off" if isl.m.mic else "Turn the microphone on"),) if isl.m.mic is not None else ()),
                 ("changes", "What changed…"), *((("undo", "Undo last task"),) if isl.m.can_undo and not isl.m.busy else ()), (None, None),
                 ("settings", "Settings…"), ("phone", "Phone…"), ("log", "Open the log"), (None, None),
                 ("top", "Back to the top middle"), ("corner", "Next corner\tWin+Shift+M"), (None, None),
                 ("light" if dark else "dark", "Light look" if dark else "Dark look"), (None, None), ("quit", "Quit OpenView"))
        hm = u32.CreatePopupMenu()
        keys = []
        for key, text in items:
            if key is None:
                u32.AppendMenuW(hm, 0x800, 0, None)                 # MF_SEPARATOR
            else:
                keys.append(key)
                u32.AppendMenuW(hm, 0, len(keys), text)             # MF_STRING, id = 1, 2, ...
        state["menu"] = True
        report(force=True)
        out({"menu_shown": True})
        prev = w32.user32.GetForegroundWindow()
        try:
            w32.user32.SetForegroundWindow(isl.hwnd)
            cmd = u32.TrackPopupMenu(hm, 0x100 | 0x2, int(x), int(y), 0, isl.hwnd, None)   # TPM_RETURNCMD | TPM_RIGHTBUTTON
            u32.PostMessageW(isl.hwnd, 0, 0, 0)                      # WM_NULL: lets the menu close properly
        finally:
            u32.DestroyMenu(hm)
            if prev:
                w32.user32.SetForegroundWindow(prev)
            state["menu"] = False
            report(force=True)
        if cmd:
            pick(keys[cmd - 1])

    def presets():
        ax, ay, aw, ah = work_area()
        W, H = isl.size
        return [None, {"cx": ax + aw - W // 2, "top": ay}, {"cx": ax + aw - W // 2, "top": ay + ah - H},
                {"cx": ax + aw // 2, "top": ay + ah - H}, {"cx": ax + W // 2, "top": ay + ah - H}, {"cx": ax + W // 2, "top": ay}]

    def next_place():
        ps = presets()
        cur = isl.pos
        i = 0
        if cur is not None:
            near = [abs(p["cx"] - cur["cx"]) + abs(p["top"] - cur["top"]) if p else 1e9 for p in ps]
            i = near.index(min(near)) if min(near) < 40 else 0
        isl.pos, isl.away = ps[(i + 1) % len(ps)], None
        save_pos(isl.pos)
        out({"island": isl.pos})

    last_report: dict = {}

    def report(force=False):
        rep = {"stop": None, "close": None, "gear": None, "yes": None, "no": None, "undo": None, "changes": None, "mic": None, "type": None, **isl.layout,
               "menu_open": state["menu"], "theme": isl.theme, "still": isl.wishes["still"]}
        if force or rep != last_report.get("r"):
            last_report["r"] = rep
            out({"layout": rep})

    isl = Island(z, clicked, lambda x, y: show_menu(x, y), lambda pos: out({"island": pos}))

    board: dict = {"win": None, "canvas": None, "marks": [], "aim": None, "frame": False}
    AIM_LIFE = 2.2                   # seconds the ring stays after a step
    note_font = tkfont.Font(family=family, size=-px(14), weight="bold")   # in pixels, like the boxes of the elements
    tag_font = tkfont.Font(family=family, size=-px(12), weight="bold")

    def show_marks(marks):
        board["marks"] = marks or []
        redraw_board()

    def round_box(c, x, y, w, h, r, **how):
        """Tk has no rounded box: a smooth shape through these points."""
        r = min(r, w / 2, h / 2)
        pts = []
        for cx, cy, sx, sy in ((x + w, y, -1, 1), (x + w, y + h, -1, -1), (x, y + h, 1, -1), (x, y, 1, 1)):
            pts += [(cx + sx * r, cy), (cx, cy), (cx, cy), (cx, cy + sy * r)] if sx == -sy else [(cx, cy + sy * r), (cx, cy), (cx, cy), (cx + sx * r, cy)]
        c.create_polygon([v for p in pts for v in p], smooth=True, **how)

    def draw_aim(c, SW, SH):
        """The ring around the thing OpenView acts on, or asks about, and beside it what it does there."""
        a_ = board["aim"]
        x, y, w, h = a_["box"]
        look, pad = colours(isl.theme, isl.wishes["more"]), px(5)
        for wide, col in ((px(5), "#0d0f14"), (px(2), LOOK["dark"]["ask" if a_["hold"] else "act"])):      # dark on both sides of the bright line
            round_box(c, x - pad, y - pad, w + 2 * pad, h + 2 * pad, px(9), fill="", outline=col, width=wide)
        lw, lh = tag_font.measure(a_["label"]) + px(24), tag_font.metrics("linespace") + px(12)
        gx = x + w + px(12) if x + w + px(12) + lw < SW - 8 else x - px(12) - lw
        gx, gy = max(8, min(SW - lw - 8, gx)), max(8, min(SH - lh - 8, y + h / 2 - lh / 2))
        round_box(c, gx, gy, lw, lh, px(8), fill=look["body"], outline=look["line"], width=1)
        c.create_text(gx + lw / 2, gy + lh / 2, text=a_["label"], fill=look["text"], font=tag_font)

    def redraw_board():
        """Drawings over the whole screen; every click goes through them."""
        marks, more = board["marks"], board["aim"] or board["frame"]
        if (marks or more) and board["win"] is None:
            w = tk.Toplevel(root)
            w.title("OpenView board")
            w.overrideredirect(True)
            w.geometry(f"{root.winfo_screenwidth()}x{root.winfo_screenheight()}+0+0")
            w.attributes("-transparentcolor", KEY)
            c = tk.Canvas(w, bg=KEY, highlightthickness=0)
            c.pack(fill="both", expand=True)
            make_quiet(w, through=True)
            board.update(win=w, canvas=c)
        if board["win"] is None:
            return
        c = board["canvas"]
        c.delete("all")
        if not marks and not more:
            board["win"].withdraw()
            return
        SW, SH, high = root.winfo_screenwidth(), root.winfo_screenheight(), note_font.metrics("linespace") + 3
        if board["frame"]:           # a thin still line around the screen: OpenView has the mouse
            c.create_rectangle(1, 1, SW - 2, SH - 2, outline=LOOK["dark"]["act"], width=3)
            c.create_rectangle(3, 3, SW - 4, SH - 4, outline="#0d0f14", width=1)
        if board["aim"]:
            draw_aim(c, SW, SH)
        for s in draw.layout(marks, SW, SH, lambda t: (note_font.measure(t), high), avoid=[isl.box()]):
            kind, color = s[0], s[-1]
            if kind == "ellipse":
                c.create_oval(s[1], s[2], s[1] + s[3], s[2] + s[4], outline=color, width=px(4))
            elif kind == "rect":
                c.create_rectangle(s[1], s[2], s[1] + s[3], s[2] + s[4], outline=color, width=px(4))
            elif kind in ("line", "arrow"):
                c.create_line(*s[1:5], fill=color, width=px(4), arrow="last" if kind == "arrow" else "none", arrowshape=(px(14), px(16), px(6)))
            elif kind == "bubble":
                _, x, y, w, h, lines, _c = s
                c.create_rectangle(x, y, x + w, y + h, fill="#16181d", outline=color, width=px(2))
                c.create_text(x + 12, y + 9, text="\n".join(lines), fill="white", font=note_font, anchor="nw")
            elif kind == "badge":
                c.create_oval(s[1] - px(13), s[2] - px(13), s[1] + px(13), s[2] + px(13), fill=color, outline="")
                c.create_text(s[1], s[2], text=s[3], fill="white", font=note_font)
            elif kind == "tag":        # show numbers: a small numbered tag at the top left of a control
                w_ = max(px(18), tag_font.measure(s[3]) + px(10))
                c.create_rectangle(s[1], s[2], s[1] + w_, s[2] + px(18), fill="#121418", outline=color, width=px(1))
                c.create_text(s[1] + w_ / 2, s[2] + px(9), text=s[3], fill="white", font=tag_font)
        board["win"].deiconify()
        make_quiet(board["win"], through=True)

    def show_ring(b):
        show_marks([{"shape": "box", "box": b}] if b else [])


    def handle(d):
        if "target" in d:
            show_ring(d["target"])
        if "aim" in d:
            a_ = d["aim"]
            board["aim"] = {"box": a_["box"], "label": a_["label"].replace(" · ", " "), "t": time.time(), "hold": bool(a_.get("hold"))} if a_ else None
            redraw_board()
        if "marks" in d:
            show_marks(d["marks"])
        if "quit" in d:
            root.quit()
            return
        if d.get("show"):
            isl.show(True)
        if "confirm" in d:
            close_typer()                 # typed words never answer a question
            state["confirm"] = {"id": d["confirm"]["id"], "until": time.time() + d["confirm"].get("seconds", 15)}
        isl.m.handle(d)
        isl.dirty = True
        if state["confirm"] and isl.m.confirm is None:                         # the question was answered elsewhere
            state["confirm"] = None
            if board["aim"] and board["aim"]["hold"]:
                board["aim"] = None
                redraw_board()
        line = frame_level(isl.m.state, isl.m.busy) > 0 and not isl.m.confirm
        if line != board["frame"]:
            board["frame"] = line
            redraw_board()
        if "edge" in d:                   # the agent wants to click where the island is
            isl.away = "bottom" if d["edge"] == "bottom" else "top"
        if "busy" in d and not d["busy"]:             # not sooner: it could come back under a click of the agent
            isl.away = None
        if d.get("type") is not None:
            open_typer() if d["type"] else close_typer()
        if "theme" in d:
            isl.choice = d["theme"]
        for k, name in (("contrast", "more"), ("reduced-motion", "still")):    # tests: as if Windows had said so
            if k in d:
                isl.wishes = {**isl.wishes, name: bool(d[k])}
                state["wishes"] = {**state.get("wishes", {}), name: bool(d[k])}
        if "hover" in d:                  # tests: the pointer on the island
            isl.pointer, isl.pointer_t = (isl.size[0] / 2, 1) if d["hover"] else None, 0.0
        if "key" in d:
            if d["key"] in ("yes", "no") and state["confirm"]:
                answer(d["key"] == "yes", "key")
            elif d["key"] == "move":
                next_place()
        if d.get("menu") == "open":
            b = isl.layout.get("gear") or [0, 0, 0, 0]
            x, y, _, _ = isl.box()
            root.after(10, lambda: show_menu(x + b[0], y + b[1] + b[3]))
        elif d.get("menu") == "close":
            state["menu"] = False      # Windows closes its own menu (Esc or a click elsewhere)
        if d.get("pick"):
            pick(d["pick"])

    def reader():
        for ln in sys.stdin:
            try:
                inbox.put(json.loads(ln))
            except json.JSONDecodeError:
                continue
        inbox.put({"quit": True})   # OpenView is gone

    def pump():
        """Messages, the question's countdown, the clock, and a new frame when something moves or has changed."""
        try:
            while True:
                handle(inbox.get_nowait())
        except queue.Empty:
            pass
        now = time.time()
        state["tick"] += 1
        c = state["confirm"]
        if c and now >= c["until"]:
            answer(False, "timeout")   # no answer means no
        aim_ = board["aim"]
        if aim_ and not aim_["hold"] and now - aim_["t"] > AIM_LIFE:
            board["aim"] = None
            redraw_board()
        if state["tick"] % 50 == 0:              # the settings window may change the look, and so may Windows
            try:
                from .app import SETTINGS
                mt = SETTINGS.stat().st_mtime
                if state["settings_mtime"] is not None and mt != state["settings_mtime"]:
                    isl.choice, isl.dirty = theme_now(), True
                state["settings_mtime"] = mt
            except (OSError, ImportError):
                pass
            wishes = {**desktop_wishes(), **state.get("wishes", {})}
            isl.dirty |= wishes != isl.wishes
            isl.wishes = wishes
        was = (isl.m.rest, isl.m.open, isl.m.words, isl.m.state)
        if now - isl.pointer_t > (0.15 if isl.pointer else 0.6) and not state["menu"]:
            isl.m.point(isl.pointer is not None)
        isl.m.step(now)
        isl.dirty |= was != (isl.m.rest, isl.m.open, isl.m.words, isl.m.state) or isl.art.moving
        slow = (isl.m.timer or isl.m.confirm or isl.m.can_undo) and state["tick"] % 6 == 0       # the seconds
        if isl.visible and (isl.dirty or slow or isl.m.moves(isl.wishes["still"], now - isl.art.t0)):
            isl.render()
            report()
        root.after(40, pump)

    threading.Thread(target=reader, daemon=True).start()
    root.after(40, pump)
    report(force=True)
    out({"ready": True, "layer": True})
    root.mainloop()


if __name__ == "__main__":
    main()
