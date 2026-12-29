"""Every program installed on this computer, found by the name people use for it: "Calc", "VLC", "Files", "Settings"."""
from __future__ import annotations

import configparser
import re
import shlex
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import osp
from .osp import os

KINDS = {  # what a program is called when nobody says its own name -> its category in the menu
    "spreadsheet": "Spreadsheet", "word processor": "WordProcessor", "presentation": "Presentation", "calculator": "Calculator",
    "terminal": "TerminalEmulator", "console": "TerminalEmulator", "email": "Email", "mail": "Email", "email client": "Email", "mail client": "Email",
    "video player": "Player", "media player": "Player", "music player": "Player", "image editor": "RasterGraphics", "calendar": "Calendar",
    "code editor": "IDE", "ide": "IDE"}
# how people say it -> what the menu calls it
NICKNAMES = {"vs code": "visual studio code", "vscode": "visual studio code", "obs": "obs studio", "calc": "libreoffice calc", "writer": "libreoffice writer",
             "impress": "libreoffice impress", "gimp": "gnu image manipulation program", "task manager": "system monitor", "teams": "microsoft teams"}
# programs that only start others: "python" is not the name of every program written in it
STARTERS = {"env", "flatpak", "sh", "bash", "python", "python3", "java", "wine", "electron", "snap", "gtk-launch", "kstart"}
FILLER = re.compile(r"\b(the|my|app|application|program|window)\b|\.(desktop|exe|lnk)$", re.I)


@dataclass
class App:
    name: str
    argv: list[str]              # on Windows: the Start menu entry
    names: set[str] = field(default_factory=set)
    kinds: set[str] = field(default_factory=set)
    window: str = ""             # part of its window class
    terminal: bool = False       # it is a terminal: a file given to it would be run
    links: bool = False          # it takes web addresses


_found: tuple[float, list[App]] = (0.0, [])
_read: dict[str, tuple] = {}     # menu file -> (its time and size, what it says)
_looking = threading.Lock()


