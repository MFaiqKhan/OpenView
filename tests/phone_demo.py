"""End to end: OpenView in the private test desktop and a phone played by headless Chrome (phone-sized screen,
touch, a fake microphone that plays a spoken task). The phone page talks to OpenView over HTTPS like a real phone.

Checks: pairing by the link, a spoken task from the phone, the safety question on the phone and its answer,
undo and stop from the phone, a typed task, and that a window hidden from the model is hidden on the phone too.
The model is a scripted one, so the run tests the phone link, not a model.

Run: scripts/contained.sh --see NODE_DIR --see ~/.cache/huggingface -- .venv/bin/python tests/phone_demo.py [shots_dir]
(node and the Kokoro voice make the spoken task; NODE_DIR is the folder of the node install, also on PATH)"""
import base64
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if shots:
    shots.mkdir(parents=True, exist_ok=True)
os.environ["TANDEM_DATA"] = os.path.expanduser("~/.local/share/tandem")
tmp = Path(tempfile.mkdtemp(prefix="phone-demo-"))
os.environ["XDG_CONFIG_HOME"] = str(tmp / "config")          # the pairing key and certificate of this run only
from tandem.voice import Speaker  # noqa: E402

ok = []


def step(t):
    print(f"  [{time.strftime('%H:%M:%S')}] {t}", flush=True)


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


def wait(cond, t):
    t0 = time.time()
    while time.time() - t0 < t:
        if cond():
            return True
        time.sleep(0.1)
    return False


step('making the spoken task')
# ---------- the spoken task, as a file the fake microphone plays ----------
tts = Speaker()
if tts.proc is None:
    sys.exit("this test needs Node.js and Kokoro; behind the wall add --see for node and for the voice models")
t0 = time.time()
while not tts.ready:
    if tts.proc.poll() is not None or time.time() - t0 > 120:
        sys.exit("the voice did not start")
    time.sleep(0.1)
said = tmp / "tidy.wav"
tts.proc.stdin.write(json.dumps({"id": 1, "text": "Tidy up my documents folder please.", "out": str(said), "voice": "af_heart"}) + "\n")
tts.proc.stdin.flush()
assert json.loads(tts.proc.stdout.readline())["ok"]
tts.stop()
# Chrome's fake microphone wants 16-bit PCM; a second of silence first, as a person needs to start talking
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-t", "0.6", "-i", "anullsrc=r=48000:cl=mono", "-i", str(said),
                "-filter_complex", "[1]aresample=48000,aformat=channel_layouts=mono[s];[0][s]concat=n=2:v=0:a=1",
                "-c:a", "pcm_s16le", str(tmp / "mic.wav")], check=True)


# ---------- a scripted model ----------
class Script:
    model = "script"

    def __init__(self):
        self.goals = []

    def warm(self):
        pass

    def plan_checks(self, goal, files=None):
        return [], 0.0

    def decide(self, obs, img=None):
        goal = (s.agent.ledger.text if s.agent is not None else "").lower()      # the session's own task
        if not self.goals or self.goals[-1] != goal:
            self.goals.append(goal)
            self.steps = 0
        self.steps += 1
        if "tidy" in goal:
            if self.steps == 1:
                return {"action": "move_files", "files": ["~/Documents/old report.txt"], "to": "trash",
                        "why": "an old report nobody needs"}, 0.0, ""
            return {"action": "done", "summary": "Put old report.txt in the trash."}, 0.0, ""
        if "count" in goal:
            return {"action": "wait", "seconds": 2}, 0.0, ""
        return {"action": "done", "summary": "Hello from your computer."}, 0.0, ""

    def judge(self, words, action):
        return False, "the user did not name this file", 0.0      # so the gate asks

    def addressed(self, goal, heard):
        return True


