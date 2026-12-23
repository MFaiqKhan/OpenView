"""Does Chrome's list of what is on a page (its accessibility tree) say where things are? Real pages, loaded once at the top and
once scrolled down, each looked at after it has come to rest. The truth comes from the page itself (getBoundingClientRect).

    nice -n 10 scripts/contained.sh --see $PWD/.venv -- $PWD/.venv/bin/python bench/chrome_list.py [--part k/n] [--only WORD]
    .venv/bin/python bench/chrome_list.py --show

Read only: pages are opened and scrolled in a fresh browser in a hidden test desktop, nothing is clicked. Written to
eval/results/listed/ (not in git), one .npz per look: the picture, and what was listed with its true place."""
import argparse
import itertools
import json
import os
import statistics
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "eval/results/listed"
SITES = """stripe.com linear.app vercel.com www.framer.com webflow.com www.notion.com www.figma.com slack.com discord.com www.spotify.com
www.airbnb.com www.shopify.com www.squarespace.com www.wix.com mailchimp.com www.hubspot.com zapier.com asana.com monday.com trello.com
www.dropbox.com www.canva.com miro.com gsap.com animate.style motion.dev swiperjs.com/demos www.netlify.com supabase.com railway.com
fly.io posthog.com www.apple.com www.nike.com www.tesla.com www.samsung.com/us www.lego.com/en-us www.uniqlo.com/us/en www.etsy.com www.booking.com
www.ebay.com www.walmart.com www.duolingo.com www.ted.com medium.com substack.com www.producthunt.com dribbble.com www.awwwards.com www.daraz.pk
www.cnn.com www.reuters.com www.adobe.com www.microsoft.com/en-us about.google www.ibm.com www.intel.com www.sony.com www.dell.com/en-us www.hp.com/us-en/home.html""".split()
JS = """(() => { const out = []; const go = r => { for (const e of r.querySelectorAll('*')) { if (e.matches('a,button,input,select,textarea,summary,[role],[tabindex],li,h1,h2,h3,h4')) out.push(e); if (e.shadowRoot) go(e.shadowRoot); } };
go(document); window.__q = out; window.__r = () => __q.map(e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height].map(v => Math.round(v * 10) / 10); });
window.__v = () => __q.map(e => { const r = e.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2; if (r.width < 4 || r.height < 4 || x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return 0;
  let t = document.elementFromPoint(x, y); while (t && t.shadowRoot) { const u = t.shadowRoot.elementFromPoint(x, y); if (!u || u === t) break; t = u; } return t && (e.contains(t) || t.contains(e)) ? 1 : 2; });
return __r(); })()"""


