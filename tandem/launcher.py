"""Open apps on the real desktop, with accessibility switched on for the apps OpenView starts.

The browser gets its own profile, so OpenView never acts inside your logged-in accounts,
unless you said yes to your own browser (asked once) or started with --my-browser."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from . import apps, mac, osp
from .agent import DATA
from .osp import os
import time
from .sandbox import CHROME_FLAGS, FIREFOX_PREFS

APPS = {  # name -> candidates, first installed wins
    "text editor": [["mousepad", "--disable-server"], ["kate", "--new"], ["kwrite"], ["gnome-text-editor"]],
    "file manager": [["dolphin", "--new-window"], ["nautilus", "--new-window"], ["thunar"]],
    "firefox": [["firefox"]],
    "chrome": [["google-chrome-stable"], ["google-chrome"], ["chromium"]],
    "browser": [["firefox"], ["google-chrome-stable"], ["google-chrome"], ["chromium"]],
}
if osp.WINDOWS:
    APPS = {"text editor": [["notepad.exe"]], "file manager": [["explorer.exe"]], "firefox": [["firefox.exe"]], "chrome": [["chrome.exe"]],
            "edge": [["msedge.exe"]], "browser": [["msedge.exe"], ["chrome.exe"], ["firefox.exe"]]}
elif osp.MAC:
    APPS = {"text editor": [["TextEdit.app"]], "file manager": [["Finder.app"]], "firefox": [["Firefox.app"]], "chrome": [["Google Chrome.app"], ["Chromium.app"]],
            "edge": [["Microsoft Edge.app"]], "safari": [["Safari.app"]], "browser": [["Google Chrome.app"], ["Firefox.app"], ["Microsoft Edge.app"], ["Safari.app"]]}
if os.environ.get("TANDEM_BROWSER", "").lower() in ("chrome", "google chrome", "chromium"):   # "browser" means Chrome
    APPS["browser"] = APPS["chrome"] + [c for c in APPS["browser"] if c not in APPS["chrome"]]
ALIASES = {"microsoft edge": "edge", "explorer": "file manager", "editor": "text editor", "notepad": "text editor", "mousepad": "text editor", "kate": "text editor",
           "files": "file manager", "dolphin": "file manager", "file explorer": "file manager",
           "textedit": "text editor", "finder": "file manager", "web browser": "browser", "google chrome": "chrome", "chromium": "chrome"}


def find_program(name: str) -> str | None:
    """Full path of an installed program. On Windows most are not on the search path but in a list of their own."""
    if osp.MAC:
        return mac.program_path(name)
    if not osp.WINDOWS:
        return shutil.which(name)
    import winreg
    for top in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            p = winreg.QueryValue(top, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{name}").strip('"')
            if os.path.isfile(p):
                return p
        except OSError:
            continue
    for base in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        for sub in ("Google/Chrome/Application", "Microsoft/Edge/Application", "Mozilla Firefox"):
            p = os.path.join(os.environ.get(base) or "C:/", sub, name)
            if os.path.isfile(p):
                return p
    return shutil.which(name)


# A terminal tells only the lines it shows, and 24 short ones are few.
ROOMY = {"gnome-terminal": ["--geometry=150x45"], "mate-terminal": ["--geometry=150x45"], "xfce4-terminal": ["--geometry=150x45"], "xterm": ["-geometry", "150x45"], "foot": ["-W", "150x45"],
         "konsole": ["-p", "TerminalColumns=150", "-p", "TerminalRows=45"], "alacritty": ["-o", "window.dimensions.columns=150", "-o", "window.dimensions.lines=45"],
         "kitty": ["-o", "remember_window_size=no", "-o", "initial_window_width=150c", "-o", "initial_window_height=45c"]}


class DesktopLauncher:
    def __init__(self, my_browser: bool | None = False, log: Path | None = None):
        self.my_browser = my_browser     # True: the user's own, False: one of OpenView's, None: ask the user when it matters
        self.own_windows: set = set()    # windows of the user's own browser that OpenView was allowed to use
        self.blind = False               # the last of them could not be read
        self.restore = False             # the user quits the browser because OpenView asked for it: bring the tabs back
        self.log = log or Path(os.devnull)
        self.started: list[subprocess.Popen] = []

    def argv(self, app: str, args: tuple[str, ...], profile: str = "") -> list[str]:
        key = app.lower().strip()
        key = ALIASES.get(key, key)
        if key not in APPS:
            return self._other(app, args)
        if osp.MAC:
            return self._mac(key, args, profile)
        argv = next(([p, *c[1:]] if osp.WINDOWS else list(c) for c in APPS[key] if (p := find_program(c[0]))), None)
        if argv is None:
            raise ValueError(f"no {key} installed")
        web, fox = key in ("browser", "firefox", "chrome", "edge"), os.path.basename(argv[0]).lower() in ("firefox", "firefox.exe")
        if osp.WINDOWS and not web:
            args = tuple(a.replace("/", "\\") for a in args)   # Explorer does not understand the other slash
        if web and self.my_browser:
            if not fox:   # the flag only helps when the browser was not running yet
                argv += ["--force-renderer-accessibility", *([f"--profile-directory={profile}"] if profile else []),
                         *(["--restore-last-session"] if self.restore else [])]
        elif web:
            prof = DATA / "browser-profile"
            prof.mkdir(parents=True, exist_ok=True)
            if fox:
                (prof / "user.js").write_text(FIREFOX_PREFS)
                argv += ["--profile", str(prof), *(["--new-window"] if len(args) < 2 else [])]      # several addresses get one new window by themselves, with a tab for each
                args = args or ("about:blank",)
            else:
                argv += [f"--user-data-dir={prof}-{'edge' if 'edge' in os.path.basename(argv[0]).lower() else 'chrome'}", *CHROME_FLAGS]
        return argv + ROOMY.get(os.path.basename(argv[0]).lower(), []) + list(args)

    def _mac(self, key: str, args: tuple[str, ...], profile: str) -> list[str]:
        app = next((p for c in APPS[key] if (p := find_program(c[0]))), None)
        if app is None:
            raise ValueError(f"no {key} installed")
        name = os.path.basename(app).removesuffix(".app").lower()
        if key == "text editor":
            return mac.open_with(app, args, mac.TEXTEDIT)
        if key == "file manager":
            return mac.open_with(app, args or (os.path.expanduser("~"),))
        if name == "safari":                              # it knows no second profile: the user's own or none
            if not self.my_browser:
                raise ValueError("Safari is always the user's own browser. Use Chrome or Firefox, or let the user allow their own browser")
            return mac.open_with(app, args)
        if self.my_browser:
            return mac.open_with(app, args, [] if name == "firefox" else ["--force-renderer-accessibility", *([f"--profile-directory={profile}"] if profile else []),
                                                                         *(["--restore-last-session"] if self.restore else [])])
        prof = DATA / "browser-profile"
        prof.mkdir(parents=True, exist_ok=True)
        if name == "firefox":
            (prof / "user.js").write_text(FIREFOX_PREFS)
            return mac.open_with(app, (), ["--profile", str(prof), *(["--new-window"] if len(args) < 2 else []), *(args or ("about:blank",))], own_copy=True)
        return mac.open_with(app, (), [f"--user-data-dir={prof}-{'edge' if 'edge' in name else 'chrome'}", *CHROME_FLAGS, *args], own_copy=True)

    @staticmethod
    def _other(app: str, args: tuple[str, ...]) -> list[str]:
        """Any other installed program. What goes with it is one file or one web address, never an option, and nothing
        at all for a terminal, which would run it."""
        hit = apps.find(app)
        if hit is None:
            raise ValueError(f"there is no program {app!r} on this computer. Programs: {', '.join(dict.fromkeys([*APPS, *apps.similar(app)]))}")
        args = tuple(a for a in args if a.strip())
        if args and hit.terminal:
            if len(args) == 1 and os.path.isdir(args[0]):      # it starts in that folder (__call__)
                args = ()
            else:
                raise ValueError(f"open {hit.name} without text (or with a folder to start in), then type the command in its window")
        for a in args:
            if not (os.path.exists(a) if "://" not in a else hit.links and re.match(r"https?://", a, re.I)):
                raise ValueError(f"text must be the full path of a file that exists{' or a web address' if hit.links else ''}, not {a[:80]!r}. Leave it out to just open {hit.name}")
        roomy = ROOMY.get(os.path.basename(hit.argv[0]).lower(), []) if hit.terminal and len(hit.argv) == 1 else []
        if osp.MAC:
            return mac.open_with(hit.argv[0], [os.path.abspath(a) if "://" not in a else a for a in args])
        return hit.argv + roomy + [os.path.abspath(a) if "://" not in a else a for a in args]

    def ours(self, pid: int) -> bool:
        """May OpenView bring this browser to the front: its own one, or the user's after they said yes?"""
        return bool(self.my_browser) or self.tandems(pid)

    def tandems(self, pid: int) -> bool:
        """Is this browser one with OpenView's own profile, or one with the user's accounts in it?"""
        try:
            if osp.WINDOWS:
                from .win32 import command_line
                said = command_line(pid)   # "" if Windows does not say: then only what was started from here counts
                return str(DATA / "browser-profile").lower() in said.lower() if said else any(p.pid == pid for p in self.started)
            if osp.MAC:
                return str(DATA / "browser-profile") in mac.command_line(pid)
            return str(DATA / "browser-profile") in Path(f"/proc/{pid}/cmdline").read_text()
        except OSError:
            return False

    def __call__(self, app: str, *args: str, profile: str = "") -> subprocess.Popen:
        argv = self.argv(app, args, profile)
        # the last two belong to OpenView's own start from the menu; a program that got them would ask for the front with a used-up ticket
        env = {k: v for k, v in os.environ.items() if k not in ("NO_AT_BRIDGE", "XDG_ACTIVATION_TOKEN", "DESKTOP_STARTUP_ID")}
        env.update(QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1", GNOME_ACCESSIBILITY="1", MOZ_ENABLE_WAYLAND="1")
        if osp.WINDOWS and (argv[0].startswith("shell:") or argv[0].lower().endswith(".lnk")):   # an entry of the Start menu
            for a in argv[1:] or argv[:1]:      # with a file: Windows opens it in the program it belongs to
                os.startfile(a)
            return None
        how = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if osp.WINDOWS else {"start_new_session": True}
        argv = own_scope(argv)
        at = os.path.expanduser("~")
        if len(args) == 1 and args[0] not in argv and os.path.isdir(args[0]):    # a terminal: it opens in the folder it is started in
            at = args[0]
        with open(self.log, "a") as log:
            p = subprocess.Popen(argv, env=env, cwd=at, stdout=log, stderr=subprocess.STDOUT, **how)
        self.started.append(p)
        return p


def own_scope(argv: list[str]) -> list[str]:
    """On Linux with systemd, start the program in its own scope, as the desktop's menu does.
    Otherwise it lives in OpenView's own group of processes, and when that group ends (a service stopped, a
    terminal closed, a test run over) systemd kills the program without letting it close: browsers and editors
    then say next time that they "did not close properly" and offer to restore. In its own scope it lives on."""
    import shutil
    if osp.WINDOWS or osp.MAC or os.environ.get("TANDEM_NO_SCOPE") or not shutil.which("systemd-run") \
            or not os.environ.get("XDG_RUNTIME_DIR") or not argv \
            or not os.path.exists(os.path.join(os.environ["XDG_RUNTIME_DIR"], "systemd", "private")):
        return argv     # no user systemd here (a walled test desktop, a container): start it as before
    name = "app-openview-" + "".join(c if c.isalnum() else "_" for c in Path(argv[0]).name)[:40] + f"-{os.getpid()}-{time.time_ns() % 10**9}"
    # --scope: systemd-run puts itself into the new scope and then becomes the program (same process id)
    return ["systemd-run", "--user", "--scope", "--quiet", "--collect", f"--unit={name}", "--"] + [a.replace("$", "$$") for a in argv]        # systemd puts variables in: "costs $5.txt" became "costs .txt"
