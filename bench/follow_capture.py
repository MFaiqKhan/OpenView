"""Cases for the check before a click by position: a page as the model saw it, the same page changed, and where the
target is now. The truth comes from the browser (elementFromPoint), not from pictures.

    .venv/bin/python bench/follow_capture.py tune|heldout [--per-page 60] [--only NAME]

Real pages are loaded once each, read only, in a fresh headless Chrome; every change is made in this browser only.
Written to eval/results/follow/<set>/ (not in git): one .npz per page."""
import argparse
import base64
import io
import json
import random
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zlib
from pathlib import Path

import numpy as np
from PIL import Image
from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "eval/results/follow"
W, H = 1920, 1080
REAL = {
    "tune": ["https://news.ycombinator.com/", "https://en.wikipedia.org/wiki/Linux", "https://docs.python.org/3/library/index.html",
             "https://github.com/torvalds/linux", "https://lobste.rs/", "https://developer.mozilla.org/en-US/docs/Web/API"],
    "heldout": ["https://github.com/trending", "https://arxiv.org/list/cs.HC/recent", "https://www.bbc.com/news", "https://dev.to/",
                "https://crates.io/crates?sort=downloads", "https://flathub.org/", "https://archlinux.org/packages/", "https://en.wikipedia.org/wiki/Main_Page",
                "https://www.theguardian.com/international", "https://gitlab.com/explore/projects/trending"],
    # the second held-out set, for version 2 of the method: real pages only, none of them opened before
    "heldout2": ["https://huggingface.co/models", "https://codeberg.org/explore/repos", "https://hub.docker.com/search?q=python", "https://openlibrary.org/trending/now",
                 "https://www.gutenberg.org/ebooks/search/?sort_order=downloads", "https://f-droid.org/packages/", "https://addons.mozilla.org/en-US/firefox/extensions/",
                 "https://extensions.gnome.org/", "https://store.kde.org/browse/", "https://aur.archlinux.org/packages", "https://www.timeanddate.com/worldclock/",
                 "https://discourse.gnome.org/latest", "https://www.aljazeera.com/", "https://apnews.com/", "https://pkg.go.dev/search?q=json", "https://books.toscrape.com/",
                 "https://quotes.toscrape.com/", "https://www.imdb.com/chart/top/", "https://www.w3.org/TR/", "https://lwn.net/", "https://stackoverflow.com/questions",
                 "https://packages.debian.org/stable/web/", "https://rubygems.org/gems", "https://bugs.launchpad.net/ubuntu"],
    # the third one, for version 3: again real pages that were never opened before
    "heldout3": ["https://itch.io/games", "https://store.steampowered.com/search/", "https://bandcamp.com/discover", "https://unsplash.com/t/nature",
                 "https://commons.wikimedia.org/wiki/Special:NewFiles", "https://www.wikidata.org/wiki/Special:RecentChanges", "https://www.openstreetmap.org/traces", "https://news.sky.com/",
                 "https://www.npr.org/", "https://www.nature.com/nature/articles", "https://journals.plos.org/plosone/", "https://ourworldindata.org/", "https://www.nasa.gov/news/",
                 "https://www.esa.int/Newsroom", "https://www.goodreads.com/list/show/1.Best_Books_Ever", "https://www.bbcgoodfood.com/recipes", "https://www.ikea.com/us/en/cat/chairs-fu002/",
                 "https://webscraper.io/test-sites/e-commerce/allinone", "https://demo.opencart.com/", "https://react.dev/learn", "https://tailwindcss.com/docs/installation",
                 "https://nodejs.org/en/blog", "https://www.rust-lang.org/learn", "https://kubernetes.io/docs/concepts/", "https://learn.microsoft.com/en-us/training/browse/",
                 "https://www.khanacademy.org/math", "https://www.freecodecamp.org/news/", "https://css-tricks.com/", "https://www.smashingmagazine.com/articles/", "https://www.eff.org/updates",
                 "https://www.phoronix.com/", "https://www.omgubuntu.co.uk/", "https://packages.fedoraproject.org/", "https://search.nixos.org/packages?query=python",
                 "https://formulae.brew.sh/formula/", "https://community.home-assistant.io/latest", "https://discuss.python.org/latest", "https://lichess.org/tournament",
                 "https://www.espn.com/", "https://www.dw.com/en/"],
    # the fourth one, for version 4
    "heldout4": ["https://www.postgresql.org/docs/current/index.html", "https://docs.djangoproject.com/en/stable/", "https://go.dev/doc/", "https://www.php.net/manual/en/langref.php",
                 "https://vuejs.org/guide/introduction.html", "https://getbootstrap.com/docs/5.3/components/buttons/", "https://www.typescriptlang.org/docs/", "https://laravel.com/docs",
                 "https://spring.io/projects", "https://packagist.org/explore/popular", "https://hackage.haskell.org/packages/browse", "https://metacpan.org/recent",
                 "https://repology.org/projects/", "https://gitea.com/explore/repos", "https://sourceforge.net/directory/", "https://godotengine.org/asset-library/asset",
                 "https://wiki.gentoo.org/wiki/Main_Page", "https://ubuntu.com/download", "https://www.gnu.org/software/software.html", "https://www.w3schools.com/html/",
                 "https://en.wiktionary.org/wiki/Wiktionary:Main_Page", "https://archive.org/details/texts", "https://musicbrainz.org/genres", "https://freesound.org/browse/",
                 "https://www.gog.com/en/games", "https://pubmed.ncbi.nlm.nih.gov/?term=sleep", "https://www.who.int/news", "https://www.gov.uk/browse",
                 "https://www.canada.ca/en/services.html", "https://www.loc.gov/collections/", "https://www.weather.gov/", "https://arstechnica.com/",
                 "https://www.theregister.com/", "https://slashdot.org/", "https://tildes.net/", "https://www.allrecipes.com/", "https://www.adafruit.com/categories",
                 "https://www.raspberrypi.com/products/", "https://www.worldometers.info/world-population/population-by-country/", "https://ocw.mit.edu/search/",
                 "https://www.coursera.org/browse", "https://xkcd.com/archive/"],
}
EVENTS = ["none", "none", "hover", "ticker", "toast_away", "image", "outline",               # still there, still right
          "banner", "banner", "insert", "insert", "insert_ticker", "remove_above", "reorder", "scroll", "scroll", "side",      # it moved
          "gone", "gone", "relabel", "toast_over", "modal", "zoom"]                            # gone, covered or something else

