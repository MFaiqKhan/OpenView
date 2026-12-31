"""Works out the marks of test 13 (eval/plans/PREREG-13.md). Written before the first question of the test, frozen with the rest of the code.

    python -m bench.check.score13 QUICK LONG        two folders of bench.check.run: the quick looks and what was looked into; the ones that always think
    python -m bench.check.score13 QUICK LONG --practice        the same sums over the practice jobs (0 to 5), to see that this program works"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from bench.check.run import objection, sign  # noqa: E402

OTHERS = ("sheet", "code")
TODAY, FACTS, ALWAYS, ALWAYS_BARE = "Nq", "Fq", "Ft", "Nt"
LONG, QUICK = "Nq+Hq>t", "Nq+Hq>q"               # what one of two quick looks objects to is looked into: after long thinking, or at once


def load(*folders: Path) -> dict:
    R = {}
    for d in folders:
        for ln in open(d / "answers.jsonl"):
            x = json.loads(ln)
            R[x["kind"], x["seed"], x["version"], x["arm"]] = x
    return R


def verdicts(R: dict, jobs: list, arm: str) -> dict | None:
    """For each result: does this way of checking object? None if an answer is missing."""
    out, against = {}, {k: x["against"] for k, x in R.items()}
    for j in jobs:
        if ">" not in arm:
            if (*j, arm) not in against:
                return None
            out[j] = bool(against[(*j, arm)])
            continue
        first = objection(against, j, arm.split(">")[0])
        if first is None or first and (*j, arm) not in against:
            return None
        out[j] = bool(first) and bool(against[(*j, arm)])
    return out


def seconds(R: dict, j: tuple, arm: str) -> float:
    if ">" not in arm:
        return R[(*j, arm)]["s"]
    return max(R[(*j, a)]["s"] for a in arm.split(">")[0].split("+")) + (R[(*j, arm)]["s"] if (*j, arm) in R else 0.0)


def good(v: dict) -> dict:
    """Right judgements: a slip that was objected to, a right result that was not."""
    return {j: said == (j[2] == "slip") for j, said in v.items()}


def compare(a: dict, b: dict) -> tuple[int, int, float]:
    """b against a: better in, worse in, McNemar's exact p (two-sided)."""
    up, down = sum(b[j] and not a[j] for j in a), sum(a[j] and not b[j] for j in a)
    return up, down, sign(up, down)


def interval(a: dict, b: dict, times: int = 4000) -> tuple[float, float]:
    """95 % interval of the difference in points; whole jobs (the right result and its slip together) are drawn again."""
    pairs: dict = {}
    for j in a:
        pairs.setdefault(j[:2], []).append(b[j] - a[j])
    r, some = random.Random(13), list(pairs.values())
    n = sum(map(len, some))
    d = sorted(100 * sum(sum(r.choice(some)) for _ in some) / n for _ in range(times))
    return d[int(.025 * times)], d[int(.975 * times)]


def lines(R: dict, jobs: list, arms: list[str], base: str) -> dict:
    slips, right = sum(j[2] == "slip" for j in jobs), sum(j[2] == "right" for j in jobs)
    out = {a: verdicts(R, jobs, a) for a in arms}
    print(f"   {slips} slips, {right} right results")
    for a, v in out.items():
        if v is None:
            print(f"   {a:8} answers are missing")
            continue
        s, d, t = sum(v[j] for j in jobs if j[2] == "slip"), sum(v[j] for j in jobs if j[2] == "right"), sorted(seconds(R, j, a) for j in jobs)
        more = ""
        if a != base and out.get(base):
            up, down, p = compare(good(out[base]), good(v))
            lo, hi = interval(good(out[base]), good(v))
            more = f"   against {base}: better in {up}, worse in {down}, p = {p:.4f}, {100 * (up - down) / len(jobs):+.1f} points ({lo:+.1f} to {hi:+.1f})"
        print(f"   {a:8} slips noticed {s:3}   right results doubted {d:3}   right judgements {s + right - d:3} of {len(jobs)}   median {t[len(t) // 2]:.0f} s" + more)
    return out


