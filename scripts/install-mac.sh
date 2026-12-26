#!/bin/bash
# OpenView installer for the Mac (macOS 14 or newer). Run it from the repo folder:   bash scripts/install-mac.sh
# Safe to run again: it only adds what is missing. It never asks for your password and changes nothing outside this folder and ~/Applications.
#   --autostart    start OpenView at login
#   --uninstall    remove the app and the login entry (keeps settings, keys and the .venv)
set -eu
cd "$(dirname "$0")/.."
auto=""
for a in "$@"; do
  case "$a" in
    --autostart) auto=--autostart ;;
    --uninstall)
      rm -rf "$HOME/Applications/OpenView.app"
      rm -f "$HOME/Library/LaunchAgents/org.tandem.OpenView.plist"
      echo "OpenView removed. Settings and keys stay in ~/Library/Application Support/OpenView; delete that folder to remove them too."
      exit 0 ;;
    -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
    *) echo "unknown option $a"; exit 2 ;;
  esac
done
py=""
for p in python3.14 python3.13 python3.12 python3; do
  if command -v "$p" >/dev/null && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then py=$p; break; fi
done
if [ -z "$py" ]; then
  echo "OpenView needs Python 3.12 or newer: https://www.python.org/downloads/macos/ (or: brew install python). Then run this again."
  exit 1
fi
echo "==> Installing OpenView's packages into $(pwd)/.venv (about a minute)"
[ -d .venv ] || "$py" -m venv .venv
.venv/bin/python -m pip install -q --upgrade pip
if .venv/bin/python -m pip install -q --dry-run --no-deps --only-binary :all: "onnxruntime>=1.20" >/dev/null 2>&1; then
  .venv/bin/python -m pip install -q -e ".[voice,phone,claude,live]"
else
  echo "    There is no listening model for this Mac and this Python yet (Intel Macs, or a very new Python). OpenView works with typed tasks."
  .venv/bin/python -m pip install -q -e ".[phone,claude,live]"
fi
if command -v npm >/dev/null; then
  echo "==> OpenView's own voice"
  (cd node && npm install --silent --no-audit --no-fund) || echo "    That did not work; the voice of macOS speaks instead."
else
  echo "    Without Node.js the voice of macOS speaks. For OpenView's own voice: install Node.js and run this again."
fi
.venv/bin/python -m tandem.cli install-app $auto
echo
echo "Open OpenView from ~/Applications (Cmd+Space, type OpenView). Its first window asks for the permissions macOS wants."
