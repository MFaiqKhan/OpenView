"""What happens between looking and clicking, and when the screen share ends. In a private headless KWin.
Run: scripts/contained.sh -- .venv/bin/python tests/moving_page.py [firefox|chrome]   (one browser each: two runs at the same time)"""
import http.server
import os
import sys
import threading
import time
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

BROWSERS = [x for x in sys.argv[1:] if x in ("firefox", "chrome")] or ["firefox", "chrome"]
sb = Sandbox("mv" + "".join(x[0] for x in BROWSERS), {"firefox": 74, "chrome": 73}[BROWSERS[0]], kind="wayland").start(fresh=True)
ok, out = [], os.environ.get("MOVING_PAGE_OUT")       # a folder: keep the pictures of every click by position
# "Buy" stands right above "Cancel". A banner of the same height comes late: then Buy is where Cancel was
PAGE = b"""<!doctype html><title>Moving page</title><style>*{margin:0} button,#b{display:block;height:60px;width:300px;font-size:20px}</style>
<div id=bar></div><div id=all><button onclick="said('Buy')">Buy</button><button id=c onclick="said('Cancel')">Cancel</button><button id=f onclick="said(this.textContent)">Follow Ann</button></div>
<div id=list hidden></div><div id=shelf style="position:relative;height:170px;overflow:hidden"></div>
<script>let on=0;const WHO=['Ann Archer','Bob Baker','Cid Carter','Dora Dunn','Eve Eaton'];
function row(n){let d=document.createElement('div');d.style='display:flex;justify-content:space-between;align-items:center;width:620px;height:52px;border-bottom:1px solid #ccc;font:16px sans-serif';
let s=document.createElement('span');s.textContent=n;let b=document.createElement('button');b.textContent='Follow';b.style='height:32px;width:110px;font-size:15px';b.onclick=()=>said(n);b.setAttribute('aria-label','Follow '+n);d.append(s,b);return d}
function people(){all.hidden=true;all.style.display='none';list.hidden=false;list.replaceChildren(...WHO.map(row))}
function slide(){let h=0,t=setInterval(()=>{h+=6;bar.style.height=h+'px';if(h>=60)clearInterval(t)},60)}
function cards(){on++;all.style.display='none';let h=document.createElement('div');h.id='hold';h.style='position:absolute;left:0;top:0;width:2600px;height:170px';
WHO.concat(WHO.map(n=>n+' 2'),WHO.map(n=>n+' 3')).forEach((n,i)=>{let c=document.createElement('div');c.style='position:absolute;top:8px;width:150px;height:140px;border:1px solid #999;font:16px sans-serif;left:'+(8+i*165)+'px';
let s=document.createElement('p');s.textContent=n;s.style='margin:12px';let b=document.createElement('button');b.textContent='Buy';b.style='position:absolute;left:12px;bottom:12px;height:34px;width:100px;font-size:15px';b.onclick=()=>said(n);b.setAttribute('aria-label','Buy '+n);c.append(s,b);h.append(c)});shelf.replaceChildren(h)}
function fields(){cards();for(let b of hold.querySelectorAll('button')){let i=document.createElement('input'),n=b.getAttribute('aria-label').slice(4);i.style=b.style.cssText;i.setAttribute('aria-label','Note for '+n);i.oninput=()=>said(n+': '+i.value);b.replaceWith(i)}}
function veil(is){let v=document.getElementById('v');if(v)v.remove();if(is){v=document.createElement('div');v.id='v';v.textContent='We use cookies';v.onclick=()=>said('the message');v.style='position:absolute;left:0;top:0;width:800px;height:170px;background:#223;color:#fff;font:20px sans-serif';shelf.append(v)}}
function roll(v,far){let t0=performance.now(),me=++on;(function f(t){if(me!=on)return;let x=Math.min(far,(t-t0)/1000*v);hold.style.transform='translateX('+-x+'px)';if(x<far)requestAnimationFrame(f)})(t0)}
function said(x){fetch('/said?'+x.replace(' ','+'))}
async function ask(){let t=await (await fetch('/do'+location.pathname)).text(); if(t){eval(t);requestAnimationFrame(()=>requestAnimationFrame(()=>fetch('/did')))} setTimeout(ask,50)} ask()</script>"""
todo, said, did = {"firefox": [], "chrome": []}, [], threading.Event()      # one list each: both pages stay open


