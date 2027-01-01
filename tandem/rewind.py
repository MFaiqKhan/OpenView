"""Rewind (X1): copy-on-write snapshots of protected folders, a list of what a session
changed, and restore.

On btrfs (and XFS) a reflink copy shares data blocks, so a snapshot of a folder costs
metadata only. A folder that is itself a btrfs subvolume owned by the user gets a real
subvolume snapshot. Elsewhere (ext4, Windows) the first one is a real copy with a size cap, and
every later one copies only what has changed since: the rest is linked to the copy before.
This cannot undo anything outside files (a sent message, a web form).

Undo never destroys anything: what is taken away goes to the trash or into this session's own folder, and what cannot be told
apart is left where it is.
"""
from __future__ import annotations

import contextlib
import errno
import hashlib
import heapq
import json
import re
import shutil
import stat
import subprocess
import time
from collections import deque
from pathlib import Path

from . import mac, osp
from .osp import os, shown

DATA = osp.data_dir()
FIRST = "start-"                  # how the copy is called that first_copy() makes: it belongs to no task


class Gone(OSError):
    """This restore point cannot be used, and why, in words for the user. 22 December 2026: a copy that had been cleaned away
    looked like an empty folder. Then every file in Documents was "new", and "undo that" put all of them in the trash."""

    def __init__(self, why: str = "The restore point of that task is no longer there, so I cannot put anything back."):
        super().__init__(errno.ENOENT, why)

    def __str__(self):
        return self.strerror


def _is_subvolume(p: Path) -> bool:
    if osp.WINDOWS:
        return False
    try:
        return os.stat(p).st_ino == 256 and subprocess.run(["btrfs", "subvolume", "show", str(p)],
                                                            capture_output=True).returncode == 0
    except (FileNotFoundError, OSError):
        return False


def _clone(src: Path, dst: Path, share: str = "auto") -> bool:
    """Copy a file or a whole folder with its dates and rights. share="always": only if the copy can share
    its data with the original, so that it costs no space. False if something could not be read."""
    if osp.MAC:
        if share == "always" and not src.is_dir():
            return mac.clone(str(src), str(dst))
        if src.is_dir() and not src.is_symlink() and not os.path.lexists(dst) and mac.clone(str(src), str(dst)):
            return True          # the whole folder in one go: 41,000 files in 1.6 s, and in 25 s one by one with cp
        return subprocess.run(["cp", "-ac", "--", str(src), str(dst)], capture_output=True).returncode == 0        # -c: shares the data where the disk can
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
    """Can a copy in the store share its data with the files in root? Tried with a few of them: the first one may be the disk of a
    virtual machine, and those are often kept without copy-on-write."""
    if osp.WINDOWS:
        return False
    probe, tried = store / ".probe", 0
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
            tried += 1
            if ok or tried == 5:
                return ok
    return not tried      # nothing to copy


HASH_LIMIT = 8_000_000
SMALL = 1_000_000                 # above this, size and date are enough where nothing speaks against them: a task that sorts photos moves gigabytes
SPARE = 2_000_000_000             # a copy that needs space of its own must leave this much on the disk
MOST = 150_000 if osp.MAC else None  # files and folders of one protected folder that are copied before every task. A Downloads folder with 887,000 looked like
#                                      a hang: of such a folder the rest stands apart, and is copied just before OpenView touches it (cover)
AT_ONCE = 5_000                   # and so many are copied then, or MOST of them before a command
LOCKS = re.compile(r"\.~lock\..*#|~\$.*|\.goutputstream-\w+")      # what an office program or an editor keeps beside a file while it is open: no change of the user's files


def _fingerprint(fp: Path, limit: int = HASH_LIMIT) -> tuple:
    """What a path is, so that two equal fingerprints mean nothing a user cares about changed. Files larger than limit: by size and date."""
    st = fp.lstat()
    mode = 0 if osp.WINDOWS else st.st_mode & 0o7777
    if stat.S_ISLNK(st.st_mode):
        return ("link", os.readlink(fp))
    if stat.S_ISDIR(st.st_mode):
        return ("dir", mode)
    if not stat.S_ISREG(st.st_mode):
        return ("other", st.st_mode)
    if st.st_size <= limit:
        try:
            return ("file", mode, hashlib.sha1(fp.read_bytes()).hexdigest())
        except OSError:
            pass
    return ("file", mode, st.st_size, st.st_mtime_ns)  # big files: size and time, not content


def _looks_same(a: Path, b: Path) -> bool:
    """Two files of the same size and date, compared in a few places. The raw photos of one camera are all the same size, and a burst
    has one date: undo gave two of them each other's picture (22 December 2026)."""
    try:
        size = os.path.getsize(a)
        places = 16 if size > HASH_LIMIT else 4
        with open(a, "rb") as f, open(b, "rb") as g:
            for i in range(places):
                at = max(0, size - 65536) * i // (places - 1)
                f.seek(at)
                g.seek(at)
                if f.read(65536) != g.read(65536):
                    return False
        return True
    except OSError:
        return False


def _stats(root: Path, closed: list | None = None, stop=frozenset()) -> dict[str, os.stat_result]:
    """Everything below a folder with size and dates, without opening a file. closed: gets the folders that could not be looked into.
    stop: numbers of folders on the drive that are named, but not looked into."""
    out, todo = {}, [("", os.fspath(root))]
    while todo:
        rel, here = todo.pop()
        try:
            with os.scandir(here) as entries:
                for e in entries:
                    try:
                        out[rel + e.name] = st = os.lstat(e.path) if osp.WINDOWS else e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.S_ISDIR(st.st_mode) and st.st_ino not in stop:
                        todo.append((rel + e.name + "/", e.path))
        except OSError:
            if closed is not None:
                closed.append(rel.rstrip("/"))
    return out


def _portion(root: Path, most: int, want: str = "", flat: bool = False) -> tuple[dict[str, os.stat_result], list, dict[str, int], dict[str, list]]:
    """As much of a folder as can be copied in a short time. The folders in it take turns, and whoever has had the least is next: one
    giant (node_modules, a data set) costs the others nothing, and what lies near the top comes first. want: a name in it that must be there.
    flat: only what lies directly in it.
    Returns what is to be copied, the folders that could not be looked into, those that stand apart (path -> number on the drive), and
    the files for which there was no room in the folder itself (path -> mark)."""
    out, closed, apart, over = {}, [], {}, {}

    def look(rel: str, room: int | None) -> list[str] | None:
        """The folders in this one. None: it does not fit."""
        try:
            with os.scandir(os.path.join(root, rel) if rel else root) as entries:
                here = list(entries)
        except OSError:
            closed.append(rel)
            return []
        if room is not None and len(here) > room:
            return None
        folders, left = [], most
        for e in sorted(here, key=lambda e: e.name != want):
            try:
                st = os.lstat(e.path) if osp.WINDOWS else e.stat(follow_symlinks=False)
            except OSError:
                continue
            name = f"{rel}/{e.name}" if rel else e.name
            if stat.S_ISDIR(st.st_mode):
                folders.append(name)
                inos[name] = st.st_ino
            elif room is None and left <= 0 and e.name != want:
                over[name] = _mark(st)
                continue
            out[name] = st
            left -= 1
        return folders
    inos: dict[str, int] = {}
    first = look("", None)
    turns = [] if flat else [(0, i, deque([f])) for i, f in enumerate(first)]
    if flat:
        apart.update((f, inos[f]) for f in first)
    read = len(out)
    while turns:
        had, i, todo = heapq.heappop(turns)
        rel, n = todo.popleft(), len(out)
        inside = look(rel, most - n) if n < most and read < 2 * most else None
        if inside is None:
            apart[rel] = inos[rel]
            read += 1000                         # its names were read for nothing, or not at all
        else:
            had, read = had + 1 + len(out) - n, read + 1 + len(out) - n
            todo += inside
        if todo:
            heapq.heappush(turns, (had, i, todo))
    for rel in apart:
        out.pop(rel, None)
    return out, closed, apart, over


def _share_many(src: Path, dst: Path, names: list[str]) -> None:
    """These files and whole folders, in copies that share their data. What cannot be copied so is not there afterwards."""
    if osp.MAC:
        for n in names:
            _clone(src / n, dst / n, "always")
        return
    for i in range(0, len(names), 500):
        subprocess.run(["cp", "-a", "--reflink=always", "-t", str(dst), "--", *(str(src / n) for n in names[i:i + 500])], capture_output=True)


