"""A long website with an open calendar at its end, a drop-down that names no choices, and a slow command in a terminal. In a private headless KWin.
Run: scripts/contained.sh -- .venv/bin/python tests/long_page.py"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

sb = Sandbox("lp", 75, kind="wayland").start(fresh=True)
os.environ.update(sb.a11y_env())
os.environ["XDG_DATA_HOME"], os.environ["TANDEM_DATA"] = str(sb.home / ".local/share"), str(sb.dir / "data")
from tandem.backends.wayland import WaylandDesktop  # noqa: E402
b = WaylandDesktop().start()
from tandem import a11y  # noqa: E402
from tandem.agent import Agent, Options  # noqa: E402
from tests.fakes import FakeBrain  # noqa: E402

ok = []


def check(what, right, more=""):
    ok.append(bool(right))
    print(("PASS " if right else "FAIL ") + what + (f"  ({more})" if more != "" else ""), flush=True)


class Strong(FakeBrain):
    check_steers = False


cards = "".join(f"<li><h3>Hotel {i}</h3><p>A quiet place, number {i}</p><button>Save {i}</button><a href='#{i}'>Check availability {i}</a></li>" for i in range(150))
days = "".join(f"<button onclick=\"document.title='picked {d}'\">January {d}, 2027</button>" for d in range(1, 32))
page = Path(sb.home, "hotels.html")
page.write_text("<!doctype html><meta charset=utf-8><title>Hotels</title><h1>Hotels</h1>"
                "<div role=combobox tabindex=0 aria-label='Trip type' aria-expanded=false onclick=\"document.title='opened'\">Round trip</div>"
                f"<ul>{cards}</ul><div style='position:fixed;left:300px;top:120px;width:560px;background:#eee'>{days}</div>")
a = Agent(b, Strong([]), home=str(sb.home), launcher=sb.launch, options=Options(speed="fast"), sandbox=True)
a._fresh("pick a day")
a._rec = type("R", (), {"event": lambda *x, **k: None, "dir": None})()
for browser in [x for x in ("chrome", "firefox") if "terminal" not in sys.argv[1:]]:
    sb.launch(browser, page.as_uri())
    t = time.time()
    while time.time() - t < 40 and not any("Hotels" in (w["title"] or "") for w in b.windows()):
        time.sleep(0.5)
    time.sleep(4)
    b.focus_window("Hotels")
    time.sleep(1)
    t = time.time()
    a._see([], "pick a day", [])
    took, els = time.time() - t, list(a._elements.values())
    seen = [e for e in els if e.name.startswith("January ")]
    check(f"{browser}: all 31 days of the calendar are listed", len(seen) == 31, f"{len(seen)} of 31; {len(els)} things, {took:.2f} s")
    texts = [e.name for e in els if e.role in ("static", "paragraph") and e.name]
    check(f"{browser}: no text twice", len(texts) == len(set(texts)), sorted({t for t in texts if texts.count(t) > 1})[:4] or len(texts))
    box = next((e for e in els if e.role == "combo box" and "Trip" in e.name), None)
    check(f"{browser}: the drop-down is listed", box is not None)
    if box is not None:
        said = a.execute({"action": "click", "id": box.id})
        time.sleep(1)
        check(f"{browser}: a click opens it", any("opened" in (w["title"] or "") for w in b.windows()), said)
        a._see([], "pick a day", [])
    day = next((e for e in a._elements.values() if e.name == "January 23, 2027"), None)
    if day is not None:
        said = a.execute({"action": "click", "id": day.id})
        time.sleep(1)
        check(f"{browser}: the day can be clicked", any("picked 23" in (w["title"] or "") for w in b.windows()), said)
    for w in b.windows():
        b.close_window(w["id"])
    time.sleep(2)

print(a.execute({"action": "open_app", "app": "terminal"}))
time.sleep(2)
a._see([], "run it", [])
b.type_text("bash --norc")       # the user's own shell may be fish, which has other loops
b.key("Return")
time.sleep(1)
b.type_text("for i in 1 2 3 4 5 6 7 8 9 10 11 12; do echo line $i; sleep 1; done")
b.key("Return")
time.sleep(1)
a._see([], "run it", [])
from tandem import agent as am  # noqa: E402
front = b.active_window()
print("terminal:", a._front_kind(), front, "shell busy:", am.shell_busy(front.get("pid")))
t = time.time()
said = a.execute({"action": "wait"})
check("one wait step lasts until the command has ended", "has ended" in said and 8 < time.time() - t < 16, said)
b.type_text("sleep 6")
b.key("Return")
time.sleep(1)
a._see([], "run it", [])
t = time.time()
said = a.execute({"action": "watch", "until": "calm", "seconds": 40})
check("'calm' is not said while a silent command runs", 5 < time.time() - t < 15, said)
a._see([], "run it", [])
t = time.time()
said = a.execute({"action": "wait"})
check("at the prompt a wait is short", time.time() - t < 3, said)
b.stop()
sb.stop()
print(f"{sum(ok)} of {len(ok)}")
sys.exit(0 if all(ok) else 1)
