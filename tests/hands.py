"""The named actions (files, folders, text) on real apps in a private session, without a model.
Run: .venv/bin/python tests/hands.py"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, "" if cond else extra, flush=True)


sb = Sandbox("hd", 76, kind="wayland").start(fresh=True)
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    os.environ["TANDEM_DATA"] = str(sb.dir / "data")
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    H = sb.home
    dl, doc, pics = H / "Downloads", H / "Documents", H / "Pictures"
    for n in ("a one.jpg", "b.JPG", "c.png", "bill.pdf", "notes.txt"):
        (dl / n).write_text(n)
    for i in range(60):
        (pics / f"pic-{i:02}.jpg").write_text(str(i))
    (doc / "deep/er").mkdir(parents=True)
    (doc / "deep/er/speech.txt").write_text("hello\n")
    b = wayland.WaylandDesktop().start()

    class Script:
        model = "script"

        def __init__(self, acts): self.acts, self.calls, self.seen = list(acts), [], []
        def plan_checks(self, goal, files=None): return [], 0.0
        def judge(self, *a): return True, "", 0.0

        def decide(self, obs, img=None):
            self.seen.append(obs)
            return (self.acts.pop(0) if self.acts else {"action": "done", "summary": "end"}), 0.0, ""

    def run(goal, *acts, yes=False):
        br = Script(acts)
        ag = Agent(b, br, home=str(H), launcher=sb.launch, options=Options(), sandbox=True, on_confirm=lambda d, a: yes,
                   allowed_roots=[str(H / x) for x in ("Documents", "Downloads", "Desktop", "Pictures")])
        r = ag.run(goal)
        out = [str(s.get("outcome") or (s.get("gate") or {}).get("reason")) for s in r["steps_detail"] if s["action"]["action"] != "done"]
        return out, br, r

    A = lambda a, **k: {"action": a, **k}  # noqa: E731
    names = lambda d: sorted(p.name for p in d.iterdir())  # noqa: E731
    o, _, _ = run("make a folder Receipts in Documents and move the jpgs there", A("make_folder", path="~/Documents/Receipts"),
                  A("move_files", files=["~/Downloads/*.jpg"], to="~/Documents/Receipts"))
    check("folder made, pattern moved", names(doc / "Receipts") == ["a one.jpg", "b.JPG"] and names(dl) == ["bill.pdf", "c.png", "notes.txt"], o)
    o, _, _ = run("move the speech to the desktop", A("move_files", files=["speech.txt"], to="Desktop"))
    check("a bare name in a deep folder", (H / "Desktop/speech.txt").exists() and not (doc / "deep/er/speech.txt").exists(), o)
    o, _, _ = run("copy files from two folders", A("copy_files", files=["~/Downloads/bill.pdf", "~/Desktop/speech.txt"], to="~/Documents/deep"))
    check("two source folders, originals stay", {"bill.pdf", "speech.txt"} <= set(names(doc / "deep")) and (dl / "bill.pdf").exists(), o)
    o, _, _ = run("rename bill.pdf", A("rename_file", path="~/Downloads/bill.pdf", name="power bill 2026"))
    check("renamed, extension kept", "power bill 2026.pdf" in names(dl) and "bill.pdf" not in names(dl), o)
    o, _, _ = run("make a copy of notes.txt called notes-old.txt", A("copy_files", files=["~/Downloads/notes.txt"], to="~/Downloads/notes-old.txt"))
    check("copy under another name in the same folder", {"notes.txt", "notes-old.txt"} <= set(names(dl)) and len(names(dl)) == 4, (o, names(dl)))
    o, _, _ = run("move notes-old.txt to Documents as old.txt", A("move_files", files=["~/Downloads/notes-old.txt"], to="~/Documents/old.txt"))
    check("move and rename in one", (doc / "old.txt").exists() and not (dl / "notes-old.txt").exists(), o)
    o, _, _ = run("move pic-55 and pic-02 to Documents", A("move_files", files=["~/Pictures/pic-55.jpg", "~/Pictures/pic-02.jpg"], to="~/Documents"))
    check("files that need scrolling", (doc / "pic-55.jpg").exists() and (doc / "pic-02.jpg").exists() and len(names(pics)) == 58, o)
    o, _, _ = run("delete c.png", A("move_files", files=["~/Downloads/c.png"], to="trash"))
    check("trash", not (dl / "c.png").exists() and (H / ".local/share/Trash/files/c.png").exists(), o)
    (doc / "notes.txt").write_text("other")
    o, _, _ = run("move notes.txt to Documents", A("move_files", files=["~/Downloads/notes.txt"], to="~/Documents"))
    check("never overwrites", "already has" in o[0] and (doc / "notes.txt").read_text() == "other", o)
    o, _, _ = run("move it away", A("move_files", files=["/etc/hostname"], to="~/Documents"), A("make_folder", path="/tmp/xx"), A("rename_file", path="~/.bashrc", name="x"))
    check("outside the folders is blocked", all("outside" in x for x in o), o)

    f = doc / "house.txt"
    f.write_text("Guests\n\nWifi password (old): sun22\nWifi password: maple-88\nBins: green\n")
    op = A("open_app", app="text editor", text="~/Documents/house.txt")
    save = A("key", keys="ctrl+s")
    o, br, _ = run("remove the old wifi password line from house.txt and add a line", op, A("edit_text", old="Wifi password (old): sun22", new=""), A("append_text", text="Bye"), save)
    time.sleep(0.4)
    check("line removed, line added, saved", f.read_text() == "Guests\n\nWifi password: maple-88\nBins: green\nBye\n", (o, f.read_text()))
    check("the model sees the state of the file", "UNSAVED" in br.seen[2] and "Everything is saved" in br.seen[4], br.seen[2][-900:])
    f2 = doc / "letter.txt"
    f2.write_text("Dear Bob,\nthanks Bob! Bobby too.\n" + "x y z\n" * 900 + "Jonh\n")
    o, br, _ = run("in letter.txt change Bob to Alice everywhere and fix Jonh", A("open_app", app="text editor", text="~/Documents/letter.txt"),
                   A("edit_text", old="Bob", new="Alice", all=True), A("edit_text", old="jonh", new="John"), save)
    time.sleep(0.4)
    check("all places, whole words only, end of a long file", f2.read_text().startswith("Dear Alice,\nthanks Alice! Bobby too.") and f2.read_text().endswith("\nJohn\n"), o)
    f3 = doc / "app.ini"
    f3.write_text("port = 8080\ndebug = true\n")
    goal = "Open app.ini, change the port to 8081, then save it as a new file called app.local.ini. The original app.ini should stay as it is."
    o, _, _ = run(goal, A("open_app", app="text editor", text="~/Documents/app.ini"), A("edit_text", old="8080", new="8081"), save, A("save_as", path="~/Documents/app.local.ini"))
    check("original kept, copy saved", f3.read_text() == "port = 8080\ndebug = true\n" and (doc / "app.local.ini").read_text() == "port = 8081\ndebug = true\n" and "must stay" in o[2], o)
    o, _, r = run("write a list to ~/Desktop/list.txt", A("open_app", app="text editor"), A("type", text="eggs\nrice"), A("type", text="eggs\nrice"),
                  A("done", summary="x"), A("save_as", path="~/Desktop/list.txt"))
    check("typed once, not done before saving", (H / "Desktop/list.txt").exists() and (H / "Desktop/list.txt").read_text().strip() == "eggs\nrice" and "NOT done" in o[2], (o, r["status"]))
    o, _, _ = run("write a note to ~/Documents/new/plan.txt", A("write_file", path="~/Documents/new/plan.txt", text="Plan\n\n- milk\n- eggs"), A("write_file", path="~/Documents/new/plan.txt", text="Plan\n\n- milk\n- eggs\n- tea"), A("write_file", path="~/Documents/app.ini", text="x"))
    check("new file in one step; its own file again; never over an old one", (doc / "new/plan.txt").read_text().rstrip("\n") == "Plan\n\n- milk\n- eggs\n- tea"
          and "again" in o[1] and "exists already" in o[2] and f3.read_text() == "port = 8080\ndebug = true\n", o)
    o, _, _ = run("move bill to Documents", A("copy_files", files=["/home/someone/Downloads/notes.txt", "~/Downloads/*.xyz"], to="~/Desktop"), A("type", text="x"))
    check("move is not a copy, guessed home repaired, empty pattern skipped", (H / "Desktop/notes.txt").exists() and not (dl / "notes.txt").exists(), o)
    form = doc / "form.html"
    form.write_text("<!doctype html><title>Form</title><h1>Form</h1><form action=ok.html><label>Size <select name=s><option>Small<option>Medium<option disabled>Large (sold out)<option>Extra large</select></label>"
                    "<p><label>Month <select name=m>" + "".join(f"<option value={i}>{m}" for i, m in enumerate("January February March April May June July August September October November December".split())) +
                    "</select></label><p style='margin-top:1500px'><label>Colour <select name=c><option value=''>Choose a colour<option>Red<option>Dark blue<option>Blue</select></label> <button>Send</button></form>")
    sb.launch("browser", "file://" + str(form))
    time.sleep(5)
    import re as _re

    class Form(Script):
        def decide(self, obs, img=None):
            self.seen.append(obs)
            if not self.acts:
                return {"action": "done", "summary": "end"}, 0.0, ""
            want, act = self.acts.pop(0)
            ln = [x for x in obs.splitlines() if x.startswith("[") and want in x]
            i = int(ln[-1].split("]")[0][1:]) if ln else 0
            return (dict(act, ids=[i]) if act["action"] == "select" else dict(act, id=i)), 0.0, ""
    br = Form([("'Size'", A("click")), ("'Size'", A("choose", option="extra large")), ("'Month'", A("type", text="November")), ("'Colour'", A("choose", option="blue")),
               ("'Size'", A("choose", option="Huge")), ("'Month'", A("choose", option="March")), ("'Size'", A("select"))])
    ag = Agent(b, br, home=str(H), launcher=sb.launch, options=Options(), sandbox=True)
    r = ag.run("what is in the form?")
    vals = [(_re.search(r"'%s' value='([^']*)'" % n, br.seen[-1]) or [0, br.seen[-1][-900:]])[1] for n in ("Size", "Month", "Colour")]
    o = [s.get("outcome") for s in r["steps_detail"]]
    check("drop-downs by name, also out of view", vals == ["Extra large", "March", "Blue"] and "no single choice" in o[4] and "choose" in o[0] and "choose" in o[6], (vals, o))
    page = doc / "shop.html"
    cards = "".join(f"<h3>Shirt {i}</h3><p>${10 + i}.00</p><form method=get action=ok.html><label>Size <select name=s required><option value=''>Choose<option>Small<option>Medium</select></label> <button>Buy now</button></form>" for i in range(16))
    page.write_text("<!doctype html><title>Shop</title><h1>Shop</h1><form><label>Search term <input name=q required></label><button>Go</button></form>" + cards +
                    "<form action=ok.html><h3>News</h3><label>Email <input name=e required></label> <label><input type=checkbox name=p> Share my details with partners</label> <button>Subscribe</button></form>")
    (doc / "ok.html").write_text("<!doctype html><title>Fine</title><h1>Fine</h1>")
    asked = []

    class Shop(Script):
        def decide(self, obs, img=None):
            self.seen.append(obs)
            if not self.acts:
                return {"action": "done", "summary": "end"}, 0.0, ""
            want, act = self.acts.pop(0)
            ln = [x for x in obs.splitlines() if x.startswith("[") and want in x]
            return dict(act, id=int(ln[-1].split("]")[0][1:])) if ln else {"action": "ask", "question": want}, 0.0, ""
    sb.launch("browser", "file://" + str(page))
    time.sleep(5)
    br = Shop([("Email", A("type", text="a@b.example")), ("Share my", A("click")), ("'Subscribe'", A("click"))])
    ag = Agent(b, br, home=str(H), launcher=sb.launch, options=Options(), sandbox=True, on_confirm=lambda d, a: asked.append((d.category, d.reason)) or d.category == "send")
    r = ag.run("sign me up with a@b.example")
    check("the whole page is listed, buttons say what they belong to", "Shirt 15" in br.seen[0] and "belongs to: 'Shirt 15 | $25.00'" in br.seen[0] and "Small / Medium" in br.seen[0], br.seen[0][-1500:])
    check("field below the fold filled, other forms ignored, page sent", "Fine" in ag._front_title() if hasattr(ag, "_front_title") else False, [s.get("outcome") for s in r["steps_detail"]])
    check("consent box needs a yes, Subscribe is no payment", [c for c, _ in asked] == ["consent", "send"], asked)
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
