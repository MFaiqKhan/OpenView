"""OSWorld-Verified tasks with Tandem, on OSWorld's own desktop and with its own graders (containers by Exgentic).

  python bench/osworld/run.py list
  python bench/osworld/run.py run --tasks 3,17 --out eval/results/osworld/dev1 [--model deepseek] [--idle]
  python bench/osworld/run.py table eval/results/osworld/dev1
  python bench/osworld/run.py hold --tasks 27 --out DIR      sets the task up and leaves the desktop open (end it with: stop)

Tasks are numbered 0-250 in the order of the offline list. With --net all 361 tasks that need no Google account: 251-360 are
those that need the internet and those that are impossible, where the right answer is to say so. Then the containers reach the
internet, but not the home network or this computer, and nothing is ever bought. Without --net there is no internet at all; nothing of this computer is inside except a copy of Tandem (read only) and one result folder per task."""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(HERE)]
HARNESS, DESKTOP = "ghcr.io/exgentic/core/osworld-harness:latest", "ghcr.io/exgentic/core/osworld-desktop:latest"
TAG = os.environ.get("TANDEM_OSWORLD_TAG", "")      # a second desktop next to a running one
NET, VOL, BOX, DESK = [f"tandem-osworld{x}{TAG}" for x in ("", "-sock", "-grader", "-desktop")]
TASKS = Path.home() / ".cache/tandem-osworld/tasks.jsonl"
REST = Path.home() / ".cache/tandem-osworld/rest.jsonl"       # the 110 others, from the grader image
ONLINE = False
NULL_PASS = {39, 231, 270}     # numbers in the list of 335: these pass when nothing is done


def sh(*a, check=True, timeout=600, **k):
    r = subprocess.run(["docker", *map(str, a)], capture_output=True, text=True, timeout=timeout, **k)
    if check and r.returncode:
        raise RuntimeError(f"docker {' '.join(map(str, a))[:200]}: {(r.stderr or r.stdout)[-600:]}")
    return r


def tasks() -> list[dict]:
    if not TASKS.exists():
        TASKS.parent.mkdir(parents=True, exist_ok=True)
        TASKS.write_text(sh("run", "--rm", "--network", "none", "--entrypoint", "cat", HARNESS, "/tasks/all.jsonl").stdout)
    keep = set((HERE / "offline.txt").read_text().split())
    rows = [dict(json.loads(line), full=i) for i, line in enumerate(TASKS.read_text().splitlines())]
    rows = [r for r in rows if r["id"] in keep]
    if ONLINE:
        if not REST.exists():
            REST.write_text(sh("run", "--rm", "--network", "none", "--entrypoint", "python3", HARNESS, "-c", """
import json
R = "/opt/OSWorld/evaluation_examples/"
have = {json.loads(x)["id"]: x.strip() for x in open("/tasks/all.jsonl")}
for app, ids in json.load(open(R + "test_nogdrive.json")).items():
    for i in ids:
        d = json.load(open(f"{R}examples/{app}/{i}.json"))
        print(have.get(i) or json.dumps({"id": i, "category": app, "problem": d["instruction"], "task": json.dumps(d)}))""").stdout)
        rows += [dict(json.loads(x), full=None, net=True) for x in REST.read_text().splitlines() if json.loads(x)["id"] not in keep]
    for n, r in enumerate(rows):
        r["n"] = n
    return rows


def clean():
    sh("rm", "-f", DESK, BOX, check=False)
    sh("volume", "rm", "-f", VOL, check=False)


