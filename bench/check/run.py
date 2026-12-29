"""Asks OpenView's last check (brain.review) about the made-up jobs of cases.py and the jobs of other people in others.py: the right result and the one with a
small slip, with and without the exact difference of the files, quickly and after long thinking.

    python -m bench.check.run ask OUT --kinds own --seeds 1001,1002 --arms Nq,Nt,Fq,Fr,Ft     (finished answers are kept: start it again after a stop)
    python -m bench.check.run ask OUT --kinds others --seeds 6-35 --arms Nq,Fq
    python -m bench.check.run table OUT"""
from __future__ import annotations

import argparse
import atexit
import base64
import concurrent.futures as cf
import contextlib
import json
import math
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
# the letter: are the exact differences shown (F) or not (N)? H: only GOAL and the differences, as a small question of its own (Brain.held_against)
# q: at once, temperature 0, as OpenView asks today; r: at once, once more at 0.7; t: the longest thinking of the service
# "Fq>t": what Fq objected to is looked into once more, after the longest thinking (">q": at once); if Fq had nothing to object, nothing is asked (Brain.confirm).
# "Nq+Hq>t": the same with what either of the two quick looks objected to
ARMS = {a + b: (a != "N", warm, long) for a in "NFH" for b, warm, long in (("q", 0.0, False), ("r", 0.7, False), ("t", 0.0, True))}


def job(kind: str, seed: int):
    from bench.check import cases, others
    return (others if kind in others.KINDS else cases).case(kind, seed)


def objection(against: dict, j: tuple, first: str) -> str | None:
    """What the quick looks "Nq+Hq" had against this result, "" if nothing, None if one of them was not asked yet."""
    some = [against.get((*j, a)) for a in first.split("+")]
    if None in some:
        return None
    some = [x for x in dict.fromkeys(some) if x]
    return some[0] if len(some) == 1 else " ".join(f"({i}) {x}" for i, x in enumerate(some, 1))


def files(kinds: list[str], seeds: list[int]):
    """The jobs of cases.py and others.py, and how their evidence is made."""
    from bench.check.cases import shown
    from tests import fakes  # noqa: F401  its temporary folder is taken away at the end
    return [(k, s, v) for s in seeds for k in kinds for v in ("right", "slip")], lambda k, s, v, facts: shown(job(k, s), v, facts)


