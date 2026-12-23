"""Headless sandbox: a private D-Bus + runtime dir, a virtual KWin, a rootful Xwayland
display inside it, and its own accessibility bus. HOME is a throwaway folder on the
same disk as the real home (btrfs), so Rewind can be tested for real.

This separates HOME, D-Bus and the display. It is NOT a security boundary: apps run
as the same user and can still reach the rest of the file system.
"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "tandem"

APPS = {  # name -> (argv, toolkit)
    "mousepad": (["mousepad"], "gtk"),
    "dolphin": (["dolphin"], "qt"),
    "firefox": (["firefox"], "firefox"),  # a second start opens a window in the first one; the session bus is private
    "chrome": (["google-chrome-stable"], "firefox"),
    "alacritty": (["alacritty"], "plain"),
    "zenity": (["zenity"], "gtk"),
}
ALIASES = {
    "text editor": "mousepad", "editor": "mousepad", "notepad": "mousepad", "mousepad": "mousepad",
    "file manager": "dolphin", "files": "dolphin", "dolphin": "dolphin", "file explorer": "dolphin",
    "browser": "firefox", "web browser": "firefox", "firefox": "firefox", "chrome": "chrome", "google chrome": "chrome",
    "terminal": "alacritty", "alacritty": "alacritty", "konsole": "alacritty",
}

# its own profile, readable for OpenView, no first-run pages, and no question from the password wallet
CHROME_FLAGS = ["--no-first-run", "--no-default-browser-check", "--force-renderer-accessibility", "--password-store=basic",
                "--disable-sync", "--ozone-platform=wayland", "--new-window", "--hide-crash-restore-bubble",
                "--start-maximized"]   # a page laid out for a big screen (a game board, a form) is seen whole
# Programs in a test desktop draw without the graphics card. On 22 December 2026 three desktops with a browser each, next to a game,
# used up the card's address space, and the whole computer froze.
SOFTWARE = {"LIBGL_ALWAYS_SOFTWARE": "1", "__GLX_VENDOR_LIBRARY_NAME": "mesa", "__EGL_VENDOR_LIBRARY_FILENAMES": "/usr/share/glvnd/egl_vendor.d/50_mesa.json",
            "MOZ_WEBRENDER_SOFTWARE": "1"}
FIREFOX_PREFS = """
user_pref("gfx.webrender.software", true);
user_pref("browser.aboutwelcome.enabled", false);
user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("browser.startup.homepage_override.mstone", "ignore");
user_pref("startup.homepage_welcome_url", "");
user_pref("browser.startup.page", 0);
user_pref("datareporting.policy.dataSubmissionEnabled", false);
user_pref("toolkit.telemetry.reportingpolicy.firstRun", false);
user_pref("browser.newtabpage.enabled", false);
user_pref("accessibility.force_disabled", 0);
user_pref("browser.tabs.warnOnClose", false);
user_pref("browser.sessionstore.resume_from_crash", false);
user_pref("toolkit.startup.max_resumed_crashes", -1);
user_pref("browser.crashReports.unsubmittedCheck.autoSubmit2", false);
user_pref("signon.rememberSignons", false);
user_pref("browser.download.useDownloadDir", true);
user_pref("browser.translations.automaticallyPopup", false);
user_pref("sidebar.revamp", false);
"""


def _ancestors() -> set[int]:
    """This process and its parents: never signal these (a pattern can match our own shell)."""
    out, pid = set(), os.getpid()
    while pid > 1:
        out.add(pid)
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return out


def wall_gap() -> str:
    """What this process can reach that a test desktop must not, or "". A separate HOME is not enough: KDE's file
    manager lists the trash of every mounted drive. On 16 December 2026 a test took three files out of a real one."""
    uid = os.getuid()
    if Path("/run/dbus/system_bus_socket").exists():
        return "the system bus (it can mount drives)"
    if (Path.home() / ".local/share/Trash").exists():
        return "the real trash"
    for line in Path("/proc/self/mounts").read_text().splitlines():
        at = Path(line.split()[1].replace("\\040", " "))
        for t in (at / f".Trash-{uid}", at / ".Trash"):
            try:
                if t.exists():
                    return f"the trash of {at}"
            except OSError:
                continue
    return ""


class Sandbox:
    def __init__(self, name: str = "s47", display: int = 47, base: Path | None = None, kind: str = "x11",
                 size: tuple[int, int] = (1280, 800), screens: int = 1):
        self.kind = kind          # x11: fast, used for the evaluation; wayland: tests the real-desktop backend
        self.size = size
        self.screens = screens    # wayland only: that many monitors side by side
        self.name = name
        self.display = display
        self.dir = Path(base or DATA / "sbx" / name)
        self.proc: subprocess.Popen | None = None
        self.apps: list[subprocess.Popen] = []
        self.env: dict[str, str] = {}

    @property
    def home(self) -> Path:
        return self.dir / "home"

    def start(self, fresh: bool = True, timeout: float = 15.0, walled: bool = True) -> "Sandbox":
        # walled=False only for background.py: a desktop of the user's own, on purpose with the user's own files
        gap = wall_gap() if walled else ""
        if gap:
            raise RuntimeError(f"the test desktop could reach {gap}. Start it behind the wall: scripts/contained.sh -- <your command>")
        if fresh and self.dir.exists():
            self.stop()
            shutil.rmtree(self.dir, ignore_errors=True)
        (self.home / ".config").mkdir(parents=True, exist_ok=True)
        envf = self.dir / "env"
        envf.unlink(missing_ok=True)
        x = Path(f"/tmp/.X11-unix/X{self.display}")
        if self.kind == "x11" and x.exists():
            raise RuntimeError(f"display :{self.display} already in use")
        self._prepare_home()
        clean = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY",
                                                                   "DBUS_SESSION_BUS_ADDRESS") and SOFTWARE.get(k) != v}     # the window manager itself needs the card to share its screen
        script = "scripts/sandbox.sh" if self.kind == "x11" else "scripts/wayland_sandbox.sh"
        self.proc = subprocess.Popen(["dbus-run-session", "--", str(ROOT / script), str(self.dir),
                                      str(self.display), *map(str, self.size), *([str(self.screens)] if self.kind == "wayland" else [])],
                                     env=clean, stdout=open(self.dir / "sandbox.out", "w"),
                                     stderr=subprocess.STDOUT, start_new_session=True)
        (self.dir / "pid").write_text(str(self.proc.pid))
        t0 = time.time()
        while not envf.exists() or "A11Y=" not in envf.read_text():
            if time.time() - t0 > timeout or self.proc.poll() is not None:
                raise RuntimeError("sandbox did not start; see " + str(self.dir / "sandbox.out"))
            time.sleep(0.1)
        self.env = self._read_env()
        return self

    def attach(self) -> "Sandbox":
        self.env = self._read_env()
        return self

    def _read_env(self) -> dict[str, str]:
        env = {}
        for line in (self.dir / "env").read_text().splitlines():
            k, _, v = line.partition("=")
            if k and k != "A11Y":
                env[k] = v
        return env

    def _prepare_home(self):
        h = self.home
        kg = h / ".config/kdeglobals"
        src = Path("/usr/share/color-schemes/BreezeLight.colors")
        if src.exists():
            kg.write_text(src.read_text() + "\n[General]\nColorScheme=BreezeLight\n[Icons]\nTheme=breeze\n"
                          "[KDE]\nwidgetStyle=Breeze\n")
        for d in ("Documents", "Downloads", "Desktop", "Pictures"):
            (h / d).mkdir(exist_ok=True)
        prof = h / ".tandem-firefox"
        prof.mkdir(exist_ok=True)
        (prof / "user.js").write_text(FIREFOX_PREFS)
        # dolphin: no first-run tips, details-free icon view
        (h / ".config/dolphinrc").write_text("[General]\nShowFullPath=true\nConfirmClosingMultipleTabs=false\n"
                                             "[MainWindow]\nMenuBar=Disabled\n")
        (h / ".config/mousepad").mkdir(exist_ok=True)
        # double-clicking a file opens the same simple apps on every machine
        (h / ".config/mimeapps.list").write_text(
            "[Default Applications]\ntext/plain=org.xfce.mousepad.desktop\ntext/markdown=org.xfce.mousepad.desktop\n"
            "text/csv=org.xfce.mousepad.desktop\ntext/html=firefox.desktop\napplication/pdf=firefox.desktop\n"
            "x-scheme-handler/http=firefox.desktop\nx-scheme-handler/https=firefox.desktop\ninode/directory=org.kde.dolphin.desktop\n")

    def app_env(self, toolkit: str) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "NO_AT_BRIDGE")}
        env.update(self.env)
        env.update(SOFTWARE)
        env.update({"XDG_CONFIG_HOME": str(self.home / ".config"), "XDG_DATA_HOME": str(self.home / ".local/share"),
                    "XDG_CACHE_HOME": str(self.home / ".cache"), "XDG_SESSION_TYPE": "x11"})
        if self.kind == "wayland":
            env.pop("DISPLAY", None)
            env.update(XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="KDE", GDK_BACKEND="wayland",
                       QT_QPA_PLATFORM="wayland", QT_QPA_PLATFORMTHEME="kde", QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1",
                       MOZ_ENABLE_WAYLAND="1", GNOME_ACCESSIBILITY="1")
        elif toolkit == "gtk":
            env["GDK_BACKEND"] = "x11"
        elif toolkit == "qt":
            env.update(QT_QPA_PLATFORM="xcb", QT_QPA_PLATFORMTHEME="kde", QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1")
        elif toolkit == "firefox":
            env.update(MOZ_ENABLE_WAYLAND="0", GNOME_ACCESSIBILITY="1", GDK_BACKEND="x11")
        return env

    def launch(self, app: str, *args: str) -> subprocess.Popen:
        key = ALIASES.get(app.lower().strip(), app.lower().strip())
        if key not in APPS:
            raise ValueError(f"there is no app {app!r} here. To write to somebody, use the form or link on the page. Apps: text editor, file manager, browser, terminal")
        argv, tk = APPS[key]
        argv = list(argv)
        if key == "firefox":
            argv += ["--profile", str(self.home / ".tandem-firefox"), *(["--new-window"] if len(args) < 2 else [])]
            args = args or ("about:blank",)
        elif key == "chrome":
            argv += [f"--user-data-dir={self.home / '.tandem-chrome'}", *CHROME_FLAGS, "--disable-gpu",
                     "--simulate-outdated-no-au=Tue, 31 Dec 2099 23:59:59 GMT"]   # an old Chrome opens a page about itself after a while and takes the focus
        log = open(self.dir / f"{key}.log", "a")
        self.apps.append(subprocess.Popen(argv + list(args), env=self.app_env(tk), cwd=self.home,
                                          stdout=log, stderr=subprocess.STDOUT, start_new_session=True))
        return self.apps[-1]

    def run(self, argv: list[str], toolkit="plain", **kw):
        return subprocess.run(argv, env=self.app_env(toolkit), cwd=self.home, **kw)

    def stop(self):
        for p in self.apps:             # the programs first: a browser that loses its screen crashes, and the user gets a notice about it
            if p.poll() is None:
                p.terminate()
        t0 = time.time()
        while time.time() - t0 < 2 and any(p.poll() is None for p in self.apps):
            time.sleep(0.02)
        self.apps.clear()
        pidf = self.dir / "pid"
        if pidf.exists():
            try:
                pgid = int(pidf.read_text())
                os.killpg(pgid, signal.SIGTERM)
            except (ProcessLookupError, ValueError, PermissionError):
                pass
            pidf.unlink(missing_ok=True)
        # apps were started in their own sessions; kill anything still using this display/home
        mine = _ancestors()
        out = subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", str(self.dir)], capture_output=True, text=True)
        for pid in out.stdout.split():
            if int(pid) in mine:
                continue
            try:
                os.kill(int(pid), signal.SIGTERM)
            except (ProcessLookupError, ValueError):
                pass
        for p in self._display_pids():
            if p in mine:
                continue
            try:
                os.kill(p, signal.SIGTERM)
            except ProcessLookupError:
                pass
        time.sleep(0.3)

    def _display_pids(self) -> list[int]:
        pids = []
        for p in Path("/proc").iterdir():
            if not p.name.isdigit():
                continue
            try:
                env = (p / "environ").read_bytes()
            except (PermissionError, FileNotFoundError, ProcessLookupError):
                continue
            if str(self.dir).encode() in env and (f"DISPLAY=:{self.display}\0".encode() in env
                                                  or f"WAYLAND_DISPLAY=tw-{self.display}\0".encode() in env):
                pids.append(int(p.name))
        return pids

    def a11y_env(self) -> dict[str, str]:
        """Env for a process (like the agent) that must read this sandbox's accessibility bus."""
        keys = ["DBUS_SESSION_BUS_ADDRESS"] + (["DISPLAY"] if self.kind == "x11" else ["WAYLAND_DISPLAY", "XDG_RUNTIME_DIR"])
        return {k: self.env[k] for k in keys}
