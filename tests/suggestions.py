"""A browser that remembers what was typed before shows a list over the next field, and the next click only closes that list.
Real browsers, private session, no model.
Run: scripts/contained.sh -- .venv/bin/python tests/suggestions.py [firefox] [chrome] [--look]"""
import http.server
import os
import sys
import threading
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

ok, posted = [], []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, "" if cond else extra, flush=True)


PAGE = b"""<title>Sunny Gym</title><body style="font:16px sans-serif;margin:40px;width:700px"><h1>Sunny Gym</h1>
<form method=post><p><label>Full name <input name=name></label></p><p><label>City <input name=city></label></p>
<p><label>Plan <select name=plan><option>Choose<option>Monthly<option>Yearly</select></label></p><button>Join now</button></form></body>"""


class Site(http.server.BaseHTTPRequestHandler):
    def answer(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self): self.answer(PAGE)

    def do_POST(self):
        posted.append(dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode())))
        self.answer(b"<title>Welcome</title><h1>Welcome to Sunny Gym</h1>")

    def log_message(self, *a): pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/"
sb = Sandbox("sg", 78, kind="wayland").start(fresh=True)
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    os.environ["TANDEM_DATA"] = str(sb.dir / "data")
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop().start()

    class Script:
        """Finds its elements by name in the list the model would get."""
        model = "script"

        def __init__(self, acts): self.acts, self.calls, self.seen, self.agent = list(acts), [], [], None
        def plan_checks(self, goal, files=None): return [], 0.0
        def judge(self, *a): return True, "", 0.0

        def decide(self, obs, img=None):
            self.seen.append(obs)
            act = dict(self.acts.pop(0)) if self.acts else {"action": "done", "summary": "end"}
            if "name" in act:
                want = act.pop("name")
                act["id"] = next((e.id for e in self.agent._elements.values() if e.page and e.name == want and e.role not in ("label", "static")), 999)
            return act, 0.0, ""

    def run(*acts):
        br = Script(acts)
        ag = br.agent = Agent(b, br, home=str(sb.home), launcher=sb.launch, options=Options(), sandbox=True, on_confirm=lambda d, a: True, allowed_roots=[str(sb.home / "Documents")])
        r = ag.run(f"Go to {URL} and join the gym: name Ann Lee, city Oslo, yearly plan")
        return [str(s.get("outcome") or (s.get("gate") or {}).get("reason")) for s in r["steps_detail"] if s["action"]["action"] != "done"], br

    A = lambda a, **k: {"action": a, **k}  # noqa: E731
    browsers = [a for a in sys.argv[1:] if a in ("firefox", "chrome", "edge")] or ["firefox", "chrome"]
    for name in browsers:
        for n in range(3):
            posted.clear()
            out, br = run(A("open_app", app=name, text=URL), A("type", name="Full name", text="Ann Lee"), A("type", name="City", text="Oslo"), A("choose", name="Plan", option="Yearly"), A("click", name="Join now"))
            check(f"{name}, visit {n + 1}: every text reached its own field", posted == [{"name": "Ann Lee", "city": "Oslo", "plan": "Yearly"}], f"{posted} {out}")
            if "--look" in sys.argv:
                print("\n".join(line for line in br.seen[2].splitlines() if line.startswith(("[", "HIST", "1.", "2."))))
            time.sleep(0.5)
        sb.close_all() if hasattr(sb, "close_all") else None
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(not all(ok))
