"""Date and time fields of a web page, real mouse and keys, no model. On a test desktop that is running already:
    python tests/date_fields.py [BROWSER COMMAND ...]
Walled: scripts/contained.sh -- .venv/bin/python tests/date_fields.py --wall [firefox]"""
import http.server
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

ROOT = next(p for p in (Path(__file__).resolve().parent.parent, Path(__file__).resolve().parent) if (p / "tandem").is_dir())
sys.path.insert(0, str(ROOT))
args = sys.argv[1:]
sb = None
if args[:1] == ["--wall"]:
    from tandem.sandbox import Sandbox
    sb = Sandbox("dates", 78, kind="wayland").start(fresh=True)
    os.environ.update(sb.env | sb.a11y_env())
    os.environ["TANDEM_DATA"] = str(sb.dir / "data")
    from tandem.backends.wayland import WaylandDesktop as Desktop
    args = args[1:]
else:
    from tandem.backends.x11desktop import X11Desktop as Desktop
b = Desktop().start()
from tandem.agent import Agent, Options  # noqa: E402
from tandem.brain import Brain  # noqa: E402

posts, bad, prof = [], 0, tempfile.mkdtemp()
PAGE = "<!doctype html><meta charset=utf-8><title>Dates</title><h1>Dates</h1><form method=post action=/send>" + "".join(
    f"<p><label>{n}<br><input type={t} name={k}{f' value={v}' if v else ''}></label></p>" for n, t, k, v in (
        ("Arrival", "date", "d", ""), ("Hour", "time", "t", ""), ("Meeting", "datetime-local", "a", ""), ("Month", "month", "m", ""), ("Born", "date", "b", "2019-04-23"), ("Until", "date", "u", "2020-01-01"),
        ("Name", "text", "n", ""))) + "<p><button>Send</button></p></form>"


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE.encode())

    def do_POST(self):
        posts.append(dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode(), keep_blank_values=True)))
        self.do_GET()


def ok(what, fine, more=""):
    global bad
    bad += not fine
    print("ok  " if fine else "BAD ", what, more, flush=True)


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_port}/"
firefox = args and "firefox" in args[0]
cmd = [*(args or ["google-chrome-stable"]), *(["--profile", prof, "--new-instance"] if firefox else ["--no-first-run", "--no-sandbox", "--force-renderer-accessibility", "--start-maximized", f"--user-data-dir={prof}", "--disable-extensions"]), url]
p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
a = Agent(b, Brain(model="none"), home=tempfile.mkdtemp(), options=Options(speed="fast"))
a._rec = type("NoLog", (), {"event": lambda *x, **k: None})()
a._fresh("fill in the form")


def see(name, role=None):
    a.observe([], "x", [], False)
    return next((e for e in a._elements.values() if e.page and e.name.rstrip(" :") == name and (role is None or e.role == role)), None)


try:
    t0 = time.time()
    while time.time() - t0 < 40 and see("Arrival") is None:
        time.sleep(0.5)
    time.sleep(1)
    see("Arrival")
    listed = [e for e in a._elements.values() if e.page]
    for e in listed:
        print("     ", e.line())
    ok("a date field is one field", not any(e.role == "spin button" for e in listed) and sum(e.role == "date editor" for e in listed) == (6 if not firefox else sum(e.role == "date editor" for e in listed)))
    if firefox and not any(e.role == "date editor" for e in listed):      # Firefox 155 tells one text field that shows its format itself
        ok("the field shows its format", (see("Arrival").value or "").lower() == "mm/dd/yyyy")
        a._click_el(see("Arrival"))
        a.execute({"action": "type", "id": see("Arrival").id, "text": "02/27/2027"})
        ok("a date in that format is taken", see("Arrival").value == "02/27/2027", str(see("Arrival").value))
        p.terminate()
        print("ALL OK" if not bad else f"{bad} BAD", flush=True)
        b.stop()
        if sb:
            sb.stop()
        os._exit(bool(bad))
    born = see("Born")
    ok("what it holds is told", bool(born and born.value and "2019" in born.value and "23" in born.value), str(born and born.value))
    for name, text in (("Arrival", "27 February 2027"), ("Hour", "18:05"), ("Meeting", "2027-03-04T09:30"), ("Month", "March 2027"), ("Born", "2018-11-30"), ("Until", "")):
        e = see(name)
        if e is None or e.role != "date editor":
            print("      this browser has no such field:", name)
            continue
        t = time.time()
        print("     ", a.execute({"action": "type", "id": e.id, "text": text}), f"{time.time() - t:.1f} s")
    e = see("Arrival")
    said = a.execute({"action": "type", "id": e.id, "text": "02"})
    ok("a part of a date is refused and the format is told", said.startswith("NOT typed") and "YYYY" in said, said)
    a._click_el(see("Send"))
    t0 = time.time()
    while not posts and time.time() - t0 < 5:
        time.sleep(0.1)
    got = posts[0] if posts else {}
    for k, want in dict(d="2027-02-27", t="18:05", a="2027-03-04T09:30", b="2018-11-30", u="", **({} if firefox else {"m": "2027-03"})).items():
        ok(f"the page received {k}", got.get(k) == want, repr(got.get(k)))
finally:
    p.terminate()
print("ALL OK" if not bad else f"{bad} BAD")
b.stop()
if sb:
    sb.stop()
os._exit(bool(bad))
