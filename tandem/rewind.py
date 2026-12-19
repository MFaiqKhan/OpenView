"""Rewind (X1): copy-on-write snapshots of protected folders, a list of what a session
changed, and restore.

On btrfs (and XFS) a reflink copy shares data blocks, so a snapshot of a folder costs
metadata only. A folder that is itself a btrfs subvolume owned by the user gets a real
subvolume snapshot. Elsewhere it falls back to a normal copy with a size cap.
This cannot undo anything outside files (a sent message, a web form).
"""
from __future__ import annotations

import hashlib
import json
import shutil
import stat
import subprocess
import time
from pathlib import Path

from . import osp
from .osp import os

DATA = osp.data_dir()


def _is_subvolume(p: Path) -> bool:
    if osp.WINDOWS:
        return False
    try:
        return os.stat(p).st_ino == 256 and subprocess.run(["btrfs", "subvolume", "show", str(p)],
                                                            capture_output=True).returncode == 0
    except (FileNotFoundError, OSError):
        return False


def _size(p: Path, cap: int) -> int:
    total = 0
    for root, dirs, files in os.walk(p):
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
            if total > cap:
                return total
    return total


def _clone(src: Path, dst: Path, share: str = "auto") -> bool:
    """Copy a file or a whole folder with its dates and rights. share="always": only if the copy can share
    its data with the original, so that it costs no space. False if something could not be read."""
    if not osp.WINDOWS:
        return subprocess.run(["cp", "-a", f"--reflink={share}", "--", str(src), str(dst)], capture_output=True).returncode == 0
    if share == "always":
        return False   # Windows has this only on special drives
    try:
        if src.is_dir() and not src.is_symlink():
            shutil.copytree(src, dst, symlinks=True)
        else:
            shutil.copy2(src, dst, follow_symlinks=False)
        return True
    except (shutil.Error, OSError):   # a file in use; the others are copied
        return False


HASH_LIMIT = 8_000_000


def _fingerprint(fp: Path) -> tuple:
    """What a path is, so that two equal fingerprints mean nothing a user cares about changed."""
    st = fp.lstat()
    mode = st.st_mode & 0o7777
    if stat.S_ISLNK(st.st_mode):
        return ("link", os.readlink(fp))
    if stat.S_ISDIR(st.st_mode):
        return ("dir", mode)
    if not stat.S_ISREG(st.st_mode):
        return ("other", st.st_mode)
    if st.st_size <= HASH_LIMIT:
        try:
            return ("file", mode, hashlib.sha1(fp.read_bytes()).hexdigest())
        except OSError:
            pass
    return ("file", mode, st.st_size, st.st_mtime_ns)  # big files: size and time, not content


def _index(root: Path) -> dict[str, tuple]:
    out = {}
    for dirpath, dirs, files in os.walk(root):
        for name in dirs + files:
            fp = Path(dirpath) / name
            try:
                out[fp.relative_to(root).as_posix()] = _fingerprint(fp)
            except OSError:
                continue
    return out


def _remove(p: Path):
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p)
    elif os.path.lexists(p):
        p.unlink()


