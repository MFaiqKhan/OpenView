"""How long is the way to your model service? One-word questions behind the real instructions, sent in three ways, in turn:
  new     a new connection for every question, as OpenView did until December 2026
  kept    a line that stays open (tandem/wire.py)
  ahead   the same, and the instructions are sent 0.4 s before the question, while the screen would still settle
Run: .venv/bin/python bench/line_speed.py [SERVICE] [--rounds 5]
SERVICE is one of `openview key --list`. The questions hold nothing of yours; a round is three of them, about 10,000 tokens each."""
import argparse
import json
import os
import statistics as st
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("service", nargs="?")
p.add_argument("--rounds", type=int, default=5)
o = p.parse_args()
if o.service:
    os.environ["TANDEM_SERVICE"] = o.service
os.environ["TANDEM_ONLY_SERVICE"] = "1"
from tandem.brain import schema_for, system_for  # noqa: E402
from tandem.cloud import CloudError, DeepSeek  # noqa: E402
from tandem.wire import Wire  # noqa: E402

try:
    brain = DeepSeek("deepseek")
except CloudError as e:
    sys.exit(f"{e}")
if getattr(brain, "kind", "openai") == "anthropic":
    sys.exit("Claude is asked through Anthropic's own program, which keeps its lines by itself.")
brain.max_out = 1             # one word is enough: what is measured is the way, not the answer
line = brain._line()
kept = Wire(brain.url, line.headers)


def question(n) -> bytes:
    return json.dumps(brain._request([{"role": "system", "content": system_for(brain)}, {"role": "user", "content": f"Say yes. ({n})"}], schema_for(brain))).encode()


def new(q):
    with urllib.request.urlopen(urllib.request.Request(brain.url, q, line.headers), timeout=60) as r:
        r.read()


def ahead(q):
    line.send(q, 60)


took: dict[str, list] = {"new": [], "kept": [], "ahead": []}
print(f"{brain.who}, {brain.model}: {len(question(0)) // 1000} KB per question")
kept.ready()
line.ready()
time.sleep(2)
for n in range(o.rounds):
    for name, send in (("new", new), ("kept", lambda q: kept.send(q, 60)), ("ahead", ahead)):
        q = question(f"{n}{name}")
        if name == "ahead":
            brain.ahead()
        time.sleep(0.4)
        t = time.perf_counter()
        try:
            send(q)
        except Exception as e:  # noqa: BLE001
            print(f"  {name}: {type(e).__name__} {e}"[:160])
            continue
        took[name].append(time.perf_counter() - t)
for name, x in took.items():
    if x:
        print(f"{name:6s} median {st.median(x):5.2f} s   fastest {min(x):5.2f}   slowest {max(x):5.2f}   ({len(x)} questions)")
print(f"opening a line takes {line.trip:.2f} s; lines: {line.counts}")
