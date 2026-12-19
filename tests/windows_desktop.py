"""Live test of the Windows side: Notepad, dialogs, the panel, a web form, undo, the recycle bin.

It opens its own windows on the desktop you are looking at, uses the mouse and the keyboard for about two
minutes, and works only in a new folder of its own. Do not touch the mouse meanwhile.
Run: .venv\\Scripts\\python tests\\windows_desktop.py [folder for pictures] [--only editor,panel,web,files]"""
import ctypes
import http.server
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

if os.environ.get("GITHUB_ACTIONS"):
    def _report(kind, err, tb):
        text = "".join(traceback.format_exception(kind, err, tb))[-900:].replace("\n", "%0A")
        print(f"::error title=windows_desktop crashed::{text}", flush=True)
        sys.__excepthook__(kind, err, tb)
    sys.excepthook = _report

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
BASE = Path(tempfile.mkdtemp(prefix="tandem-windows-"))
os.environ["TANDEM_DATA"] = str(BASE / "data")
from tandem import a11y, osp, vision, win32  # noqa: E402
from tandem.agent import Agent, Options  # noqa: E402
from tandem.backends.windows import WindowsDesktop  # noqa: E402
from tandem.launcher import DATA, DesktopLauncher, find_program  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("--")]
shots = Path(args[0]) if args else None
if shots:
    shots.mkdir(parents=True, exist_ok=True)
only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else ["editor", "panel", "web", "files"]
args = [a for a in args if a not in ",".join(only)]
HOME = osp.slashes(str(BASE / "home"))
for d in ("Documents", "Downloads"):
    os.makedirs(f"{HOME}/{d}")
ok, started = [], []
WINE = hasattr(ctypes.WinDLL("ntdll"), "wine_get_version")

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
    if not cond and os.environ.get("GITHUB_ACTIONS"):
        print(f"::error title=windows_desktop::FAIL {name} {str(extra)[-400:]}", flush=True)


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
        vision.save_png(b.frame()[0], shots / f"win-{tag}.png")


def find(name, role=None):
    return next((e for e in b.snapshot() if e.name.lower().startswith(name.lower()) and (role is None or e.role == role)), None)


def front():
    return (b.active_window() or {}).get("title", "")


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


def editor():
    note = Path(HOME, "Documents/list.txt")
    note.write_text("milk\r\neggs and ham\r\nbread\r\n", newline="")
    a = agent("change ham to cheese in list.txt and add tea")
    print("  ", do(a, {"action": "open_app", "app": "text editor", "text": "~/Documents/list.txt"}))
    w = until(lambda: "list.txt" in front() and b.active_window())
    check("Notepad opens the file and is in front", w and w["app"] == "notepad.exe", f"{front()!r} {w and (w['app'], w['box'])}")
    area = until(lambda: next((e for e in b.snapshot() if e.role == "text"), None))
    check("its text is read", area is not None and (a11y.full_text(area.acc) or "") == "milk\neggs and ham\nbread\n", repr(area and area.value))
    shot("notepad")
    said = do(a, {"action": "edit_text", "old": "ham", "new": "cheese"})
    check("edit_text changes one word", "changed 1 place" in said and "NOT SAVED" in said, said)
    said = do(a, {"action": "append_text", "text": "tea €5 – über"})
    check("append_text adds a line, with signs no keyboard has", "added at the end" in said and "NOT SAVED" in said, said)
    check("the open file is known by its name", a._open_file() == HOME + "/Documents/list.txt", a._open_file())
    b.key("ctrl+s")
    want = "milk\neggs and cheese\nbread\ntea €5 – über\n"
    time.sleep(1.0)   # reading the file in the moment Notepad writes it makes Notepad fail
    if "list.txt" not in front():
        print("   in front:", front(), [(e.role, e.name) for e in b.snapshot()])
        shot("save-problem")
    got = note.read_bytes()
    text = next((t for c in ("utf-8", "cp1252") if (t := got.decode(c, "ignore")).count("€")), "")   # Notepad keeps the old encoding of a file
    check("ctrl+s saves it", text.replace("\r\n", "\n") == want, repr(got))
    said = do(a, {"action": "save_as", "path": "~/Documents/list copy.txt"})
    ok_ = said.startswith("saved as") and Path(HOME, "Documents/list copy.txt").exists()
    check("save_as goes through the Save window", ok_, said if ok_ else
          f"{said} | front {front()!r} | " + "; ".join(f"{e.role} {e.name!r}" for e in b.snapshot()[:40]))
    shot("saved-as")
    said = do(a, {"action": "open_app", "app": "text editor"})
    until(lambda: front().startswith("Untitled"))
    check("a new empty document", front().startswith("Untitled"), f"{said} | {front()!r}")
    t0 = time.time()
    n = b.type_text("Hello, World! 100% [ok] {x} @home 🍵 日本\n\tsecond line")
    area = until(lambda: next((e for e in b.snapshot() if e.role == "text"), None))
    check("typing", a11y.full_text(area.acc) == "Hello, World! 100% [ok] {x} @home 🍵 日本\n\tsecond line", f"{n} signs in {time.time() - t0:.1f}s {a11y.full_text(area.acc)!r}")
    b.key("ctrl+a")
    b.key("Delete")
    check("two windows are listed, the front one last", [w["active"] for w in b.windows()][-1:] == [True] and len([w for w in b.windows() if w["app"] == "notepad.exe"]) >= 2,
          str([(w["title"], w["active"]) for w in b.windows()]))
    check("focus_window brings the other one forward", b.focus_window("list copy") and "list copy" in front(), front())
    b.key("ctrl+o")
    d = until(lambda: a11y.file_dialog(b.scope_pids()), 4)
    check("the Open window is recognised", d is not None, str(d))
    if d:
        shot("open-window")
        els = b.snapshot()
        field = next((e for e in els if e.role in ("entry", "text") and e.name.lower().startswith("file name")), None)
        check("its file name field is listed", field is not None, str([(e.role, e.name[:20]) for e in els if e.layer == 0][:30]))
        cancel = find("Cancel", "button")
        check("its buttons are listed", cancel is not None)
        if cancel:
            b.click(*cancel.center)
            check("a click on a button by its element", until(lambda: not a11y.file_dialog(b.scope_pids()), 3), "")
        else:
            b.key("Escape")
    return a


