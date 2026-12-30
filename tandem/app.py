"""OpenView as an ordinary app: an icon in the app menu, a settings window, no command lines.

  openview install-app [--autostart]   puts OpenView in the app menu (and, if asked, starts it at login)
  openview app                         what the icon runs: starts with the saved settings, one copy at a time
  openview settings                    the settings window

Settings live in ~/.config/tandem/settings.json. Keys for cloud models are still saved with `openview key`,
typed in a terminal and never shown.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import shutil
import tempfile
import threading
import time
import subprocess
import sys
from pathlib import Path

APP_ID = "org.tandem.Tandem"
ROOT = Path(__file__).resolve().parent.parent
CONF = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "tandem"
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
SETTINGS = CONF / "settings.json"
LOG = DATA / "tandem" / "app.log"
MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
if MAC or WINDOWS:
    from .osp import config_dir, data_dir
    CONF, SETTINGS, LOG = config_dir(), config_dir() / "settings.json", data_dir() / "app.log"

DEFAULTS = {
    "mode": "drive",              # drive: it does the work; guide: it only points at the next step
    "model": "deepseek",          # a cloud service saved with `openview key`, "local" for the model on this computer, "none": local commands only
    "mouse_speed": "fast",        # how the pointer moves: deliberate, balanced or fast (it jumps there)
    "echo_cancel": "auto",        # talk over OpenView: auto, load (PipeWire's echo cancellation for the session), off
    "grounding": "auto",          # finding things by look: auto, local (never a cloud model just to point), verify
    "service": "",                # which saved cloud service first; "" = the one that answered last
    "api_model": "deepseek-v4.1-flash-1214-free",   # the free model at the main service (its paid ones cost money)
    "browser": "ask",             # ask / mine / separate
    "hide_open_windows": True,    # programs open when OpenView starts stay hidden from the model
    "mic": "",                    # "" = the system default
    "speak": True,                # say answers out loud
    "start_at_login": False,
    "trust_my_words": False,      # old switch: the same as access "normal"
    "access": "",                 # careful / normal / full ("" = from trust_my_words)
    "phone": False,               # control OpenView from a phone on the same Wi-Fi (pair once with a QR code)
    "phone_screen": True,         # the phone may see the screen (windows hidden from the model stay hidden)
    "voice": "af_heart",          # OpenView's voice (Kokoro, on this computer)
    "voice_speed": 1.05,
    "listening": "quick",         # quick, or exact: hears better, but needs 1.5 GB of memory (speech.py)
    "welcomed": False,            # the welcome window was gone through once
    "island_theme": "auto",      # the island's look: light, dark, or auto (like the desktop)
    "memory_vault": "",           # an Obsidian vault (any folder) for long memory; "" = none
}

ICONS = Path(__file__).with_name("icons")
ICON = (ICONS / "openview.svg").read_text(encoding="utf-8")
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256, 512)


def kind_of(name: str | None) -> str:
    """How it listens: "quick" or "exact"; settings from before 22 December 2026 name a Whisper model. It is here, not in speech.py,
    because the island reads the settings, too, and speech.py brings numpy along."""
    return name if name in ("quick", "exact") else "exact" if re.match(r"small|medium|large|turbo|distil", name or "") else "quick"


def load() -> dict:
    try:
        saved = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    return {**DEFAULTS, **{k: v for k, v in (saved.items() if isinstance(saved, dict) else ()) if k in DEFAULTS and _fits(k, v)}}


def _fits(k: str, v) -> bool:
    """A damaged or hand-made file: what makes no sense counts as the default, so a click on the icon always starts OpenView."""
    if isinstance(DEFAULTS[k], bool):
        return isinstance(v, bool)
    if isinstance(DEFAULTS[k], float):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and 0.3 <= v <= 3
    return isinstance(v, str)


def save(s: dict):
    CONF.mkdir(parents=True, exist_ok=True)
    new = SETTINGS.with_suffix(f".{os.getpid()}.new")       # beside it, then in its place: a full disk leaves the old ones as they were
    try:
        new.write_text(json.dumps({k: s.get(k, DEFAULTS[k]) for k in DEFAULTS}, indent=1), encoding="utf-8")
        os.replace(new, SETTINGS)
    finally:
        new.unlink(missing_ok=True)
    set_autostart(bool(s.get("start_at_login")))


def start_args(s: dict) -> list[str]:
    """The `openview start` options these settings mean."""
    args = ["start", "--mode", s["mode"]]
    if s["model"] == "none":
        args += ["--model", "none"]           # "Skip for now" in the welcome window: local commands only
    elif s["model"] and s["model"] != "local":
        args += ["--model", s["model"]]
        if s.get("api_model"):              # only the main key's service uses it
            args += ["--api-model", s["api_model"]]
        if s.get("service"):
            args += ["--service", s["service"]]
    if s["browser"] == "mine":
        args.append("--my-browser")
    elif s["browser"] == "separate":
        args.append("--separate-browser")
    if s["hide_open_windows"]:
        args.append("--hide-open-windows")
    if s["mic"]:
        args += ["--mic", s["mic"]]
    if not s["speak"]:
        args.append("--no-voice")
    access = s.get("access") or ("normal" if s.get("trust_my_words") else "")
    if access:
        args += ["--access", access]
    if s.get("voice", "af_heart") != "af_heart":
        args += ["--voice", s["voice"]]
    if abs(float(s.get("voice_speed", 1.05)) - 1.05) > 1e-6:
        args += ["--voice-speed", str(s["voice_speed"])]
    if kind_of(s.get("listening")) != "quick":
        args += ["--stt", "exact"]
    if s.get("mouse_speed", "fast") in ("deliberate", "balanced"):
        args += ["--mouse-speed", s["mouse_speed"]]
    if s.get("echo_cancel", "auto") in ("load", "off"):
        args += ["--echo-cancel", s["echo_cancel"]]
    if s.get("grounding", "auto") in ("local", "verify"):
        args += ["--grounding", s["grounding"]]
    if s.get("phone"):
        args.append("--phone")
        if not s.get("phone_screen", True):
            args.append("--phone-no-screen")
    return args


# ---------- the app menu ----------
def _exec(sub: str) -> str:
    """The menu's command lines have rules of their own: a path with a space or a special character goes in quotes, a % is written twice."""
    if ROOT == Path("/usr/lib/openview"):
        return f"/usr/bin/openview {sub}"             # from a Linux package: its own Python changes its place with every update
    py = sys.executable.replace("%", "%%")
    if re.search(r"""[^\w./:%@+=,-]""", py):
        py = '"' + re.sub(r'(["`$\\])', r"\\\1", py).replace("\\", "\\\\") + '"'       # once for the command line, once more for the file
    return f"{py} -m tandem.cli {sub}"


