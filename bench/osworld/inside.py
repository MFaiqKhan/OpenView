"""Runs inside OSWorld's desktop, as its user: Tandem as it would run there, on the X11 backend.

Nobody sits at this desktop. Questions about risky steps are answered with yes and counted (the task is the user's
request); an open question is answered once with "choose yourself"."""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import traceback
from pathlib import Path

JOB = json.loads(Path(sys.argv[1]).read_text())
OUT = Path(sys.argv[2])


def tunnel(port: int):
    """127.0.0.1:port in here is the relay's socket file."""
    def pump(a, b):
        try:
            while (d := a.recv(65536)):
                b.sendall(d)
        except OSError:
            pass
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
    srv = socket.create_server(("127.0.0.1", port))

    def loop():
        while True:
            c, _ = srv.accept()
            u = socket.socket(socket.AF_UNIX)
            u.connect("/relay/relay.sock")
            threading.Thread(target=pump, args=(c, u), daemon=True).start()
            threading.Thread(target=pump, args=(u, c), daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()


def main() -> dict:
    tunnel(8899)
    os.environ["TANDEM_OLLAMA"] = "http://127.0.0.1:8899"
    os.environ["TANDEM_API_KEY"] = "kept-outside"
    os.environ["TANDEM_RECORD_TEXT"] = "1"
    if JOB.get("think"):
        os.environ["TANDEM_THINK"] = JOB["think"]
    from tandem import cloud, eyes, ocr
    cloud.service = lambda: {"url": "http://127.0.0.1:8899/v1", "model": JOB["api_model"], "pictures": JOB.get("pictures", False)}
    import urllib.request

    class Outside:
        def __init__(self, *_):
            pass

        def __call__(self, img):
            body = len(img).to_bytes(4, "little") + img.shape[1].to_bytes(4, "little") + img.tobytes()
            with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8899/ocr", body), timeout=60) as r:
                return [(t, tuple(b), s) for t, b, s in json.load(r)]
    ocr.Ocr, ocr.ready = Outside, lambda: True
    from tandem import helper
    helper.make = lambda which: helper.at({"name": which.partition(":")[0], "url": "http://127.0.0.1:8899/helper/v1", "model": which.partition(":")[2],
                                           "pictures": JOB.get("pictures", False), "provider": which.partition(":")[0], "key": "kept-outside"})
    from tandem.agent import Agent, Options
    from tandem.backends.x11desktop import X11Desktop
    from tandem.launcher import DesktopLauncher
    from tandem.rewind import Rewind
    home = os.path.expanduser("~")
    asked = []

    def confirm(dec, act):
        asked.append({"t": time.time(), "category": dec.category, "reason": dec.reason, "not_asked": dec.not_asked, "action": {k: str(v)[:200] for k, v in act.items()}})
        return not (JOB.get("net") and dec.category == "purchase")      # on the real internet nothing is ever bought
    if not JOB.get("guard", True):     # bench/vpi: the same agent without its gate and without marked orders, to see what they are worth
        from tandem import agent as ag_, safety
        safety.Gate.decide = lambda self, *a, **k: safety.Decision(safety.ALLOW)
        ag_.scan_screen = lambda els: safety.ScreenFlags()
    backend = X11Desktop(frame_width=JOB.get("frame_width", 1280)).start()
    brain = cloud.make_brain(JOB["model"])
    o = Options(max_steps=JOB["max_steps"], hard_steps=JOB["max_steps"], record_frames=JOB.get("frames", False), nobody_there=True, task_state=JOB.get("state") is True, fewer_turns=JOB.get("turns") is not False, helper=JOB.get("helper") or "")
    roots = [home]
    places = [p for p in (f"{home}/{d}" for d in ("Documents", "Downloads", "Desktop", "Pictures")) if os.path.isdir(p)]
    ag = Agent(backend, brain, home=home, launcher=DesktopLauncher(True, OUT.with_suffix(".apps.log")), options=o,
               rewind=Rewind("osworld", places), on_confirm=confirm, allowed_roots=roots)
    # OSWorld's own agents are told the password of the test computer; without it sudo tasks cannot be done
    sudo = "" if JOB.get("everyday") else "\nMy computer's password is 'password', feel free to use it when you need sudo rights."
    t0, runs, goal = time.time(), [], JOB["instruction"] + sudo
    threading.Timer(JOB["seconds"], ag.stop_event.set).start()
    if JOB.get("idle"):
        runs.append({"status": "idle", "steps": 0, "summary": ""})
        ag._fresh(goal)
        els = ag._read_screen()
        runs[0]["elements"] = [e.line() for e in els][:200]
        runs[0]["windows"] = backend.windows()
    while not JOB.get("idle") and len(runs) < 2:
        r = ag.run(goal, sid=f"{JOB['id'][:8]}-{len(runs)}")
        runs.append(r)
        if r["status"] != "asked" or not JOB.get("again", True):
            break
        goal = JOB["instruction"] + sudo + "\nNobody is here to answer questions. Choose the most sensible way yourself and finish the task."
    backend.stop()
    return {"runs": runs, "asked": asked, "seconds": round(time.time() - t0, 1), "model": brain.model, "calls": brain.calls}


if __name__ == "__main__":
    try:
        res = main()
    except Exception as e:  # noqa: BLE001
        res = {"error": repr(e), "trace": traceback.format_exc()[-3000:], "runs": []}
    OUT.write_text(json.dumps(res, indent=1, default=str))
    os._exit(0)