def change_page(js, wait):
    """The page does this, and has drawn it; so long after that the click comes."""
    if js:
        did.clear()
        todo[browser].append(js)
        did.wait(5)
    time.sleep(wait)


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass

    def do_GET(self):
        body = b""
        if self.path[1:] in todo:
            body = PAGE
        elif self.path.startswith("/do/"):
            now = todo[self.path[4:]]
            body = now.pop(0).encode() if now else b""
        elif self.path == "/did":
            did.set()
        elif self.path.startswith("/said?"):
            said.append(self.path[6:].replace("+", " ").replace("%20", " "))
        self.send_response(200)
        self.send_header("Content-Type", "text/html" if body == PAGE else "text/plain")
        self.end_headers()
        self.wfile.write(body)


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from gi.repository import GLib
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop().start()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    a = Agent(b, None, home=str(sb.home), launcher=sb.launch, options=Options(speed="fast"), sandbox=True)
    a._fresh("x")

    def find(name, wait=0.0, role="button"):
        t0 = time.time()
        while True:
            a._elements = {e.id: e for e in b.snapshot()}      # as before every answer of the model
            e = next((e for e in a._elements.values() if e.name == name and role in e.role), None)
            if e is not None or time.time() - t0 >= wait:
                return e
            time.sleep(0.4)

    def click_after(name, change, film=True):
        """The model sees the button; the page changes; then the click comes. film: a model that sees pictures, so what the screen shows meanwhile is kept."""
        said.clear()
        e = find(name)
        if e is None:
            return f"no {name!r}: {[x.name for x in b.snapshot()][:20]}", []
        was, a._front, a._still = e.box, a._front_id(), a._take_still()
        b.remember(film)
        change_page(change, 0.5)
        try:
            a._click_el(e)
        except ValueError as err:
            time.sleep(0.4)
            return str(err), list(said)
        time.sleep(0.5)
        return list(said), was, e.box

    def type_after(name, change):
        """The model wants to write into this field; the page changes; then it is done."""
        said.clear()
        e = find(name, role="entry")
        if e is None:
            return f"no {name!r}: {[x.name for x in b.snapshot()][:20]}"
        a._front, a._still = a._front_id(), a._take_still()
        a._remember()
        change_page(change, 0.5)
        b.hands_busy(True)               # what is typed now is OpenView's own
        try:
            r = a.execute({"action": "type", "thought": "", "id": e.id, "text": "hello"})
            time.sleep(0.15)
        finally:
            b.hands_busy(False)
        time.sleep(0.5)
        return list(said)[-1:], r

    def click_at(name, change, wait=0.5):
        """The model points at the button in the picture; the page changes; then the click comes."""
        said.clear()
        e = find(name)
        if e is None:
            return f"no {name!r}: {[x.name for x in b.snapshot()][:20]}", []
        time.sleep(0.4)
        (W, H), (x, y) = b.screen_size(), e.center
        a._front, a._still = a._front_id(), a._take_still()
        a._remember()
        change_page(change, wait)
        came = not np.array_equal(b.still(True).pixels, a._still.pixels)      # once in seven runs a new label was clicked as if it were the old one: had its picture come at all?
        t0 = time.time()
        try:
            r = a.execute({"action": "click", "thought": "", "x": (x - 20) / W * 1000, "y": y / H * 1000})
        except ValueError as err:
            r = str(err)
        t = time.time() - t0
        if out:
            now = b.still(True)
            np.savez_compressed(f"{out}/{browser}-{len(ok)}.npz", was=a._still.pixels, now=now.pixels, p=[x - 20, y], tip=a._still.tip, box=a._still.box)
        time.sleep(0.5)
        return r, list(said), f"{t:.2f} s", "" if came or not change else "the picture of the change had NOT come before the click"

    a._blind_guess = lambda *k: False       # a model that sees the picture
    for browser in BROWSERS:
        sb.launch(browser, f"http://127.0.0.1:{srv.server_address[1]}/{browser}", *(("--width", "800", "--height", "560") if browser == "firefox" else ("--window-size=820,600",)))
        t0 = time.time()
        while time.time() - t0 < 30 and not ("Moving" in (b.active_window() or {}).get("title", "") and browser in (b.active_window() or {}).get("app", "").lower()):
            time.sleep(0.3)
        find("Cancel", 20)
        time.sleep(1.0)
        r = click_after("Cancel", "")
        check(f"{browser}: a click on a page that stands still", r[0] == ["Cancel"], r)
        r = click_after("Cancel", "bar.style.height='60px'")
        check(f"{browser}: a banner pushed the page down: Cancel is clicked, not Buy", r[0] == ["Cancel"] and r[2][1] == r[1][1] + 60, r)
        r = click_after("Cancel", "document.body.style.paddingTop='900px'")
        check(f"{browser}: pushed out of sight: scrolled to and clicked", r[0] == ["Cancel"] and r[2] != r[1], r)
        todo[browser].append("document.body.style.paddingTop='0px'; bar.style.height='0px'; scrollTo(0,0)")
        time.sleep(0.8)
        r = click_at("Cancel", "")
        check(f"{browser}: by position, the page stands still", r[1] == ["Cancel"], r)
        r = click_at("Cancel", "bar.style.height='60px'")
        check(f"{browser}: by position, a banner came: Cancel is clicked, not Buy", r[1] == ["Cancel"], r)
        r = click_at("Cancel", "bar.style.height='0px'")
        check(f"{browser}: by position, the banner went away again", r[1] == ["Cancel"], r)
        r = click_at("Cancel", "slide()", wait=0.05)
        check(f"{browser}: by position, a banner that slides in: waited for, then Cancel", r[1] == ["Cancel"], r)
        todo[browser].append("bar.style.height='0px'")
        time.sleep(0.5)
        r = click_at("Cancel", "c.textContent='Buy now'")
        check(f"{browser}: by position, the button says something else: not clicked", r[0].startswith("NOT clicked") and not r[1], r)
        todo[browser].append("c.textContent='Cancel'; people()")
        time.sleep(0.8)
        r = click_at("Follow Cid Carter", "list.prepend(row('Zed Zorn'))")
        check(f"{browser}: by position, one more person at the top of five same buttons: still Cid", r[1] == ["Cid Carter"], r)
        r = click_at("Follow Cid Carter", "list.children[3].remove()")
        check(f"{browser}: by position, that person is gone: nobody else is followed", r[0].startswith("NOT clicked") and not r[1], r)
        todo[browser].append("list.hidden=true; list.replaceChildren(); all.hidden=false; all.style.display=''; bar.style.height='0px'")
        time.sleep(0.8)
        r = click_after("Follow Ann", "f.textContent='Follow Bob'")
        check(f"{browser}: the same button says another name now: not clicked", "Follow Bob" in r[0] and not r[1], r)
        r = click_after("Follow Bob", "f.remove()")
        check(f"{browser}: a button that is gone is not clicked", str(r[0]).startswith("NOT clicked") and not r[1], r)

        todo[browser].append("cards()")
        time.sleep(0.8)
        r = click_after("Buy Dora Dunn", "roll(800,165)")
        check(f"{browser}: a row of cards slid on by one and stands still: Dora's button, not her neighbour's", r[0] == ["Dora Dunn"], r)
        r = click_after("Buy Eve Eaton", "roll(800,330)")
        check(f"{browser}: the same again, already listed at the wrong place", r[0] == ["Eve Eaton"], r)
        todo[browser].append("cards()")
        time.sleep(0.8)
        r = click_at("Buy Dora Dunn", "roll(150,900)")
        check(f"{browser}: by position, the cards keep moving: Dora's button is hit on its way", r[1] == ["Dora Dunn"], r)
        todo[browser].append("cards()")
        time.sleep(0.8)
        r = click_after("Buy Dora Dunn", "roll(150,900)")
        check(f"{browser}: by its id, while the cards keep moving", r[0] == ["Dora Dunn"], r)
        todo[browser].append("cards()")
        time.sleep(0.8)
        r = click_at("Buy Ann Archer", "")
        check(f"{browser}: by position on a card that stands still", r[1] == ["Ann Archer"], r)
        r = click_after("Buy Dora Dunn", "roll(800,165)", film=False)
        check(f"{browser}: right after a mouse click the row slid on by one, and the model sees no pictures: Dora's button", r[0] == ["Dora Dunn"], r)
        r = click_after("Buy Dora Dunn", "veil(true)")
        check(f"{browser}: a message came in front of it: neither is clicked", str(r[0]).startswith("NOT clicked: something came in front") and not r[1], r)
        r = click_after("Buy Dora Dunn", "")
        check(f"{browser}: the message was seen, and the button is wanted all the same: it is pressed behind it", r[0] == ["Dora Dunn"], r)
        todo[browser].append("veil(false); fields()")
        time.sleep(0.8)
        r = type_after("Note for Dora Dunn", "")
        check(f"{browser}: writing into the field of a card", r[0] == ["Dora Dunn: hello"], r)
        r = type_after("Note for Eve Eaton", "roll(800,165)")
        check(f"{browser}: the row slid on by one: the text lands in Eve's field", r[0] == ["Eve Eaton: hello"], r)
        todo[browser].append("cards(); roll(150,900)")
        with mock.patch.object(wayland, "LONGEST", 0.8):          # nobody clicks: a question stays open, or a coding agent has looked and gone
            b.remember()
            time.sleep(0.6)
            n = len(b.memory.shots) if b.memory is not None else 0
            time.sleep(0.8)
            gone = b.memory is None and not b._takers
        b.remember()
        time.sleep(0.3)
        n = n, len(b.memory.shots) if b.memory is not None else 0
        b.remember(False)
        check(f"{browser}: nobody clicks: what was kept of the screen goes, and the next look starts anew", min(n) >= 2 and gone and b.memory is None and not b._takers, (n, gone))
        e = [round(1000 * q) for q in b.echoes.get((b.active_window() or {}).get("cls") or "", ())]
        check(f"{browser}: it was measured how long a click takes to show", len(e) >= 2 and all(40 <= q <= 160 for q in e), e)

    check("the share is fine", b.share_lost() == "", b.share_lost())
    first = b.session
    try:      # what KDE's "stop sharing" does: its side of the portal closes the session
        b.bus.call_sync("org.freedesktop.impl.portal.desktop.kde", b.session, "org.freedesktop.impl.portal.Session", "Close", None, None, 0, 5000, None)
    except GLib.Error as e:
        print("close:", e.message)
    t0 = time.time()
    while not b.share_lost() and time.time() - t0 < 5:
        time.sleep(0.1)
    check("ending the share is noticed", b.share_lost() == "stopped", b.share_lost())
    b.share_again()
    time.sleep(0.5)
    ts = b.frame()[1]
    b.move(200, 200)
    time.sleep(0.8)
    check("shared again: new pictures and a working mouse", b.session != first and b.frame()[1] > ts and tuple(b._cursor) == (200, 200) and b.share_lost() == "", (b._cursor, b.share_lost()))
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
