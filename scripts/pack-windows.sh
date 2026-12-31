#!/bin/bash
# dist/tandem-windows.zip: what a Windows computer needs. Unpack it there and start scripts\start-windows.bat
cd "$(dirname "$0")/.." || exit 1
mkdir -p dist && rm -f dist/tandem-windows.zip
python3 - <<'P'
import pathlib, zipfile
keep = [p for d in ("tandem", "tests/windows_desktop.py", "tests/shopwindow.py", "tests/test_offline.py", "demo/live.py", "scripts/start-windows.bat", "node/kokoro_server.mjs",
                    "node/package.json", "node/package-lock.json", "pyproject.toml", "README.md", "docs/KNOWN_ISSUES.md", "LICENSE")
        for p in ([pathlib.Path(d)] if pathlib.Path(d).is_file() else sorted(pathlib.Path(d).rglob("*"))) if p.is_file() and "__pycache__" not in p.parts]
with zipfile.ZipFile("dist/tandem-windows.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for p in keep:
        z.write(p, f"tandem/{p.as_posix()}")
print(f"dist/tandem-windows.zip: {len(keep)} files")
P
