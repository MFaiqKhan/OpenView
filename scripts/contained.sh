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
  --see) SEE+=(--ro-bind "$(readlink -f "$2")" "$2"); shift 2;;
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
for d in /dev/dri /dev/nvidia*; do [ -e "$d" ] && args+=(--dev-bind "$d" "$d"); done   # drawing only; no keyboards, no sound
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
