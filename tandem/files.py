"""File actions done through the operating system, not by clicking in a file manager: the same on
Linux, Windows and macOS. Nothing here overwrites: a taken name is an error. Deleting means the trash."""
from __future__ import annotations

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


def move(src: str, dst: str):
    """dst is the full new path."""
    if os.path.lexists(dst):
        raise FileExistsError(17, "already exists", dst)
    shutil.move(src, dst)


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
        shutil.rmtree(dst, ignore_errors=True) if folder else Path(dst).unlink(missing_ok=True)
        raise


def make_folder(path: str):
    os.makedirs(path, exist_ok=True)


def write_new(path: str, text: str, replace: bool = False):
    with open(path, "w" if replace else "x", encoding="utf-8", newline="") as f:
        f.write(text)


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
        f.write(f"[Trash Info]\nPath={quote(os.path.abspath(path))}\nDeletionDate={time.strftime('%Y-%m-%dT%H:%M:%S')}\n")
    try:
        shutil.move(path, files / name)
    except OSError:
        os.unlink(info / (name + ".trashinfo"))
        raise
    return str(files / name)


def untrash(spot: str, path: str):
    """Back from the trash to where it was. Only for what trash() has just put there."""
    if os.path.lexists(path):
        raise FileExistsError(17, "there is a new file with this name", path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    shutil.move(spot, path)
    note = Path(spot).parent.parent / "info" / (os.path.basename(spot) + ".trashinfo")
    if note.is_file():
        note.unlink()


def _trash_mac(path: str):  # not tested: written from Apple's documentation of ~/.Trash
    top = trash_dir()
    name, n = os.path.basename(path.rstrip("/")), 1
    stem, ext = os.path.splitext(name)
    while os.path.lexists(top / name):
        n += 1
        name = f"{stem} {n}{ext}"
    shutil.move(path, top / name)
    return str(top / name)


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
