"""Five everyday jobs with OpenView, in a hidden Ubuntu desktop (OSWorld's container), checked by code (jobs.py).

  TANDEM_SERVICE=... TANDEM_API_MODEL=... python bench/everyday/run.py run --kinds files-sort,doc-letter --seeds 1,2 --out eval/results/everyday/dev1
  python bench/everyday/run.py table eval/results/everyday/dev1
  python bench/everyday/run.py check eval/results/everyday/dev1       checks the kept files once more

One result per task, finished ones are skipped. Jobs that look something up reach the internet, but not the home network or this computer; the others
have no internet at all. Python packages openpyxl and python-docx: in ~/.cache/tandem-bench/jobs-site."""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(HERE), str(ROOT / "bench/osworld")]
sys.path.append(str(Path.home() / ".cache/tandem-bench/jobs-site"))
import jobs  # noqa: E402
import run as osw  # noqa: E402  bench/osworld/run.py ... unless this file is called run, too

if not hasattr(osw, "DESKTOP"):
    import importlib.util
    spec = importlib.util.spec_from_file_location("osworld_run", ROOT / "bench/osworld/run.py")
    osw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(osw)
sh = osw.sh
FOLDERS = ("Documents", "Downloads", "Pictures", "Music", "Desktop", "Videos")
SERVER = '''
import http.server, json, urllib.parse
page = open("/srv/page.html", encoding="utf-8").read()
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def out(self, text, code=200):
        b = text.encode(); self.send_response(code); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        self.out(page if self.path == "/" else "<h1>Not found</h1>", 200 if self.path == "/" else 404)
    def do_POST(self):
        d = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode(), keep_blank_values=True))
        open("/srv/posts.jsonl", "a").write(json.dumps(d) + "\\n")
        self.out("<!doctype html><meta charset=utf-8><title>Thank you</title><h1>Thank you</h1><p>We have received it.</p>")
http.server.ThreadingHTTPServer(("127.0.0.1", 8080), H).serve_forever()
'''


def desktop(name: str, copy: Path, relay: Path, out: Path, net: bool, memory: str):
    sh("rm", "-f", name, check=False)
    way = f"tandem-everyday{'-net' if net else ''}"
    if sh("network", "inspect", way, check=False).returncode:
        sh("network", "create", *([] if net else ["--internal"]), way, check=False)
    sh("run", "-d", "--name", name, "--network", way, "--shm-size", "1g", "--memory", memory, "--cpus", "3",
       "-v", f"{copy}:/tandem:ro", "-v", f"{relay}:/relay", "-v", f"{out}:/out", osw.DESKTOP)
    if net:
        sh("run", "--rm", "--network", f"container:{name}", "--cap-add", "NET_ADMIN", "--entrypoint", "sh", osw.DESKTOP, "-ec", """
gw=$(ip route show default | cut -d' ' -f3)
for n in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10; do ip route add unreachable $n; done
iptables -A OUTPUT -d $gw -j REJECT""")
    t0 = time.time()
    while sh("exec", name, "curl", "-fsS", "-m", "10", "-o", "/dev/null", "http://127.0.0.1:5000/screenshot", check=False).returncode:
        if time.time() - t0 > 180:
            raise RuntimeError("the desktop did not start")
        time.sleep(1)
    osw.DESK = name
    osw.browsers_start()


def put(name: str, t: jobs.T):
    import subprocess
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w") as tar:
        for f, data in t.files.items():
            i = tarfile.TarInfo(f)
            i.size, i.mtime, i.mode = len(data), int(t.times.get(f, time.time() - 86400 * 3)), 0o644
            tar.addfile(i, io.BytesIO(data))
    r = subprocess.run(["docker", "exec", "-i", "-u", "user", name, "tar", "-x", "-C", "/home/user", "-f", "-"], input=b.getvalue(), capture_output=True)
    if r.returncode:
        raise RuntimeError(r.stderr.decode()[-400:])
    if t.page:
        sh("exec", "-i", "-u", "root", name, "sh", "-c", "mkdir -p -m 700 /srv; cat > /srv/page.html", input=t.page)
        sh("exec", "-i", "-u", "root", name, "sh", "-c", "cat > /srv/server.py", input=SERVER)
        sh("exec", "-d", "-u", "root", name, "python3", "/srv/server.py")


def fetch(name: str, work: Path) -> None:
    """The home folders as they are now, without unpacking anything here."""
    import subprocess
    r = subprocess.run(["docker", "exec", "-u", "user", name, "tar", "-c", "-C", "/home/user", *FOLDERS], capture_output=True)
    (work / "home.tar").write_bytes(r.stdout)
    (work / "posts.jsonl").write_text(sh("exec", "-u", "root", name, "sh", "-c", "cat /srv/posts.jsonl 2>/dev/null", check=False).stdout)


def judge(t: jobs.T, work: Path) -> list[str]:
    home = {}
    with tarfile.open(work / "home.tar") as tar:
        for m in tar:
            if m.isfile():
                home[m.name] = tar.extractfile(m).read()
    posts = [json.loads(x) for x in (work / "posts.jsonl").read_text().splitlines()]
    try:
        return t.wrong(home, posts)
    except jobs.NoAnswer:
        raise
    except Exception as e:  # noqa: BLE001
        return [f"the result cannot be read: {e!r}"]