def ask(out: Path, source, arms: list[str], workers: int):
    """source() -> the results to be checked, (kind, seed, version), and a function (kind, seed, version, facts) -> (what the check reads, a picture as JPEG or None)."""
    for k, v in dict(TANDEM_MODEL="deepseek", TANDEM_SERVICE="tokenrouter", TANDEM_API_MODEL="deepseek/deepseek-v4.1-flash-1214-free", TANDEM_API_PICTURES="1", TANDEM_ONLY_SERVICE="1", TANDEM_SECOND="off").items():
        os.environ.setdefault(k, v)              # one named free model, and no other in its place
    from tandem.brain import Brain
    from tandem import cloud                     # before the helpers of the tests: they point the folder of the settings somewhere else
    out.mkdir(parents=True, exist_ok=True)
    # the user's own OpenView must not learn anything from this test: the saved services are only linked, its notes stay as they are
    mine = Path(tempfile.mkdtemp(prefix="check-services-"))
    atexit.register(shutil.rmtree, mine, True)
    for f in cloud.services_dir().iterdir():
        if f.suffix in (".json", ".key"):
            (mine / f.name).symlink_to(f)
    cloud.services_dir = lambda: mine
    results, make = source()
    if "tests.fakes" in sys.modules:
        atexit.register(shutil.rmtree, sys.modules["tests.fakes"].TMP, True)
    lock, stop, own = threading.Lock(), threading.Event(), threading.local()
    f = out / "answers.jsonl"
    have = {(x["kind"], x["seed"], x["version"], x["arm"]): x["against"] for x in map(json.loads, open(f))} if f.exists() else {}
    todo = [(*x, a) for i in range(0, len(results), 24) for a in arms for x in results[i:i + 24] if (*x, a) not in have        # in small portions, so that a stop leaves whole ones
            and (">" not in a or objection(have, x, a.split(">")[0]))]
    print(len(todo), "questions", flush=True)
    seen: dict = {}

    def evidence(k, s, v, facts):
        with lock:                               # made one after the other: they share OpenView's switches
            if (k, s, v, facts) not in seen:
                text, pic = make(k, s, v, facts)
                seen[k, s, v, facts] = text, base64.b64encode(pic).decode() if pic else None
                (out / "evidence").mkdir(exist_ok=True)
                (out / "evidence" / f"{k}-{s}-{v}-{'facts' if facts else 'none'}.txt").write_text(text)
            return seen[k, s, v, facts]

    def one(job):
        k, s, v, arm = job
        if stop.is_set():
            return
        first, _, then = arm.partition(">")
        facts, warm, long = (True, 0.0, then == "t") if then else ARMS[arm]
        text, pic = evidence(k, s, v, facts)
        b = getattr(own, "b", None) or cloud.make_brain("deepseek")
        if not hasattr(own, "b"):
            own.b, chat = b, b._chat
            b._chat = lambda m, schema=None, timeout=180: chat(m, schema, 400)
        b.temperature, b.changes, b.parts, b.unseen, b.why = warm, [], [], [], ""
        t0 = time.monotonic()
        try:
            with cloud.thinking_long() if long else contextlib.nullcontext():
                against, _ = Brain.confirm(b, text, objection(have, (k, s, v), first), "", pic) if then else b.held_against(text) if arm[0] == "H" else b.review(text, "", pic)
        except Exception as e:  # noqa: BLE001
            print("no answer", *job, str(e)[:150], flush=True)
            if "used up" in str(e) or "daily" in str(e):
                stop.set()
            return
        with lock, open(f, "a") as o:
            o.write(json.dumps({"kind": k, "seed": s, "version": v, "arm": arm, "against": against, "unseen": b.unseen, "parts": b.parts, "changes": b.changes, "why": b.why, "s": round(time.monotonic() - t0, 2), "calls": list(b.calls)[-3:]}) + "\n")
    with cf.ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, todo))
    print("done", time.strftime("%T"), "stopped by the limit" if stop.is_set() else "", flush=True)


def sign(a: int, b: int) -> float:
    """McNemar, exact, two-sided."""
    n = a + b
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(a, b) + 1)) / 2 ** n) if n else 1.0