JS = r"""
(() => {
const T = window.__t = {};
let s = 1; const rnd = () => (s = (s * 16807) % 2147483647) / 2147483647, ri = (a, b) => a + Math.floor(rnd() * (b - a + 1)), pick = l => l[ri(0, l.length - 1)];
T.seed = n => { s = (n % 2147483646) + 1; for (let i = 0; i < 5; i++) rnd(); };
const CL = 'a[href],button,input:not([type=hidden]),select,textarea,summary,label,[role=button],[role=link],[role=tab],[role=checkbox],[role=menuitem],[role=option],[role=switch]';
const hit = (x, y) => { const e = document.elementFromPoint(x, y); return e && e.closest(CL) || null; };
const same = (a, b) => a === b || (a && b && a.tagName === 'A' && b.tagName === 'A' && a.href === b.href && !/^javascript|#$/.test(a.getAttribute('href') || '#'));
T.freeze = () => { const st = document.createElement('style'); st.textContent = '*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important;scroll-behavior:auto!important}'; document.head.append(st);
  for (const v of document.querySelectorAll('video,audio')) { try { v.pause(); } catch (e) {} } };
T.items = el => { for (let e = el; e && e.parentElement && e !== document.body; e = e.parentElement) { if (/^(TD|TH)$/.test(e.tagName)) continue; const p = e.parentElement;
    const sib = [...p.children].filter(c => c.tagName === e.tagName && c.className.toString().split(' ')[0] === e.className.toString().split(' ')[0] && c.offsetHeight > 8);
    const r = e.getBoundingClientRect(); const tops = new Set(sib.map(c => Math.round(c.getBoundingClientRect().top)));
    if (sib.length >= 3 && tops.size > sib.length * .6 && r.height < innerHeight * .6 && r.height > 12 && r.width > 40) return [e, sib]; } return null; };
T.choose = n => { let all = [...document.querySelectorAll(CL)].filter(e => { const r = e.getBoundingClientRect(); if (e.checkVisibility && !e.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) return false; if (r.width < 14 || r.height < 10 || r.width > 700 || r.height > 220) return false;
    const x = r.x + r.width / 2, y = r.y + r.height / 2; return x > 4 && y > 4 && x < innerWidth - 4 && y < innerHeight - 4 && hit(x, y) === e; });
  T.all = []; for (let i = 0; i < n && all.length; i++) T.all.push(all.splice(ri(0, all.length - 1), 1)[0]);
  // half of them controls that have lookalikes on the screen
  return T.all.length; };
T.aim = i => { const e = T.el = T.all[i], r = e.getBoundingClientRect(); // the model does not hit the exact middle
  for (let k = 0; k < 20; k++) { const x = r.x + r.width * (.5 + (rnd() + rnd() - 1) * .4), y = r.y + r.height * (.5 + (rnd() + rnd() - 1) * .35); if (hit(x, y) === e) { T.p = [x, y]; break; } T.p = [r.x + r.width / 2, r.y + r.height / 2]; }
  T.look = T.sig(e); T.wrongText = false;
  const alike = [...document.querySelectorAll(CL)].filter(o => o !== e && T.sig(o) === T.look && o.getBoundingClientRect().width > 0).length;
  return { p: T.p, box: [r.x, r.y, r.width, r.height], text: (e.innerText || e.value || e.getAttribute('aria-label') || e.title || '').trim().slice(0, 60), alike }; };
T.sig = e => e.tagName + '|' + (e.innerText || e.value || '').trim() + '|' + Math.round(e.offsetWidth) + 'x' + Math.round(e.offsetHeight);
const undo = []; const did = f => undo.push(f);
const put = (n, p, before) => { p.insertBefore(n, before); did(() => n.remove()); };
const css = (e, o) => { const was = e.getAttribute('style'); Object.assign(e.style, o); did(() => was === null ? e.removeAttribute('style') : e.setAttribute('style', was)); };
const take = e => { const p = e.parentNode, n = document.createComment(''); p.replaceChild(n, e); did(() => p.replaceChild(e, n)); };
const box = (t, st) => { const d = document.createElement('div'); d.textContent = t; Object.assign(d.style, { font: '15px sans-serif', boxSizing: 'border-box' }, st); return d; };
const dark = () => { for (let e = T.el; e; e = e.parentElement) { const c = getComputedStyle(e).backgroundColor.match(/[\d.]+/g) || [0, 0, 0, 0]; if (c.length < 4 || +c[3] > .5) if (!/^(BUTTON|INPUT)$/.test(e.tagName)) return (+c[0]) + (+c[1]) + (+c[2]) < 384; } return matchMedia('(prefers-color-scheme: dark)').matches; };
const words = ['Your trial ends in 3 days. Upgrade now.', 'We use cookies to improve this site.  Accept   Reject', 'New version available. Reload', 'Maintenance on Sunday 02:00 to 04:00 UTC', 'Welcome back! See what changed since your last visit.'];
const E = {
  none() {}, 
  hover() { const it = T.items(T.el); css(it ? it[0] : T.el, { backgroundColor: dark() ? '#2b3440' : '#eef3fb' }); },
  ticker(root) { const it = T.items(T.el); const r = root || (it ? it[0] : T.el.parentElement); const w = document.createTreeWalker(r, 4); let n, k = 0;
    const l = []; while (n = w.nextNode()) if (/\d/.test(n.data) && !T.el.contains(n)) l.push(n);
    for (const n of l.slice(0, 6)) { const was = n.data; n.data = was.replace(/\d+/, d => String((+d + ri(1, 3)) % 10 ** Math.max(1, d.length))); did(() => n.data = was); k++; } return k; },
  toast_away() { const [x, y] = T.p, right = x < innerWidth / 2, low = y < innerHeight / 2; put(box('Saved. Everything is up to date.', { position: 'fixed', zIndex: 2147483647, width: '320px', height: '70px', padding: '22px', background: '#222', color: '#fff', borderRadius: '8px', [right ? 'right' : 'left']: '24px', [low ? 'bottom' : 'top']: '24px' }), document.body, null); },
  image() { const im = [...document.querySelectorAll('img,svg,canvas')].filter(i => { const r = i.getBoundingClientRect(); return r.width > 14 && r.bottom > 0 && r.top < innerHeight && !i.contains(T.el) && !T.el.contains(i); });
    if (!im.length) return 0; const [x, y] = T.p; im.sort((a, b) => { const d = q => { const r = q.getBoundingClientRect(); return Math.hypot(r.x + r.width / 2 - x, r.y + r.height / 2 - y); }; return d(a) - d(b); }); for (const i of im.slice(0, 2)) css(i, { filter: 'hue-rotate(120deg) invert(.7)' }); },
  outline() { css(T.el, { outline: '2px solid #2f7de1', outlineOffset: '1px' }); },
  banner() { const h = ri(28, 150); put(box(pick(words), { height: h + 'px', padding: '6px 16px', background: pick(['#fff4ce', '#1f6feb', '#e8f5e9', '#333']), color: '#777', width: '100%' }), document.documentElement, document.body);
    for (const e of document.querySelectorAll('body *')) { const c = getComputedStyle(e); if ((c.position === 'fixed' || c.position === 'absolute' && e.offsetParent === document.body) && c.top !== 'auto' && parseFloat(c.top) < innerHeight) css(e, { top: parseFloat(c.top) + h + 'px' }); } },
  insert() { const it = T.items(T.el); if (!it) return 0; const [e, sib] = it, at = sib.indexOf(e), before = sib[ri(0, at)];
    for (let k = ri(1, 2); k > 0; k--) { const c = pick(sib.filter(q => q !== e)).cloneNode(true); c.removeAttribute('id'); const w = document.createTreeWalker(c, 4); let n; while (n = w.nextNode()) if (n.data.trim().length > 7) n.data = n.data.split(' ').reverse().join(' '); for (const a of c.querySelectorAll('a')) a.href = '#new' + ri(1, 1e6); put(c, before.parentNode, before); } },
  insert_ticker() { const r = E.insert(); if (r === 0) return 0; E.ticker(); },
  remove_above() { const it = T.items(T.el); if (!it) return 0; const [e, sib] = it, at = sib.indexOf(e); if (at < 1) return 0; take(sib[ri(0, at - 1)]); },
  reorder() { const it = T.items(T.el); if (!it) return 0; const [e, sib] = it, p = e.parentNode; const l = sib.filter(c => c.parentNode === p); const marks = l.map(c => { const m = document.createComment(''); p.insertBefore(m, c); return m; });
    const o = l.slice(); for (let i = o.length - 1; i > 0; i--) { const j = ri(0, i); [o[i], o[j]] = [o[j], o[i]]; } o.forEach((c, i) => p.insertBefore(c, marks[i])); did(() => { l.forEach((c, i) => p.insertBefore(c, marks[i])); marks.forEach(m => m.remove()); }); },
  scroll() { const cand = [document.scrollingElement]; for (let e = T.el.parentElement; e; e = e.parentElement) if (e.scrollHeight > e.clientHeight + 30 && /auto|scroll/.test(getComputedStyle(e).overflowY)) cand.unshift(e);
    for (const c of cand) { const was = c.scrollTop; c.scrollTop = was + pick([-1, 1, 1]) * ri(20, 320); if (Math.abs(c.scrollTop - was) < 8) c.scrollTop = was + ri(40, 200); if (c.scrollTop !== was) { did(() => c.scrollTop = was); return 1; } } return 0; },
  side() { css(document.body, { paddingLeft: ri(40, 260) + 'px', boxSizing: 'border-box' }); },
  gone() { const it = T.items(T.el); take(it ? it[0] : T.el); T.none = 1; },
  relabel() { const e = T.el; if (e.offsetHeight > 60) return 0;       // a large card with a small heading: a click on it is still right
    const w = document.createTreeWalker(e, 4); let n, k = 0; while (n = w.nextNode()) if (n.data.trim().length > 1) { const was = n.data; n.data = pick(['Delete all', 'Buy now', 'Report', 'Remove', 'Log out', 'Publish', 'Leave group']); did(() => n.data = was); k++; break; } if (!k) return 0; T.none = 1; },
  toast_over() { const [x, y] = T.p; put(box(pick(words), { position: 'fixed', zIndex: 2147483647, left: Math.max(0, x - ri(60, 260)) + 'px', top: Math.max(0, y - ri(20, 60)) + 'px', width: '330px', height: '90px', padding: '16px', background: pick(['#fff', '#222', '#fff4ce']), color: '#888', border: '1px solid #999', borderRadius: '8px' }), document.body, null); },
  modal() { const d = box('', { position: 'fixed', inset: '0', zIndex: 2147483646, background: 'rgba(0,0,0,' + pick(['.35', '.5', '.6']) + ')' }); d.append(box('Subscribe to our newsletter', { position: 'absolute', left: '35%', top: '32%', width: '30%', height: '30%', background: '#fff', color: '#222', padding: '40px', borderRadius: '10px', fontSize: '22px' })); put(d, document.body, null); },
  zoom() { css(document.body, { zoom: pick(['1.1', '1.25', '.9']) }); },
};
T.change = name => { T.none = 0; const r = E[name](); return r === 0 ? 0 : 1; };
T.truth = () => { // where a click would reach the target now: points every 3 px
  if (T.none) return []; const out = []; const els = [T.el, ...[...document.querySelectorAll('a[href]')].filter(a => a !== T.el && same(a, T.el))].slice(0, 6);
  for (const e of els) for (const r of e.getClientRects()) { const x0 = Math.max(0, r.x), y0 = Math.max(0, r.y), x1 = Math.min(innerWidth - 1, r.right), y1 = Math.min(innerHeight - 1, r.bottom);
    for (let y = y0 + 1; y < y1; y += 3) for (let x = x0 + 1; x < x1; x += 3) { const h = hit(x, y); if (h && same(h, T.el)) out.push(Math.round(x), Math.round(y)); } } return out.slice(0, 24000); };
T.at = () => { const r = T.el.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; };
T.back = () => { while (undo.length) undo.pop()(); const r = T.el.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; };
})();
"""


