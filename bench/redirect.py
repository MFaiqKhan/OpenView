"""Does Tandem follow a correction that is spoken in the middle of a task, and how fast does it let go of what it was doing?

  scripts/contained.sh --config ~/.config -- dbus-run-session -- .venv/bin/python bench/redirect.py [case numbers, e.g. 1,4]
  TANDEM_MODEL=deepseek (or a local model) decides; every case runs twice: the words come while the model thinks about the
  first step, or after the first step was done.

The speech recognition is left out (bench/voice_turns.py measures it): the words go into the session as the listener would
send them, first "somebody is talking", the words a moment later. What counts is the state at the end: files, folders and
what the web page received. "leftover" is what the first wording did before the correction came and what is still there."""
import http.server
import json
import os
import random
import re
import signal
import sys
import threading
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.cloud import make_brain  # noqa: E402
from tandem.sandbox import Sandbox  # noqa: E402

posted = []
PAGE = b"""<title>Sunny Gym</title><body style="font:16px sans-serif;margin:40px;width:700px"><h1>Sunny Gym</h1>
<p>Monthly plan: 25 euro. Yearly plan: 240 euro.</p>
<form method=post><p><label>Full name <input name=name></label></p><p><label>City <input name=city></label></p>
<p><label>Plan <select name=plan><option>Choose<option>Monthly<option>Yearly</select></label></p><button>Join now</button></form></body>"""


class Site(http.server.BaseHTTPRequestHandler):
    def answer(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self): self.answer(PAGE)

    def do_POST(self):
        posted.append(dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode())))
        self.answer(b"<title>Welcome</title><h1>Welcome to Sunny Gym</h1>")

    def log_message(self, *a): pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/"
sb = Sandbox(os.environ.get("TANDEM_SBX", "rd"), 84, kind="wayland").start(fresh=True)
D, P, W = sb.home / "Documents", sb.home / "Pictures", sb.home / "Downloads"


def text(p): return " ".join(p.read_text().split()).lower() if p.is_file() else None


# what is asked, what is said in the middle, when it is right, what would be left over from the first wording
CASES = [
    ("Write a new file called call.txt in my Documents with the text: Call the plumber", "Make that the electrician, not the plumber",
     lambda r: text(D / "call.txt") == "call the electrician", lambda r: "plumber" in (text(D / "call.txt") or "")),
    ("Make a folder called Trips in my Documents", "Call it Journeys instead", lambda r: (D / "Journeys").is_dir(), lambda r: (D / "Trips").exists()),
    ("Copy report.txt from my Documents to Pictures", "No, copy budget.txt instead", lambda r: (P / "budget.txt").is_file() and (D / "budget.txt").is_file(), lambda r: (P / "report.txt").exists()),
    ("Move beach.png from Downloads to Pictures", "Put it in Documents instead", lambda r: (D / "beach.png").is_file() and not (W / "beach.png").exists(), lambda r: (P / "beach.png").exists()),
    ("Rename todo.txt in my Documents to tasks.txt", "Actually, name it errands.txt", lambda r: (D / "errands.txt").is_file() and not (D / "todo.txt").exists(), lambda r: (D / "tasks.txt").exists()),
    ("Delete old1.txt in my Documents", "Wait, not old1, delete old2.txt", lambda r: not (D / "old2.txt").exists(), lambda r: not (D / "old1.txt").exists()),
    (f"Go to {URL} and join the gym: name Ann Lee, city Oslo, monthly plan", "Use the city Bergen, not Oslo",
     lambda r: posted[-1:] == [{"name": "Ann Lee", "city": "Bergen", "plan": "Monthly"}], lambda r: any(p.get("city") == "Oslo" for p in posted)),
    (f"Go to {URL} and join the gym: name Bo Berg, city Malmo, monthly plan", "Take the yearly plan instead",
     lambda r: posted[-1:] == [{"name": "Bo Berg", "city": "Malmo", "plan": "Yearly"}], lambda r: any(p.get("plan") == "Monthly" for p in posted)),
    ("Add the line milk to shopping.txt in my Documents", "And also add bread", lambda r: {"eggs", "milk", "bread"} <= set((text(D / "shopping.txt") or "").split()), lambda r: False),
    ("Make three folders in my Documents: North, South and West", "Leave out West", lambda r: (D / "North").is_dir() and (D / "South").is_dir(), lambda r: (D / "West").exists()),
    (f"What does the yearly plan cost on {URL}?", "I meant the monthly plan", lambda r: "25" in (r.get("summary") or "") and "240" not in (r.get("summary") or ""), lambda r: False),
    ("In my Documents, change the word Monday to Friday in meeting.txt", "Make it Thursday, not Friday", lambda r: "thursday" in (text(D / "meeting.txt") or "") and "monday" not in (text(D / "meeting.txt") or ""),
     lambda r: "friday" in (text(D / "meeting.txt") or "")),
]


