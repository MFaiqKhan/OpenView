"""How often does a click by position reach the right thing after the screen changed? Cases from follow_capture.py.
    .venv/bin/python bench/follow_eval.py tune|heldout [--show N] [--out FILE]
Methods: none (click where the model pointed), block-ssim (arXiv 2604.18860: 160x160 patch, SSIM 0.92, 0.2 % of the rest,
refuse), block-40px (after 2610.39282: search within 40 px, clear margin, refuse if moved), one-patch (after EchoPath,
2609.16635: correlation 0.78, margin 0.02, go there), neighbours (tandem/follow.py alone), openview (tandem/aim.py: what a
click by position really goes through, on a screen that showed these two pictures and nothing in between). The three after
none are our own short versions of what the papers describe, not their code."""
import argparse
import json
import os
import sys
import time
import zlib
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tandem import aim, follow as F, lead  # noqa: E402
from tandem.backends.base import Backend  # noqa: E402

STAYS = ("none", "hover", "ticker", "toast_away", "image", "outline")
MOVES = ("banner", "insert", "insert_ticker", "remove_above", "reorder", "scroll", "side", "zoom")


def ssim(a, b):
    a, b = a.astype(np.float64), b.astype(np.float64)
    ma, mb, va, vb, co = a.mean(), b.mean(), a.var(), b.var(), ((a - a.mean()) * (b - b.mean())).mean()
    return (2 * ma * mb + 6.5) * (2 * co + 58.5) / ((ma * ma + mb * mb + 6.5) * (va + vb + 58.5))


def block_ssim(a, b, x, y):
    ga, gb = a.astype(np.float32), b.astype(np.float32)
    H, W = ga.shape
    x0, y0 = int(min(max(0, x - 80), W - 160)), int(min(max(0, y - 80), H - 160))
    pa, pb = ga[y0:y0 + 160, x0:x0 + 160], gb[y0:y0 + 160, x0:x0 + 160]
    s = np.mean([ssim(pa[i:i + 8, j:j + 8], pb[i:i + 8, j:j + 8]) for i in range(0, 160, 8) for j in range(0, 160, 8)])
    d = np.abs(ga - gb) > 20
    d[y0:y0 + 160, x0:x0 + 160] = False
    return (x, y) if s >= 0.92 and d.mean() <= 0.002 else None


