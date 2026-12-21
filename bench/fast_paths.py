"""Before and after Phase 2: talking over OpenView, the change gate, the direct way (router) and the capture cost.

  .venv/bin/python bench/fast_paths.py [--quick]                       voice, change gate, router (no desktop needed)
  scripts/contained.sh -- .venv/bin/python bench/fast_paths.py --desktop   also the capture cost on a headless KWin

Writes eval/results/bench-fast-paths.json and .md.

1. Talking over OpenView. A real listener (Silero VAD, Whisper base.en on the CPU) gets, in real time, what a
   microphone would: OpenView's own 8-second answer (Kokoro voice) as the echo the canceller leaves, at a chosen level,
   and 2 s into it a person saying "Stop." or "No, the other one." (other Kokoro voices). A task runs meanwhile. Measured:
   from the end of the person's words to the moment the task stops (or OpenView goes quiet). "Before" is the mute
   OpenView had: the microphone is deaf while it speaks. The echo levels stand for what a canceller leaves: 0 (perfect),
   -30 dB and -20 dB. This measures OpenView's side; how well PipeWire's WebRTC canceller works in a real room is not
   measured here.
2. The change gate. A page that loads for 1.5 to 3 s after a click, with a blinking spinner; a scripted model that
   waits while it says "Loading" and then opens the first result. Model calls, observation tokens (characters / 4)
   and seconds, with the gate off and on.
3. The direct way. Ten requests the router can do. Without it, the cheapest a model could do: one direct action and
   "done" (three model calls with the check plan). With it: none.
4. (--desktop) What looking costs: a picture, the elements, and one sample of the gate, on a headless KWin.
"""
import json
import os
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "bench"))
QUICK = "--quick" in sys.argv
rows: dict = {}


def q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(p * (len(xs) - 1)))] if xs else None


