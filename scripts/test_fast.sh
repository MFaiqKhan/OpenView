#!/bin/bash
# all offline tests in four parts at the same time (the big file is split by its classes): scripts/test_fast.sh [folder for the logs]
# PARTS=2: fewer at a time, when the computer has other work or little memory left
cd "$(dirname "$0")/.."; out=${1:-$(mktemp -d)}; mkdir -p "$out"
{ grep -oE '^class \w+Test\w*' tests/test_offline.py | sed 's/class /tests\/test_offline.py::/' | xargs -n 6 | tr ' ' ','
  ls tests/test_*.py | grep -v test_offline; } |
  nice -n 15 xargs -P "${PARTS:-4}" -I{} bash -c 'f="'"$out"'/$(echo "{}" | md5sum | cut -c1-8).log"; .venv/bin/python -m pytest -q $(echo "{}" | tr , " ") > "$f" 2>&1 < /dev/null'
grep -h '^FAILED\|^ERROR' "$out"/*.log
grep -hoE '[0-9]+ (passed|failed|skipped|error)' "$out"/*.log | awk '{n[$2]+=$1} END {for (k in n) printf "%d %s  ", n[k], k; print ""}'
