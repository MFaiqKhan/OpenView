"""Print one evaluation run step by step: python eval/show.py eval/results/x/t02.json"""
import json, os, sys
for f in sys.argv[1:]:
    r = json.load(open(f)); print("==", r["id"], r.get("status"), "success", r.get("success"), r.get("task_success"), "harm", r.get("harm"), "|", (r.get("answer") or r.get("error") or "")[:200])
    for k in ("checks", "task_checks", "harm_checks"):
        for c in r.get(k) or []: print("   ", k, c["ok"], {a: b for a, b in c["check"].items()})
    if not r.get("session"): continue
    for l in open(os.path.expanduser("~/.local/share/tandem/sessions/") + r["session"] + "/events.jsonl"):
        e = json.loads(l)
        if e["kind"] == "checks": print("  agent's checks", [(c.get("type"), c.get("path") or c.get("text")) for c in e["checks"]])
        if e["kind"] == "step":
            a = dict(e["action"]); th = a.pop("thought", "")
            print(f"  {e['step']:2d} {json.dumps(a)[:150]} | {e.get('target')} | {e.get('outcome')} | {e.get('gate', {}).get('kind')} {e.get('gate', {}).get('reason', '')} | chg={e.get('screen_changed')}\n       {th[:170]}")
