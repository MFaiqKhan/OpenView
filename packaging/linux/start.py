"""What /usr/bin/openview runs. The package brings OpenView itself; its Python parts from PyPI (and the voice from npm) belong to one user and
come at the first start, into ~/.local/share/tandem/runtime. They are made again by themselves when OpenView or the system's Python was updated.

    openview --prepare      only that first step, in the terminal"""
import hashlib
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent                    # /usr/lib/openview
DATA = Path(os.environ.get("TANDEM_DATA") or Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "tandem")
RUNTIME, NODE = DATA / "runtime", DATA / "node"
NEEDS = HERE / "requirements.txt"
KEY = f"py{sys.version_info[0]}.{sys.version_info[1]}-" + hashlib.sha256(NEEDS.read_bytes()).hexdigest()[:10]
VENV = RUNTIME / KEY
PY = VENV / "bin/python"
DONE = VENV / "complete"


def prepare(say):
    """say(words, part of the whole). OSError with something a person can read when it does not work."""
    def run(*args, cwd=None):
        r = subprocess.run([str(a) for a in args], capture_output=True, text=True, errors="replace", cwd=cwd, stdin=subprocess.DEVNULL)
        if r.returncode:
            lines = [x for x in (r.stderr + r.stdout).splitlines() if x.strip()]
            raise OSError("\n".join(lines[-4:]) or f"{args[0]} ended with {r.returncode}")
    free = shutil.disk_usage(next(p for p in (DATA, *DATA.parents) if p.exists())).free
    if free < 1.5e9:
        raise OSError(f"OpenView needs about 1.5 GB in your home folder, and {free / 1e9:.1f} GB are free.")
    say("Making a place for it…", 0.05)
    RUNTIME.mkdir(parents=True, exist_ok=True)
    if VENV.exists():
        shutil.rmtree(VENV)                               # half made
    run(sys.executable, "-m", "venv", "--system-site-packages", VENV)
    say("Fetching its Python parts (about 150 MB)…", 0.15)
    run(PY, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--prefer-binary", "-r", NEEDS)
    site = next((VENV / "lib").glob("python*/site-packages"))
    (site / "openview.pth").write_text(f"{HERE}\n", encoding="utf-8")
    if shutil.which("npm"):
        say("Fetching its voice…", 0.6)
        NODE.mkdir(parents=True, exist_ok=True)
        for name in ("package.json", "package-lock.json", "kokoro_server.mjs"):
            shutil.copy(HERE / "node" / name, NODE)
        try:
            run("npm", "ci", "--no-audit", "--no-fund", "--silent", cwd=NODE)
        except OSError as e:
            print(f"The voice could not be fetched, so OpenView writes its answers: {e}", file=sys.stderr)
    DONE.write_text(KEY, encoding="utf-8")
    for old in RUNTIME.iterdir():                         # made by this file for an earlier version
        if old != VENV and old.name.startswith("py") and old.is_dir():
            shutil.rmtree(old, ignore_errors=True)
    say("Ready.", 1.0)


def in_window() -> bool:
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    if not Gtk.init_check(None)[0]:
        raise OSError("no screen")
    GLib.set_prgname("org.tandem.Tandem")
    w = Gtk.Window(title="OpenView", resizable=False, icon_name="org.tandem.Tandem", border_width=24)
    box, words, bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14), Gtk.Label(xalign=0, wrap=True, max_width_chars=52), Gtk.ProgressBar()
    head = Gtk.Label(label="<b>Setting up OpenView, once</b>", use_markup=True, xalign=0)
    note = Gtk.Label(label="This takes a few minutes. Nothing is installed outside your home folder.", xalign=0, wrap=True, max_width_chars=52)
    again = Gtk.Button(label="Try again", halign=Gtk.Align.END, no_show_all=True)
    for x in (head, words, bar, note, again):
        box.pack_start(x, False, False, 0)
    w.add(box)
    ok, at = [False], [0.0]

    def say(text, part):
        at[0] = part
        words.set_text(text)
        bar.set_fraction(part)

    def failed(why):
        words.set_text(f"That did not work:\n{why}")
        again.show()

    def go(*_):
        again.hide()

        def work():
            try:
                prepare(lambda *a: GLib.idle_add(lambda: say(*a)))
                ok[0] = True
                GLib.idle_add(w.destroy)
            except (OSError, StopIteration) as e:
                GLib.idle_add(failed, str(e))
        threading.Thread(target=work, daemon=True).start()

    def creep():                     # downloads tell nothing; the bar shows that it is still alive
        if at[0] and bar.get_fraction() < min(0.97, at[0] + 0.4):
            bar.set_fraction(bar.get_fraction() + 0.002)
        return True
    GLib.timeout_add(600, creep)
    again.connect("clicked", go)
    w.connect("destroy", Gtk.main_quit)
    w.show_all()
    go()
    Gtk.main()
    return ok[0]


def main():
    args = sys.argv[1:]
    if not DONE.exists():
        ready = False
        if not sys.stdout.isatty() and args != ["--prepare"]:
            try:
                ready = in_window()
                if not ready:
                    return 1                              # closed
            except (ImportError, ValueError, OSError):
                pass
        if not ready:
            try:
                prepare(lambda text, part: print(text, file=sys.stderr, flush=True))
            except OSError as e:
                print(f"OpenView could not be set up: {e}", file=sys.stderr)
                return 1
    if args == ["--prepare"]:
        return 0
    os.execv(PY, [str(PY), "-P", "-m", "tandem.cli", *(args or ["app"])])         # -P: not a folder called tandem that lies where the user is


sys.exit(main())