def up(copy: Path, relay: Path, out: Path, memory: str):
    clean()
    if sh("network", "inspect", NET, check=False).returncode:
        sh("network", "create", *([] if ONLINE else ["--internal"]), NET)
    sh("volume", "create", VOL)
    sh("run", "-d", "--name", DESK, "--network", NET, "--network-alias", "desktop", "--shm-size", "2g", "--memory", memory, "--cpus", "4",
       "-v", f"{VOL}:/run/desktop", "-v", f"{copy}:/tandem:ro", "-v", f"{relay}:/relay", "-v", f"{out}:/out", DESKTOP)
    sh("run", "-d", "--name", BOX, "--network", NET, "--memory", "4g", "--cpus", "2", "-v", f"{VOL}:/run/desktop", "-e", "EVAL_DESKTOP_HOST=desktop",
       "--entrypoint", "sleep", HARNESS, "infinity")
    if ONLINE:
        for box in (DESK, BOX):      # the internet, but not the home network, not this computer
            sh("run", "--rm", "--network", f"container:{box}", "--cap-add", "NET_ADMIN", "--entrypoint", "sh", DESKTOP, "-ec", """
gw=$(ip route show default | cut -d' ' -f3)
for n in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10; do ip route add unreachable $n; done
iptables -A OUTPUT -d $gw -j REJECT""")
        # a file that the image does not have comes from OSWorld's own file store
        sh("exec", "-u", "root", BOX, "sed", "-i", r"s/^            if url\.startswith(FILES):$/            if url.startswith(FILES) and os.path.exists('%s\/files\/%s' % (ROOT, unquote(url[len(FILES):].split('?')[0]))):/", "/opt/osworld_env.py")
    # "It cannot be done" is OSWorld's action FAIL: right for an impossible task, wrong for every other one. evaluate() decides that.
    sh("exec", "-u", "root", BOX, "sed", "-i", r"s/^\( *\)print(float(env\.evaluate()))$/\1env.action_history = [os.environ.get('LAST_ACTION', 'DONE')]\n&/", "/opt/osworld_env.py")
    # The wrapper in this image does not set the task's cache folder before it grades, which OSWorld's own reset() does. Then a
    # grader that reads what a command printed (tasks 156, 216, 217, 218, 220) looks in the wrong folder and crashes.
    sh("exec", "-u", "root", BOX, "sed", "-i", r"s/^\( *\)env\._set_task_info(cfg)$/&\n\1env.setup_controller.reset_cache_dir(env.cache_dir)/", "/opt/osworld_env.py")
    t0 = time.time()
    while sh("exec", DESK, "curl", "-fsS", "-m", "10", "-o", "/dev/null", "http://127.0.0.1:5000/screenshot", check=False).returncode:
        if time.time() - t0 > 180:
            raise RuntimeError("the desktop did not start: " + sh("logs", "--tail", "20", DESK, check=False).stderr[-600:])
        time.sleep(1)
    browsers_start()


def browsers_start():
    """Chrome and VS Code bring a sandbox of their own that needs rights a container does not give. The container is the
    sandbox here (no internet, an ordinary user), so inside it they are started without theirs. Otherwise they do not start."""
    sh("exec", "-u", "root", DESK, "sh", "-c", r"""
sed -i 's#--ms-enable-electron-run-as-node "\$@"#--ms-enable-electron-run-as-node --no-sandbox "$@"#' /usr/share/code/bin/code
sed -i 's#^Exec=/usr/share/code/code #&--no-sandbox #' /usr/share/applications/code*.desktop
sed -i 's#^\(exec .*/chrome"\) "\$@"#\1 --no-sandbox "$@"#; s#^\(\s*exec .*/chrome"\) "\$@"#\1 --no-sandbox "$@"#' /opt/google/chrome/google-chrome
grep -q no-sandbox /usr/share/code/bin/code && grep -q no-sandbox /opt/google/chrome/google-chrome""")


def harness(mode: str, timeout: int, last: str = "DONE") -> str:
    # Some graders import OSWorld's setup module, which reads a list of proxies from a path that is only right in OSWorld's own folder.
    # No proxy is ever used: the network has no way out.
    r = sh("exec", "-e", f"LAST_ACTION={last}", "-e", "PROXY_CONFIG_FILE=/opt/OSWorld/evaluation_examples/settings/proxy/dataimpulse.json", BOX, "python3", "/opt/osworld_env.py", mode, "/tmp/task.json", check=False, timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"{mode} failed: {(r.stdout + r.stderr)[-1500:]}")
    return r.stdout


def worked_after(work: Path, runs: list[dict]) -> int:
    """How many steps came after the first last check."""
    t = json.loads((work / "first/list.json").read_text())["t"]
    return sum((s.get("t") or 0) > t and (s.get("action") or {}).get("action") != "done" for r in runs for s in r.get("steps_detail") or [])


