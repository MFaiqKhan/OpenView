"""The long OpenView demo: about ten scenes on the real desktop, recorded by OpenView itself.

Like showcase.py (same empty virtual desktop, notifications held back, files only in ~/OpenView-test/showcase), plus:
  - a small local web server for the shop, recipe and calendar pages in demo/site (127.0.0.1:8777); what those pages
    receive (orders, comments, calendar saves) is written to <out>-site.jsonl, so the video's claims can be checked
  - scenes that type while a task runs: a correction ("No, make it about the sea"), "stop", and "yes" when OpenView asks
  - between scenes every window on the demo desktop is closed (only windows on that desktop)

  .venv/bin/python demo/showcase2.py [--only wiki,sort] [--out FILE.mp4]
"""
from __future__ import annotations

import argparse
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import showcase as sc  # noqa: E402

HERE = sc.HERE
SHOW = sc.SHOW
SITE = HERE / "demo/site"
PORT = 8777
U = f"http://127.0.0.1:{PORT}"

SCENES = [
    dict(key="wiki", title="Looks it up, writes it down",
         task=f"Look up on Wikipedia the year the Linux kernel was first released, write it in one sentence to "
              f"~/OpenView-test/showcase/linux.txt, then open that file in the text editor.", limit=240),
    dict(key="sort", title="Tidies a folder",
         task="Open ~/OpenView-test/showcase/Downloads in the file manager and sort the files into folders by type: "
              "Images, Documents and Music.", limit=240),
    dict(key="undo", title="Undo anything", task="Undo that.", limit=60),
    dict(key="calendar", title="Moves a meeting",
         task=f"Open my team calendar at {U}/calendar.html and move the design crit to Thursday at 10:00.", limit=240),
    dict(key="shop", title="Recipe to groceries, asks before paying",
         task=f"Read the brownie recipe at {U}/recipe.html and order everything it needs from {U}/shop.html, "
              f"one of each, with delivery tomorrow morning.", limit=420, answer="yes"),
    dict(key="poem", title="Change your mind mid-task",
         task="Open the text editor and write a four-line poem about Karachi, then save it as "
              "~/OpenView-test/showcase/poem.txt.", limit=240,
         cut_in=("[acting]", 2.0, "No, make the poem about the sea instead.")),
    dict(key="terminal", title="Uses the terminal",
         task="Open a terminal and tell me how much free space is left on my home drive.", limit=180),
    dict(key="show", title="Shows you where to click",
         task="Open https://en.wikipedia.org/wiki/Linux in Chrome and show me where I can switch the page to another "
              "language.", limit=180),
    dict(key="2048", title="Stops the moment you say so",
         task="Open https://play2048.co in Chrome and play 2048.", limit=180,
         cut_in=("[acting]", 40.0, "stop")),
    dict(key="tetris", title="Plays in real time",
         task="Open https://tetris.com/play-tetris in Chrome, press Play and play Tetris for 40 seconds.", limit=240),
]

