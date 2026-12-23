#!/bin/bash
# Run a command walled off from this computer's own files, for tests and evaluations.
#
#   scripts/contained.sh [--config DIR] [--see PATH]... -- COMMAND...      (--see: one more folder, read only)
#
# Inside there are: system programs (read only), this project (read only), eval/results and OpenView's own
# data folder. There are no other drives, no real home folder, no real trash, no system bus and no processes
# of the real desktop. On 16 December 2026 a test run without this wall reached the trash of a real drive:
# KDE's file manager shows the trash of every mounted drive, whatever HOME is set to.
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
DATA=${TANDEM_REAL_DATA:-$HOME/.local/share}/tandem
CONF=
SEE=()
while :; do case "${1:-}" in
  --config) CONF=$(readlink -f "$2"); shift 2;;
  --see) to=$2; [ -L "$2" ] && case "$2" in "$ROOT"/*) to=$(readlink -f "$2");; esac      # a link inside the project is there already, its target is not
         SEE+=(--ro-bind "$(readlink -f "$2")" "$to"); shift 2;;
  *) break;;
esac; done
[ "${1:-}" = "--" ] && shift
[ $# -gt 0 ] || { echo "usage: $0 [--config DIR] [--see PATH]... -- COMMAND..."; exit 2; }
mkdir -p "$DATA" "$ROOT/eval/results"
args=(--unshare-user --unshare-pid --unshare-ipc --unshare-uts --die-with-parent
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/bin /sbin --symlink usr/lib /lib --symlink usr/lib /lib64
  --ro-bind /etc /etc --ro-bind-try /opt /opt --ro-bind-try /var/cache/fontconfig /var/cache/fontconfig
  --dev /dev --proc /proc --ro-bind /sys /sys
  --tmpfs /run --ro-bind-try /run/systemd/resolve /run/systemd/resolve --dir /run/user/"$(id -u)"
  --tmpfs /tmp --dir /tmp/.X11-unix --dir "$HOME" --dir "$HOME/.config"
  --ro-bind "$ROOT" "$ROOT" --bind "$ROOT/eval/results" "$ROOT/eval/results" --bind "$DATA" "$DATA"
  --setenv TANDEM_CONTAINED 1 --setenv TANDEM_MODELS "$DATA/models" --setenv ATSPI_DBUS_IMPLEMENTATION dbus-daemon --chdir "$ROOT"
  --unsetenv DISPLAY --unsetenv WAYLAND_DISPLAY --unsetenv DBUS_SESSION_BUS_ADDRESS --unsetenv XAUTHORITY)
# The window manager of a test desktop needs the graphics card, the programs in it draw without it (tandem/sandbox.py). On 16 and
# 22 December 2026 a card with 256 MB of address space ran out of it, with a game and several test desktops at the same time, and the
# whole computer froze: with little of it left, no test desktop is started. (One takes about 5 MB, measured.)
left=$(timeout 5 nvidia-smi -q -d MEMORY 2>/dev/null | awk '/BAR1/{f=1} f&&/Free/{print $3; exit}') || left=
if [ -n "$left" ] && [ "$left" -lt "${TANDEM_CARD_SPACE:-80}" ]; then
  echo "not started: the graphics card has only $left MB of address space left (is a game running?). A test desktop could freeze the computer now."; exit 3
fi
# TANDEM_NO_GPU=1: draws with the processor only (no screen share then: KWin needs the card for it)
[ -n "${TANDEM_NO_GPU:-}" ] || for d in /dev/dri /dev/nvidia*; do [ -e "$d" ] && args+=(--dev-bind "$d" "$d"); done   # drawing only; no keyboards, no sound
for l in .venv node/node_modules; do      # scripts/fast_disk.sh keeps them somewhere else, with a link here
  [ -L "$ROOT/$l" ] && args+=(--ro-bind "$(readlink -f "$ROOT/$l")" "$(readlink -f "$ROOT/$l")")
done
PY=$(readlink -f "$ROOT/.venv/bin/python" || true)
case "$PY" in "$HOME"/*) P=$(dirname "$(dirname "$PY")"); args+=(--ro-bind "$P" "$P");; esac
# python packages of this user (read only), when the virtual environment uses them
for d in "$HOME"/.local/lib/python3*/site-packages; do [ -d "$d" ] && args+=(--ro-bind "$d" "$d"); done
if [ -n "$CONF" ]; then
  args+=(--dir /tmp/config --ro-bind "$CONF/tandem/cloud.json" /tmp/config/tandem/cloud.json
         --ro-bind "$(readlink -f "$CONF/tandem/deepseek-key")" /tmp/config/tandem/deepseek-key --setenv XDG_CONFIG_HOME /tmp/config)
  # the other saved services (openview key --name), read only
  [ -d "$CONF/tandem/services" ] && args+=(--ro-bind "$CONF/tandem/services" /tmp/config/tandem/services)
fi
exec bwrap "${args[@]}" "${SEE[@]}" -- "$@"
