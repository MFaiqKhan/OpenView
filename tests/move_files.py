"""move_files and copy_files on the real file manager, without a model.
Run: .venv/bin/python tests/move_files.py"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


sb = Sandbox("mv", 75, kind="wayland").start(fresh=True)
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    os.environ["TANDEM_DATA"] = str(sb.dir / "data")
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    dl, pics, deep = sb.home / "Downloads", sb.home / "Pictures", sb.home / "Documents/Trip 2026"
    deep.mkdir(parents=True)
    for n in ("a one.jpg", "b.jpg", "c.jpg", "notes.txt"):
        (dl / n).write_text(n)
    b = wayland.WaylandDesktop().start()

    class Script:
        """Stands in for the model: picks files by name from what OpenView shows."""
        model = "script"

        def __init__(self, acts): self.acts, self.calls = list(acts), []
        def plan_checks(self, goal, files=None): return [], 0.0
        def judge(self, *a): return True, "", 0.0

        def decide(self, obs, img=None):
            if not self.acts:
                return {"action": "done", "summary": "end"}, 0.0, ""
            kind, names, to = self.acts.pop(0)
            if kind == "open_app":
                return {"action": kind, "app": "file manager", "text": to}, 0.0, ""
            ids = [int(ln.split("]")[0][1:]) for ln in obs.splitlines() if ln.startswith("[") and "list item" in ln and any(repr(n) in ln for n in names)]
            return {"action": kind, "ids": ids, "to": to}, 0.0, ""

    def run(goal, acts):
        ag = Agent(b, Script(acts), home=str(sb.home), launcher=sb.launch, options=Options(), sandbox=True)
        r = ag.run(goal)
        return [s.get("outcome") or s["gate"]["reason"] for s in r["steps_detail"] if s["action"]["action"] != "done"]

    o = run("move the jpg files to Pictures", [("open_app", [], "~/Downloads"), ("move_files", ["a one.jpg", "b.jpg", "c.jpg"], "~/Pictures")])
    check("three files moved", sorted(p.name for p in pics.iterdir()) == ["a one.jpg", "b.jpg", "c.jpg"] and [p.name for p in dl.iterdir()] == ["notes.txt"], o[-1])
    o = run("copy b.jpg to the trip folder", [("open_app", [], "~/Pictures"), ("copy_files", ["b.jpg"], "~/Documents/Trip 2026")])
    check("one file copied, folder name with a space", (deep / "b.jpg").exists() and (pics / "b.jpg").exists(), o[-1])
    o = run("move b.jpg to the trip folder", [("open_app", [], "~/Pictures"), ("move_files", ["b.jpg"], "~/Documents/Trip 2026")])
    check("a name that is taken is reported, nothing overwritten", "already has b.jpg" in o[-1] and (pics / "b.jpg").exists(), o[-1])
    b.key("Escape")
    time.sleep(0.5)
    o = run("move c.jpg to Nowhere", [("open_app", [], "~/Pictures"), ("move_files", ["c.jpg"], "~/Nowhere")])
    check("a missing folder is an error", "there is no folder" in o[-1], o[-1])
    o = run("move c.jpg away", [("open_app", [], "~/Pictures"), ("move_files", ["c.jpg"], "/tmp")])
    check("outside the allowed folders is blocked", "outside the allowed folders" in o[-1] and (pics / "c.jpg").exists(), o[-1])
    o = run("tell me what is in Pictures", [("open_app", [], "~/Pictures"), ("move_files", ["c.jpg"], "~/Documents")])
    check("moving when nobody asked needs a yes", "did not ask" in o[-1] and (pics / "c.jpg").exists(), o[-1])
    o = run("put c.jpg in the trash", [("open_app", [], "~/Pictures"), ("move_files", ["c.jpg"], "~/Trash")])
    time.sleep(1)
    check("the trash is a target too", not (pics / "c.jpg").exists() and (sb.home / ".local/share/Trash/files/c.jpg").exists(), o[-1])
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
