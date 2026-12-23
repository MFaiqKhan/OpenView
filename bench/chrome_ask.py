"""Would a click in the middle of a listed box land on the thing? Real pages in Chrome, at rest and after the whole page was really
moved by an animation (Chrome then goes on listing everything where it was). The truth is the page's own document.elementFromPoint.

    nice -n 10 scripts/contained.sh --see $PWD/.venv -- $PWD/.venv/bin/python bench/chrome_ask.py [--part k/n] [--only WORD]
    .venv/bin/python bench/chrome_ask.py --show

Read only: pages are opened in a fresh browser in a hidden test desktop, nothing is clicked. Written to eval/results/asked/ (not in git)."""
import argparse
import json
import os
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "bench")]
from chrome_list import JS, SITES, Tab  # noqa: E402

OUT = ROOT / "eval/results/asked"
AT = """window.__at = (i, x, y) => { const e = __q[i]; let t = document.elementFromPoint(x, y); while (t && t.shadowRoot) { const u = t.shadowRoot.elementFromPoint(x, y); if (!u || u === t) break; t = u; }
if (t && e.labels && [...e.labels].some(l => l.contains(t))) return 1; for (let p = t; p; p = p.parentNode || p.host) if (p === e) return 1; return 0; }; 1"""


def look(b, tab, name, rnd, most=36):
    from tandem import a11y, aim
    from tandem.elements import SAYS
    tab.js(JS)
    tab.js(AT)
    tab.js("__q.forEach((e, i) => e.setAttribute('aria-keyshortcuts', 'ov' + i)); 1")
    time.sleep(1.0)
    first, els = tab.js("__r()"), []
    for e in b.snapshot():
        if e.page and e.role in SAYS and e.acc is not None and "offscreen" not in e.states:
            h = (e.acc.get_attributes() or {}).get("keyshortcuts", "")
            if h.startswith("ov") and h[2:].isdigit():
                e.i = int(h[2:])
                els.append(e)
    second, seen = tab.js("__r()"), tab.js("__v()")
    els = [e for e in els if seen[e.i] == 1 and max(abs(p - q) for p, q in zip(first[e.i], second[e.i])) <= 1]
    if len(els) < 5:
        return print(f"{name}: only {len(els)} things", flush=True)
    off = [statistics.median(e.raw[k] - second[e.i][k] for e in els) for k in (0, 1)]
    rnd.shuffle(els)
    els = els[:most]
    ways = [(p.raw[0] - q.raw[0], p.raw[1] - q.raw[1]) for p in els for q in els if p is not q and p.role == q.role and abs(p.raw[3] - q.raw[3]) <= 2]
    ways = [d for d in ways if 30 <= max(map(abs, d)) <= 500 and min(map(abs, d)) <= 3]
    d = rnd.choice(ways) if ways and rnd.random() < 0.7 else rnd.choice([(-rnd.randint(30, 200), 0), (0, -rnd.randint(30, 120))])
    out = []
    for phase in ("rest", "moved"):
        if phase == "moved":
            tab.js(f"document.body.animate([{{transform:'none'}},{{transform:'translate({d[0]}px,{d[1]}px)'}}],{{duration:350,fill:'forwards'}});1")
            time.sleep(0.9)
        for e in els:
            t = [time.time()]
            why = a11y.now_at(e)
            t.append(time.time())
            if why or e.moving:
                continue
            on = a11y.lands(e)                              # as OpenView does it before a click: the browser is asked, then the picture is read
            t.append(time.time())
            own, around = a11y.words(e)
            belied = aim.belied(b, own, around)
            t.append(time.time())
            x, y = e.raw[0] + e.raw[2] // 2, e.raw[1] + e.raw[3] // 2
            lands, now = tab.js(f"[__at({e.i},{x - off[0]},{y - off[1]}), __r()[{e.i}]]")
            g = b.still(True).gray
            out.append({"site": name, "phase": phase, "shift": d, "role": e.role, "name": e.name[:40], "raw": e.raw[:4], "true": [now[0] + off[0], now[1] + off[1], *now[2:]], "lands": bool(lands),
                        "on": on, "belied": belied, "mouse": on is not False and not belied, "says": [[aim.fits(g, q, [p for p in own + around if p != q]) for q in k] for k in (own, around)],
                        "words": [own, around], "ms": [round(1000 * (q - p), 1) for p, q in zip(t, t[1:])]})
    (OUT / f"{name}.json").write_text(json.dumps(out))
    print(f"{name}: {len(els)} things, moved by {d}, answers {len(out)}, a click would miss at rest {sum(not r['lands'] for r in out if r['phase'] == 'rest')}, moved {sum(not r['lands'] for r in out if r['phase'] == 'moved')}", flush=True)


