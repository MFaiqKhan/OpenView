"""Makes dist/OpenView-Setup.exe: one file, no administrator, no Python needed on the computer it is installed on.

    python packaging/windows/build.py [--folder-only]      needs uv, and Inno Setup 6 (iscc) for the last step

It puts a Python of its own (python-build-standalone, which may be moved to any folder) and OpenView with its packages into
build/windows/OpenView, and lets Inno Setup pack that. The folder can also be made on Linux; iscc is a Windows program."""
import compileall
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = Path(os.environ.get("OPENVIEW_BUILD") or ROOT / "build") / "windows"
TOP = WORK / "OpenView"
PY = "3.12"
URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/20260414/"
       "cpython-3.12.13%2B20260414-x86_64-pc-windows-msvc-install_only_stripped.tar.gz")
SHA256 = "d785d2e901a8194dcdb8c23c2b37a46ed84fdc04e87398dc5b832644330de71e"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
NOT_NEEDED = ("Lib/test", "Lib/idlelib", "Lib/turtledemo", "Lib/ensurepip", "Lib/lib2to3", "include", "libs", "Lib/site-packages/bin", "Scripts",
              "Lib/site-packages/numpy/tests", "Lib/EXTERNALLY-MANAGED")


def run(*args, **more):
    print("+", *args, flush=True)
    return subprocess.run([str(a) for a in args], check=True, **more)


def python() -> Path:
    """Our own copy of Python for Windows, as python/ in the program's folder: always the same one, checked by its fingerprint."""
    kept = WORK / URL.rsplit("/", 1)[1].replace("%2B", "+")
    if not kept.exists() or hashlib.sha256(kept.read_bytes()).hexdigest() != SHA256:
        with urllib.request.urlopen(URL, timeout=60) as r:
            got = r.read()
        if hashlib.sha256(got).hexdigest() != SHA256:
            sys.exit("The Python that was downloaded is not the expected one.")
        kept.write_bytes(got)
    with tarfile.open(kept) as tar:
        tar.extractall(TOP, filter="data")
    return TOP / "python"


def main():
    if TOP.exists():
        shutil.rmtree(TOP)              # what an earlier run of this script made
    TOP.mkdir(parents=True)
    py = python()
    site = py / "Lib/site-packages"
    run("uv", "pip", "install", "-q", "--target", site, "--python-platform", "x86_64-pc-windows-msvc", "--python-version", PY, "--only-binary", ":all:",
        "--no-binary", "tandem-desktop", ".[voice,phone,claude,live]", cwd=ROOT)       # a full Windows path before the [ could be misread
    for name in NOT_NEEDED:
        p = py / name
        shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)
    if not (site / "tandem/app.py").exists() or not (py / "pythonw.exe").exists():
        sys.exit("The folder is not complete.")
    for name in ("LICENSE", "README.md"):
        shutil.copy(ROOT / name, TOP)
    if sys.version_info[:2] == (3, 12):              # compiled files count only for the Python that made them; without them the first start is slower
        compileall.compile_dir(py / "Lib", quiet=2, workers=2, stripdir=str(TOP), invalidation_mode=__import__("py_compile").PycInvalidationMode.UNCHECKED_HASH)
    size = sum(f.stat().st_size for f in TOP.rglob("*") if f.is_file())
    print(f"{TOP}: {size / 1e6:.0f} MB", flush=True)
    if "--folder-only" in sys.argv:
        return
    places = [Path(os.environ[d]) / sub for d, sub in (("ProgramFiles(x86)", ""), ("ProgramFiles", ""), ("LOCALAPPDATA", "Programs")) if os.environ.get(d)]
    iscc = shutil.which("iscc") or next((p for d in places if (p := d / "Inno Setup 6/ISCC.exe").exists()), None)
    if not iscc:
        sys.exit("Inno Setup 6 (iscc) is missing: choco install innosetup, or https://jrsoftware.org/isdl.php")
    run(iscc, "/Q", f"/DVersion={VERSION}", f"/DFrom={TOP}", f"/O{ROOT / 'dist'}", ROOT / "packaging/windows/openview.iss")
    out = ROOT / "dist/OpenView-Setup.exe"
    print(f"{out}: {out.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":           # Windows starts the helpers of compileall by loading this file again
    try:
        main()
    except (Exception, SystemExit) as e:
        if os.environ.get("GITHUB_ACTIONS") and str(e) not in ("", "0", "None"):
            print(f"::error title=build::{type(e).__name__}: {str(e)[-600:]}", flush=True)
        raise
