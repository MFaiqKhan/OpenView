"""Live test of the Mac side: TextEdit, dialogs, a web form, moving buttons, sound, the trash, undo.

It opens its own windows on the desktop you are looking at, uses the mouse and the keyboard for about two minutes, and works only in a new
folder of its own. Do not touch the mouse meanwhile. Your terminal needs Accessibility and Screen Recording in System Settings.
Run: .venv/bin/python tests/mac_desktop.py [folder for pictures] [--only editor,panel,web,moving,system,files,windows,whole,spoken,icon] [--app OpenView.app]"""
import faulthandler
import http.server
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
BASE = Path(tempfile.mkdtemp(prefix="openview-mac-")).resolve()
os.environ.update(TANDEM_DATA=str(BASE / "data"), XDG_CONFIG_HOME=str(BASE / "conf"))
from tandem import a11y, everyday, mac, vision  # noqa: E402
from tandem.agent import Agent, Options  # noqa: E402
from tandem.backends.mac import MacDesktop  # noqa: E402
from tandem.launcher import DesktopLauncher, find_program  # noqa: E402

args, only = sys.argv[1:], ["editor", "panel", "web", "moving", "system", "files", "windows", "whole", "spoken", "icon"]
if "--only" in args:
    at = args.index("--only")
    only = args[at + 1].split(",")
    del args[at:at + 2]
finished = None
if "--app" in args:
    at = args.index("--app")
    finished = args[at + 1]
    del args[at:at + 2]
shots = Path(args[0]) if args else None
if shots:
    shots.mkdir(parents=True, exist_ok=True)
HOME = str(BASE / "home")
for d in ("Documents", "Downloads"):
    os.makedirs(f"{HOME}/{d}")
ok = []
faulthandler.enable()
faulthandler.register(signal.SIGALRM, chain=True)         # stopped by its time limit: it says where it was
PAGE = """<!doctype html><title>Order form</title><h1>Order tea</h1><p>Prices are per box. <a href="/d">See delivery</a></p>
<form action="/send"><p><label>Full name <input name=n></label><p><label>Password <input type=password name=p value=abc></label>
<p><label>Size <select name=s><option>Small<option>Medium<option>Large</select></label>
<p><label><input type=checkbox name=c> Send me news</label><p><button>Buy now</button></form>
<div style="height:1600px"></div><h2>Below</h2><a href="/far">Far away</a>"""
sent = []


class Quiet(http.server.ThreadingHTTPServer):
    def server_bind(self):                    # the ordinary one looks up its own name on the network, and macOS then asks whether it may
        __import__("socketserver").TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        sent.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write((PAGE if self.path == "/" else "<title>Thanks</title><h1>Thank you</h1>").encode())

    def log_message(self, *a): pass


def check(name, cond, extra=""):
    ok.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name, extra, f"[{time.time() - START:.0f} s]", flush=True)


answering, answered, START = False, [], time.time()


def until(what, seconds=8.0):
    """Waits for it. A question of macOS that comes in between ("... is an app downloaded from the Internet") lies over everything:
    it is answered, and the waiting starts anew. On a slow Mac it comes minutes after the program was asked for."""
    global answering
    t, looked = time.time(), 0.0
    while time.time() - t < seconds:
        got = what()
        if got:
            return got
        if not answering and time.time() - looked > 1:
            looked = time.time()
            if any(b._asks(w) for w in b._listed()):
                answering = True
                try:
                    if macos_asks():
                        t = time.time()
                finally:
                    answering = False
        time.sleep(0.1)
    return what()


def shot(tag):
    if shots:
        vision.save_png(b.frame()[0], shots / f"mac-{tag}.png")


def macos_asks(says=("Allow", "Open", "OK")):
    """Answers what macOS itself asks in the middle of a test, as the person at the Mac would. Returns the questions."""
    asked = []
    for _ in range(4):
        t = time.time()
        while time.time() - t < 240 and any(b._asks(w) and b._only_waits(w) for w in b._listed()):       # "Verifying ..."
            time.sleep(0.5)
        a = b.active_window()
        if not a or a["app"] != "macos asks":
            break
        t = time.time()
        while not (els := b.snapshot()) and time.time() - t < 15:           # it is drawn before its buttons can be read
            time.sleep(0.5)
        asked.append(" / ".join(e.name for e in els if e.name and e.layer == 0 or e.role in ("static", "button"))[:300])
        if len(asked) == 1:
            real_shot(f"macos-asks-{len(list((shots or BASE).glob('*asks*')))}")
        yes = next((e for e in els if e.role == "button" and e.name in says), None)
        if yes is None:                      # nothing to say yes to ("Python quit unexpectedly")
            print("   macOS shows:", asked.pop(), flush=True)
            break
        b.click(*yes.center)
        time.sleep(1.0)
    if asked:
        print("   macOS asked:", asked, flush=True)
        answered.append(asked)
    return asked


def find(name, role=None):
    return next((e for e in b.snapshot() if e.name.lower().startswith(name.lower()) and (role is None or e.role == role)), None)


def front():
    return (b.active_window() or {}).get("title", "")


def listed(n=40):
    return "; ".join(f"{e.layer} {e.role} {e.name[:25]!r}" for e in b.snapshot()[:n])


class Brain:
    """No model: the test calls the actions itself."""
    check_steers = False