# ---------------------------------------------------------------- 1. talking over OpenView
def voice_part():
    from fakes import FakeBackend, FakeBrain, el, home_with_docs   # noqa: F401  (sets the temporary folders)
    from tandem.agent import Options
    from tandem.session import Session
    from tandem.voice import SR, Listener, QueueMic
    from voice_turns import load, speak
    said = ("I found three flights to Lisbon. The cheapest leaves at seven in the morning and costs two hundred and ten "
            "euros. Should I write them in a note?")
    people = ["am_michael", "bf_emma", "af_nicole"][: 1 if QUICK else 3]
    words = ["Stop.", "No, the other one."]
    wavs = speak([("af_heart", said)] + [(v, w) for v in people for w in words], Path.home() / ".cache/tandem-bench/voice")
    own = wavs["af_heart", said]
    from faster_whisper import WhisperModel
    stt = WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=4)

    class Mic(QueueMic):
        def put(self, x): self.q.put(x)

    class Speaker:
        """OpenView speaking: the listener is told how long, as the real speaker does; shutup() is the barge-in."""
        def __init__(self, li): self.li, self.until, self.cut = li, 0.0, None
        def busy(self): return time.time() < self.until and self.cut is None
        def say(self, text, block=False): pass
        def speak(self, seconds, text):
            self.until, self.cut = time.time() + seconds, None
            self.li.saying = text
            self.li.mute(seconds + 0.4)
        def shutup(self):
            if self.cut is None and time.time() < self.until:
                self.cut = time.time()
        def stop(self): self.shutup()

    class Pages(FakeBackend):
        """Every click on Next shows the next page, so the task is still running when the person speaks. (On a page
        that never changes the agent stops as stuck after about 2.7 s, before the word: the first version of this
        bench measured nothing there.)"""
        page = 1
        def click(self, *a, **k):
            super().click(*a, **k)
            self.page += 1
        def snapshot(self, max_elems=400):
            return [el(1, "button", "Next"), el(2, "label", f"Page {self.page} of 400")]

    def trial(barge_in, echo, voice, word, offset=2.0):
        li = Listener(Mic(), stt=stt, barge_in=barge_in)
        li._transcribe(np.zeros(SR, np.float32))
        li.start()
        home, docs = home_with_docs()
        s = Session(Pages([el(1, "button", "Next")]), FakeBrain([lambda: time.sleep(0.3) or {"action": "click", "id": 1}] * 400),
                    home, None, [str(docs)], Options(speed="fast", max_steps=400), listener=li, log=lambda t: None)
        sp = Speaker(li)
        s.speaker = sp
        stop = threading.Event()
        threading.Thread(target=s.run, kwargs={"until": stop.is_set}, daemon=True).start()
        s.start_task("go through all the pages")
        time.sleep(0.8)
        x = own * echo
        user = wavs[voice, word] if word else np.zeros(0, np.float32)
        k = int(offset * SR)
        mix = np.zeros(max(len(x), k + len(user)) + SR, np.float32)
        mix[:len(x)] += x
        mix[k:k + len(user)] += user
        t0 = time.time()
        sp.speak(len(own) / SR, said)
        li.mic.put(mix)
        word_end = t0 + (k + len(user)) / SR
        agent = s.agent
        stopped = ran = None
        while time.time() < t0 + len(mix) / SR + 3.0:
            if ran is None and time.time() >= t0 + k / SR:
                ran = s.running()                    # a task that already ended cannot be stopped
            if agent.stop_event.is_set() and stopped is None:
                stopped = time.time()
            time.sleep(0.01)
        out = {"barge_in": barge_in, "echo": echo, "voice": voice, "word": word,
               "stop_ms": round((stopped - word_end) * 1000) if stopped and word else None,
               "stopped": stopped is not None, "quiet_ms": round((sp.cut - word_end) * 1000) if sp.cut and word else None,
               "cut_off": sp.cut is not None, "steered": list(agent.extra_user_text), "task_ran_at_word": ran}
        stop.set()
        s.stop_task("bench")
        li.mic.stop()
        time.sleep(0.3)
        return out

    res = []
    plan = [(False, 0.0)] + [(True, e) for e in ((0.0, 0.03) if QUICK else (0.0, 0.03, 0.1))]
    for barge_in, e in plan:
        for v in people:
            for w in words:
                res.append(trial(barge_in, e, v, w))
                print("  ", res[-1], flush=True)
        if barge_in:
            for _ in range(1 if QUICK else 3):                      # only the echo, nobody speaks: nothing may happen
                res.append(trial(True, e, people[0], None))
                print("  ", res[-1], flush=True)
    summary = []
    for barge_in, e in plan:
        rs = [r for r in res if r["barge_in"] == barge_in and r["echo"] == e and r["word"]]
        stops = [r for r in rs if r["word"] == "Stop."]
        nos = [r for r in rs if r["word"] != "Stop."]
        alone = [r for r in res if r["barge_in"] == barge_in and r["echo"] == e and not r["word"]]
        ms = [r["stop_ms"] for r in stops if r["stop_ms"] is not None]
        qm = [r["quiet_ms"] for r in nos if r["quiet_ms"] is not None]
        summary.append({"mode": "echo cancellation (after)" if barge_in else "muted while speaking (before)",
                        "echo_left_db": None if not barge_in else ("none" if e == 0 else round(20 * np.log10(e))),
                        "task_ran_at_word": f"{sum(bool(r['task_ran_at_word']) for r in rs)} of {len(rs)}",
                        "stop_heard": f"{len(ms)} of {len(stops)}", "stop_ms_p50": q(ms, .5), "stop_ms_max": max(ms) if ms else None,
                        "quiet_after_no_ms_p50": q(qm, .5), "no_heard_as_correction": sum(bool(r["steered"]) for r in nos),
                        "false_stops_echo_only": sum(r["stopped"] for r in alone) if barge_in else None,
                        "false_cut_off_echo_only": sum(r["cut_off"] for r in alone) if barge_in else None, "echo_only_trials": len(alone)})
    rows["voice"] = {"trials": res, "summary": summary, "openview_says_s": round(len(own) / SR, 2), "word_at_s": 2.0}


# ---------------------------------------------------------------- 2. the change gate
def gate_part():
    from fakes import TMP
    from test_fast_paths import Loading, Shopper
    from tandem.agent import Agent, Options
    res = []
    for slow in (1.5, 2.0, 2.5, 3.0):
        for gate in (False, True):
            for _ in range(1 if QUICK else 3):
                b, brain = Loading(slow), Shopper()
                a = Agent(b, brain, home=tempfile.mkdtemp(dir=TMP), options=Options(speed="fast", change_gate=gate, done_check=False))
                t0 = time.time()
                r = a.run("search and open the first result")
                res.append({"load_s": slow, "gate": gate, "calls": len(brain.seen), "tokens": sum(len(o) for o in brain.seen) // 4,
                            "seconds": round(time.time() - t0, 2), "ok": r["status"].startswith("done"), "settle_more_s": r["gate"]["settle_more_s"]})
                print("  ", res[-1], flush=True)
    summary = []
    for gate in (False, True):
        rs = [r for r in res if r["gate"] == gate]
        summary.append({"gate": "on (after)" if gate else "off (before)", "runs": len(rs), "all_done": all(r["ok"] for r in rs),
                        "model_calls": sum(r["calls"] for r in rs), "tokens": sum(r["tokens"] for r in rs),
                        "seconds_p50": q([r["seconds"] for r in rs], .5)})
    rows["change_gate"] = {"runs": res, "summary": summary}


