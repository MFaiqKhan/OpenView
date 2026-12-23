"""Undo when the user has gone on working: random tasks, then random changes by the user, then "undo that".
What must hold: nothing the user did after the task is lost or moved, everything else is as it was before the task, and undo never raises.
One thing may stay where the task put it: a file whose old place the user has taken for something else since. What stood there before cannot come
back then; undo has to say so, and these are counted.
Run: .venv/bin/python tests/rewind_user.py [SECONDS] [SEED] [FOLDER], a folder on btrfs tries the copies that share their data."""
import collections
import os
import random
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
SECONDS, SEED = float(sys.argv[1]) if len(sys.argv) > 1 else 20, int(sys.argv[2]) if len(sys.argv) > 2 else 0
BASE = Path(tempfile.mkdtemp(prefix="openview-undo-", dir=sys.argv[3] if len(sys.argv) > 3 else None))
os.environ["XDG_DATA_HOME"] = str(BASE / "share")          # undo uses the trash: never the user's
from tandem.rewind import Rewind  # noqa: E402

NAMES = ["a.txt", "b.txt", "c", "d e.txt", "F", "g.md", "H", "i"]


def snap(root: Path) -> dict:
    out = {}
    for d, folders, files in os.walk(root):
        for x in folders + files:
            p = Path(d, x)
            st = p.lstat()
            out[p.relative_to(root).as_posix()] = ("link", os.readlink(p)) if stat.S_ISLNK(st.st_mode) else ("dir",) if stat.S_ISDIR(st.st_mode) else ("file", p.read_bytes())
    return out


def step(rnd, root: Path, who: str, log: list, moves: bool = True):
    all_, folders = [], [root]
    for d, ds, fs in os.walk(root):
        all_ += [Path(d, x) for x in ds + fs]
        folders += [Path(d, x) for x in ds if not Path(d, x).is_symlink()]
    k = rnd.choice(["new", "new", "edit", "edit", "del", "move", "rename", "mkdir", "swap", "kind", "link", "same"] if moves else ["new", "edit", "edit", "new", "mkdir", "del"])
    files = [p for p in all_ if p.is_file() and not p.is_symlink()]
    spot = rnd.choice(folders) / rnd.choice(NAMES)
    free = not os.path.lexists(spot)
    text = f"{who}{rnd.random()}"
    if k == "new" and free:
        spot.write_text(text)
    elif k == "edit" and files:
        spot = rnd.choice(files)
        spot.write_text(text)
    elif k == "del" and all_:
        spot = rnd.choice(all_)
        shutil.rmtree(spot) if spot.is_dir() and not spot.is_symlink() else spot.unlink()
    elif k in ("move", "rename") and all_ and free:
        p = rnd.choice(all_)
        if spot.is_relative_to(p):
            return
        p.rename(spot)
        log.append((k, p.relative_to(root).as_posix(), spot.relative_to(root).as_posix()))
        return
    elif k == "mkdir" and free:
        spot.mkdir()
    elif k == "swap" and len(files) > 1:
        p, spot = rnd.sample(files, 2)
        p.rename(root / "tmp")
        spot.rename(p)
        (root / "tmp").rename(spot)
        log.append((k, p.relative_to(root).as_posix(), spot.relative_to(root).as_posix()))
        return
    elif k == "kind" and all_:
        spot = rnd.choice(all_)
        if spot.is_dir() and not spot.is_symlink():
            shutil.rmtree(spot)
            spot.write_text(who + "was a folder")
        else:
            spot.unlink()
            spot.mkdir()
            (spot / "x.txt").write_text(text)
    elif k == "link" and free:
        os.symlink("a.txt", spot)
    elif k == "same" and files and free:
        shutil.copy2(rnd.choice(files), spot)
    else:
        return
    log.append((k, spot.relative_to(root).as_posix()))


def above(p: str):
    while "/" in p:
        p = p.rpartition("/")[0]
        yield p


bad, n, told, first, start = collections.Counter(), 0, 0, {}, time.time()
while time.time() - start < SECONDS:
    n += 1
    rnd, docs, log = random.Random(SEED + n), BASE / f"{n}/Documents", []
    docs.mkdir(parents=True)
    for _ in range(rnd.randrange(3, 14)):
        step(rnd, docs, "before", [])
    before = snap(docs)
    rw = Rewind("s", [str(docs)], store=BASE / f"{n}/store")
    rw.snapshot("t")
    for _ in range(rnd.randrange(1, 6)):
        step(rnd, docs, "task", log)
    rw.mark_end()
    end = snap(docs)
    log.append("---- the user, after the task")
    for _ in range(rnd.randrange(1, 3) if n % 2 else 0):
        step(rnd, docs, "USER", log, moves=False)
    now = snap(docs)
    mine, gone = {k: v for k, v in now.items() if end.get(k) != v}, {k for k in end if k not in now}
    problem, done = None, []
    try:
        done = rw.restore(0)
    except Exception as e:  # noqa: BLE001
        problem = f"undo raised {type(e).__name__}: {e}"
    after = snap(docs)
    if problem is None:
        his = {*mine, *gone, *(p for k in (*mine, *gone) for p in above(k))}            # places the user has touched, and the folders they lie in
        stays = {k for k, v in after.items() if before.get(k) != v and v == end.get(k) and v[0] != "dir" and any(b == v for m, b in before.items() if m in his or any(p in his for p in above(m)))}
        beside = {k for k in after if k not in before and any(x.startswith("kept what ") and x.endswith(f" as {Path(k).name}") and
                                                             before.get(x[len("kept what "):].partition(" was before as ")[0]) == after[k] for x in done)}      # what the task had changed, beside the user's version
        for k in {*before, *after} - beside:
            if k in mine and after.get(k) != mine[k] and not (mine[k][0] == "dir" and k not in after):
                problem = "a change of the user is gone"
                break
            if before.get(k) != after.get(k) and k not in his and k not in stays and not any(p in his for p in above(k)) and not any(k in above(s) or s in above(k) for s in stays):
                problem = "something else is not as before"
        if any(k not in after and v[0] != "dir" for k, v in mine.items()):
            problem = "a change of the user is gone"
        kept, said = {v for v in after.values()}, [x for x in done if x.startswith("could not put back ")]
        away = [k for k, v in before.items() if v[0] == "file" and v not in kept and k not in his and not any(p in his for p in above(k))]
        told += bool(away)
        if any(not any(x.startswith(f"could not put back {k} (") for x in said) for k in away):
            problem = "a file from before the task is lost, and undo did not say so"
    if problem:
        bad[problem] += 1
        if problem not in first or len(log) < len(first[problem][1]):
            first[problem] = (SEED + n, log, done, sorted(before), sorted(mine), sorted(gone), sorted(after))
    shutil.rmtree(BASE / str(n), ignore_errors=True)
    shutil.rmtree(BASE / "share", ignore_errors=True)
shutil.rmtree(BASE, ignore_errors=True)
print(f"{n - sum(bad.values())}/{n} right", dict(bad) or "", f"({told} times a file could not come back because its place was taken, and undo said so)" if told else "")
for p, (seed, log, done, b, m, g, a) in first.items():
    print(f"\n-- {p} (seed {seed})\n   before: {b}")
    print("   steps:", *log, sep="\n      ")
    print(f"   the user's: {m}, taken away: {g}")
    print("   undo:", *done, sep="\n      ")
    print("   after:", a)
sys.exit(1 if bad else 0)
