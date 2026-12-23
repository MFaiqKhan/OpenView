"""openview doctor: what works on this machine, and how to fix what does not. Changes nothing."""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def windows_checks():
    v = sys.getwindowsversion()
    yield f"Windows {v.major} (build {v.build})", v.major >= 10, "OpenView needs Windows 10 or 11", True
    try:
        from . import a11y_windows, win32
        root = a11y_windows._root(win32.user32.GetForegroundWindow() or win32.top_windows()[0])
        yield "screen reader interface (UI Automation)", root is not None, "Windows did not answer; restart the computer", True
    except Exception as e:  # noqa: BLE001
        yield "screen reader interface (UI Automation)", False, f"pip install comtypes ({e!r})"[:160], True
    try:
        from PIL import ImageGrab
        yield f"picture of the screen {ImageGrab.grab().size}", True, "", True
    except OSError as e:
        yield "picture of the screen", False, str(e)[:100], True
    from .launcher import APPS, find_program
    found = [k for k in ("edge", "chrome", "firefox") if find_program(APPS[k][0][0])]
    yield f"browser ({', '.join(found) or 'none'})", bool(found), "install Edge, Chrome or Firefox", False
    try:
        import ctypes
        yield "not started as administrator", not ctypes.windll.shell32.IsUserAnAdmin(), "OpenView does not need it, and mistakes would reach further", False
    except OSError:
        pass
    try:
        import sounddevice as sd
        yield f"microphone ({sd.query_devices(kind='input')['name']})", True, "", False
    except Exception as e:  # noqa: BLE001
        yield "microphone", False, f"pip install sounddevice, and plug one in; typed mode works without it ({e!r})"[:170], False


def mac_checks():
    import platform
    v = platform.mac_ver()[0]
    yield f"macOS {v}", int(v.split(".")[0] or 0) >= 14, "OpenView needs macOS 14 or newer", True
    try:
        from .backends.mac import missing
        need = missing()
    except ImportError as e:
        yield "the Mac's own interfaces", False, f"pip install 'pyobjc-framework-Cocoa<13' 'pyobjc-framework-Quartz<13' 'pyobjc-framework-ScreenCaptureKit<13' ({e})", True
        return
    for name in ("Accessibility", "Screen & System Audio Recording"):
        yield f"allowed: {name}", name not in need, f"System Settings > Privacy & Security > {name}: switch OpenView on (in a terminal: the terminal program)", True
    from . import mac
    found = [p["name"] for p in mac.programs() if p["links"]]
    yield f"browser ({', '.join(found) or 'none'})", bool(found), "install a browser", False
    try:
        import sounddevice as sd
        yield f"microphone ({sd.query_devices(kind='input')['name']})", True, "", False
    except Exception as e:  # noqa: BLE001
        yield "microphone", False, f"pip install sounddevice, and plug one in; typed tasks work without it ({e!r})"[:170], False


def checks():
    if sys.platform == "win32":
        yield from windows_checks()
    elif sys.platform == "darwin":
        yield from mac_checks()
    else:
        yield from linux_checks()
    yield from common_checks()


def linux_checks():
    if os.environ.get("XDG_SESSION_TYPE") == "x11" or not os.environ.get("WAYLAND_DISPLAY"):
        return (yield from x11_checks())
    yield "Wayland session", os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY")), \
        "OpenView's desktop mode needs a Wayland or an X11 session", True
    desk = os.environ.get("XDG_CURRENT_DESKTOP", "")
    yield f"KDE Plasma ({desk or 'unknown'})", "KDE" in desk, "on Wayland only KDE Plasma 6 works; on other desktops log in to their X11 (Xorg) session", True
    try:
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)

        def prop(iface, name):
            return bus.call_sync("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                                 "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", (iface, name)),
                                 None, 0, 4000, None).unpack()[0]
        for iface in ("ScreenCast", "RemoteDesktop"):
            try:
                v = prop(f"org.freedesktop.portal.{iface}", "version")
                yield f"portal {iface} (version {v})", True, "", True
            except GLib.Error as e:
                yield f"portal {iface}", False, f"install xdg-desktop-portal-kde ({e.message[:60]})", True
        try:
            on = bus.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties", "Get",
                               GLib.Variant("(ss)", ("org.a11y.Status", "IsEnabled")), None, 0, 4000, None).unpack()[0]
            yield "accessibility bus", True, "", True
            yield "accessibility switched on", on, "apps opened by OpenView still work; for other apps run: gsettings set " \
                "org.gnome.desktop.interface toolkit-accessibility true, then restart them", False
        except GLib.Error as e:
            yield "accessibility bus", False, e.message[:80], True
    except Exception as e:  # noqa: BLE001
        yield "D-Bus", False, repr(e)[:80], True
    try:
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
        Gst.init(None)
        yield "GStreamer pipewiresrc", Gst.ElementFactory.find("pipewiresrc") is not None, "install gst-plugin-pipewire", True
    except Exception as e:  # noqa: BLE001
        yield "GStreamer", False, repr(e)[:80], True
    try:
        import gi
        gi.require_version("GtkLayerShell", "0.1")
        yield "panel (gtk-layer-shell)", True, "", False
    except Exception:  # noqa: BLE001
        yield "panel (gtk-layer-shell)", False, "install gtk-layer-shell; without it the panel can take focus", False
    yield from shared_linux_checks()


