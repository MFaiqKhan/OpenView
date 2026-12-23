"""Clicking things that keep moving, in a real browser in a private headless KWin. What does the time between seeing and
clicking cost, and what does following the thing (tandem/lead.py) give back?

    scripts/contained.sh -- .venv/bin/python bench/moving_targets.py firefox --out FILE.json [--reps 3] [--how follow,after-0.2]

Ways to click, all with the true place of the target at the moment of looking (a model that points perfectly):
    after-R    where it was R seconds ago: a model that sees live video and needs R from seeing to clicking
    update     1 s after looking (--decide) it is found again in the newest picture and clicked there (no aiming ahead)
    follow     1 s after looking OpenView's own click: found again, followed, aimed ahead
    listed     1 s after looking OpenView's click on the button as the browser lists it (by id)
"""
import argparse
import http.server
import json
import math
import os
import queue
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem.sandbox import Sandbox  # noqa: E402

SCENES, SPEEDS = ("strip", "css", "feed", "bounce", "circle"), (60, 120, 240, 480)
PAGE = b"""<!doctype html><title>Moving targets</title><style>*{margin:0;box-sizing:border-box}body{font:16px sans-serif;height:100vh;overflow:hidden;background:#fafafa}
#anchor{position:absolute;left:20px;top:10px;width:160px;height:36px}
#box{position:absolute;left:20px;top:60px;right:20px;bottom:20px;overflow:hidden;border:1px solid #999}
.card{position:absolute;width:210px;height:150px;border:1px solid #bbb;border-radius:8px;background:#fff;padding:12px}
.row{position:absolute;left:40px;width:700px;height:56px;border-bottom:1px solid #ccc;padding:14px;background:#fff}
button{width:110px;height:34px;border:0;border-radius:6px;background:#2a5bd7;color:#fff;font:15px sans-serif}
button:hover{background:#1f49b3}
.card button{position:absolute;left:12px;bottom:12px}.row button{position:absolute;right:14px;top:11px}
@keyframes go{from{transform:translateX(0)}to{transform:translateX(var(--way))}}</style>
<button id=anchor>Anchor</button><div id=box></div>
<script>
const W1='Amber Blue Cedar Dawn Ember Fern Gold Hazel Iris Jade Koral Lime Moss Nova Opal Pearl Quartz Rose Sage Teal Umber Violet Willow Zinc'.split(' ');
let run=0, want='';
function thing(cls,i){const d=document.createElement('div');d.className=cls;d.dataset.name=W1[i%W1.length];const s=document.createElement('b');s.textContent=W1[i%W1.length]+' lamp';
 const p=document.createElement('p');p.textContent=(19+i*37%80)+'.90';if(cls=='row')p.style='display:inline;margin-left:60px';const b=document.createElement('button');b.textContent=cls=='row'?'Follow':'Buy';d.append(s,p,b);return d}
function scene(kind,v){const me=++run;box.replaceChildren();const B=box.getBoundingClientRect();
 if(kind=='strip'||kind=='css'){const n=20,w=230,all=n*w,hold=document.createElement('div');for(let k=0;k<2*n;k++){const c=thing('card',k%n);c.style.left=k*w+'px';c.style.top='120px';hold.append(c)}
  hold.style.position='absolute';box.append(hold);
  if(kind=='css'){hold.style.setProperty('--way',-all+'px');hold.style.animation='go '+all/v+'s linear infinite';return}
  const t0=performance.now();(function f(t){if(me!=run)return;hold.style.transform='translateX('+(-((t-t0)/1000*v)%all)+'px)';requestAnimationFrame(f)})(t0)}
 if(kind=='feed'){const n=24,h=56;for(let k=0;k<2*n;k++){const r=thing('row',k%n);r.style.top=k*h+'px';box.append(r)}
  const t0=performance.now();(function f(t){if(me!=run)return;box.scrollTop=(t-t0)/1000*v%(n*h);requestAnimationFrame(f)})(t0)}
 if(kind=='bounce'||kind=='circle'){for(let k=0;k<12;k++){const c=thing('card',k+1);c.style.left=60+(k%6)*290+'px';c.style.top=40+Math.floor(k/6)*420+'px';box.append(c)}
  const c=thing('card',0);box.append(c);const t0=performance.now(),X=B.width-220,Y=B.height-160;
  const saw=(d,m)=>{d%=2*m;return d<m?d:2*m-d};
  (function f(t){if(me!=run)return;const s=(t-t0)/1000;let x,y;if(kind=='bounce'){x=saw(300+s*v*.8,X);y=saw(100+s*v*.6,Y)}else{const a=s*v/200;x=X/2+200*Math.cos(a);y=Y/2+200*Math.sin(a)}
   c.style.transform='translate('+x+'px,'+y+'px)';requestAnimationFrame(f)})(t0)}}
function where(){const l=[];for(const d of box.querySelectorAll('[data-name]')){const r=d.querySelector('button').getBoundingClientRect();if(r.x>30&&r.right<innerWidth-30&&r.y>70&&r.bottom<innerHeight-30)l.push([d.dataset.name,r.x+r.width/2,r.y+r.height/2])}return l}
function look(){requestAnimationFrame(()=>{const a=where(),t=Date.now();requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(()=>say({k:'look',a,t,b:where(),u:Date.now()}))))})}
function say(o){fetch('/said',{method:'POST',body:JSON.stringify(o)})}
let hitAt=0;function hit(e){if(e.type=='click'&&Date.now()-hitAt<400)return;hitAt=Date.now();const b=e.target.closest('button'),d=e.target.closest('[data-name]');let near=null;for(const q of where())if(q[0]==want&&(!near||Math.hypot(q[1]-e.clientX,q[2]-e.clientY)<Math.hypot(near[1]-e.clientX,near[2]-e.clientY)))near=q;
 say({k:'hit',name:b&&d?d.dataset.name:'',off:near&&(e.clientX||e.clientY)&&e.type=='mousedown'?[e.clientX-near[1],e.clientY-near[2]]:null})}addEventListener('mousedown',hit,true);addEventListener('click',hit,true);
function anchorAt(){const r=anchor.getBoundingClientRect();say({k:'anchor',x:r.x+r.width/2,y:r.y+r.height/2})}
const es=new EventSource('/do');es.onmessage=e=>eval(JSON.parse(e.data));</script>"""

