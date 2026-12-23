"""Live test of the real-desktop backend inside a private headless KWin (no user screen involved).
Run: .venv/bin/python tests/wayland_backend.py [shots_dir]"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
sb = Sandbox("wl", 71, kind="wayland").start(fresh=True)
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from tandem import vision
    from tandem.backends import wayland
    from tandem.overlay import Overlay
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"

    def shot(b, tag):
        if shots:
            time.sleep(0.3)
            vision.save_png(b.frame()[0], shots / f"wl-{tag}.png")

    def find(b, name, role=None):
        return next((e for e in b.snapshot() if e.name == name and (role is None or e.role == role)), None)

    t = time.time()
    b = wayland.WaylandDesktop(stop_shortcut="Meta+Shift+Esc").start()
    check("portal session", True, f"{time.time()-t:.1f}s stream={b.stream_size} registered={b.registered} token={wayland.TOKEN_FILE.exists()}")
    (sb.home / "Documents/a.txt").write_text("hello\n")
    (sb.home / "Documents/Work").mkdir()
    sb.launch("dolphin", str(sb.home / "Documents"))
    time.sleep(3)
    a = b.active_window()
    check("active window is Dolphin", a and "Dolphin" in a["title"], a and a["title"])
    e = find(b, "Downloads", "list item")
    b.click(*e.center)
    time.sleep(0.8)
    check("click a sidebar item by its element", "Downloads" in b.active_window()["title"], f"{e.box} -> {b.active_window()['title']!r}")
    b.click(*find(b, "Documents", "list item").center)
    time.sleep(0.8)
    g = b.active_window()["cl"]
    b.click(g[0] + 500, g[1] + 400, button="right")
    time.sleep(0.8)
    menu = [e for e in b.snapshot() if e.role == "menu item"]
    shot(b, "menu")
    props = next((e for e in menu if e.name == "Properties"), None)
    check("context menu items are listed", props is not None, f"{len(menu)} items")
    if props:
        b.click(*props.center)
        time.sleep(1.5)
        w = b.active_window()
        check("click a menu item by its element", w and "Properties" in w["title"], w and w["title"])
        shot(b, "props")
        b.key("Escape")
        time.sleep(0.5)
    b.key("ctrl+shift+n")
    time.sleep(1.0)
    f = next((e for e in b.snapshot() if e.role == "text" and e.value == "New Folder"), None)
    check("New Folder dialog is listed", f is not None)
    b.key("ctrl+a")
    b.type_text("Taxes & Bills_2026")
    b.key("Return")
    time.sleep(0.8)
    check("type text and Return", (sb.home / "Documents/Taxes & Bills_2026").is_dir(), str(sorted(p.name for p in (sb.home / 'Documents').iterdir())))
    sb.launch("mousepad", str(sb.home / "Documents/a.txt"))
    time.sleep(2.5)
    check("new window becomes active", "Mousepad" in (b.active_window() or {}).get("title", ""), (b.active_window() or {}).get("title"))
    b.key("ctrl+End")
    b.type_text("Zażółć 日本 ~/x?\n")
    b.key("ctrl+s")
    time.sleep(0.6)
    txt = (sb.home / "Documents/a.txt").read_text()
    check("type non-ASCII text", "Zażółć 日本 ~/x?" in txt, repr(txt))
    check("focus another window by title", b.focus_window("dolphin"), b.active_window()["title"])
    check("snapshot holds only the active window", {e.app for e in b.snapshot()} == {"dolphin"}, str({e.app for e in b.snapshot()}))
    # overlay
    ov = Overlay()
    b.own_pids.add(ov.p.pid)
    ov.ready.wait(5)
    time.sleep(0.8)
    ov.send(state="acting", text="click list item 'Downloads'", heard="open my downloads folder")
    time.sleep(0.5)
    boxes = b.overlay_boxes()
    if not boxes:
        print([(w["c"], w["cls"], w["g"], w["norm"], w["pop"]) for w in b._all_windows])
    check("overlay is a layer surface KWin reports", ov.layer and boxes, f"layer={ov.layer} boxes={boxes}")
    check("overlay did not take focus", "Dolphin" in (b.active_window() or {}).get("title", ""), (b.active_window() or {}).get("title"))
    shot(b, "overlay")
    import threading
    res = {}
    th = threading.Thread(target=lambda: res.update(ok=ov.confirm("'Send' may send or publish something", 20)))
    th.start()
    time.sleep(0.8)
    shot(b, "confirm")
    th_alive = th.is_alive()
    def press(name):
        """Press a panel button where the panel says it is (the test plays the user here)."""
        x, y, w, h = b.overlay_boxes()[0]
        if name in ("close", "gear"):          # these show while the pointer is on the island: point at it first
            b.move(x + w // 2, y + h // 2)
            t = time.time()
            while not ov.layout.get(name) and time.time() - t < 3:
                time.sleep(0.05)
            time.sleep(0.7)                     # the island opens up on a spring: let it settle
            x, y, w, h = b.overlay_boxes()[0]
        t = time.time()
        while not ov.layout.get(name) and time.time() - t < 3:   # under load the island takes a moment to show it
            time.sleep(0.05)
        last, t = None, time.time()
        while time.time() - t < 3:              # the island springs to its new size: wait until the button stops moving
            now = (tuple(b.overlay_boxes()[0]), tuple(ov.layout.get(name) or ()))
            if now == last:
                break
            last = now
            time.sleep(0.25)
        x, y, w, h = b.overlay_boxes()[0]
        bx = ov.layout.get(name)
        if not bx:
            print("   (no", name, "in", ov.layout, ")")
            return False
        b.click(x + bx[0] + bx[2] // 2, y + bx[1] + bx[3] // 2)
        return True

    x, y, w, h = b.overlay_boxes()[0]
    W0 = b.screen_size()[0]
    check("the island sits at the top middle", y < 40 and abs((x + w / 2) - W0 / 2) < 4, (x, y, w, h, W0))
    press("yes")
    th.join(3)
    check("confirm button works", th_alive and res.get("ok") is True, str(res))
    b.move(300, 700)                          # the hand leaves the island: its row with the small controls goes
    time.sleep(1.4)
    x, y, w, h = b.overlay_boxes()[0]
    long = "click push button 'Place order'\nSpends money or makes a binding order.\nThe order: Product: Wall paint, matt; Colour: Forest green; Tin: 5 litres; Number of tins: 2; Delivery: Saturday 19 December; Name: Ann Lee; Street: Sea Road 5, Bergen. Should I?"
    th = threading.Thread(target=lambda: ov.confirm(long, 4))
    th.start()
    time.sleep(0.8)
    shot(b, "confirm-long")
    tall = b.overlay_boxes()[0]
    th.join(8)
    time.sleep(0.8)
    back = b.overlay_boxes()[0]
    check("a long question gets the room it needs, and gives it back", tall[3] > h + 40 and tall[1] == y and back[3] <= h + 10, f"{h} {tall} {back}")
    t = time.time()
    check("no answer counts as no", not ov.confirm("test timeout", 2), f"{time.time()-t:.1f}s")
    hit = []
    ov.on_stop = lambda: hit.append(1)
    ov.send(busy=True)
    time.sleep(0.6)
    press("stop")
    time.sleep(0.4)
    check("Stop button works", hit)
    ov.send(busy=False, level=0.6)
    time.sleep(0.6)
    shot(b, "panel-idle")
    hit.clear()
    check("no Stop button while nothing runs", not ov.layout.get("stop") and not hit, str(ov.layout))
    ov.on_close = lambda: hit.append("close")
    press("close")
    t = time.time()
    while b.overlay_boxes() and time.time() - t < 3:   # KWin fades it out first
        time.sleep(0.1)
    time.sleep(1.0)
    shot(b, "panel-closed")
    check("Close button works and the panel goes away", hit == ["close"] and not b.overlay_boxes(), f"{hit} {b.overlay_boxes()}")
    ov.send(show=True)                                   # the app icon was clicked again while it ran
    t = time.time()
    while not b.overlay_boxes() and time.time() - t < 3:
        time.sleep(0.1)
    check("started again while running: the hidden island comes back", bool(b.overlay_boxes()), str(b.overlay_boxes()))
    hit.clear()
    press("close")
    time.sleep(0.6)
    check("its close button still works after coming back", hit == ["close"], str(hit))
    # X pressed while OpenView is still starting, before anything listens to the panel
    ov_early = Overlay()
    b.own_pids.add(ov_early.p.pid)
    ov_early.ready.wait(5)
    t = time.time()
    while not b.overlay_boxes() and time.time() - t < 5:
        time.sleep(0.1)
    ox, oy, ow, oh = b.overlay_boxes()[0]
    b.move(ox + ow // 2, oy + oh // 2)                   # point at it: the close button shows
    while not ov_early.layout.get("close") and time.time() - t < 5:
        time.sleep(0.1)
    time.sleep(0.7)
    ox, oy, _, _ = b.overlay_boxes()[0]
    cb = ov_early.layout["close"]
    b.click(ox + cb[0] + cb[2] // 2, oy + cb[1] + cb[3] // 2)
    t = time.time()
    while not ov_early.close_asked and time.time() - t < 3:
        time.sleep(0.1)
    late = []
    ov_early.on_close = lambda: late.append("close")     # what the session does once it is ready
    check("a close pressed while starting is kept and acted on", ov_early.close_asked and late == ["close"], f"{ov_early.close_asked} {late}")
    ov_early.close()
    b.on_stop = lambda: hit.append("key")
    # keys injected through the portal do not trigger KWin's global shortcuts (not even Alt+F4),
    # so the shortcut is fired the way KWin's own shortcut service does it
    import subprocess
    subprocess.run(["gdbus", "call", "--session", "--dest", "org.kde.kglobalaccel", "--object-path", "/component/kwin",
                    "--method", "org.kde.kglobalaccel.Component.invokeShortcut", "OpenView stop"], capture_output=True)
    time.sleep(0.5)
    check("stop shortcut is registered and reaches OpenView", "key" in hit, str(hit))
    # takeover
    time.sleep(0.6)
    t0 = time.time()
    for i in range(20):
        b.move(200 + i * 30, 300)
        time.sleep(0.03)
    check("own moves are not a takeover", not b.user_moved_since(t0))
    t0 = time.time()
    keep = list(b._our_moves)
    for i in range(10):
        b.move(800 - i * 20, 350)
        b._our_moves = list(keep)  # forget them: these now look like a person's moves
        time.sleep(0.03)
    check("foreign moves are a takeover", b.user_moved_since(t0))
    # a browser in a window (not full screen) draws its own shadow and reports positions from the shadow's corner
    import http.server
    import threading
    page = (b"<!doctype html><meta charset=utf-8><title>Sign-up</title><body style='margin:60px'><label>Name<br><input></label>"
            b"<p><label>City<br><input></label><p><button>Send</button>")

    class Page(http.server.BaseHTTPRequestHandler):
        def log_message(self, *x):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(page)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    sb.launch("firefox", f"http://127.0.0.1:{srv.server_address[1]}/", "--width", "800", "--height", "560")
    t0, city = time.time(), None
    while city is None and time.time() - t0 < 25:
        time.sleep(0.5)
        city = find(b, "City", "entry") if "Sign-up" in (b.active_window() or {}).get("title", "") else None
    time.sleep(1.0)
    w = b.active_window()
    check("Firefox in a window has a shadow here (else the next check proves nothing)", w and tuple(w["b"]) != tuple(w["cl"]), w and (w["cl"], w["b"]))
    if city is None:
        print("seen:", [(e.role, e.name, e.value) for e in b.snapshot()][:40])

    def fill(browser):
        for name, text in (("Name", "Sam Lee"), ("City", "Lahore")):
            e = find(b, name, "entry")
            b.click(*e.center)
            time.sleep(0.3)
            b.type_text(text)
            time.sleep(0.6)
            e = find(b, name, "entry")
            check(f"click and type into the field {name!r} of a {browser} window", e.value == text and e.page, f"{e.box} holds {e.value!r}, page={e.page}")
        shot(b, browser.lower())
    fill("Firefox")
    old = b.active_window()["id"]
    sb.launch("chrome", f"http://127.0.0.1:{srv.server_address[1]}/", "--window-size=820,600")
    t0, city = time.time(), None
    while city is None and time.time() - t0 < 30:
        time.sleep(0.5)
        w = b.active_window() or {}
        city = find(b, "City", "entry") if w.get("id") != old and "Sign-up" in w.get("title", "") else None
    time.sleep(1.0)
    w = b.active_window()
    check("Chrome opens and its page can be read", city is not None, w and (w["title"], w["cls"], w["cl"], w["b"]))
    if city is not None:
        fill("Chrome")
    else:
        print("seen:", [(e.role, e.name) for e in b.snapshot()][:30])
    t0 = time.time()
    b.move(610, 350)
    b._our_moves = list(keep)
    time.sleep(0.1)
    check("a small bump is not a takeover", not b.user_moved_since(t0))
    ov.close()
    b.stop()
    t = time.time()
    b2 = wayland.WaylandDesktop().start()
    check("second session starts", True, f"{time.time()-t:.1f}s")
    b2.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
