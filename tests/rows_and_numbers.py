"""Rows of a Qt tree (they get a new address with every question) and the number fields of GTK 3 (their middle is a button): Qt Designer and
Mousepad, real mouse, no model. In a private headless KWin.
Run: scripts/contained.sh -- .venv/bin/python tests/rows_and_numbers.py"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

sb = Sandbox("rn", 77, kind="wayland").start(fresh=True)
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


try:
    p = start(["designer6"], "New Form")
    names = [e.name for e in see(("table cell", "tree item", "list item")) if "expandable" not in e.states and "expanded" not in e.states][:12]
    ok("Designer lists rows", len(names) > 4, str(names))
    hit = 0
    for n in names:
        e = next(x for x in see(("table cell", "tree item", "list item")) if x.name == n)
        time.sleep(0.4)
        try:
            a._click_el(e)
        except ValueError as x:
            print("   ", n, str(x)[:120])
        time.sleep(0.25)
        hit += n in (now := [x.name for x in see(("table cell", "tree item", "list item")) if "selected" in x.states])
        print("   ", n, now)
    ok("every row that was clicked is selected", hit == len(names), f"{hit} of {len(names)}")
    p.terminate()
    p.wait(10)
    p = start(["mousepad", "--preferences"], "Preferences")
    fields = [e.name or str(e.box) for e in see(("spin button",))]
    ok("Mousepad has number fields", bool(fields), str(fields))
    for i, _ in enumerate(fields):
        e = see(("spin button",))[i]
        if "disabled" in e.states:          # the box beside it switches it on
            a._click_el(min(see(("check box",)), key=lambda c: abs(c.center[1] - e.center[1])))
            time.sleep(0.4)
            e = see(("spin button",))[i]
        x, y, w, h = e.box
        b.click(x + w // 2, y + h // 2)
        time.sleep(0.2)
        print("    a click in its middle: keyboard in it", a11y.has_focus(e))
        said = a.execute({"action": "type", "id": e.id, "text": "7", "replace": True})
        ok(f"field {i}", (a11y.read_value(e) or "").strip() == "7", f"{said} {a11y.read_value(e)!r}")
    p.terminate()
finally:
    b.stop()
    sb.stop()
print("all pass" if not bad else f"{bad} bad")
sys.exit(bool(bad))
