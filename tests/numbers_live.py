"""Live test, inside a private headless KWin, with no model: show numbers on a real GTK window, "click N" and
"type into N ..." land on the control that carries the number, and a dry run clicks nothing.
Run: scripts/contained.sh -- .venv/bin/python tests/numbers_live.py"""
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

sb = Sandbox("numlive", 75, kind="wayland").start(fresh=True)
ok = []
APP = r'''
import sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
out = sys.argv[1]
def note(t):
    open(out, "a").write(t + "\n")
w = Gtk.Window(title="Numbers test")
g = Gtk.Grid(row_spacing=24, column_spacing=24, margin=40)
e = Gtk.Entry(placeholder_text="Name")
e.get_accessible().set_name("Name")
e.connect("activate", lambda *_: note("typed:" + e.get_text()))
e.connect("changed", lambda *_: note("now:" + e.get_text()))
g.attach(e, 0, 0, 3, 1)
for i, n in enumerate(("Alpha", "Beta", "Gamma")):
    b = Gtk.Button(label=n)
    b.connect("clicked", lambda _b, n=n: note("clicked:" + n))
    g.attach(b, i, 1, 1, 1)
w.add(g)
w.set_default_size(700, 400)
w.show_all()
Gtk.main()
'''


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    os.environ["TANDEM_DATA"] = str(sb.dir / "data")
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    from tandem.brain import NoModel
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop().start()
    log = sb.dir / "app.txt"
    log.write_text("")
    script = sb.dir / "app.py"
    script.write_text(APP)
    subprocess.Popen([sys.executable, str(script), str(log)], env=sb.app_env("gtk"), cwd=sb.home,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    t0 = time.time()
    while time.time() - t0 < 8 and not any("Numbers test" in (w["title"] or "") for w in b.windows()):
        time.sleep(0.2)
    time.sleep(1.0)

    def agent(**kw):
        return Agent(b, NoModel(), home=str(sb.home), launcher=sb.launch, options=Options(**kw), sandbox=True,
                     on_confirm=lambda d, a: False, allowed_roots=[str(sb.home / "Documents")])

    a = agent()
    got = []
    a.on_numbers = got.append
    r = a.run("show numbers")
    items = got[-1] if got else []
    names = {i["name"]: i for i in items}
    check("show numbers finds the window's controls", r["status"] == "done-quick" and {"Alpha", "Beta", "Gamma"} <= set(names),
          [(i["n"], i["role"], i["name"]) for i in items])
    check("in reading order", [i["name"] for i in items if i["name"] in ("Alpha", "Beta", "Gamma")] == ["Alpha", "Beta", "Gamma"])
    entry = next((i for i in items if i["role"] in ("entry", "text")), None)
    check("the text field has a number too", entry is not None, items)

    if "Beta" in names:
        a = agent()
        a.numbered = items
        r = a.run(f"click {names['Beta']['n']}")
        time.sleep(0.5)
        check("click N presses the control with that number", r["status"] == "done-quick" and "clicked:Beta" in log.read_text(),
              (r["status"], log.read_text()))
    if entry is not None:
        a = agent()
        a.numbered = items
        r = a.run(f"type into {entry['n']} Hello There")
        time.sleep(0.5)
        check("type into N types into that field", "now:Hello There" in log.read_text(), (r["status"], log.read_text()[-200:]))
    if "Gamma" in names:
        before = log.read_text()
        a = agent(dry_run=True)
        a.numbered = items
        r = a.run(f"click {names['Gamma']['n']}")
        time.sleep(0.5)
        check("a dry run plans the click and clicks nothing", r["status"] == "done-dry-run" and log.read_text() == before
              and r["planned"] and r["planned"][0]["target"]["name"] == "Gamma", (r["status"], r.get("planned")))
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed", flush=True)
sys.exit(0 if all(ok) else 1)
