"""A real model plays bench/moving_test.html in the private desktop: it looks at the page, finds the lamp that is named at the
top and clicks its button, which moves. Nothing on that page is listed for programs, so every click goes by position. The page counts.

    TANDEM_SERVICE=name scripts/contained.sh --config ~/.config -- .venv/bin/python bench/moving_model.py firefox --seed 1 --out FILE.json
    --old      a click goes to the place the model named, as before tandem/follow.py
    --speeds   0 for buttons that stand still: how well the model points

Needs a saved service whose model sees pictures (openview key)."""
import argparse
import http.server
import json
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tandem.sandbox import Sandbox  # noqa: E402

GOAL = "Press Start, then play all 12 rounds on this page: click Buy on the lamp that is named at the top."
said, over = [], threading.Event()


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass

    def do_GET(self):
        page = self.path.startswith("/?")
        self.send_response(200 if page else 404)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        if page:
            self.wfile.write((ROOT / "bench/moving_test.html").read_bytes())

    def do_POST(self):
        r = {**json.loads(self.rfile.read(int(self.headers["Content-Length"]))), "at": round(time.time(), 2)}
        self.send_response(204)
        self.end_headers()
        said.append(r)
        print(f"  round {r['round']:2} {r['move']:6} {r['speed']:3} px/s  {r['what']:9} {r['off']} from the middle of the button, {r.get('ahead', 0):+} ms, {r['seconds']} s", flush=True)
        if r["round"] == r["of"]:
            over.set()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("browser", choices=("firefox", "chrome"))
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--speeds", default="60,120,240,480")
    p.add_argument("--old", action="store_true")
    p.add_argument("--model", default="deepseek", help="as in openview start --model; the saved service decides which model it is")
    p.add_argument("--minutes", type=float, default=6)
    p.add_argument("--out")
    o = p.parse_args()
    sb = Sandbox("mm" + o.browser[0], 79 + (o.browser == "chrome"), kind="wayland").start(fresh=True)
    try:
        os.environ.update(sb.a11y_env())
        os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
        from tandem.agent import Agent, Options
        from tandem.backends import wayland
        from tandem.cloud import make_brain
        wayland.STATE_DIR = sb.dir / "state"
        wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
        b = wayland.WaylandDesktop().start()
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        W, H = b.screen_size()
        url = f"http://127.0.0.1:{srv.server_address[1]}/?post=1&seed={o.seed}&speeds={o.speeds}"
        sb.launch(o.browser, url, *(("--width", str(W), "--height", str(H)) if o.browser == "firefox" else ("--start-maximized", "--ozone-platform=wayland")))
        t0 = time.time()
        while time.time() - t0 < 40 and not any(e.name == "Start" for e in b.snapshot()):
            time.sleep(0.5)
        a = Agent(b, make_brain(o.model), home=str(sb.home), launcher=sb.launch, sandbox=True, on_confirm=lambda *k: True,       # nothing is bought: it is our own page
                  options=Options(max_steps=80, done_check=False, record_frames=bool(os.environ.get("TANDEM_FRAMES"))))
        if o.old:
            a._still_there = lambda x, y, *k, **q: (x, y)
            a._astray = lambda *k: ""
        out = {}
        t = threading.Thread(target=lambda: out.update(a.run(GOAL) or {}), daemon=True)
        t.start()
        t0 = time.time()
        while t.is_alive() and not over.wait(0.5) and time.time() - t0 < o.minutes * 60:
            pass
        a.stop_event.set()
        t.join(20)
        b.stop()
        n = lambda w: sum(r["what"] == w for r in said)      # noqa: E731
        print(f"{o.browser} seed {o.seed}{' OLD' if o.old else ''}: {n('right')} of {len(said)} hit, {n('wrong')} another button, {n('nothing')} nothing, {n('time over')} out of time | "
              f"{time.time() - t0:.0f} s | {out.get('status')}: {str(out.get('summary'))[:160]}")
        if o.out:
            Path(o.out).write_text(json.dumps({"browser": o.browser, "seed": o.seed, "old": o.old, "speeds": o.speeds, "rounds": said, "status": out.get("status"), "log": str(a._rec.dir) if a._rec else None}))
    finally:
        sb.stop()


if __name__ == "__main__":
    main()