todo, said = queue.Queue(), queue.Queue()


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass

    def do_POST(self):
        said.put(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream" if self.path == "/do" else "text/html")
        self.end_headers()
        if self.path != "/do":
            self.wfile.write(PAGE if self.path == "/" else b"")
            return
        try:
            while True:
                self.wfile.write(b"data: " + json.dumps(todo.get()).encode() + b"\n\n")
                self.wfile.flush()
        except OSError:
            pass


def ask(js, kind, wait=3.0):
    while not said.empty():
        said.get()
    todo.put(js)
    return hear(kind, wait)


def hear(kind, wait):
    t0 = time.time()
    while time.time() - t0 < wait:
        try:
            m = said.get(timeout=max(0.01, wait - (time.time() - t0)))
        except queue.Empty:
            return None
        if m["k"] == kind:
            return m
    return None


def middle(still, x, y, W):
    """The middle of the blue button that is nearest to this place in the picture itself (the page's clock and the picture's are a frame or two apart)."""
    import numpy as np
    p, s = still.rgb(still.pixels), still.pixels.shape[1] / W
    l, t = max(0, round(x * s) - 150), max(0, round(y * s) - 80)
    blue = (np.abs(p[t:t + 160, l:l + 300].astype(int) - (42, 91, 215)).max(2) < 12)
    rows, cols = blue.sum(1) > 40, None
    best = None
    ys = np.flatnonzero(np.diff(np.concatenate([[0], rows.astype(int), [0]])))
    for a, b in zip(ys[::2], ys[1::2]):
        cols = np.flatnonzero(np.diff(np.concatenate([[0], (blue[a:b].sum(0) > 0.4 * (b - a)).astype(int), [0]])))
        runs = [[c, d] for c, d in zip(cols[::2], cols[1::2])]
        joined = []
        for c, d in runs:                    # the letters are holes in it
            if joined and c - joined[-1][1] < 12:
                joined[-1][1] = d
            else:
                joined.append([c, d])
        for c, d in joined:
            if d - c > 90 and b - a > 26:
                u, v = (l + (c + d) / 2) / s, (t + (a + b) / 2) / s
                if best is None or math.hypot(u - x, v - y) < math.hypot(best[0] - x, best[1] - y):
                    best = u, v
    return best


def belongs(e) -> str:
    """The words of the card or line the button is in, from the browser itself."""
    from tandem.a11y_linux import _own_text
    words = []

    def read(acc, deep):
        words.append(f"{acc.get_name() or ''} {_own_text(acc)}")
        for i in range(min(6, acc.get_child_count()) if deep else 0):
            if (c := acc.get_child_at_index(i)) is not None:
                read(c, deep - 1)
    try:
        read(e.acc.get_parent(), 3)
    except Exception:  # noqa: BLE001
        pass
    return " ".join(" ".join(words).split())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("browser", choices=("firefox", "chrome"))
    p.add_argument("--out")
    p.add_argument("--reps", type=int, default=3)
    p.add_argument("--how", default="after-0.1,after-0.2,after-0.3,after-1.0,update,follow")
    p.add_argument("--scenes", default=",".join(SCENES))
    p.add_argument("--speeds", default=",".join(map(str, SPEEDS)))
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--decide", type=float, default=1.0, help="so long the model thinks, in seconds")
    p.add_argument("--probe", action="store_true", help="with --how listed: print where the browser says the button is, and where it is")
    p.add_argument("--screen", choices=("wayland", "x11"), default="wayland", help="x11: OpenView asks for the pictures itself, as on Windows (backends/polled.py)")
    p.add_argument("--keep", help="folder for what the replay saw when it lost the target")
    o = p.parse_args()
    rnd = random.Random(f"{o.seed}{o.browser}")
    sb = Sandbox("mt" + o.browser[0] + o.screen[0], 75 + (o.browser == "chrome") + 2 * (o.screen == "x11"), kind=o.screen).start(fresh=True)
    rows = []
    try:
        os.environ.update(sb.a11y_env())
        os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
        from tandem import aim
        import numpy as np
        from tandem.agent import Agent, Options
        if o.screen == "x11":
            os.environ["DISPLAY"] = sb.env["DISPLAY"]
            from tandem.backends.x11desktop import X11Desktop
            b = X11Desktop().start()
        else:
            from tandem.backends import wayland
            wayland.STATE_DIR = sb.dir / "state"
            wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
            b = wayland.WaylandDesktop().start()
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        a = Agent(b, None, home=str(sb.home), launcher=sb.launch, options=Options(speed="fast"), sandbox=True)
        a._fresh("x")
        a._blind_guess = lambda *k: False
        saw, check, events = {}, aim.check, []

        class Log:                          # what OpenView writes into its own log
            dir = sb.dir

            def event(self, kind, **k):
                events.append({"event": kind, **k})

            def __getattr__(self, name):
                return lambda *k, **q: None
        a._rec = Log()

        def checked(*k, **q):
            f = check(*k, **q)
            saw["found"] = f"{f.say}: {f.why}"
            return f
        aim.check = checked
        if o.keep:
            from tandem import lead
            Path(o.keep).mkdir(parents=True, exist_ok=True)
            replay = lead.replay

            def watched(first, shots, x, y, ts):
                saw.update(first=first, shots=shots, at=(x, y, ts), way=replay(first, shots, x, y, ts))
                return saw["way"]
            lead.replay = watched
            for where, name in ((lead, "same"), (lead, "kept"), (lead, "lock"), (aim, "compare"), (aim, "take"), (aim, "_followed")):
                def noted(*k, _f=getattr(where, name), _n=name, **q):
                    t = time.time()
                    r = _f(*k, **q)
                    saw[_n] = r is not None and r is not False
                    if _n == "kept":
                        saw.setdefault("pairs", []).append((*k, saw[_n]))
                    saw.setdefault("steps", []).append(f"{_n.strip('_')} {'yes' if saw[_n] and (r or _n != '_followed') else 'no'} {1000 * (time.time() - t):.0f}")
                    return r
                setattr(where, name, noted)
        W, H = b.screen_size()
        sb.launch(o.browser, f"http://127.0.0.1:{srv.server_address[1]}/", *(("--width", str(W), "--height", str(H)) if o.browser == "firefox" else ("--start-maximized", f"--ozone-platform={o.screen}")))
        if o.screen == "x11":
            front(b)
        t0, e = time.time(), None
        while time.time() - t0 < 40 and e is None:
            time.sleep(0.5)
            e = next((e for e in b.snapshot() if e.name == "Anchor" and "button" in e.role), None)
        time.sleep(1.5)
        e = next(e for e in b.snapshot() if e.name == "Anchor" and "button" in e.role)
        m = ask("anchorAt()", "anchor")
        ox, oy = e.center[0] - m["x"], e.center[1] - m["y"]
        trials = [(s, v, how) for s in o.scenes.split(",") for v in map(int, o.speeds.split(",")) for how in o.how.split(",") for _ in range(o.reps)]
        rnd.shuffle(trials)
        for scene, v, how in trials:
            todo.put(f"scene('{scene}',{v})")
            time.sleep(0.5 + rnd.random() * 0.5)
            b.click(*e.center)                    # an ordinary click on something that stands still, as there was one before in any task
            time.sleep(0.3)
            while not said.empty():
                said.get()
            echo, lag = next((q[-1] for q in b.echoes.values() if q), None), b.lag()
            m = ask("look()", "look")
            if not m:
                rows.append(dict(scene=scene, speed=v, how=how, said="no answer from the page"))
                continue
            dt, then = (m["u"] - m["t"]) / 1000, {}
            for n, x, y in m["a"]:
                then.setdefault(n, []).append((x, y))
            goes = []                   # name, place, speed; those that will still be in the window later on
            for n, x, y in m["b"]:
                if n in then:
                    x0, y0 = min(then[n], key=lambda q: math.hypot(q[0] - x, q[1] - y))
                    vx, vy = (x - x0) / dt, (y - y0) / dt
                    if scene in ("strip", "css", "feed") and not all(100 < x + t * vx < W - 160 and 120 < y + t * vy < H - 160 for t in (-0.25, o.decide + 0.4)):
                        continue
                    if scene in ("bounce", "circle") and n != "Amber":
                        continue
                    goes.append((n, x, y, vx, vy))
            if not goes:
                rows.append(dict(scene=scene, speed=v, how=how, said="no target"))
                continue
            name, x, y, vx, vy = rnd.choice(goes)
            todo.put(f"want='{name}'")
            seen, r, ms = m["u"] / 1000, "", 0.0
            el = None
            if how == "listed":              # the button as the browser lists it, read just before
                listed = b.snapshot()
                els = [e for e in listed if e.role in ("push button", "button") and e.name in ("Buy", "Follow")]
                late = time.time() - seen - 0.1
                mine = [e for e in els if name in belongs(e)]         # by its name: where Chrome says it is may be seconds old. Not in the list at all: no model can choose it by its id
                el = min(mine, key=lambda e: math.hypot(e.center[0] - x - ox - vx * late, e.center[1] - y - oy - vy * late), default=None)
                if el is None:
                    rows.append(dict(scene=scene, speed=v, how=how, said="not listed"))
                    continue
                a._elements = {e.id: e for e in listed}
                seen = time.time()
            if how.startswith("after-"):
                time.sleep(max(0.0, seen + float(how[6:]) - time.time()))
                b.click(round(x + ox), round(y + oy))
            elif how == "listed":
                a._front, a._still = a._front_id(), a._take_still()
                a._remember()
                if o.probe:
                    series, t = [], time.time()
                    while time.time() - t < 0.8:
                        t1 = time.time()
                        q = el.acc.get_extents(__import__("tandem.a11y_linux", fromlist=["Atspi"]).Atspi.CoordType.SCREEN)
                        series.append((time.time() * 1000, q.x + q.width / 2 - ox, q.y + q.height / 2 - oy, 1000 * (time.time() - t1)))
                        time.sleep(0.02)
                    n = ask(f"(()=>{{const a=where();say({{k:'now',a,t:Date.now()}})}})()", "now")
                    print(scene, v, name, "speed", round(vx), round(vy), "| listed at", [(round(q[0] - n["t"]), round(q[1]), round(q[2]), round(q[3], 1)) for q in series][-12:],
                          "| page", [tuple(round(k) for k in w[1:]) for w in n["a"] if w[0] == name])
                    continue
                time.sleep(max(0.0, seen + o.decide - time.time()))
                t = time.time()
                try:
                    r = a.execute({"action": "click", "thought": "", "id": el.id})
                except ValueError as err:
                    r = str(err)
                ms = 1000 * (time.time() - t)
            else:
                a._front, a._still = a._front_id(), a._take_still()
                a._remember()
                t_still = time.time() - (time.monotonic() - a._still.ts)
                age = time.time() - (time.monotonic() - a._still.ts) - 0.065 - seen        # what a picture shows is a little older than its arrival
                if (at := middle(a._still, x + ox + vx * age, y + oy + vy * age, W)) is None:      # it turned meanwhile: a model that points perfectly does not point there
                    rows.append(dict(scene=scene, speed=v, how=how, said="not in the picture"))
                    continue
                px, py = at
                time.sleep(max(0.0, seen + o.decide - time.time()))
                t = time.time()
                if how == "update":
                    f = aim.compare(a._still, aim.take(b, True), px, py, b.screen_size())
                    r = f.say
                    if f.say != "changed":
                        b.click(round(f.x), round(f.y))
                else:
                    try:
                        r = a.execute({"action": "click", "thought": "", "x": px / W * 1000, "y": py / H * 1000})
                    except ValueError as err:
                        r = str(err)
                ms = 1000 * (time.time() - t)
            h = hear("hit", 0.6)
            got = "refused" if h is None else "right" if h["name"] == name else "wrong" if h["name"] else "missed"
            along, side = (((h["off"][0] * vx + h["off"][1] * vy) / math.hypot(vx, vy), (h["off"][0] * vy - h["off"][1] * vx) / math.hypot(vx, vy))
                           if h and h["off"] and math.hypot(vx, vy) > 5 else (None, None))
            found = f"{saw.get('found')} way {len(saw.get('way') or [])} same {saw.get('same')} lock {saw.get('lock')} steps (ms): {', '.join(saw.get('steps', []))}"
            if o.keep and how == "follow" and got != "right" and "first" in saw:
                np.savez(Path(o.keep) / f"{o.browser}-{scene}-{v}-{len(rows)}.npz", first=saw["first"], shots=np.array([g for _, g in saw["shots"]]),
                         ts=np.array([t for t, _ in saw["shots"]]), at=np.array(saw["at"]), way=np.array(saw["way"] or []))
            for i, (p, q, *at, yes) in enumerate(saw.get("pairs", []) if o.keep and how == "follow" else []):
                np.savez_compressed(Path(o.keep) / f"kept-{o.browser}-{scene}-{v}-{len(rows)}-{i}-{'yes' if yes else 'no'}-{got}.npz", was=p.gray, now=q.gray, at=np.array(at, float))
            saw.clear()
            log, events[:] = list(events), []
            rows.append(dict(scene=scene, speed=v, how=how, got=got, ms=round(ms), along=along, said=str(r)[:160], found=found, belongs=belongs(el)[:80] if el is not None else None, age=round(seen - t_still, 3) if how in ("follow", "update") else None, name=name, hit=(h or {}).get("name"), echo=echo, lag=lag, echoes=[round(q, 3) for q in next(iter(b.echoes.values()), ())], side=side,
                             events=log if got != "right" else None))
        b.stop()
    finally:
        sb.stop()
        if o.out:
            Path(o.out).write_text(json.dumps(rows))
    show(rows)


def front(b):
    """There is no window manager in that desktop: tell what it would tell, that the browser is the window in front."""
    t0 = time.time()
    while time.time() - t0 < 40:
        time.sleep(0.5)
        ids = subprocess.run(["xdotool", "search", "--onlyvisible", "--name", "Moving targets"], capture_output=True, text=True).stdout.split()
        tops = [w for w in (b._describe(int(i)) for i in ids) if w["box"][2] > 600 and w["box"][3] > 400]
        if tops:
            wid = max(tops, key=lambda w: w["box"][2] * w["box"][3])["id"]
            for name in ("_NET_CLIENT_LIST_STACKING", "_NET_ACTIVE_WINDOW"):
                subprocess.run(["xprop", "-root", "-f", name, "32x", "-set", name, hex(wid)], check=True)
            return


def show(rows):
    for how in dict.fromkeys(sorted(r["how"] for r in rows)):
        q = [r for r in rows if r["how"] == how and "got" in r]
        cell = lambda k: (lambda n, c: f"{100 * sum(r['got'] == c for r in n) / max(1, len(n)):4.0f}%")      # noqa: E731
        line = " ".join(f"{v}:{cell(0)([r for r in q if r['speed'] == v], 'right')}" for v in sorted({r['speed'] for r in rows}))
        off = sorted(r["along"] / r["speed"] * 1000 for r in q if r["along"] is not None and r["got"] != "refused")
        print(f"{how:10} right {line} | all {cell(0)(q, 'right')} wrong {cell(0)(q, 'wrong')} missed {cell(0)(q, 'missed')} refused {cell(0)(q, 'refused')} "
              f"| n {len(q)} | late by ms (median) {-off[len(off) // 2] if off else 0:.0f} | took ms {sorted(r['ms'] for r in q)[len(q) // 2] if q else 0}")
    bad = [r for r in rows if "got" not in r]
    print(len(rows), "trials,", len(bad), "void")


if __name__ == "__main__":
    main()
