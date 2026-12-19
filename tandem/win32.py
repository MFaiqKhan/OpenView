"""Small pieces of the Windows API that several modules need (ctypes only, nothing to install)."""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes as wt

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll")
try:
    dwmapi = ctypes.WinDLL("dwmapi")
except OSError:
    dwmapi = None

LRESULT = ctypes.c_ssize_t
ENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
for lib, name, args, res in (
        (user32, "GetForegroundWindow", [], wt.HWND), (user32, "GetWindow", [wt.HWND, wt.UINT], wt.HWND), (user32, "GetAncestor", [wt.HWND, wt.UINT], wt.HWND),
        (user32, "EnumWindows", [ENUMPROC, wt.LPARAM], wt.BOOL), (user32, "EnumChildWindows", [wt.HWND, ENUMPROC, wt.LPARAM], wt.BOOL),
        (user32, "GetWindowTextW", [wt.HWND, wt.LPWSTR, ctypes.c_int], ctypes.c_int), (user32, "GetClassNameW", [wt.HWND, wt.LPWSTR, ctypes.c_int], ctypes.c_int),
        (user32, "GetWindowLongW", [wt.HWND, ctypes.c_int], wt.LONG), (user32, "SetWindowLongW", [wt.HWND, ctypes.c_int, wt.LONG], wt.LONG),
        (user32, "GetWindowRect", [wt.HWND, ctypes.POINTER(wt.RECT)], wt.BOOL), (user32, "GetWindowThreadProcessId", [wt.HWND, ctypes.POINTER(wt.DWORD)], wt.DWORD),
        (user32, "IsWindowVisible", [wt.HWND], wt.BOOL), (user32, "IsWindowEnabled", [wt.HWND], wt.BOOL), (user32, "IsIconic", [wt.HWND], wt.BOOL),
        (user32, "SetForegroundWindow", [wt.HWND], wt.BOOL), (user32, "ShowWindow", [wt.HWND, ctypes.c_int], wt.BOOL),
        (user32, "SendMessageTimeoutW", [wt.HWND, wt.UINT, wt.WPARAM, ctypes.c_void_p, wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_size_t)], LRESULT),
        (user32, "SetWindowPos", [wt.HWND, wt.HWND] + [ctypes.c_int] * 4 + [wt.UINT], wt.BOOL), (user32, "GetDlgCtrlID", [wt.HWND], ctypes.c_int),
        (user32, "SetWindowDisplayAffinity", [wt.HWND, wt.DWORD], wt.BOOL), (user32, "OpenInputDesktop", [wt.DWORD, wt.BOOL, wt.DWORD], wt.HANDLE),
        (user32, "CloseDesktop", [wt.HANDLE], wt.BOOL), (user32, "GetThreadDesktop", [wt.DWORD], wt.HANDLE),
        (user32, "GetUserObjectInformationW", [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)], wt.BOOL),
        (user32, "GetCursorPos", [ctypes.POINTER(wt.POINT)], wt.BOOL), (user32, "SetWindowsHookExW", [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD], wt.HHOOK),
        (user32, "CallNextHookEx", [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM], LRESULT), (user32, "UnhookWindowsHookEx", [wt.HHOOK], wt.BOOL),
        (user32, "RegisterHotKey", [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT], wt.BOOL), (user32, "PostThreadMessageW", [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM], wt.BOOL),
        (user32, "GetMessageW", [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT], wt.BOOL),
        (kernel32, "OpenProcess", [wt.DWORD, wt.BOOL, wt.DWORD], wt.HANDLE), (kernel32, "CloseHandle", [wt.HANDLE], wt.BOOL),
        (kernel32, "QueryFullProcessImageNameW", [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)], wt.BOOL),
        (kernel32, "GetModuleHandleW", [wt.LPCWSTR], wt.HMODULE), (kernel32, "GetCurrentThreadId", [], wt.DWORD)):
    f = getattr(lib, name)
    f.argtypes, f.restype = args, res

user32.GetGUIThreadInfo.argtypes = [wt.DWORD, ctypes.c_void_p]
GW_OWNER, GA_ROOT, GA_ROOTOWNER = 4, 2, 3
GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW, WS_EX_NOACTIVATE, WS_EX_TRANSPARENT, WS_EX_LAYERED, WS_EX_TOPMOST = 0x80, 0x40000, 0x8000000, 0x20, 0x80000, 0x8
WM_GETTEXT, WM_GETTEXTLENGTH = 0x0D, 0x0E


