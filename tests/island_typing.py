"""Live test, inside a private headless KWin: the island's text bar and its Undo button.
The bar opens from the ⌨ button, takes what is typed and sends it on Enter, closes on Esc and when a question
comes, and gives the keyboard back to the app below once it is closed. The Undo button appears when the parent
says so and reports a click.
Run: scripts/contained.sh -- .venv/bin/python tests/island_typing.py"""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

sb = Sandbox("islandtype", 74, kind="wayland").start(fresh=True)
ok = []
TYPIST = r'''
import sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
out = sys.argv[1]
w = Gtk.Window(title="Typist")
e = Gtk.Entry()
e.connect("changed", lambda *_: open(out, "w").write(e.get_text()))
w.add(e)
w.maximize()
w.show_all()
Gtk.main()
'''


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


def wait_for(f, s=4.0):
    t = time.time()
    while time.time() - t < s:
        v = f()
        if v:
            return v
        time.sleep(0.1)
    return f()


try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    os.environ["XDG_CONFIG_HOME"] = str(sb.home / ".config")
    from tandem.backends import wayland
    from tandem.overlay import Overlay
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop(stop_shortcut="Meta+Shift+Esc").start()
    typed_file = sb.dir / "typist.txt"
    typed_file.write_text("")
    ts = sb.dir / "typist.py"
    ts.write_text(TYPIST)
    subprocess.Popen([sys.executable, str(ts), str(typed_file)], env=sb.app_env("gtk"), cwd=sb.home,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    time.sleep(2.5)
    W, H = b.screen_size()
    b.click(W // 2, H // 2)                                   # the typist window has the keyboard
    time.sleep(0.4)

    got = []
    ov = Overlay()
    b.own_pids.add(ov.p.pid)
    ov.on_typed = lambda t: got.append(("typed", t))
    ov.on_typing = lambda on: got.append(("typing", on))
    ov.on_undo = lambda: got.append(("undo",))
    ov.ready.wait(5)
    ov.send(state="idle", text="")
    wait_for(lambda: b.overlay_boxes(), 4)
    time.sleep(0.8)

    # the ⌨ button shows while the pointer rests on the island, like the gear
    bx = b.overlay_boxes()[0]
    b.move(bx[0] + bx[2] // 2, bx[1] + bx[3] // 2)
    kb = wait_for(lambda: ov.layout.get("type"), 3)
    time.sleep(0.7)
    bx, kb = b.overlay_boxes()[0], ov.layout.get("type")
    check("the island has a keyboard button", bool(kb), ov.layout)
    if kb:
        b.click(bx[0] + kb[0] + kb[2] // 2, bx[1] + kb[1] + kb[3] // 2)
    else:
        ov.send(type=True)
    bar = wait_for(lambda: ov.layout.get("bar"), 3)
    check("it opens the text bar", bool(bar) and ("typing", True) in got, f"{ov.layout.get('bar')} {got}")
    time.sleep(0.5)
    b.type_text("open the browser")
    b.key("Return")
    arrived = wait_for(lambda: ("typed", "open the browser") in got, 3)
    if not arrived:                                            # some compositors give the keyboard on a click into it
        bx, bar = b.overlay_boxes()[0], ov.layout.get("bar")
        ov.send(type=True)
        time.sleep(0.6)
        bx, bar = b.overlay_boxes()[0], ov.layout.get("bar")
        if bar:
            b.click(bx[0] + bar[0] + bar[2] // 2, bx[1] + bar[1] + bar[3] // 2)
            time.sleep(0.3)
            b.type_text("open the browser")
            b.key("Return")
        arrived = wait_for(lambda: ("typed", "open the browser") in got, 3)
        print("note: the keys arrived only after a click into the bar" if arrived else "note: no keys arrived", flush=True)
    check("Enter sends what was typed", arrived, got)
    check("and closes the bar", wait_for(lambda: not ov.layout.get("bar"), 3) and ("typing", False) in got, ov.layout.get("bar"))
    check("nothing of it reached the app below", "open the browser" not in typed_file.read_text(), typed_file.read_text())

    b.click(W // 2, H // 2)
    time.sleep(0.3)
    b.type_text("abc")
    time.sleep(0.6)
    check("with the bar closed, typing goes to the app below", typed_file.read_text().endswith("abc"), typed_file.read_text())

    ov.send(type=True)
    wait_for(lambda: ov.layout.get("bar"), 3)
    bx, bar = b.overlay_boxes()[0], ov.layout.get("bar")
    if bar:
        b.click(bx[0] + bar[0] + bar[2] // 2, bx[1] + bar[1] + bar[3] // 2)
    time.sleep(0.3)
    b.key("Escape")
    check("Esc closes the bar", wait_for(lambda: not ov.layout.get("bar"), 3), ov.layout.get("bar"))

    # a question closes the bar, and typing yes into nothing answers nothing
    ov.send(type=True)
    wait_for(lambda: ov.layout.get("bar"), 3)
    res = {}
    th = threading.Thread(target=lambda: res.update(ok=ov.confirm("'Send' may send something", 4)))
    th.start()
    closed = wait_for(lambda: not ov.layout.get("bar") and ov.layout.get("yes"), 3)
    check("a question closes the bar", bool(closed), ov.layout)
    n = len(got)
    b.type_text("yes")
    b.key("Return")
    th.join(6)
    check("typed yes does not answer the question", res.get("ok") is None and not [g for g in got[n:] if g[0] == "typed"], f"{res} {got[n:]}")

    ov.send(busy=False, can_undo=True)
    ub = wait_for(lambda: ov.layout.get("undo"), 3)
    time.sleep(0.6)
    bx, ub = b.overlay_boxes()[0], ov.layout.get("undo")
    check("the Undo button shows after a task that changed files", bool(ub), ov.layout)
    if ub:
        b.click(bx[0] + ub[0] + ub[2] // 2, bx[1] + ub[1] + ub[3] // 2)
        check("and a click on it reaches OpenView", wait_for(lambda: ("undo",) in got, 3), got)
    ov.send(can_undo=False)
    check("it goes away when there is nothing to undo", wait_for(lambda: not ov.layout.get("undo"), 3), ov.layout.get("undo"))
    ov.close()
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed", flush=True)
sys.exit(0 if all(ok) else 1)
