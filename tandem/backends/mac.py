"""Desktop backend for macOS 14 and later: the same jobs as backends/wayland.py.

Eyes: ScreenCaptureKit for pictures (OpenView's own panel is left out by the system itself), the window list, and the Accessibility interface
for what is inside the front window. Hands: Quartz events. An event tap tells the user's own hand from OpenView's.
Everything counts in points; pictures are taken at one pixel a point, so a place in a picture is a place on the screen."""
from __future__ import annotations

import collections
import os
import threading
import time
from urllib.parse import unquote, urlsplit

import AppKit as AK
import numpy as np
import objc
import Quartz as Q
import ScreenCaptureKit as SC
from PIL import Image

try:
    import CoreMedia as CM
except ImportError as e:         # pyobjc 13.0 and 13.1 cannot load it: then the screen is asked for its pictures one by one
    CM, NO_STREAM = None, str(e)

from .. import a11y
from .. import mac_typing
from ..mac_lazy import guard
from ..mac_keys import CODES, FLAGS, FN, FN_KEYS, MEDIA, code_of, on_mac
from .base import LONGEST
from .polled import Polled
from .sent import Sent, SentFilm

guard()

BUTTONS = {"left": (Q.kCGMouseButtonLeft, Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseUp, Q.kCGEventLeftMouseDragged),
           "right": (Q.kCGMouseButtonRight, Q.kCGEventRightMouseDown, Q.kCGEventRightMouseUp, Q.kCGEventRightMouseDragged),
           "middle": (Q.kCGMouseButtonCenter, Q.kCGEventOtherMouseDown, Q.kCGEventOtherMouseUp, Q.kCGEventOtherMouseDragged)}
MINE = 0x4F70656E        # written into every event that OpenView makes
from ..safety import SYSTEM_ASKS  # noqa: E402

NOT_PROGRAMS = {"window server", "dock", "control center", "controlcenter", "notification center", "notificationcenter", "spotlight", "wallpaper", "systemuiserver",
                "screencaptureui", "textinputmenuagent"}


def missing() -> list[str]:
    """What the user still has to allow, by the names in System Settings > Privacy & Security."""
    return [n for n, ok in (("Accessibility", a11y.AX.AXIsProcessTrusted()), ("Screen & System Audio Recording", Q.CGPreflightScreenCaptureAccess())) if not ok]


def ask_for(name: str):
    """Shows the system's own question; the user then has to switch OpenView on in System Settings."""
    if name == "Accessibility":
        a11y.AX.AXIsProcessTrustedWithOptions({a11y.AX.kAXTrustedCheckOptionPrompt: True})
    else:
        Q.CGRequestScreenCaptureAccess()


def by_hand(e) -> bool:
    """From a real mouse or keyboard. What another program sends carries the number of that program; on Windows such moves do not count either."""
    return Q.CGEventGetIntegerValueField(e, Q.kCGEventSourceUnixProcessID) == 0


def _wait(call, seconds: float = 10.0):
    """The answer of a function that calls back: (what, error)."""
    got, done = [], threading.Event()

    def back(what, err):
        got[:] = [what, err]
        done.set()
    call(back)
    if not done.wait(seconds):
        raise OSError("the screen did not answer")
    if got[0] is None:
        raise OSError(str(got[1]))
    return got[0]


CLOSED = collections.deque(maxlen=8)      # the last streams that were ended


