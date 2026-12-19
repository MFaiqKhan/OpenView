"""A window that does not tell what is in it, read from its picture: the user's own Chrome, started without accessibility.
Run behind the wall: scripts/contained.sh -- dbus-run-session -- .venv/bin/python tests/sight.py [shots_dir]
With the small vision model in Ollama (port 11436) it also looks for a thing without words."""
import http.server
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
sb = Sandbox("sight", 79, kind="wayland").start(fresh=True)
ok, posted, gear = [], [], []
PAGE = """<title>Page %s</title><body style="font:17px sans-serif;margin:30px;width:760px"><h1>Sunny Gym %s</h1>
<div style="float:right"><svg onclick="fetch('/gear')" width=34 height=34 viewBox="0 0 24 24"><path fill="#555" d="M19.4 13a7.5 7.5 0 0 0 0-2l2.1-1.6-2-3.5-2.5 1a7.6 7.6 0 0 0-1.7-1L15 3.2h-4l-.4 2.700a7.600 7.600 0 0 0-1.700 1l-2.500-1-2 3.500L6.600 11a7.500 7.500 0 0 0 0 2l-2.100 1.600 2 3.500 2.500-1a7.600 7.600 0 0 0 1.700 1l.400 2.700h4l.400-2.700a7.600 7.600 0 0 0 1.700-1l2.500 1 2-3.500zM13 15.500a3.500 3.500 0 1 1 0-7 3.500 3.500 0 0 1 0 7z"/></svg></div>
<p>Monthly plan: 25 euro. Yearly plan: 240 euro.</p>
<form method=post><p><label>Full name <input name=name style="font-size:17px"></label></p>
<p><label><input type=checkbox name=rules> I have read the house rules</label></p><button style="font-size:17px">Join now</button></form>
<p>Opening hours: 7 to 22. The trainer today is Marta.</p></body>"""


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