def _untouched(copy: os.stat_result, now: os.stat_result, since: float, number: int | None = None) -> bool:
    """Is this file certainly the one that was copied then, without reading it? Its size and date are the same, and the system has
    noted no change to it since shortly before the copy was made (a program can set the date back, but not that note).
    Until 22 December 2026 every file was read, both times: 30 s after every task on a real computer, 0 s in the small test folders.
    number: which file on the drive stood here then. Two folders with files of the same names, sizes and dates that exchange their names
    leave no other trace (23 December 2026)."""
    return ((number is None or number == now.st_ino) and stat.S_ISREG(copy.st_mode) and stat.S_ISREG(now.st_mode) and copy.st_size == now.st_size and copy.st_mtime_ns == now.st_mtime_ns
            and (osp.WINDOWS or copy.st_mode == now.st_mode and now.st_ctime_ns < (since - CLOCK) * 1e9))


CLOCK = 3.0          # seconds: some drives (USB sticks) note times only every two seconds
ONLY_A_NAME = 0x441000      # Windows: the file itself is in the cloud (OneDrive), and reading it would download it


HALF_WAY = re.compile(r"\.openview-\d+(-\d+)?\.part")      # what an undo that was broken off left behind


def _index(root: Path, without=frozenset()) -> dict[str, tuple]:
    """without: paths that are left out, with all that is in them."""
    out = {}
    for dirpath, dirs, files in os.walk(root):
        for name in [*dirs, *files]:
            fp = Path(dirpath) / name
            if without and fp.relative_to(root).as_posix() in without:
                if name in dirs:
                    dirs.remove(name)
                continue
            try:
                out[fp.relative_to(root).as_posix()] = _fingerprint(fp)
            except OSError:
                continue
    return out


def _far(p) -> Path:
    """Windows opens a path of more than 260 characters only in this form, and a copy lies some 50 characters deeper than its original:
    one deep folder (node_modules), and no task had a restore point any more (22 December 2026)."""
    if not osp.WINDOWS:
        return Path(p)
    s = str(Path(p).absolute())
    return Path(s if s.startswith("\\\\?\\") else "\\\\?\\UNC" + s[1:] if s.startswith("\\\\") else "\\\\?\\" + s)


def straight(p: str) -> str:
    """The path as the restore point knows it: Documents, or the whole home folder, can be a link to another drive, and Windows has short
    names for long ones. A link at the end stays itself."""
    return osp.slashes(os.path.join(os.path.realpath(os.path.dirname(p)), os.path.basename(p)))


def _above(rel: str):
    """a/b/c -> a/b, a"""
    while "/" in rel:
        rel = rel.rpartition("/")[0]
        yield rel


def _mark(st: os.stat_result) -> list:
    return [st.st_size, st.st_mtime_ns, st.st_ino]


def _left(r: dict) -> dict[str, list | None]:
    """What of a folder is not in its copy: path -> [size, date, number on the drive], or None where nothing is known, nor what is in it."""
    m = r.get("missing") or {}
    return m if isinstance(m, dict) else dict.fromkeys(m)


def _note(f: Path, what):
    """Written whole or not at all: after a full disk an empty file made every later undo fail."""
    new = f.with_name(f.name + ".new")
    try:
        new.write_text(json.dumps(what))
        os.replace(new, f)
    except OSError:
        with contextlib.suppress(OSError):
            new.unlink()
        raise


@contextlib.contextmanager
def _writable(*folders: Path):
    """A folder that lets nobody write in it (an archive) gives nothing out and takes nothing back: for this one step it does."""
    was = []
    for d in folders:
        with contextlib.suppress(OSError):
            mode = d.stat().st_mode & 0o7777
            if not osp.WINDOWS and mode & 0o300 != 0o300:
                os.chmod(d, mode | 0o700)
                was.append((d, mode))
    try:
        yield
    finally:
        for d, mode in was:
            with contextlib.suppress(OSError):
                os.chmod(d, mode)


def _why(e: Exception) -> str:
    n = getattr(e, "errno", None)
    return "the disk is full" if n in (errno.ENOSPC, errno.EDQUOT) else "something else is in its place" if n in (errno.EEXIST, errno.ENOTDIR, errno.EISDIR) else str(getattr(e, "strerror", None) or e)


