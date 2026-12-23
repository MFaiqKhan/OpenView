"""Lock, unlock and keep awake, for the phone link.

Unlock is off until the user sets a PIN on the computer (`openview phone --unlock-pin`). The phone must be paired
(its key) AND know the PIN. Five wrong PINs switch unlock off until a new PIN is set on the computer. The PIN is
kept only as a salted PBKDF2 hash in a file only the user can read.

Linux: logind's unlock (`loginctl unlock-session`), which KDE's and GNOME's lock screens obey. It works only while
the user is logged in (a locked screen), never after a log-out or a restart: OpenView is not running then.
Windows: there is no way for a program to unlock Windows (only the sign-in screen can), so the phone gets "Keep
awake" instead: the PC does not lock by itself while the phone asks it to stay awake. Locking works on both.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import threading

from . import mac
from .osp import config_dir

FILE = config_dir() / "phone-unlock.json"
WRONG_LIMIT = 5
ITERATIONS = 300_000
WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"


# ---------------- the PIN ----------------
def _read() -> dict:
    try:
        return json.loads(FILE.read_text())
    except (OSError, ValueError):
        return {}


def _write(d: dict):
    from .phone import _private
    _private(FILE, json.dumps(d).encode())


def _hash(pin: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, ITERATIONS).hex()


def valid_pin(pin: str) -> str:
    """'' if the PIN can be used, otherwise why not."""
    if not pin.isdigit() or not 6 <= len(pin) <= 12:
        return "the PIN must be 6 to 12 digits"
    if len(set(pin)) == 1 or pin in "01234567890123" or pin in "98765432109876":
        return "that PIN is too easy to guess"
    return ""


def set_pin(pin: str):
    why = valid_pin(pin)
    if why:
        raise ValueError(why)
    salt = secrets.token_bytes(16)
    _write({"salt": salt.hex(), "hash": _hash(pin, salt), "wrong": 0})


def clear_pin(reason: str = ""):
    _write({"off": reason} if reason else {})


def enabled() -> bool:
    d = _read()
    return bool(d.get("hash")) and not WINDOWS and not MAC


def off_reason() -> str:
    return _read().get("off", "")


_check = threading.Lock()


def check_pin(pin: str) -> tuple[bool, str]:
    """(right, message). Counts wrong PINs; the fifth switches unlock off."""
    with _check:
        d = _read()
        if not d.get("hash"):
            return False, off_reason() or "Unlock from the phone is off. Set a PIN on the computer: openview phone --unlock-pin"
        right = hmac.compare_digest(_hash(str(pin), bytes.fromhex(d["salt"])), d["hash"])
        if right:
            if d.get("wrong"):
                d["wrong"] = 0
                _write(d)
            return True, ""
        d["wrong"] = int(d.get("wrong", 0)) + 1
        if d["wrong"] >= WRONG_LIMIT:
            clear_pin(f"Unlock was switched off after {WRONG_LIMIT} wrong PINs. Set a new PIN on the computer: "
                      "openview phone --unlock-pin")
            return False, off_reason()
        _write(d)
        left = WRONG_LIMIT - d["wrong"]
        return False, f"Wrong PIN. {left} {'try' if left == 1 else 'tries'} left before unlock switches off."


# ---------------- the screen ----------------
def _session_id() -> str:
    """The user's graphical session (OpenView may run in a systemd scope outside it)."""
    sid = os.environ.get("XDG_SESSION_ID", "")
    if sid:
        return sid
    try:
        return subprocess.run(["loginctl", "show-user", str(os.getuid()), "-p", "Display", "--value"],
                              capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def locked() -> bool | None:
    """True / False, or None when it cannot be told."""
    if WINDOWS:
        import ctypes
        u = ctypes.windll.user32
        desk = u.OpenInputDesktop(0, False, 0x0100)        # DESKTOP_SWITCHDESKTOP; fails on the lock screen
        if not desk:
            return True
        try:
            return not u.SwitchDesktop(desk)
        finally:
            u.CloseDesktop(desk)
    if MAC:
        return mac.locked()
    try:
        out = subprocess.run(["gdbus", "call", "--session", "-d", "org.freedesktop.ScreenSaver", "-o", "/ScreenSaver",
                              "-m", "org.freedesktop.ScreenSaver.GetActive"], capture_output=True, text=True, timeout=5)
        if out.returncode == 0:
            return "true" in out.stdout
    except (OSError, subprocess.SubprocessError):
        pass
    sid = _session_id()
    if not sid:
        return None
    try:
        hint = subprocess.run(["loginctl", "show-session", sid, "-p", "LockedHint", "--value"],
                              capture_output=True, text=True, timeout=5).stdout.strip()
        return {"yes": True, "no": False}.get(hint)
    except (OSError, subprocess.SubprocessError):
        return None


def lock() -> tuple[bool, str]:
    if WINDOWS:
        import ctypes
        return (bool(ctypes.windll.user32.LockWorkStation()), "")
    if MAC:
        return mac.lock()
    sid = _session_id()
    r = subprocess.run(["loginctl", "lock-session", *([sid] if sid else [])], capture_output=True, text=True, timeout=10)
    return r.returncode == 0, r.stderr.strip()


def unlock() -> tuple[bool, str]:
    if WINDOWS:
        return False, "Windows does not let any program unlock it. Use Keep awake so it does not lock while you are away."
    if MAC:
        return False, "macOS does not let any program unlock it. Use Keep awake so it does not lock while you are away."
    sid = _session_id()
    if not sid:
        return False, "Could not find your login session."
    r = subprocess.run(["loginctl", "unlock-session", sid], capture_output=True, text=True, timeout=10)
    if r.returncode != 0:
        return False, r.stderr.strip() or "The system refused to unlock."
    return True, ""
