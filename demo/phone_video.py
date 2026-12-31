"""Records the phone-link demo: OpenView in the private test desktop with a real model, and a phone played by
headless Chrome (390x844, touch, a fake microphone that plays a spoken request). Both screens are saved as frames
with their times, plus a list of what happened when; demo/phone_video_cut.py makes the video from them.

The phone is simulated (Chrome at phone size). The test desktop has no lock screen, so the lock is simulated too:
the phone's buttons and the PIN check are the real ones, only lock()/unlock() are stand-ins. Unlocking a real KDE
lock screen from the phone was tested separately (see AGENTS.md / docs/KNOWN_ISSUES.md).

Run: scripts/contained.sh --config ~/.config --see NODE_DIR --see ~/.cache/huggingface -- \
       .venv/bin/python demo/phone_video.py OUT_DIR       (TANDEM_SERVICE=freepi TANDEM_ONLY_SERVICE=1)
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from tandem.sandbox import Sandbox  # noqa: E402

out = Path(sys.argv[1]).resolve()
(out / "desk").mkdir(parents=True, exist_ok=True)
(out / "phone").mkdir(parents=True, exist_ok=True)
os.environ["TANDEM_DATA"] = os.path.expanduser("~/.local/share/tandem")
tmp = Path(tempfile.mkdtemp(prefix="phone-video-"))
from tandem import cloud as _cloud  # noqa: E402,F401  reads the saved services from the real config first
os.environ["XDG_CONFIG_HOME"] = str(tmp / "config")      # the pairing key, certificate and PIN of this run only
T0 = time.time()
events = []


def mark(kind, text=""):
    events.append({"t": round(time.time() - T0, 2), "kind": kind, "text": text})
    print(f"  [{time.time() - T0:6.1f}] {kind}: {text}", flush=True)


def wait(cond, t, every=0.2):
    t0 = time.time()
    while time.time() - t0 < t:
        try:
            if cond():
                return True
        except Exception:
            pass
        time.sleep(every)
    return False


# ---------- the spoken request ----------
from tandem.voice import Speaker  # noqa: E402
SAID = "OpenView, open the text editor and write a shopping list: milk, eggs and bread."
tts = Speaker()
t0 = time.time()
while not tts.ready:
    if tts.proc is None or tts.proc.poll() is not None or time.time() - t0 > 120:
        sys.exit("the voice did not start (needs node and the Kokoro models behind the wall)")
    time.sleep(0.1)
said = out / "said.wav"
tts.proc.stdin.write(json.dumps({"id": 1, "text": SAID, "out": str(said), "voice": "am_michael"}) + "\n")
tts.proc.stdin.flush()
assert json.loads(tts.proc.stdout.readline())["ok"]
tts.stop()
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-t", "0.6", "-i", "anullsrc=r=48000:cl=mono", "-i", str(said),
                "-filter_complex", "[1]aresample=48000,aformat=channel_layouts=mono[s];[0][s]concat=n=2:v=0:a=1",
                "-c:a", "pcm_s16le", str(tmp / "mic.wav")], check=True)
speech_len = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(tmp / "mic.wav")],
                                  capture_output=True, text=True).stdout)

from phone_demo_tab import Tab  # noqa: E402  the small DevTools client of tests/phone_demo.py

sb = Sandbox("pv", 75, kind="wayland").start(fresh=True)
chrome = None
stop_rec = threading.Event()
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")   # this process only: the screen share needs it
    from tandem import phone as ph
    from tandem import unlock as U
    ph.socket.gethostname = lambda: "my-pc"        # the phone shows the computer's name: not this one's in a public video
    ph.PAIR, ph.CERT, ph.KEY = tmp / "phone.json", tmp / "cert.pem", tmp / "key.pem"
    from tandem.agent import Options
    from tandem.backends import wayland
    from tandem.cli import phone_hidden
    from tandem.cloud import make_brain
    from tandem.overlay import Overlay
    from tandem.session import Session
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    docs = sb.home / "Documents"
    docs.mkdir(exist_ok=True)
    (docs / "old report.txt").write_text("Q3 draft, replaced by the final version.\n")
    (sb.home / "diary.txt").write_text("Dear diary,\n" + "Today was private.\n" * 30)
    b = wayland.WaylandDesktop(stop_shortcut=None).start()
    sb.launch("mousepad", str(sb.home / "diary.txt"))
    wait(lambda: any("diary" in (w["title"] or "") for w in b.windows()), 15)
    time.sleep(1.5)
    secret = sorted({w["pid"] for w in b.windows() if "diary" in (w["title"] or "")})
    ov = Overlay()
    ov.ready.wait(5)
    b.add_overlay(ov.p.pid)
    o = Options(blackout_titles=["diary"])
    brain = make_brain(os.environ.get("TANDEM_MODEL", "deepseek"))
    s = Session(b, brain, str(sb.home), sb.launch, [str(docs), str(sb.home / "Desktop")], o, overlay=ov,
                sandbox=True, confirm_seconds=60)

    # the lock: real PIN check, stand-in lock screen (the test desktop has none)
    U.FILE = tmp / "phone-unlock.json"
    U.set_pin("402917")
    fake = {"locked": False}
    lock = types.SimpleNamespace(
        WINDOWS=False, enabled=U.enabled, off_reason=U.off_reason, check_pin=U.check_pin,
        locked=lambda: fake["locked"],
        lock=lambda: (fake.__setitem__("locked", True), mark("locked"), (True, ""))[2],
        unlock=lambda: (fake.__setitem__("locked", False), mark("unlocked"), (True, ""))[2])
    p = ph.Phone(s, b, hidden=lambda: phone_hidden(b, s, o), port=0, host="127.0.0.1", screen_lock=lock,
                 log=lambda t: mark("phone-log", t)).start()
    threading.Thread(target=s.run, daemon=True).start()

    # desktop frames, as the phone shows them (hidden windows painted over)
    def desk():
        n = 0
        while not stop_rec.is_set():
            t = time.time() - T0
            try:
                data = p.screen(1280)
                if data:
                    (out / "desk" / f"{n:05d}_{t:.2f}.jpg").write_bytes(data)
                    n += 1
            except Exception:
                pass
            time.sleep(0.12)
    threading.Thread(target=desk, daemon=True).start()

    prof = tmp / "chrome"
    chrome = subprocess.Popen(["google-chrome-stable", "--headless=new", "--disable-extensions", "--remote-debugging-port=0", f"--user-data-dir={prof}",
                               "--ignore-certificate-errors", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                               f"--use-file-for-fake-audio-capture={tmp / 'mic.wav'}%noloop", "--autoplay-policy=no-user-gesture-required",
                               "--no-first-run", "--no-default-browser-check", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              env={k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "TMPDIR", "LANG")})
    wait(lambda: (prof / "DevToolsActivePort").exists(), 20)
    port = (prof / "DevToolsActivePort").read_text().split()[0]
    import urllib.request
    target = next(t for t in json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read()) if t["type"] == "page")
    tab = Tab(target["webSocketDebuggerUrl"])
    tab.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    tab.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
    tab.call("Page.enable")
    cam = Tab(target["webSocketDebuggerUrl"])                 # a second connection only for pictures

    def phone_frames():
        n = 0
        while not stop_rec.is_set():
            t = time.time() - T0
            try:
                data = cam.call("Page.captureScreenshot", format="jpeg", quality=85)["data"]
                (out / "phone" / f"{n:05d}_{t:.2f}.jpg").write_bytes(base64.b64decode(data))
                n += 1
            except Exception:
                time.sleep(0.2)
            time.sleep(0.08)

    tab.call("Page.navigate", url=p.url().replace(p.ip, "127.0.0.1"))
    js = tab.js
    label = lambda: js("document.getElementById('label').textContent")  # noqa: E731
    wait(lambda: label() == "Ready", 20)
    threading.Thread(target=phone_frames, daemon=True).start()
    mark("scene", "Paired. The phone talks to OpenView over your Wi-Fi, nothing goes through the internet.")
    time.sleep(4)

    def task_done(n, t):
        return wait(lambda: len(s.history) >= n and not s.running(), t, 0.5)

    def typed(text):
        js("{const t = document.getElementById('text'); t.value = %s; t.dispatchEvent(new Event('input'));}" % json.dumps(text))
        time.sleep(1.2)
        js("document.getElementById('form').requestSubmit()")
        mark("typed", text)

    # 1. a spoken task
    mark("scene", "Hold the button and talk")
    js("document.getElementById('talk').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))")
    mark("speech-start", SAID)
    time.sleep(speech_len + 0.6)
    js("document.getElementById('talk').dispatchEvent(new PointerEvent('pointerup', {bubbles: true}))")
    mark("speech-end")
    print("  task 1:", task_done(1, 300), s.history[-1] if s.history else None, flush=True)
    mark("task-end", json.dumps(s.history[-1] if s.history else {})[:300])
    time.sleep(3)

    # 2. a question on the phone
    mark("scene", "Deleting for good? OpenView asks first. Answer on the phone.")
    typed("Delete old report.txt in my Documents folder permanently, not to the trash.")
    asked = wait(lambda: js("document.getElementById('sheet').classList.contains('on')"), 240, 0.3)
    mark("question", js("document.getElementById('qtext').textContent") or "")
    time.sleep(3.5)
    if asked:
        js("document.getElementById('yes').click()")
        mark("answered", "Do it")
    task_done(2, 200)
    mark("task-end", json.dumps(s.history[-1] if s.history else {})[:300])
    time.sleep(3)

    # 3. undo
    mark("scene", "Changed your mind? Undo.")
    js("document.getElementById('undo').click()")
    print("  undo:", wait(lambda: (docs / "old report.txt").exists(), 120), flush=True)
    task_done(3, 120)
    mark("task-end", json.dumps(s.history[-1] if s.history else {})[:300])
    time.sleep(3)

    # 4. lock and unlock with the PIN (stand-in lock screen)
    mark("scene", "Lock your PC from the phone, and unlock it with your PIN")
    js("document.getElementById('pcbtn').click()")
    time.sleep(2.5)
    js("document.getElementById('lockpc').click()")
    wait(lambda: js("document.getElementById('pcnow').textContent") == "Locked", 10)
    time.sleep(3)
    for i, d in enumerate("402917"):
        js("document.getElementById('pin').value = %s" % json.dumps("402917"[:i + 1]))
        time.sleep(0.35)
    time.sleep(0.8)
    js("document.getElementById('pinform').requestSubmit()")
    wait(lambda: not fake["locked"], 10)
    time.sleep(3.5)

    # 5. stop
    mark("scene", "Stop it any time")
    typed("Open the text editor and write a long poem about the sea, at least twenty lines.")
    wait(lambda: s.running(), 30)
    wait(lambda: js("!document.getElementById('stop').hidden"), 30)
    time.sleep(9)
    js("document.getElementById('stop').click()")
    mark("stopped")
    task_done(4, 60)
    mark("task-end", json.dumps(s.history[-1] if s.history else {})[:300])
    time.sleep(3)
    mark("end")
    stop_rec.set()
    time.sleep(0.5)
    s.quit.set()
    (out / "shopping.txt").write_text((docs / "shopping.txt").read_text() if (docs / "shopping.txt").exists() else "(missing)")
    (out / "history.json").write_text(json.dumps(s.history, indent=1, default=str))
finally:
    stop_rec.set()
    (out / "events.json").write_text(json.dumps(events, indent=1))
    if chrome is not None:
        chrome.terminate()
    try:
        p.close()
    except Exception:
        pass
    sb.stop()