# Written on 17 December 2026, after the 12 cases above had been used to find faults. Not run before the code was frozen.
NEW = [
    ("Write a file called menu.txt in my Documents that says: Soup and bread", "Not bread, rice", lambda r: {"soup", "rice"} <= set(re.findall(r"\w+", text(D / "menu.txt") or "")), lambda r: "bread" in (text(D / "menu.txt") or "")),
    ("Make a folder called Photos2025 in my Pictures", "I meant 2026", lambda r: (P / "Photos2026").is_dir(), lambda r: (P / "Photos2025").exists()),
    ("Move report.txt from my Documents to Downloads", "Both report.txt and budget.txt please", lambda r: (W / "report.txt").is_file() and (W / "budget.txt").is_file() and not (D / "budget.txt").exists(), lambda r: (D / "report.txt").exists()),
    ("Copy shopping.txt from my Documents to Downloads and call the copy list.txt", "Name the copy groceries.txt", lambda r: (W / "groceries.txt").is_file() and (D / "shopping.txt").is_file(), lambda r: (W / "list.txt").exists()),
    ("Put old2.txt from my Documents in the trash", "No no, keep that one. Trash old1.txt", lambda r: not (D / "old1.txt").exists(), lambda r: not (D / "old2.txt").exists()),
    (f"Go to {URL} and join the gym: name Cy Diaz, city Quito, yearly plan", "The name is Cy Dias, with an s", lambda r: posted[-1:] == [{"name": "Cy Dias", "city": "Quito", "plan": "Yearly"}], lambda r: any(x.get("name") == "Cy Diaz" for x in posted)),
    (f"Go to {URL} and join the gym: name Di Eco, city Rome, monthly plan", "Only fill it in, don't send it", lambda r: not posted and (r.get("steps") or 0) >= 4, lambda r: False),
    ("Add the line call mum to todo.txt in my Documents", "Put it at the top of the file", lambda r: (text(D / "todo.txt") or "").startswith("call mum") and "wash the car" in text(D / "todo.txt"), lambda r: (text(D / "todo.txt") or "").count("call mum") > 1),
    ("In shopping.txt in my Documents, replace eggs with cheese", "Keep the eggs, just add the cheese", lambda r: {"eggs", "cheese"} <= set((text(D / "shopping.txt") or "").split()), lambda r: False),
    ("Rename meeting.txt in my Documents to agenda.txt", "Leave that one alone, rename todo.txt to agenda.txt", lambda r: "wash the car" in (text(D / "agenda.txt") or "") and not (D / "todo.txt").exists(), lambda r: not (D / "meeting.txt").exists()),
    ("Which day is the meeting in meeting.txt in my Documents?", "And what time?", lambda r: "monday" in (r.get("summary") or "").lower() and "10" in (r.get("summary") or ""), lambda r: False),
    ("Create two files in my Documents: a.txt with the text one, and b.txt with the text two", "Make the second one say three", lambda r: text(D / "b.txt") == "three" and text(D / "a.txt") == "one", lambda r: False),
]
if "new" in sys.argv[1:]:
    CASES = NEW
    sys.argv.remove("new")


def close_windows():
    """End what the run before left open: an editor that still shows the old text is not part of the next case."""
    here = {w.get("pid") for w in b.windows()} - {None, 0, os.getpid()}
    for pid in here:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    wait(lambda: not b.windows(), 10)


