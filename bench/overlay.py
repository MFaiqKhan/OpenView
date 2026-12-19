"""How exactly do Tandem's frames and marks sit on the things they point at, and how fast are they there?

  scripts/contained.sh -- dbus-run-session -- .venv/bin/python bench/overlay.py

A gray web page with 40 buttons and fields of different sizes, in a window that is not maximised and stands at three places,
and in a maximised one. Each gets the frame of guide mode; the picture of the screen says where the frame really is."""
import http.server
import json
import os
import random
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

rnd = random.Random(3)
ITEMS = []
for i in range(40):
    w, h = rnd.choice([(24, 24), (60, 22), (90, 30), (140, 34), (220, 40), (40, 60)])
    ITEMS.append(f'<div style="position:absolute;left:{40 + (i % 5) * 180}px;top:{70 + (i // 5) * 74}px"><button aria-label="Target {i}" style="width:{w}px;height:{h}px;background:#888;border:1px solid #777"></button></div>')
PAGE = ("<title>Targets</title><body style='margin:0;background:#999;color:#333;font:14px sans-serif'><p style='margin:20px'>Targets</p>" + "".join(ITEMS) + "<div style='height:2600px'></div></body>").encode()


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *a): pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=srv.serve_forever, daemon=True).start()
sb = Sandbox("ov", 85, kind="wayland").start(fresh=True)
code = 1
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from tandem.backends import wayland
    from tandem.overlay import Overlay
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop().start()
    ov = Overlay()
    b.own_pids.add(ov.p.pid)
    ov.ready.wait(5)
    edges, middles, shown_after, missing, per = [], [], [], 0, {}

    def orange():
        f = b.frame()[0].astype(int)
        return (f[..., 0] > 220) & (abs(f[..., 1] - 122) < 35) & (abs(f[..., 2] - 69) < 40)

    for place in ("1000,720 60,60", "1000,720 700,300", "1000,720 333,177", "max"):
        size = ["--start-maximized"] if place == "max" else [f"--window-size={place.split()[0]}", f"--window-position={place.split()[1]}"]
        app = sb.launch("chrome", f"--app=http://127.0.0.1:{srv.server_address[1]}/", *size)
        t0 = time.time()
        while time.time() - t0 < 30 and not any(e.name == "Target 0" for e in b.snapshot()):
            time.sleep(0.3)
        time.sleep(1.0)
        here = []
        W, H = b.screen_size()
        els = [e for e in b.snapshot() if e.name.startswith("Target ") and "offscreen" not in e.states and e.box[0] > 10 and e.box[1] > 10 and e.box[0] + e.box[2] < W - 10 and e.box[1] + e.box[3] < H - 10]
        panel = list(b.overlay_boxes())
        els = els[::2]
        for e in els:
            x, y, w, h = e.box
            if any(px - 12 < x + w and x < px + pw + 12 and py - 12 < y + h and y < py + ph + 12 for px, py, pw, ph in panel):
                continue        # the panel stands over it
            was = orange()
            ov.send(target=list(e.box))
            t, m, before, first, still = time.time(), was & False, -1, None, 0
            while time.time() - t < 4 and still < 4:        # it fades in: measured when it stands still
                before = int(m.sum())
                time.sleep(0.08)
                m = orange() & ~was
                still = still + 1 if m.sum() > 60 and m.sum() == before else 0
                if first is None and m.sum() > 60:
                    first = time.time() - t
            ys, xs = np.nonzero(m)
            if len(xs) < 60:
                missing += 1
            else:
                parts = [int(v) for v in (xs.min() - (x - 6), xs.max() - (x + w + 5), ys.min() - (y - 6), ys.max() - (y + h + 5))]
                if max(map(abs, parts)) > 3:
                    print("   off:", e.name, e.box, parts, int(m.sum()), flush=True)
                here.append(max(abs(xs.min() - (x - 6)), abs(xs.max() - (x + w + 5)), abs(ys.min() - (y - 6)), abs(ys.max() - (y + h + 5))))
                middles.append(float(np.hypot((xs.min() + xs.max()) / 2 - (x + w / 2 - 0.5), (ys.min() + ys.max()) / 2 - (y + h / 2 - 0.5))))
                shown_after.append(first)
            ov.send(target=None)
            t = time.time()
            while time.time() - t < 1.5 and (orange() & ~was).sum() > 20:
                time.sleep(0.05)
        per[place] = (len(here), int(max(here, default=-1)))
        edges += here
        print(f"window {place:18} {len(here)} targets, edges off by at most {max(here, default=-1)} px", flush=True)
        app.terminate()
        t0 = time.time()
        while time.time() - t0 < 10 and any("Targets" in (w["title"] or "") for w in b.windows()):
            time.sleep(0.2)
    q = lambda xs, p: sorted(xs)[min(len(xs) - 1, int(p * len(xs)))]  # noqa: E731
    r = {"when": time.strftime("%Y-%m-%d %H:%M"), "targets": len(edges), "not_drawn": missing, "edge_px": {"p50": int(q(edges, .5)), "p95": int(q(edges, .95)), "max": int(max(edges))},
         "middle_px": {"p50": round(q(middles, .5), 1), "max": round(max(middles), 1)}, "visible_after_ms": {"p50": round(q(shown_after, .5) * 1000), "p95": round(q(shown_after, .95) * 1000)}, "windows": per}
    print(json.dumps(r, indent=1), flush=True)
    out = Path(os.environ.get("TANDEM_BENCH_OUT") or Path(__file__).resolve().parent.parent / "eval/results") / "bench-overlay.json"
    out.write_text(json.dumps(r, indent=1) + "\n")
    ov.close(), b.stop()
    code = 0
except Exception:  # noqa: BLE001
    import traceback
    traceback.print_exc()
finally:
    sb.stop()
os._exit(code)