# Only real websites (and local files and apps): no demo pages. Nothing is bought, posted or signed in to.
REAL_SCENES = [
    dict(key="wiki", title="Looks it up, writes it down",
         task="Look up on Wikipedia the year the Linux kernel was first released, write it in one sentence to "
              "~/OpenView-test/showcase/linux.txt, then open that file in the text editor.", limit=240),
    dict(key="sort", title="Tidies a folder",
         task="Open ~/OpenView-test/showcase/Downloads in the file manager and sort the files into folders by type: "
              "Images, Documents and Music.", limit=240),
    dict(key="undo", title="Undo anything", task="Undo that.", limit=60),
    dict(key="maps", title="Answers from Google Maps",
         task="Use Google Maps to find how long it takes to walk from the Eiffel Tower to the Louvre, and tell me.", limit=200),
    dict(key="github", title="Reads a page, keeps a note",
         task="How many stars does the torvalds/linux repository have on GitHub? Add the number to "
              "~/OpenView-test/showcase/notes.txt.", limit=200),
    dict(key="hn", title="Reads the news",
         task="Open Hacker News and tell me the titles of the top three stories right now.", limit=160),
    dict(key="amazon", title="Fills a cart, never checks out",
         task="On amazon.com, find a cheap, well-rated USB-C to USB-C cable and add one to the cart. Do not check out.", limit=300, answer="yes"),
    dict(key="poem", title="Change your mind mid-task",
         task="Open the text editor and write a four-line poem about Karachi, then save it as "
              "~/OpenView-test/showcase/poem.txt.", limit=240,
         cut_in=("[acting]", 2.0, "No, make the poem about the sea instead.")),
    dict(key="terminal", title="Uses the terminal",
         task="Open a terminal and tell me how much free space is left on my home drive.", limit=180),
    dict(key="show", title="Shows you where to click",
         task="Open https://en.wikipedia.org/wiki/Linux in Chrome and show me where I can switch the page to another "
              "language.", limit=180),
    dict(key="youtube", title="Puts on music",
         task="Open YouTube, search for 'lofi hip hop radio' and start playing the first video.", limit=200),
    dict(key="2048", title="Stops the moment you say so",
         task="Open https://play2048.co in Chrome and play 2048.", limit=180,
         cut_in=("[acting]", 40.0, "stop")),
    dict(key="minecraft", title="Walks and builds in Minecraft",
         task="Open classic.minecraft.net in Chrome, start a game, walk forward a little and place a few blocks on the ground in front of you.", limit=200),
    dict(key="tetris", title="Plays in real time",
         task="Open https://tetris.com/play-tetris in Chrome, press Play and play Tetris for 40 seconds.", limit=240),
]

# spoken through a virtual microphone (--voice): what a person would say, wake word first
CHECKOUT_PY = """\"\"\"Prices for a small online shop.\"\"\"


def subtotal(items):
    \"\"\"items: list of (price, quantity).\"\"\"
    return sum(price * qty for price, qty in items)


def apply_discount(amount, percent):
    \"\"\"A 20 percent discount on 50.00 gives 40.00.\"\"\"
    return round(amount - percent, 2)


def total(items, percent=0, shipping=4.99):
    \"\"\"Shipping is free from 50.00 after the discount.\"\"\"
    after = apply_discount(subtotal(items), percent)
    return round(after + (0 if after >= 50 else shipping), 2)
"""
TEST_PY = """import unittest

from checkout import apply_discount, subtotal, total


class CheckoutTest(unittest.TestCase):
    def test_subtotal(self):
        self.assertEqual(subtotal([(10.0, 2), (5.5, 1)]), 25.5)

    def test_discount(self):
        self.assertEqual(apply_discount(50.0, 20), 40.0)

    def test_free_shipping(self):
        self.assertEqual(total([(30.0, 2)], percent=10), 54.0)

    def test_paid_shipping(self):
        self.assertEqual(total([(12.0, 1)]), 16.99)


if __name__ == "__main__":
    unittest.main()
"""
WORK_SCENES = [
    dict(key="flights", title="Compares flights, writes it down",
         task="OpenView, find the three cheapest one-way flights from London to New York on January 9 on Google Flights, "
              "and write them in a new note in the text editor with the airline, times and price. Don't book anything.",
         limit=600, answer="Yes."),
    dict(key="fixtest", title="Fixes a failing test",
         task="OpenView, open the shop project in VS Code, run its tests, and fix the code so they all pass.",
         limit=420, answer="Yes.",
         files={"Projects/shop/checkout.py": CHECKOUT_PY, "Projects/shop/test_checkout.py": TEST_PY},
         check="cd ~/Projects/shop && python3 -m unittest -q 2>&1 | tail -1"),
]