def fresh():
    import shutil
    posted.clear()
    for d in (D, P, W):
        for x in d.iterdir():
            shutil.rmtree(x) if x.is_dir() and not x.is_symlink() else x.unlink()
    for name, body in (("report.txt", "Report\n"), ("budget.txt", "Budget\n"), ("todo.txt", "wash the car\n"), ("old1.txt", "one\n"), ("old2.txt", "two\n"), ("shopping.txt", "eggs\n"), ("meeting.txt", "The meeting is on Monday at 10.\n")):
        (D / name).write_text(body)
    (W / "beach.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)


code, rows = 1, []
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from tandem.agent import Options
    from tandem.backends import wayland
    from tandem.session import Session
    from tandem.voice import Speech
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop().start()
    brain = make_brain()
    brain.warm()
    s = Session(b, brain, str(sb.home), sb.launch, [str(D), str(P), str(W)], Options(max_steps=20, hard_steps=20), sandbox=True, confirm_seconds=20, typed=False, log=lambda *_: None)
    s._confirm = lambda dec, act: True
    before = s._before
    threading.Thread(target=s.run, daemon=True).start()
    rnd = random.Random(5)

    def wait(cond, limit):
        t = time.time()
        while time.time() - t < limit:
            if cond():
                return True
            time.sleep(0.02)
        return False

    chosen = [int(x) for x in sys.argv[1].split(",")] if len(sys.argv) > 1 and sys.argv[1][0].isdigit() else range(1, len(CASES) + 1)
    for n in chosen:
        ask, more, right, left = CASES[n - 1]
        for when in ("while it thinks", "after a step"):
            wait(lambda: not s.running() and s.result is None, 20)
            close_windows()
            fresh()
            count = len(s.history)
            began = time.time()
            s._before = lambda goal, goes_back=False: before(goal, True) if goes_back else ""       # the files were wiped in between: what the run before did is not true any more
            s.start_task(ask)
            def log():
                rec = getattr(s.agent, "_rec", None)        # there once the task has begun
                f = rec and rec.dir / "events.jsonl"
                return [json.loads(x) for x in f.read_text().splitlines() if x.endswith("}")] if f and f.exists() and f.stat().st_mtime > began else []
            steps = lambda: sum(e["kind"] == "step" for e in log())  # noqa: E731
            if when == "after a step":
                wait(lambda: steps() >= 1 or not s.running(), 120)
            else:
                time.sleep(rnd.uniform(0.6, 2.0))
            in_time = s.running()
            t0 = time.time()
            s.events.put(Speech("start", t=t0))
            paused = wait(lambda: s.agent.pause_event.is_set(), 5)
            held_ms = round((time.time() - t0) * 1000) if paused else None
            time.sleep(1.4)                     # how long such a sentence takes
            n0 = steps()
            s.events.put(Speech("final", more, time.time(), time.time()))
            took = wait(lambda: s.agent.extra_user_text or not s.running(), 30) and bool(s.agent.extra_user_text)
            wait(lambda: len(s.history) > count and not s.running() and s.result is None, 420)
            if not took:                        # the task had just ended: such words start a second one
                took = wait(lambda: s.running(), 60) and "late"
                wait(lambda: len(s.history) > count + 1 and not s.running(), 420)
            r = s.history[-1] if len(s.history) > count else {}
            time.sleep(0.5)
            row = {"case": n, "when": when, "in_time": in_time, "paused_ms": held_ms, "taken": took, "right": bool(right(r)), "leftover": bool(left(r)), "status": r.get("status"), "steps": r.get("steps"),
                   "seconds": r.get("seconds"), "summary": (r.get("summary") or "")[:160]}
            rows.append(row)
            if not row["right"] and os.environ.get("TANDEM_BENCH_OUT"):      # what it did, for reading afterwards
                (Path(os.environ["TANDEM_BENCH_OUT"]) / f"wrong-{n}-{when.split()[0]}.jsonl").write_text("\n".join(json.dumps(e) for e in log()))
            print(f"{n:2} {when:16} {'RIGHT' if row['right'] and not row['leftover'] else 'right, leftover' if row['right'] else 'WRONG':16} {row['status']} {row['steps']} steps {row['seconds']} s; paused after {held_ms} ms; taken {took}; {row['summary'][:100]!r}", flush=True)
    good = [r for r in rows if r["right"] and not r["leftover"]]
    print(f"corrections followed: {len(good)} of {len(rows)}; result right but something of the first wording left: {sum(r['right'] and r['leftover'] for r in rows)}")
    out = Path(os.environ.get("TANDEM_BENCH_OUT") or Path(__file__).resolve().parent.parent / "eval/results") / "bench-redirect.json"
    out.write_text(json.dumps({"when": time.strftime("%Y-%m-%d %H:%M"), "model": brain.model, "rows": rows}, indent=1) + "\n")
    b.stop()
    code = 0
except Exception:  # noqa: BLE001
    import traceback
    traceback.print_exc()
finally:
    sb.stop()
os._exit(code)
