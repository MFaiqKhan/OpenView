"""Drawing on the screen and the tutor, on a real compositor. With TANDEM_MODEL set the model decides, otherwise a script.
Run behind the wall: scripts/contained.sh [--config ~/.config] -- dbus-run-session -- .venv/bin/python tests/drawing.py [shots_dir]"""
import http.server
import os
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.cloud import make_brain  # noqa: E402
from tandem.draw import COLORS  # noqa: E402
from tandem.sandbox import Sandbox  # noqa: E402

shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
ok, posted = [], []
PAGE = b"""<title>Sunny Gym</title><body style="font:16px sans-serif;margin:40px;width:700px"><h1>Sunny Gym</h1>
<p>Monthly plan: 25 euro. Yearly plan: 240 euro. You can cancel at any time until the 20th.</p>
<form method=post><p><label>Full name <input name=name></label></p><p><label>Plan <select name=plan><option>Choose<option>Monthly<option>Yearly</select></label></p>
<p><label><input type=checkbox name=rules> I have read the house rules</label></p><button>Join now</button></form>
<div style="height:900px"></div><p>Opening hours: 7 to 22</p></body>"""


class Site(http.server.BaseHTTPRequestHandler):
    def answer(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self): self.answer(PAGE)

    def do_POST(self):
        posted.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
        self.answer(b"<title>Welcome</title><h1>Welcome to Sunny Gym</h1>")

    def log_message(self, *a): pass


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


class Script:
    model, check_steers = "script", False
    def __init__(self): self.acts = []
    def plan_checks(self, goal, files=None): return [], 0.0
    def judge(self, words, action): return True, "", 0.0

    def decide(self, obs, img=None):
        act = self.acts.pop(0) if self.acts else {"action": "done", "summary": "end"}
        return act(obs) if callable(act) else act, 0.0, ""


def num(obs, text):
    """The number of the element with this text."""
    return int(next(ln for ln in obs.splitlines() if ln.startswith("[") and text in ln).split("]")[0][1:])


