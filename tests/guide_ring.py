"""Guide mode's frame on the real compositor code path (private session): right place, clicks go
through it, it disappears. Run: .venv/bin/python tests/guide_ring.py [folder for screenshots]"""
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


sb = Sandbox("gr", 73, kind="wayland").start(fresh=True)
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from tandem import vision
    from tandem.backends import wayland
    from tandem.overlay import Overlay
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop().start()
    ov = Overlay()
    b.own_pids.add(ov.p.pid)
    ov.ready.wait(5)
    sb.launch("file manager", str(sb.home))
    time.sleep(3)
    target = next(e for e in b.snapshot() if e.name == "Documents" and e.role == "list item")

    def orange():
        f = b.frame()[0].astype(int)
        return (f[..., 0] > 220) & (abs(f[..., 1] - 122) < 35) & (abs(f[..., 2] - 69) < 40)

    was = orange()  # icons can be orange too
    ov.send(target=list(target.box))
    t0, m, before = time.time(), orange() & ~was, -1
    while time.time() - t0 < 6 and not (m.sum() > 200 and m.sum() == before):   # the desktop fades it in
        before = m.sum()
        time.sleep(0.3)
        m = orange() & ~was
    print(f"the ring stood still after {time.time() - t0:.1f} s")
    if shots:
        vision.save_png(b.frame()[0], shots / "guide-ring.png")
    ys, xs = np.nonzero(m)
    x, y, w, h = target.box
    check("the frame is drawn", m.sum() > 200, f"{m.sum()} pixels")
    if len(xs):
        off = [abs(xs.min() - (x - 6)), abs(xs.max() - (x + w + 5)), abs(ys.min() - (y - 6)), abs(ys.max() - (y + h + 5))]
        check("it surrounds the element", max(off) <= 3, f"off by {[int(o) for o in off]} px")
    b.click(*target.center)
    time.sleep(0.6)
    sel = [e.name for e in b.snapshot() if e.role == "list item" and "selected" in e.states and e.box[0] == target.box[0]]
    check("a click goes through it and selects the folder", sel == ["Documents"], str(sel))
    ov.send(target=None)
    time.sleep(0.6)
    check("it disappears", (orange() & ~was).sum() <= 20)
    check("the panel is still there", any(True for _ in b.overlay_boxes()))
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