def agent(goal):
    a = Agent(b, Brain(), home=HOME, launcher=launch, options=Options(speed="fast"))
    a._fresh(goal)
    return a


def do(a, act):
    a._front = a._front_id()   # the agent looks at the window before every action
    return a.execute(act)


def area():
    return next((e for e in b.snapshot() if e.role == "text"), None)


def editor():
    note = Path(HOME, "Documents/list.txt")
    note.write_text("milk\neggs and ham\nbread\n")
    a = agent("change ham to cheese in list.txt and add tea")
    print("  ", do(a, {"action": "open_app", "app": "text editor", "text": "~/Documents/list.txt"}))
    w = until(lambda: "list.txt" in front() and b.active_window())
    check("TextEdit opens the file and is in front", w and w["app"] == "textedit", f"{front()!r} {b.windows()}")
    e = until(area)
    check("its text is read", e is not None and (a11y.full_text(e.acc) or "") == "milk\neggs and ham\nbread\n", repr(e and e.value) + " " + listed())
    shot("textedit")
    said = do(a, {"action": "edit_text", "old": "ham", "new": "cheese"})
    check("edit_text changes one word", "changed 1 place" in said and "NOT SAVED" in said, said)
    said = do(a, {"action": "append_text", "text": "tea €5 – über"})
    check("append_text adds a line, with signs no keyboard has", "added at the end" in said and "NOT SAVED" in said, said)
    check("the open file is known by its path", os.path.realpath(a._open_file() or "/") == HOME + "/Documents/list.txt", a._open_file())
    b.key("ctrl+s")
    want = "milk\neggs and cheese\nbread\ntea €5 – über\n"
    check("ctrl+s saves it", until(lambda: note.read_text() == want, 3), repr(note.read_text()))
    keyed, key = [], b.key

    def told(k):
        keyed.append((round(time.time() - START, 1), k, len(b.focus_boxes()), (lambda s: s if len(s) < 40 else f"{s[:14]}…{s[-22:]} ({len(s)})")(a11y.typing_in(b.scope_pids()) or "")))
        key(k)
    b.key = told
    said = do(a, {"action": "save_as", "path": "~/Documents/list copy.txt"})
    b.key = key
    print("   its keys, with the windows and the field at that moment:", keyed)
    good = said.startswith("saved as") and Path(HOME, "Documents/list copy.txt").exists()
    shot("saved-as")
    check("save_as goes through the Save dialog", good, f"{said} | front {front()!r} | {'' if good else listed()} | {sorted(os.listdir(HOME + '/Documents'))}")
    if not good:
        b.key("Escape")
        time.sleep(0.5)
        b.key("Escape")
        time.sleep(0.5)
    b.key("ctrl+n")
    check("a new empty document", until(lambda: front().startswith("Untitled")), front())
    t0, text = time.time(), "Hello, World! 100% [ok] {x} @home 🍵 日本\n\tsecond line \"quoted\""
    n = b.type_text(text)
    e = until(area)
    check("typing", e is not None and until(lambda: a11y.full_text(e.acc) == text, 2), f"{n} signs in {time.time() - t0:.1f}s {e and a11y.full_text(e.acc)!r}")
    check("two windows are listed, the front one last", [w["active"] for w in b.windows()][-1:] == [True] and len([w for w in b.windows() if w["app"] == "textedit"]) >= 2,
          str([(w["title"], w["active"]) for w in b.windows()]))
    check("focus_window brings the other one forward", b.focus_window("list") and "list" in front(), front())
    b.key("ctrl+o")
    d = until(lambda: a11y.file_dialog(b.scope_pids()), 4)
    shot("open-window")
    check("the Open window is recognised", d is not None, f"{d} {listed()}")
    if d:
        cancel = until(lambda: find("Cancel", "push button") or find("Cancel", "button"), 3)
        check("its buttons are listed", cancel is not None, listed())
        if cancel:
            b.click(*cancel.center)
        check("a click on a button by its element", until(lambda: not a11y.file_dialog(b.scope_pids()), 3), "")
        b.key("Escape")
    item = find("File", "menu item") or find("File", "menu")
    check("the menu bar is listed", item is not None, listed(80))
    if item:
        b.click(*item.center)
        got = until(lambda: find("Page Setup") or find("Print"), 3)
        shot("menu")
        check("an open menu is read", got is not None, listed(80))
        b.key("Escape")
        time.sleep(0.3)


def real_shot(tag):
    """The screen as the user sees it, with the island."""
    if shots:
        subprocess.run(["screencapture", "-x", str(shots / f"mac-{tag}.png")])


