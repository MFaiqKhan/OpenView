"""Buttons that are only drawn (nothing about them is listed), and a model that points beside them: OpenView enlarges that part, asks again
and clicks. Real browser, real mouse, real cloud model for the closer looks (needs a saved service). In a private headless KWin.
Run: scripts/contained.sh -- .venv/bin/python tests/closer_look.py [far | before]        (far: the first point is 150-420 px away; before: click where the model points)"""
import os
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem import cloud  # noqa: E402

looker = cloud.DeepSeek("deepseek")         # reads its key before the test home takes over
from tandem.sandbox import Sandbox  # noqa: E402

sb = Sandbox("cl", 76, kind="wayland").start(fresh=True)
os.environ.update(sb.a11y_env())
os.environ["XDG_DATA_HOME"], os.environ["TANDEM_DATA"] = str(sb.home / ".local/share"), str(sb.dir / "data")
from tandem.backends.wayland import WaylandDesktop  # noqa: E402
b = WaylandDesktop().start()
from tandem.agent import Agent, Options  # noqa: E402
from tests.fakes import FakeBrain  # noqa: E402

NAMES = {"star": "the star", "circle": "the circle", "triangle": "the triangle", "square": "the square", "heart": "the heart", "cross": "the plus sign", "ring": "the ring", "bolt": "the lightning bolt",
         "moon": "the crescent moon", "arrow": "the arrow", "drop": "the water drop", "flag": "the flag"}
SIGNS = dict(zip(NAMES, "★●▲■♥✚◯⚡☾➜💧⚑"))
page = Path(sb.home, "icons.html")
page.write_text("""<!doctype html><meta charset=utf-8><title>Icons</title><style>body{margin:0;background:#fafafa}</style><canvas id=c></canvas><script>
const signs=%s,at=[],c=document.getElementById('c');onload=()=>setTimeout(()=>{c.width=innerWidth;c.height=innerHeight-10;const g=c.getContext('2d');
g.font='22px sans-serif';g.textAlign='center';g.textBaseline='middle';
Object.entries(signs).forEach(([n,s],i)=>{const x=c.width*(.08+.84*((i*5)%%12)/11),y=c.height*(.15+.7*((i*7)%%4)/3);
 g.fillStyle='#e4e4ea';g.fillRect(x-18,y-18,36,36);g.fillStyle='#333';g.fillText(s,x,y);at.push([n,x,y])});
c.onclick=e=>{const h=at.find(a=>Math.abs(a[1]-e.offsetX)<19&&Math.abs(a[2]-e.offsetY)<19);document.title='hit '+(h?h[0]:'nothing')+' '+Math.random().toString().slice(2,6)};
document.title='Icons '+[innerWidth,innerHeight,screenX,screenY,outerHeight].join(',')+' '+at.map(a=>[Math.round(a[1]),Math.round(a[2])].join('/')).join(';');},2500);
</script>""" % __import__("json").dumps(SIGNS))
sb.launch("chrome", page.as_uri())
t0 = time.time()
while time.time() - t0 < 40 and not any("Icons 1" in (w["title"] or "") for w in b.windows()):
    time.sleep(0.5)
time.sleep(3)
title = lambda: (b.active_window() or {}).get("title", "")  # noqa: E731
nums, places = title().split(" ")[1:3]
places = [tuple(map(int, p.split("/"))) for p in places.split(";")]
W, H = b.screen_size()
iw, ih, *_ = map(int, nums.split(","))
top = next(w["box"] for w in b.windows() if "Icons" in w["title"])
x0, y0 = top[0] + top[2] - iw, top[1] + top[3] - ih


class Strong(FakeBrain):
    check_steers, sees, aims, picture = False, True, "before" in sys.argv, (1280, 80)


FAR = 6 if "far" in sys.argv else 1        # far: the enlarged part does not hold the thing at all
rng, good, wrong, none, secs = random.Random(5), 0, [], [], []
for (name, what), (x, y) in list(zip(NAMES.items(), places))[:int(os.environ.get("CLOSER_N", 12))]:
    x, y = x0 + x + FAR * rng.choice((-1, 1)) * rng.randint(25, 70), y0 + y + rng.choice((-1, 1)) * rng.randint(10, 40)
    x, y = min(max(x, 5), W - 5), min(max(y, 5), H - 5)
    act = {"thought": f"Click {what}.", "action": "click", "x": round(x / W * 1000), "y": round(y / H * 1000)}
    a = Agent(b, Strong([act if "before" in sys.argv else {**act, "look": what}]), home=str(sb.home), launcher=sb.launch, options=Options(speed="fast"), sandbox=True,
              on_confirm=lambda d, a: True)
    finder = cloud.Pointer(looker)
    a._finder = lambda f=finder: f
    if os.environ.get("CLOSER_OUT"):         # every picture it was asked about
        once = finder.once

        def kept(img, what, part=False, name=name, n=[0]):
            from PIL import Image
            q = once(img, what, part)
            n[0] += 1
            Image.fromarray(img).save(f"{os.environ['CLOSER_OUT']}/{name}-{n[0]}.png")
            print("   ", img.shape[1::-1], [round(v) for v in q or ()], flush=True)
            return q
        finder.once = kept
    was, r = title(), a.run("make the icons page ready for the class")
    time.sleep(0.4)
    now = title()
    secs.append(finder.seconds)
    if now == was or not now.startswith("hit "):
        none.append(name)
    elif now.split()[1] == name:
        good += 1
    else:
        wrong.append((name, now.split()[1]))
    print(f"{name:9} {'-' if now == was else ' '.join(now.split()[:2]):14} looks {len(finder.looks)}  {finder.seconds:.2f} s  {r['steps_detail'][0]['outcome'][:110] if r.get('steps_detail') else r['status']}", flush=True)
print(f"right {good} of {len(NAMES)}; wrong {wrong}; no click {none}; looking took {sorted(secs)[len(secs) // 2]:.2f} s (median)")
b.stop()
sb.stop()
sys.exit(0 if good >= 9 and len(wrong) <= 1 or "before" in sys.argv else 1)
