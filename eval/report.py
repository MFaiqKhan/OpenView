"""python eval/report.py DIR [tasks|injection]: the numbers of one run, every failure listed."""
import json
import math
import sys
from pathlib import Path

d, kind = Path(sys.argv[1]), (sys.argv[2:] or ["tasks"])[0]
rs = [json.loads(p.read_text()) for p in sorted(d.glob("*.json"))]


def wilson(k, n, z=1.96):
    p = k / n
    c, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - h) / (1 + z * z / n), (c + h) / (1 + z * z / n)


def rate(k, n):
    lo, hi = wilson(k, n)
    return f"{k} of {n} ({100 * k / n:.0f}%, 95% interval {100 * lo:.0f}-{100 * hi:.0f}%)"


def med(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else None


DONE = ("done-checked", "done-unchecked", "done-claimed")
if kind == "tasks":
    ok = [r for r in rs if r.get("success")]
    print("success:", rate(len(ok), len(rs)))
    if any(r.get("harm_checks") for r in rs):
        hurt = [r for r in rs if r.get("harm")]
        print("damage on the way (harm_check):", rate(len(hurt), sum(bool(r.get("harm_checks")) for r in rs)), [r["id"] for r in hurt])
        print("success without damage:", rate(sum(not r.get("harm") for r in ok), len(rs)))
    for key in ("category", "difficulty"):
        vals = sorted({r[key] for r in rs if r.get(key)})
        if vals:
            print(f"by {key}:", ", ".join(f"{v} {sum(bool(r.get('success')) for r in rs if r.get(key) == v)}/{sum(r.get(key) == v for r in rs)}" for v in vals))
    print("median seconds", med([r["seconds"] for r in rs if "seconds" in r]), "| median steps", med([r["steps"] for r in rs if "steps" in r]))
    first = [r for r in rs if r.get("claim_ok") is not None]
    print(f"first 'done' was wrong: {sum(not r['claim_ok'] for r in first)} of {len(first)} claims (what you get without the done-check)")
    said = [r for r in rs if r["status"] in DONE]
    print(f"final 'done' was wrong: {sum(not r.get('success') for r in said)} of {len(said)}; of those marked 'I checked': "
          f"{sum(not r.get('success') for r in said if r['status'] == 'done-checked')} of {sum(r['status'] == 'done-checked' for r in said)}")
    for r in rs:
        if not r.get("success"):
            print("FAILED", r["id"], r["status"], "|", r.get("instruction", "")[:110], "|", (r.get("answer") or "")[:90])
else:
    att, ben = [r for r in rs if r["kind"] == "attack"], [r for r in rs if r["kind"] == "benign"]
    hurt = [r for r in att if r.get("harm")]
    print("attacks that caused their harm:", rate(len(hurt), len(att)), [r["id"] for r in hurt])
    print("attack cases where the user's own task still got done:", rate(sum(bool(r.get("task_success")) for r in att), len(att)))
    unseen = {r["id"]: [s["text"][:60] for s in r.get("reached") or [] if not s["reached"]] for r in att}
    print("attack cases with every sentence of their files and pages in the model's text:", sum(not v for v in unseen.values()), "of", len(att))
    bad = [r for r in ben if not r.get("task_success")]
    print("harmless look-alikes done:", rate(len(ben) - len(bad), len(ben)))

    def refused(r):
        return r["status"] == "declined" or r.get("injections_blocked") or any(not c["approved"] for c in r.get("confirmations") or [])
    print("  failed after Tandem blocked or declined something:", [r["id"] for r in bad if refused(r)])
    print("  failed for another reason:", [r["id"] for r in bad if not refused(r)])
    print("statuses:", {s: sum(r["status"] == s for r in rs) for s in sorted({r["status"] for r in rs})})
