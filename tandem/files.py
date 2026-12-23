"""File actions done through the operating system, not by clicking in a file manager: the same on
Linux, Windows and macOS. Nothing here overwrites: a taken name is an error. Deleting means the trash."""
from __future__ import annotations

import errno
import os
import shutil
import sys
import time
import mimetypes
import re
from pathlib import Path
from urllib.parse import quote

KNOWN = frozenset(("md geojson yaml yml toml jsonl ndjson log ini conf cfg env bak old orig tmp lock kdbx heic heif webp avif opus flac mkv webm m4a py ipynb ts tsx jsx "
                   "rs go rb php lua kt swift vue svelte java c h cc cpp hpp cs sql sh fish bat ps1 tex bib rst org adoc srt vtt ass epub mobi parquet db sqlite "
                   "odt ods odp docx xlsx pptx doc xls ppt csv tsv json xml svg psd xcf kra blend stl obj glb gltf iso img deb rpm appimage apk exe msi dmg "
                   "zip tar gz bz2 xz zst 7z rar txt pdf html htm css js mjs png jpg jpeg gif bmp tif tiff ico mp3 mp4 mov avi wav ogg eml ics vcf desktop service").split())


def ending(name: str) -> str:
    """The ending of a file name that says what kind of file it is (".pdf", ".tar.gz"), or "". What follows a dot in
    "Report v2.1" or "notes 12.10.2026" is part of the name."""
    m = re.search(r"\.tar\.\w{1,4}$", name, re.I)
    if m and m.start():
        return m.group()
    ext = os.path.splitext(name)[1]
    if re.search(r"[a-z]", ext, re.I) and (ext[1:].lower() in KNOWN or mimetypes.guess_type("x" + ext.lower())[0]):
        return ext
    return ""


def _remove(path: str):
    """A file or a folder of which a whole copy exists elsewhere, also where nobody may write in it (what comes from a disc or an archive)."""
    def again(do, p, _):
        for d in (os.path.dirname(p), p):
            if not os.path.islink(d) and os.path.isdir(d):
                os.chmod(d, 0o700)
        shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.unlink(p)
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path, onexc=again)
    else:
        os.unlink(path)


def relocate(src, dst):
    """Move it, whole or not at all. Within a drive it only gets another name. To another drive it is copied under a hidden name, which
    becomes the right one when everything is there: 23 December 2026, a full USB stick kept the first half of a backup under the name
    of the good one. Never onto something else."""
    src, dst = os.fspath(src), os.fspath(dst)
    if os.path.lexists(dst):
        raise FileExistsError(errno.EEXIST, "already exists", dst)
    folder = os.path.isdir(src) and not os.path.islink(src)
    if folder and os.path.join(os.path.realpath(dst), "").startswith(os.path.join(os.path.realpath(src), "")):
        raise OSError(errno.EINVAL, "a folder cannot be moved into itself", dst)
    mode = None
    if folder and sys.platform != "win32" and not os.access(src, os.W_OK | os.X_OK):      # the system moves no folder that nobody may write in
        mode = os.stat(src).st_mode & 0o7777
        os.chmod(src, mode | 0o700)
    here = src
    try:
        try:
            os.rename(src, dst)
            here = dst
            return
        except OSError as e:
            if e.errno != errno.EXDEV and sys.platform != "win32" or isinstance(e, PermissionError):
                raise
        if not os.access(os.path.dirname(os.path.abspath(src)), os.W_OK):
            raise PermissionError(errno.EACCES, "it cannot be taken away from where it is", src)
        part = os.path.join(os.path.dirname(dst), f".openview-{os.getpid()}-{time.monotonic_ns() % 10 ** 9}.part")
        try:
            shutil.copytree(src, part, symlinks=True) if folder else shutil.copy2(src, part, follow_symlinks=False)
            os.rename(part, dst)
        except BaseException as e:
            if os.path.lexists(part):
                _remove(part)
            if isinstance(e, shutil.Error):         # a list of every file; the first reason is enough
                raise OSError(_first_errno(e), _first_reason(e), src) from None
            raise
        here = dst
        _remove(src)
    finally:
        if mode is not None and os.path.isdir(here):
            os.chmod(here, mode)


def _first_reason(e: shutil.Error) -> str:
    try:
        return re.sub(r"^\[Errno \d+\] |: '.*$", "", str(e.args[0][0][2]))
    except (LookupError, TypeError):
        return "it could not be copied"


def _first_errno(e: shutil.Error) -> int:
    m = re.search(r"\[Errno (\d+)\]", str(e))
    return int(m.group(1)) if m else errno.EIO


def move(src: str, dst: str):
    """dst is the full new path."""
    relocate(src, dst)


def copy(src: str, dst: str):
    if os.path.lexists(dst):
        raise FileExistsError(17, "already exists", dst)
    folder = os.path.isdir(src) and not os.path.islink(src)
    if folder and os.path.join(os.path.realpath(dst), "").startswith(os.path.join(os.path.realpath(src), "")):
        raise OSError(22, "a folder cannot be copied into itself", dst)
    try:
        if folder:
            shutil.copytree(src, dst, symlinks=True)
        else:
            shutil.copy2(src, dst, follow_symlinks=False)
    except BaseException:       # half a copy (a full disk) would look like a finished one; nothing stood there before
        if os.path.lexists(dst):
            _remove(dst)
        raise


def make_folder(path: str):
    os.makedirs(path, exist_ok=True)


def write_new(path: str, text: str, replace: bool = False):
    with open(path, "w" if replace else "x", encoding="utf-8", newline="") as f:
        f.write(text)


