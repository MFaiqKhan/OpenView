"""OpenView in the user's own Chrome: the question, the open tab, a new tab, another profile, and a browser it cannot read.
Run behind the wall: scripts/contained.sh -- dbus-run-session -- .venv/bin/python tests/own_chrome.py [shots_dir]"""
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if shots:
    shots.mkdir(parents=True, exist_ok=True)
sb = Sandbox("own", 72, kind="wayland").start(fresh=True)
ok, got = [], []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if "favicon" not in self.path:
            got.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        name = self.path.strip("/").replace("/", " ") or "home"
        self.wfile.write(f"<title>Page {name}</title><h1>This is {name}</h1><input aria-label=City><button>Save {name}</button>".encode())

    def log_message(self, *a): pass


class Script:
    """A model that does what the test says."""
    model, check_steers = "script", False

    def __init__(self, *acts): self.acts, self.seen = list(acts), []
    def plan_checks(self, goal, files=None): self.files = files; return [], 0.0

    def decide(self, obs, img=None):
        self.seen.append(obs)
        return (self.acts.pop(0) if self.acts else {"action": "done", "summary": "end"}), 0.0, ""

    def judge(self, words, action): return True, "", 0.0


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
    os.environ["TANDEM_EYES"] = "off"   # this test is about a browser that cannot be read at all; tests/sight.py reads it from its picture
    subprocess.run(["gdbus", "call", "--session", "--dest", "org.a11y.Bus", "--object-path", "/org/a11y/bus", "--method",
                    "org.freedesktop.DBus.Properties.Set", "org.a11y.Status", "IsEnabled", "<false>"], env=os.environ, capture_output=True)
    from tandem import vision
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    from tandem.launcher import DATA, DesktopLauncher
    from tandem.own_browser import profiles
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
    def tandem_chromes():
        found = []
        for p in filter(str.isdigit, os.listdir("/proc")):
            try:
                found += [p] * ("browser-profile-chrome" in Path(f"/proc/{p}/cmdline").read_text(errors="ignore"))
            except OSError:      # it ended in the meantime
                pass
        return found

    def task(goal, *acts, launch, yes=True, hide=()):
        asked = []
        brain = Script(*acts)
        a = Agent(b, brain, home=str(sb.home), launcher=launch, options=Options(speed="fast", blackout_pids=list(hide)),
                  on_confirm=lambda d, act: asked.append((d.category, act.get("app"))) or yes)
        r = a.run(goal)
        return r, brain, asked, [s.get("outcome") for s in r["steps_detail"] if s.get("outcome")]

    user = user_chrome(URL + "/bank")
    check("the user's Chrome is open", wait(lambda: any("Page bank" in t for t in titles())), titles())
    user_chrome("--new-window", URL + "/mine")
    wait(lambda: any("Page mine" in t for t in titles()))
    time.sleep(1.5)
    pids = sorted({w["pid"] for w in b.windows()})
    check("both windows belong to one program", len(b.windows()) == 2 and pids == [user.pid], [(w["title"], w["pid"]) for w in b.windows()])
    front = b.active_window()["id"]

    launch = DesktopLauncher(None, log=sb.dir / "apps.log")
    r, brain, asked, said = task("open google chrome tab and go to my page", {"action": "open_app", "app": "chrome", "text": URL + "/one"}, launch=launch, hide=pids)
    check("it asks once whether it may use the user's Chrome", asked == [("own-browser", "your own Chrome")], asked)
    check("the page opens in the user's Chrome, in the window that was on top", "Page one" in b.active_window()["title"] and b.active_window()["id"] == front, said)
    check("no second Chrome was started", not tandem_chromes())
    check("the user's other Chrome window stays hidden from the model", not any("bank" in s for s in brain.seen) and "Page one" in brain.seen[-1])
    check("a web task sends no file names", brain.files == [] and not any("ALL FILES" in s for s in brain.seen))
    check("it knows that it cannot read this Chrome", launch.blind and "cannot be read" in said[0] and "cannot be read" in brain.seen[-1])
    b.key("ctrl+w")
    check("the page was a new tab: the old one is still there", wait(lambda: "Page mine" in b.active_window()["title"], 5), b.active_window()["title"])

    n = len(got)
    r, brain, asked, said = task("no, you need to open the current google tab right?", {"action": "open_app", "app": "chrome", "text": URL + "/two/deep"}, launch=launch, hide=pids)
    check("the second time it does not ask again", asked == [])
    check("'the current tab' is the tab that was open", "in the tab that was open" in said[0] and "Page two deep" in b.active_window()["title"], said)
    b.key("alt+Left")
    check("the old page is one step back in that tab", wait(lambda: "Page mine" in b.active_window()["title"], 5), b.active_window()["title"])
    r, brain, asked, said = task("go there in my open chrome tab", {"action": "open_app", "app": "browser", "text": URL + "/two"}, launch=launch, hide=pids)
    check("the browser does not complete the address to an older page", got[-1] == "/two" and "Page two" in b.active_window()["title"], got[n:])
    r, brain, asked, said = task("write hello on my current tab in chrome", {"action": "type", "text": "hello"}, {"action": "key", "keys": "Return"},
                                 {"action": "click", "x": 500, "y": 500}, launch=launch, hide=pids)
    check("it never types, presses or clicks blindly there", len(said) == 3 and all(s.startswith("NOT done") for s in said), said)

    have = profiles("chrome")
    user_chrome("--profile-directory=Profile 2", URL + "/work")
    wait(lambda: any("Page work" in t for t in titles()))
    time.sleep(2)
    local = sb.home / ".config/google-chrome/Local State"
    check("the profiles are found", wait(lambda: len(profiles("chrome")) == 2, 10), profiles("chrome"))
    b.focus_window("", wid=front)
    name = profiles("chrome").get("Profile 2", ["?"])[0]
    r, brain, asked, said = task(f"open chrome with my profile {name} and go to my page", {"action": "open_app", "app": "chrome", "text": URL + "/three"}, launch=launch, hide=pids)
    w = b.active_window()
    check("a named profile opens the page in its own window", "Page three" in w["title"] and w["id"] != front, (name, said, w["title"]))

    r, brain, asked, said = task("open chrome and go to my page", {"action": "open_app", "app": "chrome", "text": URL + "/four"},
                                 launch=DesktopLauncher(None, log=sb.dir / "apps.log"), yes=False, hide=pids)
    check("after a no it opens a separate, empty Chrome", len(asked) == 1 and tandem_chromes() and "Page four" in b.active_window()["title"], said)
    check("and nothing of the user's Chrome was shown to the model", not any(x in s for s in brain.seen for x in ("bank", "mine", "Page two", "Page three")))
    if shots:
        vision.save_png(b.frame()[0], shots / "separate.png")

    b.focus_window("", wid=front)
    b.key("ctrl+t")
    time.sleep(0.5)
    b.type_text(URL + "/keep")
    b.key("Return")
    wait(lambda: "Page keep" in b.active_window()["title"])
    time.sleep(3)
    user.terminate()   # the user quits Chrome, as OpenView asked
    user.wait(15)
    time.sleep(1.5)
    n = len(got)
    launch.restore = True
    r, brain, asked, said = task("open my chrome", {"action": "open_app", "app": "chrome"}, launch=launch, hide=pids)
    check("a Chrome that OpenView starts can be read", not launch.blind and brain.seen[-1].count("[") > 8 and "cannot be read" not in brain.seen[-1], said)
    check("it starts with the profile used last, not with the list of profiles", "Google Chrome" not in titles() and not any("Person 1" in s for s in brain.seen), titles())
    check("its tabs came back", "/keep" in got[n:] or "Page keep" in brain.seen[-1] or any("Page keep" in t for t in titles()), (got[n:], titles()))
    came = [x for x in ("Page bank", "Page keep") if any(x in t for t in titles())]
    check("the other window is hidden after the restart too", len(came) == 2 and sum(any(x in s for s in brain.seen) for x in came) == 1, came)
    check("the name of the profile does not reach the model", not any("Your Chrome" in s for s in brain.seen))
    r, brain, asked, said = task("go to my page in my current tab in chrome", {"action": "open_app", "app": "chrome", "text": URL + "/five"}, launch=launch, hide=pids)
    check("the page can be read now", "Save five" in brain.seen[-1], said)
    if shots:
        vision.save_png(b.frame()[0], shots / "own.png")
    # ---- accessibility switched on for the desktop, and then a Chrome that the user starts, without any special switch ----
    a11y_on = lambda on: subprocess.run(["gdbus", "call", "--session", "--dest", "org.a11y.Bus", "--object-path", "/org/a11y/bus", "--method",  # noqa: E731
                                         "org.freedesktop.DBus.Properties.Set", "org.a11y.Status", "IsEnabled", f"<{on}>"], env=os.environ, capture_output=True)
    for p in {w["pid"] for w in b.windows()}:
        os.kill(p, 15)
    wait(lambda: not b.windows(), 15)
    time.sleep(1.5)
    a11y_on("true")
    (conf / "google-chrome/Default/Sessions").exists() and subprocess.run(["rm", "-r", str(conf / "google-chrome/Default/Sessions")])
    user = user_chrome(URL + "/bank2")
    wait(lambda: any("Page bank2" in t for t in titles()))
    user_chrome("--new-window", URL + "/town")
    wait(lambda: "Page town" in (b.active_window() or {}).get("title", ""))
    time.sleep(2)
    pids = sorted({w["pid"] for w in b.windows()})
    n0 = len([e for e in b.snapshot() if e.name and e.role not in ("frame", "document web")])
    check("nothing in this Chrome can be read before it is asked", n0 < 4, n0)

    class Writes(Script):
        def decide(self, obs, img=None):
            hit = next((x for x in obs.splitlines() if "'City'" in x and "entry" in x), None)
            if hit and not self.seen:
                self.acts.insert(0, {"action": "type", "id": int(hit.split("]")[0].strip(" [")), "text": "Lahore"})
            return super().decide(obs, img)
    brain, t0 = Writes(), time.time()
    a = Agent(b, brain, home=str(sb.home), launcher=DesktopLauncher(None, log=sb.dir / "apps.log"), options=Options(speed="fast", blackout_pids=pids), on_confirm=lambda d, act: True)
    r = a.run("write Lahore into the city field on my current tab in chrome")
    said = [s.get("outcome") for s in r["steps_detail"] if s.get("outcome")]
    city = next((e for e in b.snapshot() if e.name == "City" and e.role == "entry" and "town" in e.win), None)
    check("a Chrome the user started can be read without a restart", "Save town" in brain.seen[0] and "cannot be read" not in brain.seen[0], f"{time.time() - t0:.1f}s for the whole task, {said}")
    check("and OpenView types into its page", city is not None and city.value == "Lahore", said)
    check("the user's other window stays hidden", not any("bank2" in s for s in brain.seen))
    b.stop()
except Exception:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    ok.append(False)
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed", flush=True)
os._exit(0 if all(ok) else 1)
