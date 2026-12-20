"""A rich text box like X's post box (an editable area, not an <input>) in Chrome, in a private session, without a model.
Checks: the box is listed as a field, replacing its text works, an em dash arrives, "Add post" is not asked about.
Run: .venv/bin/python tests/rich_text.py"""
import http.server
import os
import re
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, "" if cond else extra, flush=True)


PAGE = """<!doctype html><meta charset=utf-8><title>Compose post</title>
<body style="margin:60px;font:18px sans-serif">
<div id=box contenteditable=true role=textbox aria-multiline=true aria-label="Post text"
 style="border:1px solid #888;min-height:120px;width:600px;padding:8px"><div>built something i use. OpenView  an old version</div><div>second line</div></div>
<p><button onclick="document.title='added'">Add post</button> <button onclick="document.title='posted'">Post all</button>
""".encode()

NEW = "built something i use. OpenView \u2014 an open-source voice agent, caf\u00e9 test."


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE)


sb = Sandbox("rt", 78, kind="wayland").start(fresh=True)
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    os.environ["TANDEM_DATA"] = str(sb.dir / "data")
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    b = wayland.WaylandDesktop().start()
    sb.launch("chrome", f"http://127.0.0.1:{srv.server_address[1]}/", "--window-size=900,600")
    t0 = time.time()
    box = None
    while box is None and time.time() - t0 < 40:
        time.sleep(0.5)
        box = next((e for e in b.snapshot() if e.name == "Post text"), None)
    check("the rich text box is listed as a text field", box is not None and box.role == "entry" and "rich text" in box.states,
          box and (box.role, box.states))
    if box is not None:
        check("its text is its value, line by line", (box.value or "") == "built something i use. OpenView an old version\nsecond line", repr(box.value))

    def ids(obs):
        return {m.group(2): int(m.group(1)) for m in re.finditer(r"\[(\d+)\] [a-z ]+? '([^']+)'", obs)}

    class Script:
        model = "script"

        def __init__(self):
            self.n, self.outcomes = 0, []

        def plan_checks(self, goal, files=None):
            return [], 0.0

        def judge(self, *a):
            return True, "", 0.0

        def decide(self, obs, img=None):
            self.n += 1
            m = ids(obs)
            if self.n == 1:
                return {"action": "key", "keys": "ctrl+a"}, 0.0, ""
            if self.n == 2:
                return {"action": "type", "id": m.get("Post text"), "text": NEW}, 0.0, ""
            if self.n == 3:
                return {"action": "click", "id": m.get("Add post"), "effect": "sends"}, 0.0, ""
            return {"action": "done", "summary": "end"}, 0.0, ""

    asked = []
    br = Script()
    ag = Agent(b, br, home=str(sb.home), launcher=sb.launch, options=Options(), sandbox=True,
               on_confirm=lambda d, a: asked.append((d.category, d.reason)) or False)
    res = ag.run("In the post box write my post, then add another post")
    outs = [x.get("outcome") for x in getattr(ag, "steps", [])] if hasattr(ag, "steps") else []
    time.sleep(0.5)
    box = next((e for e in b.snapshot() if e.name == "Post text"), None)
    got = (box.value or "").strip() if box else None
    check("the old text was replaced, not added to", got == NEW, repr(got))
    check("the em dash and the \u00e9 arrived in Chrome", got is not None and "\u2014" in got and "caf\u00e9" in got, repr(got))
    check("'Add post' was not asked about", not any("Add post" in r for _, r in asked), asked)
    check("'Add post' was clicked", (b.active_window() or {}).get("title", "").startswith("added"), (b.active_window() or {}).get("title"))
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