def desktop_entry() -> str:
    return ("[Desktop Entry]\nType=Application\nName=OpenView\nGenericName=Voice computer helper\n"
            "Comment=Say \"OpenView, ...\" and it does it on your computer\n"
            f"Exec={_exec('app')}\nPath={ROOT}\nIcon={APP_ID}\nTerminal=false\nCategories=Utility;Accessibility;\n"
            "Keywords=voice;assistant;agent;computer use;\nStartupNotify=false\nActions=settings;\n\n"
            "[Desktop Action settings]\nName=OpenView settings\n"
            f"Exec={_exec('settings')}\n")


def _mac_script(root, python: str) -> str:
    """The small app itself, in AppleScript. It only starts OpenView and stays until that ends: macOS gives permissions to the program that
    was opened, and what that one starts may use them. (A shell script that turned into Python was "Python" to macOS, and got none.)"""
    def text(s):
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    run = f"cd {shlex.quote(str(root))} && exec {shlex.quote(python)} -m tandem.cli app"
    pid = '"${TMPDIR:-/tmp}/openview-app.pid"'
    return "\n".join((
        "on run", f"\tdo shell script {text(f'({run}) >/dev/null 2>"${{TMPDIR:-/tmp}}/openview-start.txt" & echo $! >{pid}')}", "end run",
        "on reopen", f"\tdo shell script {text(f'({run}) >/dev/null 2>&1 &')}", "end reopen",        # it runs already: it shows itself again
        "on idle", "\ttry", f"\t\tdo shell script {text(f'kill -0 $(cat {pid})')}", "\ton error", "\t\tquit", "\tend try", "\treturn 3", "end idle",
        "on quit", "\ttry", f"\t\tdo shell script {text(f'kill -INT $(cat {pid})')}", "\tend try", "\tcontinue quit", "end quit"))


def mac_ask_again():
    """Take back what the user allowed. macOS remembers it for one build of the app: for a new build the switch in System Settings stays on and does
    nothing, and only a new question helps. It needs no password and touches no other program."""
    for what in ("Accessibility", "ScreenCapture"):
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            subprocess.run(["tccutil", "reset", what, "org.tandem.OpenView"], capture_output=True, timeout=20)