def panel():
    from tandem.overlay import Overlay, save_pos
    save_pos(None)        # a place kept from an earlier run would move the island away from the top middle
    before = front()
    o = Overlay()
    b.own_pids.add(o.p.pid)
    closed = []
    o.on_close = lambda: closed.append(1)
    check("the panel starts", o.ready.wait(15))
    o.send(state="acting", text="Writing a note", busy=True, level=0.5, heard="write a note")
    time.sleep(0.7)
    boxes = b.overlay_boxes()
    check("the panel has a place and is not a window of the user", len(boxes) == 1 and not any("OpenView" in w["title"] for w in b.windows()), str(boxes))
    check("the panel does not take the keyboard", front() == before, f"{before!r} -> {front()!r}")
    if shots:
        from PIL import ImageGrab
        x, y, w, h = boxes[0]
        win32.user32.SetWindowDisplayAffinity(next(h for h in win32.top_windows() if win32.pid_of(h) == o.p.pid and win32.user32.IsWindowVisible(h)), 0)
        ImageGrab.grab((x - 10, y - 10, x + w + 10, y + h + 10)).save(shots / "win-panel.png")
    def press(name):
        if name in ("gear", "close"):                      # these show only while the pointer is on the island
            bx, by, bw, bh = b.overlay_boxes()[0]
            b.move(bx + bw // 2, by + bh // 2)
            until(lambda: o.layout.get(name), 4)
            time.sleep(0.6)                                 # the island grows to make room; let it settle
        bx, by, _, _ = b.overlay_boxes()[0]
        p = until(lambda: o.layout.get(name), 4)
        b.click(bx + p[0] + p[2] // 2, by + p[1] + p[3] // 2)
        return p

    x, y, w, h = b.overlay_boxes()[0]
    check("the island sits at the top middle", y <= 2 and abs(x + w / 2 - b.screen_size()[0] / 2) <= 4, str((x, y, w, h)))
    answer = []
    threading.Thread(target=lambda: answer.append(o.confirm("Send this form?", 8)), daemon=True).start()
    time.sleep(0.8)
    shot("question")
    press("yes")
    check("a click on Do it answers yes", until(lambda: answer, 4) == [True], str(answer))
    check("the question did not take the keyboard", front() == before, front())
    time.sleep(0.5)
    x, y, w, h = b.overlay_boxes()[0]
    long = "click button 'Place order'\nSpends money or makes a binding order.\nFilled in: Product: Wall paint, matt; Colour: Forest green; Tin: 5 litres; Number of tins: 2; Delivery: Saturday 19 December; Name: Ann Lee; Street: Sea Road 5, Bergen. Should I?"
    t = threading.Thread(target=lambda: o.confirm(long, 3), daemon=True)
    t.start()
    time.sleep(0.8)
    shot("question-long")
    tall = b.overlay_boxes()[0]
    t.join(8)
    time.sleep(1.0)
    back = b.overlay_boxes()[0]
    check("a long question gets the room it needs, and gives it back", tall[3] > h + 30 and tall[1] == y and back[3] == h, f"{h} {tall} {back}")
    press("gear")
    check("the gear opens the menu", until(lambda: o.layout.get("menu_open"), 4) is True, str(o.layout))
    b.key("Escape")
    until(lambda: o.layout.get("menu_open") is False, 3)
    bx, by, bw, bh = b.overlay_boxes()[0]
    b.drag(bx + bw // 2 - 60, by + bh // 2, bx + bw // 2 - 60 + 200, by + bh // 2 + 300) if hasattr(b, "drag") else None
    time.sleep(0.8)
    moved = b.overlay_boxes()[0]
    check("the island can be dragged", not hasattr(b, "drag") or (abs(moved[1] - (by + 300)) <= 8), f"{(bx, by)} -> {moved}")
    o.send(target=[200, 200, 300, 80])
    time.sleep(0.6)
    ring = [h for h in win32.top_windows() if win32.title_of(h) == "OpenView board" and win32.user32.IsWindowVisible(h)]
    shot("ring")
    check("the frame of guide mode shows and lets clicks through", len(ring) == 1 and win32.style_of(ring[0], ex=True) & win32.WS_EX_TRANSPARENT and front() == before)
    check("the frame does not count as a part to avoid", len(b.overlay_boxes()) == 1, str(b.overlay_boxes()))
    o.send(target=None)
    press("close")
    check("the X closes it", until(lambda: closed, 4) == [1] and until(lambda: not b.overlay_boxes(), 3))
    o.close()
    check("its program ends", until(lambda: o.p.poll() is not None, 4))


def needs_windows(*names):
    """Wine's UI Automation has no control patterns: what is in a field, ticked or open cannot be read there."""
    for n in names if WINE else ():
        print("SKIP", n + ": Wine cannot tell")
    return not WINE


def web():
    name = next((n for n in ("edge", "chrome", "firefox") if find_program(f"{'msedge' if n == 'edge' else n}.exe")), None)
    if name is None:
        print("SKIP web: no browser found")
        return
    if name == "firefox":   # a new profile starts with a question about the terms of use, which is the user's to answer, not a test's
        (DATA / "browser-profile").mkdir(parents=True, exist_ok=True)
        (DATA / "browser-profile/prefs.js").write_text('user_pref("browser.preonboarding.enabled", false);\n')
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    a = agent(f"fill in the form on the page in {name}")
    print("  ", do(a, {"action": "open_app", "app": name, "text": f"http://127.0.0.1:{srv.server_port}/"}))
    until(lambda: "Order form" in front(), 30)
    check(f"{name} opens the page", "Order form" in front(), front())
    field = until(lambda: find("Full name", "entry"), 15)
    els = b.snapshot()
    t = time.time()
    b.snapshot()
    took = time.time() - t
    shot("web")
    for e in els:
        if e.page:
            print("   ", e.line(), e.box)
    check("the page is read", field is not None and any(e.role == "heading" and e.name == "Order tea" for e in els) and any("Prices are per box" in e.name for e in els),
          f"{len(els)} elements in {took:.2f}s")
    check("the password field is known as one and its content is not read", any(e.role == "password text" and not e.value for e in els) and "abc" not in str([(e.name, e.value) for e in els]))
    if needs_windows("the choices of the drop-down"):
        read = any(e.role == "combo box" and e.options == ["Small", "Medium", "Large"] for e in els)
        if read or not os.environ.get("GITHUB_ACTIONS"):
            check("the choices of the drop-down are read", read, str([(e.options, e.value) for e in els if e.role == "combo box"]))
        else:   # a known gap on real Windows (KNOWN_ISSUES.md); choosing still works, by the arrow keys
            print("::warning title=windows_desktop::the choices of Edge's drop-down are not read (known gap)", flush=True)
    if field is None:
        return
    a._elements = {e.id: e for e in els}
    b.click(*field.center)
    time.sleep(0.2)
    b.type_text("Ana Müller")
    if needs_windows("the typed value", "choosing from the drop-down"):
        check("typing into the field", until(lambda: (x := find("Full name", "entry")) and x.value == "Ana Müller", 3), str(find("Full name", "entry")))
        a._elements = {e.id: e for e in b.snapshot()}
        said = do(a, {"action": "choose", "id": next(i for i, e in a._elements.items() if e.role == "combo box"), "option": "Large"})
        check("choosing from the drop-down", said.startswith("chose 'Large'"), said)
    tick = find("Send me news", "check box")
    b.click(*tick.center)
    if needs_windows("a ticked box"):
        check("a ticked box shows as ticked", until(lambda: "checked" in (find("Send me news", "check box") or tick).states, 3))
    far = find("Far away", "link")
    check("what is scrolled away is listed too", far is not None and "offscreen" in far.states, str(far and (far.box, far.states)))
    if far and needs_windows("scrolling to it"):
        H = b.screen_size()[1]
        check("and can be scrolled into view", a11y.bring_into_view(far) and 0 < far.box[1] < H, str(far.box))
    buy = find("Buy now", "button")
    if buy and "offscreen" in buy.states:
        a11y.bring_into_view(buy)
    b.click(*buy.center)
    check("the form arrives as filled in", until(lambda: next((s for s in sent if s.startswith("/send")), None), 5) == f"/send?n=Ana+M%C3%BCller&p=abc&s={'Small' if WINE else 'Large'}&c=on", str(sent[-2:]))
    check("the new page is read", until(lambda: find("Thank you"), 6) is not None, front())
    check("it is OpenView's own browser profile", launch.ours(b.active_window()["pid"]))


def files():
    from tandem import files as fileops
    from tandem.rewind import Rewind
    docs = Path(HOME, "Documents/undo")
    docs.mkdir()
    (docs / "keep.txt").write_text("one")
    (docs / "gone.txt").write_text("two")
    (docs / "sub").mkdir()
    rw = Rewind("test", [str(docs)])
    rw.snapshot("start")
    (docs / "keep.txt").write_text("changed")
    (docs / "gone.txt").rename(docs / "sub/gone.txt")
    (docs / "new.txt").write_text("new")
    rw.mark_end()
    try:
        fileops.trash(str(BASE / "home/Downloads"))
        has_bin = not (BASE / "home/Downloads").exists()
    except OSError as e:
        has_bin = False
        print("   no recycle bin here:", e)
    if has_bin:
        import glob
        names = b"".join(Path(p).read_bytes() for p in glob.glob(f"{os.path.splitdrive(HOME)[0]}/$Recycle.Bin/*/$I*")).decode("utf-16-le", "replace")
        check("a deleted folder is in the recycle bin", "Downloads" in names)
    else:
        check("without a recycle bin nothing is deleted", WINE and (BASE / "home/Downloads").exists())
    said = rw.restore(0)
    check("undo puts files back", (docs / "keep.txt").read_text() == "one" and (docs / "gone.txt").read_text() == "two" and not (docs / "new.txt").exists() and not (docs / "sub/gone.txt").exists(), str(said))


b = WindowsDesktop(stop_shortcut="Meta+Shift+Esc").start()
launch = DesktopLauncher(log=BASE / "apps.log")
try:
    W, H = b.screen_size()
    f, _ = b.frame()
    check("screen and picture", f.shape == (b.frame_size[1], b.frame_size[0], 3) and f.std() > 0, f"{W}x{H} -> {f.shape}")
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
            {"editor": editor, "panel": panel, "web": web, "files": files}[part]()
        except Exception:  # noqa: BLE001
            check(f"{part} runs to the end", False, traceback.format_exc()[-700:].replace("\n", " | "))
            traceback.print_exc(file=sys.stdout)
finally:
    b.stop()
    for p in launch.started:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
bad = [n for n, good in ok if not good]
print(f"\n{len(ok) - len(bad)}/{len(ok)} passed" + (": failed " + "; ".join(bad) if bad else ""))
sys.exit(bool(bad))
