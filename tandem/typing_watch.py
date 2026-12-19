"""Notice that the person is typing, so that OpenView holds still as it does when they take the mouse.

On KDE Wayland no ordinary program may see key presses (KWin's keyboard monitor answers "Only screen readers are
allowed"), and that is right. What programs do report, through accessibility, is that text appeared in a field.
Text that appears in the focused, editable field while OpenView itself is not acting was typed by someone else.

Only the time of such an event is kept: never the text, never which keys. Terminals are left out, because their
output arrives the same way; so typing in a terminal is not noticed (moving the mouse still is)."""
from __future__ import annotations

import threading
import time

SLACK = 0.8          # programs report text a little after it was typed: OpenView's own typing counts until then


class TypingWatch:
    def __init__(self):
        self._events: list[float] = []
        self._busy = 0
        self._until = 0.0
        self._lock = threading.Lock()
        self.ok = False

    def start(self) -> "TypingWatch":
        """The listening happens in a small helper process with its own accessibility connection. libatspi has one
        D-Bus connection per process; a second thread dispatching it while the agent reads windows makes both read
        the same messages, and the program crashes (seen on the real desktop with a busy page in Chrome)."""
        import subprocess
        import sys
        try:
            self._p = subprocess.Popen([sys.executable, "-m", "tandem.typing_watch"], stdout=subprocess.PIPE,
                                       stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True, bufsize=1)
        except OSError:
            return self
        line = self._p.stdout.readline()               # "ready" or nothing (no accessibility here)
        if line.strip() != "ready":
            self._p.kill()
            return self
        self.ok = True

        def read():
            for line in self._p.stdout:
                if line.strip() == "typed":
                    self._seen(time.time())
            self.ok = False
        threading.Thread(target=read, daemon=True, name="typing-watch").start()
        return self

    def stop(self):
        self.ok = False
        p = getattr(self, "_p", None)
        if p is not None and p.poll() is None:
            p.terminate()
            try:
                p.wait(2)
            except Exception:  # noqa: BLE001
                p.kill()

    def _seen(self, now: float):
        if self._busy or now < self._until:
            return                                   # OpenView's own typing or writing
        with self._lock:
            self._events.append(now)
            del self._events[:-100]

    def hands_busy(self, on: bool):
        """OpenView acts (types, writes into a field): what appears now is its own."""
        with self._lock:
            self._busy += 1 if on else -1
            self._busy = max(self._busy, 0)
            if not on:
                self._until = time.time() + SLACK

    def typed_since(self, t0: float, min_events: int = 2) -> bool:
        with self._lock:
            return sum(1 for t in self._events if t >= t0) >= min_events


def _child():
    """The helper process: one line "typed" per text that appeared in a focused, editable field (no text sent)."""
    import os
    import sys
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi, GLib
    except (ImportError, ValueError):
        return
    parent = os.getppid()

    def on(ev):
        try:
            src = ev.source
            states = src.get_state_set()
            if not (states.contains(Atspi.StateType.FOCUSED) and states.contains(Atspi.StateType.EDITABLE)):
                return                               # a page loading, a log growing: not typing
            if src.get_role() == Atspi.Role.TERMINAL:
                return
        except Exception:  # noqa: BLE001  the field went away meanwhile
            return
        try:
            print("typed", flush=True)
        except (BrokenPipeError, OSError):
            loop.quit()

    try:
        listener = Atspi.EventListener.new(on)
        listener.register("object:text-changed:insert")
    except Exception:  # noqa: BLE001
        return
    loop = GLib.MainLoop()

    def orphan():
        if os.getppid() != parent:                   # OpenView ended without telling us
            loop.quit()
            return False
        return True
    GLib.timeout_add_seconds(2, orphan)
    print("ready", flush=True)
    try:
        loop.run()
    finally:
        try:
            listener.deregister("object:text-changed:insert")
        except Exception:  # noqa: BLE001
            pass
        sys.stdout.close()


if __name__ == "__main__":
    _child()
