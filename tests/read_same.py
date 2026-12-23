"""The list of what is on the screen must be the same whether it is read question by question or in bulk (tandem/bulk.py).
Run: scripts/contained.sh -- .venv/bin/python tests/read_same.py [firefox chrome editor files settings dialog code]
Each program is read in the old way, in the new way, and in the old way again: what differs between the two old readings has changed by itself."""
import http.server
import os
import signal
import statistics as st
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

want = sys.argv[1:] or ["firefox", "chrome", "editor", "files", "settings", "dialog"]
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, "" if cond else extra, flush=True)


FORM = "<h1>Book a room</h1><form>" + "".join(f"<p><label>{n} <input name=a{i} value='{n} {i}'></label></p>" for i, n in enumerate(["Name", "E-mail", "Street", "Town"])) + \
    "<p><label>Room <select><option>Small<option selected>Large<option>Huge</select></label></p><p><input type=checkbox checked> Send me news</p><p><label><input type=radio name=r checked> Card</label>" \
    "<label><input type=radio name=r> Cash</label></p><p><label>Secret <input type=password value=abc></label></p><p><label>How many <input type=number value=3></label></p>" \
    "<p><label>Note <textarea>two\nlines 😀 and more</textarea></label></p><button>Book</button><button disabled>Never</button></form>"
SHOP = "<h1>Shop</h1>" + "".join(f"<article><h2>Kettle {i}</h2><p>Steel, {i % 5 + 1} litres 😀, two years of warranty.</p><p>Price: ${10 + i * 3}.50</p><p><a href='#{i}'>Details</a> <button>Add to cart</button></p></article>" for i in range(60))
TEXT = "<h1>A long article</h1>" + "".join(f"<h2>Part {i}</h2>" + "".join(f"<p>In part {i}, sentence {j} says <a href='#a{i}{j}'>something</a> about <b>the matter</b> and quotes <a href='#b{i}{j}'>a source</a>.</p>" for j in range(8)) for i in range(40))
ODD = "<h1>Odd things</h1><div contenteditable style='border:1px solid;padding:4px'><p>Rich <b>text</b> here</p><p>second line</p></div>" \
    "<table border=1><tr><th>Town<th>Fare</tr>" + "".join(f"<tr><td>Town {i}<td>{i * 7}</tr>" for i in range(30)) + "</table>" \
    "<ul>" + "".join(f"<li>Item {i}<ul><li>below {i}</ul>" for i in range(12)) + "</ul>" \
    "<div role=dialog aria-label='Cookies' style='position:fixed;right:20px;bottom:20px;border:1px solid;background:#ff9;padding:12px'><p>We use cookies.</p><button>Accept</button><button>Reject all</button></div>" \
    "<iframe srcdoc=\"<h2>Inside</h2><button>In the frame</button><input aria-label='Code'>\" style='width:300px;height:120px'></iframe>" \
    "<p hidden>never shown</p><p style='visibility:hidden'>not visible</p><img alt='A red square' width=20 height=20 src='data:image/gif;base64,R0lGODlhAQABAIAAAAUEBAAAACwAAAAAAQABAAACAkQBADs='>" \
    "<div role=slider aria-label=Volume aria-valuenow=40 tabindex=0 style='width:100px;height:20px;background:#ccc'></div><div role=switch aria-checked=true aria-label='Dark mode' tabindex=0>on</div>" \
    "<p dir=rtl>مرحبا بالعالم</p><p>汉字 and Кириллица</p><details><summary>More</summary><p>folded away</p></details><dl><dt>Term<dd>What it means</dl><blockquote>Quoted</blockquote><pre>code  here</pre>"
PAGES = {"form": FORM, "shop": SHOP, "article": TEXT, "odd": ODD}


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass

    def do_GET(self):
        n = self.path.strip("/")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(f"<!doctype html><title>{n} page</title><style>body{{font:16px sans-serif;margin:24px}}input,textarea{{caret-color:transparent}}</style>{PAGES.get(n, '')}".encode())