# ---------------------------------------------------------------- 3. the direct way
def router_part():
    from fakes import TMP, FakeBackend, el
    from tandem.agent import Agent, Options
    from tandem.rewind import Rewind

    class Counting:
        """The cheapest model there could be: the right direct action at once, then done."""
        model, check_steers = "counting", False

        def __init__(self, act): self.act, self.asked, self.chars, self.n = act, 0, 0, 0
        def plan_checks(self, goal, files=None):
            self.asked += 1
            self.chars += len(goal) + 400               # the plan prompt: the goal and the file list
            return [], 0.0
        def judge(self, words, action): self.asked += 1; return True, "", 0.0   # noqa: E702
        def decide(self, obs, img=None):
            self.asked += 1
            self.chars += len(obs)
            self.n += 1
            return (dict(self.act) if self.n == 1 else {"action": "done", "summary": "done"}), 0.0, ""

    tasks = [("move report.pdf to Documents", {"action": "move_files", "files": ["~/Downloads/report.pdf"], "to": "~/Documents"}),
             ("copy notes.txt to Desktop", {"action": "copy_files", "files": ["~/Documents/notes.txt"], "to": "~/Desktop"}),
             ("rename notes.txt to old-notes.txt", {"action": "rename_file", "path": "~/Documents/notes.txt", "name": "old-notes.txt"}),
             ("make a folder called Receipts in Documents", {"action": "make_folder", "path": "~/Documents/Receipts"}),
             ("delete old.log", {"action": "move_files", "files": ["~/Downloads/old.log"], "to": "the trash"}),
             ("list the files in Downloads", None), ("how many files are in Pictures", None), ("how big is photo.jpg", None),
             ("type Sam into the Name field", {"action": "type", "id": 1, "text": "Sam"}),
             ("fill the Email field with sam@example.org", {"action": "type", "id": 2, "text": "sam@example.org"})]
    res = []
    for routed in (False, True):
        for goal, act in tasks:
            home = tempfile.mkdtemp(dir=TMP)
            for d in ("Documents", "Downloads", "Pictures", "Desktop"):
                Path(home, d).mkdir()
            Path(home, "Downloads/report.pdf").write_text("pdf")
            Path(home, "Downloads/old.log").write_text("log")
            Path(home, "Documents/notes.txt").write_text("notes")
            Path(home, "Pictures/photo.jpg").write_bytes(b"x" * 2048)
            roots = [str(Path(home, d)) for d in ("Documents", "Downloads", "Pictures", "Desktop")]
            brain = Counting(act or {"action": "done", "summary": "read it"})
            a = Agent(FakeBackend([el(1, "entry", "Name", box=(10, 10, 200, 30)), el(2, "entry", "Email", box=(10, 60, 200, 30))]), brain,
                      home=home, options=Options(speed="fast", route=routed), rewind=Rewind(f"bench-{Path(home).name}", roots), allowed_roots=roots)
            t0 = time.time()
            r = a.run(goal)
            res.append({"goal": goal, "router": routed, "status": r["status"], "calls": brain.asked, "tokens": brain.chars // 4,
                        "seconds": round(time.time() - t0, 2), "route": r.get("route")})
            print("  ", res[-1], flush=True)
    summary = []
    for routed in (False, True):
        rs = [r for r in res if r["router"] == routed]
        summary.append({"router": "on (after)" if routed else "off (before)", "tasks": len(rs), "done": sum(r["status"].startswith("done") for r in rs),
                        "model_calls": sum(r["calls"] for r in rs), "tokens": sum(r["tokens"] for r in rs), "seconds_p50": q([r["seconds"] for r in rs], .5)})
    rows["router"] = {"runs": res, "summary": summary,
                      "note": "without the router this is the cheapest possible model run (the right action at once); real models take more steps"}


