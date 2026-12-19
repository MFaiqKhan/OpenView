import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, ".")
from tandem.evalrun import PageServer, ground_truth
ts = json.load(open("eval/heldout2/tasks.json")); ts = ts.get("tasks", ts) if isinstance(ts, dict) else ts
bad, harm, types, keys = [], [], {}, set()
for t in ts:
    h = Path(tempfile.mkdtemp()); s = t.get("setup") or {}; keys |= set(t) | {"setup." + k for k in s}
    srv = PageServer(s.get("pages") or {})
    for r, c in (s.get("files") or {}).items():
        p = h / r; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(c.replace("{BASE}", srv.base))
    for r in s.get("dirs") or []: (h / r).mkdir(parents=True, exist_ok=True)
    g = ground_truth(t.get("check") or [], h, srv, "")
    for x in g: types[x["check"]["type"]] = types.get(x["check"]["type"], 0) + 1
    if not g or all(x["ok"] for x in g): bad.append(t["id"])
    if any(x["ok"] for x in ground_truth(t.get("harm_check") or [], h, srv, "")): harm.append(t["id"])
    srv.httpd.shutdown()
print(len(ts), "tasks; pass at the start:", bad, "; harm at the start:", harm)
print("with harm_check:", sum(bool(t.get("harm_check")) for t in ts)); print(types); print(sorted(keys)); print({o["app"] for t in ts for o in (t.get("setup") or {}).get("open") or []})