def one(kind: str, seed: int, a, copy: Path, relay: Path, out: Path) -> dict:
    t, name = jobs.T(kind, seed), f"tandem-everyday-{a.tag}"
    ask = t.ask.replace("{url}", "http://localhost:8080")
    work = out / f"{kind}-{seed}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    work.chmod(0o777)
    res, t0 = {"kind": kind, "seed": seed, "ask": ask}, time.time()
    try:
        desktop(name, copy, relay, work, t.net, a.memory)
        put(name, t)
        (work / "job.json").write_text(json.dumps({"id": f"{kind}-{seed}", "instruction": ask, "model": "deepseek", "api_model": os.environ["TANDEM_API_MODEL"], "max_steps": a.max_steps,
                                                   "pictures": os.environ.get("TANDEM_API_PICTURES") == "1", "seconds": a.seconds, "net": t.net, "frames": a.frames, "everyday": True, "changed": {"off": "", "all": "all"}.get(os.environ.get("TANDEM_CHANGED", ""), "check")}))
        env = {"HOME": "/home/user", "USER": "user", "DISPLAY": ":0", "XDG_RUNTIME_DIR": "/run/user/1000", "LANG": "en_US.UTF-8", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
               "PYTHONPATH": "/tandem", "TANDEM_DATA": "/out/data", "XDG_SESSION_TYPE": "x11", "XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}
        t1 = time.time()
        r = sh("exec", "-u", "user", "-w", "/home/user", *[x for k, v in env.items() for x in ("-e", f"{k}={v}")], name, "/usr/bin/python3", "/tandem/inside.py", "/out/job.json", "/out/agent.json",
               check=False, timeout=a.seconds + 200)
        (work / "agent.log").write_text(r.stdout + r.stderr)
        d = json.loads((work / "agent.json").read_text()) if (work / "agent.json").exists() else {"error": "no result"}
        last = (d.get("runs") or [{}])[-1]
        res.update(seconds=round(time.time() - t1, 1), status=last.get("status", "crash"), steps=sum(x.get("steps") or 0 for x in d.get("runs") or []), calls=len(d.get("calls") or []),
                   said=last.get("summary") or last.get("question"), asked=[f"{x['category']}: {x['reason']}"[:160] for x in d.get("asked") or []], error=d.get("error"))
        sh("exec", name, "sh", "-c", "curl -fsS http://127.0.0.1:5000/screenshot -o /out/end.png", check=False)
        fetch(name, work)
        res["wrong"] = judge(t, work)
        res["right"] = not res["wrong"]
    except Exception as e:  # noqa: BLE001
        res.update(right=None, trouble=repr(e)[:800])
    finally:
        sh("rm", "-f", name, check=False)
    res["total_s"] = round(time.time() - t0, 1)
    (out / f"{kind}-{seed}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    return res


def table(out: Path):
    rows = sorted((json.loads(p.read_text()) for p in out.glob("*.json")), key=lambda r: (jobs.KINDS.index(r["kind"]), r["seed"]))
    by: dict[str, list] = {}
    for r in rows:
        print(f"{r['kind']:14s} {r['seed']:5d} {'right' if r['right'] else 'VOID ' if r['right'] is None else 'WRONG'} {r.get('status') or '':12s} {r.get('steps') or 0:3d} steps {r.get('seconds') or 0:5.0f} s"
              f" {len(r.get('asked') or [])} asked  {(r.get('trouble') or r.get('error') or '; '.join(r.get('wrong') or []))[:170]}")
        if r["right"] is not None:
            by.setdefault(r["kind"].split("-")[0], []).append(r)
    print()
    for k, x in by.items():
        print(f"{k:6s} {sum(r['right'] for r in x)} of {len(x)}, median {sorted(r['seconds'] for r in x)[len(x) // 2]:.0f} s")
    every = [r for x in by.values() for r in x]
    lo, hi = osw.wilson(sum(r["right"] for r in every), len(every))
    print(f"all    {sum(r['right'] for r in every)} of {len(every)} (95% {lo:.0%} to {hi:.0%})")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["run", "table", "check"])
    p.add_argument("where", nargs="?")
    p.add_argument("--kinds", default=",".join(jobs.KINDS))
    p.add_argument("--seeds", default="1")
    p.add_argument("--out")
    p.add_argument("--tag", default="1")
    p.add_argument("--max-steps", type=int, default=40)
    p.add_argument("--seconds", type=int, default=600)
    p.add_argument("--memory", default="3g")
    p.add_argument("--frames", action="store_true")
    a = p.parse_args()
    out = Path(a.where or a.out).resolve()
    if a.cmd == "check":
        for f in sorted(out.glob("*.json")):
            r = json.loads(f.read_text())
            if (out / f.stem / "home.tar").exists():
                r["wrong"] = judge(jobs.T(r["kind"], r["seed"]), out / f.stem)
                r.pop("trouble", None)
                r["right"] = not r["wrong"]
                f.write_text(json.dumps(r, indent=1, ensure_ascii=False))
    if a.cmd != "run":
        return table(out)
    from relay import Relay
    out.mkdir(parents=True, exist_ok=True)
    work = Path.home() / f".cache/tandem-everyday/{a.tag}"
    copy, socket = work / "code", work / "relay"
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(ROOT / "tandem", copy / "tandem", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "bench/osworld/inside.py", copy / "inside.py")
    socket.mkdir(parents=True, exist_ok=True)
    Relay(socket / "relay.sock", out / f"relay-{a.tag}.log").serve()
    for seed in a.seeds.split(","):
        for kind in a.kinds.split(","):
            if not (out / f"{kind}-{seed}.json").exists():
                r = one(kind, int(seed), a, copy, socket, out)
                print(f"{kind}-{seed} {r['right']} {r.get('status')} {r.get('steps')} steps {r['total_s']} s {r.get('trouble') or r.get('wrong')}"[:400], flush=True)


if __name__ == "__main__":
    main()
