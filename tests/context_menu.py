"""The right-click menu of a GTK 3 program (Mousepad) is listed, in the right place, and works: real mouse, no model. In a private
headless KWin. (On X11, LibreOffice's menus were lost because it counts their shadow: tests/test_landed.py.)
Run: scripts/contained.sh -- .venv/bin/python tests/context_menu.py"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

sb = Sandbox("cm", 78, kind="wayland").start(fresh=True)
os.environ.update(sb.a11y_env())
os.environ["XDG_DATA_HOME"], os.environ["TANDEM_DATA"] = str(sb.home / ".local/share"), str(sb.dir / "data")
from tandem.backends.wayland import WaylandDesktop  # noqa: E402
b = WaylandDesktop().start()
from tandem import a11y  # noqa: E402
from tandem.agent import Agent, Options  # noqa: E402
from tandem.brain import Brain  # noqa: E402  (not tests/fakes.py: it replaces a11y.read_value)

bad = 0


def ok(what, fine, more=""):
    global bad
    bad += not fine
    print("ok  " if fine else "BAD ", what, more, flush=True)


a = Agent(b, Brain(model="none"), home=tempfile.mkdtemp(), options=Options(speed="fast"))
a._fresh("look at the settings")


def see(role):
    a.observe([], "x", [], False)
    return [e for e in a._elements.values() if e.role in role and "offscreen" not in e.states]


def start(cmd, title):
    p, t0 = subprocess.Popen(cmd, env={**os.environ, **sb.env, "QT_LINUX_ACCESSIBILITY_ALWAYS_ON": "1", "QT_ACCESSIBILITY": "1"}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL), time.time()
    while time.time() - t0 < 25 and not any(title in (w["title"] or "") for w in b.windows()):
        time.sleep(0.3)
    time.sleep(1.5)
    return p



f = Path(a.home) / "note.txt"
f.write_text("alpha\nbeta\n")
p = start(["mousepad", str(f)], "note.txt")
try:
    for at in ((0.5, 0.5), (0.8, 0.8), (0.1, 0.3)):
        x, y, w, h = b.active_window()["box"]
        b.click(int(x + w * at[0]), int(y + h * at[1]), button="right")
        time.sleep(0.7)
        els = see(("menu item", "check menu item", "menu"))
        inside = [e for e in els if e.layer == 0]
        ok(f"the menu at {at} is listed", len(inside) > 4, str([(e.name, e.box) for e in inside][:4]))
        if (every := next((e for e in inside if e.name == "Select All"), None)) is None:
            ok("it has Select All", False)
            b.key("Escape")
            continue
        a._click_el(every)
        time.sleep(0.5)
        t = next(e for e in b.snapshot() if e.role == "text" and "alpha" in (e.value or ""))
        n = a11y.selected_range(t.acc) or b.key("ctrl+c") or time.sleep(0.4) or b.clipboard()
        ok("Select All in it selected everything", n in ((0, 11), "alpha\nbeta\n"), repr(n))
        b.key("ctrl+Home")
finally:
    p.terminate()
    b.stop()
    sb.stop()
print("ALL OK" if not bad else f"{bad} BAD")
sys.exit(bad > 0)
