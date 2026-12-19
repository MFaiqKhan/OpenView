"""The local Tetris player on the real desktop code path (private session): a browser game read through the
screen share, played with the portal's keys. Run behind the wall: scripts/contained.sh -- .venv/bin/python tests/reflex_desktop.py [shots]"""
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
page = Path(__file__).resolve().parent / "pages" / "tetris.html"
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


sb = Sandbox("rx", 77, kind="wayland").start(fresh=True)
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from tandem import reflex, vision
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop(fps=int(os.environ.get("FPS", "10"))).start()
    (sb.home / "tetris.html").write_text(page.read_text())
    sb.launch(os.environ.get("BROWSER", "firefox"), (sb.home / "tetris.html").as_uri())
    t0 = time.time()
    while time.time() - t0 < 40 and not any("Blocks" in (w["title"] or "") for w in b.windows()):
        time.sleep(0.5)
    time.sleep(2)

    def title():
        return next((w["title"] for w in b.windows() if "Blocks" in (w["title"] or "")), "")

    check("the game page is open", "Blocks" in title(), title())
    secs = float(os.environ.get("SECONDS_PLAY", "45"))
    t = reflex.Tetris(b, status=lambda s: print("  status:", s, flush=True))
    b.hands_busy(True)
    report = t.run(secs)
    b.hands_busy(False)
    print("  report:", report)
    if shots:
        import numpy as np, pickle
        np.save(shots / "frame.npy", b.frame()[0])
        pickle.dump(t.well, open(shots / "well.pkl", "wb"))
        if t.trace is not None:
            import json
            (shots / "trace.json").write_text(json.dumps(t.trace))
    if shots:
        vision.save_png(b.frame()[0], shots / "reflex-tetris.png")
    m = re.search(r"lines (\d+)", title())
    lines = int(m.group(1)) if m else -1
    check("the well was found", t.well is not None, str(t.well and t.well.box()))
    check("it placed many pieces", t.pieces >= secs * 0.8, f"{t.pieces} pieces")
    check("it cleared lines", lines >= secs / 6, f"{lines} lines (page title {title()!r})")
    check("the game is not over", "GAME OVER" not in title())
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
