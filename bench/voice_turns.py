"""When does OpenView notice that a spoken sentence is over, and how often does it cut somebody off?

  .venv/bin/python bench/voice_turns.py [--fixed]     about 6 minutes; --fixed: also with a fixed pause of 0.65 s, to compare

Synthetic voices (Kokoro, six speakers) played in real time into the same listener the app uses. Some sentences get a thinking
pause in the middle. Time is counted from the last sound of the sentence to the moment the words are there."""
import json
import os
import queue
import statistics
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tandem import quick  # noqa: E402
from tandem.voice import SR, Listener, QueueMic, strip_wake  # noqa: E402

VOICES = ["af_heart", "am_michael", "bf_emma", "bm_george", "af_nicole", "am_puck"]
PLAIN = ["OpenView, scroll down.", "OpenView, scroll up.", "OpenView, go back.", "OpenView, close this tab.", "OpenView, open a new tab.", "OpenView, next tab.",
         "OpenView, reload the page.", "OpenView, press enter.", "OpenView, press escape.", "OpenView, click sign in.", "OpenView, zoom in.", "OpenView, go forward."]
STOPS = ["Stop.", "Stop it.", "OpenView, stop.", "Wait.", "Yes, do it.", "No."]
TASKS = ["OpenView, find the cheapest flight to Istanbul in March.", "OpenView, rename the newest file in my downloads to invoice.", "OpenView, make a folder called holidays in my documents.",
         "OpenView, what is the phone number on this page?", "OpenView, reply that I can come on Thursday.", "OpenView, fill in this form with my name and city.",
         "OpenView, show me where I can change the language.", "OpenView, move all pictures from downloads to pictures.", "OpenView, add milk and bread to the shopping list.",
         "OpenView, open the report and correct the spelling mistakes."]
# (first part, thinking pause in seconds, the rest): unfinished words first, then breaks where the sentence could also have ended
PAUSES = [("OpenView, send the report to", 0.8, "my teacher."), ("OpenView, write a note that says", 1.0, "buy bread tomorrow."), ("OpenView, rename this file and", 0.9, "move it to documents."),
          ("OpenView, open the", 0.7, "shopping list."), ("OpenView, search for a hotel in", 1.1, "Lahore."), ("OpenView, copy the pictures from", 0.8, "my downloads folder."),
          ("OpenView, put the meeting on", 0.9, "Friday at ten."), ("OpenView, find the email with", 0.7, "the train ticket."),
          ("OpenView, open the text editor", 0.5, "with my shopping list."), ("OpenView, make a new folder", 0.5, "for the tax papers."), ("OpenView, delete the old photos", 0.55, "in the downloads folder."),
          ("OpenView, look for the invoice", 0.5, "that came last week.")]