class Rewind:
    def __init__(self, session_id: str, roots: list[str], store: Path | None = None,
                 copy_cap_bytes: int = 2_000_000_000):
        self.session = session_id
        self.roots = [Path(os.path.expanduser(r)).resolve() for r in roots]
        self.store = Path(store or DATA / "rewind") / session_id
        self.cap = copy_cap_bytes
        self.snaps: list[dict] = []

    def snapshot(self, label: str) -> dict:
        self.store.mkdir(parents=True, exist_ok=True)
        idx = len(self.snaps)
        rec = {"n": idx, "label": label, "t": time.time(), "roots": []}
        for i, root in enumerate(self.roots):
            if not root.exists():
                continue
            if self.store.resolve().is_relative_to(root):
                rec["roots"].append({"root": str(root), "method": "skipped", "why": "the snapshots are kept inside this folder"})
                continue
            dst = self.store / f"{idx:03d}" / f"root{i}"
            dst.parent.mkdir(parents=True, exist_ok=True)
            t = time.time()
            method = "subvolume"
            if _is_subvolume(root):
                r = subprocess.run(["btrfs", "subvolume", "snapshot", str(root), str(dst)], capture_output=True)
                if r.returncode != 0:
                    method = None
            else:
                method = None
            if method is None:
                method = "reflink"
                if not _clone(root, dst, "always"):
                    shutil.rmtree(dst, ignore_errors=True)
                    if _size(root, self.cap) > self.cap:
                        rec["roots"].append({"root": str(root), "method": "skipped", "why": "too big to copy"})
                        continue
                    method = "copy" if _clone(root, dst, "never") else "copy, without files that could not be read"
            rec["roots"].append({"root": str(root), "path": str(dst), "method": method,
                                 "seconds": round(time.time() - t, 3)})
        self.snaps.append(rec)
        (self.store / "snapshots.json").write_text(json.dumps(self.snaps, indent=1))
        return rec

    def changes(self, n: int = 0) -> list[dict]:
        """What changed since snapshot n, across all roots. Folders end with a slash."""
        out = []
        if n >= len(self.snaps):
            return out
        for r in self.snaps[n]["roots"]:
            if "path" not in r:
                continue
            before, after = _index(Path(r["path"])), _index(Path(r["root"]))
            for rel in sorted(set(before) | set(after)):
                b, a = before.get(rel), after.get(rel)
                if a == b:
                    continue
                kind = "removed" if a is None else "added" if b is None else "modified"
                out.append({"root": r["root"], "path": rel + ("/" if (a or b)[0] == "dir" else ""), "change": kind})
        return out

    def mark_end(self):
        """Remember how the task left things, so that undo touches only what is still as the task left it."""
        end = {}
        for r in self.snaps[0]["roots"] if self.snaps else []:
            if "path" in r:
                now = _index(Path(r["root"]))
                for c in self.changes(0):
                    if c["root"] == r["root"]:
                        end[r["root"] + "\0" + c["path"].rstrip("/")] = now.get(c["path"].rstrip("/"))
        (self.store / "end.json").write_text(json.dumps(end))

    def _since_end(self, root: str, item: str) -> bool:
        """True if the user (or anything else) changed this path after the task ended."""
        f = self.store / "end.json"
        if not f.exists():
            return False
        end = json.loads(f.read_text())
        p = Path(root) / item
        now = json.loads(json.dumps(_fingerprint(p))) if os.path.lexists(p) else None
        return root + "\0" + item not in end or end[root + "\0" + item] != now

    def restore(self, n: int = 0, rel: str | None = None) -> list[str]:
        """Put files back as they were at snapshot n. rel limits it to one path and what is below it.
        Nothing is destroyed: what did not exist before goes to the trash (or to the folder "removed" of this
        session, if the drive has none), and what was changed after
        the task ended is left alone."""
        from . import files as fileops
        done = []
        for r in self.snaps[n]["roots"]:
            if "path" not in r:
                continue
            src_root, dst_root = Path(r["path"]), Path(r["root"])
            items = [c["path"].rstrip("/") for c in self.changes(n) if c["root"] == r["root"]]
            later = [i for i in items if self._since_end(r["root"], i)]
            mine = [i for i in items if i not in later]
            # a folder is only cleared or replaced if everything below it is still as the task left it
            later += [i for i in mine if any(x.startswith(i + "/") for x in later) and os.path.lexists(src_root / i) is False]
            items = [i for i in mine if i not in later]
            done += [f"left {i} alone (it was changed after the task)" for i in sorted(set(later))]
            if rel:
                want = rel.rstrip("/")
                items = [i for i in items if i == want or i.startswith(want + "/")]
            # 1. clear what did not exist then, or was something else (a file that became a folder)
            for item in sorted(items, key=lambda i: i.count("/"), reverse=True):
                src, dst = src_root / item, dst_root / item
                if not os.path.lexists(dst):
                    continue
                if not os.path.lexists(src):
                    if dst.is_dir() and not dst.is_symlink() and not any(dst.iterdir()):
                        dst.rmdir()
                        done.append(f"removed the empty folder {item} (it did not exist before)")
                        continue
                    try:
                        fileops.trash(str(dst))
                        done.append(f"moved {item} to the trash (it did not exist before)")
                    except OSError:   # a drive without a trash, such as a USB stick: kept with the snapshots instead
                        n, keep = 1, self.store / "removed" / dst.name
                        while os.path.lexists(keep):
                            n, keep = n + 1, keep.with_name(f"{n}-{dst.name}")
                        keep.parent.mkdir(exist_ok=True)
                        shutil.move(str(dst), str(keep))
                        done.append(f"moved {item} to {keep} (it did not exist before, and this drive has no trash)")
                elif _fingerprint(src)[0] != _fingerprint(dst)[0]:
                    _remove(dst)
            # 2. put back, parents first
            for item in sorted(items, key=lambda i: i.count("/")):
                src, dst = src_root / item, dst_root / item
                if not os.path.lexists(src):
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                if src.is_dir() and not src.is_symlink():
                    dst.mkdir(exist_ok=True)
                    shutil.copystat(src, dst)
                else:
                    _remove(dst)
                    if not _clone(src, dst):
                        done.append(f"could not put back {item}")
                        continue
                done.append(f"restored {item}")
        return done

    @classmethod
    def load(cls, session_id: str, store: Path | None = None) -> "Rewind":
        st = Path(store or DATA / "rewind") / session_id
        snaps = json.loads((st / "snapshots.json").read_text())
        roots = [r["root"] for r in snaps[0]["roots"]] if snaps else []
        rw = cls(session_id, roots, store)
        rw.snaps = snaps
        return rw

    def cleanup(self):
        shutil.rmtree(self.store, ignore_errors=True)


def prune(store: Path | None = None, keep: int = 20, days: float = 7) -> int:
    """Delete snapshots older than `days`, but always keep the newest `keep`. Returns how many went."""
    runs = sorted(Path(store or DATA / "rewind").glob("*/snapshots.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    old = [p.parent for p in runs[keep:] if time.time() - p.stat().st_mtime > days * 86400]
    for d in old:
        shutil.rmtree(d, ignore_errors=True)
    return len(old)
