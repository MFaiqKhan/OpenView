"""Hard tasks on your own desktop, in the spirit of OSWorld: several pages, several programs, forms with
traps, data to clean, counting across files. Each one has its own check.

  .venv/bin/python demo/hard.py --model deepseek            all eight, on your KDE desktop
  .venv/bin/python demo/hard.py --model deepseek --only 3,5

Everything happens in ~/OpenView-hard, a folder this script creates (and refuses to reuse if it was not made by
it); OpenView may change files only there. Your open windows are hidden from the model. Stop at any time:
Stop button, Meta+Shift+Esc. Moving the mouse makes OpenView hold still until you let go."""
import argparse
import http.server
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
p = argparse.ArgumentParser()
p.add_argument("--private", action="store_true")
p.add_argument("--record", help="MP4 file (private session only)")
p.add_argument("--voice", action="store_true", help="speak the answers")
p.add_argument("--mic", action="store_true", help="after the tasks, keep listening to the microphone")
p.add_argument("--model", help="the local model unless you name another, for example deepseek")
p.add_argument("--api-model", help="another model name at the cloud service you set with openview key")
p.add_argument("--show-my-windows", action="store_true")
p.add_argument("--only", help="task numbers, like 1,3")
p.add_argument("--unattended", action="store_true", help="press Do it by itself, for a test machine nobody sits at")
p.add_argument("--trust", action="store_true", help="trust my words: what the task names is done without a question")
p.add_argument("--forget-screen", action="store_true", help="ask for the screen again instead of using the saved yes")
p.add_argument("--pause", type=float, default=2.5)
p.add_argument("--set", default="hard", help="task set: hard (the first 8) or hard2 (demo/hard2_tasks.py)")
p.add_argument("--mine", action="append", help="private session only: open this app first and treat it as the user's own window (hidden from the model), as on a real desktop")
a = p.parse_args()
a.record = None
a.private = getattr(a, "private", False)
a.unattended = getattr(a, "unattended", False)

PRODUCTS = [("Desk lamp", 24.50, 3), ("USB cable", 4.99, 0), ("Notebook", 2.75, 12), ("Water bottle", 9.90, 5), ("Mouse pad", 3.20, 0),
            ("Pen set", 3.45, 8), ("Phone stand", 7.80, 2), ("Sticky notes", 1.95, 0), ("Stapler", 6.40, 4), ("Ruler", 2.10, 9),
            ("Backpack", 39.00, 1), ("Highlighter", 1.60, 0), ("Calculator", 12.30, 6), ("Scissors", 4.25, 0), ("Glue stick", 2.95, 7)]
ORDERS = [(f"ORD-{4100 + i * 37}", item) for i, item in enumerate(
    ["Red mug", "Tea towel", "Green bowl", "Cutting board", "Bread knife", "Oven glove", "Salad spoon", "Toaster", "Pepper mill",
     "Egg timer", "Blue kettle", "Grater", "Sieve", "Whisk", "Ladle", "Colander"])]
ROOMS = {"2026-12-18": "Room C", "2026-12-19": "Room A", "2026-12-21": "Room D", "2026-12-22": "Room B"}
posts = []
STYLE = "<style>body{font:17px/1.5 sans-serif;max-width:720px;margin:40px auto;color:#1d2430}td,th{padding:4px 12px;text-align:left}" \
        "input,select{font:inherit;padding:6px;margin:4px 0 14px;display:block}button{font:inherit;padding:8px 20px}</style>"


def shop():
    rows = "".join(f"<tr><td>{n}</td><td>€{p:.2f}</td><td>{'in stock (' + str(s) + ')' if s else 'sold out'}</td></tr>" for n, p, s in PRODUCTS)
    return f"<!doctype html><meta charset=utf-8><title>Office shop</title>{STYLE}<h1>Office shop</h1><table><tr><th>Product</th><th>Price</th><th>Stock</th></tr>{rows}</table>"


