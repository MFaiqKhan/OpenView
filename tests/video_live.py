"""Live test of watch_video, inside a private headless KWin with its own PipeWire (nothing plays on the real speakers).

A test video is made here: two slides with words on them, each with a spoken sentence (Kokoro). ffplay plays it in
the test desktop; the agent's watch_video (model scripted, no cloud) must write down what was said, with times, keep
both slides as scenes, and give the model a timeline. Also: "pause" holds a running task past the take-over
limit and "continue" lets it go on.

Run (node and the voice models must be visible):
  scripts/contained.sh --see "$(dirname "$(command -v node)")" --see ~/.cache/huggingface -- .venv/bin/python tests/video_live.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "demo"))
sys.path.insert(0, str(HERE / "tests"))
from tandem.sandbox import Sandbox  # noqa: E402

ok = []
SAID = ["Welcome to the bread lesson. First, mix the flour with warm water.",
        "Then bake the loaf for thirty minutes at two hundred degrees."]
SLIDES = ["Step 1  Mix flour and water", "Step 2  Bake 30 minutes"]


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra if not cond else "", flush=True)


def font():
    r = subprocess.run(["fc-match", "-f", "%{file}", "DejaVu Sans:bold"], capture_output=True, text=True)
    return r.stdout.strip() or "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"


def make_video(d: Path) -> Path:
    from showcase2 import make_speech
    wavs = make_speech(SAID, voice="am_michael")
    if wavs is None:
        sys.exit("could not make speech (node and the Kokoro models must be visible: --see)")
    parts = []
    for i, (text, slide) in enumerate(zip(SAID, SLIDES)):
        p = d / f"part{i}.mp4"
        colour = ["0x1d3557", "0x6a040f"][i]
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c={colour}:s=960x540:r=25",
                        "-i", wavs[text], "-af", "apad=pad_dur=1.5", "-shortest",
                        "-vf", f"drawtext=fontfile={font()}:text='{slide}':fontsize=54:fontcolor=white:x=(w-tw)/2:y=(h-th)/2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(p)], check=True)
        parts.append(p)
    lst = d / "list.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    out = d / "lesson.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", str(out)], check=True)
    return out


sb = Sandbox("vid", 77, kind="wayland").start(fresh=True)
pulse = None
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    os.environ["TANDEM_DATA"] = str(sb.dir / "data")
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop().start()
    senv = {**os.environ, **{k: v for k, v in sb.env.items() if k != "HOME"}}
    senv.pop("DISPLAY", None)
    run = lambda argv: subprocess.run(argv, capture_output=True, text=True, env=senv)  # noqa: E731
    pulse = subprocess.Popen(["pipewire-pulse"], env=senv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        if run(["pactl", "info"]).returncode == 0:
            break
        time.sleep(0.2)
    r = run(["pactl", "load-module", "module-null-sink", "sink_name=videotest_speakers"])
    check("the test desktop has its own speakers", r.returncode == 0, r.stderr)
    run(["pactl", "set-default-sink", "videotest_speakers"])
    os.environ["PULSE_SERVER"] = "unix:" + str(Path(senv["XDG_RUNTIME_DIR"]) / "pulse" / "native")   # this process's pactl/ffmpeg
    work = Path(tempfile.mkdtemp(prefix="video-", dir=sb.dir))
    video = make_video(work)


    def play():
        p = subprocess.Popen(["ffplay", "-autoexit", "-window_title", "Bread lesson", "-x", "960", "-y", "540", str(video)],
                             env=sb.app_env("gtk"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        t0 = time.time()
        while time.time() - t0 < 10 and not any("Bread lesson" in (w["title"] or "") for w in b.windows()):
            time.sleep(0.1)
        return p

    class Brain:
        """A scripted model (tests/fakes.py is not imported: it moves XDG_DATA_HOME and switches off file dialogs)."""
        model, sees = "scripted", True

        def __init__(self, script):
            self.script, self.seen = list(script), []

        def plan_checks(self, goal, files=None):
            return [], 0.0

        def decide(self, obs, img=None):
            self.seen.append(obs)
            return dict(self.script.pop(0) if self.script else {"action": "done", "summary": "end"}), 0.0, ""

        def judge(self, words, action):
            return True, "", 0.0

        def addressed(self, goal, heard):
            return True

    brain = Brain([{"action": "watch_video", "seconds": 40, "question": "how long to bake"},
                   {"action": "done", "summary": "watched"}])
    player = play()
    check("the player window is open", any("Bread lesson" in (w["title"] or "") for w in b.windows()))
    a = Agent(b, brain, home=str(sb.home), launcher=sb.launch, options=Options(), sandbox=True,
              on_confirm=lambda d, x: False, allowed_roots=[str(sb.home / "Documents")])
    t0 = time.time()
    res = a.run("watch the bread lesson video and tell me how long to bake the loaf")
    took = time.time() - t0
    after = brain.seen[1] if len(brain.seen) > 1 else ""
    print(after[after.find("watched"):][:1500] if "watched" in after else after[-1500:], flush=True)
    low = after.lower()
    check("the timeline has what was said", "flour" in low and "thirty minutes" in low or "30 minutes" in low)
    check("speech has times", "] said:" in after)
    check("both slides are kept as scenes", "2 scenes" in after or "3 scenes" in after or "4 scenes" in after)
    m = __import__("re").search(r"watched (\d+):(\d+)", after)
    watched = int(m.group(1)) * 60 + int(m.group(2)) if m else 99
    check("it ended soon after the video was over, not after 40 s", watched <= 25, f"watched {watched} s, task {took:.1f} s")
    check("the scene sheet is the next picture", "sheet of the video's scenes" in after)
    player.terminate()

    # pause: hold past the take-over limit, continue goes on
    import threading
    brain2 = Brain([{"action": "wait"}] * 3 + [{"action": "done", "summary": "ok"}])
    a2 = Agent(b, brain2, home=str(sb.home), launcher=sb.launch, options=Options(), sandbox=True,
               on_confirm=lambda d, x: False, allowed_roots=[str(sb.home / "Documents")])
    a2.pause_limit = 1.0
    a2.user_paused.set()
    a2.user_pauses = 1
    a2.pause_event.set()
    threading.Timer(3.0, lambda: (a2.user_paused.clear(), a2.pause_event.clear())).start()
    t0 = time.time()
    r2 = a2.run("wait a moment and then say ok")
    check("a paused task waits for continue, past the take-over limit, and then finishes",
          r2["status"].startswith("done") and time.time() - t0 >= 3.0, (r2["status"], round(time.time() - t0, 1)))
    b.stop()
finally:
    if pulse:
        pulse.terminate()
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed", flush=True)
sys.exit(0 if all(ok) else 1)