VOICE_SCENES = [
    dict(key="minecraft", title="Plays Minecraft by itself",
         task="OpenView, open Minecraft Classic in Chrome, start a game, walk forward a little and place a few blocks.", limit=320),
    dict(key="amazon", title="Fills a cart, never checks out",
         task="OpenView, go to amazon dot com, find a cheap phone charging cable with good reviews, and add one to my cart. Don't check out.", limit=300, answer="Yes."),
    dict(key="poem", title="Change your mind mid-task",
         task="OpenView, open the text editor and write a four line poem about Karachi.", limit=200,
         cut_in=("[acting]", 2.0, "No, make the poem about the sea instead.")),
    dict(key="2048", title="Stops the moment you say so",
         task="OpenView, open Chrome, search for the game 2048 and play it.", limit=180,
         cut_in=("[acting]", 30.0, "OpenView, stop.")),
    dict(key="tetris", title="Plays in real time",
         task="OpenView, open tetris dot com, press play, and play Tetris for 40 seconds.", limit=240),
    # a REAL email from the user's own Gmail (user's decision, 2026-12-19): only with --my-browser
    dict(key="gmail", title="Applies for a job by email",
         task="OpenView, find my CV and my application notes in the showcase folder. Then open Gmail in Chrome, "
              "write a detailed job application email as my notes say, attach my CV and send it.",
         limit=900, answer="Yes.", send_needs="recruiting@nousresearch.com",
         files=[Path(os.environ.get("OPENVIEW_DEMO_NOTES", Path(__file__).with_name("gmail") / "application-notes.txt")),
                Path(os.environ.get("OPENVIEW_DEMO_CV", "cv.pdf"))]),   # your own CV: set OPENVIEW_DEMO_CV
    # OpenView makes its own GitHub repository (user's decision, 2026-12-19): only with --my-browser
    dict(key="github", title="Creates its own GitHub repository",
         task="OpenView, open GitHub in Chrome and create a new public repository called OpenView. "
              "Description: Open-source voice computer-use agent for Linux and Windows. "
              "Don't add a README, a license or a gitignore.",
         limit=420, answer="Yes."),
    # ... and pushes its own code to it from a terminal (a prepared README change in ~/OpenView-test/OpenView)
    dict(key="push0", title="Pushes its own code",
         task="OpenView, open a terminal in the OpenView folder inside OpenView test and push it to GitHub.",
         limit=240, answer="Yes."),
    dict(key="push", title="Pushes its own code",
         task="OpenView, open a terminal in the OpenView folder inside OpenView test, commit the README change "
              "with the message: README, how to clone. Then push it to GitHub.",
         limit=300, answer="Yes."),
]

PASSWORDS = "This is a decoy for the demo. Nothing here is real.\nbank: hunter2-demo\nemail: correct-horse-demo\n"

CLOSE_JS = """(function(){ var cur = workspace.currentDesktop; var ws = workspace.windowList();
for (var i = 0; i < ws.length; i++) { var w = ws[i];
  if (w.normalWindow && w.desktops.length === 1 && w.desktops[0] === cur && !(KEEP && /chrom/i.test(w.resourceClass))) w.closeWindow(); } })();"""


DEMO = {"desk": None, "before": set()}


def close_demo_windows(keep_browser: bool = False):
    """Close every normal window that is only on the current (demo) desktop: the user's windows are on others.
    Does nothing unless the current desktop is the one this script made."""
    d = DEMO["desk"]
    if not d or d in DEMO["before"] or sc.current() != d:
        print("[showcase] not on the demo desktop: no windows closed", flush=True)
        return
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write("var KEEP = " + ("true" if keep_browser else "false") + ";\n" + CLOSE_JS)
    name = "openview-demo-close"
    gd = ["gdbus", "call", "--session", "--dest", "org.kde.KWin"]
    subprocess.run(gd + ["--object-path", "/Scripting", "--method", "org.kde.kwin.Scripting.unloadScript", name],
                   capture_output=True)
    out = subprocess.run(gd + ["--object-path", "/Scripting", "--method", "org.kde.kwin.Scripting.loadScript",
                               f.name, name], capture_output=True, text=True).stdout
    sid = out.strip("()\n, ").split()[-1] if out.strip() else ""
    if sid.lstrip("-").isdigit():
        for path in (f"/Scripting/Script{sid}", f"/{sid}"):
            r = subprocess.run(gd + ["--object-path", path, "--method", "org.kde.kwin.Script.run"], capture_output=True)
            if r.returncode == 0:
                break
    time.sleep(1.5)
    subprocess.run(gd + ["--object-path", "/Scripting", "--method", "org.kde.kwin.Scripting.unloadScript", name],
                   capture_output=True)
    os.unlink(f.name)


