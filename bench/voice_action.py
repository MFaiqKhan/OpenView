"""From the last sound of a spoken command to the moment it happens on the screen.

  .venv/bin/python bench/voice_action.py --prepare         makes the spoken sentences (Kokoro, needs Node.js)
  scripts/contained.sh --see ~/.cache/tandem-bench/voice --see ~/.cache/huggingface -- dbus-run-session -- .venv/bin/python bench/voice_action.py
  ... --model 2         also tasks that need the model (TANDEM_MODEL), each twice: to the first action only

The page itself writes down when the click, key or scroll arrived. Everything the app does is in the time: hearing that the sentence
is over, speech to text, understanding, the safety gate, the step."""
import http.server
import json
import os
import statistics
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bench"))
from voice_turns import VOICES, speak  # noqa: E402
from tandem.sandbox import Sandbox  # noqa: E402
from tandem.voice import SR  # noqa: E402

CACHE = Path.home() / ".cache/tandem-bench/voice"
PLAIN = [("Tandem, scroll down.", "scroll down"), ("Tandem, scroll up.", "scroll up"), ("Tandem, click sign in.", "click"), ("Tandem, press escape.", "key Escape"),
         ("Tandem, press enter.", "key Enter"), ("Tandem, reload the page.", "load"), ("Tandem, zoom in.", "zoom")]
TASKS = ["Tandem, open the text editor and write the word hello.", "Tandem, make a folder called holidays in my documents.", "Tandem, tell me what this page is about.",
         "Tandem, write my name Sam into the name field.", "Tandem, show me where I can sign in."]
PAGE = b"""<title>Garden club</title><body style="margin:20px;font:16px sans-serif"><h1>Garden club</h1><p>We meet every Friday at six and swap seeds.</p>
<button id=b>Sign in</button> <label>Name <input id=i></label><div style="height:9000px">tall</div><script>
const t = () => performance.timeOrigin + performance.now();
const say = (k, at) => fetch('/e', {method: 'POST', body: JSON.stringify({k, at}), keepalive: true});
document.getElementById('b').addEventListener('click', e => say('click', performance.timeOrigin + e.timeStamp));
addEventListener('keydown', e => say('key ' + e.key, performance.timeOrigin + e.timeStamp));
let y = 0; addEventListener('scroll', () => { if (Math.abs(scrollY - y) > 2) say('scroll ' + (scrollY > y ? 'down' : 'up'), t()); y = scrollY; });
let r = devicePixelRatio; addEventListener('resize', () => { if (devicePixelRatio != r) say('zoom', t()); r = devicePixelRatio; });
say('load', performance.timeOrigin);
</script></body>"""
events = []


class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def answer(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self): self.answer(PAGE if self.path == "/" else b"")
    def do_POST(self):
        events.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.answer(b"")
    def log_message(self, *a): pass


def main() -> int:
    wavs = speak([(v, t) for v in VOICES for t, _ in PLAIN] + [(v, t) for v in VOICES[:2] for t in TASKS], CACHE)
    if "--prepare" in sys.argv:
        return 0
    rounds = int(sys.argv[sys.argv.index("--model") + 1]) if "--model" in sys.argv else 0
    sb = Sandbox("voiceact", 83, kind="wayland").start(fresh=True)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    rows = []
    try:
        os.environ.update(sb.a11y_env())
        os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
        from tandem.agent import Options
        from tandem.backends import wayland
        from tandem.brain import Brain
        from tandem.cli import use_api_model
        from tandem.cloud import make_brain
        from tandem.overlay import Overlay
        from tandem.session import Session
        from tandem.voice import Listener, QueueMic
        wayland.STATE_DIR = sb.dir / "state"
        wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
        b = wayland.WaylandDesktop().start()
        ov = Overlay()
        b.own_pids.add(ov.p.pid)
        ov.ready.wait(5)
        sb.launch("chrome", f"http://127.0.0.1:{srv.server_address[1]}/", "--window-size=1000,700")
        t0 = time.time()
        while time.time() - t0 < 40 and not any(e.name == "Sign in" for e in b.snapshot()):
            time.sleep(0.3)
        time.sleep(2)
        mic = QueueMic()
        li = Listener(mic)
        li.start()
        if rounds:
            use_api_model(os.environ.get("TANDEM_API_MODEL"))
            brain = make_brain()
        else:
            brain = Brain("none")
        s = Session(b, brain, str(sb.home), sb.launch, [str(sb.home / "Documents")], Options(), listener=li, overlay=ov, sandbox=True, confirm_seconds=15)
        threading.Thread(target=s.run, daemon=True).start()

        def say(x):
            t = time.time()
            mic.q.put(x)
            return t + len(x) / SR          # within one block of 32 ms

        for k, v in enumerate(VOICES):
            for text, kind in PLAIN:
                end = say(wavs[v, text])
                hit = None
                while hit is None and time.time() < end + 8:
                    time.sleep(0.01)
                    hit = next((e for e in events if e["k"] == kind and e["at"] / 1000 > end - 0.05), None)
                rows.append({"kind": "plain command", "said": text, "voice": v, "ms": round(hit["at"] - end * 1000) if hit else None})
                print(rows[-1], flush=True)
                t0 = time.time()
                while s.running() and time.time() - t0 < 10:
                    time.sleep(0.05)
                time.sleep(1.0)
                if kind == "zoom":
                    b.key("ctrl+0")
                    time.sleep(0.5)
        for k in range(rounds):
            for text in TASKS:
                n, done = len(s.latencies), len(s.history)
                say(wavs[VOICES[k % 2], text])
                t0 = time.time()
                while len(s.latencies) == n and len(s.history) == done and time.time() - t0 < 90:
                    time.sleep(0.05)
                rows.append({"kind": "task for the model", "said": text, "ms": round(1000 * s.latencies[-1]["speech_end_to_first_action_s"]) if len(s.latencies) > n else None})
                print(rows[-1], flush=True)
                t0 = time.time()
                while len(s.history) == done and time.time() - t0 < 120:
                    time.sleep(0.1)
                b.focus_window("Garden club")
                time.sleep(1)
        s.quit.set()
        time.sleep(1)
        b.stop()
    finally:
        sb.stop()
    for kind in dict.fromkeys(r["kind"] for r in rows):
        ms = sorted(r["ms"] for r in rows if r["kind"] == kind and r["ms"] is not None)
        of = sum(r["kind"] == kind for r in rows)
        if ms:
            print(f"{kind:22} {len(ms)} of {of} happened   p50 {statistics.median(ms):.0f} ms   p95 {ms[round(.95 * (len(ms) - 1))]} ms   max {ms[-1]} ms")
    if (out := os.environ.get("TANDEM_BENCH_OUT")):
        (Path(out) / "voice_action.json").write_text(json.dumps(rows, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
