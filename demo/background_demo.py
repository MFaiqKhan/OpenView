"""Demo film of --background, made from tests/background_live.py: scripted steps instead of a model, a program plays the person.

Live test, inside the wall: --background leaves the user's pointer and keyboard alone.

Desktop A (a headless KWin) plays the user's own desktop, with a window that writes down every key and click it
gets. OpenView runs a task with --background from inside A's session, the way a user starts it: it opens a page in
a desktop of its own, clicks a button there and types into a field. The page reports what it received.
Checked: the page got the click and the text; A's window got nothing; A's pointer never moved; the island showed
up on A with its live picture.
Run: scripts/contained.sh -- .venv/bin/python tests/background_live.py"""
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CHILD = r'''
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
from tandem import background
from tandem.agent import Options

class Script:
    """Open the page, press its button, type into its field, done. Finds the ids by name, as a model would."""
    model, check_steers, series = "script", False, False
    def __init__(self, url): self.url, self.n = url, 0
    def plan_checks(self, goal, files=None): return [], 0.0
    def judge(self, words, action): return True, "", 0.0
    def addressed(self, goal, heard): return False
    def warm(self): pass
    PLAN = [("type", "'Name'", "Lucia Moretti"), ("type", "'Guests'", "4"), ("type", "'Date'", "Saturday"), ("type", "'Time'", "20:00"), ("click", "'Save draft'", "")]
    step = 0
    def decide(self, obs, img=None):
        self.n += 1
        els = obs.split("ELEMENTS:")[-1].splitlines()
        at = lambda name: next((int(x.split("]")[0].strip(" [")) for x in els if x.strip().startswith("[") and name in x), None)
        if at("'Name'") is None:
            return ({"action": "open_app", "app": "browser", "text": self.url} if self.n < 3 else {"action": "wait"}), 0.0, ""
        if self.step >= len(self.PLAN):
            return {"action": "done", "summary": "Filled in and saved as a draft"}, 0.0, ""
        time.sleep(0.9)
        what, name, text = self.PLAN[self.step]; self.step += 1
        return {"action": what, "id": at(name), **({"text": text} if text else {})}, 0.0, ""

import threading
from PIL import Image
began = background.Preview.__init__
def filmed(self, backend, *a, **k):
    began(self, backend, *a, **k)
    def film():
        n = 0
        while True:
            try:
                Image.fromarray(backend.frame()[0]).save(f"{sys.argv[3]}/{n:04d}-{time.time():.2f}.jpg", quality=92); n += 1
            except Exception: pass
            time.sleep(0.06)
    threading.Thread(target=film, daemon=True).start()
background.Preview.__init__ = filmed
home = os.environ["HOME"]
r = background.run("fill in the booking for Lucia Moretti, 4 guests, Saturday at 20:00, and save the draft", Script(sys.argv[2]),
                   Options(mode="drive", done_check=False, max_steps=16, hard_steps=16), dict(os.environ),
                   [os.path.join(home, "Documents")], home=home, on_status=lambda s, t="": print(f"[{time.strftime('%X')}] [{s}] {t}", flush=True))
print("RESULT " + json.dumps({k: r.get(k) for k in ("status", "summary", "background", "steps")}), flush=True)
'''
TYPIST = r'''
import sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
out = sys.argv[1]
w = Gtk.Window(title="The user's own work")
from gi.repository import GLib, Gdk
css = Gtk.CssProvider(); css.load_from_data(b"textview{font:22px 'Noto Serif'} textview text{background:#fff;color:#222}")
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 800)
e = Gtk.TextView(left_margin=90, top_margin=120, right_margin=90, wrap_mode=2)
TEXT = """Dear Anna,

thank you for the lovely weekend. The children still talk about the lake, and about your dog, who is clearly the best swimmer of us all.

We would love to have you here in the spring. The garden is at its best in May, and the guest room is finally free of boxes.
"""
i = [0]
def more():
    e.get_buffer().insert_at_cursor(TEXT[i[0]]); i[0] += 1
    return i[0] < len(TEXT)
GLib.timeout_add(85, more)
w.set_title("Letter to Anna")
w.add(e)
w.maximize()
w.show_all()
Gtk.main()
'''
PAGE = (ROOT / "demo/site/table.html").read_bytes().replace(b' value="2"', b'').replace(b' value="Friday"', b'').replace(b' value="19:00"', b'').replace(b"</html>", b"<script>const say=(k,v)=>fetch('/e',{method:'POST',body:JSON.stringify({k,v}),keepalive:true});addEventListener('click',()=>say('click',''));addEventListener('input',e=>say('input',e.target.value))</script></html>")
events = []


