"""Is OpenView heard while a TV or a video talks without a pause?

  .venv/bin/python bench/voice_tv.py [seed] [quick|exact] [how much quieter the news are, in dB: 0,6,12]     about 4 minutes

Two synthetic newsreaders (Kokoro) speak without any pause. After 9 seconds somebody else says "OpenView, ..." into the same
microphone; the news go on. The news are as loud as that person, or quieter. The listener is the app's own, with the real speech
model; time runs as fast as the sound arrives, and what the computer needs to read it is added as measured.
A real room has echoes and a real TV has music; neither is in here."""
import json
import random
import statistics
import sys
import time
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "bench")]
from voice_turns import speak  # noqa: E402

from tandem import quick, voice  # noqa: E402
from tandem.voice import CHUNK, SR, Listener, Mic, strip_wake  # noqa: E402

NEWS = ["The government has presented its new plan for the railways this morning, and the first reactions from the regions are mixed.",
        "Several mayors said that the promised money comes too late, while the unions welcomed the higher wages for train drivers.",
        "In the north of the country heavy rain has flooded a number of roads, and the fire service was called more than two hundred times.",
        "The river is expected to reach its highest level tomorrow evening, after that the water should slowly go down again.",
        "Researchers have found a new species of beetle in the mountains, and they believe that it lives only above two thousand metres.",
        "The national team won its third game in a row, although the best player had to leave the field after only twenty minutes.",
        "On the stock market prices went up a little, mostly because of good results from the large car makers and two banks.",
        "And now the weather, which stays cool and windy in most places, with a little sun in the south towards the weekend."]
READERS = ["bm_george", "af_bella"]
SAID = ["OpenView, stop.", "OpenView, scroll down.", "OpenView, pause.", "OpenView, go back.", "OpenView, open the mail and read the newest one.",
        "OpenView, make a folder called holidays in my documents.", "OpenView, what is the phone number on this page?", "OpenView, open the calculator.",
        # a listener that acts as soon as the beginning makes sense would say yes, paste, or open the text editor and leave the rest away
        "OpenView, yes, but only two tickets.", "OpenView, don't delete the old ones.", "OpenView, no, the other one.", "OpenView, paste the address into the form.",
        "OpenView, wait until the download is finished.", "OpenView, open the text editor and write a poem about the sea.", "OpenView, stop the music.", "OpenView, yes."]
PEOPLE = ["af_heart", "am_michael", "bf_emma", "am_puck"]


class Given(Mic):
    def __init__(self, x):
        super().__init__()
        self.x = x

    def chunks(self):
        for i in range(0, len(self.x) - CHUNK, CHUNK):
            yield self.x[i:i + CHUNK]


def listen(x, stt):
    clock = types.SimpleNamespace(t=0.0, busy=0.0)

    def unbroken(chunks):
        for i, c in enumerate(chunks, 1):
            at = i * CHUNK / SR
            clock.t = max(clock.t, at)          # the listener may be behind; it never waits for sound that is there already
            yield at + 1e-9, c

    def read(audio):
        t = time.perf_counter()
        text, _ = really(audio)
        took = time.perf_counter() - t
        clock.t, clock.busy = clock.t + took, clock.busy + took
        return text, took
    real, voice.time = voice.time, types.SimpleNamespace(time=lambda: clock.t, sleep=lambda s: None)
    try:
        li = Listener(Given(x), stt=stt)
        li.noisy = lambda: True         # the app knows of a TV after its first sentences
        really = li._transcribe
        li._unbroken, li._transcribe = unbroken, read
        li.muted_from = li.muted_until = -1.0
        out = []
        put = li.events.put
        li.events.put = lambda ev: out.append((clock.t, ev)) or put(ev)
        li._listen()
    finally:
        voice.time = real
    return out, clock


def main():
    rng = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
    cache = Path.home() / ".cache/tandem-bench/voice"
    news = speak([(v, t) for v in READERS for t in NEWS], cache)
    said = speak([(v, t) for v in PEOPLE for t in SAID], cache)
    from tandem.speech import shared
    stt = shared(sys.argv[2] if len(sys.argv) > 2 else "quick")
    rows = []
    level = lambda x: np.sqrt(np.mean(x ** 2))      # noqa: E731
    levels = [int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else "0,6,12").split(",")]
    for down in levels:
        for k, words in enumerate(SAID):
            order = NEWS[:]
            rng.shuffle(order)
            tv = np.concatenate([news[READERS[i % 2], t] for i, t in enumerate(order)])      # no gap between two sentences
            v = said[PEOPLE[k % len(PEOPLE)], words]
            tv = tv * (level(v) / level(tv)) * 10 ** (-down / 20)
            at, n = int(9 * SR), int(25 * SR)
            x = tv[:n].copy()
            x[at:at + len(v)] += v
            x = np.concatenate([x, np.zeros(2 * SR, np.float32)]) * min(1.0, 0.9 / max(1e-6, np.abs(x).max()))
            out, clock = listen(x.astype(np.float32), stt)
            end = 9 + (np.flatnonzero(np.abs(v) > 0.02 * np.abs(v).max())[-1] + 1) / SR         # where the voice ends, not its file
            f = [(t, ev.text) for t, ev in out if ev.kind == "final" and strip_wake(ev.text)[0]]
            rest = strip_wake(f[0][1])[1] if f else ""
            want = strip_wake(words)[1]
            a, b = quick.parse(want) or want, quick.parse(rest) or rest
            norm = lambda s: " ".join(s.lower().replace(",", "").replace(".", "").replace("?", "").split()) if isinstance(s, str) else s      # noqa: E731
            rows.append({"news_quieter_db": down, "said": words, "heard": [t for _, t in f], "late_s": round(f[0][0] - end, 2) if f else None, "right": norm(a) == norm(b),
                         "begins_right": bool(f) and str(norm(rest)).startswith(str(norm(want))), "busy": round(clock.busy / (len(x) / SR), 2)})
            print(json.dumps(rows[-1]), flush=True)
    print()
    for down in levels:
        rs = [r for r in rows if r["news_quieter_db"] == down]
        late = [r["late_s"] for r in rs if r["late_s"] is not None]
        print(f"news {down:2} dB quieter: called {len(late)} of {len(rs)}, words exactly right {sum(r['right'] for r in rs)}, right with news behind them "
              f"{sum(r['begins_right'] and not r['right'] for r in rs)}, median {statistics.median(late) if late else 0:.1f} s after the last word, "
              f"computer busy reading {statistics.mean(r['busy'] for r in rs):.0%} of the time")


if __name__ == "__main__":
    main()
