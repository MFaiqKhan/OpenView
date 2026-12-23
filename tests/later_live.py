""" "Tell me when it says finished" with real windows: the one it waits for lies behind another one, and a third belongs to the same program.
scripts/contained.sh -- .venv/bin/python tests/later_live.py"""
import faulthandler
import os
import subprocess
import sys
import time
from pathlib import Path

faulthandler.dump_traceback_later(80, exit=True)      # it says where it hangs

sys.path.insert(0, os.getcwd())
from tandem.sandbox import Sandbox  # noqa: E402

APP = '''
import gi, sys
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib
from pathlib import Path
f = Path(sys.argv[1])
def window(title):
    w = Gtk.Window(title=title); w.set_default_size(420, 260); l = Gtk.Label(label="nothing yet"); w.add(l); w.show_all(); return l
a = window(sys.argv[2])
b = window("Other of " + sys.argv[2])
def look():
    if f.exists(): a.set_text(f.read_text())
    g = Path(str(f) + ".other")
    if g.exists(): b.set_text(g.read_text())
    return True
GLib.timeout_add(100, look)
Gtk.main()
'''
ok = []


def check(what, good, more=""):
    ok.append(bool(good))
    print("PASS" if good else "FAIL", what, more, flush=True)


sb = Sandbox("later", 77, kind="wayland").start(fresh=True)
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    os.environ["XDG_CONFIG_HOME"] = str(sb.home / ".config")
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop(stop_shortcut=None).start()
    from tests.fakes import FakeBrain, FakeOverlay
    from tandem.agent import Options
    from tandem.later import Later
    from tandem.session import Session
    app, words = sb.dir / "app.py", sb.dir / "words"
    app.write_text(APP)

    def start(title, f):
        subprocess.Popen([sys.executable, str(app), str(f), title], env=sb.app_env("gtk"), cwd=sb.home, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    def until(f, t=12):
        t0 = time.time()
        while not (r := f()) and time.time() - t0 < t:
            time.sleep(0.05)
        return r
    named = lambda t: next((w for w in b.windows() if w["c"] == t), None)  # noqa: E731
    start("Build", words)
    until(lambda: named("Build") and named("Other of Build"))
    time.sleep(1)
    b.focus_window("Build", named("Build")["id"])
    until(lambda: b.active_window() and b.active_window()["c"] == "Build")
    said = []
    s = Session(b, FakeBrain([]), str(sb.home), None, [str(sb.home)], Options(speed="fast"), overlay=FakeOverlay(), log=said.append)
    s.later = Later(sb.dir / "later.json", downloads=sb.home, eyes=s._eyes())
    s.notify = lambda t: None
    s._while_idle("OpenView, tell me when it says finished")
    check("it waits for the words", any("I will tell you when" in x for x in said), said)
    start("In front", sb.dir / "none")
    until(lambda: b.active_window() and b.active_window()["c"].endswith("In front"))
    print("   in front:", b.active_window()["c"])

    def ticks(t):
        t0 = time.time()
        while time.time() - t0 < t:
            s._tick_later()
            time.sleep(0.05)
    Path(str(words) + ".other").write_text("finished")
    ticks(6)
    check("another window of the same program does not count", not any("now says" in x for x in said), said[1:])
    words.write_text("Build finished")
    t0 = time.time()
    while time.time() - t0 < 8 and not any("now says" in x for x in said):
        ticks(0.2)
    check("it says so, although the window is behind another one", any("now says" in x for x in said), f"{time.time() - t0:.1f} s {said[-1]}")
    t0 = time.perf_counter()
    for _ in range(20):
        b.window_text(named("Build")["id"])
    print(f"   one look: {(time.perf_counter() - t0) * 50:.1f} ms")
    check("a closed window is no error", b.window_text("nobody") is None)
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed", flush=True)
os._exit(0 if all(ok) and ok else 1)
