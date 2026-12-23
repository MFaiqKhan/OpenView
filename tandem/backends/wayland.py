"""Desktop backend for a real Wayland session (KDE Plasma first).

Eyes: xdg-desktop-portal ScreenCast -> PipeWire -> GStreamer appsink (a live
video stream, newest frame kept). Hands: xdg-desktop-portal RemoteDesktop
(pointer + keyboard). Window list and cursor movement: a small KWin script that
reports back over D-Bus. One consent dialog the first time; the restore token
is kept so later sessions start without asking.
"""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np
import gi

gi.require_version("Gst", "1.0")
gi.require_version("GstApp", "1.0")
from gi.repository import Gio, GLib, Gst, GstApp  # noqa: E402,F401

from .. import a11y  # noqa: E402
from .base import LONGEST, Backend, Film, Late, keysym_for, normalize_combo, KEYCODES  # noqa: E402
from ..keymap import Layout  # noqa: E402

PORTAL = "org.freedesktop.portal.Desktop"
PPATH = "/org/freedesktop/portal/desktop"
RD = "org.freedesktop.portal.RemoteDesktop"
SC = "org.freedesktop.portal.ScreenCast"
BTN = {"left": 0x110, "right": 0x111, "middle": 0x112}
STATE_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "tandem"
APP_ID = "org.tandem.Tandem"
TOKEN_FILE = STATE_DIR / "portal_restore_token"

KWIN_JS = r"""
function rep(o){ callDBus("%(svc)s","/","org.tandem.Desk","Report", JSON.stringify(o)); }
function g(r){ return [r.x, r.y, r.width, r.height]; }
function wins(){ return workspace.stackingOrder.filter(function(w){ return !w.deleted; }).map(function(w){
  return {id: w.internalId.toString(), c: w.caption, cls: w.resourceClass, pid: w.pid, g: g(w.frameGeometry),
          cl: g(w.clientGeometry), b: g(w.bufferGeometry), act: w===workspace.activeWindow, min: w.minimized,
          norm: w.normalWindow || w.dialog, pop: w.popupWindow, here: w.desktops.length === 0 ||
          w.desktops.indexOf(workspace.currentDesktop) >= 0}; }); }
var last = "";
function sendWins(){ var ws = wins(); var s = JSON.stringify(ws); if (s !== last) { last = s; rep({kind:"windows", ws: ws}); } }
function watch(w){ w.frameGeometryChanged.connect(sendWins); w.captionChanged.connect(sendWins); w.minimizedChanged.connect(sendWins); }
workspace.cursorPosChanged.connect(function(){ rep({kind:"cursor", p:[workspace.cursorPos.x, workspace.cursorPos.y]}); });
workspace.windowAdded.connect(function(w){ watch(w); sendWins(); });
workspace.windowRemoved.connect(sendWins);
workspace.windowActivated.connect(sendWins);
workspace.currentDesktopChanged.connect(sendWins);
workspace.stackingOrder.forEach(watch);
sendWins();
function sendScreens(){ rep({kind:"screens", s: workspace.screens.map(function(s){return [s.name, s.geometry.x,s.geometry.y,s.geometry.width,s.geometry.height];})}); }
sendScreens();
if (workspace.screensChanged) workspace.screensChanged.connect(sendScreens);
if (workspace.virtualScreenGeometryChanged) workspace.virtualScreenGeometryChanged.connect(sendScreens);
%(extra)s
"""
STOP_JS = """registerShortcut("OpenView stop", "OpenView: stop the current task", "%s", function(){ rep({kind:"stop"}); });"""
# keys for the question card and the island, registered with the stop key: (KDE's name, the name shown, what it does)
KEYS = {"yes": ("Meta+Shift+Return", "Meta+Shift+Enter", "answer Do it"),
        "no": ("Meta+Shift+Backspace", "Meta+Shift+Backspace", "answer Cancel"),
        "move": ("Meta+Shift+M", "Meta+Shift+M", "move the island")}
KEY_JS = """registerShortcut("OpenView %(k)s", "OpenView: %(what)s", "%(seq)s", function(){ rep({kind:"key", k:"%(k)s"}); });"""
HIDE_JS = r"""(function(){
  function hide(w){ if (w.pid === %d && w.excludeFromCapture !== undefined) { w.excludeFromCapture = true;
    callDBus("%s","/","org.tandem.Desk","Report", JSON.stringify({kind:"hidden", ok: w.excludeFromCapture === true})); } }
  workspace.stackingOrder.forEach(hide); workspace.windowAdded.connect(hide); })();"""   # KWin 6.6 and later
FOCUS_JS = """(function(){ var t = %s; var ws = workspace.stackingOrder.filter(function(w){ return w.normalWindow || w.dialog; });
  for (var i = ws.length - 1; i >= 0; i--) if (ws[i].internalId.toString() === t) {
    if (ws[i].minimized) ws[i].minimized = false; workspace.activeWindow = ws[i]; break; } })();"""

CAPS_LOCK = 58   # evdev KEY_CAPSLOCK


def caps_lock_on() -> bool:
    """The Caps Lock light of any keyboard (the compositor sets it on all of them)."""
    for f in Path("/sys/class/leds").glob("*::capslock/brightness"):
        try:
            if f.read_text().strip() not in ("", "0"):
                return True
        except OSError:
            pass
    return False


OP_JS = """(function(){ var t = %s, op = %s; if (op === "desktop") { workspace.slotToggleShowDesktop(); return; }
  var ws = workspace.stackingOrder;
  for (var i = 0; i < ws.length; i++) if (ws[i].internalId.toString() === t) { var w = ws[i];
    if (op === "close") w.closeWindow(); else if (op === "minimize") w.minimized = true;
    else if (op === "maximize") { w.fullScreen = false; w.setMaximize(true, true); }
    else if (op === "restore") { if (w.fullScreen) w.fullScreen = false; else w.setMaximize(false, false); }
    else if (op === "fullscreen") w.fullScreen = !w.fullScreen;
    break; } })();"""

