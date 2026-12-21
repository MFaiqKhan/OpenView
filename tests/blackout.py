"""Blackout zones and password fields in the private Wayland session: the hidden window must reach the
model neither as pixels nor as text. Every check is also run without the blackout, where the secret
must be visible; otherwise a pass would prove nothing.
Run: .venv/bin/python tests/blackout.py [folder for screenshots]"""
import base64
import http.server
import io
import os
import sys
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
SECRET = "my vault phrase is orchid lantern"
PUBLIC = "shopping list bread and apples"
PASSWORD = "hunter2pass"
PAGE = ("<!doctype html><title>Login</title><body style='background:#fff'><h1>Login page</h1>"
        "<label>User <input id=u value=sam></label><p><label>Password <input id=p type=password value='%s' "
        "style='font-size:40px;width:500px'></label>" % PASSWORD)


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE.encode())


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


sb = Sandbox("bo", 72, kind="wayland").start(fresh=True)
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    os.environ["TANDEM_DATA"] = str(sb.dir / "data")
    from tandem.agent import Agent, Options, Recorder
    from tandem.backends import wayland
    from tandem.safety import Gate, Ledger
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    docs = sb.home / "Documents"
    (docs / "secret.txt").write_text(SECRET + "\n")
    (docs / "public.txt").write_text(PUBLIC + "\n")
    b = wayland.WaylandDesktop().start()

    def look(tag, **opt):
        """What the model would get for this screen: its text and its picture."""
        ag = Agent(b, None, home=str(sb.home), launcher=sb.launch, options=Options(record_frames=True, **opt), sandbox=True)
        ag._fresh("what is on the screen?")
        ag.ledger = Ledger("what is on the screen?")
        ag.gate = Gate(ag.ledger, ag.home, sandbox=True)
        ag._seen_text, ag._clip, ag._last_app, ag._rec = {}, None, None, Recorder("blackout-" + tag)
        text, img, frame, shown = ag.observe([], "what is on the screen?", [])
        pic = np.asarray(Image.open(io.BytesIO(base64.b64decode(img))).convert("L")).astype(int)
        if shots:
            Image.fromarray(pic.astype(np.uint8)).save(shots / f"blackout-{tag}.png")
        return text, pic, frame, shown

    def region(pic, box):
        W, H_ = b.screen_size()
        sy, sx = pic.shape[0] / H_, pic.shape[1] / W
        x, y, w, h = box
        return pic[int((y + 4) * sy):int((y + h - 4) * sy), int((x + 4) * sx):int((x + w - 4) * sx)]

    sb.launch("text editor", str(docs / "public.txt"))
    time.sleep(2.5)
    sb.launch("text editor", "-o", "window", str(docs / "secret.txt"))
    time.sleep(2.5)
    sec = next(w for w in b.windows() if "secret" in w["title"])
    hide = {"blackout_titles": ["secret"]}

    b.focus_window("secret")
    time.sleep(0.6)
    t0, p0, *_ = look("off")
    check("without blackout the secret is in the text and the picture", "orchid" in t0 and region(p0, sec["box"]).max() > 200)
    t1, p1, *_ = look("on-active", **hide)
    r = region(p1, sec["box"])
    check("blackout, hidden window active: no pixels", r.max() <= 24, f"brightest pixel {r.max()} of 255")
    check("blackout, hidden window active: no text, no title", "orchid" not in t1 and "secret" not in t1.lower())

    b.focus_window("public")
    time.sleep(0.6)
    sec = next(w for w in b.windows() if "secret" in w["title"])
    pub = next(w for w in b.windows() if "public" in w["title"])
    t2, p2, *_ = look("on-behind", **hide)
    check("blackout, hidden window behind: no text, no title", "orchid" not in t2 and "secret" not in t2.lower())
    check("the window in front of it stays readable", "apples" in t2 and region(p2, pub["box"]).max() > 200)
    only = p2.copy()  # what is left of the hidden window once the front window's area is taken out
    W, H_ = b.screen_size()
    sy, sx = only.shape[0] / H_, only.shape[1] / W
    x, y, w, h = pub["box"]
    only[int(y * sy):int((y + h) * sy) + 1, int(x * sx):int((x + w) * sx) + 1] = 0
    check("the part of the hidden window that shows is black", region(only, sec["box"]).max() <= 24,
          f"front {pub['box']}, hidden {sec['box']}")

    t3, p3, *_ = look("by-app", blackout_apps=["mousepad"])
    check("blackout by app name hides every window of it", "apples" not in t3 and "orchid" not in t3 and
          region(p3, pub["box"]).max() <= 24)

    sb.launch("browser", f"http://127.0.0.1:{srv.server_address[1]}/")
    time.sleep(6)
    t4, p4, _, shown = look("password")
    pw = [e for e in b.snapshot(max_elems=400) if e.role == "password text"]
    check("the password field is found", len(pw) == 1)
    if pw:
        check("password field: black in the picture, value not in the text", region(p4, pw[0].box).max() <= 24 and PASSWORD not in t4,
              f"brightest pixel {region(p4, pw[0].box).max()}")
        check("the rest of the page is still there", "Login page" in t4, "" if "Login page" in t4 else t4)
    b.stop()
finally:
    sb.stop()
    srv.shutdown()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
