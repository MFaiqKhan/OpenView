"""Does Tandem's finder click the right spot? OSWorld-G (Apache-2.0, Xie et al. 2025) and ScreenSpot-Pro (MIT, Li et al. 2025).

  python bench/grounding.py osworld-g ~/.cache/tandem-bench/OSWorld-G/benchmark --zoom auto --out eval/results/grounding/osworld-g-auto.jsonl
  python bench/grounding.py sspro ~/.cache/tandem-bench/ScreenSpot-Pro --sample 200 --out ...

Scored as the authors do: the point must lie in the box (edges count) or the polygon; no point is wrong; an item that asks
for something that is not there is right only if nothing is found. Settings are those of the app and were not chosen here."""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tandem.eyes import Finder  # noqa: E402


def osworld_g(root: Path, style: str) -> list[dict]:
    out = []
    for d in json.load(open(root / ("OSWorld-G_refined.json" if style == "refined" else "OSWorld-G.json"))):
        c = [float(v) for v in d["box_coordinates"]]
        out.append({"id": d["id"], "image": root / "images" / d["image_path"], "what": d["instruction"], "kind": d["box_type"],
                    "box": [c[0], c[1], c[0] + c[2], c[1] + c[3]] if d["box_type"] == "bbox" else c, "size": d.get("image_size")})
    return out


def sspro(root: Path, style: str) -> list[dict]:
    return [{"id": d["id"], "image": root / "images" / d["img_filename"], "what": d["instruction"], "kind": "bbox", "box": d["bbox"], "size": d["img_size"],
             "platform": d["platform"], "ui": d["ui_type"], "group": d.get("group")}
            for f in sorted((root / "annotations").glob("*.json")) for d in json.load(open(f))]


def inside(p, poly) -> bool:
    x, y, hit = *p, False
    pts = list(zip(poly[::2], poly[1::2]))
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def right(item: dict, p) -> bool:
    if item["kind"] == "refusal":
        return p is None
    if p is None:
        return False
    b = item["box"]
    return inside(p, b) if item["kind"] == "polygon" else b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3]


def wilson(k, n):
    if not n:
        return 0.0, 0.0
    p, z = k / n, 1.96
    m, d = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (m - d) / (1 + z * z / n), (m + d) / (1 + z * z / n)


def say(name, rows):
    k, n = sum(r["ok"] for r in rows), len(rows)
    lo, hi = wilson(k, n)
    print(f"{name:22s} {k:4d} of {n:4d} = {k / max(1, n):6.1%}  (95% {lo:.1%}-{hi:.1%})")


class CloudFinder:
    """The cloud model that also plans the steps: does it hit what it wants to click?"""
    def __init__(self):
        from tandem import cloud
        self.brain = cloud.DeepSeek("deepseek")
        self.brain.sees, self.model, self.pointer = True, self.brain.model, cloud.Pointer(self.brain)

    def ready(self):
        return True

    def find(self, img, what, zoom=None):
        import numpy as np
        return self.pointer.find(np.asarray(img), what, zoom is not False)


def there(items, a):
    """Asked whether the thing is in the picture at all: how often is the answer right? All refusals, and as many others."""
    import base64
    import io
    import os
    import urllib.request
    url = os.environ.get("TANDEM_OLLAMA", "http://127.0.0.1:11436")
    no = [i for i in items if i["kind"] == "refusal"]
    yes = random.Random(20261216).sample([i for i in items if i["kind"] != "refusal"], 2 * len(no))
    schema = {"type": "object", "properties": {"seen": {"type": "string"}, "there": {"type": "string", "enum": ["yes", "no"]}}, "required": ["seen", "there"]}
    out = {}
    for it in no + yes:
        buf = io.BytesIO()
        Image.open(it["image"]).convert("RGB").save(buf, "PNG")
        body = {"model": a.there, "stream": False, "think": False, "format": schema, "options": {"temperature": 0, "num_predict": 120, "num_ctx": 8192}, "messages": [
            {"role": "user", "content": "", "images": [base64.b64encode(buf.getvalue()).decode()]},
            {"role": "user", "content": f'Somebody wants to do this on the screen in the picture: "{it["what"]}"\nIs the thing to click really visible there, exactly as described? '
                                        'JSON: seen (which program and what is there instead or where it is, at most 12 words), there ("yes" or "no").'}]}
        t = time.time()
        with urllib.request.urlopen(urllib.request.Request(url + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=120) as r:
            said = json.loads(json.load(r)["message"]["content"])
        out[it["id"]] = (it["kind"] == "refusal", said["there"] == "no", round(time.time() - t, 2), said["seen"], it["what"])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1))
    r, p = [v for v in out.values() if v[0]], [v for v in out.values() if not v[0]]
    print(f"{a.there}: not there, noticed {sum(v[1] for v in r)} of {len(r)}; there, but denied {sum(v[1] for v in p)} of {len(p)}; median {sorted(v[2] for v in out.values())[len(out) // 2]} s")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("bench", choices=["osworld-g", "sspro"])
    a.add_argument("root", type=Path)
    a.add_argument("--style", default="plain", choices=["plain", "refined"])
    a.add_argument("--zoom", default="auto", choices=["auto", "on", "off"])
    a.add_argument("--sample", type=int)
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--by", default="finder", choices=["finder", "cloud"], help="cloud: the model set up with `tandem key`")
    a.add_argument("--there", help="a model: only test whether it notices that a thing is not there")
    a = a.parse_args()
    items = (osworld_g if a.bench == "osworld-g" else sspro)(a.root.expanduser(), a.style)
    if a.there:
        return there(items, a)
    if a.sample:
        items = random.Random(20261216).sample(items, a.sample)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(x)["id"]: json.loads(x) for x in open(a.out)} if a.out.exists() else {}
    f = CloudFinder() if a.by == "cloud" else Finder()
    if not f.ready():
        sys.exit(f"the model server has no {f.model}")
    f.find(Image.new("RGB", (640, 400), "white"), "the button")   # loading is not part of the time
    with open(a.out, "a") as log:
        for n, it in enumerate(items):
            if it["id"] in done:
                continue
            img = Image.open(it["image"]).convert("RGB")
            t = time.time()
            p = f.find(img, it["what"], zoom={"auto": None, "on": True, "off": False}[a.zoom])
            row = {"id": it["id"], "kind": it["kind"], "point": p, "ok": right(it, p), "s": round(time.time() - t, 2), "size": img.size,
                   **{k: it[k] for k in ("platform", "ui") if k in it}}
            done[it["id"]] = row
            log.write(json.dumps(row) + "\n")
            log.flush()
            if n % 50 == 49:
                print(n + 1, sum(r["ok"] for r in done.values()), flush=True)
    rows = [done[i["id"]] for i in items]
    say("all", rows)
    for key in ("kind", "platform", "ui"):
        for v in sorted({r[key] for r in rows if key in r}):
            say(f"  {key} {v}", [r for r in rows if r.get(key) == v])
    if any(r["kind"] == "refusal" for r in rows):
        say("without refusals", [r for r in rows if r["kind"] != "refusal"])
    s = sorted(r["s"] for r in rows)
    print(f"seconds per item: median {s[len(s) // 2]}, 95% {s[int(len(s) * 0.95)]}")


if __name__ == "__main__":
    main()
