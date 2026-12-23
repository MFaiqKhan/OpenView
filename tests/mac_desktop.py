"""Live test of the Mac side: TextEdit, dialogs, a web form, moving buttons, sound, the trash, undo.

It opens its own windows on the desktop you are looking at, uses the mouse and the keyboard for about two minutes, and works only in a new
folder of its own. Do not touch the mouse meanwhile. Your terminal needs Accessibility and Screen Recording in System Settings.
Run: .venv/bin/python tests/mac_desktop.py [folder for pictures] [--only editor,web,moving,system,files]"""
import http.server
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
BASE = Path(tempfile.mkdtemp(prefix="openview-mac-")).resolve()
os.environ["TANDEM_DATA"] = str(BASE / "data")
from tandem import a11y, everyday, mac, vision  # noqa: E402
from tandem.agent import Agent, Options  # noqa: E402
from tandem.backends.mac import MacDesktop  # noqa: E402
from tandem.launcher import DesktopLauncher, find_program  # noqa: E402

args, only = sys.argv[1:], ["editor", "web", "moving", "system", "files"]
if "--only" in args:
    at = args.index("--only")
    only = args[at + 1].split(",")
    del args[at:at + 2]
shots = Path(args[0]) if args else None
if shots:
    shots.mkdir(parents=True, exist_ok=True)
HOME = str(BASE / "home")
for d in ("Documents", "Downloads"):
    os.makedirs(f"{HOME}/{d}")
ok = []
PAGE = """<!doctype html><title>Order form</title><h1>Order tea</h1><p>Prices are per box. <a href="/d">See delivery</a></p>
<form action="/send"><p><label>Full name <input name=n></label><p><label>Password <input type=password name=p value=abc></label>
<p><label>Size <select name=s><option>Small<option>Medium<option>Large</select></label>
<p><label><input type=checkbox name=c> Send me news</label><p><button>Buy now</button></form>
<div style="height:1600px"></div><h2>Below</h2><a href="/far">Far away</a>"""
sent = []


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
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


def until(what, seconds=8.0):
    t = time.time()
    while time.time() - t < seconds:
        got = what()
        if got:
            return got
        time.sleep(0.1)
    return what()


def shot(tag):
    if shots:
        vision.save_png(b.frame()[0], shots / f"mac-{tag}.png")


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
    said = do(a, {"action": "save_as", "path": "~/Documents/list copy.txt"})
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


def web():
    name = next((n for n, p in (("chrome", "Google Chrome.app"), ("firefox", "Firefox.app"), ("edge", "Microsoft Edge.app")) if find_program(p)), None)
    if name is None:
        print("SKIP web: no browser found")
        return
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    a = agent(f"fill in the form on the page in {name}")
    print("  ", do(a, {"action": "open_app", "app": name, "text": f"http://127.0.0.1:{srv.server_port}/"}))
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
    said = do(a, {"action": "choose", "id": next(i for i, e in a._elements.items() if e.role == "combo box"), "option": "Large"})
    shot("chosen")
    check("choosing from the drop-down", said.startswith("chose 'Large'"), said)
    tick = find("Send me news", "check box")
    b.click(*tick.center)
    check("a ticked box shows as ticked", until(lambda: "checked" in (find("Send me news", "check box") or tick).states, 3))
    far = find("Far away", "link")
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
    b.type_text(f"127.0.0.1:{srv.server_port}/\n")
    check("ctrl+l is the address bar", until(lambda: "Order form" in front(), 6), front())
    check("it is OpenView's own browser profile", launch.ours(b.active_window()["pid"]))


def moving():
    """Cards that slide by, all with the same button. The model points at one and thinks for a second: that one is hit, wherever it is by then."""
    import shopwindow as shop
    log, speed = BASE / "shop.txt", 120.0
    p = subprocess.Popen([sys.executable, shop.__file__, str(log), str(speed)])
    try:
        until(lambda: log.exists() and log.read_text() and any("Shop window" in w["title"] for w in b.windows()), 20)
        time.sleep(1.0)
        until(lambda: b.focus_window("Shop window") and "Shop window" in front(), 10)
        t0, a, W, H = float(log.read_text().split()[0]), agent("buy the right one"), *b.screen_size()
        a._blind_guess = lambda *k: False
        w = next(w for w in b.windows() if "Shop window" in w["title"])["box"]
        ox, oy, got = w[0], w[1] + w[3] - shop.H, []           # a Mac window has no frame at the sides
        for i in range(8):
            b.click(ox + 100, oy + 28)                     # an ordinary click on something that stands still: from it OpenView learns how long a click takes
            time.sleep(0.6)
            b.frame()
            a._front, a._still = a._front_id(), a._take_still()
            b.remember()
            t = time.time() - t0
            k = next(k for k in range(3 * i, 3 * i + 10) if 80 < shop.button(k % 10, t, speed)[0] < shop.W - 130 - 1.8 * speed)
            left, u, r, d = shop.button(k % 10, t, speed)
            time.sleep(1.0)
            before = len(log.read_text().split())
            try:
                said = a.execute({"action": "click", "thought": "", "x": (ox + (left + r) / 2) / W * 1000, "y": (oy + (u + d) / 2) / H * 1000})
            except ValueError as e:
                said = str(e)
            time.sleep(0.4)
            new = log.read_text().split()[before:]
            got.append("right" if new == [shop.NAMES[k % 10]] else f"{shop.NAMES[k % 10]}: hit {new}, {said[:120]}")
        b.remember(False)
        shot("moving")
        print("   front", front(), "| lag", {k: [round(q, 3) for q in v] for k, v in b.echoes.items()})
        check("the button that was pointed at is hit although it slides away", got.count("right") >= 7 and not any("hit [" in g and "hit []" not in g for g in got), str(got))
    finally:
        p.kill()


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
    w = Awake()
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
    for part in only:
        try:
            {"editor": editor, "web": web, "moving": moving, "system": system, "files": files}[part]()
        except Exception:  # noqa: BLE001
            check(f"{part} runs to the end", False, traceback.format_exc()[-900:].replace("\n", " | "))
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