class NotText(Exception):
    """This file is not changed as text; the words say why."""


def load_text(path: str, most: int = 2_000_000) -> tuple[str, str, str]:
    """(text, encoding, line end) of a plain text file. What save_text needs to write it back the way it was."""
    size = os.path.getsize(path)
    if size > most:
        raise NotText(f"it is too large for that ({size / 1e6:.0f} MB)")
    with open(path, "rb") as f:
        raw = f.read()
    if b"\0" in raw:
        raise NotText("it is not a plain text file")
    for enc in ("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise NotText("its letters are in an encoding that is not known here")
    if "\r\n" in text and "\n" not in text.replace("\r\n", ""):
        return text.replace("\r\n", "\n"), enc, "\r\n"
    return text, enc, "\n"


def save_text(path: str, text: str, enc: str = "utf-8", end: str = "\n"):
    """All or nothing: with a full disk or a crash in the middle the old file is still there, whole."""
    real = os.path.realpath(path)            # a link stays a link
    if not os.access(real, os.W_OK):         # another file could take its place all the same: that is not for us to do
        raise PermissionError(errno.EACCES, "the file is read-only", path)
    data = (text.replace("\n", end) if end != "\n" else text).encode(enc)
    new = f"{real}.{os.getpid()}.part"
    try:
        with open(new, "xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            shutil.copystat(real, new)       # who may read and run it
            os.utime(new)
        except OSError:
            pass                             # a drive that knows no such rights
        os.replace(new, real)
    except OSError as e:
        if os.path.exists(new):
            os.unlink(new)
        if e.errno not in (errno.EACCES, errno.EPERM, errno.ENAMETOOLONG, errno.EROFS):       # a full disk: the old file stays
            raise
        with open(real, "r+b") as f:         # a folder that allows no new file, or a program that holds this one open: then in its place
            f.write(data)
            f.truncate()


def trash_dir() -> Path:
    """Where the desktop keeps deleted files (Linux and macOS; Windows has no folder to name)."""
    if sys.platform == "darwin":
        return Path.home() / ".Trash"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "Trash"


def trash(path: str) -> str | None:
    """Move to the desktop's trash, from where the user can put it back. Returns where it lies now (Windows does not tell)."""
    if sys.platform == "win32":
        return _trash_windows(path)
    if sys.platform == "darwin":
        return _trash_mac(path)
    return _trash_xdg(path)


def _trash_xdg(path: str):
    top = trash_dir()
    files, info = top / "files", top / "info"
    files.mkdir(parents=True, exist_ok=True, mode=0o700)
    info.mkdir(parents=True, exist_ok=True, mode=0o700)
    name, n = os.path.basename(path.rstrip("/")), 1
    stem, ext = os.path.splitext(name)
    while True:  # the info file is made first and alone decides whose name it is (trash specification 1.0)
        try:
            fd = os.open(info / (name + ".trashinfo"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            break
        except FileExistsError:
            n += 1
            name = f"{stem} ({n}){ext}"
    with os.fdopen(fd, "w") as f:
        f.write(f"[Trash Info]\nPath={quote(os.fsencode(os.path.abspath(path)))}\nDeletionDate={time.strftime('%Y-%m-%dT%H:%M:%S')}\n")
    try:
        relocate(path, files / name)
    except OSError:
        os.unlink(info / (name + ".trashinfo"))
        raise
    return str(files / name)


def untrash(spot: str, path: str):
    """Back from the trash to where it was. Only for what trash() has just put there."""
    if os.path.lexists(path):
        raise FileExistsError(17, "there is a new file with this name", path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    relocate(spot, path)
    note = Path(spot).parent.parent / "info" / (os.path.basename(spot) + ".trashinfo")
    if note.is_file():
        note.unlink()


def _trash_mac(path: str):
    """The system does it, so the file can be put back from the Dock too, and a file on another disk goes to that disk's own trash."""
    import AppKit as AK
    ok, now, err = AK.NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(AK.NSURL.fileURLWithPath_(os.path.abspath(path)), None, None)
    if not ok:
        raise OSError(1, str(err.localizedDescription() if err is not None else "not moved to the trash"), path)
    return str(now.path()) if now is not None else None


def _trash_windows(path: str):
    """The recycle bin. Windows deletes for good, without a word, where there is none: such drives are refused."""
    import ctypes
    from ctypes import wintypes
    full = os.path.abspath(path)
    if full.startswith("\\\\") or ctypes.windll.kernel32.GetDriveTypeW(os.path.splitdrive(full)[0] + "\\") != 3:   # 3 = a fixed disk
        raise OSError(1, "this drive has no recycle bin, so it would be gone for good", path)

    class SHQUERYRBINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]
    top, info = os.path.splitdrive(full)[0] + "\\", SHQUERYRBINFO(ctypes.sizeof(SHQUERYRBINFO))
    if ctypes.windll.shell32.SHQueryRecycleBinW(top, ctypes.byref(info)) != 0 and not os.path.isdir(top + "$Recycle.Bin"):
        raise OSError(1, "this drive has no recycle bin, so it would be gone for good", path)

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                    ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", wintypes.LPCWSTR)]
    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI, FOF_WANTNUKEWARNING = 3, 0x4, 0x10, 0x40, 0x400, 0x4000
    op = SHFILEOPSTRUCTW(None, FO_DELETE, full + "\0\0", None,
                         FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI | FOF_WANTNUKEWARNING, False, None, None)
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if code or op.fAnyOperationsAborted or os.path.lexists(full):
        raise OSError(code, "the recycle bin did not take it", path)