def speak(lines: list[tuple[str, str]], to: Path) -> dict:
    to.mkdir(parents=True, exist_ok=True)
    want = {(v, t): to / f"{v}-{abs(hash_of(t))}.wav" for v, t in lines}
    left = [(k, p) for k, p in want.items() if not p.exists() or p.stat().st_size < 1000]
    if left:
        tts = subprocess.Popen(["node", str(ROOT / "node/kokoro_server.mjs")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, cwd=ROOT / "node")
        tts.stdout.readline()
        for n, ((v, t), p) in enumerate(left):
            tts.stdin.write(json.dumps({"id": n, "text": t, "voice": v, "out": str(p.with_suffix(".new.wav")), "speed": 1.0}) + "\n")
            tts.stdin.flush()
            assert json.loads(tts.stdout.readline())["ok"], t
            p.with_suffix(".new.wav").rename(p)      # whole or not at all
        tts.terminate()
    return {k: load(p) for k, p in want.items()}


def hash_of(t: str) -> int:
    import hashlib
    return int(hashlib.sha1(t.encode()).hexdigest()[:12], 16)


def load(p: Path) -> np.ndarray:
    """The sentence without the silence before and after it."""
    w = wave.open(str(p))
    x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    x = np.interp(np.linspace(0, len(x) - 1, int(len(x) * SR / w.getframerate())), np.arange(len(x)), x).astype(np.float32)
    loud = np.flatnonzero(np.convolve(np.abs(x), np.ones(160) / 160, "same") > 0.01)
    return x[loud[0]:loud[-1] + 1]


class Mic(QueueMic):
    """Says when the last sound of a sentence was handed over."""
    def put(self, x):
        self.q.put(x)


def run(name, listener, items):
    out = []
    for kind, said, x in items:
        while not listener.events.empty():
            listener.events.get()
        t0 = time.time()
        listener.mic.put(x)
        end = t0 + len(x) / SR           # within one block of 32 ms
        finals = []
        while time.time() < end + 3.0:
            try:
                ev = listener.events.get(timeout=0.05)
            except queue.Empty:
                if finals and time.time() > end + 0.3 and finals[-1][0] > end and time.time() > finals[-1][0] + 0.4:
                    break
                continue
            if ev.kind == "final":
                finals.append((time.time(), ev.text))
        out.append({"kind": kind, "said": said, "heard": [t for _, t in finals], "late_ms": round((finals[-1][0] - end) * 1000) if finals else None, "cut": len(finals) > 1})
    print(f"\n{name}")
    for kind in dict.fromkeys(r["kind"] for r in out):
        rs = [r for r in out if r["kind"] == kind]
        ms = sorted(r["late_ms"] for r in rs if r["late_ms"] is not None)
        good = sum(quick.parse(strip_wake(r["heard"][-1])[1]) == quick.parse(strip_wake(r["said"])[1]) for r in rs if r["heard"]) if kind == "plain command" else None
        print(f"  {kind:26} n={len(rs):3}  words ready after p50 {statistics.median(ms):5.0f} ms, p95 {ms[int(.95 * (len(ms) - 1))]:5.0f} ms   cut in two: {sum(r['cut'] for r in rs)}"
              + (f"   understood as meant: {good}" if good is not None else ""), flush=True)
    return out


def main():
    cache = Path.home() / ".cache/tandem-bench/voice"
    pick = lambda group, n: [(VOICES[(i + k) % len(VOICES)], t) for k in range(n) for i, t in enumerate(group)]   # noqa: E731
    lines = pick(PLAIN, 3) + pick(STOPS, 3) + pick(TASKS, 2) + [(VOICES[(i + k) % len(VOICES)], t) for k in range(2) for i, (a, _, b) in enumerate(PAUSES) for t in (a, b)]
    wavs = speak(lines, cache)
    items = [("plain command", t, wavs[v, t]) for v, t in pick(PLAIN, 3)] + [("stop / yes / no", t, wavs[v, t]) for v, t in pick(STOPS, 3)] + \
            [("whole task", t, wavs[v, t]) for v, t in pick(TASKS, 2)]
    for k in range(2):
        for i, (a, gap, b) in enumerate(PAUSES):
            v = VOICES[(i + k) % len(VOICES)]
            items.append(("pause inside, unfinished" if i < 8 else "pause inside, could be over", f"{a} [{gap} s] {b}", np.concatenate([wavs[v, a], np.zeros(int(gap * SR), np.float32), wavs[v, b]])))
    res = {}
    from tandem.speech import shared
    stt = shared("quick")
    for name, pause in [("fixed pause of 0.65 s", 0.65)] * ("--fixed" in sys.argv) + [("pause that depends on the words", None)]:
        li = Listener(Mic(), stt=stt, end_silence=pause)
        li._transcribe(np.zeros(SR, np.float32))
        li.start()
        time.sleep(0.5)
        res[name] = run(name, li, items)
        li.mic.stop()
    out = ROOT / "eval/results/bench-voice-turns.json"
    out.write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