def table(out: Path):
    from bench.check.others import KINDS as OTHERS
    R = {}
    for x in map(json.loads, open(out / "answers.jsonl")):
        R[x["kind"], x["seed"], x["version"], x["arm"]] = x
    against = {k: x["against"] for k, x in R.items()}
    for arm in [*sorted({k[3] for k in R if ">" in k[3]}), "Nq+Hq", "Fq+Hq"]:            # worked out: several quick looks at the same time, and what is looked into only where one of them objected
        first, _, then = arm.partition(">")
        for j in {k[:3] for k in against}:
            if (text := objection(against, j, first)) is None or then and text and (*j, arm) not in against:
                continue
            s = max(R[(*j, a)]["s"] for a in first.split("+"))
            R[(*j, arm)] = {"against": text, "s": s} if not then else {**R[(*j, arm)], "s": s + R[(*j, arm)]["s"], "asked": 1} if text else {"against": "", "s": s, "asked": 0}
    jobs, arms = sorted({k[:3] for k in R}), [a for a in dict.fromkeys([*ARMS, *sorted({k[3] for k in R})]) if any(k[3] == a for k in R)]
    whole = [j for j in jobs if all((*j, a) in R for a in arms)]
    print(f"{len(jobs)} results asked about, {len(whole)} with an answer in every arm {arms}")
    said = {(j, a): bool(R[(*j, a)]["against"]) for j in whole for a in arms}
    # thinks only if the two quick answers do not agree
    for name, q, r, t in ((a + "v", a + "q", a + "r", a + "t") for a in "NFH"):
        if {q, r, t} <= set(arms):
            said |= {(j, name): said[j, q] if said[j, q] == said[j, r] else said[j, t] for j in whole}
            arms.append(name)
            print(f"{name}: the two quick answers differ in {sum(said[j, q] != said[j, r] for j in whole)} of {len(whole)}")
    for title, pick in (("all", whole), ("made up by me, kinds seen before", [j for j in whole if j[0] not in OTHERS]), ("written by other people", [j for j in whole if j[0] in OTHERS])):
        if not pick:
            continue
        slips, right = [j for j in pick if j[2] == "slip"], [j for j in pick if j[2] == "right"]
        print(f"\n== {title}: {len(slips)} slips, {len(right)} right results")
        for a in arms:
            t = sorted(R[(*j, a)]["s"] for j in pick if (*j, a) in R)
            print(f"  {a}: slips noticed {sum(said[j, a] for j in slips):3} ({100 * sum(said[j, a] for j in slips) / max(1, len(slips)):3.0f} %)   right results doubted {sum(said[j, a] for j in right):3} "
                  f"({100 * sum(said[j, a] for j in right) / max(1, len(right)):3.0f} %)" + (f"   looked into: {sum(R[(*j, a)]['asked'] for j in pick)}" if ">" in a else "") + (f"   median {t[len(t) // 2]:.1f} s, at most {t[-1]:.0f}" if t else ""))
        for a, b in (("Nq", "Fq"), ("Nq", "Gq"), ("Fq", "Gq"), ("Nq", "Nt"), ("Fq", "Ft"), ("Gq", "Gt"), ("Nt", "Fq"), ("Nt", "Gq"), ("Fq", "Fv"), ("Ft", "Fv"), ("Gq", "Gv"), ("Gt", "Gv")):
            if a in arms and b in arms and not set("+>") & set(a + b):
                for what, some, good in (("slips", slips, True), ("right", right, False)):
                    up, down = sum(said[j, b] == good != said[j, a] for j in some), sum(said[j, a] == good != said[j, b] for j in some)
                    print(f"  {a} -> {b}, {what}: better in {up}, worse in {down}, p = {sign(up, down):.4f}")
    print("\nby kind (slips noticed / right results doubted)")
    for k in dict.fromkeys(j[0] for j in whole):
        some = [j for j in whole if j[0] == k]
        print(f"  {k:10}", "  ".join(f"{a} {sum(said[j, a] for j in some if j[2] == 'slip')}/{sum(said[j, a] for j in some if j[2] == 'right')} of {len(some) // 2}" for a in arms))


def read(out: Path, arms: list[str]):
    """What the check objected to, next to the slip that is really there, to be read by a person."""
    for x in sorted(map(json.loads, open(out / "answers.jsonl")), key=lambda x: (x["arm"], x["version"], x["kind"], x["seed"])):
        if x["arm"] in arms and (x["against"] or x["version"] == "slip"):
            c = job(x["kind"], x["seed"])
            print(f"{x['arm']} {x['kind']}-{x['seed']} " + (f"SLIP: {c.what}\n      SAID: {x['against'] or '-- nothing --'}" if x["version"] == "slip" else f"IS RIGHT, but doubted: {x['against']}") + (f"\n      WHY: {x['why']}" if x.get("why") else ""))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("what", choices=("ask", "table", "read"))
    p.add_argument("out", type=Path)
    p.add_argument("--kinds", default="own")
    p.add_argument("--seeds", default="")
    p.add_argument("--arms", default="Nq,Fq")
    p.add_argument("--workers", type=int, default=3)
    o = p.parse_args()
    if o.what == "table":
        table(o.out)
    elif o.what == "read":
        read(o.out, o.arms.split(","))
    else:
        from bench.check import cases, others
        ks = {"own": cases.KINDS, "others": others.KINDS}.get(o.kinds) or o.kinds.split(",")
        seeds = [n for x in o.seeds.split(",") for n in range(int(x.partition("-")[0]), int(x.rpartition("-")[2]) + 1)]
        ask(o.out, lambda: files(list(ks), seeds), o.arms.split(","), o.workers)
