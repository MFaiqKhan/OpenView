"""The whole app, started as the icon starts it, in a hidden KDE desktop with a microphone of its own: how long until it is ready (the first
time on a computer and every later time), does it hear a spoken task, does it end cleanly?

  scripts/contained.sh --config ~/.config --see $PWD/.venv --see NODE_BIN_DIR --see ~/.local/share/tandem/models -- \\
      .venv/bin/python -W ignore tests/app_start.py FOLDER [--model none|cloud] [--times]        --times: only the two starts

FOLDER gets the app's own log and data. With --model none nothing is sent anywhere: the task is one that needs no model."""
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "bench")]
from tandem.sandbox import Sandbox  # noqa: E402

out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
MODEL = sys.argv[sys.argv.index("--model") + 1] if "--model" in sys.argv else "none"
SINK, MIC, SPEAKERS = "app_start_voice", "app_start_mic", "app_start_speakers"
checks = []


def check(what, ok, more=""):
    checks.append(bool(ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({more})" if more else ""), flush=True)


sb = Sandbox("appstart", 77, kind="wayland", size=(1280, 800)).start(fresh=True, timeout=30)
env = dict(os.environ)
env.update({k: v for k, v in sb.env.items() if k != "HOME"})          # HOME stays: Python finds its packages through it
env.update(sb.a11y_env())
env.update(XDG_DATA_HOME=str(sb.home / ".local/share"), TANDEM_DATA=str(out / "data"), XDG_CURRENT_DESKTOP="KDE", XDG_SESSION_TYPE="wayland",
           TANDEM_MODELS=str(Path.home() / ".local/share/tandem/models"))
env.pop("DISPLAY", None)
shutil.rmtree(out / "data", ignore_errors=True)
run = lambda *argv: subprocess.run(argv, env=env, capture_output=True, text=True)  # noqa: E731
pulse = subprocess.Popen(["pipewire-pulse"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(50):
    if run("pactl", "info").returncode == 0:
        break
    time.sleep(0.2)
for name, what in ((SPEAKERS, "Speakers"), (SINK, "Voice")):
    run("pactl", "load-module", "module-null-sink", f"sink_name={name}", f"sink_properties=device.description={what}")
run("pactl", "load-module", "module-remap-source", f"master={SINK}.monitor", f"source_name={MIC}", "source_properties=device.description=Microphone")
run("pactl", "set-default-sink", SPEAKERS)
run("pactl", "set-default-source", MIC)
time.sleep(0.5)

cmd = [sys.executable, "-W", "ignore", "-m", "tandem.cli", "start", "--mode", "drive", "--model", MODEL, "--mic", MIC, "--separate-browser"]


def island_of(pid):
    """Is the island's process there? Its first own child."""
    try:
        for t in os.listdir(f"/proc/{pid}/task"):
            for c in Path(f"/proc/{pid}/task/{t}/children").read_text().split():
                if b"tandem.overlay" in Path(f"/proc/{c}/cmdline").read_bytes():
                    return True
    except OSError:
        pass
    return False


def start(what):
    t0, lines, ready = time.time(), [], threading.Event()
    app = subprocess.Popen(cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)

    def reader():
        for line in app.stdout:
            lines.append((time.time() - t0, line.rstrip()))
            if line.startswith("Ready."):
                ready.set()
    threading.Thread(target=reader, daemon=True).start()
    while app.poll() is None and not ready.is_set() and not island_of(app.pid):
        time.sleep(0.01)
    lines.append((time.time() - t0, "(the island's process is there)"))
    end = time.time() + 90
    while app.poll() is None and not ready.wait(0.1) and time.time() < end:
        pass
    print(what, flush=True)
    for t, line in sorted(lines):
        print(f"  {t:6.2f} s  {line[:150]}", flush=True)
    took = next((t for t, line in lines if line.startswith("Ready.")), None)
    check(what, took is not None, f"ready after {took:.1f} s" if took else "not within 90 s")
    return app, lines, t0, took


app, lines, t0, took = start("the first start on a computer")
if took:
    time.sleep(1)
    app.send_signal(signal.SIGINT)
    t = time.time()
    with __import__("contextlib").suppress(subprocess.TimeoutExpired):
        app.wait(15)
    check("ctrl+C ends it", app.poll() is not None, f"after {time.time() - t:.1f} s, exit {app.poll()}")
    if app.poll() is None:
        app.kill()
    app, lines, t0, took = start("every later start")
if took and "--times" not in sys.argv:
    from voice_turns import speak  # noqa: E402
    texts = ["OpenView, open the text editor.", "OpenView, stop.", "OpenView, quit."]
    said = speak([("af_heart", t) for t in texts], Path.home() / ".cache/tandem-bench/voice")
    import wave

    import numpy as np

    def say(text):
        f = out / "say.wav"
        x = np.concatenate([np.zeros(1600, np.float32), said["af_heart", text], np.zeros(8000, np.float32)])
        with wave.open(str(f), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
            w.writeframes((x * 32767).astype(np.int16).tobytes())
        run("pw-play", "--target", SINK, str(f))
        return time.time() - 0.5

    def heard(what, seconds, since):
        end = time.time() + seconds
        while time.time() < end:
            hit = next((x for x in lines if x[0] > since and what in x[1]), None)
            if hit:
                return hit
            time.sleep(0.05)
        return None
    time.sleep(2)
    n = time.time() - t0
    end = say(texts[0]) - t0
    hit = heard("Task: open the text editor", 15, n)
    check("a spoken task is understood", hit, f"known {hit[0] - end:.1f} s after the last word" if hit else "; ".join(x for _, x in lines[-4:]))
    hit = heard("The text editor is open", 15, n)                   # no model is asked for this, with --model cloud neither
    check("it was done", hit, f"{hit[0] - end:.1f} s after the last word" if hit else "; ".join(x for _, x in lines[-4:]))
    time.sleep(3)
    say(texts[2])
    try:
        app.wait(15)
    except subprocess.TimeoutExpired:
        pass
    check('"OpenView, quit" ends it', app.poll() is not None, f"exit {app.poll()}")
if app.poll() is None:
    app.terminate()
    with __import__("contextlib").suppress(subprocess.TimeoutExpired):
        app.wait(8)
(out / "lines.json").write_text(json.dumps(sorted(lines), indent=1))          # of the last start
pulse.terminate()
sb.stop()
print(f"{sum(checks)} of {len(checks)} checks passed", flush=True)
os._exit(0 if all(checks) else 1)