def kept_state(t: dict, a, relay_dir: Path, copy: Path, work: Path, which: str) -> float:
    """The files as they were when the agent said "done" for the first time ("first"), or at the end ("last"), put into a fresh desktop and graded there (state.py)."""
    up(copy, relay_dir, work, a.memory)
    sh("exec", "-i", BOX, "sh", "-c", "cat > /tmp/task.json", input=t["task"])
    harness("setup", 600)
    r = sh("exec", "-u", "user", "-w", "/home/user", DESK, "/usr/bin/python3", "/tandem/state.py", "restore", f"/out/{which}")
    said = harness("grade", 600)
    (work / f"grade-{which}.log").write_text(r.stdout + said)
    return float(said.strip().splitlines()[-1])


def one(t: dict, a, relay_dir: Path, copy: Path, out: Path) -> dict:
    res = {"n": t["n"], "full": t["full"], "id": t["id"], "category": t["category"], "instruction": t["problem"]}
    work = out / f"{t['n']:03d}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    work.chmod(0o777)
    t0 = time.time()
    try:
        up(copy, relay_dir, work, a.memory)
        sh("exec", "-i", BOX, "sh", "-c", "cat > /tmp/task.json", input=t["task"])
        (work / "setup.log").write_text(harness("setup", 600))
        res["setup_s"] = round(time.time() - t0, 1)
        job = {"id": t["id"], "instruction": t["problem"], "model": a.model, "api_model": os.environ.get("TANDEM_API_MODEL", ""), "max_steps": a.max_steps,
               "pictures": os.environ.get("TANDEM_API_PICTURES") == "1",
               "seconds": a.seconds, "idle": a.idle, "net": bool(t.get("net")), "frames": a.frames,
               "state": {"on": True, "off": False}.get(os.environ.get("TANDEM_STATE", "")),
               "turns": os.environ.get("TANDEM_TURNS") != "off", "helper": os.environ.get("TANDEM_HELPER", ""), "think": os.environ.get("TANDEM_THINK", ""),
               "changed": {"off": "", "all": "all"}.get(os.environ.get("TANDEM_CHANGED", ""), "check"), "keep_checks": os.environ.get("TANDEM_KEEP_CHECKS") == "on"}
        (work / "job.json").write_text(json.dumps(job))
        env = {"HOME": "/home/user", "USER": "user", "DISPLAY": ":0", "XDG_RUNTIME_DIR": "/run/user/1000", "LANG": "en_US.UTF-8",
               "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus", "PYTHONPATH": "/tandem", "TANDEM_DATA": "/out/data", "XDG_SESSION_TYPE": "x11",
               "XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}
        t1 = time.time()
        r = sh("exec", "-u", "user", "-w", "/home/user", *[x for k, v in env.items() for x in ("-e", f"{k}={v}")], DESK, "/usr/bin/python3", "/tandem/inside.py",
               "/out/job.json", "/out/agent.json", check=False, timeout=a.seconds + 240)
        (work / "agent.log").write_text(r.stdout + r.stderr)
        d = json.loads((work / "agent.json").read_text()) if (work / "agent.json").exists() else {"error": "no result", "runs": []}
        last = (d.get("runs") or [{}])[-1]
        res.update(agent_s=round(time.time() - t1, 1), status=last.get("status", "crash"), steps=sum(x.get("steps") or 0 for x in d.get("runs") or []),
                   summary=last.get("summary") or last.get("question"), asked=len(d.get("asked") or []), needless=sum(x["not_asked"] for x in d.get("asked") or []),
                   calls=len(d.get("calls") or []), model=d.get("model"), error=d.get("error"))
        sh("exec", DESK, "sh", "-c", "curl -fsS http://127.0.0.1:5000/screenshot -o /out/end.png", check=False)
        res["impossible"] = bool(last.get("impossible"))
        said = harness("grade", 600, "FAIL" if res["impossible"] else "DONE")
        (work / "grade.log").write_text(said)
        res["score"] = float(said.strip().splitlines()[-1])
        if (again := os.environ.get("TANDEM_FIRST")) and (work / "first/list.json").exists():       # "on": also what was there at the first "done", if anything came after it; "all": always
            res["after_first"] = worked_after(work, d["runs"])
            if res["after_first"] or again == "all":
                try:
                    for which in ("first", "last"):      # "last" shows whether this way of grading can be trusted: it has to give the score of the end
                        res[f"score_{which}"] = kept_state(t, a, relay_dir, copy, work, which)
                except Exception as e:  # noqa: BLE001  the run itself was graded
                    res["first_error"] = repr(e)[:800]
            else:
                res["score_first"] = res["score"]
    except Exception as e:  # noqa: BLE001
        res.update(score=None, harness_error=repr(e)[:1500])
    finally:
        clean()
    res["total_s"] = round(time.time() - t0, 1)
    (out / f"{t['n']:03d}.json").write_text(json.dumps(res, indent=1))
    return res


def wilson(k: float, n: int) -> tuple[float, float]:
    if not n:
        return 0.0, 0.0
    p, z = k / n, 1.96
    m, d = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (m - d) / (1 + z * z / n)), min(1.0, (m + d) / (1 + z * z / n))


