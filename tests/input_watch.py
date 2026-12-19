"""Live test, inside a private headless KWin: OpenView notices the person's keyboard in any program, also keys that
write nothing (arrows), but not its own key presses.
Run: scripts/contained.sh -- .venv/bin/python tests/input_watch.py"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

sb = Sandbox("inputs", 74, kind="wayland").start(fresh=True)
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from tandem.backends import wayland
    from gi.repository import GLib, Gio
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop(stop_shortcut=None).start()
    check("the keyboard watch runs", b.inputs is not None and b.inputs.ok)

    def person_key(code):
        """A key pressed by the person: the same portal, but without OpenView's own-input mark."""
        for down in (1, 0):
            b.bus.call_sync(wayland.PORTAL, wayland.PPATH, wayland.RD, "NotifyKeyboardKeycode",
                            GLib.Variant("(oa{sv}iu)", (b.session, {}, code, down)), None, Gio.DBusCallFlags.NONE, -1, None)
            time.sleep(0.04)

    sb.launch("mousepad")
    time.sleep(3)
    time.sleep(1.5)
    t = time.time()
    for _ in range(5):
        b.key("Left")                      # OpenView's own keys, sent outside a task step: only the portal mark knows them
        time.sleep(0.15)
    b.hands_busy(True)                     # as the agent does around every step
    b.type_text("own words")
    b.hands_busy(False)
    time.sleep(1.5)
    check("OpenView's own keys are not the person's", not b.user_moved_since(t))

    time.sleep(1.0)
    t = time.time()
    for _ in range(3):
        person_key(105)                    # arrow left: writes nothing
    time.sleep(0.8)
    check("the person's arrow keys are noticed", b.user_moved_since(t))

    time.sleep(2.0)
    t = time.time()
    time.sleep(1.0)
    check("quiet again when nobody types", not b.user_moved_since(t))

    t = time.time()
    b.hands_busy(True)
    b.key("Right")
    person_key(106)                        # the person types while OpenView types
    b.hands_busy(False)
    for _ in range(6):                     # and goes on after OpenView stopped
        time.sleep(0.15)
        person_key(106)
    time.sleep(0.8)
    check("the person going on after OpenView's own keys is noticed", b.user_moved_since(t))
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed", flush=True)
sys.exit(0 if all(ok) else 1)