# ---------- a tiny DevTools client (no packages) ----------
class Tab:
    def __init__(self, ws_url):
        host, rest = ws_url.split("//", 1)[1].split("/", 1)
        h, p = host.split(":")
        self.s = socket.create_connection((h, int(p)), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f"GET /{rest} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                       f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(4096)
        self.rest = buf.split(b"\r\n\r\n", 1)[1]
        self.n = 0

    def _read(self, k):
        while len(self.rest) < k:
            self.rest += self.s.recv(1 << 20)
        out, self.rest = self.rest[:k], self.rest[k:]
        return out

    def _frame(self):
        b0, b1 = self._read(2)
        k = b1 & 0x7F
        if k == 126:
            k = struct.unpack(">H", self._read(2))[0]
        elif k == 127:
            k = struct.unpack(">Q", self._read(8))[0]
        return b0 & 0x0F, b0 & 0x80, self._read(k)

    def call(self, method, **params):
        self.n += 1
        data = json.dumps({"id": self.n, "method": method, "params": params}).encode()
        mask = os.urandom(4)
        head = bytes([0x81]) + (bytes([0x80 | len(data)]) if len(data) < 126 else bytes([0x80 | 126]) + struct.pack(">H", len(data))
                                 if len(data) < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", len(data)))
        self.s.sendall(head + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(data)))
        while True:
            parts = []
            while True:
                op, fin, payload = self._frame()
                parts.append(payload)
                if fin:
                    break
            m = json.loads(b"".join(parts))
            if m.get("id") == self.n:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m.get("result", {})

    def js(self, expr):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return r.get("result", {}).get("value")

    def shot(self, name):
        if shots:
            (shots / name).write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))


