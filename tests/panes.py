"""Fields that are scrolled out of sight in a Qt 6 window (most of KDE): OpenView has to scroll to them, not click where they would be.
Run: scripts/contained.sh -- dbus-run-session -- .venv/bin/python tests/panes.py [shots_dir]    (needs designer6, from qt6-tools)"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

if not shutil.which("designer6"):
    sys.exit("this test needs designer6 (Arch: qt6-tools)")
ROWS = 40
row = lambda i: f'<item row="{i}" column="0"><widget class="QLabel" name="l{i}"><property name="text"><string>Setting {i}</string></property><property name="buddy"><cstring>e{i}</cstring></property></widget></item>' \
                f'<item row="{i}" column="1"><widget class="{"QLineEdit" if i % 3 else "QSpinBox"}" name="e{i}"/></item>'  # noqa: E731
UI = f"""<?xml version="1.0" encoding="UTF-8"?><ui version="4.0"><class>F</class><widget class="QWidget" name="F"><property name="geometry"><rect><x>0</x><y>0</y><width>420</width><height>360</height></rect></property>
<property name="windowTitle"><string>Long settings</string></property><layout class="QVBoxLayout" name="v"><item><widget class="QScrollArea" name="s"><property name="widgetResizable"><bool>true</bool></property>
<widget class="QWidget" name="c"><layout class="QFormLayout" name="f">{''.join(map(row, range(1, ROWS + 1)))}</layout></widget></widget></item>
<item><widget class="QPushButton" name="ok"><property name="text"><string>Apply</string></property></widget></item></layout></widget></ui>"""
shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
sb = Sandbox("pane", 79, kind="wayland").start(fresh=True)
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


b = None
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from tandem import vision
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop().start()
    (sb.home / "form.ui").write_text(UI)
    subprocess.Popen(["designer6", str(sb.home / "form.ui")], env={**sb.app_env("qt"), **sb.a11y_env()}, cwd=sb.home, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    t0 = time.time()
    while time.time() - t0 < 30 and not any("form.ui" in w["title"] or "Designer" in w["title"] for w in b.windows()):
        time.sleep(0.3)
    time.sleep(2)
    b.key("ctrl+r")             # the preview: a real window
    t0 = time.time()
    while time.time() - t0 < 10 and not (b.active_window() or {}).get("title", "").startswith("Long settings"):
        time.sleep(0.2)
    time.sleep(0.5)
    check("the window is in front", (b.active_window() or {}).get("title", "").startswith("Long settings"), b.active_window())
    els = [e for e in b.snapshot() if e.win.startswith("Long settings")]        # the editor behind it shows the same fields
    fields = [e for e in els if e.role in ("text", "entry", "spin button") and (e.name or "").startswith("Setting")]
    away = [e for e in fields if "offscreen" in e.states]
    check("all fields are listed, the far ones as out of sight", len(fields) == ROWS and 20 < len(away) < ROWS, f"{len(fields)} fields, {len(away)} out of sight")
    box = (b.active_window() or {})["cl"]
    inside = all(box[0] <= e.center[0] <= box[0] + box[2] and box[1] <= e.center[1] <= box[1] + box[3] for e in fields if e not in away)
    check("every field that shows can be clicked inside the window", inside)

    class Brain:
        model, check_steers, sees, finds = "script", False, False, False
        def __init__(self, steps): self.steps, self.seen = list(steps), []
        def plan_checks(self, goal, files=None): return [], 0.0
        def judge(self, words, act): return True, "", 0.0
        def decide(self, obs, img=None):
            self.seen.append(obs)
            if not self.steps:
                return {"action": "done", "summary": ""}, 0.0, ""
            name, text = self.steps.pop(0)
            e = next(e for e in agent._elements.values() if e.name == name and e.role != "label" and e.win.startswith("Long settings"))
            return {"action": "type", "id": e.id, "text": text, "replace": True}, 0.0, ""
    want = {"Setting 38": "far down", "Setting 2": "up again", "Setting 21": "77", "Setting 40": "the last"}
    brain = Brain(want.items())
    agent = Agent(b, brain, home=str(sb.home), options=Options(speed="fast"), on_confirm=lambda d, a: True)
    agent.run("fill in the settings")
    from tandem import a11y
    now = {e.name: a11y.read_value(e) or e.value for e in b.snapshot() if e.win.startswith("Long settings") and e.role in ("text", "entry", "spin button")}
    for k, v in want.items():
        check(f"{k} holds what was typed", (now.get(k) or "").strip() == v, repr(now.get(k)))
    rest = {k: v for k, v in now.items() if k.startswith("Setting") and k not in want and (v or "0").strip() not in ("", "0")}
    check("the wheel changed no other field", not rest, rest)
    if shots:
        vision.save_png(b.frame()[0], shots / "panes.png")
finally:
    if b:
        b.stop()
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if ok and all(ok) else 1)