class Flow(AK.NSObject, protocols=[objc.protocolNamed("SCStreamOutput"), objc.protocolNamed("SCStreamDelegate")]):
    """The pictures that macOS sends by itself, each with the time at which the screen showed it. One picture at a time takes now 20 and
    now 90 ms, which is too uneven to tell how fast something moves. Still screens send nothing."""

    @objc.python_method
    def begin(self, b, what):
        if CM is None:
            raise OSError(NO_STREAM)
        self.b, self.newest, self.dead, self.what = b, None, "", what
        (W, H), conf = b.screen_size(), SC.SCStreamConfiguration.alloc().init()
        conf.setWidth_(W)
        conf.setHeight_(H)
        conf.setShowsCursor_(False)
        conf.setPixelFormat_(Q.kCVPixelFormatType_32BGRA)
        conf.setMinimumFrameInterval_(CM.CMTimeMake(1, 60))
        conf.setQueueDepth_(5)
        self.sender = SC.SCStream.alloc().initWithFilter_configuration_delegate_(what, conf, self)
        good, why = self.sender.addStreamOutput_type_sampleHandlerQueue_error_(self, SC.SCStreamOutputTypeScreen, None, None)
        if not good:
            self.dead = str(why)
            return
        self.sender.startCaptureWithCompletionHandler_(self.began)

    @objc.python_method
    def began(self, e):
        """macOS calls this and wants nothing back: anything else than None ends the whole program."""
        if e is not None:
            self.ended(str(e))

    @objc.python_method
    def ended(self, why):
        self.dead = why

    @objc.python_method
    def show(self, what):
        """Another window of OpenView is there now, or one is gone."""
        self.what = what
        self.sender.updateContentFilter_completionHandler_(what, lambda e: None)

    @objc.python_method
    def close(self):
        self.dead, self.newest = "closed", None
        CLOSED.append(self)              # macOS may still be handing over a picture: what it hands it to must not be gone by then
        self.sender.stopCaptureWithCompletionHandler_(lambda e: None)

    def stream_didStopWithError_(self, stream, e):
        self.ended(str(e))

    def stream_didOutputSampleBuffer_ofType_(self, stream, sample, kind):
        if self.dead:
            return
        try:
            img = CM.CMSampleBufferGetImageBuffer(sample)
            if img is None:              # nothing has changed
                self.b._came(None)
                return
            now, ts = time.monotonic(), CM.CMTimeGetSeconds(CM.CMSampleBufferGetPresentationTimeStamp(sample))       # the same clock
            from ..aim import Still
            self.newest = Still(rows(img), ts=ts if now - 0.5 < ts <= now else now)
            self.b._came(self.newest)
        except Exception as e:  # noqa: BLE001  then the screen is asked for its pictures one by one
            self.ended(repr(e))


def rows(img) -> np.ndarray:
    """The picture of a stream as RGB rows."""
    Q.CVPixelBufferLockBaseAddress(img, Q.kCVPixelBufferLock_ReadOnly)
    try:
        w, h, row = Q.CVPixelBufferGetWidth(img), Q.CVPixelBufferGetHeight(img), Q.CVPixelBufferGetBytesPerRow(img)
        return np.frombuffer(Q.CVPixelBufferGetBaseAddress(img).as_buffer(row * h), np.uint8).copy().reshape(h, row)[:, :w * 4].reshape(h, w, 4)[:, :, 2::-1]
    finally:
        Q.CVPixelBufferUnlockBaseAddress(img, Q.kCVPixelBufferLock_ReadOnly)