def be_dpi_aware():
    """Positions in real pixels, on screens with any scaling. Must run before the first window call."""
    for set_it in (lambda: user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)), lambda: ctypes.WinDLL("shcore").SetProcessDpiAwareness(2) == 0,
                   lambda: user32.SetProcessDPIAware()):
        try:
            if set_it():
                return
        except (AttributeError, OSError):
            continue


def top_windows() -> list[int]:
    """All top-level windows, the front one first."""
    out = []
    user32.EnumWindows(ENUMPROC(lambda h, _: out.append(h) or True), 0)
    return out


def child_windows(hwnd: int) -> list[int]:
    out = []
    user32.EnumChildWindows(hwnd, ENUMPROC(lambda h, _: out.append(h) or True), 0)
    return out


def title_of(hwnd) -> str:
    b = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, b, 512)
    return b.value


def class_of(hwnd) -> str:
    b = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, b, 256)
    return b.value


def pid_of(hwnd) -> int:
    p = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
    return p.value


def style_of(hwnd, ex: bool = False) -> int:
    return user32.GetWindowLongW(hwnd, GWL_EXSTYLE if ex else GWL_STYLE) & 0xFFFFFFFF


def box_of(hwnd) -> tuple[int, int, int, int]:
    """x, y, w, h of what one sees: without the invisible border that Windows 10 and 11 add."""
    r = wt.RECT()
    if dwmapi is None or dwmapi.DwmGetWindowAttribute(wt.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0 or r.right <= r.left:
        user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def cloaked(hwnd) -> bool:
    """Store apps keep windows that count as visible but are not shown; so do other virtual desktops."""
    v = wt.DWORD()
    return dwmapi is not None and dwmapi.DwmGetWindowAttribute(wt.HWND(hwnd), 14, ctypes.byref(v), ctypes.sizeof(v)) == 0 and v.value != 0


_exe: dict[int, str] = {}


def exe_of(pid: int) -> str:
    """Full path of a program, or ""."""
    if pid in _exe:
        return _exe[pid]
    h = kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    name = ""
    if h:
        b, n = ctypes.create_unicode_buffer(1024), wt.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, b, ctypes.byref(n)):
            name = b.value
        kernel32.CloseHandle(h)
    if name:
        if len(_exe) > 500:
            _exe.clear()
        _exe[pid] = name
    return name


def app_of(pid: int) -> str:
    """notepad.exe, msedge.exe, ..."""
    return os.path.basename(exe_of(pid)).lower()


def command_line(pid: int) -> str:
    """How a program was started, or "" if Windows does not say."""
    h = kernel32.OpenProcess(0x1000, False, pid)
    if not h:
        return ""
    try:
        size = wt.ULONG(0)
        ntdll.NtQueryInformationProcess(wt.HANDLE(h), 60, None, 0, ctypes.byref(size))   # ProcessCommandLineInformation
        b = ctypes.create_string_buffer(max(size.value, 4096) + 16)
        if ntdll.NtQueryInformationProcess(wt.HANDLE(h), 60, b, len(b), ctypes.byref(size)) != 0:
            return ""

        class UNICODE_STRING(ctypes.Structure):
            _fields_ = [("Length", wt.USHORT), ("MaximumLength", wt.USHORT), ("Buffer", ctypes.c_void_p)]
        s = UNICODE_STRING.from_buffer(b)
        return ctypes.wstring_at(s.Buffer, s.Length // 2) if s.Buffer else ""
    finally:
        kernel32.CloseHandle(h)


def send_message(hwnd, msg: int, w: int = 0, l=0, timeout_ms: int = 700) -> int | None:
    """SendMessage that gives up on a program that hangs (None)."""
    res = ctypes.c_size_t()
    ok = user32.SendMessageTimeoutW(hwnd, msg, w, l, 0x2, timeout_ms, ctypes.byref(res))
    return res.value if ok else None


def control_text(hwnd, limit: int = 400_000) -> str | None:
    """The text inside a classic control, such as the text area of Notepad."""
    n = send_message(hwnd, WM_GETTEXTLENGTH)
    if n is None or n > limit:
        return None
    b = ctypes.create_unicode_buffer(n + 2)
    return b.value if send_message(hwnd, WM_GETTEXT, n + 1, ctypes.cast(b, ctypes.c_void_p), 2000) is not None else None


def desktop_name(handle) -> str:
    b, n = ctypes.create_unicode_buffer(128), wt.DWORD()
    return b.value if user32.GetUserObjectInformationW(handle, 2, b, ctypes.sizeof(b), ctypes.byref(n)) else ""
