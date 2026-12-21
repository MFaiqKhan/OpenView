"""--background (Linux): OpenView works in a desktop of its own while you keep the real mouse and keyboard.

The desktop is a second KWin with no screen (the same headless KWin the tests use, scripts/wayland_sandbox.sh), with
its own D-Bus, accessibility bus, screen share and input. Its session services keep their state in a folder of
their own, so nothing of the user's desktop settings or permissions changes. The programs OpenView opens there get
the user's real home folder, so they work on the user's real files, and the folders OpenView protects are
snapshotted before the task as always (Rewind). The browser uses a profile of its own: the user's own browser stays
on the real desktop.

On the real screen there is only the island: what OpenView does, a small live picture of the background desktop
(click it to make it bigger), Stop, and the questions, which wait for the user's click as always. Every click and
key of the task goes to the background desktop; the real pointer never moves.

One process can read one accessibility bus, so a process that works in the background reads only the background
desktop. That is why --background is for `openview run` and `openview mcp`, which need nothing of the real desktop
but the island.
"""
from __future__ import annotations

import base64
import io
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path

from .sandbox import Sandbox

DATA = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "tandem"
PREVIEW_EVERY = 1.0       # seconds between pictures for the island
PREVIEW_WIDE = 240        # pixels; the island shows it bigger when clicked


def _free_display(start: int = 61) -> int:
    for n in range(start, start + 30):
        if not Path(f"/tmp/.X11-unix/X{n}").exists() and not any(Path("/tmp").glob(f"*tw-{n}*")):
            return n
    return start


class Background(Sandbox):
    """A headless KWin for the user's own work: the session services private, the programs with the real home."""

    def __init__(self, home: str | None = None, name: str = "background", size: tuple[int, int] = (1280, 800),
                 base: Path | None = None):
        # a short folder of its own (0700): the session's sockets live in it, and a socket path may have 108 bytes only
        self.temp = base is None
        base = Path(base) if base else Path(tempfile.mkdtemp(prefix="ovbg-"))
        super().__init__(name, _free_display(), base=base, kind="wayland", size=size)
        self.real_home = Path(home or Path.home())

    def start(self, timeout: float = 20.0) -> "Background":
        if os.name == "nt":
            raise RuntimeError("--background works on Linux only")
        super().start(fresh=False, timeout=timeout, walled=False)
        return self

    def stop(self):
        super().stop()
        if self.temp:
            shutil.rmtree(self.dir, ignore_errors=True)

    def app_env(self, toolkit: str) -> dict[str, str]:
        env = super().app_env(toolkit)
        h = self.real_home
        env.update(HOME=str(h), XDG_CONFIG_HOME=str(h / ".config"), XDG_DATA_HOME=str(h / ".local/share"),
                   XDG_CACHE_HOME=str(h / ".cache"))
        return env