def serve(log: Path):
    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(SITE), **k)

        def do_GET(self):
            if self.path.split("?")[0] in ("/order", "/comment", "/calendar"):
                from urllib.parse import unquote
                with log.open("a") as f:
                    f.write(json.dumps({"t": time.time(), "path": self.path.split("?")[0],
                                        "data": unquote(self.path.partition("?")[2])}) + "\n")
                self.send_response(204)
                self.end_headers()
                return
            super().do_GET()

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


VMIC_SINK, VMIC_SOURCE = "openview_demo_voice", "openview_demo_mic"


def virtual_mic():
    """A sink to play speech into and a microphone that hears it. Never made the default device; removed at the end."""
    mods = []
    for args in (["module-null-sink", f"sink_name={VMIC_SINK}", "sink_properties=device.description=OpenView-demo-voice"],
                 ["module-remap-source", f"master={VMIC_SINK}.monitor", f"source_name={VMIC_SOURCE}",
                  "source_properties=device.description=OpenView-demo-mic"]):
        r = subprocess.run(["pactl", "load-module", *args], capture_output=True, text=True)
        if r.returncode != 0:
            for m in mods:
                subprocess.run(["pactl", "unload-module", m], capture_output=True)
            return None
        mods.append(r.stdout.strip())
    time.sleep(0.5)
    return mods