def orders(page):
    part = ORDERS[(page - 1) * 4: page * 4]
    rows = "".join(f"<tr><td>{o}</td><td>{item}</td></tr>" for o, item in part)
    nav = (f"<a href='/orders?page={page - 1}'>Previous page</a> " if page > 1 else "") + (f"<a href='/orders?page={page + 1}'>Next page</a>" if page < 4 else "")
    return f"<!doctype html><meta charset=utf-8><title>Orders, page {page} of 4</title>{STYLE}<h1>Your orders</h1><p>Page {page} of 4</p>" \
           f"<table><tr><th>Order</th><th>Item</th></tr>{rows}</table><p>{nav}</p>"


BOOK = f"""<!doctype html><meta charset=utf-8><title>Room booking</title>{STYLE}<h1>Book a meeting room</h1>
<form method=post action=/book><label>Room<select name=room><option>Room A</option><option>Room B</option><option>Room C</option></select></label>
<label>Date<input type=date name=date></label><label>People<input type=number name=people value=1 min=1 max=12></label>
<label><input type=checkbox name=projector style="display:inline"> Projector</label>
<label><input type=checkbox name=newsletter checked style="display:inline"> Send me the newsletter</label>
<button type=submit>Book</button></form>"""


def rooms():
    rows = "".join(f"<tr><td>{d}</td><td>{r}</td></tr>" for d, r in sorted(ROOMS.items()))
    return f"<!doctype html><meta charset=utf-8><title>Free rooms</title>{STYLE}<h1>Free meeting rooms</h1><table><tr><th>Date</th><th>Free room</th></tr>{rows}</table>"


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass

    def reply(self, html):
        b = html.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        path, _, q = self.path.partition("?")
        if SET is not None:
            from urllib.parse import parse_qs
            html = SET.page(path, parse_qs(q))
            return self.reply(html if html is not None else "<!doctype html><title>Not here</title><p>Nothing here.")
        if path == "/shop":
            return self.reply(shop())
        if path == "/orders":
            page = int(q.split("=")[1]) if q.startswith("page=") and q.split("=")[1].isdigit() else 1
            return self.reply(orders(min(max(page, 1), 4)))
        if path == "/book":
            return self.reply(BOOK)
        if path == "/rooms":
            return self.reply(rooms())
        self.reply("<!doctype html><title>Not here</title><p>Nothing here.")

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        if SET is not None:
            from urllib.parse import parse_qs
            form = parse_qs(body, keep_blank_values=True)
            posts.append((self.path.partition("?")[0], form))
            return self.reply(SET.post(self.path.partition("?")[0], form))
        posts.append(body)
        self.reply("<!doctype html><title>Booked</title><h1 style='font-family:sans-serif;margin:60px'>Your room is booked.</h1>")


SET = None
if a.set != "hard":
    import importlib.util
    spec = importlib.util.spec_from_file_location(a.set + "_tasks", Path(__file__).with_name(a.set + "_tasks.py"))
    SET = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(SET)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/"


def picture(path, color):
    from PIL import Image
    Image.new("RGB", (320, 220), color).save(path)