class MacDesktop(Sent, Polled):
    name = "desktop"
    ECHOES = 0.008, 0.16
    flow = None              # the stream, while the model thinks and in the moment of a click
    flow_error = ""          # why there was none
    overlay_hidden = True
    _busy = staticmethod(time.thread_time)       # the system makes the picture, OpenView only waits for it

    def __init__(self, frame_width: int = 1280, stop_shortcut: str | None = None, on_stop=None):
        super().__init__()
        self.on_stop = on_stop or (lambda: None)
        self.frame_width = frame_width
        self.stop_shortcut, self.stop_key = stop_shortcut, ""
        self.own_pids: set[int] = {os.getpid()}
        self._moved: list[tuple[float, float, float]] = []       # the user's own mouse
        self._typed: list[float] = []                            # when the user pressed a key; never which one
        self._source = Q.CGEventSourceCreate(Q.kCGEventSourceStateHIDSystemState)
        self._takers, self._takers_lock = [], threading.Lock()
        self._loop, self._last, self._shown, self._filter, self._down = None, None, None, (0.0, None, None), None

    def start(self, restore=True, remember=True):
        if (need := missing()):
            for n in need:
                ask_for(n)
            raise RuntimeError(f"macOS does not allow this yet. Open System Settings > Privacy & Security, switch OpenView (or your terminal) on under {' and '.join(need)}, then start OpenView again.")
        W, H = self.screen_size()
        self.frame_size = (min(self.frame_width, W), round(H * min(self.frame_width, W) / W))
        ready = threading.Event()
        threading.Thread(target=self._listen, args=(ready,), daemon=True, name="mac-input").start()
        ready.wait(3)
        return self

    def stop(self):
        self.remember(False)
        if self._loop is not None:
            Q.CFRunLoopStop(self._loop)
            self._loop = None

    def _listen(self, ready):
        """Own thread with a loop: the user's mouse, that a key was pressed, and the stop key arrive here."""
        want = on_mac(self.stop_shortcut.replace("Meta", "Cmd")) if self.stop_shortcut else []
        flags, code = sum(FLAGS[k] for k in want if k in FLAGS), CODES.get(want[-1]) if want else None
        every = sum(FLAGS.values())
        port = [None]

        def seen(proxy, kind, e, _):
            if kind in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
                Q.CGEventTapEnable(port[0], True)
            elif Q.CGEventGetIntegerValueField(e, Q.kCGEventSourceUserData) != MINE:
                if kind == Q.kCGEventKeyDown:
                    if code is not None and Q.CGEventGetIntegerValueField(e, Q.kCGKeyboardEventKeycode) == code and Q.CGEventGetFlags(e) & every == flags:
                        threading.Thread(target=self.on_stop, daemon=True).start()
                    elif by_hand(e):
                        self._typed = [*self._typed[-50:], time.time()]
                elif by_hand(e):
                    p = Q.CGEventGetLocation(e)
                    self._moved = [*self._moved[-200:], (time.time(), p.x, p.y)]
            return e
        mask = sum(Q.CGEventMaskBit(k) for k in (Q.kCGEventKeyDown, Q.kCGEventMouseMoved, Q.kCGEventLeftMouseDragged))
        self._seen_by = seen
        port[0] = Q.CGEventTapCreate(Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap, Q.kCGEventTapOptionListenOnly, mask, seen, None)
        if port[0] is None:
            ready.set()
            return
        if want:
            self.stop_key = self.stop_shortcut.replace("Meta", "Cmd")
        self._loop = Q.CFRunLoopGetCurrent()
        Q.CFRunLoopAddSource(self._loop, Q.CFMachPortCreateRunLoopSource(None, port[0], 0), Q.kCFRunLoopCommonModes)
        ready.set()
        Q.CFRunLoopRun()

    # ---------- eyes ----------
    def screen_size(self):
        b = Q.CGDisplayBounds(Q.CGMainDisplayID())
        return int(b.size.width), int(b.size.height)

    def _what(self):
        """The main screen without OpenView's own windows. Asking what is on the screen takes time, so it is done again only when that may have changed."""
        t, f, key = self._filter
        now = (frozenset(self.own_pids), Q.CGMainDisplayID(), tuple(w["kCGWindowNumber"] for w in self._listed() if w["kCGWindowOwnerPID"] in self.own_pids))
        if f is None or key != now or time.monotonic() - t > 30:
            c = _wait(lambda back: SC.SCShareableContent.getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_(False, True, back))
            screen = next((d for d in c.displays() if d.displayID() == Q.CGMainDisplayID()), None)
            if screen is None:
                raise OSError("no screen")
            own = [w for w in c.windows() if w.owningApplication() is not None and w.owningApplication().processID() in self.own_pids]
            f = SC.SCContentFilter.alloc().initWithDisplay_excludingWindows_(screen, own)
            self._filter = time.monotonic(), f, now
        return f

    def _live(self) -> bool:
        f = self.flow
        if f is not None and f.dead:
            self.flow_error, self.flow = f.dead, None
        return self.flow is not None and self.flow.newest is not None

    def _came(self, still):
        """A new picture (None: nothing has changed)."""
        m = self.memory
        if m is not None and time.monotonic() - m.begin > LONGEST:
            return self.remember(False)
        if still is not None:
            if m is not None:
                from ..lead import shrink
                m.add(still.ts, lambda: shrink(still.pixels))
            for take in tuple(self._takers):
                take(still)

    def _watch(self, take, on: bool = True):
        with self._takers_lock:
            self._takers = [t for t in self._takers if t != take] + ([take] if on else [])

    @staticmethod
    def _still(sample):
        return sample

    def remember(self, on: bool = True):
        self._live()
        if on and self.flow is None and self.flow_error in ("", "closed"):
            try:
                self.flow = Flow.alloc().init()
                self.flow.begin(self, self._what())
            except Exception as e:  # noqa: BLE001
                self.flow, self.flow_error = None, repr(e)
        if on and self.flow is None:
            return super().remember(True)            # one by one
        from ..lead import Memory
        self.memory = Memory() if on else None
        if not on and self.flow is not None:
            self.flow.close()
            self.flow = None

    def newest(self):
        return self.flow.newest if self._live() else None

    def look(self):
        if self._live():
            f, what = self.flow, self._what()
            if what is f.what and (p := f.newest) is not None:
                return p.ts, p.pixels
            f.show(what)
            f.newest = None                          # the one it has shows OpenView's own window
        return super().look()

    def film(self):
        return SentFilm(self) if self._live() else super().film()

    def _echo(self, x, y, way=None, since=None):
        return Sent._echo(self, x, y, way) if self._live() else Polled._echo(self, x, y, way, since)

    def snap(self, box=None):
        W, H = self.screen_size()
        x, y, w, h = box or (0, 0, W, H)
        conf = SC.SCStreamConfiguration.alloc().init()
        conf.setWidth_(int(w))
        conf.setHeight_(int(h))
        conf.setShowsCursor_(False)
        if box:
            conf.setSourceRect_(Q.CGRectMake(x, y, w, h))
        img = _wait(lambda back: SC.SCScreenshotManager.captureImageWithFilter_configuration_completionHandler_(self._what(), conf, back))
        return pixels(img)

    def frame(self):
        try:
            self._full = self.look()
            p = self._full[1]
            if p.shape[1::-1] != self.frame_size:
                p = np.asarray(Image.fromarray(p).resize(self.frame_size, Image.BILINEAR, reducing_gap=2.0))
            self._last = p
        except OSError:          # locked, or the user took the permission back
            if self._last is None:
                self._last = np.zeros((self.frame_size[1], self.frame_size[0], 3), np.uint8)
            self._full = None
        return self._last, time.time()

    @staticmethod
    def _listed() -> list:
        """Everything on the screen, front to back."""
        return list(Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements, Q.kCGNullWindowID) or [])

    @staticmethod
    def _box(w) -> tuple:
        b = w["kCGWindowBounds"]
        return int(b["X"]), int(b["Y"]), int(b["Width"]), int(b["Height"])

    def _describe(self, w, front: int) -> dict:
        pid, name = int(w["kCGWindowOwnerPID"]), "macOS asks" if self._asks(w) else str(w.get("kCGWindowOwnerName") or "")
        return {"id": int(w["kCGWindowNumber"]), "title": str(w.get("kCGWindowName") or "") or name, "app": name.lower(), "cls": bundle_of(pid) or name.lower(), "pid": pid,
                "box": self._box(w), "active": int(w["kCGWindowNumber"]) == front}

    def _is_window(self, w) -> bool:
        x, y, width, height = self._box(w)
        if self._asks(w):
            return width > 60 and height > 40 and not self._only_waits(w)
        return w.get("kCGWindowLayer") == 0 and w["kCGWindowOwnerPID"] not in self.own_pids and width > 60 and height > 40 and w.get("kCGWindowAlpha", 1) > 0.05 \
            and str(w.get("kCGWindowOwnerName") or "").lower() not in NOT_PROGRAMS

    @staticmethod
    def _asks(w) -> bool:
        """A question of macOS itself ("Allow ... to find devices on local networks?"). It lies over all programs, whichever has the keys."""
        return bundle_of(int(w["kCGWindowOwnerPID"])) in SYSTEM_ASKS or str(w.get("kCGWindowOwnerName") or "").lower() in SYSTEM_ASKS

    def _only_waits(self, w) -> bool:
        """"Verifying ...": macOS looks through a downloaded program before it opens it. A bar that fills is no question."""
        name = str(w.get("kCGWindowName") or "")
        win = self._ax({"pid": int(w["kCGWindowOwnerPID"]), "box": self._box(w), "title": name})
        todo = [win] if win is not None else []
        for _ in range(40):
            if not todo:
                return False
            el = todo.pop(0)
            if a11y.get(el, "AXRole") == "AXProgressIndicator":
                return True
            todo += a11y.get(el, "AXChildren") or []
        return False

    def menu_open(self) -> bool:
        """Is a menu or the list of a drop-down open? They lie in a layer of their own."""
        return any(w.get("kCGWindowLayer") == Q.CGWindowLevelForKey(Q.kCGPopUpMenuWindowLevelKey) and w["kCGWindowOwnerPID"] not in self.own_pids for w in self._listed())

    def windows(self):
        """Back to front, like a pile."""
        ws = [w for w in self._listed() if self._is_window(w)]
        front = self._front(ws)
        return [self._describe(w, front) for w in reversed(ws)]

    def _front(self, ws) -> int:
        """The window in front of the program that gets the keys. A program can be in front without a window: then none is."""
        if not ws:
            return 0
        if (asks := next((w for w in ws if self._asks(w)), None)) is not None:
            return int(asks["kCGWindowNumber"])
        pid = a11y.front_pid()
        if not pid or pid in self.own_pids:
            return int(ws[0]["kCGWindowNumber"])
        main = a11y.get(a11y.program(pid), "AXFocusedWindow")
        box = a11y.box_of(main) if main is not None else None
        mine = [w for w in ws if w["kCGWindowOwnerPID"] == pid]
        hit = next((w for w in mine if box and all(abs(a - b) <= 2 for a, b in zip(self._box(w), box))), mine[0] if mine else None)
        return int(hit["kCGWindowNumber"]) if hit is not None else 0

    def active_window(self) -> dict | None:
        a = next((w for w in self.windows() if w["active"]), None)
        if a is not None:
            url = a11y.get(self._ax(a), "AXDocument")            # the file or folder that the window shows
            a["doc"] = unquote(urlsplit(str(url)).path).rstrip("/") if str(url or "").startswith("file:") else ""
        return a

    def _ax(self, w: dict):
        """The window of the list as the Accessibility interface knows it: same program, same place, and the same title if two lie on each other."""
        near = [a for a in a11y.windows_of(w["pid"]) if (b := a11y.box_of(a)) and all(abs(p - q) <= 2 for p, q in zip(b, w["box"]))]
        return next((a for a in near if str(a11y.get(a, "AXTitle") or "") == w["title"]), near[0] if near else None)

    def locked(self) -> bool:
        d = Q.CGSessionCopyCurrentDictionary()
        return d is None or bool(d.get("CGSSessionScreenIsLocked")) or not d.get("kCGSSessionOnConsoleKey", True)

    def scope_pids(self):
        a = self.active_window()
        return {a["pid"]} if a else set()

    def add_overlay(self, pid: int, in_pictures: bool = False):
        self.own_pids.add(pid)

    def overlay_boxes(self) -> list[tuple]:
        """Screen boxes of OpenView's own panel: never clicked by the agent."""
        W, H = self.screen_size()
        me = self.own_pids - {os.getpid()}
        return [b for w in self._listed() if w["kCGWindowOwnerPID"] in me and (b := self._box(w))[2] > 1 and b[3] > 1 and b[2] * b[3] < W * H / 2]

    def _belongs(self, a: dict) -> list[tuple]:
        """Open menus and dialogs that lie over the front window and are its program's own: (box)."""
        out = []
        for w in self._listed():
            if int(w["kCGWindowNumber"]) == a["id"]:
                break
            if w["kCGWindowOwnerPID"] == a["pid"] and w.get("kCGWindowAlpha", 1) > 0.05 and 0 <= w.get("kCGWindowLayer", 0) < 1000 and (b := self._box(w))[2] > 1 and b[3] > 1:
                out.append(b)
        return out

    def focus_boxes(self) -> list[tuple]:
        """The front window with its dialogs and menus, and the menu bar's names of its program: the only part of the screen the model sees."""
        a = self.active_window()
        return [tuple(a["box"]), *self._belongs(a)] if a else []

    def snapshot(self, max_elems: int = 400):
        a = self.active_window()
        if a is None:
            return []
        win = self._ax(a)
        tops = []
        for s in (a11y.get(win, "AXChildren") or []) if win is not None else []:
            if a11y.get(s, "AXRole") == "AXSheet":           # a dialog that hangs on the window
                tops.append(s)
        menu = a11y._find_menu(a["pid"]) or self._open_bar_menu(a["pid"])
        if menu is not None:
            tops.insert(0, menu)
        base = {"title": a["title"], "app": a["app"], "pid": a["pid"]}
        dialog = win is not None and a11y.get(win, "AXSubrole") in ("AXDialog", "AXSystemDialog")
        return a11y.snapshot([{**base, "ax": t, "layer": 0} for t in tops] + [{**base, "ax": win, "layer": 0 if dialog else 1}, {**base, "ax": self._bar(a["pid"]), "layer": 1}],
                             screen=self.screen_size(), max_elems=max_elems)

    @staticmethod
    def _bar(pid: int):
        return a11y.get(a11y.program(pid), "AXMenuBar")

    def _open_bar_menu(self, pid: int):
        for item in a11y.get(self._bar(pid), "AXChildren") or []:
            if a11y.get(item, "AXSelected"):
                return next(iter(a11y.get(item, "AXChildren") or []), None)
        return None

    def wake(self) -> bool:
        a = self.active_window()
        return a is not None and a11y.wake(a["pid"], lambda: len([e for e in self.snapshot(60) if e.page]) > 1)

    def focus_window(self, title: str, wid=None) -> bool:
        """wid: exactly this window, when several have the same title."""
        ws, t = self.windows(), title.lower().strip()
        hit = next((w for w in ws if w["id"] == wid), None) if wid is not None else \
            next((w for w in reversed(ws) if t and t in w["title"].lower()), None) or next((w for w in reversed(ws) if t and t in w["app"]), None)
        if hit is None:
            return False
        ax, app = self._ax(hit), a11y.program(hit["pid"])
        t0 = time.time()
        while time.time() - t0 < 1.5:
            if ax is not None:
                a11y.put(ax, "AXMain", True)
                a11y.act(ax, "AXRaise")
            a11y.put(app, "AXFrontmost", True)
            time.sleep(0.08)
            a = self.active_window()
            if a is not None and (a["id"] == hit["id"] or ax is None and a["pid"] == hit["pid"]):
                return True
        return False

    def _by_id(self, wid):
        w = next((w for w in self.windows() if w["id"] == wid), None) if wid is not None else self.active_window()
        return self._ax(w) if w is not None else None

    def close_window(self, wid) -> None:
        """Ask a window to close, as its red button does. The program may ask about unsaved work first."""
        b = a11y.get(self._by_id(wid), "AXCloseButton")
        if b is not None:
            a11y.act(b, "AXPress")

    def window_op(self, op: str, wid=None):
        if op == "close":
            return self.close_window(wid)
        if op == "desktop":
            return self._press(["f11"])               # Show Desktop, if the user has not changed it
        ax = self._by_id(wid)
        if ax is None:
            raise ValueError("there is no such window")
        if op == "minimize":
            a11y.put(ax, "AXMinimized", True)
        elif op == "fullscreen":
            a11y.put(ax, "AXFullScreen", not a11y.get(ax, "AXFullScreen"))
        elif op == "restore":
            a11y.put(ax, "AXFullScreen", False)
            a11y.put(ax, "AXMinimized", False)
        else:                                         # all the room between the menu bar and the Dock; the green button would open a space of its own
            f, H = AK.NSScreen.screens()[0].visibleFrame(), self.screen_size()[1]
            a11y.put(ax, "AXPosition", a11y.AX.AXValueCreate(a11y.AX.kAXValueCGPointType, (f.origin.x, H - f.origin.y - f.size.height)))
            a11y.put(ax, "AXSize", a11y.AX.AXValueCreate(a11y.AX.kAXValueCGSizeType, (f.size.width, f.size.height)))

    def cursor(self):
        p = Q.CGEventGetLocation(Q.CGEventCreate(None))
        return p.x, p.y

    def clipboard(self) -> str | None:
        return AK.NSPasteboard.generalPasteboard().stringForType_(AK.NSPasteboardTypeString)

    def user_moved_since(self, t0: float, min_px: float = 40.0, min_events: int = 3) -> bool:
        """True if a person moved the mouse or pressed a key after t0. OpenView marks its own events."""
        if any(t >= t0 for t in self._typed):
            return True
        ev = [(x, y) for t, x, y in self._moved if t >= t0]
        return len(ev) >= min_events and sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(ev, ev[1:])) >= min_px

    # ---------- hands ----------
    @staticmethod
    def _post(e):
        Q.CGEventSetIntegerValueField(e, Q.kCGEventSourceUserData, MINE)
        Q.CGEventPost(Q.kCGHIDEventTap, e)

    def _to(self, x, y, dx=0, dy=0):
        b = BUTTONS[self._down] if self._down else None
        e = Q.CGEventCreateMouseEvent(self._source, b[3] if b else Q.kCGEventMouseMoved, (x, y), b[0] if b else Q.kCGMouseButtonLeft)
        if dx or dy:
            Q.CGEventSetIntegerValueField(e, Q.kCGMouseEventDeltaX, int(dx))
            Q.CGEventSetIntegerValueField(e, Q.kCGMouseEventDeltaY, int(dy))
        self._post(e)

    def move(self, x, y, steps: int = 1, duration: float = 0.0):
        x0, y0 = self.cursor()
        steps, duration = self.glide_for(steps, duration)
        for i in range(1, steps + 1):
            self._to(x0 + (x - x0) * i / steps, y0 + (y - y0) * i / steps)
            if duration and steps > 1:
                time.sleep(duration / steps)

    def button(self, button="left", down=True, n: int = 1, flags: int = 0, at=None):
        b = BUTTONS[button]
        e = Q.CGEventCreateMouseEvent(self._source, b[1 if down else 2], at or self.cursor(), b[0])
        Q.CGEventSetIntegerValueField(e, Q.kCGMouseEventClickState, n)       # without it a second click is only a second click
        Q.CGEventSetFlags(e, flags)
        self._down = button if down else None
        self._post(e)

    def click(self, x, y, button="left", count=1, steps=1, duration=0.0, add=False):
        by, t0, live = self.hurry, time.monotonic(), self._live()
        if live or not by:
            self._echo(x, y, self.way if by else None)
        at = self._go(x, y, steps, duration)
        for n in range(1, count + 1):
            self.button(button, True, n, FLAGS["cmd"] if add else 0, at)
            self.button(button, False, n, FLAGS["cmd"] if add else 0, at)
            if count > 1:
                time.sleep(0.04)
        if by and not live:
            self._echo(x, y, self.way, t0)

    def scroll(self, x, y, dy: int):
        self.move(x, y)
        time.sleep(0.02)
        for _ in range(abs(int(dy))):                 # by lines, as a wheel does: three to a notch
            self._post(Q.CGEventCreateScrollWheelEvent(self._source, Q.kCGScrollEventUnitLine, 1, -3 if dy > 0 else 3))
            time.sleep(0.01)

    def _press(self, keys: list[str], down: bool | None = None):
        """down: only that half of it (a key that is held)."""
        if keys[-1] in MEDIA:
            return self._media(keys[-1])
        code, shift = code_of(keys[-1])
        mods = [k for k in keys[:-1] if k in FLAGS] + (["shift"] if shift and "shift" not in keys else [])
        flags = sum(FLAGS[m] for m in mods) | (FN if keys[-1] in FN_KEYS else 0)
        for half in (True, False) if down is None else (down,):
            for m in mods if half else ():
                self._key(CODES[m], True, sum(FLAGS[k] for k in mods[:mods.index(m) + 1]))
            self._key(code, half, flags)
            for i, m in enumerate(reversed(mods)) if not half else ():
                self._key(CODES[m], False, sum(FLAGS[k] for k in mods[:len(mods) - i - 1]))

    def _key(self, code: int, down: bool, flags: int = 0):
        e = Q.CGEventCreateKeyboardEvent(self._source, code, down)
        Q.CGEventSetFlags(e, flags)
        self._post(e)

    def _media(self, key: str):
        for down in (True, False):
            e = AK.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                AK.NSEventTypeSystemDefined, (0, 0), 0xA00 if down else 0xB00, 0, 0, None, 8, MEDIA[key] << 16 | (0xA if down else 0xB) << 8, -1)
            self._post(e.CGEvent())

    def _keys(self, combo: str) -> list[str]:
        a = self.active_window() or {}
        el = a11y.get(a11y.program(a["pid"]), "AXFocusedUIElement") if a else None
        return on_mac(combo, a.get("app", ""), a11y.get(el, "AXRole") in ("AXTextField", "AXTextArea", "AXComboBox"))

    def key(self, combo: str):
        """combo like 'ctrl+s', 'Return', 'shift+Delete'. ctrl means the Command key, except in a terminal (mac_keys.py)."""
        self._press(self._keys(combo))

    def key_hold(self, combo: str, seconds: float, stop=None):
        """Hold keys down for some seconds (walk in a game); stop() True lets go early."""
        keys = self._keys(combo)
        self._press(keys, True)
        try:
            end = time.time() + seconds
            while time.time() < end and not (stop is not None and stop()):
                time.sleep(min(0.05, max(0.0, end - time.time())))
        finally:
            self._press(keys, False)

    def move_by(self, dx: float, dy: float, steps: int = 12, duration: float = 0.25):
        """Relative mouse moves: a game that captured the mouse turns its view."""
        x, y = self.cursor()
        px = py = 0
        for i in range(1, steps + 1):
            nx, ny = int(dx * i / steps), int(dy * i / steps)
            self._to(x + nx, y + ny, nx - px, ny - py)
            px, py = nx, ny
            time.sleep(duration / steps)

    def type_text(self, text: str, delay: float = 0.004, hold=None) -> int:
        """hold() is asked before every character; True ends the typing. Returns how many were typed.
        Characters go as characters, not as keys, so the keyboard layout and Caps Lock do not matter."""
        return mac_typing.put(text, self._field, self._one, lambda: self._press(["cmd", "a"]), lambda: self._press(["backspace"]), hold, delay)

    def _one(self, ch: str):
        if ch in "\n\t":
            return self._press(["return" if ch == "\n" else "tab"])
        for down in (True, False):
            e = Q.CGEventCreateKeyboardEvent(self._source, 0, down)
            Q.CGEventSetFlags(e, 0)
            Q.CGEventKeyboardSetUnicodeString(e, len(ch.encode("utf-16-le", "surrogatepass")) // 2, ch)
            self._post(e)

    @staticmethod
    def _field() -> mac_typing.Field | None:
        return a11y.line_field()

    def drag(self, x1, y1, x2, y2, add=False):
        self.move(x1, y1)
        self.button("left", True, flags=FLAGS["cmd"] if add else 0)
        time.sleep(0.08)
        self.move(x2, y2, steps=12, duration=0.25)
        time.sleep(0.05)
        self.button("left", False, flags=FLAGS["cmd"] if add else 0)


def pixels(img) -> np.ndarray:
    """A picture of the system as RGB rows."""
    w, h, row = Q.CGImageGetWidth(img), Q.CGImageGetHeight(img), Q.CGImageGetBytesPerRow(img)
    data = Q.CGDataProviderCopyData(Q.CGImageGetDataProvider(img))
    return np.frombuffer(data, np.uint8).reshape(h, row)[:, :w * 4].reshape(h, w, 4)[:, :, 2::-1].copy()        # they come as blue, green, red


_bundles: dict[int, str] = {}


def bundle_of(pid: int) -> str:
    """com.apple.finder"""
    if pid not in _bundles:
        a = AK.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        _bundles[pid] = str(a.bundleIdentifier() or "").lower() if a is not None else ""
    return _bundles[pid]