def x11_checks():
    try:
        from .backends.x11desktop import X11Desktop
        b = X11Desktop().start()
        n = len(b._numbers(b._root, "_NET_CLIENT_LIST_STACKING"))
        size = b.frame()[0].shape
        b.stop()
        yield f"X11 session ({os.environ.get('XDG_CURRENT_DESKTOP') or 'unknown desktop'}, {b.size[0]}x{b.size[1]})", size[0] > 0, "", True
        yield f"window list from the window manager ({n} windows)", n > 0, "open a window and try again; a window manager without EWMH does not work", False
    except Exception as e:  # noqa: BLE001
        yield "X11 session", False, f"{e} (needs libX11 and libXtst, and DISPLAY set)"[:170], True
    yield from shared_linux_checks()


def shared_linux_checks():
    where = subprocess.run(["bash", str(ROOT / "scripts/fast_disk.sh"), "--where"], capture_output=True, text=True).stdout.strip() if (ROOT / "scripts/fast_disk.sh").exists() else ""
    if where:
        yield "packages on the fast disk", (ROOT / ".venv").is_symlink() or not (ROOT / ".venv").is_dir(), \
            "this folder is on a slow disk, and the start waits for it; scripts/fast_disk.sh moves the packages into your home folder", False
    if os.environ.get("NO_AT_BRIDGE") == "1":
        yield "NO_AT_BRIDGE not set", False, "it hides GTK apps from accessibility; OpenView unsets it for apps it opens", False
    yield "microphone tools (pw-record)", shutil.which("pw-record") is not None, "install pipewire", False
    from . import echo
    on, said = echo.status()
    yield "talking over OpenView (echo cancellation)", on, said, False
    docs = Path.home() / "Documents"
    fs = subprocess.run(["stat", "-f", "-c", "%T", str(docs if docs.exists() else Path.home())], capture_output=True, text=True).stdout.strip()
    yield f"rewind storage ({fs})", True, "" if fs in ("btrfs", "xfs") else "no cheap copies here: the first restore point copies your folders (up to 2 GB each, the biggest files stay out), later ones only what changed", False


def common_checks():
    from .cloud import CloudError, order
    try:
        saved, why = order(), "optional; save one with: openview key"
    except CloudError as e:
        saved, why = [], str(e)
    need = not saved           # with a saved service the model on this computer is not needed
    local = "optional while a model service is saved; " if saved else ""
    url = os.environ.get("TANDEM_OLLAMA", "http://127.0.0.1:11436").rstrip("/")
    model = os.environ.get("TANDEM_MODEL", "qwen3.5:4b")
    try:
        tags = json.load(urllib.request.urlopen(url + "/api/tags", timeout=3))
        names = [m["name"] for m in tags.get("models", [])]
        yield f"model server on this computer ({url})", True, "", need
        yield f"model {model}", model in names, f"{local}ollama pull {model}", need
    except OSError as e:
        yield f"model server on this computer ({url})", False, \
            f"{local}{'start Ollama and set TANDEM_OLLAMA=http://127.0.0.1:11434' if sys.platform == 'win32' else 'run scripts/model-server.sh start'} ({e})", need
    from . import eyes, ocr
    yield "text reader for pictures (31 MB)", ocr.ready(), "openview eyes; with it OpenView also reads windows that do not tell their text", False
    yield f"finder for things without words ({eyes.MODEL.split('/')[-1]})", eyes.Finder().ready(), "optional, 3.4 GB: openview eyes --find", False
    yield "saved model services" + (": " + ", ".join(saved) if saved else ""), bool(saved), why, False
    from . import speech
    there = importlib.util.find_spec("onnxruntime") is not None
    yield "speech to text (Parakeet, 131 MB)", there and speech.ready("quick"), \
        "it is fetched when OpenView starts to listen; typed tasks work without it" if there else "pip install onnxruntime; typed tasks work without it", False
    yield "voice output (node + kokoro-js)", shutil.which("node") is not None and (ROOT / "node/node_modules/kokoro-js").exists(), \
        ("without it the system's own voice speaks; better: install Node.js, then npm install in the folder node" if sys.platform in ("win32", "darwin")
         else "cd node && npm install; without it OpenView only writes"), False
    if shutil.which("nvidia-smi"):
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.total,memory.used", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True).stdout.strip().splitlines()
        if r:
            total, used = (int(x) for x in r[0].split(","))
            yield f"GPU memory ({total - used} MB free of {total})", total - used > 4200 or used > 4000, "the default model needs about 4 GB", False


def run() -> int:
    bad = 0
    for name, ok, fix, needed in checks():
        mark = "ok  " if ok else ("FAIL" if needed else "warn")
        bad += (not ok) and needed
        print(f"{mark} {name}" + (f"\n       {fix}" if fix and (not ok or name.startswith("rewind")) else ""))
    print("\nReady." if not bad else f"\n{bad} thing(s) to fix before desktop mode works.")
    return 1 if bad else 0
