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


def _shares(root: Path, store: Path) -> bool:
    """Can a copy in the store share its data with the files in root? Tried with one file."""
    if osp.WINDOWS:
        return False
    probe = store / ".probe"
    for dirpath, _, files in os.walk(root):
        for f in files:
            fp = Path(dirpath) / f
            try:
                if not stat.S_ISREG(fp.lstat().st_mode) or not fp.stat().st_size or not os.access(fp, os.R_OK):
                    continue
            except OSError:
                continue
            ok = _clone(fp, probe, "always")
            probe.unlink(missing_ok=True)
            return ok
    return True      # nothing to copy


def _names(root: Path) -> set[str]:
    return {(Path(d) / n).relative_to(root).as_posix() for d, dirs, files in os.walk(root) for n in dirs + files}


HASH_LIMIT = 8_000_000
SPARE = 2_000_000_000             # a copy that needs space of its own must leave this much on the disk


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


class Rewind:
    def __init__(self, session_id: str, roots: list[str], store: Path | None = None,
                 copy_cap_bytes: int = 2_000_000_000):
        self.session = session_id
        self.roots = [Path(os.path.expanduser(r)).resolve() for r in roots]
        self.store = Path(store or DATA / "rewind") / session_id
        self.cap = copy_cap_bytes
        self.snaps: list[dict] = []

    def snapshot(self, label: str) -> dict:
        n, name = 1, self.store
        while not self.snaps and (self.store / "snapshots.json").exists():      # another session's copies: never into them
            n += 1
            self.store = name.with_name(f"{name.name}-{n}")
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
            more = {}
            if _is_subvolume(root) and subprocess.run(["btrfs", "subvolume", "snapshot", str(root), str(dst)],
                                                      capture_output=True).returncode == 0:
                method = "subvolume"
            else:
                method = "reflink" if _shares(root, self.store) else "copy"
                if method == "copy":
                    more["bytes"] = size = _size(root, self.cap)
                    if size > self.cap:
                        rec["roots"].append({"root": str(root), "method": "skipped", "why": "too big to copy"})
                        continue
                    if shutil.disk_usage(self.store).free - size < SPARE:
                        rec["roots"].append({"root": str(root), "method": "skipped", "why": "not enough free space on the disk"})
                        continue
                if not _clone(root, dst, "auto" if method == "reflink" else "never"):
                    # what could not be read is not in the copy: without this list, undo would take it for new
                    more["missing"] = sorted(_names(root) - _names(dst)) if dst.exists() else None
                    if more["missing"] is None or shutil.disk_usage(self.store).free < SPARE // 4:
                        shutil.rmtree(dst, ignore_errors=True)
                        rec["roots"].append({"root": str(root), "method": "skipped", "why": "could not be copied"})
                        continue
                    if more["missing"]:
                        method += ", without files that could not be read"
            rec["roots"].append({"root": str(root), "path": str(dst), "method": method,
                                 "seconds": round(time.time() - t, 3), **more})
        self.snaps.append(rec)
        (self.store / "snapshots.json").write_text(json.dumps(self.snaps, indent=1))
        return rec

    def skipped(self) -> list[dict]:
        """Folders that could not be saved at the start: nothing in them can be undone, or noticed."""
        return [r for r in self.snaps[0]["roots"] if "path" not in r] if self.snaps else []

    def changes(self, n: int = 0) -> list[dict]:
        """What changed since snapshot n, across all roots. Folders end with a slash."""
        out = []
        if n >= len(self.snaps):
            return out
        for r in self.snaps[n]["roots"]:
            if "path" not in r:
                continue
            before, after = _index(Path(r["path"])), _index(Path(r["root"]))
            unread = set(r.get("missing") or ())
            for rel in sorted(set(before) | set(after)):
                if unread and any(p in unread for p in (rel, *(q.as_posix() for q in Path(rel).parents))):
                    continue
                b, a = before.get(rel), after.get(rel)
                if a == b:
                    continue
                kind = "removed" if a is None else "added" if b is None else "modified"
                out.append({"root": r["root"], "path": rel + ("/" if (a or b)[0] == "dir" else ""), "change": kind})
        return out

    def mark_end(self):
        """Remember how the task left things, so that undo touches only what is still as the task left it."""
        end = {}
        for c in self.changes(0):
            item = c["path"].rstrip("/")
            p = Path(c["root"]) / item
            end[c["root"] + "\0" + item] = _fingerprint(p) if os.path.lexists(p) else None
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

    def _keep(self, p: Path, where: str) -> Path:
        """Put a file aside inside this session's own folder instead of deleting it."""
        k, keep = 1, self.store / where / p.name
        while os.path.lexists(keep):
            k, keep = k + 1, keep.with_name(f"{k}-{p.name}")
        keep.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), str(keep))
        return keep

    def restore(self, n: int = 0, rel: str | None = None) -> list[str]:
        """Put files back as they were at snapshot n. rel limits it to one path and what is below it.
        Nothing is destroyed: what did not exist before goes to the trash (or to the folder "removed" of this
        session, if the drive has none), the version that is replaced goes to the folder "replaced" of this session
        (the user may have saved it while the task ran), and what was changed after the task ended is left alone."""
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
                        keep = self._keep(dst, "removed")
                        done.append(f"moved {item} to {keep} (it did not exist before, and this drive has no trash)")
                elif _fingerprint(src)[0] != _fingerprint(dst)[0]:
                    try:
                        self._keep(dst, "replaced")
                    except OSError:      # step 2 says so
                        pass
            # 2. put back, parents first
            for item in sorted(items, key=lambda i: i.count("/")):
                src, dst = src_root / item, dst_root / item
                if not os.path.lexists(src):
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                if src.is_dir() and not src.is_symlink():
                    if os.path.lexists(dst) and not dst.is_dir():
                        done.append(f"could not put back {item}")
                        continue
                    dst.mkdir(exist_ok=True)
                    shutil.copystat(src, dst)
                else:
                    try:
                        kept = self._keep(dst, "replaced") if os.path.lexists(dst) else None
                    except OSError as e:
                        done.append(f"could not put back {item} ({e})")
                        continue
                    if not _clone(src, dst):
                        if kept is not None and not os.path.lexists(dst):
                            shutil.move(str(kept), str(dst))
                        done.append(f"could not put back {item}")
                        continue
                    if kept is not None:
                        done.append(f"restored {item} (the version it had is kept in {kept})")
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


def prune(store: Path | None = None, keep: int = 20, days: float = 7, room: int = 5_000_000_000) -> int:
    """Delete snapshots older than `days`, but always keep the newest `keep`. Copies that take space of their own
    (no btrfs or XFS) may use `room` bytes together: beyond that the oldest go first, never the newest. Returns how many went."""
    runs = sorted(Path(store or DATA / "rewind").glob("*/snapshots.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    old = [p.parent for p in runs[keep:] if time.time() - p.stat().st_mtime > days * 86400]
    used = 0
    for i, p in enumerate(runs):
        try:
            used += sum(r.get("bytes", 0) for s in json.loads(p.read_text()) for r in s["roots"] if "path" in r)
        except (OSError, ValueError, KeyError):
            continue
        if i and used > room and p.parent not in old:
            old.append(p.parent)
    for d in old:
        shutil.rmtree(d, ignore_errors=True)
    return len(old)
