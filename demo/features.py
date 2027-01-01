"""Features that need no model, filmed in the hidden test desktop with the real OpenView.
scripts/contained.sh --see .venv --see ~/.local/share/tandem/packages -- .venv/bin/python demo/features.py OUTDIR"""
import json, os, shutil, subprocess, sys, threading, time
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from tandem.sandbox import Sandbox  # noqa: E402

out = Path(sys.argv[1]).resolve(); out.mkdir(parents=True, exist_ok=True)
sb = Sandbox("feat", 78, kind="wayland", size=(1280, 800)).start(fresh=True, timeout=30)
env = dict(os.environ); env.update({k: v for k, v in sb.env.items() if k != "HOME"}); env.update(sb.a11y_env())
env.update(XDG_DATA_HOME=str(sb.home / ".local/share"), TANDEM_DATA=str(sb.home / "ovdata"), XDG_CURRENT_DESKTOP="KDE", XDG_SESSION_TYPE="wayland", PYTHONUNBUFFERED="1")
env.pop("DISPLAY", None)
docs = Path.home() / "Documents"; down = Path.home() / "Downloads"
for d in (docs, down):
    d.mkdir(parents=True, exist_ok=True)
(down / "report.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n"); (down / "photo.jpg").write_bytes(b"x" * 900); (down / "song.mp3").write_bytes(b"x" * 900); (down / "tickets.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
lines, ready, t0 = [], threading.Event(), [None]
cmd = [str(HERE / ".venv/bin/python"), "-W", "ignore", "-m", "tandem.cli", "start", "--typed", "--no-voice", "--separate-browser", "--mode", "drive", "--model", "none",
       "--protect", str(docs), "--protect", str(down), "--record", str(out / "raw.mp4"), "--no-shortcut"]
p = subprocess.Popen(cmd, cwd=HERE, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)


def reader():
    for line in p.stdout:
        print(line, end="", flush=True); lines.append(line)
        if "Recording to" in line:
            t0[0] = t0[0] or time.time()
        if line.startswith("Ready"):
            ready.set()


threading.Thread(target=reader, daemon=True).start()
marks = []


def do(key, text, wait=4.0):
    marks.append({"key": key, "say": text, "at": round(time.time() - (t0[0] or time.time()), 2)})
    print(f"[demo] {marks[-1]}", flush=True)
    p.stdin.write(text + "\n"); p.stdin.flush(); time.sleep(wait)


try:
    if not ready.wait(90):
        raise SystemExit("not ready")
    page = sb.launch("firefox", "--kiosk", (HERE / "demo/site/table.html").as_uri())
    time.sleep(8)
    do("circle", "show me the Save draft button", 5)
    do("numbers", "show numbers", 5)
    do("numbers2", sys.argv[2] if len(sys.argv) > 2 else "click 9", 4)
    do("field", "type Lucia Moretti into the Name field", 4)
    do("click", "click Book", 4)
    do("timer", "remind me in 8 seconds to take the bread out", 14)
    page.terminate(); time.sleep(1)
    dol = sb.launch("dolphin", str(down)); time.sleep(5)
    do("direct", "move report.pdf to Documents", 6)
    do("direct2", "how many files are in Downloads", 5)
    do("undo", "undo that", 6)
    dol.terminate()
finally:
    (out / "marks.json").write_text(json.dumps(marks, indent=1))
    subprocess.run([str(HERE / ".venv/bin/python"), "-W", "ignore", "-m", "tandem.cli", "quit"], cwd=HERE, env=env)
    try:
        p.wait(60)
    except subprocess.TimeoutExpired:
        p.terminate()
    sb.stop()