XML = """<node><interface name='org.tandem.Desk'><method name='Report'>
<arg type='s' name='j' direction='in'/></method></interface></node>"""


def install_desktop_file() -> Path:
    """The portal accepts an app id only if a .desktop file with that name exists and its
    Exec program can be found."""
    p = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "applications" / f"{APP_ID}.desktop"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("[Desktop Entry]\nType=Application\nName=OpenView\nComment=Voice desktop agent\n"
                     f"Exec={sys.executable} -m tandem.cli\nIcon=preferences-desktop-accessibility\nNoDisplay=true\nTerminal=false\n")
    return p


class PortalError(RuntimeError):
    pass


ECHO = (48, 20)              # so large is the place that is watched after a click, in pixels
ECHOES = 0.04, 0.16          # and it shows within this time, in seconds: what takes longer is the program's work, not the way there and back


class _Film(Film):
    """Every picture the screen share sends, in full size, as it comes."""

    def __enter__(self):
        self.shots, self.came = deque(maxlen=10), threading.Event()
        self.b._watch(self._take)
        return self

    def __exit__(self, *_):
        self.b._watch(self._take, False)
        self.shots.clear()

    def _take(self, s):
        self.shots.append(s)
        self.came.set()

    def next(self, timeout: float):
        if not self.shots:
            self.came.clear()
            if not self.shots and not self.came.wait(timeout):
                return None
        return self.b._still(self.shots.popleft())

    def waiting(self) -> bool:
        return bool(self.shots)

    def alive(self) -> bool:
        try:
            self.b.bus.call_sync("org.kde.KWin", "/", "org.freedesktop.DBus.Peer", "Ping", None, None, Gio.DBusCallFlags.NONE, 250, None)
            return True
        except GLib.Error as e:
            return not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT)      # only a KWin that does not answer in time hangs