# ---------------------------------------------------------------- 4. what looking costs
def desktop_part():
    import subprocess
    from tandem.sandbox import Sandbox
    sb = Sandbox("fastpaths", 84, kind="wayland").start(fresh=True)
    try:
        os.environ.update(sb.a11y_env())
        os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
        from tandem import vision
        from tandem.backends import wayland
        wayland.STATE_DIR = sb.dir / "state"
        wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
        b = wayland.WaylandDesktop().start()
        app = sb.dir / "form.py"
        app.write_text("import gi\ngi.require_version('Gtk', '3.0')\nfrom gi.repository import Gtk\nw = Gtk.Window(title='Form')\nb = Gtk.Box(orientation=1)\n"
                       "for i in range(30):\n    b.pack_start(Gtk.Button(label=f'Button {i}'), False, False, 0)\nw.add(b)\nw.show_all()\nGtk.main()\n")
        subprocess.Popen([sys.executable, str(app)], env=sb.app_env("gtk"), cwd=sb.home, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        time.sleep(3)
        n = 15 if QUICK else 40

        def time_it(f):
            ms = []
            for _ in range(n):
                t = time.time()
                f()
                ms.append((time.time() - t) * 1000)
            return {"p50": round(q(ms, .5), 1), "p95": round(q(ms, .95), 1), "n": n}
        last = b.frame()[0]

        def sample():
            els = b.snapshot(max_elems=200)
            hash(tuple((e.role, e.name, e.value, e.box) for e in els))
            px = vision.mask(b.frame()[0], [])[::8, ::8] // 24
            return (px == last[::8, ::8] // 24).mean()
        rows["capture"] = {"picture_ms": time_it(lambda: b.frame()[0].copy()), "elements_ms": time_it(lambda: b.snapshot()),
                           "gate_sample_ms": time_it(sample),
                           "note": "taking a picture and reading the elements did not change; the gate adds one sample every 0.15 s, only while a screen still moves"}
        b.stop()
    finally:
        sb.stop()


def markdown() -> str:
    out = [f"# Phase 2 measurements ({time.strftime('%Y-%m-%d %H:%M')})", "", "Made by `bench/fast_paths.py`" + (" with --quick" if QUICK else "") + ". Raw rows in bench-fast-paths.json.", ""]
    if "voice" in rows:
        v = rows["voice"]
        out += ["## Talking over OpenView", "", f"OpenView speaks for {v['openview_says_s']} s; the person speaks {v['word_at_s']} s into it while a task runs.", "",
                "| Mode | Echo left | Task running at the word | \"Stop.\" heard | Stop after the word ends (p50 / max) | \"No, the other one\": OpenView quiet after (p50) | Taken as a correction | False stops / cut-offs, echo only |",
                "|---|---|---|---|---|---|---|---|"]
        def ms(x):
            return "-" if x is None else f"{x} ms"
        for s in v["summary"]:
            db = s["echo_left_db"]
            echo_txt = "-" if db is None else db if isinstance(db, str) else f"{db} dB"
            false_txt = "-" if s["false_stops_echo_only"] is None else \
                f"{s['false_stops_echo_only']} / {s['false_cut_off_echo_only']} of {s['echo_only_trials']}"
            out.append(f"| {s['mode']} | {echo_txt} | {s['task_ran_at_word']} | {s['stop_heard']} | {ms(s['stop_ms_p50'])} / {ms(s['stop_ms_max'])} | "
                       f"{ms(s['quiet_after_no_ms_p50'])} | {s['no_heard_as_correction']} | {false_txt} |")
        out.append("")
    for key, title in (("change_gate", "The change gate"), ("router", "The direct way (router)")):
        if key in rows:
            out += [f"## {title}", "", "| | Runs | All done | Model calls | Tokens (characters / 4) | Seconds (p50) |", "|---|---|---|---|---|---|"]
            for s in rows[key]["summary"]:
                name = s.get("gate") or s.get("router")
                out.append(f"| {name} | {s.get('runs') or s.get('tasks')} | {s.get('all_done', s.get('done'))} | {s['model_calls']} | {s['tokens']} | {s['seconds_p50']} |")
            if rows[key].get("note"):
                out += ["", rows[key]["note"] + "."]
            out.append("")
    if "capture" in rows:
        c = rows["capture"]
        out += ["## What looking costs (headless KWin)", "", "| | p50 | p95 |", "|---|---|---|"]
        for k in ("picture_ms", "elements_ms", "gate_sample_ms"):
            out.append(f"| {k.replace('_ms', '').replace('_', ' ')} | {c[k]['p50']} ms | {c[k]['p95']} ms |")
        out += ["", c["note"] + ".", ""]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    if "--desktop" in sys.argv:
        desktop_part()
    if "--no-voice" not in sys.argv:
        voice_part()
    gate_part()
    router_part()
    res = ROOT / "eval/results"
    prev = res / "bench-fast-paths.json"
    if "--desktop" in sys.argv and prev.exists():
        pass
    elif prev.exists() and "capture" in json.loads(prev.read_text()).get("rows", {}):
        rows.setdefault("capture", json.loads(prev.read_text())["rows"]["capture"])     # kept from the last --desktop run
    (res / "bench-fast-paths.json").write_text(json.dumps({"when": time.strftime("%Y-%m-%d %H:%M"), "quick": QUICK, "rows": rows}, indent=1) + "\n")
    (res / "bench-fast-paths.md").write_text(markdown())
    print(markdown())
    os._exit(0)
