"""What macOS does in its own way, apart from the screen (backends/mac.py): programs, sound, battery, lock, copies that cost no space.

Nearly everything goes through the system's own small tools, so that most of it can be tested without a Mac."""
from __future__ import annotations

import ctypes
import os
import plistlib
import re
import subprocess
import sys
from pathlib import Path

FOLDERS = ("/Applications", "/Applications/Utilities", "/System/Applications", "/System/Applications/Utilities", "/System/Cryptexes/App/System/Applications", "~/Applications",
           "/System/Library/CoreServices")
KINDS = {"public.app-category.video": "Player", "public.app-category.music": "Player", "public.app-category.developer-tools": "IDE", "public.app-category.graphics-design": "RasterGraphics"}
BY_ID = {"com.apple.terminal": "TerminalEmulator", "com.googlecode.iterm2": "TerminalEmulator", "com.apple.mail": "Email", "com.microsoft.outlook": "Email", "org.mozilla.thunderbird": "Email",
         "com.apple.ical": "Calendar", "com.apple.calculator": "Calculator", "com.apple.iwork.numbers": "Spreadsheet", "com.microsoft.excel": "Spreadsheet", "com.apple.iwork.pages": "WordProcessor",
         "com.microsoft.word": "WordProcessor", "com.apple.iwork.keynote": "Presentation", "com.microsoft.powerpoint": "Presentation", "com.apple.music": "Player", "com.apple.tv": "Player",
         "com.apple.quicktimeplayerx": "Player"}
TERMINALS = re.compile(r"terminal|iterm|ghostty|alacritty|kitty|wezterm|warp|hyper", re.I)
# TextEdit starts with an empty page of plain text, and what is typed stays as it was typed. This holds for that start only, not for the user's settings.
TEXTEDIT = ["-NSShowAppCentricOpenPanelInsteadOfUntitledFile", "NO", "-RichText", "0", "-SmartQuotes", "0", "-SmartDashes", "0", "-CorrectSpellingAutomatically", "0", "-TextReplacement", "0"]


def run(*args, seconds: float = 5) -> str | None:
    """What a tool prints, or None if it failed."""
    try:
        p = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=seconds, stdin=subprocess.DEVNULL)
        return p.stdout if p.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


# ---------- programs ----------
def programs(folders=FOLDERS) -> list[dict]:
    """Every program: {"name", "path", "id", "kinds", "links", "terminal"}."""
    out = {}
    for top in folders:
        top = Path(os.path.expanduser(top))
        if not top.is_dir():
            continue
        found = sorted(top.glob("*.app")) if "CoreServices" not in str(top) else [top / "Finder.app"]
        for p in [*found, *(sorted(top.glob("*/*.app")) if top.name == "Applications" and "Cryptexes" not in str(top) else ())]:
            try:
                with open(p / "Contents/Info.plist", "rb") as f:
                    d = plistlib.load(f)
            except (OSError, ValueError, plistlib.InvalidFileException):
                continue
            if d.get("LSBackgroundOnly") in (True, 1, "1"):
                continue
            ident = str(d.get("CFBundleIdentifier") or "")
            schemes = {str(s).lower() for t in d.get("CFBundleURLTypes") or [] if isinstance(t, dict) for s in t.get("CFBundleURLSchemes") or []}
            kinds = {k for k in (BY_ID.get(ident.lower()), KINDS.get(str(d.get("LSApplicationCategoryType") or ""))) if k}
            terminal = "TerminalEmulator" in kinds or bool(TERMINALS.search(p.stem))
            out.setdefault(str(p), {"name": p.stem, "path": str(p), "id": ident, "other": str(d.get("CFBundleDisplayName") or d.get("CFBundleName") or ""),
                                    "kinds": kinds | ({"TerminalEmulator"} if terminal else set()), "links": "https" in schemes, "terminal": terminal})
    return list(out.values())


def program_path(name: str) -> str | None:
    """Where "TextEdit.app" lies."""
    for top in FOLDERS:
        p = Path(os.path.expanduser(top)) / name
        if p.is_dir():
            return str(p)
    return None


def open_with(app: str, things=(), flags=(), own_copy: bool = False) -> list[str]:
    """The command that starts a program as the Dock does. flags count only when it was not running yet; own_copy: a second one beside the user's."""
    return ["open", *(["-n"] if own_copy else []), "-a", app, *things, *(["--args", *flags] if flags else [])]


def default_browser() -> str:
    try:
        import AppKit as AK
        u = AK.NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(AK.NSURL.URLWithString_("https://example.com"))
        return os.path.basename(str(u.path())).removesuffix(".app").lower() if u is not None else ""
    except Exception:  # noqa: BLE001
        return ""


# ---------- processes ----------
def command_line(pid: int) -> str:
    return (run("ps", "-ww", "-o", "command=", "-p", str(int(pid))) or "").strip()


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except OSError:
        return True


def stats(said: str | None = None) -> dict[int, tuple]:
    """pid -> name, parent, process group, terminal, the group that has the terminal's keys (shells.py)."""
    out = {}
    for line in (run("ps", "-axo", "pid=,ppid=,pgid=,tty=,tpgid=,comm=") if said is None else said or "").splitlines():
        p = line.split(None, 5)
        if len(p) == 6 and p[0].isdigit():
            out[int(p[0])] = (os.path.basename(p[5]).lstrip("-"), int(p[1]), int(p[2]), "" if p[3].startswith("?") else p[3], int(p[4]))
    return out


# ---------- sound, battery, lock ----------
def level(run=run) -> tuple[int, bool] | None:
    said = run("osascript", "-e", "get volume settings") or ""
    m = re.search(r"output volume:(\d+)", said)
    return (int(m[1]), "output muted:true" in said) if m else None       # "missing value": a screen or an interface with a knob of its own


def set_level(percent: int, run=run):
    run("osascript", "-e", f"set volume output volume {int(percent)}")


def mute(on: bool, run=run):
    run("osascript", "-e", f"set volume output muted {'true' if on else 'false'}")


def battery(run=run) -> str:
    said = run("pmset", "-g", "batt") or ""
    m = re.search(r"InternalBattery\S*.*?(\d+)%;\s*([\w ]+)", said)
    return f"The battery is at {m[1]} percent{', and it is charging' if m[2].strip() == 'charging' else ''}." if m else "This computer has no battery."


def locked() -> bool | None:
    try:
        import Quartz
        d = Quartz.CGSessionCopyCurrentDictionary()
        return None if d is None else bool(d.get("CGSSessionScreenIsLocked"))
    except Exception:  # noqa: BLE001
        return None


def lock() -> tuple[bool, str]:
    """What "Lock Screen" in the Apple menu does. There is no public way that also works when no password is asked at once."""
    try:
        f = ctypes.CDLL("/System/Library/PrivateFrameworks/login.framework/Versions/Current/login").SACLockScreenImmediate
        return f() == 0, ""
    except (OSError, AttributeError) as e:
        return False, str(e)


# ---------- copies ----------
def clone(src: str, dst: str) -> bool:
    """A copy of one file, or of a whole folder in one go, that shares its data with the original until one of them changes (APFS).
    All or nothing: False leaves nothing behind."""
    if sys.platform != "darwin":
        return False
    lib = ctypes.CDLL(None, use_errno=True)
    return lib.clonefile(os.fsencode(src), os.fsencode(dst), ctypes.c_uint32(1)) == 0        # 1: a link stays a link
