#!/bin/bash
# Headless Wayland test desktop: private D-Bus, KWin, accessibility bus and desktop portals.
# Used to test the real-desktop backend (portal screen share + input) without the user's screen.
# The portal's consent dialog is pre-approved only in THIS session's own permission store.
set -u
B=${1:-}; N=${2:-71}; W=${3:-1280}; H=${4:-800}; SCREENS=${5:-1}
# Never against the user's own session: this script changes the session bus it runs on.
case "$B" in /*) ;; *) echo "usage: dbus-run-session -- $0 /absolute/new/folder [number]"; exit 2;; esac
case "${DBUS_SESSION_BUS_ADDRESS:-}" in ""|*/run/user/*) echo "refusing: start it with dbus-run-session, not on your own session bus"; exit 2;; esac
case "$N$SCREENS" in *[!0-9]*) echo "the second and the fifth argument are numbers"; exit 2;; esac
mkdir -p "$B" || exit 2
export HOME=$B/home XDG_CONFIG_HOME=$B/home/.config XDG_DATA_HOME=$B/home/.local/share XDG_CACHE_HOME=$B/home/.cache
export XDG_RUNTIME_DIR=$B/run; mkdir -p "$XDG_RUNTIME_DIR" "$HOME"; chmod 700 "$XDG_RUNTIME_DIR"
case "$XDG_RUNTIME_DIR" in /run/user/*) echo "refusing host runtime dir"; exit 1;; esac
unset DISPLAY WAYLAND_DISPLAY NO_AT_BRIDGE
export QT_LOGGING_RULES="xdp*=true;xdg-desktop-portal-kde*=true;kf.*=false" QT_FORCE_STDERR_LOGGING=1 KWIN_WAYLAND_NO_PERMISSION_CHECKS=1
export XDG_CURRENT_DESKTOP=KDE XDG_SESSION_TYPE=wayland KDE_FULL_SESSION=true KDE_SESSION_VERSION=6
pipewire >"$B/pipewire.log" 2>&1 &
sleep 0.3
wireplumber >"$B/wireplumber.log" 2>&1 &
kwin_wayland --virtual --no-lockscreen --socket tw-$N --width $W --height $H --output-count $SCREENS >"$B/kwin.log" 2>&1 &
for i in $(seq 1 80); do [ -S "$XDG_RUNTIME_DIR/tw-$N" ] && break; sleep 0.1; done
export WAYLAND_DISPLAY=tw-$N
dbus-update-activation-environment WAYLAND_DISPLAY XDG_RUNTIME_DIR XDG_CURRENT_DESKTOP XDG_SESSION_TYPE KDE_FULL_SESSION KDE_SESSION_VERSION HOME XDG_DATA_HOME XDG_CONFIG_HOME XDG_CACHE_HOME 2>/dev/null
for id in remote-desktop screencast; do
  gdbus call --session --dest org.freedesktop.impl.portal.PermissionStore --object-path /org/freedesktop/impl/portal/PermissionStore \
    --method org.freedesktop.impl.portal.PermissionStore.SetPermission kde-authorized true $id org.tandem.Tandem "['yes']" >/dev/null
done
/usr/lib/at-spi-bus-launcher --launch-immediately >"$B/atspi.log" 2>&1 &
for i in $(seq 1 50); do gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus --method org.a11y.Bus.GetAddress >/dev/null 2>&1 && break; sleep 0.1; done
gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus --method org.freedesktop.DBus.Properties.Set org.a11y.Status IsEnabled "<true>" >/dev/null
/usr/lib/at-spi2-registryd >"$B/reg.log" 2>&1 &
sleep 0.5
{ echo "DBUS_SESSION_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS"; echo "XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR"; echo "WAYLAND_DISPLAY=$WAYLAND_DISPLAY"; echo "HOME=$HOME";
  echo "A11Y=$(gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus --method org.a11y.Bus.GetAddress)"; } > "$B/env"
echo ready
wait