def launcher(bg: Background):
    """OpenView's launcher, with every program started in the background desktop and a browser profile of its own."""
    from .launcher import DATA as LDATA, DesktopLauncher
    import subprocess

    class BackgroundLauncher(DesktopLauncher):
        def __init__(self):
            super().__init__(my_browser=False)       # the user's own browser lives on the real desktop
            self.profile = DATA / "background-browser"  # kept between tasks, apart from the real desktop's OpenView browser
            self.profile.parent.mkdir(parents=True, exist_ok=True)

        def argv(self, app, args, profile=""):
            argv = super().argv(app, args, profile)
            shared = str(LDATA / "browser-profile")
            argv = [a.replace(shared, str(self.profile)) for a in argv]
            if "--profile" in argv:                       # Firefox: its first-run pages off, as in OpenView's own profile
                from .launcher import FIREFOX_PREFS
                self.profile.mkdir(parents=True, exist_ok=True)
                (self.profile / "user.js").write_text(FIREFOX_PREFS)
            return argv

        def __call__(self, app: str, *args: str, profile: str = ""):
            argv = self.argv(app, args, profile)
            env = bg.app_env("plain")
            env.update(QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1", GNOME_ACCESSIBILITY="1", MOZ_ENABLE_WAYLAND="1")
            env.pop("NO_AT_BRIDGE", None)
            p = subprocess.Popen(argv, env=env, cwd=str(bg.real_home), stdout=open(bg.dir / "apps.log", "a"),
                                 stderr=subprocess.STDOUT, start_new_session=True)
            self.started.append(p)
            return p
    return BackgroundLauncher()


def thumbnail(frame, wide: int = PREVIEW_WIDE) -> dict:
    """A small JPEG of a frame for the island."""
    from PIL import Image
    im = Image.fromarray(frame)
    h = max(1, round(im.height * wide / im.width))
    buf = io.BytesIO()
    im.resize((wide, h)).save(buf, "JPEG", quality=60)
    return {"jpeg": base64.b64encode(buf.getvalue()).decode(), "w": wide, "h": h}


class Preview(threading.Thread):
    """A live picture of the background desktop on the island, about one a second."""

    def __init__(self, backend, overlay, every: float = PREVIEW_EVERY):
        super().__init__(daemon=True)
        self.b, self.overlay, self.every = backend, overlay, every
        self.done = threading.Event()
        self.sent = 0

    def run(self):
        while not self.done.wait(self.every):
            try:
                self.overlay.send(preview=thumbnail(self.b.frame()[0]))
                self.sent += 1
            except Exception:  # noqa: BLE001  only a picture
                pass

    def stop(self):
        self.done.set()
        self.overlay.send(preview=None)


def enter(bg: Background):
    """From here on this process reads and works the background desktop only (accessibility, screen share, input)."""
    os.environ.update(bg.a11y_env())
    os.environ.pop("DISPLAY", None)
    from .backends import wayland
    wayland.STATE_DIR = bg.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    # the background desktop's portal knows programs by the .desktop files in its own data folder, not the user's
    was = os.environ.get("XDG_DATA_HOME")
    os.environ["XDG_DATA_HOME"] = str(bg.home / ".local/share")
    try:
        wayland.install_desktop_file()
    finally:
        if was is None:
            os.environ.pop("XDG_DATA_HOME", None)
        else:
            os.environ["XDG_DATA_HOME"] = was
    return wayland.WaylandDesktop()


def island_confirm(overlay, seconds: int = 60):
    """The questions of a background task: on the island of the real screen, answered by the user's click there.
    The task's own clicks go to the background desktop, so they cannot reach these buttons at all."""
    from .agent import describe_action

    def confirm(dec, act):
        what = describe_action(act)
        text = f"{what[:1].upper() + what[1:]} (in the background desktop)\n{dec.reason[:1].upper() + dec.reason[1:]}." + \
               (f"\nFilled in: {dec.shows}." if getattr(dec, "shows", "") else "") + " Should I?"
        print(f"  [waiting for your answer on the island] {text}", flush=True)
        ok = overlay.confirm(text, seconds)
        print(f"  [{'approved' if ok else 'not approved'}]", flush=True)
        return ok
    return confirm


def run(goal: str, brain, options, real_env: dict, roots: list[str], home: str | None = None, sid: str | None = None,
        on_status=None, log=print, confirm=None) -> dict:
    """One task in a background desktop, with the island and its preview on the real screen. Returns the agent's result
    with "background": what happened on the real desktop's side (pictures sent to the island)."""
    from .overlay import Overlay
    home = home or os.path.expanduser("~")
    bg = Background(home=home).start()
    try:
        b = enter(bg).start()
        overlay = Overlay(env=real_env)        # the island on the real screen, not in the background desktop
        overlay.ready.wait(5)
        overlay.send(state="thinking", text="Working in the background. Your mouse and keyboard stay yours.", busy=True)
        from .agent import Agent
        from .rewind import Rewind
        sid = sid or time.strftime("%Y%m%d-%H%M%S") + "-bg"
        rw = Rewind(sid, [r for r in roots if os.path.isdir(r)])
        status = on_status or (lambda state, text="": None)

        def shown(state, text=""):
            status(state, text)
            if state != "idle":
                overlay.send(state=state, text=text)
        a = Agent(b, brain, home=home, launcher=launcher(bg), options=options, rewind=rw, on_status=shown,
                  on_confirm=confirm or island_confirm(overlay), on_say=lambda t: log("  [openview] " + t), allowed_roots=roots)
        overlay.on_stop = lambda: a.stop_event.set()
        prev = Preview(b, overlay)
        prev.start()
        try:
            r = a.run(goal, sid=sid)
        finally:
            island = dict(overlay.layout)            # how the island looked while it worked (tests: was the picture there?)
            prev.stop()
            text = r.get("summary") or r.get("status", "") if "r" in locals() else "Stopped."
            overlay.send(state="done" if "r" in locals() and str(r.get("status", "")).startswith("done") else "idle", text=text, busy=False)
            time.sleep(1.5)
            overlay.close()
            b.stop()
        r["background"] = {"previews": prev.sent, "display": f"tw-{bg.display}", "island_preview": island.get("preview")}
        return r
    finally:
        bg.stop()


def real_session_env() -> dict:
    """The environment of the user's own session, kept before this process moves into the background desktop: the
    island must still appear on the real screen."""
    return dict(os.environ)
