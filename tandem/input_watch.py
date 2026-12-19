"""Notice that the person uses the keyboard, in any program, including keys that write nothing (arrows, game keys).

The Wayland compositor tells a program when input starts after a pause and when it has stopped for a moment
(protocol ext-idle-notify-v1, version 2): any key, button or movement, never which key or where. OpenView marks
the moments it presses keys itself (hands_busy); input outside those, with no foreign mouse movement in it, is the
person's keyboard. Mouse movement keeps its own, finer check in the backend.

The protocol needs a small native helper (native/idle_watch.c). It is built once with gcc and wayland-scanner into
the data folder; without them this watch is simply off and the text-field watch (typing_watch) remains."""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

NATIVE = Path(__file__).with_name("native")
TIMEOUT_MS = 300      # input stopped this long: the period ends
SLACK = 0.8           # our own key presses may be reported a little late


def helper_path() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "tandem" / "bin" / "idle_watch"


def build(log=lambda t: None) -> Path | None:
    """Compile the helper if it is missing or older than its source. None if this computer cannot build it."""
    out = helper_path()
    src = NATIVE / "idle_watch.c"
    xml = NATIVE / "ext-idle-notify-v1.xml"
    if out.exists() and out.stat().st_mtime >= max(src.stat().st_mtime, xml.stat().st_mtime):
        return out
    gcc, scanner = shutil.which("gcc") or shutil.which("cc"), shutil.which("wayland-scanner")
    if not gcc or not scanner:
        log("keyboard watch off: gcc or wayland-scanner is missing")
        return None
    try:
        flags = subprocess.run(["pkg-config", "--cflags", "--libs", "wayland-client"], capture_output=True, text=True, check=True).stdout.split()
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.parent / "build"
        tmp.mkdir(exist_ok=True)
        subprocess.run([scanner, "client-header", str(xml), str(tmp / "ext-idle-notify-v1-client-protocol.h")], check=True)
        subprocess.run([scanner, "private-code", str(xml), str(tmp / "ext-idle-notify-v1-protocol.c")], check=True)
        subprocess.run([gcc, "-O2", f"-I{tmp}", "-o", str(out) + ".new", str(src), str(tmp / "ext-idle-notify-v1-protocol.c"), *flags],
                       check=True, capture_output=True)
        os.replace(str(out) + ".new", out)
        return out
    except (OSError, subprocess.CalledProcessError) as e:
        log(f"keyboard watch off: building its helper failed ({e})")
        return None


class InputWatch:
    def __init__(self):
        self._periods: list[list[float]] = []      # [start, last input or None while it goes on]
        self._busy: list[list[float]] = []         # [start, end or None]: OpenView's own input
        self._depth = 0
        self._lock = threading.Lock()
        self._p = None
        self.ok = False

    def start(self, log=lambda t: None) -> "InputWatch":
        if os.environ.get("TANDEM_NO_INPUT_WATCH") == "1":
            return self
        exe = build(log)
        if exe is None or not os.environ.get("WAYLAND_DISPLAY"):
            return self
        try:
            self._p = subprocess.Popen([str(exe), str(TIMEOUT_MS)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        except OSError:
            return self
        first = self._p.stdout.readline().strip()
        if not first.startswith("ready"):
            log(f"keyboard watch off: {first or 'no answer from its helper'}")
            self.stop()
            return self
        self.ok = True
        threading.Thread(target=self._read, daemon=True, name="input-watch").start()
        return self

    def _read(self):
        for ln in self._p.stdout:
            now = time.time()
            with self._lock:
                if ln.startswith("active"):
                    self._periods.append([now, None])
                    del self._periods[:-200]
                elif ln.startswith("idle") and self._periods and self._periods[-1][1] is None:
                    self._periods[-1][1] = max(self._periods[-1][0], now - TIMEOUT_MS / 1000)
        self.ok = False

    def stop(self):
        if self._p is not None:
            try:
                self._p.terminate()
                self._p.wait(2)
            except (OSError, subprocess.TimeoutExpired):
                pass
        self.ok = False

    def hands_busy(self, on: bool):
        with self._lock:
            if on:
                self._depth += 1
                if self._depth == 1:
                    self._busy.append([time.time(), None])
                    del self._busy[:-200]
            elif self._depth > 0:
                self._depth -= 1
                if self._depth == 0 and self._busy and self._busy[-1][1] is None:
                    self._busy[-1][1] = time.time()

    def own(self):
        """OpenView itself just sent input (called for every key, click and movement it makes)."""
        now = time.time()
        with self._lock:
            if self._busy and self._busy[-1][1] is not None and now - self._busy[-1][1] < 0.5:
                self._busy[-1][1] = now
            elif not (self._busy and self._busy[-1][1] is None):
                self._busy.append([now, now])
                del self._busy[:-200]

    def _ours_until(self, t: float) -> float | None:
        """If t falls in one of OpenView's own input moments (with slack): when that moment ended (now if it goes on)."""
        for b0, b1 in self._busy:
            end = (b1 if b1 is not None else time.time()) + SLACK
            if b0 - 0.05 <= t <= end:
                return end
        return None

    def periods_since(self, t0: float) -> list[tuple[float, float]]:
        """Parts of input periods after t0 that are not covered by OpenView's own input moments: (start, end).
        One period can span many of OpenView's own moments (typing with short gaps), so every moment is
        taken out, not only the one the period began in. A gap of under 0.2 s between moments is not counted,
        unless the period began outside them (then even a short part counts)."""
        now = time.time()
        out = []
        with self._lock:
            cover = sorted((b0 - 0.05, (b1 if b1 is not None else now) + SLACK) for b0, b1 in self._busy)
            for s, e in self._periods:
                e = e if e is not None else now
                if e < t0:
                    continue
                s = max(s, t0)
                cur, first = s, True
                for c0, c1 in cover:
                    if c1 <= cur or c0 >= e:
                        continue
                    if c0 > cur and (first or c0 - cur > 0.2):
                        out.append((cur, c0))
                    cur, first = max(cur, c1), False
                    if cur >= e:
                        break
                if cur < e and (first or e - cur > 0.2):
                    out.append((cur, e))
        return out