def _tidy(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w+#.]+", " ", FILLER.sub(" ", s.lower()))).strip()


def _folders() -> list[Path]:
    home = Path(os.path.expanduser("~"))
    data = [os.environ.get("XDG_DATA_HOME") or home / ".local/share", *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"),
            home / ".local/share/flatpak/exports/share", "/var/lib/flatpak/exports/share", "/var/lib/snapd/desktop"]
    return list(dict.fromkeys(Path(d) / "applications" for d in data if str(d)))


def read_entry(path: Path, base: Path) -> App | None:
    """One menu entry (a .desktop file); None if it is not meant for the menu or not installed."""
    c = configparser.RawConfigParser(strict=False, interpolation=None, delimiters=("=",), comment_prefixes=("#",))
    c.optionxform = str
    try:
        c.read_string(path.read_text("utf-8", "replace"))
        e = dict(c["Desktop Entry"])
        argv = [w for w in shlex.split(e.get("Exec", "")) if not re.fullmatch(r"%[a-zA-Z]|@@\w*", w)]
    except (OSError, ValueError, KeyError, configparser.Error):
        return None
    if e.get("Type") != "Application" or "true" in (e.get("NoDisplay", "").lower(), e.get("Hidden", "").lower(), e.get("Terminal", "").lower()) or not argv:
        return None
    if not shutil.which(e.get("TryExec") or argv[0]) or not shutil.which(argv[0]):
        return None
    kinds = {k for k in e.get("Categories", "").split(";") if k}
    ident = ".".join(path.relative_to(base).with_suffix("").parts)
    name, short = e.get("Name") or ident, (ident.rsplit(".", 1)[-1], os.path.basename(argv[0]))
    said = [x for x in short if x.lower() not in STARTERS and (len(x) > 3 or _tidy(x) in _tidy(name))]      # not "gui" of org.example.gui
    names = {_tidy(x) for x in (name, e.get("GenericName", ""), ident, *said)}
    return App(name, argv, names - {""}, kinds, (e.get("StartupWMClass") or "").lower(),
               "TerminalEmulator" in kinds, "x-scheme-handler/http" in e.get("MimeType", ""))


def _linux() -> list[App]:
    seen, out = set(), []
    for base in _folders():
        for f in sorted(base.rglob("*.desktop")) if base.is_dir() else ():
            ident = str(f.relative_to(base))
            if ident in seen:           # the user's own entry goes before the system's
                continue
            seen.add(ident)
            try:
                at = (os.stat(f).st_mtime_ns, os.stat(f).st_size)
            except OSError:
                continue
            if _read.get(str(f), (None,))[0] != at:
                _read[str(f)] = (at, read_entry(f, base))
            if (app := _read[str(f)][1]) is not None:
                out.append(app)
    return out


def _windows() -> list[App]:
    out = {}
    for base in ("ProgramData", "APPDATA"):
        top = Path(os.environ.get(base) or "C:/ProgramData") / "Microsoft/Windows/Start Menu/Programs"
        for f in top.rglob("*.lnk") if top.is_dir() else ():
            if not re.search(r"\b(uninstall|readme|help|website|license)\b", f.stem, re.I):
                out.setdefault(_tidy(f.stem), App(f.stem, [str(f)], {_tidy(f.stem)}, terminal=bool(re.search(r"prompt|powershell|terminal", f.stem, re.I))))
    try:    # programs from the Store have no file in the menu folders
        said = subprocess.run(["powershell.exe", "-NoProfile", "-Command", "Get-StartApps | ForEach-Object { $_.Name + \"`t\" + $_.AppID }"],
                              capture_output=True, text=True, timeout=15, creationflags=0x08000000).stdout
    except (OSError, subprocess.SubprocessError):
        said = ""
    for line in said.splitlines():
        name, _, ident = line.partition("\t")
        if name.strip() and "!" in ident:
            out.setdefault(_tidy(name), App(name.strip(), ["shell:AppsFolder\\" + ident.strip()], {_tidy(name)},
                                            terminal=bool(re.search(r"prompt|powershell|terminal", name, re.I))))
    return list(out.values())


def _mac() -> list[App]:
    from . import mac
    return [App(p["name"], [p["path"]], {n for x in (p["name"], p["other"], p["id"].rsplit(".", 1)[-1]) if (n := _tidy(x))}, p["kinds"], p["name"].lower(), p["terminal"], p["links"]) for p in mac.programs()]


def shown_name(window: dict) -> str:
    """A window's program as people call it: "org.mozilla.firefox" -> "Firefox", "google-chrome" -> "Google Chrome"."""
    name = re.sub(r"\.exe$", "", str(window.get("app") or window.get("cls") or ""), flags=re.I)
    name = name.rsplit(".", 1)[-1].replace("-", " ").replace("_", " ").strip()
    return " ".join(w[:1].upper() + w[1:] for w in name.split()) or "this window"


def installed(fresh: bool = False) -> list[App]:
    """Nobody waits for the list twice: after the first time, an old one is good enough while a new one is made."""
    global _found
    if fresh or not _found[1]:
        with _looking:
            _found = (time.time(), _windows() if osp.WINDOWS else _mac() if osp.MAC else _linux())
    elif time.time() - _found[0] > 60 and not _looking.locked():
        old = _found[1]
        _found = (time.time(), old)
        threading.Thread(target=installed, args=(True,), daemon=True, name="programs").start()
        return old
    return _found[1]


def _usual(kind: str, hit: list[App]) -> App | None:
    """The one of these programs that the user's desktop opens for this kind of thing, if it says so (only for terminals)."""
    if kind != "TerminalEmulator" or osp.WINDOWS:
        return None
    if osp.MAC:
        return next((a for a in hit if a.name == "Terminal"), None)
    try:
        said = re.search(r"^TerminalApplication=(\S+)", (Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kdeglobals").read_text("utf-8", "replace"), re.M)
    except OSError:
        said = None
    want = os.path.basename(said.group(1) if said else os.environ.get("TERMINAL") or "")
    return next((a for a in hit if want and os.path.basename(a.argv[0]) == want), None)


def exact(name: str, apps: list[App] | None = None) -> App | None:
    """The installed program with this very name, nickname or kind. None when the words only resemble one."""
    apps = installed() if apps is None else apps
    want = _tidy(name)
    kind = KINDS.get(want, "-")
    if usual := _usual(kind, [a for a in apps if kind in a.kinds]):
        return usual
    for w in filter(None, (want, NICKNAMES.get(want))):
        for test in (lambda a: w == _tidy(a.name), lambda a: w in a.names, lambda a: kind in a.kinds):
            hit = [a for a in apps if test(a)]
            if hit:
                return min(hit, key=lambda a: len(a.name))
    return None


def word_processor(apps: list[App] | None = None) -> str:
    """The name of the program for Word documents, or "" if there is none. (Pages on the Mac has files of its own.)"""
    apps = installed() if apps is None else apps
    hit = next((a for n in ("word", "libreoffice writer", "word processor") if (a := exact(n, apps)) is not None and "pages" not in a.names), None)
    return hit.name if hit else ""


def _starts(long: str, short: str) -> bool:
    """long begins with short as whole words: "gimp image" with "gimp", never "microsoft teams" with "micro"."""
    return long == short or long.startswith(short) and not long[len(short)].isalnum()


def find(name: str, apps: list[App] | None = None) -> App | None:
    """The installed program the user means, or None if that is not clear."""
    apps = installed() if apps is None else apps
    want = _tidy(name)
    if not want:
        return None
    if (app := exact(name, apps)) is not None:
        return app
    words = set(want.split())
    hit = [a for a in apps if any(words <= set(re.split(r"[ ._]+", n)) for n in a.names)] or \
          [a for a in apps if len(want) >= 4 and any(_starts(n, want) or (len(n) >= 4 and _starts(want, n)) for n in a.names)]
    return min(hit, key=lambda a: len(a.name)) if hit else None


def similar(name: str, limit: int = 8) -> list[str]:
    from difflib import get_close_matches
    apps = installed()
    by = {n: a.name for a in apps for n in a.names}
    near = [by[n] for n in get_close_matches(_tidy(name), by, limit, 0.5)]
    return list(dict.fromkeys(near)) or sorted(a.name for a in apps)[:40]
