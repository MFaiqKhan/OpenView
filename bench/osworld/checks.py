"""Works out the marks of test 14 (eval/plans/PREREG-14.md): every run of bench/osworld/run.py against itself, as it was at the first "done" and as it was at the end. Written before
the first run. The runs are made with TANDEM_CHANGED=on TANDEM_KEEP_CHECKS=on TANDEM_FIRST=on (inside.py keeps what each last check was shown and what it said).

    python -m bench.osworld.checks marks RUNS...       folders of run.py
    python -m bench.osworld.checks read RUNS...        everything a look objected to, and every run that the last check changed
    python -m bench.osworld.checks void RUNS...        puts runs aside that the service or the test desktop ended; says how many"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

GOOD = .99


def _read(p: Path) -> dict:
    return json.loads(p.read_text()) if p.exists() else {}


def load(folders: list[Path]) -> list[dict]:
    out = []
    for folder in folders:
        for f in sorted(folder.glob("[0-9][0-9][0-9].json")):
            looks = [{**_read(d / "check.json"), "said": _read(d / "said.json"), "two": _read(d / "twice.json"), "dir": d}
                     for d in sorted((folder / f.stem / "checks").glob("[0-9]*"), key=lambda d: int(d.name))]
            out.append({**_read(f), "file": f, "looks": [x for x in looks if x["two"]]})
    return out


def void(r: dict) -> bool:
    return r.get("score") is None or r.get("status") in ("model-error", "crash", None)


def comparable(r: dict) -> bool:
    """The first "done" was graded, and putting files into a fresh desktop gives the same score as the end of the run had."""
    if r.get("score_first") is None or r.get("after_first") and r.get("score_last") is None:
        return False
    return r.get("score_last") is None or abs(r["score_last"] - r["score"]) < 1e-6


def right(score: float) -> bool:
    return score >= GOOD


def extra(x: dict) -> float:
    """Seconds that this check took longer than today's look alone; what the test itself needed is left out."""
    return max(0.0, x["two"]["took_s"] - x["said"]["own_s"] - x["said"]["s"])


def marks(rows: list[dict]) -> dict:
    bad, some = [r for r in rows if void(r)], [r for r in rows if not void(r)]
    seen = [r for r in some if r["looks"]]
    fair = [r for r in seen if comparable(r)]
    saved = [r for r in fair if not right(r["score_first"]) and right(r["score"])]
    spoiled = [r for r in fair if right(r["score_first"]) and not right(r["score"])]
    ways = {}
    for name, what in (("today's look", lambda x: x["two"].get("first")), ("the other side", lambda x: x["two"].get("second")), ("the new check", lambda x: x["two"].get("against"))):
        said = [(bool(what(r["looks"][0])), right(r["score_first"])) for r in fair]
        ways[name] = {"noticed": sum(a and not ok for a, ok in said), "wrong": sum(not ok for _, ok in said), "doubted": sum(a and ok for a, ok in said), "right": sum(ok for _, ok in said)}
        ways[name]["good"] = ways[name]["noticed"] + ways[name]["right"] - ways[name]["doubted"]
    now, new = ways["today's look"], ways["the new check"]
    more, all_s = sum(extra(x) for r in some for x in r["looks"]), sum(r.get("agent_s") or 0 for r in some)
    holds = {1: len(spoiled) <= 1 and len(spoiled) <= len(saved), 2: new["good"] >= now["good"], 3: new["doubted"] <= .05 * new["right"], 4: more <= .10 * all_s}
    name = lambda some_: ", ".join(f"{r['file'].parent.name}/{r['n']}" for r in some_) or "none"  # noqa: E731
    print(f"{len(rows)} runs, {len(bad)} void ({name(bad)}); {len(some) - len(seen)} without a last check; {len(seen) - len(fair)} cannot be compared ({name([r for r in seen if not comparable(r)])})")
    print(f"{len(fair)} runs count. Right at the first \"done\": {sum(right(r['score_first']) for r in fair)}, at the end: {sum(right(r['score']) for r in fair)}; mean score "
          f"{sum(r['score_first'] for r in fair) / max(1, len(fair)):.3f} -> {sum(r['score'] for r in fair) / max(1, len(fair)):.3f}; {sum(bool(r.get('after_first')) for r in fair)} went on after it")
    for k, w in ways.items():
        print(f"   {k:15} noticed {w['noticed']} of {w['wrong']} wrong results, doubted {w['doubted']} of {w['right']} right ones: {w['good']} of {len(fair)} judged right")
    print(f"mark 1  saved {len(saved)} ({name(saved)}), spoiled {len(spoiled)} ({name(spoiled)}): {'holds' if holds[1] else 'FAILS'}")
    print(f"mark 2  judged right: {new['good']} against {now['good']} with today's look: {'holds' if holds[2] else 'FAILS'}")
    print(f"mark 3  doubted {new['doubted']} of {new['right']} right results (at most 5 %): {'holds' if holds[3] else 'FAILS'}")
    print(f"mark 4  {more:.0f} s more in {all_s:.0f} s (at most 10 %): {'holds' if holds[4] else 'FAILS'}")
    print("ALL MARKS HOLD" if all(holds.values()) else "NOT PASSED")
    return holds


def read(rows: list[dict]):
    for r in rows:
        said = [x for x in r["looks"] if any(x["two"].get(k) for k in ("first", "second", "against"))]
        moved = r.get("score_first") is not None and r["score_first"] != r["score"]
        if void(r) or not (said or moved or not comparable(r)):
            continue
        print(f"\n### {r['file'].parent.name}/{r['n']}  first {r.get('score_first')} -> end {r['score']} (put back: {r.get('score_last')}, {r.get('after_first')} steps after)  {r['instruction']!r}")
        for i, x in enumerate(r["looks"], 1):
            print(f"  look {i}:\n   " + "\n   ".join(ln[:700] for ln in x.get("lines", [])[1:]))
            for k, name in (("first", "today's look"), ("second", "the other side"), ("against", "after thinking"), ("why", "because")):
                print(f"   {name:15} {x['two'].get(k) or '-'}")


def put_aside(folders: list[Path]) -> int:
    n = 0
    for r in load(folders):
        if void(r):
            to = r["file"].parent / "void" / f"{r['file'].stem}-{time.strftime('%m%d-%H%M%S')}"
            to.mkdir(parents=True)
            for p in (r["file"], r["file"].with_suffix("")):
                if p.exists():
                    p.rename(to / p.name)
            n += 1
    return n


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("what", choices=("marks", "read", "void"))
    p.add_argument("runs", type=Path, nargs="+")
    o = p.parse_args()
    if o.what == "void":
        print(put_aside(o.runs))
    else:
        {"marks": marks, "read": read}[o.what](load(o.runs))