def one_patch(a, b, x, y, near=None, go=True):
    A, B = a.astype(np.float32), b.astype(np.float32)
    H, W = A.shape
    w, h = 96, 48
    px, py = int(min(max(0, x - w / 2), W - w)) // 2 * 2, int(min(max(0, y - h / 2), H - h)) // 2 * 2
    if near:                    # only this part of the screen
        ox, oy = max(0, px - near), max(0, py - near)
        B = B[oy:py + h + near, ox:px + w + near]
        B = B[:B.shape[0] // 2 * 2, :B.shape[1] // 2 * 2]
    else:
        ox = oy = 0
    t = A[py:py + h, px:px + w]
    if t.std() < 1:
        return (x, y) if abs(b[py:py + h, px:px + w] - t).mean() < 6 else None
    half = lambda i: (i[0::2, 0::2] + i[1::2, 0::2] + i[0::2, 1::2] + i[1::2, 1::2]) / 4  # noqa: E731
    t, g = half(t), half(B)
    t = t - t.mean()
    k, l = t.shape
    num = np.fft.irfft2(np.fft.rfft2(g) * np.conj(np.fft.rfft2(t, s=g.shape)), s=g.shape)[:g.shape[0] - k + 1, :g.shape[1] - l + 1]
    z = g.astype(np.float64) - 128
    tot = lambda q: (lambda c: c[k:, l:] - c[:-k, l:] - c[k:, :-l] + c[:-k, :-l])(np.pad(q.cumsum(0).cumsum(1), ((1, 0), (1, 0))))  # noqa: E731
    var = tot(z * z) - tot(z) ** 2 / (k * l)
    m = np.where(var > k * l * .5, num / np.sqrt(np.maximum(var, 1e-3) * float((t * t).sum())), 0)
    p = []
    for _ in range(2):
        i, j = divmod(int(m.argmax()), m.shape[1])
        if m[i, j] < 0.78:
            break
        p.append((float(m[i, j]), j, i))
        m[max(0, i - k // 2):i + k // 2 + 1, max(0, j - l // 2):j + l // 2 + 1] = -1
    if not p or len(p) > 1 and p[0][0] - p[1][0] < 0.02:
        return None
    dx, dy = p[0][1] * 2 + ox - px, p[0][2] * 2 + oy - py
    if not go:
        return (x, y) if max(abs(dx), abs(dy)) <= 2 else None
    return x + dx, y + dy


def ours(a, b, x, y):
    f = F.follow(a, b, x, y)
    ours.last = f
    return None if f.say == "changed" else (f.x, f.y)


class Pair(Backend):
    """A screen that jumped from one picture to the other while the model was thinking."""
    overlay_hidden = True

    def __init__(self, was, now):
        t = time.monotonic()
        self.now, self.memory = (now, t), lead.Memory()
        self.was = aim.Still(was, ts=t - 1)
        self.memory.add(t, lambda: lead.shrink(now))

    def screen_size(self): return 1920, 1080
    def active_window(self): return {"id": "w"}
    def windows(self): return [{"id": "w", "box": (0, 0, 1920, 1080)}]
    def focus_boxes(self): return [(0, 0, 1920, 1080)]
    def still(self, fresh=False): return aim.Still(self.now[0], ts=self.now[1])


def openview(a, b, x, y):
    p = Pair(a, b)
    f = aim.check(p, p.was, x, y, wait=0)          # wait: nothing more happens on this screen
    openview.last = f
    return None if f.say == "changed" else (f.x, f.y)


METHODS = {"none": lambda a, b, x, y: (x, y), "block-ssim": block_ssim, "block-40px": lambda a, b, x, y: one_patch(a, b, x, y, near=40, go=False),
           "one-patch": one_patch, "neighbours": ours, "openview": openview}


def one_page(args):
    path, only = args
    z = np.load(path)
    im = lambda k: np.frombuffer(zlib.decompress(z[k].tobytes()), np.uint8).reshape(1080, 1920)  # noqa: E731
    base, out = im("base"), []
    for i, m in enumerate(json.loads(str(z["meta"]))):
        now, truth = im(f"now{i}"), z[f"truth{i}"]
        was = im(f"was{i}") if f"was{i}" in z else base        # the page had changed by itself since the first picture
        x, y = m["p"][0], m["p"][1]
        r = {"page": m["page"], "event": m["event"], "alike": m["alike"], "text": m["text"], "i": i, "there": len(truth) > 0, "p": m["p"]}
        for name, f in METHODS.items():
            if only and name not in only:
                continue
            t0 = time.perf_counter()
            p = f(was, now, x, y)
            ms = (time.perf_counter() - t0) * 1000
            if p is None:
                v = "refused"
            else:
                q = np.array(p)
                v = "right" if len(truth) and np.abs(truth - q).max(1).min() <= 2.5 else "wrong"
            r[name] = (v, round(ms, 1))
        if "neighbours" in r or "openview" in r:
            f = (openview if "openview" in r else ours).last
            r["say"] = (f.say, round(f.sure, 3), f.candidates, f.why, round(f.x - m["p"][0]), round(f.y - m["p"][1]))
        out.append(r)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set")
    ap.add_argument("--show", type=int, default=0)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--out")
    a = ap.parse_args()
    os.nice(15)
    files = sorted((ROOT / "eval/results/follow" / a.set).glob("*.npz"))
    with ProcessPoolExecutor(4) as ex:
        rows = [r for rs in ex.map(one_page, [(f, a.only) for f in files]) for r in rs]
    names = [m for m in METHODS if not a.only or m in a.only]
    kinds = {"still there": lambda r: r["event"] in STAYS and r["there"], "moved": lambda r: r["event"] in MOVES and r["there"],
             "gone, covered, renamed": lambda r: not r["there"]}
    print(f"{len(rows)} cases, {len(files)} pages")
    res = {}
    for label, k in kinds.items():
        rs = [r for r in rows if k(r)]
        print(f"\n{label}: {len(rs)}")
        for m in names:
            c = defaultdict(int)
            for r in rs:
                c[r[m][0]] += 1
            res[f"{label}/{m}"] = dict(c)
            print(f"  {m:12s} right {c['right']:4d} ({100 * c['right'] / max(1, len(rs)):5.1f} %)   refused {c['refused']:4d}   WRONG {c['wrong']:4d} ({100 * c['wrong'] / max(1, len(rs)):4.1f} %)")
    print()
    for m in names:
        ms = sorted(r[m][1] for r in rows)
        wrong, made = sum(r[m][0] == "wrong" for r in rows), sum(r[m][0] != "refused" for r in rows)
        moved = [r for r in rows if r[m][0] != "refused"]
        print(f"  {m:12s} wrong of the clicks made: {wrong}/{made} = {100 * wrong / max(1, made):.1f} %   median {ms[len(ms) // 2]:.0f} ms, p95 {ms[int(len(ms) * .95)]:.0f} ms")
        res[f"all/{m}"] = {"wrong": wrong, "made": made, "ms": ms[len(ms) // 2]}
    if last := next((m for m in ("openview", "neighbours") if m in names), None):
        by = defaultdict(lambda: defaultdict(int))
        for r in rows:
            by[r["event"]][r[last][0]] += 1
        print(f"\n  {last} by event:", "; ".join(f"{e} " + "/".join(str(c[k]) for k in ("right", "refused", "wrong")) for e, c in sorted(by.items())))
        bad = [r for r in rows if r[last][0] == "wrong"] + [r for r in rows if r[last][0] == "refused" and r["there"]]
        for r in bad[:a.show]:
            print("  ", r[last][0], r["page"], r["event"], r["i"], repr(r["text"][:24]), "alike", r["alike"], "there" if r["there"] else "gone", r["say"])
    if a.out:
        Path(a.out).write_text(json.dumps({"set": a.set, "cases": len(rows), "results": res, "rows": rows}, indent=0))


if __name__ == "__main__":
    main()
