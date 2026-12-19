"""Rewind correctness: many random edit sessions on a throwaway tree; after restore every path,
file content and permission must equal the state before. Run: .venv/bin/python tests/rewind_random.py [n] [dir]"""
import hashlib
import os
import random
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["XDG_DATA_HOME"] = str(Path(os.environ.get("TANDEM_TEST_DIR", "/tmp")) / f"tandem-rewind-share-{os.getpid()}")  # undo uses the trash: never the user's
from tandem.rewind import Rewind  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 100
BASE = Path(sys.argv[2] if len(sys.argv) > 2 else Path.home() / ".local/share/tandem/rewind-test")


def state(root: Path) -> dict:
    out = {}
    for d, dirs, files in os.walk(root):
        for x in dirs:
            p = Path(d) / x
            out[str(p.relative_to(root))] = ("link", os.readlink(p)) if p.is_symlink() else ("dir", oct(p.stat().st_mode & 0o777))
        for x in files:
            p = Path(d) / x
            out[str(p.relative_to(root))] = ("link", os.readlink(p)) if p.is_symlink() else \
                (hashlib.sha256(p.read_bytes()).hexdigest(), oct(p.stat().st_mode & 0o777))
    return out


def name(r):
    return r.choice(["a", "report", "naïve résumé", "日本語", "with space", "x'y", "-dash", "UPPER", "emoji🙂"]) + str(r.randrange(60)) + \
        r.choice([".txt", ".jpg", "", ".tar.gz"])


def everything(root):
    return [Path(d) / x for d, ds, fs in os.walk(root) for x in ds + fs]


def edit(r, root):
    """One random change like an app or a person could make."""
    items = everything(root)
    dirs = [root] + [p for p in items if p.is_dir() and not p.is_symlink()]
    files = [p for p in items if p.is_file() and not p.is_symlink()]
    op = r.choice(["new", "new", "append", "overwrite", "same-size", "delete", "rename", "move", "mkdir", "rmtree", "chmod", "link", "file-to-dir"])
    d = r.choice(dirs)
    try:
        if op == "new":
            (d / name(r)).write_bytes(r.randbytes(r.randrange(0, 5000)))
        elif op == "mkdir":
            (d / name(r)).mkdir()
        elif op == "link":
            os.symlink(r.choice(["/etc/hostname", "missing", "a.txt"]), d / name(r))
        elif op == "rmtree" and len(dirs) > 1:
            shutil.rmtree(r.choice(dirs[1:]))
        elif files:
            f = r.choice(files)
            if op == "append":
                with open(f, "ab") as h:
                    h.write(b"more")
            elif op == "overwrite":
                f.write_bytes(r.randbytes(r.randrange(0, 5000)))
            elif op == "same-size":   # same length and the old modification time: size and time checks cannot see it
                st = f.stat()
                f.write_bytes(r.randbytes(st.st_size))
                os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
            elif op == "delete":
                f.unlink()
            elif op == "rename":
                f.rename(f.parent / name(r))
            elif op == "move":
                f.rename(d / f.name)
            elif op == "chmod":
                f.chmod(r.choice([0o600, 0o644, 0o755]))
            elif op == "file-to-dir":
                f.unlink()
                f.mkdir()
                (f / "inner.txt").write_text("x")
    except (FileExistsError, IsADirectoryError, NotADirectoryError, PermissionError, FileNotFoundError, OSError):
        pass
    return op


bad, t_snap, t_rest, edits = 0, [], [], 0
shutil.rmtree(BASE, ignore_errors=True)
for seed in range(N):
    r = random.Random(seed)
    root = BASE / f"s{seed}" / "Documents"
    root.mkdir(parents=True)
    for _ in range(r.randrange(5, 60)):
        edit(r, root)
    before = state(root)
    rw = Rewind(f"s{seed}", [str(root)], store=BASE / "store")
    t = time.time()
    rw.snapshot("start")
    t_snap.append(time.time() - t)
    k = r.randrange(1, 40)
    for _ in range(k):
        edit(r, root)
    edits += k
    t = time.time()
    rw.restore(0)
    t_rest.append(time.time() - t)
    after = state(root)
    if after != before:
        bad += 1
        diff = {p: (before.get(p), after.get(p)) for p in set(before) | set(after) if before.get(p) != after.get(p)}
        print(f"seed {seed}: {len(diff)} path(s) differ, e.g. {list(diff.items())[:2]}")
    shutil.rmtree(BASE / f"s{seed}", ignore_errors=True)
shutil.rmtree(BASE, ignore_errors=True)
print(f"{N - bad}/{N} sessions restored exactly ({edits} random edits); snapshot median {sorted(t_snap)[N//2]*1000:.0f} ms, restore median {sorted(t_rest)[N//2]*1000:.0f} ms")
sys.exit(1 if bad else 0)
