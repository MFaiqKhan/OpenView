"""Live test, inside a private headless KWin: the island can be dragged and keeps its place, lets clicks through
around itself, goes round the screen with the move key, is only the eye and Stop while the user has the mouse, and its question
card answers to the keyboard (Meta+Shift+Enter / Meta+Shift+Backspace through KWin's own shortcuts).
Run: scripts/contained.sh -- .venv/bin/python tests/island_move.py"""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

sb = Sandbox("island", 73, kind="wayland").start(fresh=True)
ok = []
CLICKER = r'''
import sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
out = open(sys.argv[1], "a")
w = Gtk.Window(title="Clicker")
w.connect("button-press-event", lambda *_: (out.write("click\n"), out.flush()))
w.add_events(1 << 8)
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
    os.environ["XDG_CONFIG_HOME"] = str(sb.home / ".config")       # the island saves its look here
    from tandem.backends import wayland
    from tandem.overlay import Overlay, pos_file, NARROW, SHADOW
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop(stop_shortcut="Meta+Shift+Esc").start()
    clicks = sb.dir / "clicks.txt"
    clicks.write_text("")
    cs = sb.dir / "clicker.py"
    cs.write_text(CLICKER)
    subprocess.Popen([sys.executable, str(cs), str(clicks)], env=sb.app_env("gtk"), cwd=sb.home,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    time.sleep(2.5)
    n_clicks = lambda: clicks.read_text().count("click")   # noqa: E731
    W, H = b.screen_size()

    ov = Overlay()
    b.own_pids.add(ov.p.pid)
    ov.ready.wait(5)
    ov.send(state="acting", text="working on it", busy=True)
    box = wait_for(lambda: b.overlay_boxes() and ov.layout.get("stop") and b.overlay_boxes()[0])
    time.sleep(0.8)                                  # let it settle
    box = b.overlay_boxes()[0]
    x, y, w, h = box
    check("the island starts at the top middle", y < 40 and abs(x + w / 2 - W / 2) < 4, box)

    c0 = n_clicks()
    b.click(x + 5, y + h // 2)                       # in the room for the shadow, beside the island
    time.sleep(0.6)
    check("a click beside the island reaches the window below", n_clicks() == c0 + 1, f"{c0} -> {n_clicks()}")
    c0 = n_clicks()
    b.click(x + SHADOW + 40, y + h // 2)              # on the island's body
    time.sleep(0.6)
    check("a click on the island does not", n_clicks() == c0, f"{c0} -> {n_clicks()}")

    time.sleep(1.2)                                   # the click above made it open up: a hand waits until it has
    x, y, w, h = b.overlay_boxes()[0]
    b.drag(x + SHADOW + 40, y + h // 2, x + SHADOW + 40 + 300, y + h // 2 + 400)
    time.sleep(2.0)
    nb = b.overlay_boxes()[0]
    check("dragging moves the island with the hand", abs(nb[0] + nb[2] / 2 - (x + w / 2 + 300)) <= 6 and abs(nb[1] - (y + 400)) <= 6, f"{box} -> {nb}")   # it keeps its middle where it is put
    check("its place is kept", ov.island is not None and pos_file().exists(), f"{ov.island} {pos_file().exists()}")

    hit = []
    ov.on_stop = lambda: hit.append(1)
    ov.send(busy=True)
    time.sleep(0.6)
    nb = b.overlay_boxes()[0]
    sx = ov.layout["stop"]
    b.click(nb[0] + sx[0] + sx[2] // 2, nb[1] + sx[1] + sx[3] // 2)
    time.sleep(0.5)
    check("its Stop button works where it is now", hit, f"{nb} {sx}")
    ov.send(busy=False)
    ov.close()
    time.sleep(0.5)

    ov = Overlay()                                     # the next start
    b.own_pids.add(ov.p.pid)
    ov.ready.wait(5)
    ov.send(state="idle", text="")
    nb2 = wait_for(lambda: b.overlay_boxes() and b.overlay_boxes()[0])
    check("the next start puts it where it was dragged", nb2 and abs(nb2[0] + nb2[2] / 2 - (nb[0] + nb[2] / 2)) <= 6
          and abs(nb2[1] - nb[1]) <= 6, f"{nb} -> {nb2}")

    ov.send(key="move")
    time.sleep(0.8)
    mb = b.overlay_boxes()[0]
    check("the move key takes it to the top right", abs(mb[0] + mb[2] - W) <= 2 and mb[1] <= 2, f"{mb} W={W}")
    ov.send(key="move")
    time.sleep(0.8)
    mb = b.overlay_boxes()[0]
    check("and on to the bottom right", abs(mb[0] + mb[2] - W) <= 2 and abs(mb[1] + mb[3] - H) <= 2, f"{mb} H={H}")

    b.click(mb[0] + SHADOW + 40, mb[1] + mb[3] // 2, count=2)
    time.sleep(0.8)
    db = b.overlay_boxes()[0]
    check("a double click puts it back at the top middle", db[1] < 40 and abs(db[0] + db[2] / 2 - W / 2) < 4
          and not pos_file().exists(), f"{db} {pos_file().exists()}")

    b.move(W // 2, H - 60)                            # the hand leaves the island
    time.sleep(0.9)
    ov.send(state="thinking", text="Reading the page with the order form and the delivery dates for next week")
    time.sleep(1.0)
    wide = b.overlay_boxes()[0]
    ov.send(state="paused", text="You are using the mouse or keyboard, so I am holding still. I go on 2 s after you stop. To end the task: Stop.")
    time.sleep(1.0)
    check("it says who has the mouse", "You have the mouse" in ov.layout.get("text", ""), ov.layout.get("text"))
    only_eye = NARROW * ov.layout["eye"][2] / 28 + 2 * SHADOW + 4      # it grows with the desktop's font: the eye is 28 px at the usual size
    wait_for(lambda: b.overlay_boxes()[0][2] <= only_eye, 12)      # (a busy computer draws the closing slowly)
    small = b.overlay_boxes()[0]
    check("and is only the eye then", small[2] <= only_eye and small[2] < wide[2], f"{wide} -> {small}")
    ov.send(busy=True)
    time.sleep(0.6)
    check("with Stop beside it while a task runs", ov.layout.get("stop") and b.overlay_boxes()[0][2] <= 160, f"{b.overlay_boxes()[0]} {ov.layout.get('stop')}")
    ov.send(busy=False)
    ov.send(state="thinking", text="You let go. Waiting for the model's answer.")
    time.sleep(1.0)
    check("and grows again when OpenView goes on", b.overlay_boxes()[0][2] > small[2], b.overlay_boxes()[0])

    # 22 December 2026: the agent asks the island out of the way of a click (session.py on_dodge); a dragged one stayed
    def middle():
        q = b.overlay_boxes()[0]
        return q[0] + q[2] / 2, q[1] + q[3] / 2

    ov.send(state="acting", text="typing the address", busy=True)
    time.sleep(0.8)
    ov.send(edge="bottom")
    went = wait_for(lambda: middle()[1] > H / 2, 1.5)
    check("asked out of the way, the island goes to the other edge", went, middle())
    ov.send(busy=False)
    ov.send(state="idle", text="")
    back = wait_for(lambda: middle()[1] < 60, 2)
    check("and is back at the top when the task is over", back, middle())
    time.sleep(1.2)
    q = b.overlay_boxes()[0]
    b.drag(q[0] + SHADOW + 40, q[1] + q[3] // 2, q[0] + SHADOW + 40 + 200, q[1] + q[3] // 2 + 60)
    time.sleep(0.5)
    b.move(W // 2, H - 60)
    time.sleep(1.2)
    home = middle()
    ov.send(state="acting", text="typing the address", busy=True)
    time.sleep(0.8)
    ov.send(edge="bottom")
    went = wait_for(lambda: middle()[1] > H / 2, 1.5)
    check("a dragged island goes out of the way too", went, f"{home} -> {middle()}")
    ov.send(busy=False)
    ov.send(state="idle", text="")
    back = wait_for(lambda: abs(middle()[0] - home[0]) <= 6 and abs(middle()[1] - home[1]) <= 6, 2)
    check("and goes back to where the user put it", back and pos_file().exists(), f"{home} -> {middle()}")
    q = b.overlay_boxes()[0]
    b.click(q[0] + SHADOW + 40, q[1] + q[3] // 2, count=2)
    time.sleep(0.8)

    # a timed task: the island counts down
    ov.send(state="acting", text="key Left", busy=True, timer={"until": time.time() + 75, "total": 100})
    time.sleep(1.5)
    ov.send(state="acting", text="key Right")              # any change makes the island report its layout again
    time.sleep(0.6)
    from tandem import vision
    vision.save_png(b.frame()[0], sb.dir / "timer.png")
    check("a timed task shows the time left", ov.layout.get("clock") and ov.layout.get("clock_text", "").startswith("1:1"),
          f"{ov.layout.get('clock')} {ov.layout.get('clock_text')!r}")
    ov.send(timer=None, busy=False)
    time.sleep(0.6)
    ov.send(state="idle", text="")
    time.sleep(0.6)
    check("and hides it when the task ends", not ov.layout.get("clock"), ov.layout.get("clock"))

    # 20 December 2026: a long "Done" summary made the island wider than the screen
    long = ("Searched x.com Latest for 'open source skydive', 'skydive linux', 'skydive alternative' and 'skydive clone', read about 100 posts, "
            "saved 28 fitting ones with remember, and wrote the best 15 (handle, post text, likes and views, link, short reply) to a file. " * 3)
    ov.send(state="done", text=long)
    time.sleep(1.5)
    vision.save_png(b.frame()[0], sb.dir / "done-long.png")
    lb = b.overlay_boxes()[0]
    check("a long Done text stays on the screen", lb[0] >= 0 and lb[0] + lb[2] <= W and lb[2] <= W * 0.6, (lb, W))
    ov.send(state="idle", text="")
    time.sleep(0.6)

    b.on_key = lambda k: ov.send(key=k)
    ov.send(keys=b.keys)
    for keys, want in (("super+shift+Return", True), ("super+shift+BackSpace", False)):
        res = {}
        th = threading.Thread(target=lambda: res.update(ok=ov.confirm("'Send' may send something", 10)))
        th.start()
        time.sleep(1.0)
        b.key(keys)
        th.join(5)
        check(f"{keys} answers the question ({'yes' if want else 'no'})", res.get("ok") is want, res)

    # a question: the buttons say what they do, and the ring stays on what it is about
    ov.send(aim={"box": [300, 400, 160, 48], "label": "Click Send?", "hold": True})
    res = {}
    th = threading.Thread(target=lambda: res.update(ok=ov.confirm("click button 'Send'\nThis sends the letter to anna@example.com. Should I?", 10, yes="Send it", no="Don't send")))
    th.start()
    wait_for(lambda: ov.layout.get("yes"), 3)
    time.sleep(0.6)
    vision.save_png(b.frame()[0], sb.dir / "question.png")
    lay = ov.layout
    check("the question and its buttons in plain words", (lay.get("question"), lay.get("yes_text"), lay.get("no_text")) == ("Click “Send”?", "Send it", "Don't send"), lay)
    bx, nb_ = b.overlay_boxes()[0], lay["no"]
    b.click(bx[0] + nb_[0] + nb_[2] // 2, bx[1] + nb_[1] + nb_[3] // 2)
    th.join(5)
    check("its No button says no", res.get("ok") is False, res)
    b.move(W // 2, H - 60)
    time.sleep(1.2)

    # the microphone switch, and the eye that closes with it
    heard = []
    ov.on_mic = heard.append
    ov.send(state="idle", text="", mic=True)
    time.sleep(0.5)
    bx = b.overlay_boxes()[0]
    b.move(bx[0] + bx[2] // 2, bx[1] + bx[3] // 2)
    mb = wait_for(lambda: ov.layout.get("mic"), 3)
    time.sleep(0.7)
    bx, mb = b.overlay_boxes()[0], ov.layout.get("mic")
    b.click(bx[0] + mb[0] + mb[2] // 2, bx[1] + mb[1] + mb[3] // 2)
    check("the microphone switch works", wait_for(lambda: heard, 3) == [False] and wait_for(lambda: ov.layout.get("mic_on") is False, 3), f"{heard} {ov.layout.get('info')}")

    # the gear and the right-click menu
    ov.send(state="idle", text="")
    time.sleep(0.8)
    bx = b.overlay_boxes()[0]
    b.move(bx[0] + bx[2] // 2, bx[1] + bx[3] // 2)    # the gear shows while the pointer is on the island
    wait_for(lambda: ov.layout.get("gear"), 3)
    time.sleep(0.7)
    bx = b.overlay_boxes()[0]
    gb = ov.layout.get("gear")
    check("the island has a gear button", bool(gb), ov.layout)
    if gb:
        b.click(bx[0] + gb[0] + gb[2] // 2, bx[1] + gb[1] + gb[3] // 2)
        opened = wait_for(lambda: ov.layout.get("menu_open"), 3)
        check("the gear opens the menu", bool(opened), ov.layout)
        b.click(W // 2, H - 60)                       # a click elsewhere closes it
        closed = wait_for(lambda: ov.layout.get("menu_open") is False, 3)
        check("a click elsewhere closes the menu", bool(closed), ov.layout)
        b.click(bx[0] + SHADOW + 40, bx[1] + bx[3] // 2, button="right")
        opened = wait_for(lambda: ov.layout.get("menu_open"), 3)
        check("a right click on the island opens the menu", bool(opened), ov.layout)
        b.click(W // 2, H - 60)
        wait_for(lambda: ov.layout.get("menu_open") is False, 3)
    ov.send(**{"color-scheme": 1})                    # (the test desktop says "light" itself, 23 December 2026)
    check("without a choice it looks like the desktop", wait_for(lambda: ov.layout.get("theme") == "dark", 3), ov.layout.get("theme"))
    ov.send(**{"color-scheme": 2})
    check("and follows it", wait_for(lambda: ov.layout.get("theme") == "light", 3), ov.layout.get("theme"))
    ov.send(**{"color-scheme": 1})
    ov.send(pick="light")
    time.sleep(0.6)
    check("the menu's Light look switches the theme and saves it", ov.layout.get("theme") == "light"
          and '"island_theme": "light"' in (Path(os.environ["XDG_CONFIG_HOME"]) / "tandem/settings.json").read_text(), ov.layout.get("theme"))
    ov.close()
    b.stop()
finally:
    sb.stop()
import shutil  # noqa: E402
for name in ("timer", "question", "done-long"):
    if (sb.dir / f"{name}.png").exists():
        shutil.copy(sb.dir / f"{name}.png", Path(__file__).resolve().parent.parent / f"eval/results/scratch/island-{name}.png")
print(f"{sum(ok)}/{len(ok)} passed", flush=True)
sys.exit(0 if all(ok) else 1)
