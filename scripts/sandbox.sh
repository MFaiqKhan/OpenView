#!/bin/bash
# headless sandbox: private dbus + runtime dir, virtual kwin, rootful Xwayland, own a11y bus
set -u
B=${1:-}; DISP=${2:-47}
case "$B" in /*) ;; *) echo "usage: dbus-run-session -- $0 /absolute/new/folder [number]"; exit 2;; esac
case "${DBUS_SESSION_BUS_ADDRESS:-}" in ""|*/run/user/*) echo "refusing: start it with dbus-run-session, not on your own session bus"; exit 2;; esac
export HOME=$B/home XDG_CONFIG_HOME=$B/home/.config XDG_DATA_HOME=$B/home/.local/share XDG_CACHE_HOME=$B/home/.cache
export XDG_RUNTIME_DIR=$B/run; mkdir -p $XDG_RUNTIME_DIR $HOME; chmod 700 $XDG_RUNTIME_DIR
case "$XDG_RUNTIME_DIR" in /run/user/*) echo "refusing host runtime dir"; exit 1;; esac
unset DISPLAY WAYLAND_DISPLAY
kwin_wayland --virtual --no-lockscreen --socket tbx-$DISP --width 1280 --height 800 >$B/kwin.log 2>&1 &
for i in $(seq 1 50); do [ -S $XDG_RUNTIME_DIR/tbx-$DISP ] && break; sleep 0.1; done
WAYLAND_DISPLAY=tbx-$DISP Xwayland :$DISP -shm -geometry 1280x800 -noreset >$B/xw.log 2>&1 &
for i in $(seq 1 50); do [ -S /tmp/.X11-unix/X$DISP ] && break; sleep 0.1; done
# what the bus starts by itself (the desktop portal, the key store) must know the screen, or it quits with an error, again and again
dbus-update-activation-environment DISPLAY=:$DISP XDG_SESSION_TYPE=x11 XDG_RUNTIME_DIR HOME XDG_DATA_HOME XDG_CONFIG_HOME XDG_CACHE_HOME 2>/dev/null
/usr/lib/at-spi-bus-launcher --launch-immediately >$B/atspi.log 2>&1 &
for i in $(seq 1 50); do gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus --method org.a11y.Bus.GetAddress >/dev/null 2>&1 && break; sleep 0.1; done
gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus --method org.freedesktop.DBus.Properties.Set org.a11y.Status IsEnabled "<true>" >/dev/null
/usr/lib/at-spi2-registryd >$B/reg.log 2>&1 &
sleep 0.5
{ echo "DBUS_SESSION_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS"; echo "XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR"; echo "DISPLAY=:$DISP"; echo "HOME=$HOME";
  echo "A11Y=$(gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus --method org.a11y.Bus.GetAddress)"; } > $B/env
echo ready
wait