class Chrome:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="follow-chrome-")
        self.p = subprocess.Popen(["nice", "-n", "15", "google-chrome-stable", "--headless=new", "--disable-extensions", "--remote-debugging-port=0", f"--user-data-dir={self.dir}", f"--window-size={W},{H}",
                                   "--hide-scrollbars", "--no-first-run", "--mute-audio", "--disable-gpu", "--remote-allow-origins=*", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        f = Path(self.dir, "DevToolsActivePort")
        while not f.exists():
            time.sleep(0.1)
        port = f.read_text().split()[0]
        time.sleep(0.3)
        tab = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json")) if t["type"] == "page")
        self.ws, self.n = connect(tab["webSocketDebuggerUrl"], max_size=None), 0
        self("Page.enable")
        self("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=1, mobile=False)

    def __call__(self, method, **params):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            m = json.loads(self.ws.recv(timeout=60))
            if m.get("id") == self.n:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m["result"]

    def js(self, code):
        r = self("Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r:
            raise RuntimeError(str(r["exceptionDetails"])[:300])
        return r["result"].get("value")

    def shot(self):
        self.js("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
        png = base64.b64decode(self("Page.captureScreenshot", format="png", optimizeForSpeed=True)["data"])
        return np.asarray(Image.open(io.BytesIO(png)).convert("L"))      # full size: a thing that only moved is the same pixels at another place

    def close(self):
        self.p.terminate()
        self.p.wait(10)
        shutil.rmtree(self.dir, ignore_errors=True)      # its profile: 40 to 170 MB


def pack(a):
    return np.frombuffer(zlib.compress(a.tobytes(), 1), np.uint8)


def page(c, name, url, n, seed, out):
    c("Page.navigate", url=url)
    time.sleep(1 if url.startswith("file") else 9)
    c.js(JS)
    c.js(f"__t.freeze(); __t.seed({seed}); 1")
    rng = random.Random(seed)
    if not url.startswith("file"):
        c.js(f"scrollTo(0, {rng.choice([0, 200, 500])}); 1")
        time.sleep(1.5)
    base = c.shot()
    if np.abs(base.astype(int) - c.shot()).max() > 40:
        print(f"  {name}: moves by itself", flush=True)
    k = c.js(f"__t.choose({n})")
    data, meta = {"base": pack(base)}, []
    for i in range(k):
        ev = rng.choice(EVENTS)
        c.js(f"__t.seed({seed * 1000 + i}); 1")
        a = c.js(f"__t.aim({i})")
        was = c.shot()                  # what the model sees is the page of this moment: it may have changed by itself since the first picture
        if max(abs(p - q) for p, q in zip(c.js("__t.at()"), a["box"])) > 1:
            continue                    # and just now
        if not c.js(f"__t.change({ev!r})"):
            c.js("__t.back()")
            continue
        there = c.js("__t.at()")
        now = c.shot()
        truth = c.js("__t.truth()")
        still = max(abs(p - q) for p, q in zip(c.js("__t.at()"), there)) <= 1        # or the page moved by itself while the picture was taken, and the truth belongs to another one
        back = c.js("__t.back()")
        x, y, w, h = (int(v) for v in a["box"])
        if not still:
            continue
        if ev == "relabel" and (np.abs(was[max(0, y):y + h, max(0, x):x + w].astype(int) - now[max(0, y):y + h, max(0, x):x + w]) > 40).sum() < 0.02 * w * h:
            continue        # next to nothing to see: a word for screen readers only, or the initials at the edge of a long line (5 of 110 in the sets before)
        if not np.array_equal(was, base):
            data[f"was{len(meta)}"] = pack(was)
        data[f"now{len(meta)}"], data[f"truth{len(meta)}"] = pack(now), np.array(truth, np.int16).reshape(-1, 2)
        meta.append({"page": name, "event": ev, **a})
        if max(abs(p - q) for p, q in zip(back, a["box"])) > 1:
            print(f"  {name}: {ev} could not be taken back; stopping this page after {len(meta)}", flush=True)
            break
    data["meta"] = np.array(json.dumps(meta))
    np.savez(out / f"{name}.npz", **data)
    print(f"{name}: {len(meta)} cases from {k} targets; last shot same as first: {np.abs(c.shot().astype(int) - base).max() < 40}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set", choices=list(REAL))
    ap.add_argument("--per-page", type=int, default=60)
    ap.add_argument("--seeds", type=int, nargs="*", default=[1, 2, 3, 4])
    ap.add_argument("--part", default="0/1", help="k/n: every n-th page, to run several at once")
    ap.add_argument("--only")
    a = ap.parse_args()
    out = OUT / a.set
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(f"{p.stem}-{s}", f"file://{p}?seed={s}", s) for p in sorted((ROOT / "bench/follow_pages" / a.set).glob("*.html")) for s in a.seeds]
    jobs += [("web-" + u.split("//")[1].replace("www.", "").strip("/").replace("/", "_").split("?")[0], u, 7) for u in REAL[a.set]]
    k, n = map(int, a.part.split("/"))
    jobs = jobs[k::n]
    c = Chrome()
    try:
        for name, url, seed in jobs:
            if a.only and a.only not in name:
                continue
            try:
                page(c, name, url, a.per_page, seed + (0 if a.set == "tune" else 500), out)
            except Exception as e:  # noqa: BLE001  one page that does not load must not end the run
                print(f"{name}: {e!r}"[:300], flush=True)
    finally:
        c.close()


if __name__ == "__main__":
    sys.exit(main())
