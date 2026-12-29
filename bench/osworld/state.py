"""The files of the test desktop at one moment: kept when the agent says "done" for the first time, and put back into a fresh desktop to be graded there. So one run
shows both: what the user would have got without the last check, and what they got with it. Runs inside the desktop, without anything of OpenView's.

    python3 state.py restore FOLDER"""
import json
import os
import shutil
import stat
import sys
import time
from pathlib import Path

SKIP = (".cache", ".local/share/Trash/expunged", ".dbus")       # nothing that a grader reads
MOST = 400_000_000


def listing(home):
    out = {}
    for d, dirs, names in os.walk(home):
        dirs[:] = [x for x in dirs if os.path.relpath(os.path.join(d, x), home) not in SKIP]
        for n in [*names, *(x for x in dirs if os.path.islink(os.path.join(d, x)))]:
            p = os.path.join(d, n)
            try:
                s = os.lstat(p)
            except OSError:
                continue
            if stat.S_ISREG(s.st_mode) or stat.S_ISLNK(s.st_mode):
                out[p] = [s.st_size, s.st_mtime_ns, s.st_ino, s.st_mode]
        for x in dirs:
            p = os.path.join(d, x)
            if not os.path.islink(p):
                out[p + "/"] = [0, 0, 0]           # folders: only that they are there
    return out


def save(home, before, to):
    """What is new or changed since `before`, with its rights and times, and what is gone."""
    to, t0, now = Path(to), time.time(), listing(home)
    changed = sorted(p for p, x in now.items() if before.get(p) != x)
    kept, size = [], 0
    for n, p in enumerate(changed):
        try:
            s = os.lstat(p)
            one = {"path": p, "mode": stat.S_IMODE(s.st_mode), "mtime": s.st_mtime}
            if p.endswith("/"):
                one["folder"] = True
            elif stat.S_ISLNK(s.st_mode):
                one["link"] = os.readlink(p)
            elif size + s.st_size > MOST:
                one["too_large"] = s.st_size
            else:
                size += s.st_size
                one["file"] = f"{n:05d}"
                (to / "files").mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, to / "files" / one["file"])
            kept.append(one)
        except OSError as e:
            kept.append({"path": p, "error": repr(e)[:200]})
    to.mkdir(parents=True, exist_ok=True)
    (to / "list.json").write_text(json.dumps({"t": t0, "took_s": round(time.time() - t0, 2), "bytes": size, "gone": sorted((p for p in before if p not in now), key=len, reverse=True), "kept": kept}, indent=1))


def restore(of):
    of = Path(of)
    d = json.loads((of / "list.json").read_text())
    bad = []
    for p in d["gone"]:
        try:
            os.rmdir(p) if p.endswith("/") else os.unlink(p)
        except FileNotFoundError:
            pass
        except OSError as e:
            bad.append(f"{p}: {e}")
    for x in d["kept"]:
        p = x["path"]
        try:
            if x.get("folder"):
                os.makedirs(p, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(p), exist_ok=True)
            if "link" in x or os.path.islink(p):
                if os.path.lexists(p):
                    os.unlink(p)
            if "link" in x:
                os.symlink(x["link"], p)
            elif "file" in x:
                shutil.copyfile(of / "files" / x["file"], p)
                os.chmod(p, x["mode"])
                os.utime(p, (x["mtime"], x["mtime"]))
            else:
                bad.append(f"{p}: was not kept")
        except OSError as e:
            bad.append(f"{p}: {e}")
    return bad


if __name__ == "__main__":
    print(json.dumps(restore(sys.argv[2])))