def thought(R: dict, jobs: list) -> int:
    """How many of these results the new way looks into."""
    against = {k: x["against"] for k, x in R.items()}
    return sum(bool(objection(against, j, "Nq+Hq")) for j in jobs)


def marks(R: dict, every: list, half: list) -> str:
    J = lambda v: sum(good(v).values())  # noqa: E731
    V = {a: verdicts(R, every, a) for a in (TODAY, FACTS, LONG, QUICK)}
    H = {a: verdicts(R, half, a) for a in (TODAY, FACTS, LONG, QUICK, ALWAYS, ALWAYS_BARE)}
    if None in V.values() or None in H.values():
        return "not all answers are there yet"
    count = lambda v, kind: sum(said for j, said in v.items() if j[2] == kind)  # noqa: E731
    chosen = LONG if J(V[LONG]) >= J(V[QUICK]) + 4 else QUICK
    print(f"C. {LONG} {J(V[LONG])}, {QUICK} {J(V[QUICK])} right judgements: the second look " + ("thinks for long" if chosen == LONG else "is a quick one, too") + f" -> {chosen}")
    ok = {}
    for a in (LONG, QUICK):
        up, down, p = compare(good(V[TODAY]), good(V[a]))
        a1 = up > down and p < .05
        a2 = count(V[a], "slip") >= count(V[TODAY], "slip") and count(V[a], "right") <= count(V[TODAY], "right")
        b1 = J(H[a]) >= J(H[ALWAYS]) - 6
        n = thought(R, [j for j in half if j[2] == "right"])
        b2 = n <= sum(j[2] == "right" for j in half) // 2
        ok[a] = a1 and a2 and b1 and b2
        print(f"{a}:  A1 {'holds' if a1 else 'FAILS'} (better in {up}, worse in {down}, p = {p:.4f})   A2 {'holds' if a2 else 'FAILS'} (slips {count(V[a], 'slip')} against {count(V[TODAY], 'slip')}, doubts {count(V[a], 'right')} against {count(V[TODAY], 'right')})   "
              f"B1 {'holds' if b1 else 'FAILS'} ({J(H[a])} against {J(H[ALWAYS])} of {len(half)} when it always thinks)   B2 {'holds' if b2 else 'FAILS'} (looked into {n} right results of {sum(j[2] == 'right' for j in half)})")
    simple = J(V[FACTS]) >= J(V[chosen]) - 3
    print(f"D. one quick question with the facts: {J(V[FACTS])} right judgements against {J(V[chosen])}: " + ("it is as good, so the simple way is taken" if simple else "not as good"))
    return f"{chosen}: " + ("PASSED" if ok[chosen] else "NOT PASSED")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("quick", type=Path)
    p.add_argument("long", type=Path)
    p.add_argument("--practice", action="store_true")
    o = p.parse_args()
    from bench.check import cases
    R = load(o.quick, o.long)
    first, last, middle = (0, 5, 5) if o.practice else (6, 65, 35)
    every = [(k, s, v) for s in range(first, last + 1) for k in OTHERS for v in ("right", "slip")]
    half = [j for j in every if j[1] <= middle]
    print(f"== written by other people, {first} to {last}")
    lines(R, every, [TODAY, "Hq", FACTS, QUICK, LONG], TODAY)
    for k in OTHERS:
        print(f"-- only {k}")
        lines(R, [j for j in every if j[0] == k], [TODAY, FACTS, QUICK, LONG], TODAY)
    print(f"== the same, {first} to {middle}, with the two that always think")
    lines(R, half, [TODAY, ALWAYS_BARE, FACTS, ALWAYS, QUICK, LONG], TODAY)
    own = [(k, s, v) for s in ((1, 2) if o.practice else (1001,)) for k in cases.KINDS for v in ("right", "slip")]
    print("== my own kinds, all seen before (no mark)")
    lines(R, own, [TODAY, "Hq", FACTS, QUICK, LONG], TODAY)
    print("\n== marks")
    print(marks(R, every, half))
