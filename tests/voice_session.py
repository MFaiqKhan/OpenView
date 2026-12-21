"""End-to-end voice test in the private Wayland session: synthetic speech goes in through the
listener in real time; the agent works on real apps; the panel shows; files are checked.
Run: .venv/bin/python tests/voice_session.py   (TANDEM_MODEL=deepseek for the cloud model)"""
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
os.environ["TANDEM_DATA"] = os.path.expanduser("~/.local/share/tandem")
from tandem.voice import Listener, QueueMic, Speaker  # noqa: E402

LINES = {
    "task": ("af_heart", "OpenView, open the text editor, write buy milk, and save it as tilde slash documents slash list dot txt."),
    "early": ("af_heart", "OpenView, open the text editor and write the word hello."),
    "steer": ("af_heart", "Write goodbye instead of hello."),
    "chat": ("am_michael", "Are you coming to dinner with us tonight?"),
    "long": ("af_heart", "OpenView, open the text editor and write a story about a whale, then save it as whale dot txt in my documents."),
    "stop": ("af_heart", "Stop."),
    "idle_chat": ("am_michael", "The weather is nice today."),
    "delete": ("af_heart", "OpenView, delete the file old report dot txt in my documents."),
    "undo": ("af_heart", "OpenView, undo that."),
}
tts = Speaker()
if tts.proc is None:
    sys.exit("this test needs Node.js and Kokoro; behind the wall add --see for node and for the voice models (README, Tests)")
t0 = time.time()
while not tts.ready:
    if tts.proc.poll() is not None or time.time() - t0 > 120:
        sys.exit("the voice did not start; behind the wall add --see for the voice models (README, Tests)")
    time.sleep(0.1)
wav = {}
for i, (k, (v, text)) in enumerate(LINES.items()):
    wav[k] = os.path.join(tempfile.gettempdir(), f"vs-{k}.wav")
    tts.proc.stdin.write(json.dumps({"id": i, "text": text, "out": wav[k], "voice": v}) + "\n")
    tts.proc.stdin.flush()
    assert json.loads(tts.proc.stdout.readline())["ok"]
tts.stop()

sb = Sandbox("wl", 71, kind="wayland").start(fresh=True)
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


def wait(cond, t):
    t0 = time.time()
    while time.time() - t0 < t:
        if cond():
            return True
        time.sleep(0.05)
    return False


try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from tandem import vision
    from tandem.agent import Options
    from tandem.backends import wayland
    from tandem.cli import use_api_model
    from tandem.cloud import make_brain
    from tandem.overlay import Overlay
    from tandem.session import Session
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    docs = sb.home / "Documents"
    (docs / "old report.txt").write_text("old\n")
    b = wayland.WaylandDesktop(stop_shortcut="Meta+Shift+Esc").start()
    ov = Overlay()
    b.own_pids.add(ov.p.pid)
    ov.ready.wait(5)
    mic = QueueMic()
    li = Listener(mic)
    li.start()
    use_api_model(os.environ.get("TANDEM_API_MODEL"))
    brain = make_brain()   # the local model, or the one in TANDEM_MODEL
    brain.warm()
    s = Session(b, brain, str(sb.home), sb.launch, [str(docs), str(sb.home / "Desktop")], Options(), listener=li, overlay=ov,
                sandbox=True, confirm_seconds=15)
    th = threading.Thread(target=s.run, daemon=True)
    th.start()

    def shot(tag):
        if shots:
            vision.save_png(b.frame()[0], shots / f"vs-{tag}.png")

    n = len(s.history)
    mic.play(wav["idle_chat"])
    time.sleep(5)
    check("talk without the wake word starts nothing", not s.running() and len(s.history) == n)

    mic.play(wav["task"])
    wait(lambda: s.running(), 20)
    time.sleep(3)
    shot("task")
    done = wait(lambda: len(s.history) > n, 120)
    f = docs / "list.txt"
    check("spoken task is done", done and f.exists() and "milk" in f.read_text().lower(),
          f"{s.history[-1]['status'] if s.history else None}; {f.read_text()!r}" if f.exists() else f"{[p.name for p in docs.iterdir()]} goal={s.history[-1]['goal'] if s.history else None}")
    shot("done")

    n = len(s.history)
    dur = mic.play(wav["early"])
    wait(lambda: s.running(), 20)
    time.sleep(0.5)
    mic.play(wav["chat"])
    paused = wait(lambda: s.agent.pause_event.is_set(), 10)
    t0 = time.time()
    resumed = wait(lambda: not s.agent.pause_event.is_set(), 45)   # a free cloud model thinks up to 25 s about whom that was said to
    print(f"   held for {time.time() - t0:.1f} s")
    check("speech pauses the agent, background talk is ignored", paused and resumed and not s.agent.extra_user_text,
          f"paused {paused}, resumed {resumed}, heard {s.agent.extra_user_text}")
    check("the task is still running for the correction", s.running())
    mic.play(wav["steer"])
    check("a correction joins the goal", wait(lambda: s.agent.extra_user_text, 20), str(s.agent.extra_user_text))
    wait(lambda: len(s.history) > n, 60)
    print("   status:", s.history[-1]["status"], s.history[-1].get("summary"))
    check("the list from before was not overwritten", "milk" in f.read_text().lower(), repr(f.read_text()))

    n = len(s.history)
    mic.play(wav["long"])
    wait(lambda: s.running() and s._first_act, 40)
    dur = mic.play(wav["stop"])
    wait(lambda: not s.running(), 20)
    wait(lambda: len(s.history) > n, 5)
    stops = [json.loads(x) for x in open(Path(os.environ["TANDEM_DATA"]) / "sessions" / ("voice-" + s.sid) / "events.jsonl")]
    early = [e["after_speech_start_s"] for e in stops if e["kind"] == "stop_early"]
    stops = [e for e in stops if e["kind"] == "stop"]
    check("'stop' ends a running task", s.history[-1]["status"] == "stopped" and not (docs / "whale.txt").exists(),
          f"{s.history[-1]['status']}; "
          + (f"{early[-1]} s after the word began" if early else f"{stops[-1]['after_s'] if stops else None} s after the word ended"))

    n = len(s.history)
    mic.play(wav["delete"])
    done = wait(lambda: len(s.history) > n, 90)
    gone = not (docs / "old report.txt").exists()
    check("spoken delete moves the file to the trash", done and gone, s.history[-1]["status"])
    mic.play(wav["undo"])
    check("'undo that' puts it back", wait(lambda: (docs / "old report.txt").exists(), 15))
    print("latency, end of speech to first action (s):", [x["speech_end_to_first_action_s"] for x in s.latencies])
    s.quit.set()
    th.join(15)
    ev = [json.loads(x) for x in open(Path(os.environ["TANDEM_DATA"]) / "sessions" / ("voice-" + s.sid) / "events.jsonl")]
    for e in ev:
        if e["kind"] in ("heard", "early_start", "paused", "resumed", "steer", "stop"):
            print("  ", {k: v for k, v in e.items() if k != "t"})
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
