"""How long it takes to read what is on the screen, the part of every step that no model can make faster.
Run: scripts/contained.sh -- .venv/bin/python bench/read_speed.py [firefox|chrome] [--profile] [--url URL ...]
Private headless KWin; the pages are made here (a form, a shop, a long article), so the numbers can be repeated without a network."""
import argparse
import collections
import http.server
import json
import os
import statistics as st
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("browser", nargs="?", default="firefox", choices=["firefox", "chrome"])
ap.add_argument("--profile", action="store_true", help="also count the requests to the browser")
ap.add_argument("--url", nargs="*", default=[])
ap.add_argument("--rounds", type=int, default=7)
ap.add_argument("--out")
o = ap.parse_args()

FORM = "<h1>Book a room</h1><form>" + "".join(f"<p><label>{n} <input name=a{i} value='{n} {i}'></label></p>" for i, n in enumerate(["Name", "E-mail", "Street", "Town", "Phone", "Note", "Guests", "Date"])) + \
    "<p><label>Room <select><option>Small</option><option>Large</option></select></label></p><p><label><input type=checkbox> Newsletter</label></p><button>Book</button></form>"
SHOP = "<h1>Shop</h1>" + "".join(f"<article><h2>Kettle {i}</h2><p>Steel, {i % 5 + 1} litres, silent, two years of warranty.</p><p>Price: ${10 + i * 3}.50</p><p><a href='#{i}'>Details</a> <button>Add to cart</button></p></article>" for i in range(60))
TEXT = "<h1>A long article</h1>" + "".join(f"<h2>Part {i}</h2>" + "".join(f"<p>In part {i}, sentence {j} says <a href='#a{i}{j}'>something</a> about <b>the matter</b> and quotes <a href='#b{i}{j}'>a source</a> and <i>another</i>.</p>" for j in range(8)) for i in range(40))
PAGES = {"form": FORM, "shop": SHOP, "article": TEXT}


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass

    def do_GET(self):
        n = self.path.strip("/")
        body = f"<!doctype html><title>{n} page</title><style>body{{font:16px sans-serif;margin:24px}}</style>{PAGES.get(n, '')}".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)


sb = Sandbox("rs" + o.browser[0], 77 if o.browser == "firefox" else 78, kind="wayland").start(fresh=True)
rows = []
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop().start()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    a = Agent(b, None, home=str(sb.home), launcher=sb.launch, options=Options(), sandbox=True)
    a._fresh("x")
    count = collections.Counter()
    if o.profile:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        for cls in (Atspi.Accessible, Atspi.Component, Atspi.Text, Atspi.Action, Atspi.Value, Atspi.StateSet):
            for n in [n for n in dir(cls) if n.startswith("get_") or n in ("contains",)]:
                f = getattr(cls, n, None)
                if callable(f) and n not in ("get_property", "get_properties", "get_data", "get_qdata", "get_type"):
                    try:
                        setattr(cls, n, (lambda f, k: lambda *x, **y: (count.update([k]), f(*x, **y))[1])(f, f"{cls.__name__}.{n}"))
                    except (AttributeError, TypeError):
                        pass
    pages = {n: f"http://127.0.0.1:{srv.server_address[1]}/{n}" for n in PAGES} | {u: u for u in o.url}
    for n, url in pages.items():
        sb.launch(o.browser, url)
        t0 = time.time()
        while time.time() - t0 < 25 and not (n if n in PAGES else "-") in (b.active_window() or {}).get("title", ""):
            time.sleep(0.2)
        time.sleep(3 if n in PAGES else 7)
        els = b.snapshot()
        t = []
        for _ in range(o.rounds):
            count.clear()
            t1 = time.perf_counter()
            els = b.snapshot(max_elems=400)
            t.append(time.perf_counter() - t1)
        calls = dict(count)
        ob = []
        for k in range(o.rounds):
            t1 = time.perf_counter()
            a.observe([], "x", [], want_image=True)
            ob.append(time.perf_counter() - t1)
        r = {"browser": o.browser, "page": n, "elements": len(els), "snapshot_ms": round(st.median(t) * 1000), "observe_first_ms": round(ob[0] * 1000), "observe_ms": round(st.median(ob[1:]) * 1000)}
        rows.append(r)
        print(json.dumps(r), flush=True)
        if o.profile:
            print("   ", sum(calls.values()), "calls:", sorted(calls.items(), key=lambda x: -x[1])[:16], flush=True)
            import cProfile
            import io
            import pstats
            p = cProfile.Profile()
            p.enable()
            a.observe([], "x", [], want_image=True)
            p.disable()
            s = io.StringIO()
            pstats.Stats(p, stream=s).sort_stats("cumulative").print_stats(38)
            print("\n".join(x[:150] for x in s.getvalue().splitlines()[6:]), flush=True)
    if o.out:
        Path(o.out).write_text(json.dumps(rows, indent=1))
    b.stop() if hasattr(b, "stop") else None
finally:
    sb.stop()
