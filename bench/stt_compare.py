"""Listening accuracy on spoken commands: the "quick" and the "exact" speech model, and with --whisper also the ones OpenView
used until 22 December 2026 (Whisper base.en and small.en; needs the package faster-whisper).

Kokoro speaks 36 commands in 6 voices; half get background noise (about 10 dB below the voice).
Word error rate after lower-casing and dropping punctuation, and seconds per command on the CPU.
Synthetic speech is cleaner than a real microphone, so both numbers are best cases; the comparison is what counts.

    nice -n 19 .venv/bin/python bench/stt_compare.py [out.json] [--whisper]
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import wave

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tandem.voice import ROOT, transcribe  # noqa: E402

LINES = [
    "OpenView, open the text editor and write a shopping list with milk, eggs and bread.",
    "OpenView, rename the April invoice to invoice April paid.",
    "Hey OpenView, move all the pictures from my downloads folder to the pictures folder.",
    "OpenView, book the small meeting room for Thursday at three.",
    "OpenView, send the report to Priya and copy Marcus.",
    "OpenView, find the cheapest flight to Lisbon next Friday.",
    "Stop.",
    "OpenView, undo that.",
    "No, the other one.",
    "OpenView, write goodbye instead of hello.",
    "OpenView, open Chrome and scroll my Twitter feed.",
    "OpenView, delete the file old report dot txt in my documents.",
    "OpenView, set the font size to fourteen and make the title bold.",
    "OpenView, unsubscribe me from the newsletter but keep my account.",
    "Yes, do it.",
    "OpenView, put the receipts from March into a folder called taxes.",
    "OpenView, reply to Fatima that I will be ten minutes late.",
    "OpenView, turn on dark mode in the settings.",
    "OpenView, add a column called total and sum the prices.",
    "OpenView, close all the windows except the browser.",
    "Continue.",
    "OpenView, download the PDF and save it on the desktop.",
    "OpenView, what is the weather in Karachi tomorrow?",
    "OpenView, fill in the form with my name and leave the phone number empty.",
    "OpenView, play the next video.",
    "OpenView, copy the address from the email into the notes.",
    "OpenView, change the screen brightness to fifty percent.",
    "OpenView, zip the project folder and name it backup.",
    "OpenView, order two more tins of the green paint.",
    "OpenView, cancel that.",
    "OpenView, search for wireless headphones under fifty dollars.",
    "OpenView, make a new slide with the title quarterly results.",
    "OpenView, mute the notifications for one hour.",
    "OpenView, open the second link on the page.",
    "OpenView, translate this paragraph into French.",
    "OpenView, empty the downloads folder but keep the installers.",
]
VOICES = ["af_heart", "am_michael", "bf_emma", "am_adam", "af_bella", "bm_george"]


NUMS = {"three": "3", "ten": "10", "fourteen": "14", "fifty": "50", "two": "2", "one": "1"}


def words(t: str) -> list[str]:
    """Lower case, no punctuation; "fifty percent" and "50%" count as the same."""
    t = t.lower().replace("open view", "openview").replace("open-view", "openview")
    t = re.sub(r"\$(\d+)", r"\1 dollars", t).replace("%", " percent")
    t = " ".join(NUMS.get(w, w) for w in t.split())
    return re.sub(r"[^a-z0-9' ]+", " ", t).split()


def wer(ref: list[str], hyp: list[str]) -> int:
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
    return d[len(hyp)]


def read16k(path: str) -> np.ndarray:
    with wave.open(path) as w:
        sr, x = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    if sr != 16000:
        x = np.interp(np.arange(0, len(x), sr / 16000), np.arange(len(x)), x).astype(np.float32)
    return x


def rescore(path: str):
    """Score saved transcripts again with the current word rules (no model run)."""
    d = json.load(open(path))
    for name, r in d.items():
        for row in r["rows"]:
            row["errors"], row["words"] = wer(words(row["said"]), words(row["heard"])), len(words(row["said"]))
        n = sum(x["words"] for x in r["rows"])
        r["wer"] = round(sum(x["errors"] for x in r["rows"]) / n, 4)
        r["exact_commands"] = sum(x["errors"] == 0 for x in r["rows"])
        for k, sel in (("wer_clean", False), ("wer_noisy", True)):
            rs = [x for x in r["rows"] if x["noisy"] == sel]
            r[k] = round(sum(x["errors"] for x in rs) / sum(x["words"] for x in rs), 4)
        print(f"{name}: WER {r['wer']:.3f} (clean {r['wer_clean']:.3f}, noisy {r['wer_noisy']:.3f}), exact {r['exact_commands']}/{r['n']}, median {r['median_s']} s")
    json.dump(d, open(path, "w"), indent=1)


class Whisper:
    """As OpenView used it, without the hint that made it write the name."""
    def __init__(self, name):
        from faster_whisper import WhisperModel
        self.m = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=4)

    def hear(self, x):
        from tandem.speech import Heard
        return Heard(" ".join(s.text.strip() for s in self.m.transcribe(x, language="en", beam_size=1, condition_on_previous_text=False)[0]))


def main():
    if sys.argv[1:2] == ["--rescore"]:
        return rescore(sys.argv[2])
    names = ["quick", "exact"] + (["base.en", "small.en"] if "--whisper" in sys.argv else [])
    out = next((a for a in sys.argv[1:] if not a.startswith("--")), "eval/results/stt-compare.json")
    tmp = tempfile.mkdtemp(prefix="stt-")
    node = subprocess.Popen(["node", str(ROOT / "node/kokoro_server.mjs")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, cwd=ROOT / "node")
    assert json.loads(node.stdout.readline()).get("ready")
    rng = np.random.default_rng(7)
    clips = []
    for i, line in enumerate(LINES):
        f = os.path.join(tmp, f"{i}.wav")
        node.stdin.write(json.dumps({"id": i, "text": line, "out": f, "voice": VOICES[i % len(VOICES)], "speed": 1.0 + 0.1 * (i % 3)}) + "\n")
        node.stdin.flush()
        assert json.loads(node.stdout.readline())["ok"]
        x = read16k(f)
        noisy = i % 2 == 1
        if noisy:
            x = x + rng.normal(0, 1, len(x)).astype(np.float32) * float(np.sqrt(np.mean(x ** 2))) * 0.32   # about 10 dB below the voice
        clips.append((line, noisy, np.concatenate([np.zeros(4000, np.float32), x, np.zeros(4000, np.float32)])))
    node.terminate()
    from tandem.speech import shared
    res = {}
    for name in names:
        m = Whisper(name) if name.endswith(".en") else shared(name)
        transcribe(m, clips[0][2])                       # warm up
        errs = n = 0
        per, rows = [], []
        for line, noisy, x in clips:
            t = time.time()
            text, _ = transcribe(m, x)
            dt = time.time() - t
            e, k = wer(words(line), words(text)), len(words(line))
            errs, n = errs + e, n + k
            per.append(dt)
            rows.append({"said": line, "heard": text, "noisy": noisy, "errors": e, "words": k, "s": round(dt, 2)})
        clean = [r for r in rows if not r["noisy"]]
        loud = [r for r in rows if r["noisy"]]
        res[name] = {"wer": round(errs / n, 4),
                     "wer_clean": round(sum(r["errors"] for r in clean) / sum(r["words"] for r in clean), 4),
                     "wer_noisy": round(sum(r["errors"] for r in loud) / sum(r["words"] for r in loud), 4),
                     "exact_commands": sum(r["errors"] == 0 for r in rows), "n": len(rows),
                     "median_s": round(sorted(per)[len(per) // 2], 2), "max_s": round(max(per), 2), "rows": rows}
        print(f"{name}: WER {res[name]['wer']:.3f} (clean {res[name]['wer_clean']:.3f}, noisy {res[name]['wer_noisy']:.3f}), "
              f"exact {res[name]['exact_commands']}/{len(rows)}, median {res[name]['median_s']} s, max {res[name]['max_s']} s", flush=True)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(res, open(out, "w"), indent=1)


if __name__ == "__main__":
    main()
