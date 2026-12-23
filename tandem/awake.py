"""Keep the screen on while a task runs, the way a video player does; it may lock again when the task ends.

A locked screen stops OpenView (it cannot see or reach the desktop any more), so a long task done while the
user is away ended with "screen-locked". Linux: org.freedesktop.ScreenSaver.Inhibit on the session bus (KDE,
GNOME, Xfce ...); the hold also ends when OpenView exits. Windows: SetThreadExecutionState. Mac: caffeinate.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading


def exact_timers():
    """macOS makes the short waits of programs in the background longer to save power; a click on something that moves then comes too late.
    What is returned must be kept: the exact timers end with it (`relaxed`)."""
    from Foundation import NSProcessInfo
    return NSProcessInfo.processInfo().beginActivityWithOptions_reason_(0xFF00FFFFFF, "OpenView is working on a task")   # user initiated, latency critical


def relaxed(activity):
    from Foundation import NSProcessInfo
    NSProcessInfo.processInfo().endActivity_(activity)


class Awake:
    def __init__(self, app: str = "OpenView", log=None, exact: bool = False):
        self.app, self.log, self.exact = app, log or (lambda t: None), exact      # exact: short waits, too (Mac)
        self.cookie = self.activity = None
        self.held = False
        self._lock = threading.Lock()
        self._bus = None

    def hold(self, why: str = "OpenView is working on a task"):
        with self._lock:
            if self.held:
                return
            try:
                if sys.platform == "win32":
                    import ctypes
                    ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED = 0x80000000, 0x00000001, 0x00000002
                    ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
                elif sys.platform == "darwin":
                    self.cookie = subprocess.Popen(["caffeinate", "-di", "-w", str(os.getpid())], stdin=subprocess.DEVNULL)      # ends with OpenView
                    self.activity = exact_timers() if self.exact else None
                else:
                    from gi.repository import Gio, GLib
                    if self._bus is None:
                        self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
                    r = self._bus.call_sync("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver", "org.freedesktop.ScreenSaver",
                                            "Inhibit", GLib.Variant("(ss)", (self.app, why)), GLib.VariantType("(u)"),
                                            Gio.DBusCallFlags.NONE, 3000, None)
                    self.cookie = r.unpack()[0]
                self.held = True
            except Exception as e:  # noqa: BLE001  no screen saver service: nothing to keep awake
                self.log(f"awake: could not keep the screen on ({e})")

    def release(self):
        with self._lock:
            if not self.held:
                return
            self.held = False
            try:
                if sys.platform == "win32":
                    import ctypes
                    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
                elif sys.platform == "darwin":
                    if self.activity is not None:
                        relaxed(self.activity)
                        self.activity = None
                    self.cookie.terminate()
                    self.cookie.wait(2)
                elif self.cookie is not None:
                    from gi.repository import Gio, GLib
                    self._bus.call_sync("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver", "org.freedesktop.ScreenSaver",
                                        "UnInhibit", GLib.Variant("(u)", (self.cookie,)), None, Gio.DBusCallFlags.NONE, 3000, None)
            except Exception as e:  # noqa: BLE001
                self.log(f"awake: could not let the screen lock again ({e})")
            self.cookie = None
