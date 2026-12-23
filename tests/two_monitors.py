"""OpenView on two monitors, in a private hidden KWin: the picture, the places, the drawings, another scale, a monitor switched off.
Run: scripts/contained.sh --see $PWD/.venv -- .venv/bin/python -W ignore tests/two_monitors.py"""
import base64
import io
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

sb = Sandbox("two", 77, kind="wayland", screens=2).start(fresh=True)
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


def until(what, seconds=6.0):
    t0 = time.time()
    while time.time() - t0 < seconds:
        r = what()
        if r:
            return r
        time.sleep(0.05)
    return what()


try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from PIL import Image
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    from tandem.overlay import Overlay
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop().start()
    kenv = {**os.environ, **sb.env, "QT_QPA_PLATFORM": "wayland"}

    def script(js):
        n = "two-" + str(time.time()).replace(".", "")
        b._run_kwin_script(js, n)
        b._unload_kwin_script(n)

    def screens(*what):
        before = b._screens
        subprocess.run(["kscreen-doctor", *what], env=kenv, capture_output=True)
        until(lambda: b._screens != before)
        time.sleep(0.3)

    def find(name):
        return until(lambda: next((e for e in b.snapshot() if e.name == name), None))

    def menu_opens(at):
        """A click there opens a menu that hangs below it."""
        e = find("Edit")
        b.click(*at(e))
        pop = until(lambda: [w["g"] for w in b._all_windows if w["pop"]], 3)
        b.key("Escape")
        until(lambda: not [w for w in b._all_windows if w["pop"]], 3)
        return bool(pop) and abs(pop[0][0] - e.box[0]) < 60 and abs(pop[0][1] - e.box[1] - e.box[3]) < 12

    check("both monitors are known", len(b.monitors()) == 2, str(b.monitors()))
    check("each of them has its full width in the picture", b.frame_size[0] == 2560, str(b.frame_size))
    (sb.home / "Documents/two.txt").write_text("a line on the second monitor\n" * 6)
    sb.launch("text editor", str(sb.home / "Documents/two.txt"))
    until(lambda: "two" in (b.active_window() or {}).get("c", ""), 10)
    script("workspace.activeWindow.frameGeometry = {x: 1500, y: 60, width: 600, height: 420};")
    until(lambda: b.active_window()["g"][0] == 1500)
    time.sleep(0.5)
    second = b.monitors()[1]
    check("the model gets the monitor with the window", b.view() == second, str(b.view()))
    from tests.fakes import FakeBrain           # only now: it points the data folder elsewhere, and the screen share asks by it
    brain = FakeBrain([])
    brain.sees, brain.picture = True, (90, 0)
    a = Agent(b, brain, home=str(sb.home), options=Options(), sandbox=True)
    a._fresh("look")
    img = Image.open(io.BytesIO(base64.b64decode(a.observe([], "look", [], True)[1])))
    check("its picture is that monitor, not smaller", img.size == (1280, 800), str(img.size))
    white = lambda im, l, t, r, u: sum(im.convert("L").crop((l, t, r, u)).histogram()[240:]) / ((r - l) * (u - t))  # noqa: E731
    check("the window is where the list says", white(img, 240, 250, 800, 440) > 0.9 and white(img, 20, 550, 200, 780) < 0.05)
    check("a click by a place in the picture lands", menu_opens(lambda e: a._xy(dict(zip("xy", a._grid(*e.center))))))

    for k, v in sb.env.items():
        os.environ[k] = v
    os.environ.update(GDK_BACKEND="wayland", XDG_SESSION_TYPE="wayland")
    ov = Overlay()
    b.add_overlay(ov.p.pid, in_pictures=True)
    ov.send(state="acting", text="two monitors")

    def sheet():
        return next((tuple(w["g"]) for w in b._all_windows if b._is_own(w) and w["g"][3] > 300), None)

    def ring_at(e):
        """The blue ring is drawn around the thing."""
        f, _ = b.frame()
        s = f.shape[1] / b.screen_size()[0]
        x, y, w, h = (int(v * s) for v in e.box)
        rim = f[max(0, y - 8):y + h + 8, max(0, x - 8):x + w + 8].astype(int)
        return ((rim[..., 2] > rim[..., 0] + 60) & (rim[..., 2] > rim[..., 1] + 40)).sum() > 60

    for i, x in ((1, 1500), (0, 200)):
        script(f"workspace.activeWindow.frameGeometry = {{x: {x}, y: 60, width: 600, height: 420}};")
        until(lambda: b.active_window()["g"][0] == x)
        time.sleep(0.4)
        e = find("Edit")
        ov.send(aim={"box": list(e.box), "label": "Click · Edit"})
        check(f"the ring is drawn on monitor {i + 1}", until(lambda: sheet() == b.monitors()[i] and ring_at(e), 2), str(sheet()))
    check("the sheet with the drawings is not taken for the panel", all(w < 700 for _, _, w, _ in b.overlay_boxes()), str(b.overlay_boxes()))

    def again(name, *what, lost="broken"):
        screens(*what)
        why = b.share_lost()
        t0 = time.time()
        if why:
            b.share_again()
        took = time.time() - t0
        time.sleep(0.3)
        check(f"{name}: noticed, and clicks still land", why == lost and menu_opens(lambda e: e.center), f"{why!r}, opened again in {took:.2f} s, {b.monitors()}")

    script("workspace.activeWindow.frameGeometry = {x: 1300, y: 40, width: 600, height: 420};")
    until(lambda: b.active_window()["g"][0] == 1300)
    again("the second monitor at 150 %", "output.Virtual-1.scale.1.5")
    e = find("Edit")
    ov.send(aim={"box": list(e.box), "label": "Click · Edit"})
    until(lambda: sheet() == b.monitors()[1], 2)
    check("also a small monitor's sheet is not the panel", sheet() == b.monitors()[1] and all(w < 700 for _, _, w, _ in b.overlay_boxes()), f"{sheet()} {b.overlay_boxes()}")
    again("the second monitor switched off", "output.Virtual-1.disable")
    check("one monitor: the picture is as wide as always", b.frame_size[0] == 1280 and b.view() == (0, 0, *b.screen_size()), f"{b.frame_size} {b.view()}")
    again("switched on again", "output.Virtual-1.enable", "output.Virtual-1.position.1280,0")
    ov.close()
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) and ok else 1)
