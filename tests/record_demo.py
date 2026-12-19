"""Live test of the demo recorder inside a private headless KWin (no user screen involved).
Run: scripts/contained.sh -- .venv/bin/python tests/record_demo.py [out_dir]"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

out_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "eval/results/scratch/record").resolve()
out_dir.mkdir(parents=True, exist_ok=True)
sb = Sandbox("rec", 73, kind="wayland").start(fresh=True)
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


def probe(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(f)], capture_output=True, text=True)
    return json.loads(r.stdout or "{}")


try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    import numpy as np
    from tandem.backends import wayland
    from tandem.overlay import Overlay
    from tandem.record import ScreenRecorder
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    out = out_dir / "demo.mp4"
    rec = ScreenRecorder(None, out, log=lambda t: print("  " + t))
    b = wayland.WaylandDesktop(stop_shortcut=None, record_to=str(rec.screen_file)).start()
    sb.launch("mousepad", str(sb.home / "secret.txt"))
    time.sleep(2.5)
    secret = {w["pid"] for w in b.windows() if "ousepad" in (w["app"] or "") + (w["title"] or "")}
    sb.launch("dolphin", str(sb.home))
    time.sleep(3)
    b.focus_window("dolphin")
    ov = Overlay()
    ov.ready.wait(5)
    b.add_overlay(ov.p.pid, in_pictures=True)
    hidden = lambda: [tuple(w["box"]) for w in b.windows() if w["pid"] in secret and not w.get("min")]  # noqa: E731
    rec.b, rec.overlay, rec.hidden = b, ov, hidden
    rec.start()
    t0 = time.time()
    ov.send(state="listening", text="")
    ov.send(heard="OpenView, open my Downloads folder")
    time.sleep(1.2)
    ov.send(state="thinking", text="Reading the window...")
    ov.send(busy=True)
    time.sleep(1.5)
    ov.send(state="acting", text="click list item 'Downloads'")
    el = next((e for e in b.snapshot() if e.name == "Downloads"), None)
    if el:
        b.click(el.box[0] + el.box[2] // 2, el.box[1] + el.box[3] // 2)
    time.sleep(2.0)
    ages = []
    for _ in range(6):
        ages.append(round(time.time() - b.frame()[1], 2))
        time.sleep(0.5)
    check("the agent's own view stays fresh while recording (a window is open)", max(ages) < 1.5, str(ages))
    ov.send(state="done", text="Opened Downloads.")
    ov.send(busy=False)
    time.sleep(2.0)
    ov.send(say="Done. Your Downloads folder is open.")
    time.sleep(3.0)
    secs = time.time() - t0
    video = rec.finish()
    check("a video was made", video and video.exists(), str(video))
    p = probe(out) if video else {}
    kinds = sorted(s["codec_type"] for s in p.get("streams", []))
    dur = float(p.get("format", {}).get("duration", 0))
    check("it has a picture and captions", "video" in kinds and "subtitle" in kinds, str(kinds))
    srt = out.with_suffix(".srt").read_text()
    check("captions hold what was said and done", "Downloads folder" in srt and "click list item 'Downloads'" in srt, srt[:300])
    meta = json.loads((rec.parts / "record.json").read_text())
    check("it runs from the first frame of the screen share to the end", abs(dur - meta["seconds"]) < 1.0 and dur > secs, f"video {dur:.1f}s, recorded {meta['seconds']}s, scripted part {secs:.1f}s")
    check("raw parts are listed with their hashes", "screen.h264" in meta["sha256"] and meta["model_view_pictures"] >= 2, json.dumps(meta)[:300])
    f = out_dir / "frame.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{dur - 2:.1f}", "-i", str(out), "-frames:v", "1", str(f)], check=True)
    from PIL import Image
    img = np.asarray(Image.open(f).convert("RGB")).astype(int)
    h, w = img.shape[:2]
    inset = img[h - 40 - int(w * 0.27 * h / w):h - 30, 30:30 + int(w * 0.25)]
    check("the inset 'What the model can see' is in the corner", inset.mean() < img.mean(), f"inset {inset.mean():.0f} vs whole {img.mean():.0f}")
    print(f"audio tracks: {meta['audio']}", flush=True)
    ov.close()
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
