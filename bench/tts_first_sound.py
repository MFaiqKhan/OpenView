import sys, time, json, wave
sys.path.insert(0, ".")
from unittest import mock
from tandem import voice
class Fake:   # plays nothing: waits as long as the sound lasts
    def __init__(s, cmd, **k):
        with wave.open(cmd[-1]) as w: s.d = w.getnframes() / w.getframerate()
    def wait(s): time.sleep(s.d)
    def poll(s): return 0
texts = ["Your room is booked for Thursday at three. The newsletter box is unticked, and the confirmation went to your email. Anything else?",
         "I opened the editor, wrote the shopping list with milk, eggs and bread, and saved it as list.txt in Documents.",
         "Done. I checked the result. Two files changed."]
sp = voice.Speaker()
while not sp.ready: time.sleep(0.1)
sp._say("Warm up.") if False else None
with mock.patch.object(voice.subprocess, "Popen", Fake):
    sp._say("Warm up.")
    res = []
    for t in texts:
        # old way: the whole text in one piece
        t0 = time.time(); r_old = sp._gen(t); r = json.loads(sp.proc.stdout.readline()); old_first = time.time() - t0
        voice._drop(r_old["out"])
        new = sp._say(t)
        res.append({"chars": len(t), "whole_text_first_sound_s": round(old_first, 2), "sentences_first_sound_s": new["first_sound_s"], "pieces": new["pieces"]})
        print(res[-1], flush=True)
sp.stop()
json.dump(res, open("eval/results/tts-first-sound.json", "w"), indent=1)
