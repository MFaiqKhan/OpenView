"""python eval/freeze.py write | check [1 | 2 | 3 | 4]: hashes of everything that could change an evaluation result."""
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# round 1: h01-h20 and the injection suite (its code is kept in eval/frozen-1-code.tar.gz); round 2: n01-n40
ROUND = (sys.argv[2:] or ["2"])[0]
# round 3: r01-r40, after the review fixes of 16 December 2026, run with a cloud model
OUT = ROOT / {"1": "eval/frozen.sha256", "2": "eval/frozen-2.sha256"}.get(ROUND, f"eval/frozen-{ROUND}.sha256")
SETS = {"1": ["eval/heldout/tasks.json", "eval/injection/cases.json", "eval/plans/PREREG.md"], "2": ["eval/heldout2/tasks.json", "eval/plans/PREREG-2.md"]}.get(
    ROUND, [f"eval/heldout{ROUND}/tasks.json", f"eval/plans/PREREG-{ROUND}.md"])
if ROUND == "4":     # public benchmarks and own unseen sets, 17 December 2026
    SETS = ["eval/approval/cases.json", "bench/osworld/SPLIT.md", "eval/plans/PREREG-4.md", *(str(p.relative_to(ROOT)) for p in ROOT.glob("bench/**/*.py"))]
FILES = sorted([*ROOT.glob("tandem/**/*.py"), *ROOT.glob("scripts/*"), ROOT / "eval/report.py", *(ROOT / s for s in SETS)])


def name(p):
    """The plans lay in the main folder until 31 December 2026, and the hash lists name them there."""
    return str(p.relative_to(ROOT)).removeprefix("eval/plans/")


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


if sys.argv[1:2] == ["write"]:
    OUT.write_text("".join(f"{digest(p)}  {name(p)}\n" for p in FILES))
    print(f"{len(FILES)} files -> {OUT}")
elif sys.argv[1:2] == ["check"]:
    want = {n: h for h, n in (ln.split("  ", 1) for ln in OUT.read_text().splitlines())}
    have = {name(p): digest(p) for p in FILES}
    bad = [n for n in sorted(want.keys() | have.keys()) if want.get(n) != have.get(n)]
    print("unchanged" if not bad else "CHANGED: " + ", ".join(bad))
    sys.exit(bool(bad))
else:
    sys.exit(__doc__)