step('making the spoken task done')
sb = Sandbox("ph", 74, kind="wayland").start(fresh=True)
chrome = None
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    import numpy as np
    from tandem import phone as ph
    from tandem.agent import Options
    from tandem.backends import wayland
    from tandem.cli import phone_hidden
    from tandem.overlay import Overlay
    from tandem.session import Session
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    docs = sb.home / "Documents"
    docs.mkdir(exist_ok=True)
    (docs / "old report.txt").write_text("old\n")
    (sb.home / "diary.txt").write_text("My secret diary\n" * 40)
    b = wayland.WaylandDesktop(stop_shortcut=None).start()
    sb.launch("mousepad", str(sb.home / "diary.txt"))
    wait(lambda: any("ousepad" in (w["app"] or "") + (w["title"] or "") for w in b.windows()), 10)
    time.sleep(1.5)
    secret = sorted({w["pid"] for w in b.windows() if "ousepad" in (w["app"] or "") + (w["title"] or "")})
    ov = Overlay()
    ov.ready.wait(5)
    b.add_overlay(ov.p.pid)
    o = Options(blackout_pids=secret)
    brain = Script()
    s = Session(b, brain, str(sb.home), sb.launch, [str(docs), str(sb.home / "Desktop")], o, overlay=ov,
                sandbox=True, confirm_seconds=40)
    p = ph.Phone(s, b, hidden=lambda: phone_hidden(b, s, o), port=0, host="127.0.0.1", log=lambda t: print("  " + t)).start()
    threading.Thread(target=s.run, daemon=True).start()

    step('session and phone link up')
    # the phone
    prof = tmp / "chrome"
    chrome = subprocess.Popen(["google-chrome-stable", "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={prof}",
                               "--ignore-certificate-errors", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                               f"--use-file-for-fake-audio-capture={tmp / 'mic.wav'}%noloop", "--autoplay-policy=no-user-gesture-required",
                               "--no-first-run", "--no-default-browser-check", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              # a phone has nothing to do with the test desktop: none of its buses or displays
                              env={k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "TMPDIR", "LANG")})
    wait(lambda: (prof / "DevToolsActivePort").exists(), 20)
    port = (prof / "DevToolsActivePort").read_text().split()[0]
    import urllib.request
    targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read())
    step('chrome up')
    tab = Tab(next(t for t in targets if t["type"] == "page")["webSocketDebuggerUrl"])
    tab.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    tab.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
    tab.call("Page.enable")
    step('tab connected')
    url = p.url().replace(p.ip, "127.0.0.1")
    tab.call("Page.navigate", url=url)
    label = lambda: tab.js("document.getElementById('label').textContent")  # noqa: E731
    check("the phone pairs by the link and connects", wait(lambda: label() == "Ready", 15), label())
    check("the key left the address bar and is kept on the phone",
          tab.js("location.hash") == "" and tab.js("localStorage.getItem('openview-key')") == p.pair["key"])
    wait(lambda: tab.js("document.getElementById('shot').naturalWidth") > 0, 10)
    time.sleep(1)
    tab.shot("phone-1-ready.png")

    # the window hidden from the model is hidden on the phone's picture too
    frame, _ = b.frame()
    W, H = b.screen_size()
    from PIL import Image
    import io
    pic = np.asarray(Image.open(io.BytesIO(p.screen(int(W)))).convert("RGB")).astype(int)
    boxes = phone_hidden(b, s, o)
    if boxes:
        x, y, w, h = boxes[0]
        k = pic.shape[1] / W
        inside = pic[int((y + h / 2) * k), int((x + w / 2) * k)]
        orig = np.asarray(frame).astype(int)[int((y + h / 2) * frame.shape[0] / H), int((x + w / 2) * frame.shape[1] / W)]
        check("a window hidden from the model is painted over on the phone", inside.max() < 60 and orig.max() > 150,
              f"{inside} (screen there: {orig})")
    else:
        check("a window hidden from the model is painted over on the phone", False, "no hidden window found")

    # a spoken task: hold the button while speaking
    tab.js("document.getElementById('talk').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))")
    time.sleep(3.6)
    tab.js("document.getElementById('talk').dispatchEvent(new PointerEvent('pointerup', {bubbles: true}))")
    check("a spoken task from the phone starts the task", wait(lambda: bool(brain.goals) and "tidy" in brain.goals[-1].lower(), 30),
          brain.goals)
    asked = wait(lambda: tab.js("document.getElementById('sheet').classList.contains('on')"), 30)
    qtext = tab.js("document.getElementById('qtext').textContent") or ""
    check("OpenView's question shows on the phone", asked and "old report" in qtext, repr(qtext))
    time.sleep(0.6)                      # the card slides in
    tab.shot("phone-2-question.png")
    t_ans = time.time()
    tab.js("document.getElementById('yes').click()")
    check("'Do it' on the phone is the answer", wait(lambda: not (docs / "old report.txt").exists(), 20),
          f"{time.time() - t_ans:.1f} s")
    wait(lambda: not s.running() and len(s.history) >= 1, 20)
    time.sleep(1.5)
    log = tab.js("[...document.querySelectorAll('.msg')].map(e => e.className + ': ' + e.textContent).join(' | ')") or ""
    check("the phone shows what was said and done", "you" in log and "trash" in log.lower(), log[:300])
    tab.shot("phone-3-done.png")

    # undo from the phone
    tab.js("document.getElementById('undo').click()")
    check("'Undo' on the phone puts the file back", wait(lambda: (docs / "old report.txt").exists(), 30))
    time.sleep(1)

    # a typed task
    tab.js("{const t = document.getElementById('text'); t.value = 'say hello'; t.dispatchEvent(new Event('input'));"
           "document.getElementById('form').requestSubmit()}")
    check("a typed task from the phone", wait(lambda: "hello from your computer" in (tab.js(
        "[...document.querySelectorAll('.msg.openview')].map(e => e.textContent).join(' ')") or "").lower(), 30))

    # stop from the phone
    tab.js("{const t = document.getElementById('text'); t.value = 'count to a hundred slowly'; t.dispatchEvent(new Event('input'));"
           "document.getElementById('form').requestSubmit()}")
    step(f"long task running: {wait(lambda: s.running(), 15)}")
    check("the Stop button shows while a task runs", wait(lambda: tab.js("!document.getElementById('stop').hidden"), 10))
    tab.shot("phone-4-working.png")
    t_stop = time.time()
    tab.js("document.getElementById('stop').click()")
    stopped = wait(lambda: not s.running(), 15)
    check("'Stop' on the phone ends the task", stopped and s.history[-1]["status"] == "stopped",
          f"{time.time() - t_stop:.2f} s, {s.history[-1]['status'] if s.history else None}")
    check("the phone never got the key or the screen without the key",
          ph.local_client("127.0.0.1") and p.allowed("192.168.1.9", "wrong" * 9) != "")
    s.quit.set()
finally:
    if chrome is not None:
        chrome.terminate()
    try:
        p.close()
    except Exception:
        pass
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