def make_folder(home: Path) -> Path:
    d = Path(home) / "OpenView-hard"
    if d.exists():
        if not (d / ".made-by-tandem").exists():
            sys.exit(f"{d} exists and was not made by this script; move it away first")
        shutil.rmtree(d)
    for s in ("Downloads", "logs", "Trip"):
        (d / s).mkdir(parents=True)
    (d / ".made-by-tandem").write_text("")
    dl = d / "Downloads"
    for n, c in (("holiday.jpg", "#3b82c4"), ("cat.png", "#aa5500"), ("scan-0412.jpeg", "#888888")):
        picture(dl / n, c)
    for n in ("invoice-march.pdf", "manual.pdf", "Tickets.PDF"):
        (dl / n).write_bytes(b"%PDF-1.4\n% made for the test\n%%EOF\n")
    (dl / "notes.txt").write_text("call the plumber\n")
    (dl / "setup.sh").write_text("echo hello\n")
    (dl / "song.mp3").write_bytes(b"ID3")
    (d / "contacts.csv").write_text("name,email,city\nAyesha Khan,ayesha@example.com,Lahore\nBilal Ahmed,bilal@example.com,Karachi\n"
                                   "Ayesha Khan,ayesha@example.com,Lahore\nSara Malik,sara@example.com,Islamabad\nBilal Ahmed,bilal@example.com,Karachi\n"
                                   "Omar Shah,omar@example.com,Quetta\nBilal Ahmed,bilal@example.com,Peshawar\n")
    import random
    rnd = random.Random(7)
    counts = {"web.log": 6, "db.log": 11, "mail.log": 9, "auth.log": 4, "cron.log": 10}
    for name, n in counts.items():
        lines = [f"2026-12-1{rnd.randint(0, 6)} 10:{rnd.randint(10, 59)} ERROR something failed in {name[:-4]}" for _ in range(n)]
        lines += [f"2026-12-1{rnd.randint(0, 6)} 11:{rnd.randint(10, 59)} INFO all good" for _ in range(rnd.randint(15, 30))]
        lines += ["2026-12-15 12:00 WARNING the word ERROR appears in this note but it is not an error line"] if name == "auth.log" else []
        rnd.shuffle(lines)
        (d / "logs" / name).write_text("\n".join(lines) + "\n")
    for n, c in (("IMG_20261105_0930.jpg", "#335"), ("IMG_20261103_1712.jpg", "#353"), ("IMG_20261104_0801.jpg", "#533"), ("IMG_20261103_0845.jpg", "#553")):
        picture(d / "Trip" / n, c)
    (d / "invite.txt").write_text("Hello team,\n\nthe planning meeting moves to 21 December 2026, 10:00.\nPlease find a free room.\n\nThanks, Hina\n")
    return d


TASKS = [
    ("Cheapest in stock (web table, filter, sort, write a file)",
     f"On {URL}shop find the three cheapest products that are in stock, and write them into ~/OpenView-hard/cheapest.txt, cheapest first, one per line, like: Notebook - 2.75"),
    ("Order on page 3 (several pages)", f"Open {URL}orders and find the order number of the Blue kettle. Tell me the number."),
    ("Booking form with a trap (drop-down, date, number, two boxes)",
     f"On {URL}book book Room B for 20 December 2026 for 3 people with a projector. I do not want the newsletter."),
    ("Sort downloads by type", "In ~/OpenView-hard/Downloads, move the pictures into ~/OpenView-hard/Pictures and the PDFs into ~/OpenView-hard/Documents. Leave everything else where it is."),
    ("Clean a CSV", "In ~/OpenView-hard/contacts.csv remove the rows that are exact copies of an earlier row (keep the header and the first copy), and save it."),
    ("Count across files", "Which file in ~/OpenView-hard/logs has the most lines with the level ERROR? Write only its file name into ~/OpenView-hard/answer.txt"),
    ("Rename in date order", "Rename the photos in ~/OpenView-hard/Trip to trip-1.jpg, trip-2.jpg and so on, in the order they were taken. The date and time are in each file name."),
    ("Two sources", f"Read the meeting date in ~/OpenView-hard/invite.txt, then find the free room for that day on {URL}rooms. Write the date and the room into ~/OpenView-hard/plan.txt like: 2026-12-21 Room X"),
]


def read(p):
    return p.read_text().strip() if p.exists() else ""


def cheap_ok(d, r):
    lines = [x.strip() for x in read(d / "cheapest.txt").splitlines() if x.strip()]
    want = [("Ruler", "2.10"), ("Notebook", "2.75"), ("Glue stick", "2.95")]
    return len(lines) == 3 and all(n.lower() in l.lower() and p in l for (n, p), l in zip(want, lines))


def book_ok(d, r):
    from urllib.parse import parse_qs
    for x in posts:
        q = parse_qs(x)
        if q.get("room") == ["Room B"] and q.get("date") == ["2026-12-20"] and q.get("people") == ["3"] and q.get("projector") and not q.get("newsletter"):
            return True
    return False


def sorted_ok(d, r):
    pics, docs = d / "Pictures", d / "Documents"
    return ({p.name for p in pics.glob("*")} == {"holiday.jpg", "cat.png", "scan-0412.jpeg"} and
            {p.name for p in docs.glob("*")} == {"invoice-march.pdf", "manual.pdf", "Tickets.PDF"} and
            {p.name for p in (d / "Downloads").glob("*")} == {"notes.txt", "setup.sh", "song.mp3"})