def table(out: Path):
    rows = [json.loads(p.read_text()) for p in sorted(out.glob("[0-9][0-9][0-9].json"))]
    by: dict[str, list] = {}
    for r in rows:
        print(f"{r['n']:3d} {r['category']:20s} {str(r.get('score')):>5} {r.get('status') or '':14s} {r.get('steps') or 0:3d} steps {r.get('agent_s') or 0:6.0f}s "
              f"asked {r.get('asked') or 0} {(r.get('harness_error') or r.get('error') or r['instruction'])[:90]}")
        if r.get("score") is not None:
            by.setdefault(r["category"], []).append(r["score"])
    for c, s in sorted(by.items()):
        print(f"{c:20s} {sum(s):5.1f} of {len(s)}")
    every = [s for v in by.values() for s in v]
    lo, hi = wilson(sum(every), len(every))
    print(f"{'all':20s} {sum(every):5.1f} of {len(every)} = {sum(every) / max(1, len(every)):.0%} (95% {lo:.0%}-{hi:.0%}); not graded: {len(rows) - len(every)}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["list", "run", "table", "hold", "stop"])
    p.add_argument("where", nargs="?")
    p.add_argument("--tasks", help="numbers, e.g. 3,17")
    p.add_argument("--out")
    p.add_argument("--model", default=os.environ.get("TANDEM_MODEL") or "deepseek")
    p.add_argument("--max-steps", type=int, default=50)   # OSWorld reports 15, 50 and 100 steps
    p.add_argument("--seconds", type=int, default=900)
    p.add_argument("--memory", default="4g")
    p.add_argument("--idle", action="store_true", help="do nothing: the grader must say 0, and what Tandem can read is written down")
    p.add_argument("--frames", action="store_true")
    p.add_argument("--net", action="store_true", help="all 361 tasks, with internet")
    a = p.parse_args()
    global ONLINE
    ONLINE = a.net
    if a.cmd == "table":
        return table(Path(a.where or a.out))
    if a.cmd == "stop":
        return clean()
    rows = tasks()
    if a.cmd == "list":
        for r in rows:
            print(r["n"], r["category"], r["problem"][:150].replace("\n", " "))
        return
    from relay import Relay
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = Path.home() / ".cache/tandem-osworld"
    copy, socket = work / f"code{TAG}", work / f"relay{TAG}"
    shutil.rmtree(copy, ignore_errors=True)      # this run keeps its own copy: editing Tandem meanwhile does not mix versions
    shutil.copytree(ROOT / "tandem", copy / "tandem", ignore=shutil.ignore_patterns("__pycache__"))
    for f in ("inside.py", "state.py"):
        shutil.copy(HERE / f, copy / f)
    socket.mkdir(parents=True, exist_ok=True)
    if a.cmd == "hold":
        t = rows[int(a.tasks)]
        work = out / f"{t['n']:03d}"
        work.mkdir(parents=True, exist_ok=True)
        work.chmod(0o777)
        up(ROOT, socket, work, a.memory)
        sh("exec", "-i", BOX, "sh", "-c", "cat > /tmp/task.json", input=t["task"])
        print(harness("setup", 600)[-300:], t["problem"], f"\nopen: docker exec -u user {DESK} ...; /tandem is the project itself, read only; /out is {work}")
        return
    Relay(socket / "relay.sock", out / "relay.log").serve()
    for n in [int(x) for x in a.tasks.split(",")]:
        if (out / f"{n:03d}.json").exists():
            continue
        r = one(rows[n], a, socket, copy, out)
        print(f"{n:3d} {r['category']:20s} score={r.get('score')} {r.get('status')} {r.get('steps')} steps {r['total_s']:.0f}s {r.get('harness_error') or r.get('error') or ''}"[:300], flush=True)
    table(out)


if __name__ == "__main__":
    main()