def _mac_app(home: Path | None = None) -> Path:
    """~/Applications/OpenView.app: a small program that starts this copy of OpenView. In the packaged OpenView it is the program itself."""
    import plistlib
    if getattr(sys, "frozen", False):
        return next(p for p in Path(sys.executable).parents if p.suffix == ".app")
    top = (home or Path.home()) / "Applications" / "OpenView.app"
    about = {
        "CFBundleName": "OpenView", "CFBundleDisplayName": "OpenView", "CFBundleIdentifier": "org.tandem.OpenView", "CFBundlePackageType": "APPL",
        "CFBundleIconFile": "openview", "CFBundleShortVersionString": "0.3.5", "LSUIElement": True,
        "NSMicrophoneUsageDescription": "OpenView listens for what you ask it to do. The words are worked out on this Mac.",
        "NSAppleEventsUsageDescription": "OpenView works in other programs for you."}
    made = _mac_script(ROOT, sys.executable) + "\n-- " + json.dumps(about, sort_keys=True)
    note, info = top / "Contents/Resources/openview.applescript", top / "Contents/Info.plist"
    plain = lambda s: re.sub(r'"CFBundleShortVersionString": "[^"]*"', "", s)      # noqa: E731
    had_one = top.exists()
    with contextlib.suppress(OSError):
        if plain(note.read_text(encoding="utf-8")) == plain(made):
            return top                                      # macOS ties the permissions to the app as it is: do not touch it without a reason. A new version is none
    top.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        (src := Path(d) / "openview.applescript").write_text(made, encoding="utf-8")
        r = subprocess.run(["osacompile", "-s", "-o", str(top), str(src)], capture_output=True, text=True, timeout=120)
        if r is not None and r.returncode:
            raise OSError(f"the app could not be made: {r.stderr.strip()}")
    (top / "Contents/Resources").mkdir(parents=True, exist_ok=True)
    had = plistlib.loads(info.read_bytes()) if info.exists() else {}
    info.write_bytes(plistlib.dumps({**{k: v for k, v in had.items() if k != "CFBundleIconName"}, **about}))
    note.write_text(made, encoding="utf-8")
    with contextlib.suppress(OSError):
        (top / "Contents/Resources/Scripts/main.scpt").chmod(0o444)       # AppleScript would write into it when it ends, and a changed app loses its permissions
    with tempfile.TemporaryDirectory() as d:                # the picture in the Dock, in the sizes the system asks for
        s = Path(d) / "openview.iconset"
        s.mkdir()
        for n in (16, 32, 128, 256):
            shutil.copyfile(ICONS / f"openview-{n}.png", s / f"icon_{n}x{n}.png")
            shutil.copyfile(ICONS / f"openview-{2 * n}.png", s / f"icon_{n}x{n}@2x.png")
        with contextlib.suppress(OSError):
            subprocess.run(["iconutil", "-c", "icns", str(s), "-o", str(top / "Contents/Resources/openview.icns")], capture_output=True, timeout=60)
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        subprocess.run(["codesign", "--force", "--sign", "-", str(top)], capture_output=True, timeout=60)
    if had_one and home is None:
        mac_ask_again()                                     # what was allowed was for the old one
    return top


def _windows_shortcut(to: Path) -> Path:
    """An entry in the Start menu for a copy that was not put there by the installer."""
    import comtypes.client
    to.parent.mkdir(parents=True, exist_ok=True)
    link = comtypes.client.CreateObject("WScript.Shell", dynamic=True).CreateShortcut(str(to))
    link.TargetPath, link.Arguments = _quiet_python(), "-m tandem.cli app"
    link.WorkingDirectory, link.IconLocation = str(ROOT), f"{ICONS / 'openview.ico'},0"
    link.Description = "Say \"OpenView, ...\" and it does it on your computer"
    link.Save()
    return to


def _quiet_python() -> str:
    """Python without a black window."""
    quiet = Path(sys.executable).with_name("pythonw.exe")
    return str(quiet if quiet.exists() else sys.executable)


