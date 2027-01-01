"""What changed, used as a person would, inside a private headless KWin: the island's "5 changes" button is clicked with the
mouse, the window shows each change, single ones and a group are put back with its buttons, and then everything.
Pictures of both themes go to the folder given, for a look at them.
Run: scripts/contained.sh -- .venv/bin/python tests/changes_window.py [FOLDER]"""
import csv
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent.parent)]
from tandem.sandbox import Sandbox  # noqa: E402

out = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
sb = Sandbox("changes", 79, kind="wayland").start(fresh=True)
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


def wait_for(f, s=8.0):
    t = time.time()
    while time.time() - t < s:
        if v := f():
            return v
        time.sleep(0.1)
    return f()


try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    os.environ["XDG_CONFIG_HOME"] = str(sb.home / ".config")
    os.environ["TANDEM_DATA"] = str(sb.home / "data")
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi
    from PIL import Image, ImageDraw
    from tandem import whatchanged as W
    from tandem.backends import wayland
    from tandem.overlay import Overlay
    from tandem.rewind import Rewind
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop(stop_shortcut="Meta+Shift+Esc").start()

    # ---- a task that changed five things
    def picture(p, colour):
        im = Image.new("RGB", (640, 400), colour)
        ImageDraw.Draw(im).ellipse((220, 100, 420, 300), fill="white")
        im.save(p)
    D, L = sb.home / "Documents", sb.home / "Downloads"
    for p in (D, L):
        shutil.rmtree(p, ignore_errors=True)
        p.mkdir(parents=True)
    plan = "Trip to Hunza\n\nWe leave on Friday at 7 in the morning.\nFour people, two rooms.\nBring warm clothes.\n"
    (D / "trip plan.txt").write_text(plan)
    with open(D / "costs.csv", "w", newline="") as f:
        csv.writer(f).writerows([["Item", "Price"], ["Rent", "900"], ["Food", "240"]])
    picture(D / "logo.png", "#b03a2e")
    logo = (D / "logo.png").read_bytes()
    for i in range(1, 6):
        (L / f"invoice {i}.pdf").write_bytes(b"%PDF " + bytes([i]) * 900)
    rw = Rewind("20261222-1900", [str(D), str(L)])
    rw.snapshot("Sort my invoices, fix the costs and move the trip to Saturday")
    (D / "trip plan.txt").write_text(plan.replace("Friday at 7", "Saturday at 6") + "Ask for a room with a view.\n")
    with open(D / "costs.csv", "w", newline="") as f:
        csv.writer(f).writerows([["Item", "Price"], ["Rent", "950"], ["Food", "240"], ["Phone", "20"]])
    picture(D / "logo.png", "#1f618d")
    (D / "Invoices").mkdir()
    for i in range(1, 6):
        shutil.move(L / f"invoice {i}.pdf", D / "Invoices" / f"invoice {i}.pdf")
    rw.mark_end()
    n = len(W.gather(rw))

    # ---- the island's button
    ov = Overlay()
    b.own_pids.add(ov.p.pid)
    ov.ready.wait(5)
    asked = []
    ov.on_changes = lambda: asked.append(1)
    ov.send(state="done", text="Sorted the invoices and fixed the costs.")
    ov.send(can_undo=True, changes=n)
    box = wait_for(lambda: ov.layout.get("changes"))
    time.sleep(1.2)
    check("the island shows how much changed", ov.layout.get("changes_text") == f"{n} changes" and ov.layout.get("undo"), ov.layout.get("changes_text"))
    x, y, w, h = b.overlay_boxes()[0]
    cx, cy, cw, ch = ov.layout["changes"]
    if out:
        out.mkdir(parents=True, exist_ok=True)
        fr = b.frame()[0]
        Image.fromarray(fr[y:y + h, max(0, x - 40):x + w + 40]).save(out / "island.png")
    b.click(x + cx + cw // 2, y + cy + ch // 2)
    check("a click on it asks for the window", wait_for(lambda: asked, 3), asked)
    ov.send(can_undo=False)
    time.sleep(0.4)
    check("without changes both buttons are gone", not ov.layout.get("changes") and not ov.layout.get("undo"), ov.layout.get("changes"))
    ov.close()

    # ---- the window
    env = {**sb.app_env("gtk"), "TANDEM_DATA": os.environ["TANDEM_DATA"], "NO_AT_BRIDGE": "0", "GTK_A11Y": "atspi"}
    root = str(Path(__file__).resolve().parent.parent)

    def find(pred, at=None, depth=0):
        at = at or Atspi.get_desktop(0)
        try:
            kids = range(at.get_child_count())
        except Exception:  # noqa: BLE001
            return None
        for i in kids:
            try:
                c = at.get_child_at_index(i)
                if c is None:
                    continue
                if pred(c):
                    return c
            except Exception:  # noqa: BLE001
                continue
            if depth < 30 and (r := find(pred, c, depth + 1)) is not None:
                return r
        return None

    def press(name, wait=8):
        def there(c):
            return (c.get_name() or "").strip() == name and c.get_role_name() in ("button", "push button", "toggle button") and c.get_state_set().contains(Atspi.StateType.SENSITIVE)
        c = wait_for(lambda: find(there), wait)
        if c is None or c.get_action_iface() is None:
            return False
        c.get_action_iface().do_action(0)
        time.sleep(0.6)
        return True

    def shot(name):
        if out:
            time.sleep(0.8)
            Image.fromarray(b.frame()[0]).save(out / f"{name}.png")

    for theme in ("dark", "light"):
        p = subprocess.Popen([sys.executable, "-m", "tandem.cli", "changes", rw.session], cwd=root, env={**env, "ADW_DEBUG_COLOR_SCHEME": f"prefer-{theme}"},
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        t0 = time.time()
        win = wait_for(lambda: find(lambda c: c.get_role_name() in ("frame", "window") and c.get_name() == "What changed"), 12)
        check(f"the window opens ({theme})", win is not None, f"{time.time() - t0:.1f} s")
        wait_for(lambda: find(lambda c: "Saturday" in (c.get_name() or "")), 5)
        shot(f"window-{theme}")
        if theme == "dark":
            p.terminate()
            p.wait(5)
            wait_for(lambda: find(lambda c: c.get_name() == "What changed") is None, 5)
    check("it says what the task did", find(lambda c: (c.get_name() or "").startswith("I changed ")) is not None)
    # one change inside a file: the new row goes, the new price stays
    costs = (D / "costs.csv").read_text()
    check("one change inside a file goes back with its own button", press("Undo line 4") and wait_for(lambda: "Phone" not in (D / "costs.csv").read_text(), 3), repr(costs))
    check("the other change in that file stays", "950" in (D / "costs.csv").read_text())
    check("a message says what went back", find(lambda c: (c.get_name() or "").startswith("Taken back")) is not None)
    shot("window-one-piece-back")
    check("one file goes back with its button", press("Put back trip plan.txt") and wait_for(lambda: (D / "trip plan.txt").read_text() == plan, 3))
    check("the others stay as the task left them", (D / "logo.png").read_bytes() != logo and "950" in (D / "costs.csv").read_text() and (D / "Invoices/invoice 3.pdf").exists())
    check("the five moved files go back together", press("Put all back") and wait_for(lambda: all((L / f"invoice {i}.pdf").exists() for i in range(1, 6)), 5),
          sorted(x.name for x in L.iterdir()))
    check("and the picture is still the new one", (D / "logo.png").read_bytes() != logo)
    check("one message tells it, not five", find(lambda c: (c.get_name() or "") == "5 files are as they were before") is not None)
    shot("window-some-back")
    (D / "costs.csv").write_text((D / "costs.csv").read_text() + "Mine,1\n")            # the user goes on working on it
    check("everything else goes back at once", press("Put everything back") and wait_for(lambda: (D / "logo.png").read_bytes() == logo, 3))
    check("what the user changed since is left alone", "Mine,1" in (D / "costs.csv").read_text())
    shot("window-end")
    p.terminate()
    said = p.communicate(timeout=5)[0]
    bad = [ln for ln in said.splitlines() if "Traceback" in ln or "CRITICAL" in ln or "Error" in ln]
    check("without an error message", not bad, bad[:3])
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)} of {len(ok)} checks passed")
sys.exit(0 if all(ok) else 1)