class Tab:
    """The page's own view of itself, over the DevTools connection."""

    def __init__(self, port):
        from websockets.sync.client import connect
        for _ in range(100):
            try:
                tab = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2)) if t["type"] == "page")
                break
            except (OSError, StopIteration):
                time.sleep(0.2)
        self.ws, self.n = connect(tab["webSocketDebuggerUrl"], max_size=None), itertools.count(1)

    def __call__(self, method, **params):
        i = next(self.n)
        self.ws.send(json.dumps({"id": i, "method": method, "params": params}))
        while True:
            m = json.loads(self.ws.recv(timeout=40))
            if m.get("id") == i:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m["result"]

    def js(self, code):
        r = self("Runtime.evaluate", expression=code, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError(str(r["exceptionDetails"])[:300])
        return r["result"].get("value")


def tree(b, limit=7000):
    """Everything in the page as it is listed: [parent, role, name, x, y, w, h, showing], and the things themselves."""
    from tandem.a11y_linux import Atspi, S
    CT, rows, accs = Atspi.CoordType.SCREEN, [], []

    def walk(acc, parent, depth):
        if len(rows) >= limit or depth > 60:
            return
        try:
            role, name, e, st = acc.get_role_name(), acc.get_name() or "", acc.get_extents(CT), acc.get_state_set()
            rows.append([parent, role, name[:80], e.x, e.y, e.width, e.height, int(st.contains(S.SHOWING))])
            accs.append(acc)
            me = len(rows) - 1
            for i in range(min(acc.get_child_count(), 400)):
                c = acc.get_child_at_index(i)
                if c is not None:
                    walk(c, me, depth + 1)
        except Exception:  # noqa: BLE001  it went away meanwhile
            return
    desk = Atspi.get_desktop(0)
    for i in range(desk.get_child_count()):
        app = desk.get_child_at_index(i)
        if app is not None and "chrome" in (app.get_name() or "").lower():
            root = [app]
            while root:
                x = root.pop()
                if x.get_role_name() == "document web":
                    walk(x, -1, 0)
                    return rows, accs
                root += [c for c in (x.get_child_at_index(k) for k in range(x.get_child_count())) if c is not None][::-1]
    return rows, accs


def look(b, tab, name):
    from tandem import aim
    first = tab.js(JS)
    t0 = time.time()
    rows, accs = tree(b)
    took = time.time() - t0
    second, seen = tab.js("__r()"), tab.js("__v()")
    still = aim.take(b, True)
    tab.js("__q.forEach((e, i) => e.setAttribute('aria-keyshortcuts', 'ov' + i)); 1")      # a name for each that the list has too; everything else is noted already
    time.sleep(1.0)
    ids = []
    for acc, r in zip(accs, rows):
        i = -1
        if r[1] not in ("static", "section", "paragraph", "unknown", "list item marker"):
            try:
                h = (acc.get_attributes() or {}).get("keyshortcuts", "")
                i = int(h[2:]) if h.startswith("ov") and h[2:].isdigit() else -1
            except Exception:  # noqa: BLE001
                pass
        ids.append(i)
    np.savez_compressed(OUT / f"{name}.npz", gray=still.gray, rows=np.array(json.dumps(rows)), ids=np.array(ids, np.int32), first=np.array(first, np.float32), second=np.array(second, np.float32),
                        seen=np.array(seen, np.uint8))
    print(f"{name}: {len(rows)} listed in {took:.1f} s, {sum(i >= 0 for i in ids)} matched", flush=True)


def survey(a):
    from tandem.sandbox import Sandbox
    k, n = map(int, a.part.split("/"))
    port = 9400 + k
    sb = Sandbox(f"cl{k}", 60 + k, size=(1920, 1080), kind="wayland").start(fresh=True)
    try:
        os.environ.update(sb.a11y_env())
        os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
        from tandem.backends import wayland
        wayland.STATE_DIR = sb.dir / "state"
        wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
        b = wayland.WaylandDesktop().start()
        sb.launch("chrome", "about:blank", f"--remote-debugging-port={port}", "--remote-allow-origins=*", "--mute-audio")
        tab = Tab(port)
        for site in SITES[k::n]:
            if a.only and a.only not in site:
                continue
            for depth in (0, 2):
                name = f"{site.replace('www.', '').replace('/', '_')}-{depth}"
                if (OUT / f"{name}.npz").exists():
                    continue
                try:
                    tab("Page.navigate", url=f"https://{site}/" if "." not in site.split("/")[-1] or "/" not in site else f"https://{site}")
                    time.sleep(7)
                    W, H = b.screen_size()
                    b.move(W // 2, H // 2)
                    for _ in range(depth * 6):
                        b.scroll(W // 2, H // 2, 1)
                        time.sleep(0.12)
                    time.sleep(2.5)
                    look(b, tab, name)
                except Exception as e:  # noqa: BLE001  one page that does not load must not end the run
                    print(f"{name}: {e!r}"[:200], flush=True)
        b.stop()
    finally:
        sb.stop()


ACTS = ("push button", "button", "toggle button", "link", "menu item", "list item", "check box", "radio button", "page tab", "entry", "combo box", "password text")


def load(p):
    """One look: everything that can be clicked and is really to be seen, with where it is listed, and the picture."""
    z = np.load(p)
    rows, ids, first, second, seen = json.loads(str(z["rows"])), z["ids"], z["first"], z["second"], z["seen"]
    own = [(i, rows[i], second[j]) for i, j in enumerate(ids) if j >= 0 and np.abs(first[j] - second[j]).max() <= 1 and seen[j] == 1]
    off = [statistics.median(r[3 + a] - t[a] for _, r, t in own) for a in (0, 1)] if own else (0, 0)
    out = []
    for i, r, t in own:
        true = (t[0] + off[0], t[1] + off[1], t[2], t[3])
        if r[1] in ACTS:
            out.append({"i": i, "role": r[1], "name": r[2], "listed": tuple(r[3:7]), "true": true, "off": max(abs(r[3] - true[0]), abs(r[4] - true[1])), "showing": r[7]})
    return rows, out, z["gray"], off


def show():
    n = wrong = hit = 0
    pages = []
    for p in sorted(OUT.glob("*.npz")):
        rows, els, _, off = load(p)
        bad = [e for e in els if e["off"] > 3 or abs(e["listed"][2] - e["true"][2]) > 6]
        far = 0
        for e in bad:       # would a click in the middle of the listed box still hit it?
            x, y = e["listed"][0] + e["listed"][2] / 2, e["listed"][1] + e["listed"][3] / 2
            tx, ty, tw, th = e["true"]
            far += not (tx <= x < tx + tw and ty <= y < ty + th)
        n, wrong, hit = n + len(els), wrong + len(bad), hit + far
        pages.append((p.stem, len(els), len(bad), far))
    for q in pages:
        if q[2]:
            print(f"{q[0]:32} {q[1]:4} things at rest, {q[2]:3} listed more than 3 px off, {q[3]:3} of them a click would miss")
    print(f"{len(pages)} looks, {n} things at rest: {wrong} listed more than 3 px off ({100 * wrong / max(1, n):.1f}%), a click would miss {hit}; "
          f"looks with one or more: {sum(q[2] > 0 for q in pages)}, with a miss: {sum(q[3] > 0 for q in pages)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", default="0/1")
    ap.add_argument("--only")
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()
    if a.show:
        return show()
    OUT.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT))
    survey(a)


if __name__ == "__main__":
    sys.exit(main())
