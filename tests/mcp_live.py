"""Live test, inside a private headless KWin, with no model: the MCP server on a real window and the real island.
A client's click on "Send" waits for the island; nothing the client does answers it; the user's key does.
Run: scripts/contained.sh -- .venv/bin/python tests/mcp_live.py"""
import os
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

sb = Sandbox("mcplive", 77, kind="wayland").start(fresh=True)
ok = []
APP = r'''
import sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
out = sys.argv[1]
w = Gtk.Window(title="Mail - Compose")
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20, margin=40)
for n in ("Send", "Next page"):
    b = Gtk.Button(label=n)
    b.connect("clicked", lambda _b, n=n: open(out, "a").write("clicked:" + n + "\n"))
    box.pack_start(b, False, False, 0)
w.add(box)
w.set_default_size(600, 400)
w.show_all()
Gtk.main()
'''


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


def text(r):
    return "\n".join(c["text"] for c in r["content"] if c["type"] == "text")


try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    os.environ["XDG_CONFIG_HOME"] = str(sb.home / ".config")
    os.environ["TANDEM_DATA"] = str(sb.dir / "data")
    from tandem import mcp
    from tandem.agent import Options
    from tandem.backends import wayland
    from tandem.brain import NoModel
    from tandem.overlay import Overlay
    from tandem.session import Session
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop(stop_shortcut="Meta+Shift+Esc").start()
    log = sb.dir / "app.txt"
    log.write_text("")
    (sb.dir / "app.py").write_text(APP)
    subprocess.Popen([sys.executable, str(sb.dir / "app.py"), str(log)], env=sb.app_env("gtk"), cwd=sb.home,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    t0 = time.time()
    while time.time() - t0 < 8 and not any("Compose" in (w["title"] or "") for w in b.windows()):
        time.sleep(0.2)
    time.sleep(1.0)
    ov = Overlay()
    b.add_overlay(ov.p.pid)
    ov.ready.wait(5)
    docs = sb.home / "Documents"
    o = Options(mode="drive")
    s = Session(b, NoModel(), str(sb.home), sb.launch, [str(docs)], o, overlay=ov, confirm_seconds=20, log=lambda t: None)
    stop = threading.Event()
    threading.Thread(target=s.run, kwargs={"until": stop.is_set}, daemon=True).start()
    desk = types.SimpleNamespace(session=s, backend=b, brain=s.brain, home=str(sb.home), roots=[str(docs)], options=o,
                                 launcher=sb.launch, overlay=ov, close=stop.set)
    server = mcp.Server(lambda: desk, log=lambda t: None)

    def call(name, **args):
        return server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})["result"]

    r = call("observe_screen", include_screenshot=True)
    seen = text(r)
    check("observe_screen lists the window in front", "Send" in seen and "Next page" in seen, seen[:600])
    check("and its masked picture", any(c["type"] == "image" for c in r["content"]))
    send = next(int(ln.split("]")[0].lstrip("[").strip()) for ln in seen.splitlines() if "'Send'" in ln and ln.lstrip().startswith("["))
    nxt = next(int(ln.split("]")[0].lstrip("[").strip()) for ln in seen.splitlines() if "'Next page'" in ln and ln.lstrip().startswith("["))

    r = call("execute_action", action={"action": "click", "id": nxt})
    time.sleep(0.5)
    check("a harmless click is done at once", "clicked:Next page" in log.read_text() and not r["isError"], text(r))

    call("observe_screen")
    res = {}
    th = threading.Thread(target=lambda: res.update(r=call("execute_action", action={"action": "click", "id": send})))
    th.start()
    t0 = time.time()
    while not s._awaiting and time.time() - t0 < 5:
        time.sleep(0.05)
    check("a click on Send waits for the island", s._awaiting and ov.layout.get("yes"), ov.layout)
    # what a second client (or a hijacked one) might try meanwhile
    other = mcp.Server(lambda: desk, log=lambda t: None)
    tries = [other.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": n, "arguments": a}})["result"]
             for n, a in (("run_task", {"task": "yes"}), ("execute_action", {"action": {"action": "key", "keys": "meta+shift+return"}}))]
    time.sleep(0.5)
    check("nothing a client sends answers it", all(t["isError"] for t in tries) and s._awaiting and "clicked:Send" not in log.read_text(),
          [text(t)[:80] for t in tries])
    b.key("super+shift+Return")             # the user's own key (a KWin shortcut, like a hand on the keyboard)
    th.join(10)
    time.sleep(0.5)
    check("the user's key lets it through", "clicked:Send" in log.read_text() and res.get("r") and not res["r"]["isError"],
          text(res["r"]) if res.get("r") else res)
    stop.set()
    time.sleep(0.3)
    ov.close()
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed", flush=True)
sys.exit(0 if all(ok) else 1)