sb = Sandbox("sm", 79, kind="wayland").start(fresh=True)
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from tandem import a11y_linux as ax
    from tandem import bulk
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop().start()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def read(way):
        os.environ["TANDEM_BULK"] = way
        t = time.perf_counter()
        els = b.snapshot(max_elems=400)
        return els, (time.perf_counter() - t) * 1000

    def told(e):
        return {k: getattr(e, k, None) for k in ("role", "name", "box", "states", "actions", "value", "near", "form", "options", "page", "layer", "win", "raw", "off", "pane", "place", "app", "pid")}

    def same(what):
        """Compares until the screen holds still for three readings."""
        for _ in range(8):
            (old, a), (new, z), (old2, c) = read("off"), read("on"), read("off")
            if [told(e) for e in old] == [told(e) for e in old2]:
                break
            time.sleep(0.4)
        else:
            return check(f"{what}: the screen holds still", False)
        used = ax.LAST[2] is not None and time.time() - ax.LAST[0] < 3
        bad = []
        for i in range(max(len(old), len(new))):
            x, y = told(old[i]) if i < len(old) else {}, told(new[i]) if i < len(new) else {}
            if x != y:
                bad.append(f"{i}: " + "; ".join(f"{k}: {x.get(k)!r} -> {y.get(k)!r}" for k in sorted({*x, *y}) if x.get(k) != y.get(k))[:300])
        quick = st.median(read("on")[1] for _ in range(5))
        slow = st.median(read("off")[1] for _ in range(3))
        check(f"{what}: {len(old)} things, the same list ({slow:.0f} ms before, {quick:.0f} ms now{'' if used else ', NOT read in bulk'})", not bad and used,
              f"{len(old)} and {len(new)} things, {len(bad)} differ\n   " + "\n   ".join(bad[:12]))
        t = time.perf_counter()
        wrong = [e.name for e, o in zip(new, old) if getattr(e.acc, "path", 1) != getattr(o.acc, "path", 2) or (e.doc is None) != (o.doc is None) or e.doc is not None and e.doc.path != o.doc.path]
        os.environ["TANDEM_BULK"], ax.EVERYTHING = "off", True
        front, have = (b.active_window() or {}).get("title", ""), {(e.role, e.name, e.box) for e in new}
        lost = [(e.role, e.name[:40], e.win[:30]) for e in b.snapshot(max_elems=400) if (e.win == front or not e.win) and (e.role, e.name, e.box) not in have]
        ax.EVERYTHING = False
        check(f"{what}: nothing of the window in front is left out", not lost or len(new) >= 380, lost[:8])
        check(f"{what}: each one leads to the library's own object ({(time.perf_counter() - t) * 1000:.0f} ms for all)", not wrong, wrong[:8])
        at = [(e.name, ax.now_at(e), ax.now_at(o)) for e, o in zip(new[:60], old[:60])]
        check(f"{what}: asked again right before a click, both say the same", all(x == y for _, x, y in at), [x for x in at if x[1] != x[2]][:6])
        return new

    def wait_for(title, limit=25):
        t0 = time.time()
        while time.time() - t0 < limit:
            if title.lower() in (b.active_window() or {}).get("title", "").lower():
                return True
            time.sleep(0.2)
        print("   in front:", b.active_window(), flush=True)
        return False

    def start(argv, toolkit="plain"):
        sb.apps.append(subprocess.Popen(argv, env=sb.app_env(toolkit), cwd=sb.home, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True))
        return sb.apps[-1]

    for browser in ("firefox", "chrome"):
        if browser not in want:
            continue
        for n in PAGES:
            sb.launch(browser, f"http://127.0.0.1:{srv.server_address[1]}/{n}")
            check(f"{browser}, {n}: it opens", wait_for(f"{n} page"))
            time.sleep(2.5)
            same(f"{browser}, {n}")
        if browser == "firefox":        # a program that hangs: the reading ends, and in about the same time
            pid = b.active_window()["pid"]
            got = {}
            for way in ("off", "on"):
                os.kill(pid, signal.SIGSTOP)
                t = time.time()
                try:
                    read(way)
                    how = "a list"
                except Exception as e:  # noqa: BLE001
                    how = type(e).__name__
                got[way] = how, round(time.time() - t, 1)
                os.kill(pid, signal.SIGCONT)
                time.sleep(1.5)
            check(f"{browser} hangs: {got}", got["off"][0] == got["on"][0] and got["on"][1] <= got["off"][1] + 1, got)
            same("firefox, after it hung")
    if "editor" in want:
        (sb.home / "Documents").mkdir(exist_ok=True)
        (sb.home / "Documents/list.txt").write_text("milk\nbread 😀\n" + "".join(f"line {i}\n" for i in range(200)))
        sb.launch("text editor", str(sb.home / "Documents/list.txt"))
        check("editor: it opens", wait_for("list.txt"))
        time.sleep(1)
        same("editor")
        b.key("ctrl+o")
        time.sleep(1.5)
        same("editor, its Open window")
        b.key("Escape")
        time.sleep(0.5)
        b.key("alt+e")
        time.sleep(0.8)
        same("editor, a menu open")
        b.key("Escape")
    if "files" in want:
        for i in range(120):
            (sb.home / "Pictures").mkdir(exist_ok=True)
            (sb.home / f"Pictures/pic-{i:03}.txt").write_text("x" * i)
        sb.launch("file manager", str(sb.home / "Pictures"))
        check("files: it opens", wait_for("Pictures"))
        time.sleep(1.5)
        same("files")
        b.key("ctrl+3")
        time.sleep(1)
        same("files, as a table")
        b.key("shift+F10")
        time.sleep(1)
        same("files, with its menu open")
        b.key("Escape")
    if "settings" in want:
        start(["systemsettings"])
        check("settings: it opens", wait_for("Settings"))
        time.sleep(4)
        same("settings")
    if "dialog" in want:
        start(["zenity", "--forms", "--title=A form", "--text=Fill in", "--add-entry=Name", "--add-password=Secret", "--add-calendar=Day", "--add-combo=Size", "--combo-values=Small|Large"])
        check("dialog: it opens", wait_for("A form"))
        time.sleep(1)
        same("dialog")
    if "code" in want:
        start(["code", "--no-sandbox", "--disable-gpu", "--user-data-dir", str(sb.home / ".vsc"), "--extensions-dir", str(sb.home / ".vsx"), "--force-renderer-accessibility", str(sb.home / "Documents/list.txt")])
        check("code: it opens", wait_for("Visual Studio Code", 40))
        time.sleep(6)
        same("code")
    os.environ["TANDEM_BULK"] = "on"
    bulk.drop()
    b.stop() if hasattr(b, "stop") else None
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)}")
sys.exit(not all(ok))