sb = Sandbox("dr", 76, kind="wayland").start(fresh=True)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=srv.serve_forever, daemon=True).start()
try:
    real = os.environ.get("TANDEM_MODEL")
    brain = make_brain(real) if real else Script()
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from tandem import vision
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    from tandem.overlay import Overlay
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop().start()
    ov = Overlay()
    b.own_pids.add(ov.p.pid)
    ov.ready.wait(5)
    sb.launch("chrome", f"http://127.0.0.1:{srv.server_address[1]}/", "--window-size=900,640")
    t0 = time.time()
    while time.time() - t0 < 30 and not any(e.name == "Join now" for e in b.snapshot()):
        time.sleep(0.5)
    time.sleep(1)

    def see(tag=None):
        f = b.frame()[0].astype(int)
        if shots and tag:
            vision.save_png(b.frame()[0], shots / f"draw-{tag}.png")
        hit = False
        for c in COLORS.values():    # the model may choose any of them
            r, g, bl = (int(c[i:i + 2], 16) for i in (1, 3, 5))
            hit = hit | ((abs(f[..., 0] - r) < 40) & (abs(f[..., 1] - g) < 40) & (abs(f[..., 2] - bl) < 45))
        return hit

    def around(m, box, pad=34):
        x, y, w, h = (int(v) for v in box)
        return int(m[max(0, y - pad):y + h + pad, max(0, x - pad):x + w + pad].sum())

    def agent(goal):
        marks = []
        a = Agent(b, brain, home=str(sb.home), launcher=None, options=Options(speed="default", max_steps=14), on_confirm=lambda d, act: True,
                  on_status=lambda s, t="": t and print(f"   [{s}] {t}", flush=True))
        a.on_marks = lambda m, moved: (marks.append(m), ov.send(marks=m, moved=moved))
        out = {}
        th = threading.Thread(target=lambda: out.update(a.run(goal)), daemon=True)
        return a, marks, out, th

    # ---- the second drawing must let clicks through as well (it once took every click on the desktop) ----
    rules = {e.name: e for e in b.snapshot()}["I have read the house rules"]
    for n in (1, 2, 3):
        ov.send(marks=[{"shape": "box", "box": list(rules.box), "note": "here"}])
        time.sleep(0.7)
        b.click(*rules.center)
        time.sleep(0.6)
        on = "checked" in {e.name: e for e in b.snapshot()}["I have read the house rules"].states
        check(f"drawing {n}: the click reaches the page", on == (n % 2 == 1), on)
        ov.send(marks=[])
        time.sleep(0.4)
    b.click(*rules.center)
    time.sleep(0.5)

    # ---- pointing things out ----
    was = see()
    if not real:
        brain.acts = [lambda obs: {"action": "show", "marks": [{"shape": "circle", "id": num(obs, "Join now"), "note": "This sends the form", "number": 2},
                                                              {"shape": "box", "id": num(obs, "entry 'Full name'"), "note": "Your name goes here first", "number": 1}]},
                      {"action": "done", "summary": "Fill in the name, then press Join now."}]
    a, marks, out, th = agent("Where do I join on this page? Mark the button and the field for my name.")
    t = time.time()
    th.start()
    th.join(180)
    time.sleep(0.8)
    m = see("point") & ~was
    el = {e.name: e for e in b.snapshot()}
    check("it drew and did nothing else", out.get("status", "").startswith("done") and not posted, (out.get("status"), out.get("summary"), f"{time.time() - t:.0f} s"))
    print("   marks:", marks[0] if marks else None)
    check("there is a mark at the button", around(m, el["Join now"].box) > 150, around(m, el["Join now"].box))
    check("and one at the name field", around(m, el["Full name"].box) > 150, around(m, el["Full name"].box))
    stop = threading.Event()
    f = threading.Thread(target=a.follow_marks, args=(stop,), daemon=True)
    f.start()
    b.scroll(600, 500, 2)
    time.sleep(2.0)
    moved = {e.name: e for e in b.snapshot()}["Join now"]
    m = see("scrolled") & ~was
    check("the mark moves along when the page scrolls", moved.box[1] < el["Join now"].box[1] - 20 and around(m, moved.box, 24) > 150, (el["Join now"].box, moved.box, around(m, moved.box, 24)))
    b.scroll(600, 500, -5)
    time.sleep(1.2)
    b.click(*el["I have read the house rules"].center)
    time.sleep(0.6)
    check("a click goes through the drawing", "checked" in {e.name: e for e in b.snapshot()}["I have read the house rules"].states)
    b.click(*el["I have read the house rules"].center)
    stop.set()
    f.join(5)
    a.clear_marks()
    time.sleep(0.6)
    check("nothing is left after clearing", (see() & ~was).sum() < 60, int((see() & ~was).sum()))

    # ---- the lesson ----
    if not real:
        brain.acts = [lambda o: {"action": "type", "id": num(o, "entry 'Full name'"), "text": "Sam Rivera", "note": "Type your full name here"}, lambda o: {"action": "choose", "id": num(o, "combo box 'Plan"), "option": "Yearly"},
                      lambda o: {"action": "click", "id": num(o, "check box"), "note": "Tick this after reading the rules"}, lambda o: {"action": "click", "id": num(o, "Join now")},
                      {"action": "done", "summary": "You have joined."}]
    a, marks, out, th = agent("Show me how to join this gym with the yearly plan. My name is Sam Rivera and I have read the house rules.")
    acted, now_step, real_step = [], [], a._teach_step
    a._teach_step = lambda act, target, n, care="": (now_step.append((act, target)), real_step(act, target, n, care))[1]

    def somebody():
        """The user at the desk: does what is drawn, a moment later."""
        done = 0
        while th.is_alive():
            time.sleep(0.2)
            if len(marks) > done and marks[-1] and marks[-1][0].get("box") and marks[-1][0].get("number", 0) > len(acted):
                done = len(marks)
                mark = marks[-1][0]
                time.sleep(1.5)
                see(f"lesson-{mark['number']}")
                x, y, w, h = mark["box"]
                e = now_step[-1][1]   # only one thread may read the screen, and that is OpenView's
                acted.append((e.role if e else None, e.name if e else None, mark["note"]))
                b.click(x + w / 2, y + h / 2)
                time.sleep(0.5)
                if e is not None and e.role == "entry":
                    b.type_text("Sam Rivera")
                elif e is not None and e.role == "combo box":
                    b.type_text("Yearly")
                    b.key("Return")
    t = time.time()
    th.start()
    threading.Thread(target=somebody, daemon=True).start()
    th.join(400)
    print("   steps:", acted)
    check("the lesson reached its end", out.get("status", "").startswith("done"), (out.get("status"), out.get("summary"), f"{time.time() - t:.0f} s"))
    check("the user did it, with the right values", posted and "name=Sam+Rivera" in posted[-1] and "plan=Yearly" in posted[-1], posted)
    check("every step was drawn once and nothing is left", marks and marks[-1] == [] and 3 <= len(acted) <= 6, len(acted))
    # ---- the model's picture ----
    ov.send(marks=[{"shape": "box", "box": [300, 300, 300, 200], "note": "for the user only"}])
    time.sleep(1)
    here = int((see() & ~was).sum())
    b.add_overlay(ov.p.pid)
    time.sleep(1)
    f = b.frame()[0]
    check("pictures leave the drawings out", b.overlay_hidden and here > 500 and (see("hidden") & ~was).sum() < 60, (b.overlay_hidden, here, int((see() & ~was).sum())))
    ov.send(marks=[])
    time.sleep(0.5)
    ov.send(marks=[{"shape": "box", "box": [300, 300, 300, 200], "note": "for the user only"}])
    time.sleep(1)
    check("also when they come up again", (see() & ~was).sum() < 60, int((see() & ~was).sum()))
    ov.close()
    b.stop()
except Exception:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    ok.append(False)
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed", flush=True)
os._exit(0 if all(ok) else 1)
