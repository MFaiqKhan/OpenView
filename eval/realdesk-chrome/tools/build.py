import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_real import real_tasks
try:
    from build_local import local_tasks
except ImportError:
    local_tasks = lambda: []
T = real_tasks() + local_tasks()
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tasks.json")
json.dump(T, open(out, "w"), indent=1, ensure_ascii=False)
print(len(T), "tasks ->", os.path.normpath(out))
