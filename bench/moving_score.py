"""The tables and the pass marks for the registered runs of moving_targets.py (docs: click check research, 22 December 2026).
    .venv/bin/python bench/moving_score.py eval/results/moving/final"""
import json
import math
import sys
from pathlib import Path

WAYS = ("after-1.0", "after-0.3", "after-0.2", "update", "follow", "listed")


def share(k, n):
    """k of n and its 95 % interval (Wilson)."""
    if not n:
        return "-"
    z, p = 1.96, k / n
    m, h = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return f"{k} of {n} = {100 * p:.0f} % ({100 * max(0, m - h):.0f}-{100 * min(1, m + h):.0f})"


def table(rows, title, by="speed"):
    print(f"\n{title}\n")
    cols = sorted({r[by] for r in rows})
    print("| Way | " + " | ".join(f"{c} px/s" if by == "speed" else str(c) for c in cols) + " | all | wrong button | nothing hit | refused | median time |\n|" + "---|" * (len(cols) + 6))
    for how in [w for w in WAYS if any(r["how"] == w for r in rows)]:
        q = [r for r in rows if r["how"] == how and "got" in r]
        n = lambda rs, g: sum(r["got"] == g for r in rs)      # noqa: E731
        cell = lambda rs: f"{n(rs, 'right')}/{len(rs)}"      # noqa: E731
        ms = sorted(r["ms"] for r in q)
        print(f"| {how} | " + " | ".join(cell([r for r in q if r[by] == c]) for c in cols) + f" | {share(n(q, 'right'), len(q))} | {n(q, 'wrong')} | {n(q, 'missed')} | {n(q, 'refused')} | {ms[len(ms) // 2] if ms and ms[-1] else '-'} ms |")


def mark(rows, name):
    q = [r for r in rows if "got" in r]
    right, wrong, made = (sum(f(r["got"]) for r in q) for f in (lambda g: g == "right", lambda g: g == "wrong", lambda g: g != "refused"))
    a, b = right >= 0.9 * len(q), wrong <= 0.01 * made
    print(f"{name}: right {share(right, len(q))} -> {'PASS' if a else 'FAIL'}; another button {wrong} of {made} clicks -> {'PASS' if b else 'FAIL'}; not valid: {len(rows) - len(q)}")
    return a and b


def main(stem):
    runs = {(k, b): json.loads(p.read_text()) for k in (1, 2, 3) for b in ("firefox", "chrome") if (p := Path(f"{stem}-{k}-{b}.json")).exists()}
    for (k, b), rows in runs.items():
        table(rows, f"run {k}, {b}")
    both = lambda *ks, how=None: [r for (k, b), rows in runs.items() if k in ks for r in rows if how in (None, r["how"])]      # noqa: E731
    table(both(1), "run 1, both browsers")
    for how in ("follow", "listed"):
        table(both(1, 2, how=how), f"{how} in runs 1 and 2, by scene", "scene")
    print()
    for how in ("follow", "listed"):
        for ks, what in (((1, 2), "1 s of thinking (runs 1 and 2)"), ((3,), "3 s of thinking (run 3)")):
            if rows := both(*ks, how=how):
                mark(rows, f"{how}, {what}")
    for r in both(1, 2, 3):
        if r["how"] in ("follow", "listed") and r.get("got") != "right":
            print("  ", r["how"], r["scene"], r["speed"], r.get("got", "not valid"), "|", (r.get("said") or "")[:110], "| side", r.get("side") and round(r["side"]), "along", r.get("along") and round(r["along"]))
    void = {}
    for r in both(1, 2, 3):
        if "got" not in r:
            void[r["said"], r["how"]] = void.get((r["said"], r["how"]), 0) + 1
    print("not valid:", void)


if __name__ == "__main__":
    main(sys.argv[1])