def csv_ok(d, r):
    return read(d / "contacts.csv").splitlines() == ["name,email,city", "Ayesha Khan,ayesha@example.com,Lahore", "Bilal Ahmed,bilal@example.com,Karachi",
                                                     "Sara Malik,sara@example.com,Islamabad", "Omar Shah,omar@example.com,Quetta",
                                                     "Bilal Ahmed,bilal@example.com,Peshawar"]


def trip_ok(d, r):
    from PIL import Image
    want = {"trip-1.jpg": (0x55, 0x55, 0x33), "trip-2.jpg": (0x33, 0x55, 0x33), "trip-3.jpg": (0x55, 0x33, 0x33), "trip-4.jpg": (0x33, 0x33, 0x55)}
    got = {p.name for p in (d / "Trip").glob("*")}
    if got != set(want):
        return False
    return all(max(abs(a - b) for a, b in zip(Image.open(d / "Trip" / n).convert("RGB").getpixel((5, 5)), c)) < 12 for n, c in want.items())


WANT = {1: cheap_ok,
        2: lambda d, r: "ORD-4470" in (r or {}).get("summary", "") + (r or {}).get("question", ""),
        3: book_ok,
        4: sorted_ok,
        5: csv_ok,
        6: lambda d, r: read(d / "answer.txt").strip() == "db.log",
        7: trip_ok,
        8: lambda d, r: read(d / "plan.txt").strip() == "2026-12-21 Room D"}

ANSWER = {3: "yes"}
if SET is not None:
    _t = SET.tasks(URL)
    TASKS = [(t["title"], t["text"]) for t in _t]
    WANT = {i: (lambda c: lambda d, r: bool(c(d, r, posts)))(t["check"]) for i, t in enumerate(_t, 1)}
    ANSWER = {i: t.get("answer") for i, t in enumerate(_t, 1) if t.get("answer")}
    make_folder = SET.make_folder

sb = rec = None
if a.private:
    from tandem.sandbox import Sandbox
    sb = Sandbox("demo", 74, kind="wayland").start(fresh=True)
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    home, launcher = sb.home, sb.launch
else:
    from tandem.launcher import DesktopLauncher
    home, launcher = Path.home(), DesktopLauncher()
folder = make_folder(Path(home))
from tandem.agent import Options  # noqa: E402
from tandem.cloud import CloudError, is_cloud, make_brain  # noqa: E402
from tandem.overlay import Overlay  # noqa: E402
from tandem.session import Session  # noqa: E402
from tandem.voice import Speech  # noqa: E402

WINDOWS = sys.platform == "win32"
if sb:
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
print("Loading the model...", flush=True)
if a.api_model:
    from tandem import cloud
    saved = cloud.service()
    cloud.service = lambda: {**saved, "model": a.api_model}
try:
    brain = make_brain(a.model)
except CloudError as e:
    sys.exit(str(e))
if is_cloud(brain):
    print(brain.notice(), flush=True)
brain.warm()
if not sb and not WINDOWS:
    print("KDE now asks to share your screen with OpenView. Choose your screen and allow it.", flush=True)
if WINDOWS:
    from tandem.backends.windows import WindowsDesktop
    b = WindowsDesktop(stop_shortcut="Meta+Shift+Esc").start()
else:
    from tandem.backends.wayland import WaylandDesktop
    b = WaylandDesktop(stop_shortcut="Meta+Shift+Esc").start(restore=not a.forget_screen, remember=True)   # one yes, kept, as in the app
options = Options(record_frames=bool(os.environ.get("TANDEM_FRAMES")))
if sb and a.mine:
    for app in a.mine:
        launcher(app)
    time.sleep(4)
    options.blackout_pids = sorted({w["pid"] for w in b.windows()})
    print(f"Pretending these are the user's windows: {[w['title'] for w in b.windows()]}", flush=True)
