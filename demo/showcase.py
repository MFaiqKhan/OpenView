"""A demo video that OpenView records of itself, on the real desktop.

    .venv/bin/python demo/showcase.py --out eval/results/demo-video/openview-demo.mp4 [--service tokenrouter] [--only 1,3]

What it does:
  - makes a new, empty KDE virtual desktop and switches to it, so none of your own windows are in the video
    (Plasma's task bar shows only the windows of the current desktop); your windows stay on their desktop
  - asks the notification service not to show pop-ups while it records
  - puts the demo's files in ~/OpenView-test/showcase (a folder this script made; it refuses any other)
  - starts `openview start --typed --record OUT` and gives it the tasks below one after another, the way you
    would type them, waiting for each to end
  - at the end: OpenView quits, the recording is finished, the empty desktop is removed and you are back
    on your own desktop

The first time KDE may ask to share the screen: choose the screen and press Approve. Keep your hands off the
mouse and keyboard while it runs (OpenView pauses when you take over).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
BASE = Path.home() / "OpenView-test"
SHOW = BASE / "showcase"
MARK = ".made-by-openview-showcase"

TASKS = [
    ("Open Chrome, look up on Wikipedia the year the Linux kernel was first released, "
     "and write that year in one sentence to ~/OpenView-test/showcase/linux.txt.", 240),
    ("Sort the files in ~/OpenView-test/showcase/Downloads into folders by type: Images, Documents and Music.", 180),
    ("Undo that.", 60),
    ("Open ~/OpenView-test/showcase/todo.txt in the text editor, add the line 'Post the OpenView demo' at the end and save it.", 180),
    ("Open a Tetris game in Chrome and play it for 45 seconds.", 240),
]

FILES = {
    "todo.txt": "Things to do\n- Record a demo\n- Write the README\n",
    "Downloads/beach.jpg": None, "Downloads/receipt-march.pdf": None, "Downloads/cat.png": None,
    "Downloads/song.mp3": None, "Downloads/notes.docx": None, "Downloads/sunset.jpg": None,
}


def prepare():
    if SHOW.exists() and not (SHOW / MARK).exists():
        sys.exit(f"{SHOW} exists and was not made by this script: not touching it")
    if SHOW.exists():
        subprocess.run(["rm", "-rf", "--", str(SHOW)], check=True)
    (SHOW / "Downloads").mkdir(parents=True)
    (SHOW / MARK).write_text("")
    for name, text in FILES.items():
        p = SHOW / name
        if text is not None:
            p.write_text(text)
        else:
            p.write_bytes(b"demo file " + name.encode() + b"\n")


def kwin(method, *args, sig=""):
    cmd = ["gdbus", "call", "--session", "--dest", "org.kde.KWin", "--object-path", "/VirtualDesktopManager"]
    return subprocess.run(cmd + ["--method", method, *args], capture_output=True, text=True).stdout


def desktops():
    out = subprocess.run(["gdbus", "call", "--session", "--dest", "org.kde.KWin", "--object-path", "/VirtualDesktopManager",
                          "--method", "org.freedesktop.DBus.Properties.Get", "org.kde.KWin.VirtualDesktopManager", "desktops"],
                         capture_output=True, text=True).stdout
    import re
    return re.findall(r"\((?:uint32 )?\d+, '([^']+)', '([^']*)'\)", out)


def current() -> str:
    out = subprocess.run(["gdbus", "call", "--session", "--dest", "org.kde.KWin", "--object-path", "/VirtualDesktopManager",
                          "--method", "org.freedesktop.DBus.Properties.Get", "org.kde.KWin.VirtualDesktopManager", "current"],
                         capture_output=True, text=True).stdout
    return out.split("'")[1] if "'" in out else ""


def set_current(did: str):
    subprocess.run(["gdbus", "call", "--session", "--dest", "org.kde.KWin", "--object-path", "/VirtualDesktopManager",
                    "--method", "org.freedesktop.DBus.Properties.Set", "org.kde.KWin.VirtualDesktopManager", "current",
                    f"<'{did}'>"], capture_output=True)


def quiet_notifications() -> int | None:
    out = subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications", "--object-path",
                          "/org/freedesktop/Notifications", "--method", "org.freedesktop.Notifications.Inhibit",
                          "org.tandem.Tandem", "Recording the OpenView demo", "{}"], capture_output=True, text=True).stdout
    try:
        return int(out.strip("()\n, ").split()[-1])
    except (ValueError, IndexError):
        return None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default=str(HERE / "eval/results/demo-video/openview-demo.mp4"))
    p.add_argument("--service", default="tokenrouter")
    p.add_argument("--only", help="task numbers, like 1,3")
    p.add_argument("--pause", type=float, default=4.0, help="seconds between tasks")
    a = p.parse_args()
    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    tasks = [t for i, t in enumerate(TASKS, 1) if not a.only or str(i) in a.only.split(",")]

    prepare()
    home_desk = current()
    before = {d for d, _ in desktops()}
    demo_desk = None
    if before and home_desk in before:   # only when KWin's list was read; otherwise stay on this desktop
        kwin("org.kde.KWin.VirtualDesktopManager.createDesktop", str(len(before)), "OpenView demo")
        time.sleep(0.5)
        demo_desk = next((d for d, n in desktops() if n == "OpenView demo" and d not in before), None)
    if demo_desk:
        set_current(demo_desk)
    cookie = quiet_notifications()
    time.sleep(1.5)

    env = dict(os.environ, TANDEM_SERVICE=a.service, TANDEM_API_PICTURES="1")
    cmd = [str(HERE / ".venv/bin/python"), "-m", "tandem.cli", "start", "--typed", "--separate-browser",
           "--trust-my-words", "--mode", "drive", "--protect", str(SHOW), "--model", "cloud", "--service", a.service, "--record", str(out)]
    print("running:", " ".join(cmd), flush=True)
    proc = subprocess.Popen(cmd, cwd=HERE, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, bufsize=1)
    lines: list[str] = []
    ready = threading.Event()

    def reader():
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            lines.append(line)
            if line.startswith("Ready."):
                ready.set()
    threading.Thread(target=reader, daemon=True).start()
    try:
        if not ready.wait(180):
            print("OpenView did not get ready (screen sharing not approved?)")
            return 1
        time.sleep(3)
        for text, limit in tasks:
            n = len(lines)
            try:
                proc.stdin.write(text + "\n")
                proc.stdin.flush()
            except (BrokenPipeError, OSError):
                print("[showcase] OpenView has ended")
                break
            t0 = time.time()
            while time.time() - t0 < limit:
                if any(l.startswith("  OpenView:") for l in lines[n:]) or proc.poll() is not None:
                    break
                time.sleep(0.5)
            else:
                print(f"[showcase] task still running after {limit} s, going on")
            time.sleep(a.pause)
        time.sleep(2)
    finally:
        if proc.poll() is None:
            subprocess.run([str(HERE / ".venv/bin/python"), "-m", "tandem.cli", "quit"], cwd=HERE, env=env)
            try:
                proc.wait(180)
            except subprocess.TimeoutExpired:
                proc.terminate()
        if cookie is not None:
            subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications", "--object-path",
                            "/org/freedesktop/Notifications", "--method", "org.freedesktop.Notifications.UnInhibit",
                            str(cookie)], capture_output=True)
        if home_desk:
            set_current(home_desk)
        now = {d for d, _ in desktops()}
        # remove only the desktop made here, and only while the user's own desktops are all still there
        if demo_desk and demo_desk in now and demo_desk not in before and before <= now and len(now) > 1:
            time.sleep(1)
            kwin("org.kde.KWin.VirtualDesktopManager.removeDesktop", demo_desk)
    print("video:", out, "exists" if out.exists() else "MISSING")
    return 0


if __name__ == "__main__":
    sys.exit(main())