class Rewind:
    def __init__(self, session_id: str, roots: list[str], store: Path | None = None,
                 copy_cap_bytes: int = 2_000_000_000):
        self.session = session_id
        self.roots = [Path(os.path.expanduser(r)).resolve() for r in roots]
        self.store = Path(store or DATA / "rewind") / session_id
        self.cap = copy_cap_bytes
        self.snaps: list[dict] = []
        self.binned: dict[str, str | None] = {}      # what the task put in the trash: from where -> where it lies now
        self._end: tuple | None = None               # how the task left things (mark_end), read once
        self._end_at = 0                             # when that was written
        self._prints: dict[str, tuple] = {}
        self._numbers: dict[str, dict[str, int]] = {}
        self._begun: set[str] | None = None          # see _undoing

    # ---------------- making one ----------------
    def _ids(self, r: dict) -> dict[str, int]:
        """Which file on the drive stood at which path when this copy was made (empty for copies made before 23 December 2026)."""
        at = r.get("ids")
        if not at:
            return {}
        if at not in self._numbers:
            try:
                self._numbers[at] = json.loads(Path(at).read_text())
            except (OSError, ValueError):
                self._numbers[at] = {}
        return self._numbers[at]

    def _earlier(self, root: Path, real: bool = True) -> tuple[Path | None, float, dict[str, int]]:
        """The newest copy of this folder, from this task or one before, when it was made, and the numbers of its files on the drive.
        real: one that takes space of its own."""
        for snaps in (self.snaps, *(r["snaps"] for r in _runs(self.store.parent)[:12] if r["dir"] != self.store or not self.snaps)):
            for s in reversed(snaps):
                for r in s["roots"]:
                    if _far(r["root"]) == _far(root) and "path" in r and r["method"].startswith("copy" if real else ("copy", "reflink")) and os.path.isdir(r["path"]):
                        return Path(r["path"]), s["t"], self._ids(r)
        return None, 0.0, {}

    def _fits(self, files: list[tuple[str, os.stat_result]], left: dict) -> int | None:
        """How many bytes these files need. Above the limit the biggest ones are taken off the list and noted in left. None: the disk is too full."""
        files.sort(key=lambda f: f[1].st_size)
        size = sum(st.st_size for _, st in files)
        while files and size > self.cap:
            rel, st = files.pop()
            size -= st.st_size
            left[rel] = _mark(st)
        return size if shutil.disk_usage(self.store).free - size >= SPARE else None

    @staticmethod
    def _fill(root: Path, dst: Path, files: list[tuple[str, os.stat_result]], left: dict) -> bool:
        """Real copies of these files. What cannot be read is noted in left. False: the disk is full."""
        for rel, st in files:
            try:
                shutil.copy2(root / rel, dst / rel, follow_symlinks=False)
            except OSError as e:
                with contextlib.suppress(OSError):
                    os.unlink(dst / rel)         # half a file
                if e.errno in (errno.ENOSPC, errno.EDQUOT):
                    return False
                if os.path.lexists(root / rel):
                    left[rel] = _mark(st)
        return True

    @staticmethod
    def _linked(old: Path | None, made: float, ids: dict, dst: Path, files: list) -> tuple[list, int]:
        """What an earlier copy has already is linked: one file with two names, no space and no time (nothing in the store is ever written
        again, so the names cannot get in each other's way). Returns the files that have to be copied, and how many were linked."""
        rest = []
        for rel, st in files:
            try:
                if old is None or not _untouched(os.lstat(old / rel), st, made, ids.get(rel)):
                    raise OSError
                os.link(old / rel, dst / rel)
            except OSError:                      # not the same, too many names for one file, or that copy was just cleaned away
                rest.append((rel, st))
        return rest, len(files) - len(rest)

    def _copy(self, root: Path, dst: Path, part: tuple | None = None) -> dict:
        """A real copy, for drives where two files cannot share their data. Until 22 December 2026 every task copied everything again, up
        to 2 GB for each folder, and a folder above that was not saved at all. Of a folder that is larger the biggest files are left out;
        their size, date and number are noted, so that undo finds them again when the task has moved them.
        Returns {"why": ...} if it cannot be done."""
        old, made, ids = self._earlier(root)
        files, folders, left, closed = [], [], {}, []
        if part is not None:
            closed, left = part[1], {**dict.fromkeys(part[2]), **part[3]}
        for rel, st in (_stats(root, closed) if part is None else part[0]).items():
            if stat.S_ISDIR(st.st_mode):
                folders.append(rel)
            elif not stat.S_ISREG(st.st_mode) and not stat.S_ISLNK(st.st_mode):
                left[rel] = None
            elif getattr(st, "st_file_attributes", 0) & ONLY_A_NAME:
                left[rel] = _mark(st)
            else:
                files.append((rel, st))
        if "" in closed:
            return {"why": "it could not be read"}
        left.update(dict.fromkeys(closed))
        known = []
        if old is not None:
            for rel, st in files:
                with contextlib.suppress(OSError):
                    if _untouched(os.lstat(old / rel), st, made, ids.get(rel)):
                        known.append(rel)
        have = set(known)
        new = [f for f in files if f[0] not in have]
        size = self._fits(new, left)
        if size is None:
            return {"why": "not enough free space on the disk"}
        dst.mkdir()
        for rel in sorted(folders, key=lambda r: r.count("/")):
            try:
                (dst / rel).mkdir(exist_ok=True)
            except OSError:                      # its name is too long there: then its files cannot be copied either, and are noted
                left[rel] = None
        rest, linked = self._linked(old, made, ids, dst, [f for f in files if f[0] in have])
        if not self._fill(root, dst, new + rest, left):
            return {"why": "not enough free space on the disk"}
        for rel in [*sorted(folders, key=lambda r: -r.count("/")), ""]:
            with contextlib.suppress(OSError):
                shutil.copystat(root / rel, dst / rel)
        return {"bytes": size, "linked": linked, **({"missing": left} if left else {})}

    @staticmethod
    def _share_part(root: Path, dst: Path, part: tuple) -> set[str]:
        """Whole folders in one go where nothing in them stands apart, and the others piece by piece."""
        out, closed, apart, over = part
        split = {"", *(a for rel in (*apart, *over, *closed) for a in _above(rel)), *closed}
        dst.mkdir()
        inside: dict[str, list[str]] = {}
        for rel in out:
            up, _, name = rel.rpartition("/")
            if up in split and rel not in split:
                inside.setdefault(up, []).append(name)
        for d in sorted(split, key=lambda d: (d != "", d.count("/"))):
            if d:
                (dst / d).mkdir(exist_ok=True)
            _share_many(root / d, dst / d, inside.get(d, []))
        return split

    def _share(self, root: Path, dst: Path, part: tuple | None = None) -> dict:
        """A copy that shares its data with the original. What cannot share it (the disk of a virtual machine is often kept without
        copy-on-write) was copied in full before every task, however large (until 22 December 2026): now as in _copy, up to the limit."""
        split = ()
        files, left, closed = [], {}, []
        if part is not None:
            split = self._share_part(root, dst, part)
            closed, left = part[1], {**dict.fromkeys(part[2]), **part[3]}
        elif _clone(root, dst, "always"):
            return {}
        if not dst.is_dir():
            return {"why": "it could not be copied"}
        got = _stats(dst)
        for rel, st in (_stats(root, closed) if part is None else part[0]).items():
            g = got.get(rel)
            if g is not None and (g.st_size == st.st_size or not stat.S_ISREG(st.st_mode)):
                continue
            if stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
                files.append((rel, st))
            elif stat.S_ISDIR(st.st_mode):
                with contextlib.suppress(OSError):
                    (dst / rel).mkdir(exist_ok=True)
            else:
                left[rel] = None
        if "" in closed:
            return {"why": "it could not be read"}
        left.update(dict.fromkeys(closed))
        with _writable(*{(dst / rel).parent for rel, _ in files}):
            rest, linked = self._linked(*self._earlier(root, real=False), dst, files)
            size = self._fits(rest, left)
            if size is None or not self._fill(root, dst, rest, left):
                return {"why": "not enough free space on the disk"}
        for rel in sorted(split, key=lambda r: (r == "", -r.count("/"))):
            with contextlib.suppress(OSError):
                shutil.copystat(root / rel, dst / rel)
        return {"bytes": size, "linked": linked, **({"missing": left} if left else {})}

    def snapshot(self, label: str, ahead: bool = False) -> dict:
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
            dst = _far(self.store / f"{idx:03d}" / f"root{i}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            t, more = time.time(), {}
            ids = dst.with_name(f"ids{i}.json")
            part = _portion(_far(root), MOST) if MOST else None
            with contextlib.suppress(OSError):
                _note(ids, {rel: st.st_ino for rel, st in (part[0] if part else _stats(_far(root))).items()})
            if part and not part[2] and not part[3]:
                part = None                      # all of it fits
            if _is_subvolume(root) and subprocess.run(["btrfs", "subvolume", "snapshot", str(root), str(dst)],
                                                      capture_output=True).returncode == 0:
                method = "subvolume"
            else:
                method = "reflink" if _shares(root, self.store) else "copy"
                if method == "copy" and ahead:      # so that a task that starts meanwhile finds what is copied already
                    _note(self.store / "snapshots.json", [{**rec, "roots": [*rec["roots"], {"root": str(root), "path": str(dst), "method": "copy", "unfinished": True}]}])
                more = self._share(root, dst, part) if method == "reflink" else self._copy(_far(root), dst, part)
                if "why" in more:
                    _delete(dst)
                    rec["roots"].append({"root": str(root), "method": "skipped", **more})
                    continue
                if more.get("missing"):
                    method += ", without files that could not be read"
                if part is not None:
                    more["apart"] = part[2]
            rec["roots"].append({"root": str(root), "path": str(dst), "method": method, **({"ids": str(ids)} if ids.exists() else {}),
                                 "seconds": round(time.time() - t, 3), **more})
        self.snaps.append(rec)
        _note(self.store / "snapshots.json", self.snaps)
        return rec

    def skipped(self) -> list[dict]:
        """Folders that could not be saved at the start: nothing in them can be undone, or noticed."""
        return [r for r in self.snaps[0]["roots"] if "path" not in r] if self.snaps else []

    def saved(self, path: str) -> bool:
        """Can what stands at this path be put back? Not if its folder could not be saved, or if it was left out of the copy (too large).
        True also where nothing stood."""
        path = straight(path)
        for r in self.snaps[0]["roots"] if self.snaps else ():
            root = osp.slashes(r["root"])
            if osp.inside(path, root):
                rel, left = osp.slashes(os.path.relpath(path, root)), _left(r)
                return "path" in r and rel not in left and not any(left.get(p, 0) is None for p in _above(rel))
        return True

    def parted(self) -> bool:
        """Is there a folder so large that only a part of it was copied before the task?"""
        return any("apart" in r for s in self.snaps for r in s["roots"])

    def cover(self, paths: list[str], deep: bool = False) -> bool:
        """These paths are about to be touched. What of them stands apart from the copy is copied now, so that undo works there as
        everywhere. deep: a command follows, and it may change everything below them. False: something could not be saved."""
        good, new = True, False
        for path in paths if self.parted() else ():
            path = straight(path)
            root = next((x for x in self.roots if osp.inside(path, osp.slashes(str(x)))), None)
            if root is None:
                continue
            rel = osp.slashes(os.path.relpath(path, root))
            way = [*reversed([*_above(rel)]), rel]
            for r in (r for s in self.snaps for r in s["roots"] if "apart" in r):
                # known by the number on the drive, and not by the path: the task may have moved it already
                for k, d in enumerate(way):
                    with contextlib.suppress(OSError):
                        home = self._home(r, st := os.lstat(_far(root) / d))
                        if home is not None:
                            most = 0 if d != rel else MOST or AT_ONCE if deep else AT_ONCE
                            new = True
                            good = self._open_up(r, home, _far(root) / d, most, way[k + 1].rpartition("/")[2] if d != rel else "") and good
                        elif d == rel and (m := self._marked(r, st)) is not None:
                            new, good = True, self._late(r, m, _far(root) / d) and good
                if deep and os.path.isdir(path) and not os.path.islink(path):
                    new, good = True, self._all_below(r, _far(root) / rel) and good
        if new:
            with contextlib.suppress(OSError):   # this program still knows it
                _note(self.store / "snapshots.json", self.snaps)
        return good

    @staticmethod
    def _home(r: dict, st: os.stat_result) -> str | None:
        """Where a folder stood that stands apart from the copy."""
        return next((k for k, i in r["apart"].items() if i == st.st_ino), None) if stat.S_ISDIR(st.st_mode) else None

    @staticmethod
    def _marked(r: dict, st: os.stat_result) -> str | None:
        """Where a file stood that was only noted."""
        return next((k for k, m in _left(r).items() if m == _mark(st)), None) if not stat.S_ISDIR(st.st_mode) else None

    def _all_below(self, r: dict, top: Path) -> bool:
        """Copy all that is below a folder, up to MOST files. False: there is more."""
        room, good = MOST or AT_ONCE, True
        while room > 0:
            homes = {i: k for k, i in r["apart"].items()}
            marks = {m[2]: k for k, m in _left(r).items() if m}
            below, opened = _stats(top, stop=frozenset(homes)), False
            for rel, st in below.items():
                if stat.S_ISDIR(st.st_mode) and st.st_ino in homes and room > 0:
                    had = len(self._ids(r))
                    ok = self._open_up(r, homes[st.st_ino], top / rel, room, "")
                    good, opened, room = good and ok, opened or ok, room - max(1, len(self._ids(r)) - had)
            if not opened:
                late = [(marks[st.st_ino], top / rel) for rel, st in below.items() if st.st_ino in marks and not stat.S_ISDIR(st.st_mode)]
                for k, src in late[:room]:
                    good = self._late(r, k, src) and good
                return good and len(late) <= room and not any(st.st_ino in homes for st in below.values() if stat.S_ISDIR(st.st_mode))
        return False                             # more than can be copied while somebody waits

    def _open_up(self, r: dict, d: str, root: Path, most: int, want: str) -> bool:
        """Copy a folder that stood apart, from where it is now. most: so much of what is below it; 0: only what lies directly in it."""
        dst = Path(r["path"]) / d
        try:
            if os.lstat(root).st_ino != r["apart"][d]:           # another one stands there now
                return False
            part = _portion(root, most or AT_ONCE, want, flat=not most)
            if "" in part[1]:
                return False
            with _writable(dst.parent):
                if os.path.lexists(dst):         # left by a try that did not get to its end
                    _delete(dst)
                got = (self._share if r["method"].startswith("reflink") else self._copy)(root, dst, part)
                if "why" in got:
                    _delete(dst)
                    return False
        except OSError:
            return False
        ids = self._ids(r)
        ids.update({d: r["apart"][d], **{f"{d}/{rel}": st.st_ino for rel, st in part[0].items()}})
        if r.get("ids"):
            with contextlib.suppress(OSError):
                _note(Path(r["ids"]), ids)
        r["missing"] = {**{k: v for k, v in _left(r).items() if k != d}, **{f"{d}/{k}": v for k, v in got.get("missing", {}).items()}}
        r["apart"] = {**{k: v for k, v in r["apart"].items() if k != d}, **{f"{d}/{k}": v for k, v in part[2].items()}}
        r["bytes"] = r.get("bytes", 0) + got.get("bytes", 0)
        return True

    def _late(self, r: dict, rel: str, src: Path) -> bool:
        """Copy one file that was only noted, if it is still what it was."""
        dst = Path(r["path"]) / rel
        try:
            st = os.lstat(src)
            if _mark(st) != _left(r)[rel]:
                return False
            with _writable(dst.parent):
                if not (r["method"].startswith("reflink") and _clone(src, dst, "always")):
                    if st.st_size > self.cap or shutil.disk_usage(self.store).free - st.st_size < SPARE or getattr(st, "st_file_attributes", 0) & ONLY_A_NAME:
                        return False
                    shutil.copy2(src, dst, follow_symlinks=False)
                    r["bytes"] = r.get("bytes", 0) + st.st_size
        except OSError:
            with contextlib.suppress(OSError):
                os.unlink(dst)
            return False
        r["missing"] = {k: v for k, v in _left(r).items() if k != rel}
        return True

    # ---------------- what is different ----------------
    def _print(self, p: Path, limit: int | None = None) -> tuple:
        """_fingerprint, but what has not changed since is not read twice. What changed only a moment ago is: a second change within
        the same tick of the clock would not be noticed."""
        limit = HASH_LIMIT if limit is None else limit
        st = os.lstat(p)
        key = (st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_mode)
        known = self._prints.get((str(p), limit))
        if known is not None and known[0] == key:
            return known[1]
        got = _fingerprint(p, limit)
        if time.time() - st.st_ctime > CLOCK:
            self._prints[str(p), limit] = (key, got)
        return got

    def changes(self, n: int = 0) -> list[dict]:
        """What changed since snapshot n, across all roots. Folders end with a slash. What was a folder and is a file now (or the other
        way round) is gone and new. "unsaved": it is not in the copy, so what stood in it cannot come back. "number": a folder that stands
        apart from the copy. It is not looked into, but it is known by its number on the drive, and so it can go back to its place."""
        out = []
        if n >= len(self.snaps):
            return out
        since = self.snaps[n]["t"]
        for r in self.snaps[n]["roots"]:
            if "path" not in r:
                continue
            copy, root, left = Path(r["path"]), _far(r["root"]), _left(r)
            apart = r.get("apart") or {}
            before, after, ids = _stats(copy), _stats(root, stop=frozenset(apart.values())), self._ids(r)
            if r.get("unfinished") or not copy.is_dir():        # looked at afterwards: it may be cleaned away this very moment (_away gives it another name first)
                raise Gone()
            blank = {k for k, v in left.items() if v is None}
            at_home = {k for k, i in apart.items() if k in after and after[k].st_ino == i}
            away = {i: k for k, i in apart.items() if k not in at_home}
            strays = {k: st.st_ino for k, st in after.items() if away and st.st_ino in away and stat.S_ISDIR(st.st_mode)}
            for k in strays:
                out.append({"root": r["root"], "path": k + "/", "change": "added", "number": strays[k]})
            out += [{"root": r["root"], "path": k + "/", "change": "removed", "unsaved": True, "number": i} for i, k in away.items() if i in strays.values() or k not in after]
            for rel in sorted({*before, *after, *(left.keys() - blank)}):
                if rel in strays or blank and (rel in blank or not blank.isdisjoint(_above(rel))) or LOCKS.fullmatch(rel.rpartition("/")[2]):
                    continue
                b, a, was = before.get(rel), after.get(rel), left.get(rel)
                more = {}
                if was is not None and b is None:
                    if a is not None and _mark(a)[:2] == was[:2]:
                        continue
                    more = {"unsaved": True}
                elif a is not None and b is not None:
                    if _untouched(b, a, since, ids.get(rel)):
                        continue
                    try:
                        same = self._print(copy / rel) == (now := self._print(root / rel)) and (len(now) < 4 or _looks_same(copy / rel, root / rel))
                    except OSError:                  # it went away this very moment
                        if os.path.lexists(root / rel):
                            continue
                        a, same = None, False
                    if same:
                        continue
                was_folder, is_folder = b is not None and stat.S_ISDIR(b.st_mode), a is not None and stat.S_ISDIR(a.st_mode)
                there = b is not None or was is not None
                kinds = ["removed"] if a is None else ["added"] if not there else ["modified"] if was_folder == is_folder else ["removed", "added"]
                out += [{"root": r["root"], "path": rel + ("/" if (was_folder if k == "removed" else is_folder) else ""), "change": k,
                         **(more if k != "added" else {})} for k in kinds]
        return out

    def moves(self, every: list[dict], n: int = 0) -> list[tuple[tuple[str, str], tuple[str, str]]]:
        """Of these changes, what is the same thing in another place: ((root, old path), (root, new path)). Whole folders first, then
        single files. The list of changes and undo both ask this, so they cannot disagree."""
        gone, came = ([(c["root"], c["path"]) for c in every if c["change"] == k] for k in ("removed", "added"))
        if not gone or not came:
            return []
        rec = self.snaps[n]
        copies, left = ({r["root"]: f(r) for r in rec["roots"] if "path" in r} for f in (lambda r: Path(r["path"]), _left))
        unsaved = {(c["root"], c["path"]) for c in every if c.get("unsaved") and c["change"] == "removed"}
        numbered = {c["number"]: (c["root"], c["path"]) for c in every if "number" in c and c["change"] == "removed"}

        def old(x):
            return copies[x[0]] / x[1].rstrip("/")

        def new(y):
            return _far(y[0]) / y[1].rstrip("/")

        def name(x):
            return x[1].rstrip("/").rpartition("/")[2]
        marks: dict[tuple, list] = {}
        for side, some, at in ((0, gone, old), (1, came, new)):
            for x in some:
                if not x[1].endswith("/"):
                    if side == 0 and x in unsaved:
                        marks[side, x] = left[x[0]][x[1]]
                        continue
                    with contextlib.suppress(OSError):
                        st = os.lstat(at(x))
                        if stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
                            marks[side, x] = _mark(st)

        numbers = {m[2] for (side, _), m in marks.items() if side == 1}

        def kept_out(x, y) -> bool:              # nothing but size, date and number can tell for a file that is not in the copy
            a, b = marks.get((0, x)), marks.get((1, y))
            return bool(a and b) and a[0] == b[0] and (a[2] == b[2] or a[1] == b[1] and a[2] not in numbers)       # a burst of photos has one size and one date

        def key(p: Path) -> tuple:               # without the rights: another drive may give it others
            f = self._print(p)
            return ("file", *f[2:]) if f[0] == "file" else f

        def same(x, y) -> bool:
            if x in unsaved:
                return kept_out(x, y)
            a, b = marks.get((0, x)), marks.get((1, y))
            if not a or not b or a[0] != b[0]:
                return False
            if a[1] == b[1] and a[0] > SMALL:    # a move keeps the date, to the billionth of a second: no need to read gigabytes
                return name(x) == name(y) or _looks_same(old(x), new(y))
            try:
                return key(old(x)) == key(new(y)) and (a[0] <= HASH_LIMIT or _looks_same(old(x), new(y)))
            except OSError:
                return False

        def trees(side: int, some: list[tuple]) -> tuple[dict, dict]:
            """For every folder a sign of all that is in it (names and sizes), and what lies directly in it."""
            kids: dict[tuple, list] = {}
            for x in some:
                kids.setdefault((x[0], x[1].rstrip("/").rpartition("/")[0] + "/"), []).append(x)
            signs: dict[tuple, str] = {}
            for x in sorted((x for x in some if x[1].endswith("/")), key=lambda x: -x[1].count("/")):
                inside = sorted((name(k), str(signs.get(k, "") if k[1].endswith("/") else marks.get((side, k), "?")[0])) for k in kids.get(x, ()))
                signs[x] = hashlib.sha1(repr(inside).encode("utf-8", "surrogatepass")).hexdigest() if inside else ""      # two empty folders are always alike
            return signs, kids
        out: list[tuple[tuple, tuple]] = []
        told: tuple[set, set] = set(), set()
        (was, inner), (now, _) = trees(0, gone), trees(1, came)
        alike: dict[str, list] = {}
        for y, sign in now.items():
            alike.setdefault(sign, []).append(y)
        for x in sorted(was, key=lambda x: x[1].count("/")):            # the outer ones first
            if x in told[0] or not was[x]:
                continue
            for y in sorted(alike.get(was[x], ()), key=lambda y: (name(y) != name(x), y[1].count("/"))):
                if y in told[1]:
                    continue
                todo, pairs = [x], []
                while todo:
                    for k in inner.get(todo.pop(), ()):
                        pairs.append((k, (y[0], y[1] + k[1][len(x[1]):])))
                        if k[1].endswith("/"):
                            todo.append(k)
                if all(a[1].endswith("/") or same(a, b) for a, b in pairs):
                    out.append((x, y))
                    for i in (0, 1):
                        told[i].update((x, y)[i:i + 1], (p[i] for p in pairs))
                    break
        for c in every:                          # a folder that stands apart: the same number on the drive
            y, x = (c["root"], c["path"]), numbered.get(c.get("number"))
            if c["change"] == "added" and x is not None and x not in told[0] and y not in told[1]:
                out.append((x, y))
                told[0].add(x)
                told[1].add(y)
        single = [x for x in gone if (0, x) in marks and x not in told[0] and (marks[0, x][0] or x in unsaved)]       # empty files are all alike too

        def match(sign_old, sign_new):
            """Those with the same sign belong together, if nothing speaks against it."""
            free: dict[tuple, list] = {}
            for y in came:
                if (1, y) in marks and y not in told[1] and (s := sign_new(y)) is not None:
                    free.setdefault(s, []).append(y)
            for x in single:
                some = free.get(sign_old(x), ()) if x not in told[0] else ()
                y = next((y for y in some if y not in told[1] and same(x, y)), None)
                if y is not None:
                    out.append((x, y))
                    told[0].add(x)
                    told[1].add(y)
                    some.remove(y)

        def read(p: Path, size: int, sizes: set) -> tuple | None:
            with contextlib.suppress(OSError):
                return key(p) if size in sizes and size <= HASH_LIMIT else None
        match(lambda x: marks[0, x][2] if x in unsaved else None, lambda y: marks[1, y][2])      # not in the copy: the same number on the drive
        match(lambda x: (*marks[0, x][:2], name(x)), lambda y: (*marks[1, y][:2], name(y)))       # size, date and name: moved as they were
        match(lambda x: tuple(marks[0, x][:2]), lambda y: tuple(marks[1, y][:2]))                 # renamed too
        sizes = {marks[0, x][0] for x in single if x not in told[0] and x not in unsaved}         # with a new date: only the content tells. What has another size need not be read
        for named in (True, False):
            match(lambda x: (c := read(old(x), marks[0, x][0], sizes)) and (c, named and name(x)), lambda y: (c := read(new(y), marks[1, y][0], sizes)) and (c, named and name(y)))
        return out

    # ---------------- how the task left things ----------------
    def mark_end(self, changes: list[dict] | None = None) -> bool:
        """Remember how the task left things, so that undo touches only what is still as the task left it.
        changes: what changes(0) has just said, so that it is not worked out twice. False: it could not be written (a full disk); this
        program still knows it then."""
        end = {}
        for c in self.changes(0) if changes is None else changes:
            item = c["path"].rstrip("/")
            p = _far(c["root"]) / item
            end[c["root"] + "\0" + item] = self._print(p, SMALL) if os.path.lexists(p) else None
        self._end = (json.loads(json.dumps(end)),)
        return self._note_end(end)

    def _note_end(self, end: dict) -> bool:
        try:
            if self.binned:
                _note(self.store / "binned.json", self.binned)
            _note(self.store / "end.json", end)
        except OSError:
            return False
        finally:
            self._end_at = self._end_time()
        return True

    def _end_time(self) -> int:
        try:
            return (self.store / "end.json").stat().st_mtime_ns
        except OSError:
            return 0

    def left_as_it_is(self, root: str, item: str) -> bool:
        """A part of this change was taken back by the user's wish: the file as it is now counts as the task's, so that the rest can still go back."""
        end = dict(self.ended() or {})
        p = _far(root) / item
        end[root + "\0" + item] = json.loads(json.dumps(self._print(p, SMALL)))
        self._end = (end,)
        return self._note_end(end)

    def ended(self) -> dict | None:
        """How the task left what it changed ("root\\0path" -> what is there), or None if that was never noted."""
        if self._end is None or self._end and self._end_time() not in (0, self._end_at):      # the window "What changed" is another program, and may have taken a part back
            self._end_at = self._end_time()
            try:
                self._end = (json.loads((self.store / "end.json").read_text()),)
            except FileNotFoundError:
                self._end = ()
            except (OSError, ValueError):
                raise Gone("The notes of that restore point are damaged, so I cannot tell what is yours in it.") from None
        return self._end[0] if self._end else None

    def _since_end(self, root: str, item: str) -> bool:
        """True if the user (or anything else) changed this path after the task ended."""
        end, key, p = self.ended(), root + "\0" + item, _far(root) / item
        if end is None or HALF_WAY.fullmatch(p.name) or key in self._undoing() and not os.path.lexists(p):      # an undo took it away and was broken off, or is at it now
            return False
        if key not in end:
            return True
        was = end[key]
        if was is None or not os.path.lexists(p):
            return (was is None) == os.path.lexists(p)
        return list(self._print(p, HASH_LIMIT if len(was) == 3 else 0)) != was        # as it was noted then: by its content, or by size and date

    def _undoing(self, items=None) -> set[str]:
        """What an undo has begun with. It is noted on the disk, so that a second one finishes the work of one that was broken off (the
        power went, the program was closed). items: begin with these; an empty list: it is done."""
        f = self.store / "undoing.json"
        if items is not None:
            self._begun = {root + "\0" + path for root, path in items}
            with contextlib.suppress(OSError):
                _note(f, sorted(self._begun)) if self._begun else f.unlink(missing_ok=True)
        elif self._begun is None:
            try:
                self._begun = set(json.loads(f.read_text()))
            except (OSError, ValueError, TypeError):
                self._begun = set()
        return self._begun

    # ---------------- putting it back ----------------
    def _keep(self, p: Path, where: str) -> Path:
        """Put a file aside inside this session's own folder instead of deleting it."""
        from . import files as fileops
        k, keep = 1, self.store / where / p.name
        while os.path.lexists(keep):
            k, keep = k + 1, keep.with_name(f"{k}-{p.name}")
        keep.parent.mkdir(parents=True, exist_ok=True)
        fileops.relocate(p, keep)
        return keep

    @staticmethod
    def _bring(p: Path, to: Path):
        """Move it, whole or not at all. Never onto something else."""
        first = None
        if os.path.lexists(to):
            if to.is_symlink() or p.name.lower() != to.name.lower() or not os.path.samefile(p, to):      # a link in its old place leads to it, and is not it
                raise FileExistsError(errno.EEXIST, "something else is in its place", str(to))
            aside = p.with_name(f".openview-{os.getpid()}.part")        # a drive that reads "Taxes" and "taxes" as one name
            os.rename(p, aside)
            first, p = p, aside
        to.parent.mkdir(parents=True, exist_ok=True)
        with _writable(p.parent, to.parent):
            try:
                os.rename(p, to)
            except OSError as e:
                if first is not None and not os.path.lexists(first):
                    os.rename(p, first)
                    raise
                if e.errno != errno.EXDEV and not osp.WINDOWS or p.is_dir() and not p.is_symlink():
                    raise
                part = to.with_name(f".openview-{os.getpid()}.part")          # another drive
                try:
                    shutil.copy2(p, part, follow_symlinks=False)
                    os.rename(part, to)
                except OSError:
                    with contextlib.suppress(OSError):
                        os.unlink(part)
                    raise
                os.unlink(p)

    def _put(self, src: Path, dst: Path) -> Path | None:
        """A file from the copy in its old place. What is there now goes aside only when the old version lies ready beside it: until
        22 December 2026 a full disk left the first part of a file in place of the good one. Returns where the other one went."""
        dst.parent.mkdir(parents=True, exist_ok=True)
        part, kept = dst.with_name(f".openview-{os.getpid()}.part"), None
        with _writable(dst.parent):
            try:
                if not _clone(src, part):
                    raise OSError(errno.ENOSPC if shutil.disk_usage(dst.parent).free < os.lstat(src).st_size + 100_000 else errno.EIO, "its copy could not be read")
                if os.path.lexists(dst):
                    kept = self._keep(dst, "replaced")
                os.replace(part, dst)
            except OSError:
                with contextlib.suppress(OSError):
                    os.unlink(part)
                if kept is not None and not os.path.lexists(dst):
                    shutil.move(str(kept), str(dst))
                raise
        return kept

    def _swap_back(self, unsaved: set, items: set, kinds: dict, lost: dict, there, linked, done: list, bad) -> bool:
        """What is not in the copy (a film of many gigabytes) can only come back as itself. Where the task gave it another name and put
        something else in its place, or let two of them change places, it is found by its number on the drive. True: something was moved."""
        now = {}
        for y in items:
            with contextlib.suppress(OSError):
                st = os.lstat(there(y))
                if stat.S_ISREG(st.st_mode) and not linked(y):
                    now[st.st_ino, st.st_size] = y
        todo = {}
        for x in unsaved:
            m = lost[x[0]].get(x[1])
            y = now.get((m[2], m[0])) if m else None
            if y is not None and y != x and not linked(x) and ("modified" in kinds[x] or "modified" in kinds[y]):
                todo[x] = (there(y), y)
        moved, tries = False, 3 * len(todo)
        while todo and tries > 0:
            tries -= 1
            full = {str(spot) for spot, _ in todo.values()}
            x = next((x for x in todo if str(there(x)) not in full), None)
            try:
                if x is None:                    # they stand in a circle: one of them steps aside
                    x = next(iter(todo))
                    z = next(z for z, (spot, _) in todo.items() if str(spot) == str(there(x)))
                    aside = there(x).with_name(f".openview-{os.getpid()}-{tries}.part")
                    self._bring(there(x), aside)
                    todo[z] = (aside, todo[z][1])
                    moved = True
                    continue
                spot, y = todo.pop(x)
                if os.path.lexists(there(x)):
                    self._keep(there(x), "replaced")
                self._bring(spot, there(x))
                moved = True
                done.append(f"moved {shown(y[1])} back to {shown(x[1])}")
            except (OSError, StopIteration) as e:
                todo.pop(x, None)
                bad(x or ("", "it"), e)
        for spot, y in todo.values():            # never left behind under a hidden name
            if spot.name.startswith(".openview-") and not os.path.lexists(there(y)):
                with contextlib.suppress(OSError):
                    self._bring(spot, there(y))
        return moved

    def restore(self, n: int = 0, rel: str | None = None, only: list[tuple[str, str]] | None = None) -> list[str]:
        """Put files back as they were at snapshot n. rel limits it to one path and what is below it, only to these (folder, path).
        Nothing is destroyed: what did not exist before goes to the trash (or to the folder "removed" of this
        session, if the drive has none), the version that is replaced goes to the folder "replaced" of this session
        (the user may have saved it while the task ran), and what was changed after the task ended is left alone.
        One thing that cannot be put back does not keep the others from it. Raises Gone if the copy cannot be used."""
        from . import files as fileops
        if self.session.startswith(FIRST):
            raise Gone("This copy was made when OpenView started. It belongs to no task, so there is nothing to undo with it.")
        done: list[str] = []
        copies = {r["root"]: Path(r["path"]) for r in self.snaps[n]["roots"] if "path" in r}
        lost = {r["root"]: _left(r) for r in self.snaps[n]["roots"] if "path" in r}
        want = {(root, rel.rstrip("/")) for root in copies} if rel else None if only is None else {(root, p.rstrip("/")) for root, p in only}

        def wanted(k):
            return want is None or k in want or any((k[0], p) in want for p in _above(k[1]))

        def depth(k):
            return k[1].count("/"), k

        def there(k) -> Path:
            return Path(k[0]) / k[1]

        def bad(k, e):
            done.append(f"could not put back {shown(k[1])} ({_why(e)})")

        def linked(k) -> bool:                   # the way there leads through a link now: what lies there is something else, and not ours to touch
            return any((Path(k[0]) / p).is_symlink() for p in _above(k[1]))

        def look():
            every, kinds = self.changes(n), {}
            for c in every:
                kinds.setdefault((c["root"], c["path"].rstrip("/")), set()).add(c["change"])
            later = {k for k in kinds if self._since_end(*k)}
            for root, path in list(later):       # a folder is only cleared or replaced if everything in it is still as the task left it
                later.update(k for p in _above(path) if "added" in kinds.get(k := (root, p), ()))
            return every, kinds, later, {k for k in kinds if k not in later and wanted(k)}
        every, kinds, later, items = look()
        self._undoing({*items, *(tuple(k.split("\0", 1)) for k in self._undoing())})
        try:
            return self._restore(n, copies, lost, done, items, look, wanted, depth, there, bad, linked, (every, kinds, later), fileops)
        finally:
            self._undoing([])

    def _restore(self, n, copies, lost, done, items, look, wanted, depth, there, bad, linked, seen, fileops) -> list[str]:
        every, kinds, later = seen
        # 0. "Taxes" that became "taxes": on a drive where both are one name this is the same folder, and what is in it is not new
        twins, again = {(k[0], k[1].lower()): k for k in items if "removed" in kinds[k]}, False
        for k in sorted((k for k in items if "added" in kinds[k]), key=depth) if twins else ():
            old = twins.get((k[0], k[1].lower()))
            try:
                if old and there(old).name != there(k).name and os.path.lexists(there(old)) and os.path.samefile(there(k), there(old)):
                    self._bring(there(old).with_name(there(k).name), there(old))
                    again, end = True, self.ended() or {}
                    for x in [x for x in end if x == "\0".join(k) or x.startswith("\0".join(k) + "/")]:
                        end["\0".join(old) + x[len("\0".join(k)):]] = end[x]
                    done.append(f"moved {shown(k[1])} back to {shown(old[1])}")
            except OSError as e:
                bad(old, e)
        # a link that the task put where a folder or a file was: away with it first, or everything below would go through it into another folder
        for k in sorted(items, key=depth):
            if there(k).is_symlink() and not linked(k) and (k[1] in lost[k[0]] or os.path.lexists(copies[k[0]] / k[1])) and not (copies[k[0]] / k[1]).is_symlink():
                try:
                    with _writable(there(k).parent):
                        self._keep(there(k), "removed")
                    again = True
                    done.append(f"took away the link {shown(k[1])} (it did not exist before)")
                except OSError as e:
                    bad(k, e)
        if again:
            every, kinds, later, items = look()
        if self._swap_back({(c["root"], c["path"].rstrip("/")) for c in every if c.get("unsaved")} & items, items, kinds, lost, there, linked, done, bad):
            every, kinds, later, items = look()
        unsaved = {(c["root"], c["path"].rstrip("/")) for c in every if c.get("unsaved")}
        done += [f"left {shown(path)} alone (it was changed after the task)" for path in sorted({k[1] for k in later if wanted(k)})]

        binned = {straight(p): spot for p, spot in self.binned.items() if spot}
        back: set[tuple] = set()                 # old places where everything is as it was
        went: set[tuple] = set()                 # new places from which it went back (the same place can have been a file before: that is still to come)
        stay: dict[tuple, str] = {}              # new, but it is the only one of its kind: never to the trash
        # 1. what was only moved or renamed goes back the same way, so that no second copy of it lies in the trash
        own = [c for c in every if c["change"] != "added" or (c["root"], c["path"].rstrip("/")) not in later]        # a copy the user has made since is not where it went
        pairs = [((a[0], a[1].rstrip("/")), (b[0], b[1].rstrip("/"))) for a, b in self.moves(own, n)]
        while pairs:
            x, y = pairs.pop(0)
            if y not in items:                   # not asked for, or the user has changed it since
                continue
            if linked(x) or linked(y):
                stay[y] = f"left {shown(y[1])} where it is ({shown(x[1])} is behind a link now)"
                continue
            below = [k for k in kinds if k[0] == x[0] and k[1].startswith(x[1] + "/")] if (copies[x[0]] / x[1]).is_dir() else []
            if x in items:
                try:
                    self._bring(there(y), there(x))
                except OSError as e:
                    if below:                    # then what is in it, one by one
                        pairs += [(k, (y[0], y[1] + k[1][len(x[1]):])) for k in below if not (copies[k[0]] / k[1]).is_dir()]
                    elif x in unsaved:
                        stay[y] = f"left {shown(y[1])} where it is ({_why(e)})"
                    continue                     # the steps below put it back
                for k in [x, *below]:
                    back.add(k)
                    went.add((y[0], y[1] + k[1][len(x[1]):]))
                    with contextlib.suppress(OSError):
                        a, b = os.lstat(copies[k[0]] / k[1]), os.lstat(there(k))
                        if a.st_mtime_ns != b.st_mtime_ns or a.st_mode != b.st_mode:
                            shutil.copystat(copies[k[0]] / k[1], there(k), follow_symlinks=False)
                done.append(f"moved {shown(y[1])} back to {shown(x[1])}")
            elif x in later:
                stay[y] = f"left {shown(y[1])} where it is (something new is in its old place, {shown(x[1])})"
        numbers = {c["number"]: (c["root"], c["path"].rstrip("/")) for c in every if "number" in c and c["change"] == "removed"}
        for c in every:                          # a folder that is in no copy goes back to its place or stays: never to the trash
            y = c["root"], c["path"].rstrip("/")
            if c["change"] == "added" and "number" in c and y not in went and y not in stay:
                x = numbers.get(c["number"])
                try:
                    if x is None or x not in items or y not in items or linked(x) or linked(y):
                        raise OSError(errno.EEXIST, "it was changed since")
                    self._bring(there(y), there(x))
                    back.add(x)
                    went.add(y)
                    done.append(f"moved {shown(y[1])} back to {shown(x[1])}")
                except OSError as e:
                    stay[y] = f"left {shown(y[1])} where it is ({_why(e)})"
        for k in later:                          # a copy of what the user has changed since: it may be all that is left of the old version
            src = copies[k[0]] / k[1]
            if "modified" in kinds[k] and src.is_file():
                with contextlib.suppress(OSError):
                    size = os.path.getsize(src)
                    for y in (y for y in items if "added" in kinds[y] and y not in went and y not in stay and there(y).is_file() and os.path.getsize(there(y)) == size > 0):
                        if self._print(there(y))[2:] == self._print(src)[2:]:
                            stay[y] = f"left {shown(y[1])} where it is (it is what {shown(k[1])} was before you changed it)"
        # 2. what the task put in the trash comes out of it
        numbered = {x: i for i, x in numbers.items()}
        for k in sorted(items, key=depth):
            spot = binned.get(osp.slashes(str(there(k)))) if "removed" in kinds[k] and k not in back and not linked(k) else None
            if spot and os.path.lexists(spot) and not os.path.lexists(there(k)):
                src, p = copies[k[0]] / k[1], Path(spot)
                try:
                    st = os.lstat(p)
                    hole = {x[len(k[1]) + 1:] for x in lost[k[0]] if x.startswith(k[1] + "/")}         # what of it is in no copy
                    if ((st.st_ino == numbered.get(k) if lost[k[0]][k[1]] is None else _mark(st)[:2] == lost[k[0]][k[1]][:2]) if k in unsaved else
                            self._print(p) == self._print(src) and (not stat.S_ISDIR(st.st_mode) or _index(p, hole) == _index(src)) and (st.st_size <= HASH_LIMIT or _looks_same(p, src))):
                        fileops.untrash(spot, str(there(k)))
                        back |= {k, *(x for x in items if x[0] == k[0] and x[1].startswith(k[1] + "/"))}
                        done.append(f"took {shown(k[1])} out of the trash again")
                except (OSError, ValueError):
                    continue
        # 3. clear what did not exist then, or was something else (a file that became a folder)
        held = {(y[0], p) for y in stay for p in _above(y[1])}
        done += stay.values()
        still = {k for k in items if k in stay or any((k[0], p) in stay for p in _above(k[1]))}            # with a folder that stays, what is in it
        new = {k for k in items - went - still if "added" in kinds[k]}
        whole: set[tuple] = set()                # a new folder goes to the trash as one thing, not as a thousand files
        for k in sorted(new, key=depth):
            if not any((k[0], p) in whole for p in _above(k[1])) and there(k).is_dir() and not there(k).is_symlink():
                inside = _stats(there(k))
                if all((k[0], f"{k[1]}/{r}") in new or LOCKS.fullmatch(r.rpartition("/")[2]) for r in inside) and not all(stat.S_ISDIR(st.st_mode) for st in inside.values()):
                    whole.add(k)
        for k in sorted(items - still, key=depth, reverse=True):
            src, dst = copies[k[0]] / k[1], there(k)
            try:
                if not os.path.lexists(dst) or linked(k) or any((k[0], p) in whole for p in _above(k[1])):
                    continue
                if "added" in kinds[k]:
                    if k in went:
                        continue
                    if HALF_WAY.fullmatch(dst.name):
                        self._keep(dst, "removed")
                        continue
                    with _writable(dst.parent):
                        if dst.is_dir() and not dst.is_symlink() and not any(dst.iterdir()):
                            dst.rmdir()
                            done.append(f"removed the empty folder {shown(k[1])} (it did not exist before)")
                        elif k not in held:
                            try:
                                fileops.trash(str(dst))
                                done.append(f"moved {shown(k[1])} to the trash (it did not exist before)")
                            except OSError:   # a drive without a trash, such as a USB stick: kept with the snapshots instead
                                keep = self._keep(dst, "removed")
                                done.append(f"moved {shown(k[1])} to {keep} (it did not exist before, and this drive has no trash)")
                elif k not in back and k not in unsaved and _fingerprint(src)[0] != _fingerprint(dst)[0]:
                    self._keep(dst, "replaced")
            except (OSError, ValueError) as e:       # ValueError: a name that cannot be written
                bad(k, e)
        def in_trash(k) -> Path | None:
            """What is in no copy can still lie in the trash, in a folder that did not come back as a whole because it was changed before."""
            for a in _above(k[1]):
                if spot := binned.get(osp.slashes(str(there((k[0], a))))):
                    p = Path(spot) / k[1][len(a) + 1:]
                    with contextlib.suppress(OSError):
                        st, m = os.lstat(p), lost[k[0]].get(k[1])
                        if st.st_ino == numbered.get(k) if m is None else _mark(st)[:2] == m[:2]:
                            return p
            return None
        # 4. put back, parents first
        folders = []
        # what stood under a name that the user has used since, and that the task had given another name: it must not vanish when the
        # right file takes that name again (photos numbered anew, 23 December 2026)
        orphans = {k: copies[k[0]] / k[1] for k in later if kinds[k] != {"added"} and (copies[k[0]] / k[1]).is_file() and not linked(k)}
        for k in sorted((k for k in items if k not in back and kinds[k] != {"added"}), key=depth):
            src, dst = copies[k[0]] / k[1], there(k)
            try:
                if k in unsaved and (spot := in_trash(k)) is not None:
                    self._bring(spot, dst)
                    done.append(f"took {shown(k[1])} out of the trash again")
                elif k in unsaved:
                    done.append(f"could not put back {shown(k[1])} (it was too large to be saved before the task, or could not be read)")
                elif linked(k):
                    raise OSError(errno.EEXIST, "a link is in the place of its folder")
                elif k in still:
                    raise OSError(errno.EEXIST, "something else is in its place")
                elif not os.path.lexists(src):
                    raise OSError(errno.ENOENT, "its copy is gone")
                elif src.is_dir() and not src.is_symlink():
                    if os.path.lexists(dst) and (dst.is_symlink() or not dst.is_dir()):
                        raise OSError(errno.EEXIST, "something else is in its place")
                    with _writable(dst.parent):
                        dst.mkdir(parents=True, exist_ok=True)
                    folders.append((src, dst))
                    done.append(f"restored {shown(k[1])}")
                else:
                    if dst.is_dir() and not dst.is_symlink():
                        raise OSError(errno.EEXIST, "something else is in its place")
                    kept = self._put(src, dst)
                    for o, was in list(orphans.items()) if kept is not None else ():
                        if kept.is_file() and os.path.getsize(kept) == os.path.getsize(was) > 0 and self._print(kept)[2:] == self._print(was)[2:]:
                            name, m = there(o), 1
                            while os.path.lexists(to := name.with_name(f"{name.stem} (before{'' if m == 1 else f' {m}'}){name.suffix}")):
                                m += 1
                            self._bring(kept, to)
                            del orphans[o]
                            done.append(f"kept what {shown(o[1])} was before as {shown(to.name)}")
                            kept = None
                            break
                    done.append(f"restored {shown(k[1])}" + (f" (the version it had is kept in {kept})" if kept is not None else ""))
            except (OSError, ValueError) as e:
                bad(k, e)
        for src, dst in reversed(folders):       # only now: a folder that lets nobody write in it would have stayed empty
            with contextlib.suppress(OSError):
                shutil.copystat(src, dst)
        return done

    @classmethod
    def load(cls, session_id: str, store: Path | None = None) -> "Rewind":
        st = Path(store or DATA / "rewind") / session_id
        try:
            snaps = json.loads((st / "snapshots.json").read_text())
            roots = [r["root"] for r in snaps[0]["roots"]] if snaps else []
        except (ValueError, LookupError, TypeError):
            raise Gone("The notes of that restore point are damaged.") from None
        rw = cls(session_id, roots, store)
        rw.snaps = snaps
        with contextlib.suppress(OSError, ValueError):
            rw.binned = json.loads((st / "binned.json").read_text())
        return rw

    def cleanup(self):
        _away(self.store)


# ---------------- all of them ----------------
def _runs(store: Path) -> list[dict]:
    """Every restore point: {"dir", "t", "snaps", "over", "did"}, the newest task first, and last the copy made when OpenView started.
    over: the task has ended, did: it changed something."""
    out = []
    for f in store.glob("*/snapshots.json"):
        if f.parent.name.startswith("."):            # on its way out (_away)
            continue
        try:
            snaps = json.loads(f.read_text())
            t = float(snaps[0]["t"])
        except (OSError, ValueError, LookupError, TypeError):
            snaps, t = [], -_age(f)
        try:
            size = (f.parent / "end.json").stat().st_size
        except OSError:
            size = 0
        out.append({"dir": f.parent, "t": t, "snaps": snaps, "over": size > 0, "did": size > 4})
    return sorted(out, key=lambda r: (r["dir"].name.startswith(FIRST), -r["t"]))


def _age(p: Path) -> float:
    """For sorting, the newest first."""
    try:
        return -p.stat().st_mtime
    except OSError:                  # cleaned away meanwhile
        return 0.0


def _delete(d: Path):
    """A folder of ours with everything in it, also where nobody may write: what lay in an archive folder stayed for good
    (22 December 2026), long after the user had deleted it."""
    def again(do, path, _):
        for p in (os.path.dirname(path), path):
            if not os.path.islink(p):            # never through a link: it leads to the user's own files
                with contextlib.suppress(OSError):
                    if os.path.isdir(p) or osp.WINDOWS:
                        os.chmod(p, 0o700)
        with contextlib.suppress(OSError):
            shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) and not os.path.islink(path) else os.unlink(path)
    shutil.rmtree(d, onexc=again)
    if osp.MAC and os.path.lexists(d):       # Desktop, Documents and Downloads carry the rule "everyone deny delete", and so do their copies; or a file is locked
        for tool in (["chmod", "-RN"], ["chflags", "-R", "nouchg"]):          # neither follows links
            subprocess.run([*tool, str(d)], capture_output=True)
        shutil.rmtree(d, onexc=again)


