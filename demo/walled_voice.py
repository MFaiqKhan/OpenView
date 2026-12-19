"""The spoken demo, recorded in a hidden test desktop: nothing of the real screen, files or windows can show.

A private KWin (1920x1080) with its own D-Bus, accessibility bus and PipeWire. Inside it: a virtual microphone,
the requests spoken into it in a Kokoro voice, and the whole OpenView app (`openview start --record`) listening
to that microphone. Real websites; OpenView's own browser profile, nothing signed in.

Run behind the wall (node and the voice models must be visible):
  scripts/contained.sh --config ~/.config --see NODE_BIN_DIR --see ~/.cache/huggingface -- \\
      .venv/bin/python demo/walled_voice.py --out eval/results/demo-video-5/walled/raw.mp4 [--only amazon,poem]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from showcase2 import CLOSE_JS, VOICE_SCENES, WORK_SCENES, VMIC_SINK, VMIC_SOURCE, make_speech  # noqa: E402
from tandem.sandbox import Sandbox  # noqa: E402

SPEAKERS = "openview_demo_speakers"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--only")
    p.add_argument("--service", default="tokenrouter")
    p.add_argument("--pause", type=float, default=3.0)
    a = p.parse_args()
    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    scenes = [s for s in VOICE_SCENES + WORK_SCENES if not a.only or s["key"] in a.only.split(",")]
    said = make_speech(["OpenView, stop."] + [s["task"] for s in scenes] + [s["cut_in"][2] for s in scenes if s.get("cut_in")]
                       + [s["answer"] for s in scenes if s.get("answer")])
    if said is None:
        sys.exit("could not make the spoken requests (Node.js and Kokoro are needed: --see for node and the models)")
    keep = Path(tempfile.mkdtemp(prefix="said-", dir=out.parent))      # the WAVs, kept next to the video
    said = {t: str(shutil.copy(f, keep / Path(f).name)) for t, f in said.items()}
    (keep / "said.json").write_text(json.dumps(said, indent=1))

    sb = Sandbox("voicedemo", 76, kind="wayland", size=(1920, 1080)).start(fresh=True, timeout=30)
    data = out.parent / (out.stem + "-data")
    shutil.rmtree(data, ignore_errors=True)
    data.mkdir(parents=True)
    env = dict(os.environ)
    env.update({k: v for k, v in sb.env.items() if k != "HOME"})   # HOME stays: Python finds its packages through it
    env.update(sb.a11y_env())
    env["XDG_DATA_HOME"] = str(sb.home / ".local/share")   # as the desktop tests do: the portal knows the app from here
    env.update(TANDEM_DATA=str(data), TANDEM_SERVICE=a.service, TANDEM_API_PICTURES="1",
               TANDEM_ONLY_SERVICE="1", XDG_CURRENT_DESKTOP="KDE", XDG_SESSION_TYPE="wayland")
    env.pop("DISPLAY", None)
    run = lambda argv, **kw: subprocess.run(argv, env=env, capture_output=True, text=True, **kw)  # noqa: E731

    # sound inside the test desktop: a pulse server, speakers to record, a sink to speak into, a mic that hears it
    pulse = subprocess.Popen(["pipewire-pulse"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        if run(["pactl", "info"]).returncode == 0:
            break
        time.sleep(0.2)
    for args in (["module-null-sink", f"sink_name={SPEAKERS}", "sink_properties=device.description=Speakers"],
                 ["module-null-sink", f"sink_name={VMIC_SINK}", "sink_properties=device.description=Voice"],
                 ["module-remap-source", f"master={VMIC_SINK}.monitor", f"source_name={VMIC_SOURCE}",
                  "source_properties=device.description=Microphone"]):
        r = run(["pactl", "load-module", *args])
        if r.returncode:
            sys.exit("could not make the sound devices: " + r.stderr)
    run(["pactl", "set-default-sink", SPEAKERS])
    run(["pactl", "set-default-source", VMIC_SOURCE])
    time.sleep(0.5)

    cmd = [str(HERE / ".venv/bin/python"), "-m", "tandem.cli", "start", "--separate-browser", "--trust-my-words",
           "--mode", "drive", "--model", "cloud", "--service", a.service, "--record", str(out),
           "--mic", VMIC_SOURCE, "--stt", "small.en"]
    print("running:", " ".join(cmd), flush=True)
    proc = subprocess.Popen(cmd, cwd=HERE, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1)
    lines: list[tuple[float, str]] = []
    ready = threading.Event()
    t_start = [None]

    def reader():
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            lines.append((time.time(), line))
            if line.startswith("Ready."):
                ready.set()
            if line.startswith("Recording to") and t_start[0] is None:
                t_start[0] = time.time()
    threading.Thread(target=reader, daemon=True).start()

    def quiet_wait():
        """OpenView mutes its microphone while it talks: wait until its last spoken line should be over."""
        end = 0.0
        for t, l in list(lines):
            if l.startswith("  OpenView:") or l.startswith("  [waiting]") or "Should I?" in l:
                end = max(end, t + 2.5 + len(l.split()) / 2.0)
        while time.time() < end:
            time.sleep(0.2)
        time.sleep(1.0)

    def say(text):
        quiet_wait()
        run(["pw-play", "--target", VMIC_SINK, said[text]])

    def close_windows():
        """Every window in the test desktop is the demo's own."""
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, dir=data) as f:
            f.write(CLOSE_JS.replace("w.desktops.length === 1 && w.desktops[0] === cur", "true"))
        gd = ["gdbus", "call", "--session", "--dest", "org.kde.KWin"]
        run(gd + ["--object-path", "/Scripting", "--method", "org.kde.kwin.Scripting.unloadScript", "demo-close"])
        o = run(gd + ["--object-path", "/Scripting", "--method", "org.kde.kwin.Scripting.loadScript", f.name, "demo-close"]).stdout
        sid = o.strip("()\n, ").split()[-1] if o.strip() else ""
        if sid.isdigit():
            run(gd + ["--object-path", f"/Scripting/Script{sid}", "--method", "org.kde.kwin.Script.run"])
        time.sleep(3)

    marks = out.with_name(out.stem + "-scenes.jsonl")
    marks.unlink(missing_ok=True)
    try:
        if not ready.wait(600):
            print("OpenView did not get ready")
            return 1
        time.sleep(3)
        for s in scenes:
            n = len(lines)
            for rel, body in (s.get("files") or {}).items():      # the scene's own files, in the walled home
                f = Path.home() / rel
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(body)
            quiet_wait()
            t0 = time.time()
            with marks.open("a") as f:
                f.write(json.dumps({"key": s["key"], "title": s["title"], "task": s["task"], "wall": t0,
                                    "video_s": round(t0 - (t_start[0] or t0), 2)}) + "\n")
            say(s["task"])
            cut = s.get("cut_in")
            cut_done, answered = False, 0
            while time.time() - t0 < s["limit"]:
                new = [l for _, l in lines[n:]]
                if any(l.startswith("  OpenView:") for l in new) or proc.poll() is not None:
                    break
                if cut and not cut_done:
                    hit = next((t for t, l in lines[n:] if cut[0] in l), None)
                    if hit and time.time() - hit >= cut[1]:
                        say(cut[2])
                        cut_done = True
                        print(f"[demo] said: {cut[2]}", flush=True)
                if s.get("answer"):
                    asks = sum(1 for l in new if "Should I?" in l or l.startswith("  [waiting]") and "?" in l)
                    if asks > answered:
                        time.sleep(2.5)
                        say(s["answer"])
                        answered = asks
                        print(f"[demo] answered: {s['answer']}", flush=True)
                time.sleep(0.3)
            else:
                print(f"[demo] {s['key']} still running after {s['limit']} s, going on", flush=True)
                say("OpenView, stop.")
                time.sleep(4)
            if s.get("check"):
                r = subprocess.run(["bash", "-c", s["check"]], capture_output=True, text=True, env=env)
                print(f"[demo] check {s['key']}: {(r.stdout + r.stderr).strip()}", flush=True)
            time.sleep(a.pause + 2)
            close_windows()
        time.sleep(2)
    finally:
        if proc.poll() is None:
            subprocess.run([str(HERE / ".venv/bin/python"), "-m", "tandem.cli", "quit"], cwd=HERE, env=env)
            try:
                proc.wait(900)
            except subprocess.TimeoutExpired:
                proc.terminate()
        pulse.terminate()
        sb.stop()
    print("video:", out, "exists" if out.exists() else "MISSING", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
