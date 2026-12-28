"""Install dist/OpenView-Setup.exe as a user would, use it, install it again over the running one, and take it off again.

    python packaging/windows/try_it.py dist\\OpenView-Setup.exe

For test computers: it installs into and removes from the account it runs in, and refuses if OpenView is installed there already."""
import json
import os
import subprocess
import sys
import tempfile
import time
import winreg
from pathlib import Path

setup = Path(sys.argv[1]).resolve()
local, roaming = Path(os.environ["LOCALAPPDATA"]), Path(os.environ["APPDATA"])
top, menu = local / "Programs/OpenView", roaming / "Microsoft/Windows/Start Menu/Programs/OpenView.lnk"
if top.exists():
    sys.exit(f"OpenView is installed here already: {top}")
base = Path(tempfile.mkdtemp(prefix="openview-try-"))
env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")} | {"APPDATA": str(base / "roaming"), "LOCALAPPDATA": str(base / "local"), "TANDEM_DATA": str(base / "data"), "PYTHONUTF8": "1"}
conf, log = base / "roaming/Tandem/settings.json", base / "data/app.log"
bad = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name, extra if not cond else "", flush=True)
    if not cond:
        bad.append(name)
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::error title=installer::FAIL {name} {str(extra)[-400:]}", flush=True)


def wait(what, seconds):
    t0 = time.time()
    while time.time() - t0 < seconds and not what():
        time.sleep(0.3)
    return what()


def install(name):
    note, t0 = base / f"{name}.txt", time.time()
    code = subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={note}"], env=env, timeout=600).returncode
    print(f"   {name}: {time.time() - t0:.0f} s")
    return code, note.read_text(encoding="utf-8", errors="replace")[-1500:] if note.exists() else ""


def openview(*args, quiet=False):
    exe = top / "python" / ("pythonw.exe" if quiet else "python.exe")
    if quiet:
        return subprocess.Popen([str(exe), "-m", "tandem.cli", *args], env=env, cwd=top)
    return subprocess.run([str(exe), "-m", "tandem.cli", *args], env=env, cwd=top, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)


def said():
    return log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""


code, note = install("install")
check("it installs without questions and without an administrator", code == 0 and (top / "python/pythonw.exe").exists(), (code, note))
check("it is in the Start menu", menu.exists() and (menu.parent / "OpenView settings.lnk").exists())
r = openview("doctor")
print("\n".join("   " + x for x in r.stdout.splitlines()))
check("its own check runs", "Ready" in r.stdout or "to fix" in r.stdout, r.stdout[-600:] + r.stderr[-900:])
code = ("import tkinter, onnxruntime, sounddevice, cryptography, segno, anthropic, google.genai, comtypes, numpy, PIL, ssl, tandem.ui_tk, tandem.overlay_tk; "
        "from tandem import app; assert app.ICONS.joinpath('openview.ico').exists(); print('all there')")
t0 = time.time()
r = subprocess.run([str(top / "python/python.exe"), "-c", code], env=env, cwd=top, capture_output=True, text=True, timeout=600)
print(f"   every part loaded after {time.time() - t0:.0f} s")
check("everything it needs came with it", "all there" in r.stdout, r.stderr[-900:])
conf.parent.mkdir(parents=True)
conf.write_text(json.dumps({"model": "none", "speak": False, "browser": "separate", "welcomed": True, "start_at_login": False}))
t0 = time.time()
openview("app", quiet=True)
check("it starts and gets ready", wait(lambda: "Ready." in said(), 120), said()[-1500:])
print(f"   ready after {time.time() - t0:.1f} s")
code, note = install("again, while it runs")
check("a new version can be installed over the running one", code == 0 and (top / "python/pythonw.exe").exists(), (code, note))
r = openview("quit")
check("the running one was closed for it", "not running" in r.stdout, r.stdout + r.stderr)
with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
    winreg.SetValueEx(k, "OpenView", 0, winreg.REG_SZ, "test")
r = subprocess.run([str(next(top.glob("unins*.exe"))), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], env=env, timeout=300)
check("it uninstalls, and nothing stays in its folder", wait(lambda: not top.exists(), 40), [str(p) for p in top.rglob("*")][:5] if top.exists() else "")
check("the Start menu is clean again", not menu.exists())
with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
    try:
        winreg.QueryValueEx(k, "OpenView")
        check("it does not start at sign-in any more", False)
    except FileNotFoundError:
        check("it does not start at sign-in any more", True)
check("settings are kept", conf.exists())
print("ALL PASS" if not bad else f"{len(bad)} FAILED: {bad}")
sys.exit(bool(bad))
