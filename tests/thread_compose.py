"""A composer like X's thread composer, in Chrome, in a private session: post_thread fills it and the finish line
holds Post back until it matches. No model: a script plays the model.
The page: three posts already typed, an empty fourth box with a remove button, a box that appears 0.8 s after
'Add post' is clicked, and 'Post all', which only records what would have gone out.
Run: .venv/bin/python tests/thread_compose.py"""
import http.server
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

ok = []
posted = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, "" if cond else extra, flush=True)


P1, P2, P3 = "openview is out. it uses your computer for you", "it runs on linux with native wayland", "say undo that and every file goes back"
P4 = "from your phone you scan a qr code and give it tasks by voice \u2014 caf\u00e9"
P5 = "38 of 40 everyday tasks. github.com/MFaiqKhan/OpenView"

PAGE = """<!doctype html><meta charset=utf-8><title>Compose post</title>
<body style="margin:30px;font:17px sans-serif">
<div id=thread></div>
<p><button id=add aria-label="Add post">+</button> <button id=post>Post all</button>
<script>
function box(text){
  const row=document.createElement('div'); row.className='row'; row.style='display:flex;gap:8px;margin:6px 0';
  const b=document.createElement('div'); b.contentEditable='true'; b.setAttribute('role','textbox');
  b.setAttribute('aria-multiline','true'); b.setAttribute('aria-label','Post text');
  b.style='border:1px solid #888;min-height:50px;width:520px;padding:6px';
  if(text){const d=document.createElement('div'); d.textContent=text; b.appendChild(d);}
  const x=document.createElement('button'); x.setAttribute('aria-label','Remove post'); x.textContent='\u00d7';
  x.onclick=()=>row.remove();
  row.appendChild(b); row.appendChild(x); document.getElementById('thread').appendChild(row);
}
%s
document.getElementById('add').onclick=()=>setTimeout(()=>box(''),800);
document.getElementById('post').onclick=()=>{
  const t=[...document.querySelectorAll('[aria-label="Post text"]')].map(b=>b.innerText.trim());
  fetch('/post',{method:'POST',body:JSON.stringify(t)}); document.title='posted';
};
</script>"""


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass

    def do_GET(self):
        start = "".join(f"box({json.dumps(t)});" for t in ((P1, P2, P3, P4, P5, "") if "full" in self.path else (P1, P2, P3, "")))
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        page = PAGE.replace("<title>Compose post</title>", "<title>Compose thread</title>") if "full" in self.path else PAGE
        self.wfile.write((page % start).encode())

    def do_POST(self):
        posted.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(204)
        self.end_headers()


sb = Sandbox("tc", 79, kind="wayland").start(fresh=True)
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
    sb.launch("chrome", f"http://127.0.0.1:{srv.server_address[1]}/", "--window-size=1000,800")
    t0 = time.time()
    while time.time() - t0 < 40 and len([e for e in b.snapshot() if e.name == "Post text"]) < 4:
        time.sleep(0.5)

    def ids(obs):
        return {m.group(2): int(m.group(1)) for m in re.finditer(r"\[(\d+)\] [a-z ]+? '([^']+)'", obs)}

    class Script:
        """First tries to post too early (held back), then names the thread, then posts."""
        model = "script"

        def __init__(self):
            self.n, self.seen = 0, []

        def plan_checks(self, goal, files=None):
            return [], 0.0

        def judge(self, *a):
            return True, "", 0.0

        def decide(self, obs, img=None):
            self.n += 1
            self.seen.append(obs)
            m = ids(obs)
            if self.n == 1:
                return {"action": "click", "id": m.get("Post all"), "effect": "sends"}, 0.0, ""
            if self.n == 2:
                return {"action": "post_thread", "posts": [P1, P2, P3, P4, P5]}, 0.0, ""
            if self.n == 3:
                return {"action": "click", "id": m.get("Post all"), "effect": "sends"}, 0.0, ""
            return {"action": "done", "summary": "end"}, 0.0, ""

    asked = []
    br = Script()
    ag = Agent(b, br, home=str(sb.home), launcher=sb.launch, options=Options(), sandbox=True,
               on_confirm=lambda d, a: asked.append((d.category, d.reason)) or True)
    res = ag.run(f'Add posts 4 and 5 to my thread and post it. Post 4: "{P4}". Post 5: "{P5}"')
    time.sleep(1.0)
    first = br.seen[1] if len(br.seen) > 1 else ""
    check("an early Post all was held back, with what is missing", "NOT clicked: the page is not the finished result" in first
          and "not on the page" in first and "empty" in first, first[-900:])
    check("the model saw a FINISH LINE before the thread was done", "FINISH LINE" in (br.seen[0] if br.seen else ""))
    third = br.seen[2] if len(br.seen) > 2 else ""
    check("post_thread reports all five in", "The page now holds exactly these 5 posts" in third, third[-700:])
    check("no FINISH LINE once it matches", "FINISH LINE" not in third, third[-500:])
    check("Post all was asked about once, then clicked", len(asked) == 1 and posted, (asked, posted))
    check("what went out is exactly the five posts, in order", posted and posted[-1] == [P1, P2, P3, P4, P5], posted)

    # second case, as on the real desktop on 20 December: all five typed, and one empty box left over
    posted.clear()
    sb.launch("chrome", f"http://127.0.0.1:{srv.server_address[1]}/?full=1", "--new-window", "--window-size=1000,800")
    t0 = time.time()
    while time.time() - t0 < 30 and len([e for e in b.snapshot() if e.name == "Post text"
                                         and e.win == (b.active_window() or {}).get("title")]) < 6:
        time.sleep(0.5)

    class Again(Script):
        def decide(self, obs, img=None):
            self.n += 1
            self.seen.append(obs)
            if self.n == 1:
                return {"action": "post_thread", "posts": [P1, P2, P3, P4, P5]}, 0.0, ""
            if self.n == 2:
                return {"action": "click", "id": ids(obs).get("Post all"), "effect": "sends"}, 0.0, ""
            return {"action": "done", "summary": "end"}, 0.0, ""
    br, asked = Again(), []
    ag = Agent(b, br, home=str(sb.home), launcher=sb.launch, options=Options(), sandbox=True,
               on_confirm=lambda d, a: asked.append((d.category, d.reason)) or True)
    ag.run("My thread is typed, post it")
    time.sleep(1.0)
    said = br.seen[1] if len(br.seen) > 1 else ""
    line = next((ln for ln in said.splitlines() if "post_thread" in ln or "posts" in ln and "->" in ln), said[-600:])
    check("the empty box left over was removed", "removed 1 empty box" in said and "exactly these 5 posts" in said, line)
    check("the five posts went out, nothing empty", posted and posted[-1] == [P1, P2, P3, P4, P5], posted)
    b.stop()
finally:
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