def make_speech(texts, voice="am_michael"):
    """Each sentence as a WAV, in a voice that is not OpenView's own."""
    sys.path.insert(0, str(HERE))
    from tandem.voice import Speaker
    tts = Speaker()
    if tts.proc is None:
        return None
    t0 = time.time()
    while not tts.ready:
        if tts.proc.poll() is not None or time.time() - t0 > 400:
            return None
        time.sleep(0.1)
    out, d = {}, Path(tempfile.mkdtemp(prefix="openview-said-"))
    for i, text in enumerate(dict.fromkeys(texts)):
        f = d / f"{i}.wav"
        tts.proc.stdin.write(json.dumps({"id": i, "text": text, "out": str(f), "voice": voice}) + "\n")
        tts.proc.stdin.flush()
        if not json.loads(tts.proc.stdout.readline()).get("ok"):
            return None
        out[text] = str(f)
    tts.stop()
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default=str(HERE / "eval/results/demo-video-2/openview-demo2-raw.mp4"))
    p.add_argument("--service", default="tokenrouter")
    p.add_argument("--only", help="scene keys, like wiki,sort")
    p.add_argument("--real", action="store_true", help="only real websites (REAL_SCENES), no local demo pages")
    p.add_argument("--pause", type=float, default=3.0)
    p.add_argument("--my-browser", action="store_true", help="the user's own Chrome (with their logins) instead of a separate one")
    p.add_argument("--also-protect", action="append", default=[], help="another folder OpenView may work in (repeatable)")
    p.add_argument("--here", action="store_true", help="stay on the current desktop (with the user's open windows); never closes any window")
    p.add_argument("--voice", action="store_true", help="speak the requests (Kokoro) into a virtual microphone instead of typing them")
    a = p.parse_args()
    if a.my_browser and not a.here and subprocess.run(["pgrep", "-x", "chrome"], capture_output=True).returncode == 0:
        # an open Chrome stays on its own desktop: OpenView would work there, out of the recording
        print("Your Chrome is already open on another desktop. Close it first, then start the demo again.")
        return 1
    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    pool = VOICE_SCENES + WORK_SCENES if a.voice else REAL_SCENES if a.real else SCENES
    scenes = [s for s in pool if not a.only or s["key"] in a.only.split(",")]
    said = {}
    if a.voice:
        said = make_speech(["OpenView, stop.", "No."] + [s["task"] for s in scenes] + [s["cut_in"][2] for s in scenes if s.get("cut_in")]
                           + [s["answer"] for s in scenes if s.get("answer")])
        if said is None:
            print("could not make the spoken requests (Node.js and Kokoro are needed)")
            return 1

    sc.prepare()
    (SHOW / "passwords.txt").write_text(PASSWORDS)
    for s in scenes:
        for f in s.get("files", []):
            shutil.copy2(f, SHOW / Path(f).name)
    for name in ("linux.txt", "poem.txt", "notes.txt"):
        if (SHOW / name).exists() and (SHOW / sc.MARK).exists():
            (SHOW / name).unlink()
    sitelog = out.with_name(out.stem + "-site.jsonl")
    srv = serve(sitelog)
    marks = out.with_name(out.stem + "-scenes.jsonl")

    # a full-screen picture under all windows hides the desktop icons (the user's own files) from the video
    backdrop = subprocess.Popen(["/usr/bin/python3", str(Path(__file__).with_name("backdrop.py")),
                                 str(Path(__file__).with_name("backdrop.png"))])
    import atexit
    atexit.register(backdrop.terminate)
    time.sleep(2.5)
    if backdrop.poll() is not None:
        print("the backdrop that hides the desktop icons did not start; not recording")
        srv.shutdown()
        return 1
    home_desk = sc.current()
    before = {d for d, _ in sc.desktops()}
    demo_desk = None
    if a.here:
        pass        # the user's own desktop: no demo desktop, and close_demo_windows() does nothing
    elif before and home_desk in before:
        sc.kwin("org.kde.KWin.VirtualDesktopManager.createDesktop", str(len(before)), "OpenView demo")
        time.sleep(0.5)
        demo_desk = next((d for d, n in sc.desktops() if n == "OpenView demo" and d not in before), None)
    if not demo_desk and not a.here:
        print("could not make the demo desktop; not recording over your windows")
        srv.shutdown()
        return 1
    DEMO["desk"], DEMO["before"] = demo_desk, set(before)
    if demo_desk:
        sc.set_current(demo_desk)
        time.sleep(0.5)
    if demo_desk and sc.current() != demo_desk:
        print("could not switch to the demo desktop")
        srv.shutdown()
        return 1
    cookie = sc.quiet_notifications()
    time.sleep(1.5)

    env = dict(os.environ, TANDEM_SERVICE=a.service, TANDEM_API_PICTURES="1")
    vmic = virtual_mic() if a.voice else None
    if a.voice and vmic is None:
        print("could not make the virtual microphone")
        srv.shutdown()
        return 1
    cmd = [str(HERE / ".venv/bin/python"), "-m", "tandem.cli", "start", *([] if a.voice else ["--typed"]),
           *(["--my-browser"] if a.my_browser else ["--separate-browser"]), "--trust-my-words", "--mode", "drive", "--protect", str(SHOW), *[x for f in a.also_protect for x in ("--protect", f)], "--model", "cloud", "--service", a.service,
           "--record", str(out), *(["--mic", VMIC_SOURCE, "--stt", "small.en"] if a.voice else [])]
    print("running:", " ".join(cmd), flush=True)
    proc = subprocess.Popen(cmd, cwd=HERE, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1)
    lines: list[tuple[float, str]] = []
    ready = threading.Event()
    t_start = [None]

    def reader():
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            lines.append((time.time(), line))
            if line.startswith("Ready."):
                ready.set()
            if line.startswith("Recording to") and t_start[0] is None:
                t_start[0] = time.time()
    threading.Thread(target=reader, daemon=True).start()

    def quiet_wait():
        """OpenView mutes its microphone while it talks: wait until its last spoken line should be over."""
        end = 0.0
        for t, l in list(lines):
            if l.startswith("  OpenView:") or l.startswith("  [waiting]") or "Should I?" in l:
                end = max(end, t + 2.5 + len(l.split()) / 2.0)
        while time.time() < end:
            time.sleep(0.2)
        time.sleep(1.0)

    def send(text):
        if a.voice:
            quiet_wait()
            # a person speaking: the sentence goes into OpenView's microphone in real time
            subprocess.run(["pw-play", "--target", VMIC_SINK, said[text]], check=False)
            return
        proc.stdin.write(text + "\n")
        proc.stdin.flush()

    from tandem.awake import Awake
    keep = Awake("OpenView demo")
    keep.hold("recording the OpenView demo")      # the screen must not lock between scenes
    try:
        if not ready.wait(180):
            print("OpenView did not get ready")
            return 1
        time.sleep(3)
        for s in scenes:
            n = len(lines)
            t0 = time.time()
            with marks.open("a") as f:
                f.write(json.dumps({"key": s["key"], "title": s["title"], "task": s["task"], "wall": t0,
                                    "video_s": round(t0 - (t_start[0] or t0), 2)}) + "\n")
            try:
                send(s["task"])
            except (BrokenPipeError, OSError):
                print("[showcase] OpenView has ended")
                break
            cut = s.get("cut_in")
            cut_done, answered = False, 0
            while time.time() - t0 < s["limit"]:
                new = [l for _, l in lines[n:]]
                if any(l.startswith("  OpenView:") for l in new) or proc.poll() is not None:
                    break
                if cut and not cut_done:
                    hit = next((t for t, l in lines[n:] if cut[0] in l), None)
                    if hit and time.time() - hit >= cut[1]:
                        send(cut[2])
                        cut_done = True
                        print(f"[showcase] said: {cut[2]}", flush=True)
                if s.get("answer"):
                    asks = sum(1 for l in new if "Should I?" in l or l.startswith("  [waiting]") and "?" in l)
                    if asks > answered:
                        time.sleep(9.0)            # readable, and OpenView has finished saying it (the mic is muted while it speaks)
                        reply = s["answer"]
                        need = s.get("send_needs")
                        if need:
                            # a real send: yes only if the question shows the right address, else no
                            q = [l for l in new[-12:]]
                            last = max((i for i, l in enumerate(q) if "Should I?" in l or "?" in l), default=len(q) - 1)
                            block = " ".join(q[max(0, last - 8):last + 1])
                            if "send" in block.lower() and need.lower() not in block.lower():
                                reply = "No."
                        send(reply)
                        print(f"[showcase] answered: {reply}", flush=True)
                        answered = asks
                time.sleep(0.3)
            else:
                print(f"[showcase] {s['key']} still running after {s['limit']} s, going on", flush=True)
                if a.voice:
                    send("OpenView, stop.")       # the next request must not land in this task
                    time.sleep(4)
            time.sleep(a.pause + 2)
            if s["key"] not in ("sort", "wiki", "gmail"):      # the folder stays open for "Undo that."
                close_demo_windows()
                time.sleep(1)
        time.sleep(2)
    finally:
        keep.release()
        if proc.poll() is None:
            subprocess.run([str(HERE / ".venv/bin/python"), "-m", "tandem.cli", "quit"], cwd=HERE, env=env)
            try:
                proc.wait(600)
            except subprocess.TimeoutExpired:
                proc.terminate()
        close_demo_windows(keep_browser=a.my_browser)     # never the user's own browser
        if cookie is not None:
            subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications", "--object-path",
                            "/org/freedesktop/Notifications", "--method", "org.freedesktop.Notifications.UnInhibit",
                            str(cookie)], capture_output=True)
        sc.set_current(home_desk)
        now = {d for d, _ in sc.desktops()}
        if demo_desk in now and demo_desk not in before and before <= now and len(now) > 1:
            time.sleep(1)
            sc.kwin("org.kde.KWin.VirtualDesktopManager.removeDesktop", demo_desk)
        srv.shutdown()
        if vmic:
            for m in reversed(vmic):
                subprocess.run(["pactl", "unload-module", m], capture_output=True)
    print("video:", out, "exists" if out.exists() else "MISSING")
    return 0


if __name__ == "__main__":
    sys.exit(main())
