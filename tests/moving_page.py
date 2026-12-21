"""What happens between looking and clicking, and when the screen share ends. In a private headless KWin.
Run: scripts/contained.sh -- .venv/bin/python tests/moving_page.py"""
import http.server
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

sb = Sandbox("mv", 74, kind="wayland").start(fresh=True)
ok = []
# "Buy" stands right above "Cancel". A banner of the same height comes late: then Buy is where Cancel was
PAGE = b"""<!doctype html><title>Moving page</title><style>*{margin:0} button,#b{display:block;height:60px;width:300px;font-size:20px}</style>
<div id=bar></div><button onclick="said('Buy')">Buy</button><button id=c onclick="said('Cancel')">Cancel</button><button id=f onclick="said(this.textContent)">Follow Ann</button>
<script>function said(x){fetch('/said?'+x.replace(' ','+'))}
async function ask(){let t=await (await fetch('/do'+location.pathname)).text(); if(t) eval(t); setTimeout(ask,50)} ask()</script>"""
todo, said = {"firefox": [], "chrome": []}, []      # one list each: both pages stay open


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
        elif self.path.startswith("/said?"):
            said.append(self.path[6:].replace("+", " "))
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

    def find(name, wait=0.0):
        t0 = time.time()
        while True:
            e = next((e for e in b.snapshot() if e.name == name and "button" in e.role), None)
            if e is not None or time.time() - t0 >= wait:
                return e
            time.sleep(0.4)

    def click_after(name, change):
        """The model sees the button; the page changes; then the click comes."""
        said.clear()
        e = find(name)
        if e is None:
            return f"no {name!r}: {[x.name for x in b.snapshot()][:20]}"
        was = e.box
        todo[browser].append(change)
        time.sleep(0.6)
        try:
            a._click_el(e)
        except ValueError as err:
            time.sleep(0.4)
            return str(err), list(said)
        time.sleep(0.5)
        return list(said), was, e.box

    for browser in ("firefox", "chrome"):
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
        r = click_after("Follow Ann", "f.textContent='Follow Bob'")
        check(f"{browser}: the same button says another name now: not clicked", "Follow Bob" in r[0] and not r[1], r)
        r = click_after("Follow Bob", "f.remove()")
        check(f"{browser}: a button that is gone is not clicked", str(r[0]).startswith("NOT clicked") and not r[1], r)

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