class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def answer(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self): self.answer(PAGE)

    def do_POST(self):
        events.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.answer(b"")

    def log_message(self, *a): pass


ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


from tandem.sandbox import Sandbox  # noqa: E402

front = Sandbox("bgfront", 78, kind="wayland").start(fresh=True)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=srv.serve_forever, daemon=True).start()
code = 1
try:
    os.environ.update(front.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(front.home / ".local/share")
    from tandem.backends import wayland
    wayland.STATE_DIR = front.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    a = wayland.WaylandDesktop().start()
    log = front.dir / "typist.txt"
    log.write_text("")
    (front.dir / "typist.py").write_text(TYPIST)
    subprocess.Popen([sys.executable, str(front.dir / "typist.py"), str(log)], env=front.app_env("gtk"), cwd=front.home,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    time.sleep(2.5)
    W, H = a.screen_size()
    a.click(W // 2, H // 2)                 # the user's window has the keyboard and the pointer is over it
    time.sleep(0.6)
    log.write_text("")
    cursor0, t0 = tuple(a._cursor), time.time()
    env = front.app_env("plain")             # the user's session, as a terminal in it would have it
    import site
    env.update(HOME=str(front.home), PYTHONPATH=str(ROOT), TANDEM_DATA=str(front.dir / "data"),
               XDG_DATA_HOME=str(front.home / ".local/share"), PYTHONUSERBASE=site.getuserbase())   # the packages stay where they are
    child_log = front.dir / "child.log"
    from PIL import Image
    shots = Path(sys.argv[1]).resolve(); [(shots / d).mkdir(parents=True, exist_ok=True) for d in ("front", "back")]
    child = subprocess.Popen([str(ROOT / ".venv/bin/python"), "-u", "-c", CHILD, str(ROOT), f"http://127.0.0.1:{srv.server_address[1]}/", str(shots / "back")],
                             env=env, stdout=open(child_log, "w"), stderr=subprocess.STDOUT, text=True)
    island = []

    def look_for_island():
        while child.poll() is None:
            for pid in subprocess.run(["pgrep", "-f", "tandem.overlay"], capture_output=True, text=True).stdout.split():
                a.own_pids.add(int(pid))
            if a.overlay_boxes():
                island.append(a.overlay_boxes()[0])
            time.sleep(0.3)
    threading.Thread(target=look_for_island, daemon=True).start()

    def film():
        n = 0
        while child.poll() is None:
            fr = a.frame()[0]
            Image.fromarray(fr).save(shots / "front" / f"{n:04d}-{time.time():.2f}.jpg", quality=92); n += 1
            time.sleep(0.06)
    threading.Thread(target=film, daemon=True).start()
    try:
        child.wait(timeout=150)
    except subprocess.TimeoutExpired:
        child.kill()
        print("the child did not end in time", flush=True)
    out = child_log.read_text()
    t1 = time.time()
    res = next((json.loads(x[7:]) for x in out.splitlines() if x.startswith("RESULT ")), None)
    if res is None:
        print(out[-3000:])
    check("the task ran to its end", res and str(res["status"]).startswith("done"), res)
    check("the page in the background desktop got the click", any(e["k"] == "click" for e in events), events[-5:])
    check("and the text", any(e["k"] == "input" and e["v"] == "Lucia Moretti" for e in events), events[-3:])
    seen = log.read_text()
    check("the user's window got no key, no click and no pointer movement", seen == "", seen[:200])
    foreign = [e for e in list(a._cursor_events) if t0 <= e[0] <= t1]
    check("the user's pointer never moved", tuple(a._cursor) == cursor0 and not foreign, f"{cursor0} -> {a._cursor}, {len(foreign)} reports")
    a.move(W // 3, H // 3)                    # the control: a real movement on A is seen by both watches
    a.move(W // 2 + 40, H // 2 + 40, steps=8, duration=0.2)
    time.sleep(0.8)
    check("(control: a real pointer movement on A is noticed)", "motion" in log.read_text(), log.read_text()[:100])
    check("the island showed up on the user's desktop", bool(island), island[:1])
    check("with a live picture of the background desktop", res and res["background"]["previews"] > 0 and res["background"]["island_preview"],
          res and res["background"])
    a.stop()
    code = 0 if all(ok) else 1
except Exception:  # noqa: BLE001
    import traceback
    traceback.print_exc()
finally:
    front.stop()
    subprocess.run(["pkill", "-f", "tandem/background"], capture_output=True)
print(f"{sum(ok)}/{len(ok)} passed", flush=True)
os._exit(code)