def install(autostart: bool | None = None, log=print):
    if WINDOWS:
        to = _windows_shortcut(Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "Microsoft/Windows/Start Menu/Programs/OpenView.lnk")
        if autostart is not None or not SETTINGS.exists():
            save({**load(), "start_at_login": bool(autostart)})
        return log(f"OpenView is in the Start menu ({to}). Settings: {SETTINGS}")
    if MAC:
        top = _mac_app()
        if autostart is not None or not SETTINGS.exists():
            save({**load(), "start_at_login": bool(autostart)})
        return log(f"OpenView is in {top.parent} (press Cmd+Space and type OpenView). Settings: {SETTINGS}")
    apps = DATA / "applications"
    hicolor = DATA / "icons" / "hicolor"
    icons = hicolor / "scalable" / "apps"
    apps.mkdir(parents=True, exist_ok=True)
    icons.mkdir(parents=True, exist_ok=True)
    (icons / f"{APP_ID}.svg").write_text(ICON, encoding="utf-8")
    sym = hicolor / "symbolic" / "apps"
    sym.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ICONS / "openview-symbolic.svg", sym / f"{APP_ID}-symbolic.svg")
    for n in ICON_SIZES:          # some menus and docks pick a drawn size over the scalable one
        d = hicolor / f"{n}x{n}" / "apps"
        d.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ICONS / f"openview-{n}.png", d / f"{APP_ID}.png")
    (apps / f"{APP_ID}.desktop").write_text(desktop_entry(), encoding="utf-8")
    if not SETTINGS.exists():
        save(DEFAULTS)
    if autostart is not None:
        s = load()
        s["start_at_login"] = autostart
        save(s)
    for cmd in (["update-desktop-database", str(apps)], ["gtk-update-icon-cache", "-qtf", str(hicolor)],
                ["kbuildsycoca6"]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    log(f"OpenView is in your app menu (search for \"OpenView\"). Settings: {SETTINGS}")


def set_autostart(on: bool):
    if WINDOWS:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            if on:
                winreg.SetValueEx(k, "OpenView", 0, winreg.REG_SZ, f'"{_quiet_python()}" -m tandem.cli app')
            else:
                with contextlib.suppress(FileNotFoundError):
                    winreg.DeleteValue(k, "OpenView")
        return
    if MAC:
        import plistlib
        f = Path.home() / "Library/LaunchAgents/org.tandem.OpenView.plist"
        if on:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(plistlib.dumps({"Label": "org.tandem.OpenView", "ProgramArguments": ["/usr/bin/open", "-g", str(_mac_app())], "RunAtLoad": True}))
        else:
            f.unlink(missing_ok=True)
        return
    f = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / f"{APP_ID}.desktop"
    if on:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(desktop_entry() + "X-KDE-autostart-after=panel\n", encoding="utf-8")
    elif f.exists():
        f.unlink()


def notify(text: str):
    """A desktop notification, sent off without waiting: where no notification service runs, notify-send hangs."""
    print("openview: " + text, flush=True)
    if WINDOWS:
        with contextlib.suppress(OSError):
            launch("notice", text)
        return
    if MAC:
        with contextlib.suppress(OSError):
            subprocess.Popen(["osascript", "-e", "on run a", "-e", 'display notification (item 1 of a) with title "OpenView"', "-e", "end run", text],
                             start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    if shutil.which("notify-send"):
        try:
            subprocess.Popen(["notify-send", "-a", "OpenView", "-i", APP_ID, "OpenView", text], start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


# ---------- running copy ----------
def _lock(f):
    """Hold the lock file, or OSError if another copy holds it (flock on Linux, msvcrt on Windows)."""
    if os.name == "nt":
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(f):
    if os.name == "nt":
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_UN)


PID = LOG.parent / "app.pid"


def _asked() -> Path:
    """Windows has no signals between programs: "show" or "quit" is written here, and the running copy looks."""
    return LOG.parent / "app.ask"


def ask_running(what: str):
    _asked().write_text(what, encoding="ascii")


def asked() -> str:
    """What another copy asked of this one since the last look."""
    try:
        what = _asked().read_text(encoding="ascii").strip()
        _asked().unlink()
        return what
    except (OSError, ValueError):
        return ""


def _tell_to_end(pid: int, sig):
    """As Ctrl+C would. On Windows os.kill cuts a program off in the middle of what it does, so it is asked first."""
    import signal
    if WINDOWS and sig == signal.SIGINT:
        ask_running("quit")
    else:
        os.kill(pid, sig)


def running_pid() -> int | None:
    """The process id of the OpenView that runs now, or None."""
    lockf = LOG.parent / "app.lock"
    if not lockf.exists():
        return None
    with open(lockf, "a") as f:
        try:
            _lock(f)
            _unlock(f)
            return None                    # nobody holds it
        except OSError:
            pass
    try:
        return int(PID.read_text().strip())
    except (OSError, ValueError):
        return -1                          # running, pid unknown


def _named():
    """This copy can be found from now on. A second click on the icon sends it SIGUSR1 ("show your island"); until there is an island
    that has to do nothing. 22 December 2026: nobody handled it while OpenView was starting, and an unhandled SIGUSR1 ends a program:
    two quick clicks on the icon, and nothing was running."""
    import signal
    if hasattr(signal, "SIGUSR1") and threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGUSR1, signal.SIG_IGN)
    with contextlib.suppress(OSError):       # a full disk
        _asked().unlink(missing_ok=True)
        PID.write_text(str(os.getpid()))


def claim_running():
    """For `openview start` from a terminal: take the same lock as the app, so that `openview quit` finds this copy and
    a second one does not start beside it. True: the app in this process holds it already. None: another copy runs.
    Otherwise the open lock file, which must stay open while OpenView runs."""
    if running_pid() == os.getpid():        # the lock is really held, not only named in an old pid file
        return True
    LOG.parent.mkdir(parents=True, exist_ok=True)
    lock = open(LOG.parent / "app.lock", "w")
    try:
        _lock(lock)
    except OSError:
        lock.close()
        return None
    _named()
    return lock


def quit_running(timeout: float = 15) -> str:
    """Close the running OpenView as Ctrl+C would; if it does not end, end it."""
    import signal
    pid = running_pid()
    if pid is None:
        return "OpenView is not running."
    if pid < 0:
        return "OpenView is running, but its process id is unknown. Close it with the ✕ on its island."
    for sig, wait in ((signal.SIGINT, timeout), (signal.SIGTERM, 5)):
        try:
            _tell_to_end(pid, sig)
        except OSError:
            return "OpenView is closed."
        t0 = time.time()
        busy = LOG.parent / "recording.finishing"
        while running_pid() is not None and (time.time() - t0 < wait or (busy.exists() and time.time() - t0 < 3600)):
            time.sleep(0.2)       # a recording that is being saved may take minutes: never cut it off
        if running_pid() is None:
            return "OpenView is closed."
    return f"OpenView (process {pid}) did not end. End it with: kill -9 {pid}"


def command(sub: str, *more: str) -> list[str]:
    """The command line of another OpenView process. The packaged Mac app has no Python beside it: there the program itself takes the words."""
    return [sys.executable, *(() if getattr(sys, "frozen", False) else ("-m", "tandem.cli")), sub, *more]


def launch(sub: str = "app", *more: str):
    subprocess.Popen(command(sub, *more), cwd=ROOT, start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def restart(timeout: float = 15) -> bool:
    """Stop the running OpenView (as Ctrl+C would) and start it again with the saved settings."""
    import signal
    pid = running_pid()
    if pid and pid > 0:
        try:
            _tell_to_end(pid, signal.SIGINT)
        except OSError:
            pass
        t0 = time.time()
        while running_pid() is not None and time.time() - t0 < timeout:
            time.sleep(0.2)
        if running_pid() is not None:
            return False
    launch("app")
    return True


# ---------- what the icon runs ----------
class _Log:
    """The log as standard output. When its disk is full the lines are lost, not OpenView."""

    def __init__(self, f):
        self._f = f

    def write(self, text: str) -> int:
        with contextlib.suppress(OSError):
            self._f.write(text)
        return len(text)

    def flush(self):
        with contextlib.suppress(OSError):
            self._f.flush()

    def __getattr__(self, name):
        return getattr(self._f, name)


def _greet() -> bool:
    """Is the welcome window needed? On the Mac also when a permission is missing: macOS takes it back when the program changes."""
    if MAC:
        from .backends.mac import missing
        return not load()["welcomed"] or bool(missing())
    return not load().get("welcomed") and (WINDOWS or bool(os.environ.get("DISPLAY", os.environ.get("WAYLAND_DISPLAY"))))


def run_app():
    """One copy at a time; without a terminal its messages go to a log, and problems to a notification."""
    import signal
    if signal.getsignal(signal.SIGINT) == signal.SIG_IGN:      # what a shell starts in the background ignores Ctrl+C, and that is how it is asked to end
        signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        lock = open(LOG.parent / "app.lock", "w")
    except OSError as e:
        notify(f"OpenView could not start: {e.strerror}: {LOG.parent}")
        return 1
    try:
        _lock(lock)
    except OSError:
        pid = running_pid()
        shown = False
        if pid and pid > 0:
            try:
                ask_running("show") if WINDOWS else os.kill(pid, signal.SIGUSR1)   # the running one shows its island again
                shown = True
            except OSError:
                pass
        notify("OpenView is already running. " + ("Its island is at the top of the screen; ✕ closes it."
               if shown else "To close it: openview quit"))
        return 0
    _named()
    if _greet():
        # first start: the welcome window, in its own process (it is GTK 4, the island GTK 3)
        if subprocess.run(command("welcome"), cwd=ROOT).returncode != 0:
            return 0                       # closed without starting
    if sys.stdout is None or not sys.stdout.isatty():       # None: Windows, started without a black window
        try:
            out = open(LOG, "a", buffering=1, encoding="utf-8")
        except OSError:
            out = open(os.devnull, "w", encoding="utf-8")
        os.dup2(out.fileno(), 1)
        os.dup2(out.fileno(), 2)
        sys.stdout = sys.stderr = _Log(out)
    os.chdir(ROOT)
    s = load()
    print(f"--- openview app with {start_args(s)}", flush=True)
    from . import cli
    try:
        return cli.main(start_args(s))
    except SystemExit as e:
        if e.code not in (0, None):
            notify(str(e.code) if isinstance(e.code, str) else f"OpenView stopped (see {LOG}).")
        raise
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        notify(f"OpenView could not start: {e}. Details in {LOG}")
        return 1


# ---------- the settings window ----------
def microphones() -> list[str]:
    if MAC or WINDOWS:
        try:
            import sounddevice as sd
            return list(dict.fromkeys(d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0))     # Windows lists each one several times
        except Exception:  # noqa: BLE001  no PortAudio, no device
            return []
    try:
        r = subprocess.run(["pactl", "list", "short", "sources"], capture_output=True, text=True, timeout=5)
        return [ln.split("\t")[1] for ln in r.stdout.splitlines() if "\t" in ln and ".monitor" not in ln.split("\t")[1]]
    except (OSError, subprocess.TimeoutExpired, IndexError):
        return []


def models() -> list[tuple[str, str]]:
    """(value, label) for the model list: the saved cloud services and the local model."""
    out = []
    try:
        from . import cloud
        try:
            names = [cloud.main_name()] if cloud.KEY_FILE.exists() else []
        except Exception:  # noqa: BLE001
            names = []
        names += [e["name"] for e in cloud.extra_services()]
    except Exception:  # noqa: BLE001
        names = []
    if names:
        out.append(("cloud", "Cloud model (" + ", then ".join(names) + ")"))
    out.append(("local", "On this computer only (slower, nothing leaves the PC)"))
    return out


def service_names() -> list[str]:
    try:
        from . import cloud
        return cloud.order()
    except Exception:  # noqa: BLE001
        return []


def _adw() -> bool:
    try:
        import gi
        gi.require_version("Adw", "1")
        gi.require_version("Gtk", "4.0")
        return True
    except (ImportError, ValueError):
        return False


def settings_window():
    if WINDOWS:
        from . import ui_tk
        return ui_tk.settings_window()
    if MAC:
        from . import ui_mac
        return ui_mac.settings_window()
    if _adw():
        from . import ui
        return ui.settings_window()
    return settings_window_gtk3()


def welcome_window():
    if WINDOWS:
        from . import ui_tk
        return ui_tk.welcome_window()
    if MAC:
        from . import ui_mac
        return ui_mac.welcome_window()
    if _adw():
        from . import ui
        return ui.welcome_window()
    s = load()
    s["welcomed"] = True
    save(s)
    return 0


def settings_window_gtk3():
    """For systems without libadwaita."""
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    GLib.set_prgname(APP_ID)          # the desktop matches the window to OpenView's menu entry and icon
    s = load()
    win = Gtk.Window(title="OpenView settings")
    win.set_default_size(520, -1)
    win.set_border_width(18)
    win.set_icon_name(APP_ID)
    grid = Gtk.Grid(column_spacing=14, row_spacing=12)
    row = [0]

    def add(label, widget, note=None):
        lb = Gtk.Label(label=label, xalign=0)
        grid.attach(lb, 0, row[0], 1, 1)
        grid.attach(widget, 1, row[0], 1, 1)
        row[0] += 1
        if note:
            n = Gtk.Label(label=note, xalign=0, wrap=True, max_width_chars=60)
            n.get_style_context().add_class("dim-label")
            grid.attach(n, 1, row[0], 1, 1)
            row[0] += 1

    def combo(choices, now):
        c = Gtk.ComboBoxText()
        for v, t in choices:
            c.append(v, t)
        if not c.set_active_id(now):
            c.set_active(0)
        return c

    mode = combo([("drive", "Does the work for you"), ("guide", "Only shows you the next step")], s["mode"])
    model = combo(models(), "local" if s["model"] == "local" else "cloud")
    first = combo([("", "The one that answered last")] + [(n, n) for n in service_names()], s.get("service", ""))
    add_service = Gtk.Button(label="Add a model service\u2026", halign=Gtk.Align.START)

    def after_add(name):
        model.remove_all()
        for v, t in models():
            model.append(v, t)
        model.set_active_id("cloud")
        first.append(name, name)
        first.set_active_id(name)
    add_service.connect("clicked", lambda *_: service_window(parent=win, done=after_add))
    from .voice import VOICES
    voice = combo(list(VOICES.items()), s.get("voice", "af_heart"))
    speeds = [("0.9", "Slower"), ("1.05", "Normal"), ("1.2", "Faster"), ("1.35", "Fast")]
    vspeed = combo(speeds, min((v for v, _ in speeds), key=lambda v: abs(float(v) - float(s.get("voice_speed", 1.05)))))
    listening = combo([("quick", "Quick"), ("exact", "Hears better (646 MB once, needs 1.5 GB of memory)")], kind_of(s.get("listening")))
    test_voice = Gtk.Button(label="Hear it", halign=Gtk.Align.START)
    test_voice.connect("clicked", lambda *_: hear(voice.get_active_id(), float(vspeed.get_active_id())))
    browser = combo([("ask", "Ask me the first time"), ("mine", "Use my own browser (my logins and tabs)"),
                     ("separate", "Always a separate, empty browser")], s["browser"])
    mics = [("", "System default")] + [(m, m) for m in microphones()]
    mic = combo(mics, s["mic"])
    hide = Gtk.Switch(active=s["hide_open_windows"], halign=Gtk.Align.START)
    speak = Gtk.Switch(active=s["speak"], halign=Gtk.Align.START)
    login = Gtk.Switch(active=s["start_at_login"], halign=Gtk.Align.START)
    trusts = s.get("access") in ("normal", "full") or not s.get("access") and s["trust_my_words"]
    trust = Gtk.Switch(active=trusts, halign=Gtk.Align.START)
    phone = Gtk.Switch(active=s["phone"], halign=Gtk.Align.START)
    phone_screen = Gtk.Switch(active=s["phone_screen"], halign=Gtk.Align.START)
    pair = Gtk.Button(label="Show the pairing code", halign=Gtk.Align.START)
    pair.connect("clicked", lambda *_: phone_window(parent=win))
    add("Mode", mode)
    add("Model", model, "A cloud model reads the window you work in, window titles and file names. "
                        "If one service refuses or is full, the next saved one takes over.")
    add("Try first", first)
    add("", add_service)
    add("Your browser", browser)
    add("Hide what is open at start", hide, "Programs that are open when OpenView starts stay hidden from the model until you name them.")
    add("Microphone", mic)
    add("Speak answers", speak)
    add("Voice", voice)
    add("Speaking speed", vspeed)
    add("", test_voice)
    add("Listening", listening, "How OpenView turns your speech into words, on this computer.")
    add("Trust my words", trust, "Does what your task names (book, send, delete, open) without asking first. "
                                 "Paying, deleting for good, passwords, commands and private files going to a web page are always asked.")
    add("Start at login", login)
    add("Phone", phone, "Give tasks, see the screen, answer questions and stop OpenView from your phone, "
                        "over your own Wi-Fi only. Nothing goes through the internet.")
    add("Phone sees the screen", phone_screen)
    add("", pair)
    status = Gtk.Label(xalign=0)
    grid.attach(status, 0, row[0], 2, 1)
    row[0] += 1
    btns = Gtk.Box(spacing=8, halign=Gtk.Align.END)
    b_save = Gtk.Button(label="Save")
    b_start = Gtk.Button(label="Save and start OpenView")
    b_start.get_style_context().add_class("suggested-action")
    btns.pack_start(b_save, False, False, 0)
    btns.pack_start(b_start, False, False, 0)
    grid.attach(btns, 0, row[0], 2, 1)

    def collect():
        if trust.get_active() != trusts:          # this small window knows two levels; "full" is set in the other one
            s["access"] = "normal" if trust.get_active() else "careful"
        s.update(mode=mode.get_active_id(), model=model.get_active_id(), browser=browser.get_active_id(),
                 mic=mic.get_active_id() or "", hide_open_windows=hide.get_active(), speak=speak.get_active(),
                 start_at_login=login.get_active(), trust_my_words=trust.get_active(), phone=phone.get_active(), phone_screen=phone_screen.get_active(),
                 service=first.get_active_id() or "", voice=voice.get_active_id(), voice_speed=float(vspeed.get_active_id()),
                 listening=listening.get_active_id())
        save(s)

    def on_save(*_):
        collect()
        status.set_text("Saved. They count from the next start of OpenView.")

    def on_start(*_):
        collect()
        subprocess.Popen([sys.executable, "-m", "tandem.cli", "app"], cwd=ROOT, start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        Gtk.main_quit()

    b_save.connect("clicked", on_save)
    b_start.connect("clicked", on_start)
    sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)      # longer than a small screen: it scrolls
    sw.set_propagate_natural_height(True)
    sw.set_max_content_height(680)
    sw.add(grid)
    win.add(sw)
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()


def hear(voice: str, speed: float):
    """Say one sentence in this voice, in the background (a fresh voice process, so the choice is heard as it will be)."""
    def run():
        from .voice import Speaker
        sp = Speaker(voice=voice, speed=speed)
        try:
            if sp.proc is not None or sys.platform in ("win32", "darwin"):
                t0 = time.time()
                while sp.proc is not None and not sp.ready and time.time() - t0 < 60:
                    time.sleep(0.1)
                sp.say("Hello, I am OpenView. Tell me what to do, and I will do it on your computer.", block=True)
        finally:
            sp.stop()
    threading.Thread(target=run, daemon=True).start()


def service_window(parent=None, done=None):
    """Add a model service: pick it, paste the key, read its models, pick one, save."""
    if WINDOWS:
        from . import ui_tk
        return ui_tk.service_window()
    if MAC:
        from . import ui_mac
        return ui_mac.service_window()
    if parent is None and _adw():
        from . import ui
        return ui.service_window()
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    from . import providers as pv
    from .cloud import CloudError
    win = Gtk.Window(title="Add a model service")
    if parent is not None:
        win.set_transient_for(parent)
        win.set_modal(True)
    win.set_border_width(18)
    win.set_icon_name(APP_ID)
    grid = Gtk.Grid(column_spacing=12, row_spacing=10)
    prov = Gtk.ComboBoxText()
    for pid, p in pv.CATALOG.items():
        prov.append(pid, p["label"] + ("" if p["tested"] else "  (not tried yet)"))
    prov.set_active_id("openrouter")
    url = Gtk.Entry(placeholder_text="https://api.example.com/v1", hexpand=True)
    key = Gtk.Entry(visibility=False, input_purpose=Gtk.InputPurpose.PASSWORD, hexpand=True)
    hint = Gtk.Label(xalign=0, wrap=True, max_width_chars=58)
    hint.get_style_context().add_class("dim-label")
    model = Gtk.ComboBoxText.new_with_entry()
    fetch = Gtk.Button(label="Read its models")
    pictures = Gtk.Switch(halign=Gtk.Align.START)
    status = Gtk.Label(xalign=0, wrap=True, max_width_chars=58)
    rows = [("Service", prov), ("Address", url), ("API key", key), ("", hint), ("Model", model), ("", fetch),
            ("Send pictures of the window", pictures), ("", status)]
    for i, (label, w) in enumerate(rows):
        grid.attach(Gtk.Label(label=label, xalign=0), 0, i, 1, 1)
        grid.attach(w, 1, i, 1, 1)
    btns = Gtk.Box(spacing=8, halign=Gtk.Align.END)
    cancel, save_b = Gtk.Button(label="Cancel"), Gtk.Button(label="Save")
    save_b.get_style_context().add_class("suggested-action")
    btns.pack_start(cancel, False, False, 0)
    btns.pack_start(save_b, False, False, 0)
    grid.attach(btns, 0, len(rows), 2, 1)

    def changed(*_):
        p = pv.provider(prov.get_active_id())
        url.set_text(p["url"])
        url.set_sensitive(p["id"] == "custom" or bool(p.get("local")))
        key.set_sensitive(not p.get("local"))
        hint.set_text("Key: " + p["key_from"] + "." + ("" if p["tested"] else " OpenView has not run tasks through this service yet."))
        model.remove_all()
        for m in p.get("suggest", []):
            model.append(m, m)
        if p.get("suggest"):
            model.set_active(0)
        else:
            model.get_child().set_text("")
        status.set_text("")

    def on_fetch(*_):
        p = pv.provider(prov.get_active_id())
        status.set_text("Asking the service for its models\u2026")
        k, u = key.get_text().strip() or None, url.get_text().strip() or None

        def run():
            try:
                names = pv.fetch_models(p, k, u)
                GLib.idle_add(show, names, "")
            except CloudError as e:
                GLib.idle_add(show, [], str(e))
        threading.Thread(target=run, daemon=True).start()

    def show(names, err):
        if err:
            status.set_text(err)
            return
        model.remove_all()
        for m in names[:200]:
            model.append(m, m)
        if names:
            model.set_active(0)
        status.set_text(f"{len(names)} models. Free ones are listed first." if names else "The service listed no models; type the name.")

    def on_model(*_):
        pictures.set_active(pv.sees_guess(model.get_child().get_text()))

    failed = []         # what was tried last and did not work: Save once more keeps it all the same

    def keep(what):
        try:
            r = pv.add(*what[:4], url=what[4])
        except (CloudError, OSError) as e:
            return status.set_text(str(e))
        if done:
            done(r["name"])
        win.destroy()

    def tried(what, works, said):
        save_b.set_sensitive(True)
        if works:
            return keep(what)
        failed[:] = [what]
        status.set_text(f"{said} Not saved. Change something, or press Save again to keep it anyway.")

    def on_save(*_):
        what = (prov.get_active_id(), key.get_text().strip() or None, model.get_child().get_text().strip(), pictures.get_active(),
                url.get_text().strip() or None)
        if what in failed:
            return keep(what)
        try:
            r = pv.entry(*what[:4], url=what[4])
        except CloudError as e:
            return status.set_text(str(e))
        save_b.set_sensitive(False)
        status.set_text("Asking the model one small question\u2026")
        threading.Thread(target=lambda: GLib.idle_add(lambda got: tried(what, *got) and False, pv.try_out(r)), daemon=True).start()

    prov.connect("changed", changed)
    model.connect("changed", on_model)
    fetch.connect("clicked", on_fetch)
    save_b.connect("clicked", on_save)
    cancel.connect("clicked", lambda *_: win.destroy())
    changed()
    win.add(grid)
    if parent is None:
        win.connect("destroy", Gtk.main_quit)
    win.show_all()
    if parent is None:
        Gtk.main()


def phone_window(parent=None, new: bool = False):
    """The QR code that pairs a phone, in a window (what the settings button and `openview phone` show)."""
    if WINDOWS:
        from . import ui_tk
        return ui_tk.phone_window(new)
    if MAC:
        from . import ui_mac
        return ui_mac.phone_window(new)
    if parent is None and not new and _adw():
        from . import ui
        return ui.phone_window()
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    from . import phone as ph
    GLib.set_prgname(APP_ID)
    p = ph.pairing(new=new)
    ip = ph.lan_address()
    fp = ph.certificate(ip)
    url = ph.link(p, ip)
    png = ph.qr_png(url, Path(tempfile.mkdtemp(prefix="openview-pair-")) / "pair.png", scale=7)
    own = parent is None
    win = Gtk.Window(title="Pair your phone with OpenView")
    if parent is not None:
        win.set_transient_for(parent)
        win.set_modal(True)
    win.set_border_width(20)
    win.set_icon_name(APP_ID)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    box.pack_start(Gtk.Label(label="<b>Scan this with your phone's camera</b>", use_markup=True), False, False, 0)
    img = Gtk.Image.new_from_file(str(png))
    box.pack_start(img, False, False, 0)
    note = (f"The phone must be on the same Wi-Fi as this computer ({ip}).\n"
            "Your phone will warn that the connection is not private: the certificate was made on this computer. "
            "Choose Advanced, then continue. Its fingerprint:\n" + fp[:47] + "\u2026\n"
            "Then add the page to your home screen. Phone control works while OpenView runs with Phone switched on.\n"
            "This code is a key: do not share a picture of it.")
    lb = Gtk.Label(label=note, wrap=True, max_width_chars=56, xalign=0)
    lb.get_style_context().add_class("dim-label")
    box.pack_start(lb, False, False, 0)
    row = Gtk.Box(spacing=8, halign=Gtk.Align.END)
    renew = Gtk.Button(label="New code (unpairs every phone)")
    done = Gtk.Button(label="Done")

    def on_renew(*_):
        ph.qr_png(ph.link(ph.pairing(new=True), ip), png, scale=7)
        img.set_from_file(str(png))
        renew.set_label("New code made: phones paired before must scan it again")
        renew.set_sensitive(False)
    renew.connect("clicked", on_renew)
    done.connect("clicked", lambda *_: win.destroy())
    row.pack_start(renew, False, False, 0)
    row.pack_start(done, False, False, 0)
    box.pack_start(row, False, False, 0)
    win.add(box)

    def gone(*_):
        shutil.rmtree(png.parent, ignore_errors=True)
        if own:
            Gtk.main_quit()
    win.connect("destroy", gone)
    win.show_all()
    if own:
        Gtk.main()
