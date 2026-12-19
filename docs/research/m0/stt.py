import sys, time, wave
import numpy as np
from faster_whisper import WhisperModel

def load16k(path):
    w = wave.open(path); sr = w.getframerate(); x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    n = int(len(x) * 16000 / sr); return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)

audio = load16k(sys.argv[1])
for name in sys.argv[2:]:
    t = time.time(); m = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=4); tl = time.time() - t
    for rep in range(2):
        t = time.time(); segs, info = m.transcribe(audio, language="en", beam_size=1, vad_filter=False, condition_on_previous_text=False)
        text = " ".join(s.text.strip() for s in segs); dt = time.time() - t
    print(f"{name}: load {tl:.1f}s, transcribe {dt:.2f}s for {len(audio)/16000:.1f}s audio: {text!r}", flush=True)
