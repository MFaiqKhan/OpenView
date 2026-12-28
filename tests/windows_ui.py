"""OpenView's own windows on Windows (tandem/ui_tk.py), and the app around them: one copy, "show", quit, start at sign-in, the Start menu.

Works with settings in a new folder; the user's own are not touched. Run: python tests/windows_ui.py [folder for pictures]"""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

BASE = Path(tempfile.mkdtemp(prefix="openview-ui-"))
os.environ.update(APPDATA=str(BASE / "roaming"), LOCALAPPDATA=str(BASE / "local"), TANDEM_DATA=str(BASE / "data"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem import app, ui_tk  # noqa: E402

shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if shots:
    shots.mkdir(parents=True, exist_ok=True)
bad = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name, extra if not cond else "", flush=True)
    if not cond:
        bad.append(name)
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::error title=windows_ui::FAIL {name} {str(extra)[-400:]}", flush=True)


def turn(w, until=lambda: False, seconds=0.5):
    """Let the window work for a moment."""
    t0 = time.time()
    while time.time() - t0 < seconds and not until():
        w.update()
        time.sleep(0.02)
    return until()


def shot(w, tag):
    turn(w, seconds=0.6)
    if shots:
        from PIL import ImageGrab
        x, y = w.winfo_rootx(), w.winfo_rooty()
        ImageGrab.grab((x - 4, y - 30, x + w.winfo_width() + 4, y + w.winfo_height() + 4)).save(shots / f"ui-{tag}.png")


def inside(w):
    """Nothing is wider or higher than the screen."""
    return w.winfo_reqwidth() <= w.winfo_screenwidth() and w.winfo_reqheight() <= w.winfo_screenheight()


class Model(http.server.BaseHTTPRequestHandler):
    """A model service on this computer that knows one key."""
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        good = self.headers.get("Authorization") == "Bearer right-key-123456"
        body = json.dumps({"choices": [{"message": {"role": "assistant", "content": '{"ok": true, "answer": "ok"}'}, "finish_reason": "stop"}]} if good else
                          {"error": {"message": "invalid api key"}}).encode()
        self.send_response(200 if good else 401)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a): pass


check("settings go into the test's own folder", str(app.SETTINGS).startswith(str(BASE)), app.SETTINGS)

# ---------- the first start ----------
launched = []
app.launch = lambda *a: launched.append(a)
w = ui_tk.welcome_window(run=False)
shot(w, "welcome")
check("welcome: fits on the screen", inside(w), (w.winfo_reqwidth(), w.winfo_reqheight()))
check("welcome: without a model it says so", w.parts["start"]["text"] == "Start without a model")
w.parts["login"].value = True
w.parts["start"].invoke()
s = app.load()
check("welcome: Start saves, and without a service only local commands", w.out == [0] and s["welcomed"] and s["model"] == "none" and s["start_at_login"], s)
check("welcome is not shown again", not app._greet())

# ---------- start at sign-in ----------
if sys.platform == "win32":
    import winreg

    def at_login():
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                return winreg.QueryValueEx(k, "OpenView")[0]
        except OSError:
            return ""
    check("start at sign-in is switched on", "tandem.cli app" in at_login(), at_login())
    app.save({**s, "start_at_login": False})
    check("and off again", at_login() == "")

# ---------- a model service ----------
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
threading.Thread(target=srv.serve_forever, daemon=True).start()
w = ui_tk.service_window(run=False)
p = w.parts
shot(w, "service")
check("service: fits on the screen", inside(w))
said = lambda: p["status"]["text"]                                         # noqa: E731
p["which"].current([v for v, _ in p["which"].choices].index("custom"))
p["changed"]()
p["url"].insert(0, f"http://127.0.0.1:{srv.server_address[1]}/v1")
p["key"].insert(0, "wrong-key-123456")
p["model"].set("little-model")
p["save"].invoke()
turn(w, lambda: "Not saved" in said(), 20)
check("service: a wrong key is said and not saved", "Not saved" in said() and not app.service_names(), said())
p["key"].delete(0, "end")
p["key"].insert(0, "right-key-123456")
p["save"].invoke()
turn(w, lambda: said().startswith("Saved"), 20)
check("service: the right key is saved and used first", said().startswith("Saved") and app.load()["model"] == "cloud" and app.load()["service"] in app.service_names(),
      (said(), app.service_names()))
check("service: the key is not in the settings file", "right-key" not in app.SETTINGS.read_text(encoding="utf-8"))
shot(w, "service-saved")
w.destroy()

# ---------- settings ----------
w = ui_tk.settings_window(run=False)
for i in range(4):
    w.tabs.select(i)
    shot(w, f"settings-{i + 1}")
check("settings: fits on the screen", inside(w), (w.winfo_reqwidth(), w.winfo_reqheight()))
c = w.parts["access"]
c.current(1)
c.event_generate("<<ComboboxSelected>>")
turn(w)
check("settings: a choice is saved at once", app.load()["access"] == "normal" and app.load()["trust_my_words"], app.load()["access"])
check("settings: the model stays as it was", app.load()["model"] == "cloud" and app.load()["service"], app.load())
w.destroy()

# ---------- what changed, and the phone ----------
w = ui_tk.changes_window(run=False)
shot(w, "changes")
w.destroy()
try:
    import cryptography  # noqa: F401
    import segno  # noqa: F401
    w = ui_tk.phone_window(run=False)
    shot(w, "phone")
    check("phone: the code is drawn", w.code.width() > 100 and inside(w))
    w.destroy()
except ImportError:
    print("skip  phone: segno or cryptography is not installed here")
w = ui_tk.notice("OpenView is already running.", 5, run=False)
shot(w, "notice")
w.destroy()

# ---------- the app itself: started without a black window ----------
del app.launch
import importlib  # noqa: E402
importlib.reload(app)
app.save({**app.load(), "model": "none", "speak": False, "browser": "separate", "welcomed": True})
say = lambda: app.LOG.read_text(encoding="utf-8", errors="replace") if app.LOG.exists() else ""          # noqa: E731


def wait(what, seconds):
    t0 = time.time()
    while time.time() - t0 < seconds and not what():
        time.sleep(0.2)
    return what()


quiet = app._quiet_python() if sys.platform == "win32" else sys.executable
subprocess.Popen([quiet, "-m", "tandem.cli", "app"], cwd=app.ROOT)
check("the app starts and gets ready", wait(lambda: "Ready." in say(), 90), say()[-1500:])
pid = app.running_pid()
check("it is known as the running copy", pid and pid > 0, pid)
r = subprocess.run([sys.executable, "-m", "tandem.cli", "app"], cwd=app.ROOT, capture_output=True, text=True, timeout=60)
check("a second start only shows the first one", "already running" in r.stdout + say() and app.running_pid() == pid, r.stdout + r.stderr)
check("the running copy took the message", wait(lambda: not app._asked().exists(), 5))
t0 = time.time()
check("openview quit closes it in order", app.quit_running() == "OpenView is closed." and app.running_pid() is None, f"{time.time() - t0:.1f} s")
print(f"   closed after {time.time() - t0:.1f} s")
if sys.platform == "win32":
    link = app._windows_shortcut(BASE / "menu/OpenView.lnk")
    check("the Start menu entry is made", link.exists() and link.stat().st_size > 300)
print("ALL PASS" if not bad else f"{len(bad)} FAILED: {bad}")
os._exit(bool(bad))
