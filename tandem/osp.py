"""Paths as the rest of OpenView reads them: with "/" between the parts, and with ~ for the home folder.

On Linux `os` here is the normal module. On Windows it is the same module with every path that comes out of
it written C:/Users/me/a.txt, so that one set of rules (is this inside the allowed folders?) serves both."""
from __future__ import annotations

import os as _os
import re
import sys

WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"


def slashes(p):
    return p.replace("\\", "/") if isinstance(p, str) else p


def shown(name: str) -> str:
    """A file name as it can be shown and written down. An old zip can hold names that are not UTF-8, and a name can hold signs that
    steer a terminal or turn the reading direction."""
    return re.sub("[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", "\ufffd", name)


class _Path:
    def __getattr__(self, name):
        f = getattr(_os.path, name)
        return f if not callable(f) or name in ("exists", "lexists", "isfile", "isdir", "islink", "getmtime", "getsize") else \
            lambda *a, **k: (lambda r: tuple(map(slashes, r)) if isinstance(r, tuple) else slashes(r))(f(*a, **k))


class _OS:
    """The `os` module with "/" paths."""
    path = _Path()
    sep = "/"

    def __getattr__(self, name):
        return getattr(_os, name)

    @staticmethod
    def walk(top, *a, **k):
        for d, dirs, files in _os.walk(top, *a, **k):
            yield slashes(d), dirs, files   # the same lists: the caller may shorten them


os = _OS() if WINDOWS else _os

# How a full path starts in text: ~, /home/me, and on Windows C:\Users\me, \\server\share and %USERPROFILE%
PATH_START = re.compile(r"^(?:~|/|[A-Za-z]:[\\/]|\\\\|%\w+%)" if WINDOWS else r"^[~/]")


def is_path(text: str) -> bool:
    return bool(PATH_START.match((text or "").strip()))


# "Documents" need not be ~/Documents: OneDrive moves it, and the user can. Folder name -> where it really is.
PLACES: dict[str, str] = {}


def known_folders() -> dict[str, str]:
    """Where Windows keeps the user's own folders, for those that are not simply inside the home folder."""
    if not WINDOWS:
        return {}
    import ctypes
    import uuid
    out = {}
    for name, guid in (("Documents", "FDD39AD0-238F-46AF-ADB4-6C85480369C7"), ("Downloads", "374DE290-123F-4565-9164-39C4925E467B"),
                       ("Desktop", "B4BFCC3A-DB2C-424C-B029-7FE99A87C641"), ("Pictures", "33E28130-4E1E-4676-835A-98395C3BC3BB"),
                       ("Music", "4BD8D571-6D19-48D3-BE97-422220080E43"), ("Videos", "18989B1D-99B5-455B-841C-AB7C74E4DDFC")):
        buf = ctypes.c_wchar_p()
        key = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le)
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(key), 0, None, ctypes.byref(buf)) == 0 and buf.value:
            real = slashes(buf.value)
            if real.lower() != f"{slashes(_os.path.expanduser('~'))}/{name}".lower():
                out[name] = real
        ctypes.windll.ole32.CoTaskMemFree(buf)
    return out


def user_dirs(home: str) -> list[str]:
    """The user's own folders under Linux, as the desktop calls them: "Téléchargements", "Dokumente". Not the home folder itself, which stands there for a folder that was switched off."""
    if WINDOWS or MAC:           # a Mac shows them in the user's language, but on the disk they have their English names
        return []
    out = []
    for conf in dict.fromkeys((_os.path.join(_os.environ.get("XDG_CONFIG_HOME") or _os.path.join(home, ".config"), "user-dirs.dirs"), _os.path.join(home, ".config", "user-dirs.dirs"))):
        try:
            with open(conf, encoding="utf-8", errors="surrogateescape") as f:
                text = f.read(20_000)
        except OSError:
            continue
        for m in re.finditer(r'^\s*XDG_\w+_DIR\s*=\s*"([^"\n]+)"', text, re.M):
            p = _os.path.normpath(m.group(1).replace("${HOME}", home).replace("$HOME", home))
            if _os.path.isabs(p) and p != _os.path.normpath(home) and p != "/" and p not in out:
                out.append(p)
    return out


def expand(p: str, home: str) -> str:
    """The full path that a text like ~/Documents/a.txt, a.txt or C:\\Users\\me\\a.txt means."""
    p = str(p or "").strip().strip("'\"")
    if WINDOWS:
        p = slashes(re.sub(r"%(\w+)%", lambda m: _os.environ.get(m.group(1), m.group(0)), p))
    home = slashes(home).rstrip("/") if WINDOWS else home.rstrip("/")
    if p.startswith("~"):
        p = p[1:].lstrip("/")
        first, _, rest = p.partition("/")
        place = next((real for name, real in PLACES.items() if name.lower() == first.lower()), None)
        return place + ("/" + rest if rest else "") if place else home + ("/" + p if p else "")
    return p if _os.path.isabs(p) or p.startswith("/") else home + "/" + p


def short(p: str, home: str) -> str:
    """The way the model and the user see a path: ~/Documents/a.txt."""
    if WINDOWS:
        p, home = slashes(p), slashes(home)
    for base, name in [(real, "~/" + n) for n, real in PLACES.items()] + [(home.rstrip("/"), "~")]:
        if same(p, base) or inside(p, base):
            return name + p[len(base):]
    return p


def _fold(p: str) -> str:
    return slashes(p).lower() if WINDOWS else p.lower() if MAC else p


def same(a: str, b: str) -> bool:
    return _fold(a) == _fold(b)


def inside(p: str, folder: str) -> bool:
    """Is p below this folder? Both must be full paths; Windows and the Mac do not tell capitals from small letters."""
    return _fold(p).startswith(_fold(folder).rstrip("/") + "/")


def data_dir() -> "_os.PathLike":
    """Where OpenView keeps its logs, undo copies and browser profile."""
    from pathlib import Path
    if _os.environ.get("TANDEM_DATA"):
        return Path(_os.environ["TANDEM_DATA"])
    if WINDOWS:
        return Path(_os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "Tandem"
    if MAC and not _os.environ.get("XDG_DATA_HOME"):
        return Path.home() / "Library/Application Support/OpenView"
    return Path(_os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "tandem"


def config_dir():
    from pathlib import Path
    if WINDOWS:
        return Path(_os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "Tandem"
    if MAC and not _os.environ.get("XDG_CONFIG_HOME"):
        return Path.home() / "Library/Application Support/OpenView/config"
    return Path(_os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "tandem"


if WINDOWS:
    PLACES.update(known_folders())
