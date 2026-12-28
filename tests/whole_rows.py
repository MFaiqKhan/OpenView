"""Several separate rows and columns of a LibreOffice sheet are taken out in one go, real mouse and keys, no model. On a test desktop that is running:
    python tests/whole_rows.py
Walled: scripts/contained.sh -- .venv/bin/python tests/whole_rows.py --wall"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = next(p for p in (Path(__file__).resolve().parent.parent, Path(__file__).resolve().parent) if (p / "tandem").is_dir())
sys.path.insert(0, str(ROOT))
sb = None
if "--wall" in sys.argv:
    from tandem.sandbox import Sandbox
    sb = Sandbox("rows", 79, kind="wayland").start(fresh=True)
    os.environ.update(sb.env | sb.a11y_env())
    os.environ["TANDEM_DATA"] = str(sb.dir / "data")
    from tandem.backends.wayland import WaylandDesktop as Desktop
else:
    from tandem.backends.x11desktop import X11Desktop as Desktop
b = Desktop().start()
from tandem.agent import Agent, Options  # noqa: E402
from tandem.brain import Brain  # noqa: E402

home = Path(tempfile.mkdtemp())
book = home / "rows.csv"
book.write_text("Name,Town,Sum\n" + "".join(f"name{i},town{i},{i}\n" for i in range(2, 61)))
p = subprocess.Popen(["soffice", f"-env:UserInstallation=file://{home}/lo", "--norestore", "--nologo", "--calc", "--infilter=CSV:44,34,76,1", str(book)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
a = Agent(b, Brain(model="none"), home=str(home), options=Options(speed="fast"))
a._fresh("take out rows")
bad = 0


def ok(what, fine, more=""):
    global bad
    bad += not fine
    print("ok  " if fine else "BAD ", what, more, flush=True)


def sheet():
    a.observe([], "x", [], False)
    return next((e.value for e in a._elements.values() if e.value and "name3" in e.value), "")


def take_out(cells):
    t = time.time()
    print("     ", a.execute({"action": "select_cells", "range": cells}))
    print("     ", a.execute({"action": "key", "keys": "ctrl+minus"}))
    for _ in range(20):                            # several separate rows: LibreOffice asks, with "Delete entire row(s)" chosen
        a.observe([], "x", [], False)
        if yes := next((e for e in a._elements.values() if e.name == "OK" and "button" in e.role), None):
            chosen = [e.line() for e in a._elements.values() if "entire" in e.name.lower()]
            print("      asked:", chosen, a.execute({"action": "click", "id": yes.id}))
            break
        if ";" not in cells:
            break
        time.sleep(0.1)
    print(f"      {time.time() - t:.1f} s")
    time.sleep(0.7)


def has(text, word):
    return word in text.replace("|", " ").replace(",", " ").replace("'", " ").replace("=", " ").split()


try:
    t0 = time.time()
    while time.time() - t0 < 60 and not sheet():
        time.sleep(1)
    before = sheet()
    print(before[:300])
    ok("the sheet is read", has(before, "name5"))
    gone = (5, 7, 8, 10, 11, 12, 48)
    take_out("5:5; 7:8; 10:12; 48:48")
    after = sheet()
    ok("the rows are out", not any(has(after, f"name{i}") for i in gone))
    ok("the others are still there", all(has(after, f"name{i}") for i in (2, 3, 4, 6, 9, 13, 14)))
    take_out("B:B")
    after = sheet()
    ok("the column is out", not has(after, "town3") and has(after, "name3"))
finally:
    p.terminate()
print("ALL OK" if not bad else f"{bad} BAD")
b.stop()
if sb:
    sb.stop()
os._exit(bool(bad))
