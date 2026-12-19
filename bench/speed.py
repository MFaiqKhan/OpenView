"""How fast Tandem's own parts are, on a real compositor. No model is used: these are the times that stay when the model gets faster.

  scripts/contained.sh -- dbus-run-session -- .venv/bin/python bench/speed.py [trials]

Measured where it counts: the page itself writes down when the click, key or scroll arrived (performance.timeOrigin + event time)."""
import http.server
import json
import os
import random
import statistics
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 30
events, rows = [], []
PAGE = b"""<title>Speed</title><body style="margin:20px;font:16px sans-serif"><h1>Speed</h1><button id=b>Press me</button> <input id=i aria-label="Long text">
<p id=n>0</p><div style="height:6000px">tall</div><script>
const t = () => performance.timeOrigin + performance.now();
const say = (k, at) => fetch('/e', {method: 'POST', body: JSON.stringify({k, at}), keepalive: true});
document.getElementById('b').addEventListener('click', e => { document.getElementById('n').textContent++; say('click', performance.timeOrigin + e.timeStamp); });
document.getElementById('i').addEventListener('input', e => say('input', performance.timeOrigin + e.timeStamp));
let y = 0; addEventListener('scroll', () => { say('scroll ' + (scrollY > y ? 'down' : 'up'), t()); y = scrollY; });
</script></body>"""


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


def q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(p * (len(xs) - 1)))]


def report(name, ms, missed=0):
    r = {"what": name, "n": len(ms), "missed": missed, "p50": round(q(ms, .5), 1), "p95": round(q(ms, .95), 1), "max": round(max(ms), 1), "mean": round(statistics.mean(ms), 1)} if ms else {"what": name, "n": 0, "missed": missed}
    rows.append(r)
    print(f"{name:58} n={r['n']:3} missed={missed}  p50 {r.get('p50')} ms   p95 {r.get('p95')} ms   max {r.get('max')} ms", flush=True)


sb = Sandbox("speed", 81, kind="wayland").start(fresh=True)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=srv.serve_forever, daemon=True).start()
code = 1
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    from tandem.brain import Brain
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop().start()
    sb.launch("chrome", f"http://127.0.0.1:{srv.server_address[1]}/", "--window-size=1000,700")
    t0 = time.time()
    while time.time() - t0 < 30 and not any(e.name == "Press me" for e in b.snapshot()):
        time.sleep(0.3)
    time.sleep(1.5)
    rnd = random.Random(7)

    def arrived(kind, since, limit=3.0):
        t1 = time.time()
        while time.time() - t1 < limit:
            hit = next((e for e in events if e["k"] == kind and e["at"] >= since * 1000 - 5), None)
            if hit:
                return hit["at"] - since * 1000
            time.sleep(0.002)
        return None

    def agent():
        return Agent(b, Brain("none"), home=str(sb.home), options=Options(), on_confirm=lambda d, a: True)

    # 1. the raw hand: one click
    el = {e.name: e for e in b.snapshot()}["Press me"]
    ms = []
    for _ in range(N):
        time.sleep(rnd.uniform(0.05, 0.2))
        t = time.time()
        b.click(*el.center)
        ms.append(arrived("click", t))
    report("input: click sent -> the page has it", [m for m in ms if m is not None], ms.count(None))
    # 2. the eye: how old is the newest picture after a change
    ms = []
    for _ in range(N):
        time.sleep(rnd.uniform(0.2, 0.4))
        was = b.frame()[0].copy()
        t = time.time()
        b.click(*el.center)
        while time.time() - t < 1 and (b.frame()[0] == was).all():
            time.sleep(0.001)
        ms.append((time.time() - t) * 1000)
    report("picture: click sent -> the change is in Tandem's picture", ms)
    ms = []
    for _ in range(N):
        t = time.time()
        b.snapshot()
        ms.append((time.time() - t) * 1000)
    report("elements: reading the window", ms)
    ms = []
    for _ in range(N):
        t = time.time()
        b.frame()[0].copy()
        ms.append((time.time() - t) * 1000)
    report("picture: taking the newest one", ms)
    # 3. plain commands, from the sentence to the page
    for goal, kind in (("scroll down", "scroll"), ("scroll up", "scroll"), ("click Press me", "click")):
        ms = []
        for i in range(N if kind == "click" else N // 2):
            if kind == "scroll":
                b.key("ctrl+home" if "down" in goal else "ctrl+end")
            time.sleep(1.1 + rnd.uniform(0, 0.1))
            events.clear()
            t = time.time()
            agent().run(goal)
            ms.append(arrived(kind + " " + goal.split()[-1] if kind == "scroll" else kind, t))
        report(f"command '{goal}': sentence -> the page has it", [m for m in ms if m is not None], ms.count(None))
    # 4. stop while typing a long text
    field = {e.name: e for e in b.snapshot()}["Long text"]
    for how in ("stop", "mouse"):
        ms, after = [], []
        for _ in range(N):
            b.click(*field.center)
            b.key("ctrl+a")
            b.key("Delete")
            time.sleep(0.1)
            a = agent()
            a._fresh("write a long text")
            events.clear()
            th = threading.Thread(target=a._type, args=("the quick brown fox jumps over the lazy dog " * 30,), daemon=True)
            th.start()
            time.sleep(rnd.uniform(0.15, 1.2))
            t = time.time()
            if how == "stop":
                a.stop_event.set()
            else:
                b.move(rnd.randint(100, 900), rnd.randint(300, 600))
                b._last_input = getattr(b, "_last_input", 0)
            th.join(8)
            time.sleep(0.25)
            late = [e["at"] - t * 1000 for e in events if e["k"] == "input" and e["at"] > t * 1000]
            after.append(len(late))
            ms.append(max(late, default=0))
        if how == "stop":
            report("stop while typing: signal -> last letter in the page", ms)
            print(f"   letters that still arrived: p50 {q(after, .5)}, max {max(after)}", flush=True)
            rows[-1]["letters_after_max"] = max(after)
    out = Path(__file__).resolve().parent.parent / "eval/results/bench-speed.json"
    out.write_text(json.dumps({"when": time.strftime("%Y-%m-%d %H:%M"), "trials": N, "rows": rows}, indent=1) + "\n")
    b.stop()
    code = 0
except Exception:  # noqa: BLE001
    import traceback
    traceback.print_exc()
finally:
    sb.stop()
os._exit(code)