class WaylandDesktop(Backend):
    name = "desktop"

    def __init__(self, frame_width: int = 1280, fps: int = 10, cursor_embedded: bool | None = None,
                 stop_shortcut: str | None = None, on_stop=None, record_to: str | None = None):
        self.record_to = record_to      # demo recording: encode the screen to this file from the first frame on
        self.record_t0 = None
        self.stop_shortcut = stop_shortcut
        self.on_stop = on_stop or (lambda: None)
        self.on_key = lambda k: None          # yes / no / move, from the keys in KEYS
        self.keys = {k: v[1] for k, v in KEYS.items()} if stop_shortcut else {}
        self.frame_width = frame_width
        self.fps = fps
        # A pointer in the picture hides what is under it, from the reader of words and from the check before a click. So the
        # pictures come without it, and the model gets one drawn (pointer). A demo video shows the real one.
        self.cursor_embedded = bool(record_to) if cursor_embedded is None else cursor_embedded
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        # own main context: the accessibility library uses the default one and is not thread-safe
        self._ctx = GLib.MainContext.new()
        self.session = None
        self.stream = None
        self.stream_size = (0, 0)
        self._at = (0, 0)                     # where on the whole desktop the shared part begins
        self._lost = ""                       # why the picture no longer comes: "stopped" by the user, "broken"
        self._screens_then: list | None = None    # the screens when the share began
        self._remember = True
        self._frame = self._full = None
        self._frame_ts = 0.0
        self._frame_lock = threading.Lock()
        self._takers, self._full_id, self._takers_lock = [], 0, threading.Lock()        # who gets the pictures in full size
        self._memory_lock = threading.Lock()
        self.echoes: dict[str, deque] = {}
        self._pipeline = None
        self._loop = None
        self._windows: list[dict] = []
        self._all_windows: list[dict] = []
        self.own_pids: set[int] = {os.getpid()}  # add the overlay's process id here
        self._screens: list = []
        self._cursor = (0, 0)
        self._cursor_events: list[tuple[float, int, int]] = []
        self.typing = None                    # TypingWatch, from start()
        self.inputs = None                    # InputWatch (any key, any program), from start()
        self._our_moves: list[tuple[float, float, float]] = []
        self._kwin_name = None
        self._kwin_more: list[str] = []
        self._svc = "org.tandem.Desk_" + secrets.token_hex(3)
        self._layout = Layout(self._layout_number)

    def _layout_number(self) -> int:
        """Which of the keyboard layouts in the settings is in use now."""
        try:
            return self.bus.call_sync("org.kde.keyboard", "/Layouts", "org.kde.KeyboardLayouts", "getLayout", None, None,
                                      Gio.DBusCallFlags.NO_AUTO_START, 500, None).unpack()[0]
        except GLib.Error:
            return 0

    # ---------- portal plumbing ----------
    def _subscribe(self, iface, signal, path, flags, cb) -> int:
        """Signals arrive in our own context. Once its loop runs, only the loop's thread can ask for that."""
        def ask(*_):
            self._ctx.push_thread_default()
            box.append(self.bus.signal_subscribe(PORTAL, iface, signal, path, None, flags, cb))
            self._ctx.pop_thread_default()
            asked.set()
            return False
        box, asked = [], threading.Event()
        if self._loop is None:
            ask()
        else:
            src = GLib.idle_source_new()
            src.set_callback(ask)
            src.attach(self._ctx)
            if not asked.wait(5):
                raise PortalError("the desktop connection does not answer")
        return box[0]

    def _request(self, iface, method, args_fmt, args, options, timeout=180.0, asks=""):
        """asks: what to tell the user if the answer does not come at once, because the desktop asks them something."""
        token = "tandem" + secrets.token_hex(4)
        options = dict(options)
        options["handle_token"] = GLib.Variant("s", token)
        sender = self.bus.get_unique_name()[1:].replace(".", "_")
        path = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
        box = {}

        def cb(conn, snd, p, i, sig, params):
            box["r"] = params.unpack()
        sub = self._subscribe("org.freedesktop.portal.Request", "Response", path, Gio.DBusSignalFlags.NO_MATCH_RULE, cb)
        try:
            self.bus.call_sync(PORTAL, PPATH, iface, method,
                               GLib.Variant(args_fmt, tuple(args) + (options,)),
                               None, Gio.DBusCallFlags.NONE, -1, None)
            t0 = time.time()
            while "r" not in box:
                if self._loop is None:
                    self._ctx.iteration(False)
                time.sleep(0.005)
                if asks and time.time() - t0 > 1.5:
                    self.on_ask(asks)
                    asks = ""
                if self.give_up():
                    raise PortalError("closed while starting")
                if time.time() - t0 > timeout:
                    raise PortalError(f"{method}: no answer within {timeout:.0f}s")
        finally:
            self.bus.signal_unsubscribe(sub)
        code, results = box["r"]
        if code != 0:
            raise PortalError(f"{method} refused (code {code}; 1 = cancelled in the dialog)")
        return results

    def _register_app(self) -> bool:
        """Tell the portal who we are, so KDE's dialog says OpenView and can remember the choice.
        Without this the portal takes the identity of whatever started us (a terminal, an editor)."""
        try:
            fresh = not (Path(install_desktop_file()).stat().st_mtime < time.time() - 2)
            if fresh:
                time.sleep(1.5)  # let the portal notice the new file
            self.bus.call_sync(PORTAL, PPATH, "org.freedesktop.host.portal.Registry", "Register",
                               GLib.Variant("(sa{sv})", (APP_ID, {})), None, 0, 5000, None)
            return True
        except GLib.Error as e:
            self.register_error = e.message
            return False

    def start(self, restore=True, remember=True):
        self._prime_gstreamer()
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        self.registered = self._register_app()
        self._remember = remember
        try:
            self._start_kwin()
            self._open_share(restore)
            self._watch_share()
            from ..typing_watch import TypingWatch
            from ..input_watch import InputWatch
            self.inputs = InputWatch().start()
            self.typing = TypingWatch().start()     # after the screen share: set up before it, the share stalled
        except BaseException:                       # the person refused, or closed OpenView: the script and the keys in KWin may not stay behind
            self.stop()
            raise
        return self

    def _open_share(self, restore=True):
        """Ask the desktop for the picture of the screen and for mouse and keyboard."""
        remember = self._remember
        r = self._request(RD, "CreateSession", "(a{sv})", (),
                          {"session_handle_token": GLib.Variant("s", "tandem" + secrets.token_hex(4))})
        self.session = r["session_handle"]
        opts = {"types": GLib.Variant("u", 3), "persist_mode": GLib.Variant("u", 2 if remember else 0)}
        if restore and TOKEN_FILE.exists():
            opts["restore_token"] = GLib.Variant("s", TOKEN_FILE.read_text().strip())
        self._request(RD, "SelectDevices", "(oa{sv})", (self.session,), opts)
        self._request(SC, "SelectSources", "(oa{sv})", (self.session,),
                      {"types": GLib.Variant("u", 1), "multiple": GLib.Variant("b", False),
                       "cursor_mode": GLib.Variant("u", 2 if self.cursor_embedded else 1)})
        r = self._request(RD, "Start", "(osa{sv})", (self.session, ""), {}, timeout=float(os.environ.get("TANDEM_PORTAL_WAIT", "300")),
                          asks="KDE asks which screen to share. Choose your screen and press Approve.")
        if "restore_token" in r:
            TOKEN_FILE.write_text(r["restore_token"])
            os.chmod(TOKEN_FILE, 0o600)
        streams = r.get("streams") or []
        if not streams:
            raise PortalError("no screen was shared")
        node, props = streams[0]
        self.stream = node
        self.stream_size = tuple(props.get("size", (0, 0)))
        at = tuple(props.get("position") or (0, 0))            # KDE shares all monitors as one picture and leaves this out
        if at != self._at:
            self._at = at
            self._take_windows(self._all_windows)
        t0 = time.time()
        while not self._screens and time.time() - t0 < 1.0:
            time.sleep(0.01)
        self._screens_then = self._screens
        fdl_out = self.bus.call_with_unix_fd_list_sync(
            PORTAL, PPATH, SC, "OpenPipeWireRemote",
            GLib.Variant("(oa{sv})", (self.session, {})), None, Gio.DBusCallFlags.NONE, -1, None, None)
        ret, fdlist = fdl_out
        fd = fdlist.get(ret.unpack()[0])
        self._lost = ""
        self._start_video(fd, node)

    def _watch_share(self):
        """The user can end the share at any time (KDE shows a button for it in the panel)."""
        def closed(*_):
            self._lost = "stopped"
        self._closed_sub = self._subscribe("org.freedesktop.portal.Session", "Closed", self.session, Gio.DBusSignalFlags.NONE, closed)

    def share_lost(self) -> str:
        """Without this the last picture would stay for good, and the agent would work on it."""
        if not self._lost and self._pipeline is not None and \
                self._pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS) is not None:
            self._lost = "broken"              # PipeWire was restarted
        if not self._screens_then:
            self._screens_then = self._screens
        other = lambda: self._screens != self._screens_then and self._whole(self._screens) != self._whole(self._screens_then)  # noqa: E731
        t0 = time.time()
        while self._lost == "stopped" and not other() and time.time() - t0 < 0.3:
            time.sleep(0.02)                   # was it the user, or was a monitor switched off? KDE ends the share then too, and tells about the monitor a moment later
        if self._lost != "broken" and other():
            self._lost = "broken"              # another resolution or scale, or one monitor more or less: every place would be off
        return self._lost

    @staticmethod
    def _whole(screens) -> tuple:
        """The box around all monitors: left, top, right, bottom."""
        return (min(s[1] for s in screens), min(s[2] for s in screens), max(s[1] + s[3] for s in screens), max(s[2] + s[4] for s in screens)) if screens else ()

    def monitors(self) -> list[tuple]:
        """The monitors that the shared picture shows, as boxes in it."""
        (X, Y), (W, H) = self._at, self.stream_size
        ms = [(s[1] - X, s[2] - Y, s[3], s[4]) for s in self._screens]
        return [m for m in ms if m[0] >= 0 and m[1] >= 0 and m[0] + m[2] <= W + 1 and m[1] + m[3] <= H + 1] or [(0, 0, W, H)]

    def share_again(self):
        if self._pipeline is not None:
            self.stop_recording()
            self.record_to = None              # a new share would write over the recording
            self._pipeline.set_state(Gst.State.NULL)
        self.bus.signal_unsubscribe(self._closed_sub)
        if self._lost != "stopped":
            self._close_share()
        with self._frame_lock:
            self._frame = self._full = None
        self._open_share()
        self._watch_share()

    def _close_share(self):
        try:
            self.bus.call_sync(PORTAL, self.session, "org.freedesktop.portal.Session", "Close", None, None, 0, -1, None)
        except GLib.Error:
            pass

    @staticmethod
    def _prime_gstreamer():
        """GStreamer lists its plugins on the first use on a computer, for more than a second. If that happens
        after the screen share is open, about half of the screen updates stay away for the whole session (measured
        on KWin), so a helper process does it before."""
        cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "gstreamer-1.0"
        if os.environ.get("GST_REGISTRY") or any(cache.glob("registry*.bin")):
            return
        try:
            subprocess.run([sys.executable, "-c", "import gi; gi.require_version('Gst', '1.0'); from gi.repository import Gst; Gst.init(None)"],
                           timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            pass

    def _start_video(self, fd, node):
        Gst.init(None)
        W, H = self.stream_size
        # Several monitors in one picture: each needs the width that a single one gets, or nobody can read the words on it
        ms = self.monitors()
        fw = self.frame_width if len(ms) < 2 else int(min(W, self.frame_width * min(3, W / min(m[2] for m in ms))) / 2) * 2
        fh = int(round(H * fw / W / 2) * 2) if W else 800
        self.frame_size = (fw, fh)
        desc = (f"pipewiresrc fd={fd} path={node} always-copy=true keepalive-time=500 do-timestamp=true ! tee name=split allow-not-linked=true ! "
                f"queue leaky=downstream max-size-buffers=2 ! videoconvert ! videoscale ! videorate drop-only=true ! "
                f"video/x-raw,format=RGB,width={fw},height={fh},framerate={self.fps}/1 ! "
                f"appsink name=sink emit-signals=true max-buffers=1 drop=true sync=false "
                # the same pictures as they come, in full size: only kept, never copied, until a click by position is checked
                f"split. ! queue leaky=downstream max-size-buffers=1 ! video/x-raw ! appsink name=full max-buffers=1 drop=true sync=false async=false")
        # The demo recorder encodes from the first frame of the share on. Switching an encoding branch on later
        # (a new branch, or a valve opened) made PipeWire stop sending frames for seconds at a time, also to the
        # agent, whenever a window was open (measured in the test desktop: 27 frames/s -> 0-4).
        rw = min(W, 1920) // 2 * 2 if W else 1920
        rh = int(round(H * rw / W / 2) * 2) if W else 1080
        self.record_size = (rw, rh)
        if self.record_to:
            enc = os.environ.get("TANDEM_RECORD_ENCODER", "x264enc speed-preset=veryfast tune=zerolatency bitrate=8000 key-int-max=60 threads=2")
            desc += (f" split. ! queue leaky=downstream max-size-buffers=2 ! videoconvert name=recin ! videoscale ! "
                     f"video/x-raw,format=I420,width={rw},height={rh} ! valve name=recvalve drop=false ! videorate ! "
                     f"video/x-raw,framerate=30/1 ! {enc} ! h264parse ! video/x-h264,stream-format=byte-stream ! "
                     f"filesink name=recsink location={self.record_to} sync=false async=false")
        self._pipeline = Gst.parse_launch(desc)
        self._takers, self._full_id, self.memory = [], 0, None
        if self.record_to:
            def first(pad, info):
                self.record_t0 = time.time()
                return Gst.PadProbeReturn.REMOVE
            self._pipeline.get_by_name("recin").get_static_pad("sink").add_probe(Gst.PadProbeType.BUFFER, first)
        sink = self._pipeline.get_by_name("sink")
        sink.connect("new-sample", self._on_sample)
        self._pipeline.set_state(Gst.State.PLAYING)
        t0 = time.time()
        while self._frame is None and time.time() - t0 < 10:
            time.sleep(0.02)
        if self._frame is None:
            raise PortalError("no video frames from PipeWire")

    # ---------- demo recording ----------
    def start_recording(self, path, fps: int = 30, max_width: int = 1920) -> float:
        """The recording runs from the start of the share (record_to). Returns the wall-clock time of its first
        frame, so that sound and captions can be put in step with it."""
        if not self.record_to or os.path.abspath(path) != os.path.abspath(self.record_to):
            raise PortalError("recording must be asked for when the screen share starts (record_to)")
        t0 = time.time()
        while self.record_t0 is None and time.time() - t0 < 10:
            time.sleep(0.01)
        if self.record_t0 is None:
            raise PortalError("the screen recorder got no frames")
        return self.record_t0

    def stop_recording(self):
        if self._pipeline is None or not self.record_to:
            return
        valve = self._pipeline.get_by_name("recvalve")
        if valve is None or valve.get_property("drop"):
            return
        valve.set_property("drop", True)
        time.sleep(0.3)        # the last frames leave the encoder
        self._pipeline.get_by_name("recsink").set_state(Gst.State.NULL)   # writes out and closes the file

    def _on_sample(self, sink):
        s = sink.emit("pull-sample")
        buf = s.get_buffer()
        caps = s.get_caps().get_structure(0)
        w, h = caps.get_value("width"), caps.get_value("height")
        ok, mi = buf.map(Gst.MapFlags.READ)
        if ok:
            stride = len(mi.data) // h
            arr = np.frombuffer(mi.data, np.uint8).reshape(h, stride)[:, : w * 3].reshape(h, w, 3).copy()
            buf.unmap(mi)
            full = self._pipeline.get_by_name("full") if self._pipeline is not None else None
            full = full.get_property("last-sample") if full is not None else None
            with self._frame_lock:
                self._frame = arr
                self._full = full
                self._frame_ts = time.time()
        return Gst.FlowReturn.OK

    def _start_kwin(self):
        node = Gio.DBusNodeInfo.new_for_xml(XML)

        def on_call(conn, sender, path, iface, method, params, inv):
            try:
                d = json.loads(params.unpack()[0])
                k = d.get("kind")
                if k == "cursor":
                    x, y = d["p"][0] - self._at[0], d["p"][1] - self._at[1]
                    self._cursor = (x, y)
                    self._cursor_events.append((time.time(), x, y))
                    del self._cursor_events[:-200]
                elif k == "windows":
                    self._take_windows(d["ws"])
                elif k == "screens":
                    self._screens = d["s"]
                elif k == "stop":
                    self.on_stop()
                elif k == "key" and d.get("k") in KEYS:
                    self.on_key(d["k"])
                elif k == "hidden":
                    self.overlay_hidden = d["ok"]
            finally:
                inv.return_value(None)
        self._ctx.push_thread_default()
        self._obj = self.bus.register_object("/", node.interfaces[0], on_call, None, None)
        self._own = Gio.bus_own_name_on_connection(self.bus, self._svc, 0, None, None)
        self._ctx.pop_thread_default()
        extra = STOP_JS % self.stop_shortcut if self.stop_shortcut else ""
        if self.stop_shortcut:
            extra += "".join(KEY_JS % {"k": k, "seq": seq, "what": what} for k, (seq, _, what) in KEYS.items())
        self._kwin_name = "tandem-desk-" + secrets.token_hex(3)
        self._run_kwin_script(KWIN_JS % {"svc": self._svc, "extra": extra}, self._kwin_name)
        self._loop = GLib.MainLoop.new(self._ctx, False)
        threading.Thread(target=self._loop.run, daemon=True).start()

    def _run_kwin_script(self, js: str, name: str):
        f = tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, prefix="tandem-kwin-")
        f.write(js)
        f.close()
        try:
            sid = self.bus.call_sync("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "loadScript",
                                     GLib.Variant("(ss)", (f.name, name)), None, 0, 5000, None).unpack()[0]
            self.bus.call_sync("org.kde.KWin", f"/Scripting/Script{sid}", "org.kde.kwin.Script", "run",
                               None, None, 0, 5000, None)
        finally:
            time.sleep(0.05)
            os.unlink(f.name)

    def _unload_kwin_script(self, name: str):
        self.bus.call_sync("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "unloadScript",
                           GLib.Variant("(s)", (name,)), None, 0, 5000, None)

    def stop(self):
        from .. import a11y
        a11y.before_exit()
        if self.typing is not None:
            self.typing.stop()
        if getattr(self, "inputs", None) is not None:
            self.inputs.stop()
        try:
            for name in [*self._kwin_more, self._kwin_name]:
                if name:
                    self._unload_kwin_script(name)
        except Exception:
            pass
        self.stop_recording()
        if self._pipeline is not None:
            self._pipeline.set_state(Gst.State.NULL)
        if self.session:
            self._close_share()
        if self._kwin_name:
            self.bus.unregister_object(self._obj)
            Gio.bus_unown_name(self._own)
        if self._loop:
            self._loop.quit()

    # ---------- eyes ----------
    def screen_size(self):
        return self.stream_size

    def frame(self):
        with self._frame_lock:
            return self._frame, self._frame_ts

    def still(self, fresh: bool = False):
        from ..aim import Still
        with self._frame_lock:
            sample, frame = self._full, self._frame
        if fresh or sample is None:
            sink = self._pipeline.get_by_name("full") if self._pipeline is not None else None
            sample = (sink.get_property("last-sample") if sink is not None else None) or sample
        return self._still(sample) or (Still(frame) if frame is not None else None)

    def _on_full(self, sink):
        s = sink.emit("pull-sample")
        for take in tuple(self._takers) if s is not None else ():
            take(s)
        return Gst.FlowReturn.OK

    def _watch(self, take, on: bool = True):
        """take(sample) gets every picture in full size as it comes."""
        sink = self._pipeline.get_by_name("full") if self._pipeline is not None else None
        if sink is None:
            return
        with self._takers_lock:              # a taker may be done while another one is added
            if on and not self._takers and not self._full_id:
                self._full_id = sink.connect("new-sample", self._on_full)
            self._takers = [t for t in self._takers if t != take] + ([take] if on else [])
            sink.set_property("emit-signals", bool(self._takers))

    def remember(self, on: bool = True, only=None):
        """From now on (the model starts to think) keep small copies of what the screen shows; the ones before are forgotten.
        remember(False, only=m): that one is over, unless a new one has begun meanwhile."""
        from ..lead import Memory
        with self._memory_lock:
            if only is not None and self.memory is not only:
                return
            self._watch(self._to_memory, on)
            self.memory = Memory() if on else None

    def _to_memory(self, sample):
        m = self.memory
        if m is not None and time.monotonic() - m.begin > LONGEST:
            self.remember(False, only=m)         # what comes after this would be missing, so the rest goes, too
            return
        s = self._still(sample) if m is not None else None
        if s is not None:
            from ..lead import shrink
            g = s.order.index("G")
            m.add(s.ts, lambda: self._pixels(sample, len(s.order), use=lambda p: shrink(p[..., g])))

    def _echo(self, x, y, way=None):
        """The mouse goes to (x, y) now. How long until the picture changes there? Most programs show in their next picture that the
        pointer is over a button, so this is what it takes, on this computer and now, from telling the mouse to seeing it.
        way: what is there moves, and it is watched where it goes."""
        was = None if self.cursor_embedded else self.still(True)
        if was is None:
            return
        s, app = was.size[0] / self.screen_size()[0], (self.active_window() or {}).get("cls") or ""
        (W, H), (w, h) = was.size, ECHO
        l, t = min(max(0, round(x * s) - w // 2), W - w), min(max(0, round(y * s) - h // 2), H - h)
        spot, t0 = was.part(l, t, w, h).astype(np.int16), time.monotonic()

        def take(sample):
            p = self._still(sample)
            if p is not None and p.ts < t0 + ECHOES[1]:
                soon = p.ts < t0 + ECHOES[0]
                if way and p.ts > t0 + ECHOES[0] / 2:            # not before the button is pressed: that must not wait
                    new = way.other(p)
                else:
                    new = not (way or soon) and bool((np.abs(p.part(l, t, w, h) - spot) > 1).mean() >= 0.05)
                if new is False:
                    return
                if new and not soon:                             # so soon it is not because of the pointer
                    self.echoes.setdefault(app, deque(maxlen=5)).append(p.ts - t0)
            self._watch(take, False)
        self._watch(take)

    def film(self):
        return _Film(self) if self._pipeline is not None and self._pipeline.get_by_name("full") is not None else Film(self)

    def _still(self, sample):
        from ..aim import Still
        c = sample.get_caps().get_structure(0) if sample is not None else None
        order = c.get_value("format") if c is not None else ""
        if len(order) not in (3, 4) or set("RGB") - set(order):      # 10 bit a color, or no picture yet
            return None
        n, ts, clock = len(order), time.monotonic(), self._pipeline.get_clock() if self._pipeline is not None else None
        if clock is not None and sample.get_buffer().pts != Gst.CLOCK_TIME_NONE:
            ts -= max(0, clock.get_time() - self._pipeline.get_base_time() - sample.get_buffer().pts) / 1e9
        return Still(lambda: self._pixels(sample, n), order, ts, (c.get_value("width"), c.get_value("height")), lambda *box: self._pixels(sample, n, box))

    def pointer_box(self):
        if not self.cursor_embedded:
            return None
        n = int(os.environ.get("XCURSOR_SIZE") or 24)       # an arrow points with its corner, a hand with its finger: some room on the left too
        return self._cursor[0] - n // 3, self._cursor[1] - 2, n // 3 + 3 * n // 4, n + 2

    def pointer(self):
        return None if self.cursor_embedded else self._cursor

    @staticmethod
    def _pixels(sample, n: int, part=None, use=np.copy):
        buf, c = sample.get_buffer(), sample.get_caps().get_structure(0)
        w, h = c.get_value("width"), c.get_value("height")
        ok, mi = buf.map(Gst.MapFlags.READ)
        if not ok:
            raise PortalError("the picture of the screen cannot be read")
        try:
            p = np.frombuffer(mi.data, np.uint8).reshape(h, len(mi.data) // h)
            l, t, pw, ph = part or (0, 0, w, h)
            return use(p[t:t + ph, l * n:(l + pw) * n].reshape(-1, pw, n))
        finally:
            buf.unmap(mi)

    def _take_windows(self, ws: list[dict]):
        """What KWin tells about the windows; their places are made places in the shared picture."""
        X, Y = self._at
        for w in ws:
            told = w.setdefault("told", {k: w[k] for k in ("g", "cl", "b")})
            for k, g in told.items():         # whole pixels: with a scale like 150 % KWin tells thirds
                w[k] = [round(g[0] - X), round(g[1] - Y), round(g[2]), round(g[3])]
            w.update(title=w["c"], app=w["cls"], box=tuple(w["g"]), active=w["act"])
        self._all_windows = ws
        self._windows = [w for w in ws if w["norm"] and not self._is_own(w) and w["here"]]

    def windows(self):
        return list(self._windows)

    def _is_own(self, w: dict) -> bool:
        return w["pid"] in self.own_pids or w["c"] == "OpenView panel"

    def active_window(self) -> dict | None:
        return next((w for w in self._windows if w["act"] and not w["min"]), None)

    def locked(self) -> bool:
        """C12: the agent does nothing while the screen is locked."""
        try:
            return bool(self.bus.call_sync("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver",
                                           "GetActive", None, None, 0, 1000, None).unpack()[0])
        except GLib.Error:
            return False

    def scope_pids(self):
        a = self.active_window()
        return {a["pid"]} if a else set()

    def add_overlay(self, pid: int, in_pictures: bool = False):
        """OpenView's own panel and drawings. KWin leaves them out of every picture of the screen, also out of
        the user's own recordings: in_pictures=True is for demo videos (then the panel is painted over for the model)."""
        self.own_pids.add(pid)
        if not in_pictures and self._kwin_name:
            self._run_kwin_script(HIDE_JS % (pid, self._svc), self._kwin_name + "-hide")
            self._kwin_more.append(self._kwin_name + "-hide")

    def overlay_boxes(self) -> list[tuple]:
        """Screen boxes of OpenView's own panel: hidden from the model, and never clicked by the agent."""
        most = min(m[2] * m[3] for m in self.monitors()) / 2        # the sheet with OpenView's drawings covers a whole monitor
        return [tuple(w["g"]) for w in self._all_windows if self._is_own(w) and w["g"][2] * w["g"][3] < most]

    def focus_boxes(self) -> list[tuple]:
        """The active window with its dialogs and menus: the only part of the screen the model sees."""
        a = self.active_window()
        if a is None:
            return []
        return [tuple(w["g"]) for w in self._all_windows
                if w["pid"] == a["pid"] and not w["min"] and not self._is_own(w) and (w is a or w["pop"] or w["act"]
                                                                                  or self._overlaps(w, a))]

    @staticmethod
    def _overlaps(w, a):
        x, y, ww, h = w["g"]
        ax, ay, aw, ah = a["g"]
        return not w["norm"] and x < ax + aw and ax < x + ww and y < ay + ah and ay < y + h

    def window_text(self, wid) -> str | None:
        """What a window says, also when it is not in front ("tell me when it says done"). None: it cannot be read."""
        w = next((w for w in self._windows if w["id"] == wid), None)
        els = self.snapshot(max_elems=400, window=w) if w else []
        return "\n".join(" ".join(str(x) for x in (e.name, e.value) if x) for e in els if e.name or e.value) or None

    def snapshot(self, max_elems: int = 400, window: dict | None = None):
        """Elements of the active window (or of this one) only. Wayland apps report positions inside their own
        window, so the window's place on the screen (from KWin) is added here."""
        a = window or self.active_window()
        if a is None:
            return []
        mine = [w for w in self._windows if w["pid"] == a["pid"] and not w["min"]]

        def origin(pid, title, size, role):
            if role == "popup menu":
                return a["cl"][0], a["cl"][1], title
            # Chrome adds the name of the profile: "Page - Google Chrome - Sam"
            same = [w for w in mine if w["c"] == title] or [w for w in mine if w["c"] and title.startswith(w["c"] + " - ")] or [w for w in mine if tuple(w["cl"][2:]) == size] or \
                   [w for w in mine if tuple(w["b"][2:]) == size]
            if not same and len(mine) == 1:
                same = mine
            if not same:
                return None
            w = next((w for w in same if w["act"]), same[-1])
            if window is not None and w["id"] != window["id"]:
                return None
            g = w["b"] if tuple(w["b"][2:]) == size and tuple(w["cl"][2:]) != size else w["cl"]
            return g[0], g[1], w["c"] if role in ("frame", "window") else title   # KWin's name, as everywhere else
        return a11y.snapshot(screen=self.stream_size, max_elems=max_elems, pids={a["pid"]}, origin=origin,
                             popups=[w["g"] for w in self._all_windows if w["pop"] and w["pid"] == a["pid"]])

    def wake(self) -> bool:
        """The window in front tells nothing: ask its program once (a11y.wake). True: now it can be read."""
        from .. import a11y
        a = self.active_window()
        return a is not None and a11y.wake(a["pid"], lambda: len(self.snapshot(max_elems=20)) > 3)

    def focus_window(self, title: str, wid=None) -> bool:
        """wid: exactly this window, when several have the same title."""
        t = title.lower().strip()
        ws = self.windows()
        hit = next((w for w in ws if w["id"] == wid), None) if wid is not None else next((w for w in reversed(ws) if t and t in w["c"].lower()), None) or \
            next((w for w in reversed(ws) if t and t in w["cls"].lower()), None)
        if hit is None:
            return False
        name = "tandem-focus-" + secrets.token_hex(3)
        self._run_kwin_script(FOCUS_JS % json.dumps(hit["id"]), name)
        self._unload_kwin_script(name)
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
        """Ask a window to close, as its X button does: the program quits cleanly (a browser then does not report a
        crash next time)."""
        self.window_op("close", wid)

    def window_op(self, op: str, wid=None):
        name = f"tandem-{op}-" + secrets.token_hex(3)
        self._run_kwin_script(OP_JS % (json.dumps(wid), json.dumps(op)), name)
        self._unload_kwin_script(name)

    def cursor(self):
        return self._cursor

    def hands_busy(self, on: bool):
        if self.typing is not None:
            self.typing.hands_busy(on)
        if self.inputs is not None:
            self.inputs.hands_busy(on)

    def user_moved_since(self, t0: float, tol: float = 6.0, min_px: float = 40.0, min_events: int = 3) -> bool:
        """True if a person moved the mouse after t0: several cursor events that do not match our own
        moves, covering at least min_px. One stray event or a small bump does not pause the agent.
        Also True if they typed into the focused field meanwhile (typing_watch): their hands are on the computer."""
        if self.typing is not None and self.typing.typed_since(t0):
            return True
        if getattr(self, "inputs", None) is not None and self.inputs.ok:
            for s, e in self.inputs.periods_since(t0):
                if self._foreign_cursor(s - 0.1, e + 0.1) < 3:     # input without the mouse moving: the keyboard
                    return True
        path, n, last = 0.0, 0, None
        for ts, x, y in list(self._cursor_events):
            if ts < t0:
                continue
            if any(abs(ts - mt) < 0.35 and abs(x - mx) <= tol and abs(y - my) <= tol
                   for mt, mx, my in self._our_moves[-50:]):
                last = (x, y)
                continue
            if last is not None:
                path += abs(x - last[0]) + abs(y - last[1])
            last = (x, y)
            n += 1
        return n >= min_events and path >= min_px

    def _foreign_cursor(self, t0: float, t1: float, tol: float = 6.0) -> int:
        """Cursor reports between t0 and t1 that do not match OpenView's own moves."""
        n = 0
        for ts, x, y in list(self._cursor_events):
            if t0 <= ts <= t1 and not any(abs(ts - mt) < 0.35 and abs(x - mx) <= tol and abs(y - my) <= tol
                                          for mt, mx, my in self._our_moves[-50:]):
                n += 1
        return n

    # ---------- hands ----------
    def _rd(self, method, fmt, args):
        if getattr(self, "inputs", None) is not None:
            self.inputs.own()                     # this input is OpenView's, not the person's
        self.bus.call_sync(PORTAL, PPATH, RD, method, GLib.Variant(fmt, (self.session, {}) + tuple(args)),
                           None, Gio.DBusCallFlags.NONE, -1, None)

    def move(self, x, y, steps: int = 1, duration: float = 0.0):
        x0, y0 = self._cursor
        W, H = self.screen_size()
        x, y = min(max(0, x), W - 1), min(max(0, y), H - 1)      # the portal answers a place off the screen with an error
        steps, duration = self.glide_for(steps, duration)
        for i in range(1, steps + 1):
            xi = x0 + (x - x0) * i / steps
            yi = y0 + (y - y0) * i / steps
            self._our_moves.append((time.time(), xi, yi))
            self._rd("NotifyPointerMotionAbsolute", "(oa{sv}udd)", (self.stream, float(xi), float(yi)))
            if duration and steps > 1:
                time.sleep(duration / steps)
        self._our_moves.append((time.time(), x, y))
        del self._our_moves[:-200]

    def button(self, button="left", down=True):
        self._rd("NotifyPointerButton", "(oa{sv}iu)", (BTN[button], 1 if down else 0))

    def click(self, x, y, button="left", count=1, steps=1, duration=0.0, add=False):
        by = self.hurry
        self._echo(x, y, self.way if by else None)
        self.move(*self.aim(x, y), steps, duration)
        time.sleep(0.02)
        if by and time.monotonic() > by:
            raise Late("NOT clicked: it moves, and this computer was too slow to hit it just now. Try again")
        if add:
            self.keycode(KEYCODES["ctrl"], True)
        for _ in range(count):
            self.button(button, True)
            self.button(button, False)
            if count > 1:
                time.sleep(0.04)
        if add:
            self.keycode(KEYCODES["ctrl"], False)

    def scroll(self, x, y, dy: int):
        self.move(x, y)
        # KDE moves about 10 pixels per step here, a real wheel notch about 90
        self._rd("NotifyPointerAxisDiscrete", "(oa{sv}ui)", (0, int(dy) * 9))

    def move_by(self, dx: float, dy: float, steps: int = 12, duration: float = 0.25):
        """Relative pointer motion: turns the view in games that lock the pointer (the cursor does not move there)."""
        for _ in range(max(1, steps)):
            self._rd("NotifyPointerMotion", "(oa{sv}dd)", (float(dx) / steps, float(dy) / steps))
            if duration:
                time.sleep(duration / steps)

    def key_hold(self, combo: str, seconds: float, stop=None):
        """Hold keys down for some seconds (walk in a game); stop() True lets go early."""
        codes = []
        for p in normalize_combo(combo):
            if len(p) == 1:
                code, shift = self._layout.shortcut(p.lower())
                if shift and KEYCODES["shift"] not in codes:
                    codes.append(KEYCODES["shift"])
            elif (code := KEYCODES.get(p.lower())) is None:
                raise ValueError(f"unknown key {p!r}")
            codes.append(code)
        for c in codes:
            self.keycode(c, True)
        try:
            end = time.time() + seconds
            while time.time() < end:
                if stop is not None and stop():
                    break
                time.sleep(min(0.05, max(0.0, end - time.time())))
        finally:
            for c in reversed(codes):
                self.keycode(c, False)

    def keycode(self, code: int, down: bool):
        self._rd("NotifyKeyboardKeycode", "(oa{sv}iu)", (code, 1 if down else 0))

    def key(self, combo: str):
        """combo like 'ctrl+s', 'Return', 'shift+Delete'."""
        codes = []
        for p in normalize_combo(combo):
            if len(p) == 1:
                code, shift = self._layout.shortcut(p.lower())
                if shift and KEYCODES["shift"] not in codes:
                    codes.append(KEYCODES["shift"])
            elif (code := KEYCODES.get(p.lower())) is None:
                raise ValueError(f"unknown key {p!r}")
            codes.append(code)
        for c in codes:
            self.keycode(c, True)
        for c in reversed(codes):
            self.keycode(c, False)

    def type_text(self, text: str, delay: float = 0.004, hold=None, by_code: bool = False) -> int:
        """hold() is asked before every character; True ends the typing. Returns how many were typed.
        by_code: a sign the keyboard does not have goes in as Ctrl+Shift+U, its hex code, space (Chrome ignores keysyms)."""
        table = self._layout.table()
        # keys are sent as key codes, so Caps Lock would turn "Leila" into "lEILA": switch it off while typing letters
        caps = any(ch.isalpha() for ch in text) and caps_lock_on()
        if caps:
            self.keycode(CAPS_LOCK, True)
            self.keycode(CAPS_LOCK, False)
            time.sleep(0.06)
            if caps_lock_on():   # the light is not this desktop's (a nested test desktop): put the key back
                self.keycode(CAPS_LOCK, True)
                self.keycode(CAPS_LOCK, False)
                caps = False
        try:
            return self._type(text, table, delay, hold, by_code) if by_code else self._type(text, table, delay, hold)
        finally:
            if caps:
                self.keycode(CAPS_LOCK, True)
                self.keycode(CAPS_LOCK, False)

    def type_by_code(self, text: str, delay: float = 0.004, hold=None) -> int:
        """Like type_text, but a sign the keyboard does not have (an em dash, ö) goes in as Ctrl+Shift+U, its hex code,
        space. Chrome ignores the keysym way that Firefox and GTK accept, and drops such signs without a word."""
        return self.type_text(text, delay, hold, by_code=True)

    def _type(self, text, table, delay, hold, by_code=False) -> int:
        for n, ch in enumerate(text):
            if hold is not None and hold():
                return n
            if ch in "\n\t":
                self.key("Return" if ch == "\n" else "Tab")
                continue
            if ch in table:
                code, shift, third, dead = table[ch]
                held = [KEYCODES["shift"]] * shift + [table["AltGr"][0]] * third
                for c in held:
                    self.keycode(c, True)
                self.keycode(code, True)
                self.keycode(code, False)
                for c in reversed(held):
                    self.keycode(c, False)
                if dead:
                    self.keycode(KEYCODES["space"], True)
                    self.keycode(KEYCODES["space"], False)
            elif by_code:
                self.key("ctrl+shift+u")
                time.sleep(0.03)
                for d in format(ord(ch), "x"):
                    code, shift, _t, _d = table[d]
                    if shift:
                        self.keycode(KEYCODES["shift"], True)
                    self.keycode(code, True)
                    self.keycode(code, False)
                    if shift:
                        self.keycode(KEYCODES["shift"], False)
                self.key("space")
                time.sleep(0.03)
            else:       # a sign this keyboard does not have
                ks = keysym_for(ch)
                self._rd("NotifyKeyboardKeysym", "(oa{sv}iu)", (ks, 1))
                self._rd("NotifyKeyboardKeysym", "(oa{sv}iu)", (ks, 0))
            if delay:
                time.sleep(delay)
        return len(text)

    def drag(self, x1, y1, x2, y2, add=False):
        """add: with ctrl held, so that a selection grows."""
        self.move(x1, y1)
        if add:
            self.keycode(KEYCODES["ctrl"], True)
        self.button("left", True)
        time.sleep(0.05)
        self.move(x2, y2, steps=12, duration=0.25)
        self.button("left", False)
        if add:
            self.keycode(KEYCODES["ctrl"], False)

    def to_screen(self, fx: float, fy: float):
        """frame pixel -> stream (logical screen) coordinates."""
        fw, fh = self.frame_size
        W, H = self.stream_size
        return fx * W / fw, fy * H / fh
