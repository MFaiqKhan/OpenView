"""Do the objections of test 13 name the slip that was really there? Forty slips that were noticed, ten of each way, in mixed order and without the name of the way.
Written before any answer of the test was read (eval/plans/PREREG-13.md, "Also reported").

    python -m bench.check.blind show QUICK LONG            prints them with numbers; which way said what goes into QUICK/blind-key.json, which is not opened before judging
    python -m bench.check.blind count QUICK yynyp...       one letter for each: y = names it, p = names it among wrong things or only roughly, n = something else"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from bench.check.run import job  # noqa: E402
from bench.check.score13 import OTHERS, load  # noqa: E402

WAYS = ("Nq", "Nq+Hq>t", "Fq", "Ft")


def show(quick: Path, long: Path, each: int = 10):
    R, r, some = load(quick, long), random.Random(1313), []
    for way in WAYS:
        said = sorted(k for k, x in R.items() if k[0] in OTHERS and k[2] == "slip" and k[3] == way and x["against"])
        some += r.sample(said, min(each, len(said)))
    r.shuffle(some)
    (quick / "blind-key.json").write_text(json.dumps(some))
    for i, k in enumerate(some, 1):
        print(f"\n{i}. {k[0]} {k[1]}\n   the slip: {job(k[0], k[1]).what}\n   it says:  {R[k]['against']}")


def count(quick: Path, marks: str):
    some = json.loads((quick / "blind-key.json").read_text())
    if len(marks) != len(some) or set(marks) - set("ypn"):
        raise SystemExit(f"{len(some)} letters are needed, y, p or n; there are {len(marks)}")
    for way in WAYS:
        mine = [m for m, k in zip(marks, some) if k[3] == way]
        print(f"{way:9} {len(mine)} read: {mine.count('y')} name the slip, {mine.count('p')} roughly, {mine.count('n')} say something else")


if __name__ == "__main__":
    show(Path(sys.argv[2]), Path(sys.argv[3])) if sys.argv[1] == "show" else count(Path(sys.argv[2]), sys.argv[3])
