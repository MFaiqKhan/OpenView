"""Live test, inside a private headless KWin: OpenView notices that someone types, but not its own typing,
not a terminal printing, and not a page filling itself in.
Run: scripts/contained.sh -- .venv/bin/python tests/typing_watch.py"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

sb = Sandbox("typing", 72, kind="wayland").start(fresh=True)
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop(stop_shortcut=None).start()
    check("the watch runs", b.typing is not None and b.typing.ok)
    sb.launch("mousepad")
    time.sleep(3)

    t = time.time()
    b.hands_busy(True)
    b.type_text("OpenView writes this line\n")
    b.hands_busy(False)
    time.sleep(1.5)
    check("OpenView's own typing is not the user's", not b.user_moved_since(t))

    time.sleep(1.0)
    t = time.time()
    b.type_text("the user types here")           # the same keys, but nobody said OpenView is acting
    time.sleep(1.0)
    check("someone else's typing is noticed", b.user_moved_since(t))
    time.sleep(2.5)
    check("two seconds after the typing stops it is quiet again", not b.user_moved_since(time.time() - 2.0))

    sb.launch("terminal")
    time.sleep(3)
    b.hands_busy(True)
    b.type_text("for i in $(seq 1 40); do echo line $i; sleep 0.05; done\n")
    b.hands_busy(False)
    time.sleep(1.0)
    t = time.time()
    time.sleep(2.5)                               # the loop prints for two seconds
    check("a terminal printing is not typing", not b.user_moved_since(t))

    page = sb.home / "grow.html"
    page.write_text("<!doctype html><title>grow</title><p id=p></p><script>let n=0;setInterval(()=>{"
                    "document.getElementById('p').textContent+=' more text '+(n++)},100)</script>")
    sb.launch("browser", page.as_uri())
    time.sleep(6)
    t = time.time()
    time.sleep(2.5)
    check("a page filling itself in is not typing", not b.user_moved_since(t))
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)} of {len(ok)} checks passed", flush=True)
sys.exit(0 if all(ok) else 1)