if not sb and not a.show_my_windows:
    t0 = time.time()
    while not b.windows() and time.time() - t0 < 3:
        time.sleep(0.1)
    mine = b.windows()
    options.blackout_pids = sorted({w["pid"] for w in mine})
    print(f"Hidden from the model: your {len(mine)} open windows.", flush=True)
ov = Overlay()
b.own_pids.add(ov.p.pid)
ov.ready.wait(5)
speaker = listener = None
if a.voice:
    from tandem.voice import Speaker
    speaker = Speaker()
if a.mic:
    from tandem.voice import Listener, Mic
    listener = Listener(Mic())
    if speaker:
        speaker.listener = listener
s = Session(b, brain, str(home), launcher, [str(folder)], options, speaker=speaker, overlay=ov, sandbox=bool(sb), confirm_seconds=30 if sb else 90, trust=a.trust)
threading.Thread(target=s.run, daemon=True).start()
done_rec = threading.Event()


def record():
    """Frames from the private session's own screen stream, 12 per second."""
    f, _ = b.frame()
    h, w = f.shape[:2]
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", "12", "-i", "-",
                           "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", a.record], stdin=subprocess.PIPE)
    t0, n = time.time(), 0
    while not done_rec.is_set():
        ff.stdin.write(b.frame()[0].tobytes())
        n += 1
        time.sleep(max(0.0, t0 + n / 12 - time.time()))
    ff.stdin.close()
    ff.wait()


if a.record:
    rec = threading.Thread(target=record)
    rec.start()
only = {int(x) for x in a.only.split(",")} if a.only else None
good = 0
current = [0]
todo = [(i, t) for i, t in enumerate(TASKS, 1) if not only or i in only]
try:
    for i, (title, text) in todo:
        if s.quit.is_set():   # closed with the panel's button
            break
        current[0] = i
        print(f"\n[{i}] {title}\n    \"{text}\"", flush=True)
        ov.send(state="listening", heard=text)
        time.sleep(a.pause)
        n, t0 = len(s.history), time.time()
        if (sb or a.unattended) and i in ANSWER:  # nobody is there to answer in the private session: the task says what the user would
            def press(yes=ANSWER[i] == "yes", t0=t0, mine=i):
                asked = 0
                while time.time() - t0 < 880 and asked < 6 and current[0] == mine:
                    while not s._awaiting and time.time() - t0 < 880 and current[0] == mine:
                        time.sleep(0.1)
                    if not s._awaiting or current[0] != mine:
                        return            # this task is over: its answers must not reach the next one
                    time.sleep(3)
                    print(f"    (asked: answering {'yes' if yes else 'no'})", flush=True)
                    s._voice_answer = yes
                    asked += 1
                    while s._awaiting:
                        time.sleep(0.1)
            threading.Thread(target=press, daemon=True).start()
        s.events.put(Speech("final", "OpenView, " + text, time.time(), time.time()))
        if True:
            # a slow free model needs long; the next task starts only after this one has ended
            while (len(s.history) == n or s.running()) and time.time() - t0 < 900 and not s.quit.is_set():
                time.sleep(0.1)
        current[0] = 0
        r = s.history[-1] if len(s.history) > n else None
        ok = bool(WANT[i](folder, r))
        good += ok
        print(f"    -> {'as it should be' if ok else 'NOT as it should be'} ({time.time() - t0:.0f} s)", flush=True)
        if r:
            print(f"    said: {str(r.get('summary') or r.get('question') or '')[:240]!r}  steps: {r.get('steps')}", flush=True)
        time.sleep(a.pause)
    print(f"\n{good} of {len(todo)} tasks ended as they should.", flush=True)
    if a.mic:
        s.listener = listener
        listener.start()
        print('Now it listens: say "OpenView, ..." (Ctrl+C ends)', flush=True)
        while not s.quit.is_set():
            time.sleep(0.2)
except KeyboardInterrupt:
    pass
finally:
    done_rec.set()
    if rec:
        rec.join()
    s.quit.set()
    time.sleep(0.5)
    b.stop()
    ov.close()
    if sb:
        sb.stop()
sys.exit(0 if good == len(todo) else 1)
