"""Lists typed into a text box that continues them by itself, as GitHub's does, in real browsers behind the wall, without a model.
Run: .venv/bin/python tests/list_typing.py [firefox] [chrome]"""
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


PAGE = """<!doctype html><meta charset=utf-8><title>New release</title><body style="margin:40px;font:16px sans-serif">
<label>Release notes<br><textarea id=t rows=20 cols=80></textarea></label>
<script>
t.addEventListener('keydown', e => {
  if (e.key != 'Enter') return
  const at = t.selectionStart, line = t.value.slice(0, at).split('\\n').pop(), m = line.match(/^(\\s*)([-*]|\\d+\\.) (.*)/)
  if (!m) return
  e.preventDefault()
  if (!m[3].trim()) { t.setRangeText('', at - line.length, at, 'end'); return }
  const next = /\\d/.test(m[2]) ? parseInt(m[2]) + 1 + '.' : m[2]
  t.setRangeText('\\n' + m[1] + next + ' ', at, at, 'end')
})
</script>""".encode()
TEXT = "**Less waiting**\n- After a task: 30 s before, 0.04 s now\n- Reading a page: 278 ms before, 67 ms now\n- A plain command: 0.92 s before, 0.33 s now\n**Your page stays covered.** " + "Words that make it long. " * 20 + \
    "\n\n1. first\n2. second\n\nThe end, caf\u00e9 \u2014 bye"

sb = Sandbox("lt", 79, kind="wayland").start(fresh=True)
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"], os.environ["TANDEM_DATA"] = str(sb.home / ".local/share"), str(sb.dir / "data")
    import http.server

    from tandem import a11y
    from tandem.agent import Agent, Options
    from tandem.backends import wayland
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"

    class Page(http.server.BaseHTTPRequestHandler):
        def log_message(self, *x): pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(PAGE)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    b = wayland.WaylandDesktop().start()

    class Script:
        model, check_steers = "script", False
        acts, said = [], []

        def plan_checks(self, goal, files=None): return [], 0.0
        def judge(self, *x): return True, "", 0.0

        def decide(self, obs, img=None):
            m = re.search(r"\[(\d+)\] \w+(?: \w+)? 'Release notes", obs)
            return ({**self.acts.pop(0), "id": int(m[1])} if self.acts and m else {"action": "done", "summary": "end"}), 0.0, ""

    def do(**act):
        Script.acts = [{"action": "type", **act}]
        r = Agent(b, Script(), home=str(sb.home), launcher=sb.launch, options=Options(done_check=False), sandbox=True).run("write the release notes into the box on the page")
        return " / ".join(str(x.get("outcome") or x.get("gate")) for x in r["steps_detail"])
    for browser in [x for x in sys.argv[1:] if x in ("firefox", "chrome")] or ["firefox", "chrome"]:
        sb.launch(browser, f"http://127.0.0.1:{srv.server_address[1]}/?{browser}", *(["--simulate-outdated-no-au=Tue, 31 Dec 2099 23:59:59 GMT"] if browser == "chrome" else []))      # an old Chrome opens a page about itself after a while
        t0, box = time.time(), None
        while time.time() - t0 < 40 and (box is None or browser not in (b.active_window() or {}).get("app", "").lower()):
            time.sleep(0.5)
            box = next((e for e in b.snapshot() if e.name.startswith("Release notes") and e.role in ("entry", "text")), None)
        if box is None:
            check(f"{browser}: the box is listed", False, [e.line() for e in b.snapshot()][:20])
            continue
        t = time.time()
        said = do(text=TEXT)
        time.sleep(0.5)
        box = next((e for e in b.snapshot() if e.name.startswith("Release notes") and e.role in ("entry", "text")), box)     # Chrome may have made it anew
        now = a11y.full_text(box.acc)
        if now is None:
            from PIL import Image
            Image.fromarray(b.frame()[0]).save(os.path.join(os.environ["SHOT"], "lt.png")) if os.environ.get("SHOT") else None
            print("   ", b.active_window(), [e.line()[:90] for e in b.snapshot()][:25])
            try:
                t_ = box.acc.get_text_iface()
                print("   ", box.line()[:200], t_, t_ and t_.get_character_count(), t_ and type(t_).get_text)
                from gi.repository import Atspi
                print("   ", repr(Atspi.Text.get_text(t_, 0, t_.get_character_count()))[:300])
            except Exception as e:  # noqa: BLE001
                print("   ", repr(e))
        check(f"{browser}: every line is there once ({time.time() - t:.1f} s)", now == TEXT, f"{said}\n{now!r}")
        check(f"{browser}: and it says nothing is wrong", "not hold" not in said, said)
        said = do(text="- new\n- list\nend", replace=True)
        check(f"{browser}: also in place of the old text", (now := a11y.full_text(next((e for e in b.snapshot() if e.name.startswith("Release notes")), box).acc)) == "- new\n- list\nend", f"{said}\n{now!r}")
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