def panel():
    from tandem.overlay import Overlay, save_pos
    save_pos(None)
    before, start = front(), subprocess.Popen
    with open(shots / "panel.log" if shots else os.devnull, "w") as log:
        subprocess.Popen = lambda *a, **k: start(*a, **{**k, "stderr": log})        # what it complains about is kept
        try:
            o = Overlay()
        finally:
            subprocess.Popen = start
    b.add_overlay(o.p.pid)
    closed = []
    o.on_close = lambda: closed.append(1)
    if not o.ready.wait(15):
        return check("the panel starts", False, (shots / "panel.log").read_text()[-900:] if shots else "")
    check("the panel starts", True)
    o.send(state="acting", text="Writing a note", busy=True, level=0.5, heard="write a note", mic=True)
    time.sleep(0.9)
    boxes = b.overlay_boxes()
    check("the panel has a place and is not a window of the user", len(boxes) == 1 and not any("OpenView" in w["title"] for w in b.windows()), str(boxes))
    check("the panel does not take the keyboard", front() == before, f"{before!r} -> {front()!r}")
    real_shot("panel")
    shot("panel-not-seen")
    x, y, w, h = boxes[0]
    check("the island sits at the top middle, below the menu bar", 20 <= y <= 45 and abs(x + w / 2 - b.screen_size()[0] / 2) <= 4, str(boxes))

    def press(name):
        if name in ("gear", "close", "mic", "type"):       # these show only while the pointer is on the island
            bx, by, bw, bh = b.overlay_boxes()[0]
            b.move(bx + bw // 2, by + bh // 2)
            until(lambda: o.layout.get(name), 4)
            time.sleep(0.6)
        bx, by, _, _ = b.overlay_boxes()[0]
        q = until(lambda: o.layout.get(name), 4)
        b.click(bx + q[0] + q[2] // 2, by + q[1] + q[3] // 2)
    answer = []
    threading.Thread(target=lambda: answer.append(o.confirm("Send this form?", 8)), daemon=True).start()
    time.sleep(0.8)
    real_shot("question")
    press("yes")
    check("a click on Do it answers yes", until(lambda: answer, 4) == [True], str(answer))
    check("the question did not take the keyboard", front() == before, front())
    o.send(aim={"box": [300, 300, 120, 40], "label": "Click Save"}, marks=[{"shape": "circle", "box": [600, 300, 80, 60], "text": "Look here"}])
    time.sleep(0.5)
    real_shot("board")
    b.click(360, 320)
    check("clicks go through the drawings", front() == before and len(b.overlay_boxes()) == 1, f"{front()!r} {b.overlay_boxes()}")
    o.send(aim=None, marks=None, state="done", text="Done", busy=False)
    heard, typed = [], []
    o.on_mic, o.on_typed = heard.append, typed.append
    press("mic")
    check("the microphone switch turns it off", until(lambda: heard, 4) == [False], f"{heard} {o.layout}")
    real_shot("open")
    press("type")
    time.sleep(0.6)
    b.type_text("open the calculator")
    real_shot("typing")
    b.key("Return")
    check("a task can be typed", until(lambda: typed, 4) == ["open the calculator"], str(typed))
    check("and the program in front stays the same", front() == before, front())
    press("gear")
    check("the gear opens the menu", until(lambda: o.layout.get("menu_open"), 4) is True)
    time.sleep(0.3)
    real_shot("panel-menu")
    b.key("Escape")
    check("Escape closes it", until(lambda: o.layout.get("menu_open") is False, 3))
    b.move(100, 700)
    time.sleep(1.2)
    bx, by, bw, bh = b.overlay_boxes()[0]
    b.move(bx + bw // 2, by + bh // 2)                  # a hand comes first and presses then
    time.sleep(0.8)
    bx, by, bw, bh = b.overlay_boxes()[0]
    ex, ey, ew, eh = o.layout["eye"]
    print("   before the drag", (bx, by, bw, bh), o.layout["eye"], b.cursor())
    b.drag(bx + ex + ew // 2, by + ey + eh // 2, bx + ex + ew // 2 + 200, by + ey + eh // 2 + 300)
    time.sleep(0.8)
    now = b.overlay_boxes()[0]
    check("the island can be dragged", abs(now[1] - by - 300) <= 8, f"{(bx, by)} -> {now}")
    press("close")
    check("the X closes it", until(lambda: closed, 4) == [1] and until(lambda: not b.overlay_boxes(), 3))
    o.close()
    check("its program ends", until(lambda: o.p.poll() is not None, 4))


def web():
    name = next((n for n, p in (("chrome", "Google Chrome.app"), ("firefox", "Firefox.app"), ("edge", "Microsoft Edge.app")) if find_program(p)), None)
    if name is None:
        print("SKIP web: no browser found")
        return
    srv = Quiet(("127.0.0.1", 0), Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    a = agent(f"fill in the form on the page in {name}")
    print("  ", do(a, {"action": "open_app", "app": name, "text": f"http://127.0.0.1:{srv.server_port}/"}))
    until(lambda: "Order form" in front() or (b.active_window() or {}).get("app") == "macos asks", 90)
    if macos_asks() or answered:
        check("OpenView sees and answers a question of macOS", True)
        until(lambda: "Order form" in front(), 30)
    check(f"{name} opens the page", "Order form" in front(), front())
    print("   wake", b.wake())
    field = until(lambda: find("Full name", "entry"), 15)
    t = time.time()
    els = b.snapshot()
    took = time.time() - t
    shot("web")
    for e in els:
        print("   ", e.layer, e.page, e.line(), e.box)
    check("the page is read", field is not None and any(e.role == "heading" and e.name == "Order tea" for e in els) and any("Prices are per box" in e.name for e in els),
          f"{len(els)} elements in {took:.2f}s")
    check("the password field is known as one and its content is not read", any(e.role == "password text" and not e.value for e in els) and "abc" not in str([(e.name, e.value) for e in els]))
    if field is None:
        return
    a._elements = {e.id: e for e in els}
    b.click(*field.center)
    time.sleep(0.2)
    b.type_text("Ana Müller")
    check("typing into the field", until(lambda: (x := find("Full name", "entry")) and x.value == "Ana Müller", 3), str(find("Full name", "entry")))
    a._elements = {e.id: e for e in b.snapshot()}
    said = do(a, {"action": "choose", "id": next(i for i, e in a._elements.items() if e.role == "combo box" and e.page), "option": "Large"})
    shot("chosen")
    check("choosing from the drop-down", said.startswith("chose 'Large'"), said)
    tick = until(lambda: find("Send me news", "check box"), 6)
    b.click(*tick.center)
    check("a ticked box shows as ticked", until(lambda: "checked" in (find("Send me news", "check box") or tick).states, 3))
    far = find("Far away", "link")
    if not far:
        raw, todo = [], [next(e.acc for e in b.snapshot() if e.role == "document web")]
        while todo and len(raw) < 80:
            c = todo.pop(0)
            raw.append((a11y.get(c, "AXRole"), a11y.get(c, "AXTitle") or a11y.get(c, "AXValue"), a11y.box_of(c)))
            todo += a11y.get(c, "AXChildren") or []
        print("   all of the page", raw)
    check("what is scrolled away is listed too", far is not None and "offscreen" in far.states, str(far and (far.box, far.states)))
    if far:
        check("and can be scrolled into view", a11y.bring_into_view(far) and 0 < far.box[1] < b.screen_size()[1], str(far.box))
    buy = find("Buy now")
    if buy and "offscreen" in buy.states:
        a11y.bring_into_view(buy)
        time.sleep(0.4)
        buy = find("Buy now")
    b.click(*buy.center)
    check("the form arrives as filled in", until(lambda: next((s for s in sent if s.startswith("/send")), None), 5) == "/send?n=Ana+M%C3%BCller&p=abc&s=Large&c=on", str(sent[-2:]))
    check("the new page is read", until(lambda: find("Thank you"), 6) is not None, front())
    b.key("ctrl+l")
    until(lambda: (find("Address and search bar", "entry") or els[0]).states >= {"focused"}, 5)       # a slow Mac loses what is typed before
    b.type_text(f"127.0.0.1:{srv.server_port}/\n")
    there = until(lambda: "Order form" in front(), 12)
    shot("address")
    check("ctrl+l is the address bar", there, f"{front()} {sent[-3:]} {[(e.name, e.value) for e in b.snapshot() if e.role == 'entry']}")
    check("it is OpenView's own browser profile", launch.ours(b.active_window()["pid"]))


class Tracing:
    """Which of the checks before a click on something that moves said no, and how long each of them took. The pictures of the first
    two refusals are kept (moving-N.npz), so that they can be judged again on another computer."""
    def __init__(self):
        from tandem import aim, lead
        self.lines, self.kept, self.seen, self.old, self.later = [], 0, {}, [], []
        for m, n in (aim, "_followed"), (aim, "_ahead"), (aim, "_other_tint"), (aim, "_same_line"), (aim, "compare"), (lead, "same"), (lead, "kept"), (lead, "spare"), (lead, "lock"), (lead, "ahead"):
            self.old.append((m, n, getattr(m, n)))
            setattr(m, n, self.watched(n, getattr(m, n)))

    def watched(self, name, f):
        def g(*a, **k):
            if name == "lock":
                film, shots = a[0], []

                class Kept:
                    def __getattr__(self, n): return getattr(film, n)

                    def next(self, t):
                        if (s := film.next(t)) is not None:
                            shots.append((s, time.monotonic()))
                        return s
                a, self.seen["film"] = (Kept(), *a[1:]), shots
            if name == "same":
                self.seen["same"] = a[:6]
            if name == "_ahead":
                self.seen = {"path": list(a[6])}
            t = time.monotonic()
            r = f(*a, **k)
            said = r if isinstance(r, bool) else r is not None and (len(r) if name == "_followed" else r.say if name == "compare" else True)
            self.lines.append(f"{name} {said} {(time.monotonic() - t) * 1000:.0f} ms" + (f", {len(self.seen.get('film', []))} pictures" if name == "lock" else ""))
            if name == "_ahead" and r is None and self.kept < 2 and "same" in self.seen and shots_dir():
                self.keep()
            return r
        return g

    def keep(self):
        import numpy as np
        was, now, x, y, u, v = self.seen["same"]
        film = self.seen.get("film", [])[:12]
        # written when all clicks are over: packing them takes a second and more, and the click that is being worked out would have to wait for it
        self.later.append((shots_dir() / f"moving-{self.kept}.npz", dict(was=was.pixels, now=now.pixels, ts=[was.ts, now.ts], at=[x, y, u, v], path=self.seen["path"],
                            film=[s.pixels for s, _ in film], film_ts=[(s.ts, t) for s, t in film])))
        self.kept += 1

    def close(self):
        for m, n, f in self.old:
            setattr(m, n, f)
        import numpy as np
        for path, what in self.later:
            np.savez_compressed(path, **what)


def shots_dir():
    return shots


def moving():
    """Cards that slide by, all with the same button. The model points at one and thinks for a second: that one is hit, wherever it is by then."""
    import shopwindow as shop
    from tandem import aim, awake
    keep, trace = awake.exact_timers(), Tracing()       # as during a task
    log, speed = BASE / "shop.txt", 120.0
    p = subprocess.Popen([sys.executable, shop.__file__, str(log), str(speed)])
    try:
        until(lambda: log.exists() and log.read_text() and any("Shop window" in w["title"] for w in b.windows()), 20)
        time.sleep(1.0)
        until(lambda: b.focus_window("Shop window") and "Shop window" in front(), 10)
        t0, a, W, H = float(log.read_text().split()[0]), agent("buy the right one"), *b.screen_size()
        a._blind_guess = lambda *k: False
        w = next(w for w in b.windows() if "Shop window" in w["title"])["box"]
        ox, oy, got, film, flows, ways, ages = w[0], w[1] + w[3] - shop.H, [], [], [], [], []           # a Mac window has no frame at the sides
        for i in range(11):
            if i >= 8 and got.count("right") >= 8:
                break                                      # a refused click is tried again, as the agent does: this Mac stands still for seconds now and then
            b.click(ox + 100, oy + 28)                     # an ordinary click on something that stands still: from it OpenView learns how long a click takes
            time.sleep(0.6)
            a._front = a._front_id()
            b.remember()                                   # the film first, then the picture, as the agent does it
            until(lambda: b._live() or b.flow_error, 2)
            b.frame()
            a._still = a._take_still()
            film.append(b.memory)
            flows.append((b._live() or b.flow_error, round(time.monotonic() - a._still.taken, 2)))      # and how long the questions about the windows took
            t = time.time() - (time.monotonic() - a._still.ts) - t0      # where it was in that picture
            k = next(k for k in range(3 * i, 3 * i + 10) if 80 < shop.button(k % 10, t, speed)[0] < shop.W - 130 - 1.8 * speed)
            left, u, r, d = shop.button(k % 10, t, speed)
            time.sleep(1.0)
            path = aim._followed(b, a._still, ox + (left + r) / 2, oy + (u + d) / 2, (W, H))
            ways.append((len(path), path.cut, path and round(path[-1][1] - path[0][1])))
            trace.lines.clear()
            before, came, real = len(log.read_text().split()), [], b._came
            b._came = lambda s: (s is not None and came.append(round((time.monotonic() - s.ts) * 1000)), real(s))[1]      # how old the pictures are when they come
            try:
                said = a.execute({"action": "click", "thought": "", "x": (ox + (left + r) / 2) / W * 1000, "y": (oy + (u + d) / 2) / H * 1000})
            except ValueError as e:
                said = str(e)
            del b._came
            print("  ", shop.NAMES[k % 10], "|", "; ".join(q for q in trace.lines if not q.startswith("ahead True"))[:900], flush=True)
            ages.append(came)
            time.sleep(0.4)
            new = log.read_text().split()[before:]
            got.append("right" if new == [shop.NAMES[k % 10]] else f"{shop.NAMES[k % 10]}: hit {new}, {said[:120]}")
        b.remember(False)
        shot("moving")
        print("   front", front(), "| stream", flows, "| followed", ways, "| apart", [[round((q[0] - p[0]) * 1000) for p, q in zip(m.shots, m.shots[1:])] for m in film[-1:] if m], "| lag", {k: [round(q, 3) for q in v] for k, v in b.echoes.items()}, "| age of the pictures that came at the click (ms, median and most)", [(sorted(q)[len(q) // 2], max(q)) for q in ages if q], "| pictures while it thought", [len(m.shots) for m in film if m])
        check("the button that was pointed at is hit although it slides away", got.count("right") >= 7 and not any("hit [" in g and "hit []" not in g for g in got),
              f"{got[:8].count('right')} of the first 8 at the first go; {got}")
        print("   at the first go:", got[:8].count("right"), "of 8; tried", len(got))
    finally:
        trace.close()
        p.kill()
    awake.relaxed(keep)


def system():
    from tandem import apps, router
    from tandem.awake import Awake
    names = [a.name for a in apps.installed(True)]
    check("the installed programs are found", "Safari" in names and "Calculator" in names and "Finder" in names, f"{len(names)} {names[:60]}")
    check("a program is found by its kind", (apps.find("terminal") or apps.App("", [])).name == "Terminal", str(apps.find("terminal")))
    a = agent("open the calculator")
    said = do(a, {"action": "open_app", "app": "calculator"})
    check("any program can be opened", until(lambda: "calculator" in (b.active_window() or {}).get("app", ""), 10), f"{said} {b.active_window()}")
    b.key("7")
    until(lambda: "7" in str([(e.name, e.value) for e in b.snapshot()]), 3)
    print("   ", listed(60))
    shot("calculator")
    n = len(b.windows())
    b.close_window(b.active_window()["id"])
    check("a window is closed", until(lambda: len(b.windows()) < n, 4), "")
    now = mac.level()
    print("   sound", now, "|", everyday.do({"op": "volume", "to": 30}, b, HOME), "|", mac.level(), "|", mac.battery(), "| locked", mac.locked(), "| browser", mac.default_browser())
    if now:
        check("the volume is set", mac.level()[0] in range(27, 34), str(mac.level()))
        mac.set_level(now[0])
    put, take = router.clipboard_tools()[1], router.clipboard_tools()[0]
    subprocess.run(put, input="grüße 🍵", text=True)
    check("the clipboard", b.clipboard() == "grüße 🍵" and subprocess.run(take, capture_output=True, text=True).stdout == "grüße 🍵", repr(b.clipboard()))
    w = Awake(exact=True)
    w.hold()
    check("the screen is kept on", "caffeinate" in (mac.run("pmset", "-g", "assertions") or ""))
    w.release()
    me = mac.stats()
    check("processes are read", me.get(os.getpid(), ("",))[0].lower().startswith("python") and "mac_desktop" in mac.command_line(os.getpid()), str(me.get(os.getpid())))
    a = agent("show my documents")
    do(a, {"action": "open_app", "app": "file manager", "text": HOME + "/Documents"})
    check("Finder shows a folder", until(lambda: front() == "Documents", 8), f"{b.active_window()}")
    until(lambda: find("list.txt"), 4)
    shot("finder")
    check("its files are listed", find("list.txt") is not None or "editor" not in only, listed(80))


def files():
    from tandem import files as fileops
    from tandem.rewind import Rewind, _shares
    docs = Path(HOME, "Documents/undo")
    (docs / "sub").mkdir(parents=True)
    (docs / "keep.txt").write_text("one")
    (docs / "gone.txt").write_text("two")
    (docs / "big.bin").write_bytes(os.urandom(1 << 20) * 200)
    rw, t = Rewind("test", [str(docs)]), time.time()
    rw.snapshot("start")
    check("an undo copy shares its data with the files", _shares(docs, BASE / "data"), f"200 MB in {time.time() - t:.2f}s")
    (docs / "keep.txt").write_text("changed")
    (docs / "gone.txt").rename(docs / "sub/gone.txt")
    (docs / "new.txt").write_text("new")
    rw.mark_end()
    said = rw.restore(0)
    check("undo puts files back", (docs / "keep.txt").read_text() == "one" and (docs / "gone.txt").read_text() == "two" and not (docs / "new.txt").exists() and not (docs / "sub/gone.txt").exists(), str(said))
    p = docs / "to the trash.txt"
    p.write_text("x")
    spot = fileops.trash(str(p))
    check("a deleted file is in the trash", spot and not p.exists() and ".Trash" in spot, str(spot))
    fileops.untrash(spot, str(p))
    check("and comes back", p.read_text() == "x")


def cli(*words, tag="cli", **k):
    """Another OpenView process; what it says is kept beside the pictures."""
    log = open((shots or BASE) / f"{tag}.log", "w")
    return subprocess.Popen([sys.executable, "-m", "tandem.cli", *words], cwd=Path(__file__).resolve().parent.parent, stdout=log, stderr=log, **k)


def windows():
    """The settings and the other windows, used as a person would."""
    import json
    conf = BASE / "conf/tandem/settings.json"
    for tag, words, title, sign in (("settings", ["settings"], "OpenView Settings", "Hide what is open"), ("welcome", ["welcome"], "Welcome to OpenView", "Start OpenView"),
                                    ("service", ["add-service"], "Add a Model Service", "Read Its Models"), ("phone", ["phone", "--window"], "Pair Your Phone", "Done"),
                                    ("changes", ["changes"], "What Changed", "Done")):
        p = cli(*words, tag=tag)
        try:
            there = until(lambda: title in front() or macos_asks() and False, 20)
            time.sleep(0.5)
            real_shot(f"window-{tag}")
            check(f"the window {title} opens", bool(there) and find(sign) is not None, f"{front()!r} exit {p.poll()} {listed(40)} {((shots or BASE) / f'{tag}.log').read_text()[-900:]}")
            if tag == "settings" and there:
                s = find("Mode") and next((e for e in b.snapshot() if e.role == "combo box" or "Does the work" in f"{e.name} {e.value}"), None)
                if s:
                    b.click(*s.center)
                    time.sleep(0.4)
                    b.key("Down")
                    b.key("Return")
                check("a choice is saved at once", until(lambda: conf.exists() and json.loads(conf.read_text())["mode"] == "guide", 4), f"{s and s.line()} {conf.exists() and conf.read_text()[:120]}")
            if tag == "welcome" and there:
                b.click(*find("Start OpenView").center)
                check("the welcome window hands over to OpenView", until(lambda: p.poll() is not None, 5) and p.poll() == 0, str(p.poll()))
            elif there:
                b.key("ctrl+w")
                check(f"{title} closes and its program ends", until(lambda: p.poll() is not None, 5), front())
        finally:
            p.kill()
    # a model service is tried before it is saved: the model is full the first time, and answers the second time
    log, services = (shots or BASE) / "try-service.log", BASE / "conf/tandem/services"
    kept = lambda: [json.loads(f.read_text())["model"] for f in services.glob("*.json")]  # noqa: E731
    with open(log, "w") as out:
        p = subprocess.Popen([sys.executable, "tests/service_window.py"], cwd=Path(__file__).resolve().parent.parent, stdout=out, stderr=out)
    try:
        until(lambda: "Add a Model Service" in front(), 20)
        time.sleep(0.5)
        had, box = kept(), find("API key", "password text") or next((e for e in b.snapshot() if "password" in e.role), None)
        if box:
            b.click(*box.center)
            b.type_text("k-test")
        b.key("Return")
        told = until(lambda: next((e for e in b.snapshot() if "is full right now" in f"{e.name} {e.value}"), None), 15)
        real_shot("service-full")
        check("a model that is full is said, and not saved", bool(told) and kept() == had, f"{box and box.line()} {listed(40)} {kept()} {log.read_text()[-600:]}")
        b.key("Return")             # once more: keep it all the same
        check("pressing Save again keeps it", until(lambda: len(kept()) > len(had), 10), f"{listed(40)} {log.read_text()[-600:]}")
        real_shot("service-kept")
        there = [f.read_text().strip() for f in services.glob("*.key")]
        check("the key is whole although the window swallowed two of its letters", "k-test" in there and "swallowed" in log.read_text(), f"{there} {log.read_text()[-500:]}")
    finally:
        p.kill()


def whole():
    """All of OpenView, started in a terminal, without a model."""
    p = cli("start", "--typed", "--model", "none", "--no-voice", "--mode", "drive", tag="start", stdin=subprocess.PIPE, text=True)
    log = (shots or BASE) / "start.log"

    def ask(line):
        p.stdin.write(line + "\n")
        p.stdin.flush()
    try:
        ready = until(lambda: "Ready." in log.read_text() or p.poll() is not None, 60)
        check("OpenView starts", ready and p.poll() is None, log.read_text()[-1500:])
        if p.poll() is not None:
            return
        time.sleep(0.5)
        real_shot("session")
        ask("open the calculator")
        check("a typed task is done", until(lambda: "calculator" in (b.active_window() or {}).get("app", ""), 20), log.read_text()[-600:])
        time.sleep(1)
        real_shot("session-done")
        ask("close this window")
        check("and the next one", until(lambda: "calculator" not in (b.active_window() or {}).get("app", ""), 10), log.read_text()[-600:])
        check("a second one does not start beside it", cli("start", "--typed", "--model", "none", tag="second").wait(30) == 1)
        r = subprocess.run([sys.executable, "-m", "tandem.cli", "quit"], cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True, timeout=60)
        check("quit closes it", "closed" in r.stdout and until(lambda: p.poll() is not None, 5), r.stdout + r.stderr[-300:])
    finally:
        p.kill()


def spoken():
    """The voice that is part of macOS says a sentence; it goes where the microphone's sound goes, and OpenView does it. No microphone, no model."""
    if __import__("platform").machine() == "x86_64":
        return print("SKIP spoken: no speech model runs on an Intel Mac")
    from tandem import speech
    from tandem.brain import NoModel
    from tandem.session import Session
    from tandem.voice import Listener, QueueMic, Speaker
    said = []
    t0 = time.time()
    speech.fetch("quick")
    print(f"   the listening model is here after {time.time() - t0:.0f} s")

    def wav(text):
        f = str(BASE / f"say-{len(list(BASE.glob('say-*')))}.wav")
        subprocess.run(["say", "-o", f, "--file-format=WAVE", "--data-format=LEI16@16000", text], check=True, timeout=60)
        return f
    names = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=60).stdout
    print("   voices", names.count("en_US"), "for American English")
    ear = QueueMic()
    li = Listener(ear)
    t0 = time.time()
    s = Session(b, NoModel(), HOME, launch, [HOME], Options(speed="fast"), listener=li, log=said.append)
    li.start()
    threading.Thread(target=s.run, daemon=True).start()
    try:
        ear.play(wav("OpenView, open the calculator."))
        ok = until(lambda: "calculator" in (b.active_window() or {}).get("app", ""), 25)
        check("a spoken task is heard and done", ok, " / ".join(said)[-600:])
        time.sleep(1.5)
        ear.play(wav("The weather is nice today."))
        time.sleep(5)
        check("other talk does nothing", "calculator" in (b.active_window() or {}).get("app", ""), " / ".join(said)[-300:])
        ear.play(wav("OpenView, close this window."))
        check("and the next one", until(lambda: "calculator" not in (b.active_window() or {}).get("app", ""), 15), " / ".join(said)[-600:])
        ear.play(wav("OpenView, set a timer for ten minutes."))
        check("a timer by voice", until(lambda: "10 minutes. Starting now" in " ".join(said), 15), " / ".join(said)[-500:])
    finally:
        s.quit.set()
        li.mic.stop()
    v = Speaker()
    t0 = time.time()
    got = v._say_mac("The calculator is open.")
    check("the voice of macOS speaks", bool(got) and 0.5 < got["audio_s"] < 20, f"{got} {time.time() - t0:.1f}s")
    threading.Timer(1.0, v.shutup).start()
    got = v._say_mac("This is a long sentence that nobody wants to hear to its end, because somebody said stop a moment after it had begun, and so it should end early.")
    check("and is quiet at once when told to stop", bool(got) and got["audio_s"] < 3, str(got))
    v.stop()


def icon():
    """Started as a user starts it: by its icon, the small one of this folder or the finished app."""
    from tandem import app
    top = os.path.abspath(finished) if finished else app._mac_app(BASE / "home")
    s = app.load()
    app.save({**s, "welcomed": True, "model": "none", "mode": "drive", "speak": False})
    start = lambda: subprocess.run(["open", "--env", f"TANDEM_DATA={BASE / 'data'}", "--env", f"XDG_CONFIG_HOME={BASE / 'conf'}", "--stdout", str(BASE / "app-out.txt"), "--stderr", str(BASE / "app-out.txt"), str(top)], timeout=30)
    start()
    if until(lambda: front() == "Welcome to OpenView" or app.LOG.exists() and "Ready." in app.LOG.read_text() or macos_asks() and False, 40) and front() == "Welcome to OpenView" or finished:
        check("a new Mac is asked for the permissions first", until(lambda: front() == "Welcome to OpenView", 40), front())
        real_shot("first-start")
        app.quit_running()
        until(lambda: app.running_pid() is None, 10)
        if not os.environ.get("GITHUB_ACTIONS"):
            return print("   allow it in System Settings and run this again")
        for what in ("Accessibility", "ScreenCapture", "ListenEvent", "PostEvent", "Microphone"):       # GitHub's throwaway machine: what a person does in System Settings
            r = subprocess.run(["sudo", "sqlite3", "/Library/Application Support/com.apple.TCC/TCC.db",
                                "INSERT OR REPLACE INTO access (service, client, client_type, auth_value, auth_reason, auth_version, indirect_object_identifier, flags) "
                                f"VALUES ('kTCCService{what}', 'org.tandem.OpenView', 0, 2, 4, 1, 'UNUSED', 0);"], capture_output=True, text=True)
            print("   allow", what, r.returncode, r.stderr[:200])
        start()
    pid = until(app.running_pid, 30)
    until(lambda: app.LOG.exists() and "Ready." in app.LOG.read_text() or macos_asks() and False, 40)
    time.sleep(1)
    print("   front", front())
    real_shot("from-the-icon")
    boxes = [w for w in b._listed() if w.get("kCGWindowOwnerPID") not in (os.getpid(),) and "OpenView" in str(w.get("kCGWindowOwnerName"))]
    print("   its windows", [(w["kCGWindowOwnerName"], dict(w["kCGWindowBounds"])) for w in boxes])
    said = app.LOG.read_text() if app.LOG.exists() else ""
    check("it starts from its icon", bool(pid) and "Ready." in said, f"{pid} {said[-1500:]}")
    if not pid or "Ready." not in said:
        for f in Path(tempfile.gettempdir()).glob("openview-*.txt"):
            print("  ", f.name, f.read_text()[-1500:])
        print("   programs", subprocess.run("ps -axo pid,ppid,command | grep -i openview", shell=True, capture_output=True, text=True).stdout[:2000])
        print("   it said", (BASE / "app-out.txt").read_text()[-1500:] if (BASE / "app-out.txt").exists() else "nothing")
        print("   macOS said", subprocess.run(["log", "show", "--last", "3m", "--style", "compact", "--predicate", 'eventMessage CONTAINS "org.tandem.OpenView" OR eventMessage CONTAINS "OpenView.app"'],
                                              capture_output=True, text=True, timeout=60).stdout[-5000:])
    print("   ", app.quit_running())
    check("and closes", app.running_pid() is None)


launch = DesktopLauncher(log=BASE / "apps.log")
b = MacDesktop(stop_shortcut="Meta+Shift+Esc").start()
try:
    W, H = b.screen_size()
    t0 = time.time()
    f, _ = b.frame()
    check("the picture has the size of the screen", f.shape == (b.frame_size[1], b.frame_size[0], 3) and f.std() > 0, f"{W}x{H} -> {f.shape} in {time.time() - t0:.2f}s")
    t0 = time.time()
    for _ in range(10):
        b.snap()
    print(f"   a picture takes {(time.time() - t0) / 10 * 1000:.0f} ms")
    check("not locked", not b.locked())
    check("the stop key is registered", bool(b.stop_key), b.stop_key)
    t0 = time.time()
    b.move(W // 2, H // 2, steps=10, duration=0.2)
    time.sleep(0.2)
    x, y = b.cursor()
    check("the mouse goes where it should", abs(x - W // 2) <= 1 and abs(y - H // 2) <= 1, f"({x}, {y})")
    check("its own moves do not look like the user's", not b.user_moved_since(t0))
    macos_asks()
    for part in only:
        try:
            {"editor": editor, "panel": panel, "web": web, "moving": moving, "system": system, "files": files, "windows": windows, "whole": whole, "spoken": spoken, "icon": icon}[part]()
        except Exception:  # noqa: BLE001
            why = traceback.format_exc()[-900:].replace("\n", " | ")
            check(f"{part} runs to the end", False, why)
            if os.environ.get("GITHUB_ACTIONS"):          # the log needs a login, this line does not
                print(f"::error title=mac desktop {part}::{why}")
            with __import__("contextlib").suppress(Exception):
                shot(f"crash-{part}")
finally:
    b.stop()
    for q in list(mac.stats()):                 # only what was started with this test's own folder
        if str(BASE) in mac.command_line(q) and q != os.getpid():
            try:
                os.kill(q, 15)
            except OSError:
                pass
bad = [n for n, good in ok if not good]
last = f"{len(ok) - len(bad)}/{len(ok)} passed" + (": failed " + "; ".join(bad) if bad else "")
print("\n" + last)
if os.environ.get("GITHUB_ACTIONS"):
    print(f"::notice title=mac desktop::{last}")
sys.exit(bool(bad))
