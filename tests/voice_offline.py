"""Voice pipeline without a mic: Kokoro speaks, the listener hears it in real time."""
import os, sys, time, tempfile, json
sys.path.insert(0, ".")
from tandem.voice import Listener, Mic, Speaker, strip_wake, STOP
PHRASES = [("af_heart", "OpenView, open the text editor and write a shopping list with milk, eggs and bread."),
           ("am_michael", "OpenView, rename the April invoice to invoice April paid."),
           ("bf_emma", "Hey OpenView, move all the pictures from my downloads folder to the pictures folder."),
           ("am_adam", "Stop."), ("af_heart", "Open the browser.")]
sp = Speaker(); t = time.time()
while not sp.ready: time.sleep(0.1)
print(f"tts ready {time.time()-t:.1f}s")
wavs = []
for i, (v, text) in enumerate(PHRASES):
    out = os.path.join(tempfile.gettempdir(), f"vo{i}.wav"); t = time.time()
    sp.proc.stdin.write(json.dumps({"id": i, "text": text, "out": out, "voice": v}) + "\n"); sp.proc.stdin.flush()
    r = json.loads(sp.proc.stdout.readline()); wavs.append(out)
    print(f"tts {r['audio_s']:.1f}s audio in {r['seconds']:.2f}s")
sp.stop()
stt = None; lat = []
for (v, text), w in zip(PHRASES, wavs):
    li = Listener(Mic(w, realtime=True), stt=stt); stt = li.stt; li.start(); li.join()
    evs = []
    while not li.events.empty(): evs.append(li.events.get())
    fin = [e for e in evs if e.kind == "final"]; parts = [e for e in evs if e.kind == "partial"]
    f = fin[-1] if fin else None
    if f: lat.append(f.t - f.t_end)
    print(f"said: {text}\n  heard: {f.text if f else None!r}\n  partials: {len(parts)}, first {parts[0].text[:60] if parts else None!r}; final ready {f.t - f.t_end if f else -1:.2f}s after speech ended (stt {f.stt_s if f else 0:.2f}s); wake={strip_wake(f.text)[0] if f else None}, stop={bool(STOP.match(f.text)) if f else None}")
print("median end-of-speech -> final text: %.2f s" % sorted(lat)[len(lat)//2])