def _away(run: Path):
    """Delete a restore point. It gets another name first: half of a copy must never look like a whole one."""
    gone = run if run.name.startswith(".") else run.with_name(f".{run.name}-{os.getpid()}")
    if gone != run:
        try:
            os.rename(run, gone)
        except OSError:
            return
    _delete(gone)


def first_copy(roots: list[str], store: Path | None = None) -> bool:
    """The first real copy takes a while (ext4, Windows): made when OpenView starts, and not when the first task waits for it."""
    rw = Rewind(time.strftime(FIRST + "%Y%m%d-%H%M%S"), roots, store)
    rw.store.parent.mkdir(parents=True, exist_ok=True)
    rw.roots = [r for r in rw.roots if r.is_dir() and not rw.store.resolve().is_relative_to(r) and not _shares(r, rw.store.parent) and rw._earlier(r)[0] is None]
    if rw.roots:
        rw.snapshot("when OpenView started", ahead=True)
    return bool(rw.roots)


def prune(store: Path | None = None, keep: int = 20, days: float = 7, room: int = 5_000_000_000) -> int:
    """Delete snapshots older than `days`, but always keep the newest `keep`. Copies that take space of their own
    (no btrfs or XFS) may use `room` bytes together: beyond that the oldest go first. Never the one of a task that is still running, and
    never the last one that is over: "undo that" means it. (Which one is the newest was read from the date of its notes until
    22 December 2026, and those of the first copy were written last: the task that had just ended lost its restore point.) Returns how many went."""
    store = Path(store or DATA / "rewind")
    runs, now = _runs(store), time.time()
    held = {r["dir"] for r in runs if not r["over"] and now - r["t"] < 86400 and not r["dir"].name.startswith(FIRST)}
    for what in ("over", "did"):
        held.update(r["dir"] for r in [r for r in runs if r[what]][:1])
    old = [r["dir"] for r in runs[keep:] if now - r["t"] > days * 86400 and r["dir"] not in held]
    used, seen = 0, set()
    for i, run in enumerate(runs):
        for r in (r for s in run["snaps"] for r in s.get("roots", ()) if "path" in r):
            if not r["method"].startswith("copy"):
                used += r.get("bytes", 0)
                continue
            for st in _stats(Path(r["path"])).values():       # one file can stand in many copies: it counts once
                if stat.S_ISREG(st.st_mode) and (st.st_dev, st.st_ino) not in seen:
                    seen.add((st.st_dev, st.st_ino))
                    used += st.st_size
        if i and used > room and run["dir"] not in held and run["dir"] not in old:
            old.append(run["dir"])
    for d in old:
        _away(d)
    with contextlib.suppress(OSError):
        for d in store.iterdir():        # what was not deleted to the end, or never finished
            if d.is_dir() and (d.name.startswith(".") or not (d / "snapshots.json").exists() and now + _age(d) > 86400):
                _away(d)
    return len(old)