def run(a):
    from tandem.sandbox import Sandbox
    k, n = map(int, a.part.split("/"))
    port = 9450 + k
    sb = Sandbox(f"ca{k}", 84 + k, size=(1920, 1080), kind="wayland").start(fresh=True)
    try:
        os.environ.update(sb.a11y_env())
        os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
        from tandem.backends import wayland
        wayland.STATE_DIR = sb.dir / "state"
        wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
        b = wayland.WaylandDesktop().start()
        sb.launch("chrome", "about:blank", f"--remote-debugging-port={port}", "--remote-allow-origins=*", "--mute-audio", "--start-maximized")
        tab = Tab(port)
        for site in SITES[k::n]:
            name = site.replace("www.", "").replace("/", "_")
            if (a.only and a.only not in site) or (OUT / f"{name}.json").exists():
                continue
            try:
                tab("Page.navigate", url=f"https://{site}")
                time.sleep(6)
                W, H = b.screen_size()
                b.move(W // 2, H - 40)
                time.sleep(1)
                look(b, tab, name, random.Random(site))
            except Exception as e:  # noqa: BLE001  one page that does not load must not end the run
                print(f"{name}: {e!r}"[:200], flush=True)
        b.stop()
    finally:
        sb.stop()


def show(only):
    rows = [r for p in sorted(OUT.glob("*.json")) for r in json.loads(p.read_text()) if not only or only in r["site"]]
    print(f"{len({r['site'] for r in rows})} websites, {len({(r['site'], r['role'], r['name'], *r['raw']) for r in rows})} things")
    for what, some in (("at rest", [r for r in rows if r["phase"] == "rest"]), ("after the page was moved", [r for r in rows if r["phase"] == "moved"]), ("all", rows)):
        hit, miss = [r for r in some if r["lands"]], [r for r in some if not r["lands"]]
        print(f"{what}: a click where it is listed would miss {len(miss)} of {len(some)}. OpenView pressed {sum(not r['mouse'] for r in miss)} of these {len(miss)} through the browser, "
              f"and without need {sum(not r['mouse'] for r in hit)} of the other {len(hit)}")
        print(f"   of the {len(miss)}, the browser alone said so for {sum(r['on'] is False for r in miss)}, the picture alone for {sum(bool(r['belied']) for r in miss)}")
    ms = lambda i: sorted(r["ms"][i] for r in rows)  # noqa: E731
    print("ms, median and 95 of 100:", *(f"{w} {q[len(q) // 2]} / {q[len(q) * 95 // 100]}" for w, q in (("list again", ms(0)), ("ask the browser", ms(1)), ("read the picture", ms(2)))), sep="  ")
    for r in rows:
        if not r["lands"] and r["mouse"]:
            print("  MISSED", r["site"], r["phase"], r["role"], repr(r["name"]), "listed", r["raw"], "really", r["true"], r["on"], r["belied"], r["says"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--part", default="0/1")
    ap.add_argument("--only")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    show(a.only) if a.show else run(a)


if __name__ == "__main__":
    sys.exit(main())