class Site(http.server.BaseHTTPRequestHandler):
    def answer(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        if self.path == "/gear":
            gear.append(1)
        name = self.path.strip("/") or "home"
        self.answer(PAGE % (name, name))

    def do_POST(self):
        posted.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
        self.answer("<title>Welcome</title><h1>Welcome to Sunny Gym</h1>")

    def log_message(self, *a): pass


class Script:
    model, check_steers = "script", False

    def __init__(self, *acts): self.acts, self.seen = list(acts), []
    def plan_checks(self, goal, files=None): return [], 0.0

    def decide(self, obs, img=None):
        self.seen.append(obs)
        act = self.acts.pop(0) if self.acts else {"action": "done", "summary": "end"}
        return act(obs) if callable(act) else act, 0.0, ""

    def judge(self, words, action): return True, "", 0.0


def num(obs, text):
    return int(next(ln for ln in obs.splitlines() if ln.startswith("[") and text in ln).split("]")[0][1:])


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}"
user = None
try:
    # like the user's programs: no accessibility switched on for them
    plain = {k: v for k, v in sb.app_env("plain").items() if k not in ("GNOME_ACCESSIBILITY", "QT_LINUX_ACCESSIBILITY_ALWAYS_ON")}
    os.environ.update({k: plain[k] for k in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE") if k in plain})
    os.environ["HOME"] = str(sb.home)
    os.environ.update(sb.a11y_env())
    subprocess.run(["gdbus", "call", "--session", "--dest", "org.a11y.Bus", "--object-path", "/org/a11y/bus", "--method",
                    "org.freedesktop.DBus.Properties.Set", "org.a11y.Status", "IsEnabled", "<false>"], env=os.environ, capture_output=True)
    from tandem import vision
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    from tandem.launcher import DATA, DesktopLauncher
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    assert str(DATA).startswith(str(sb.home)), DATA
    b = wayland.WaylandDesktop().start()
    log = open(sb.dir / "user-chrome.log", "a")
    conf = sb.home / ".config"      # a user who is past Chrome's first start, without a password store in this test desktop
    (conf / "google-chrome").mkdir(parents=True, exist_ok=True)
    (conf / "google-chrome/First Run").touch()
    (conf / "chrome-flags.conf").write_text("--password-store=basic\n--ozone-platform=wayland\n--no-default-browser-check\n")

    def user_chrome(*args):
        return subprocess.Popen(["google-chrome-stable", *args], env=plain, cwd=sb.home, stdout=log, stderr=log, start_new_session=True)

    def wait(cond, limit=20.0):
        t0 = time.time()
        while time.time() - t0 < limit:
            if cond():
                return True
            time.sleep(0.2)
        return False

    def titles(): return [w["title"] for w in b.windows()]
    def tandem_chromes(): return [p for p in os.listdir("/proc") if p.isdigit() and "browser-profile-chrome" in Path(f"/proc/{p}/cmdline").read_text(errors="ignore")]

    def task(goal, *acts, launch, yes=True, hide=()):
        asked = []
        brain = Script(*acts)
        a = Agent(b, brain, home=str(sb.home), launcher=launch, options=Options(speed="fast", blackout_pids=list(hide)),
                  on_confirm=lambda d, act: asked.append((d.category, act.get("app"))) or (yes(d.category) if callable(yes) else yes))
        r = a.run(goal)
        return r, brain, asked, [s.get("outcome") for s in r["steps_detail"] if s.get("outcome")]

    user = user_chrome(URL + "/bank")
    check("the user's Chrome is open", wait(lambda: any("Page bank" in t for t in titles())), titles())
    user_chrome("--new-window", URL + "/mine")
    wait(lambda: any("Page mine" in t for t in titles()))
    time.sleep(1.5)
    pids = sorted({w["pid"] for w in b.windows()})
    check("both windows belong to one program", len(b.windows()) == 2 and pids == [user.pid], [(w["title"], w["pid"]) for w in b.windows()])

    launch = DesktopLauncher(None, log=sb.dir / "apps.log")
    from tandem.eyes import shared
    eyes = shared()
    check("the reader is installed", eyes.can_read())
    b.focus_window("", wid=b.active_window()["id"])
    r, brain, asked, said = task("what does the yearly plan cost on my current tab in chrome?", {"action": "done", "summary": "240 euro"}, launch=launch, hide=pids)
    obs = brain.seen[-1]
    check("the words of the open tab reach the model", all(x in obs for x in ("READ FROM THE PICTURE", "Yearly plan: 240 euro", "Full name", "Join now", "Marta")), f"{eyes.reader.seconds:.2f} s to read it")
    check("nothing of the user's other window does", "bank" not in obs, [ln for ln in obs.splitlines() if "bank" in ln][:3])
    t0 = time.time()
    r, brain, asked, said = task("join the gym on my current tab in chrome. My name is Sam Rivera and I have read the rules",
                                 lambda o: {"action": "click", "id": num(o, "Full name")}, {"action": "type", "text": "Sam Rivera"},
                                 lambda o: {"action": "click", "id": num(o, "house rules")}, lambda o: {"action": "click", "id": num(o, "Join now")}, launch=launch, hide=pids)
    if shots:
        vision.save_png(b.frame()[0], shots / "sight.png")
    check("it fills in the form and sends it", posted == ["name=Sam+Rivera&rules=on"], (posted, said, f"{time.time() - t0:.1f} s"))
    check("the typed name was read back from the picture", any("Sam Rivera" in ln for s in brain.seen[2:] for ln in s.splitlines() if ln.startswith("[")))
    check("it asked once, before sending", [c for c, _ in asked] == ["send"], asked)
    b.key("alt+Left")
    wait(lambda: "Page mine" in b.active_window()["title"], 5)
    time.sleep(1)
    n = len(posted)
    t0 = time.time()
    r, brain, asked, said = task("click Join now", launch=launch, hide=pids)
    check("'click Join now' works without the model", r["status"] == "done-quick" and len(posted) > n and not brain.seen, (r["status"], f"{time.time() - t0:.1f} s"))
    b.key("alt+Left")
    wait(lambda: "Page mine" in b.active_window()["title"], 5)
    time.sleep(1)
    if eyes.can_find():
        r, brain, asked, said = task("open the settings on my current tab in chrome", {"action": "click", "look": "the gear icon"}, launch=launch, hide=pids)
        check("a thing without words is found by its description", len(gear) == 1, (said, f"{eyes.finder.seconds:.1f} s to find it", asked))
        r, brain, asked, said = task("what is on my current tab in chrome", {"action": "click", "look": "the Join now button"}, launch=launch, hide=pids)
        check("a button found that way is known by its own words", said == ["clicked seen text 'Join now'"], said)
    else:
        print("SKIP finding a thing without words: the vision model is not there", flush=True)
    b.stop()
except Exception:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    ok.append(False)
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed", flush=True)
os._exit(0 if all(ok) else 1)
