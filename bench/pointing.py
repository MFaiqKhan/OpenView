"""How well does the cloud model hit what it points at, with one, two and three looks? On OSWorld-G (see grounding.py), things that are there only.
  TANDEM_SERVICE=... python bench/pointing.py 0:100 --out eval/results/grounding/point-dev.jsonl      (100 pictures; which ones is fixed by a seed)
Every look is saved, so ways to combine them can be compared without asking again."""
import argparse
import json
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bench.grounding import osworld_g, right, say  # noqa: E402
from tandem import cloud  # noqa: E402

here = threading.local()


def pointer():
    if not hasattr(here, "p"):
        b = cloud.DeepSeek("deepseek")
        b.sees = True
        here.p = cloud.Pointer(b)
    return here.p


def part(img, p, w, h):
    H, W = img.shape[:2]
    w, h = min(W, int(w)), min(H, int(h))
    x, y = min(max(0, int(p[0]) - w // 2), W - w), min(max(0, int(p[1]) - h // 2), H - h)
    return x, y, img[y:y + h, x:x + w]


def bigger(img, most=1280):
    k = max(1, min(4, most // max(1, img.shape[1])))
    return np.asarray(Image.fromarray(img).resize((img.shape[1] * k, img.shape[0] * k), Image.LANCZOS)), k


def one(it):
    p, img = pointer(), np.asarray(Image.open(it["image"]).convert("RGB"))
    H, W = img.shape[:2]
    r = {"id": it["id"], "what": it["what"], "size": [W, H], "looks": {}, "s": {}}

    def look(name, at, w, h, grow):
        t = time.time()
        x, y, cut = part(img, at, w, h)
        cut, k = bigger(cut) if grow else (cut, 1)
        q = p.once(np.ascontiguousarray(cut), it["what"])
        r["s"][name] = round(time.time() - t, 2)
        r["looks"][name] = q and [x + q[0] / k, y + q[1] / k]
        return r["looks"][name] or at
    try:
        a = look("one", (W / 2, H / 2), W, H, False)
        look("half", a, W / 2, H / 2, False)              # what the app did until now
        b = look("half-big", a, W / 2, H / 2, True)
        look("quarter-big", b, W / 4, H / 4, True)
        look("one-quarter-big", a, W / 4, H / 4, True)
    except Exception as e:  # noqa: BLE001
        r["error"] = repr(e)[:200]
    return r


def app(it):
    """The way the app does it (Pointer.find), next to one look and to the way before."""
    p, img = pointer(), np.asarray(Image.open(it["image"]).convert("RGB"))
    H, W = img.shape[:2]
    r = {"id": it["id"], "what": it["what"], "size": [W, H], "looks": {}, "s": {}}
    try:
        t = time.time()
        a = p.once(img, it["what"])
        r["looks"]["one"], r["s"]["one"] = a, round(time.time() - t, 2)
        a, t = a or (W / 2, H / 2), time.time()
        x, y, cut = part(img, a, W / 2, H / 2)
        q = p.once(np.ascontiguousarray(cut), it["what"])
        r["looks"]["half"], r["s"]["half"] = (x + q[0], y + q[1]) if q else a, round(time.time() - t, 2)
        r["looks"]["app"] = p.find(img, it["what"], start=a)
        r["s"]["app"], r["steps"] = round(p.seconds, 2), p.looks
    except Exception as e:  # noqa: BLE001
        r["error"] = repr(e)[:200]
    return r


def main():
    a = argparse.ArgumentParser()
    a.add_argument("which")
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--app", action="store_true", help="only the way the app does it, one look, and the way before")
    a.add_argument("--threads", type=int, default=3)
    a = a.parse_args()
    items = [i for i in osworld_g(Path("~/.cache/tandem-bench/OSWorld-G/benchmark").expanduser(), "plain") if i["kind"] != "refusal"]
    random.Random(20261225).shuffle(items)
    i, j = map(int, a.which.split(":"))
    items = items[i:j]
    have = {r["id"]: r for r in map(json.loads, open(a.out))} if a.out.exists() else {}
    have = {k: r for k, r in have.items() if "error" not in r}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(a.threads) as ex, open(a.out, "a") as log:
        for r in ex.map(app if a.app else one, [x for x in items if x["id"] not in have]):
            have[r["id"]] = r
            log.write(json.dumps(r) + "\n")
            log.flush()
    a.out.write_text("".join(json.dumps(r) + "\n" for r in have.values()))
    got = [(it, have[it["id"]]) for it in items if "error" not in have[it["id"]]]
    print(len(items) - len(got), "not answered by the service", next((r["error"] for r in have.values() if "error" in r), ""))
    if a.app:
        gave_up = sum(r["looks"]["app"] is None for _, r in got)
        print("app:", gave_up, "times no click, because the looks did not agree")
        say("app, of the clicks made", [{"ok": right(it, r["looks"]["app"])} for it, r in got if r["looks"]["app"]])
    for n in ("one", "half", "app") if a.app else ("one", "half", "half-big", "quarter-big", "one-quarter-big"):
        say(n, [{"ok": right(it, r["looks"].get(n))} for it, r in got])
        s = sorted(r["s"][n] for _, r in got)
        print("   median", s[len(s) // 2], "s")


if __name__ == "__main__":
    main()
