#!/bin/bash
# the part of try_it.sh that runs on the fresh system
set -u
bad=0
check() { local what=$1; shift; if "$@" >/tmp/said 2>&1; then echo "PASS $what"; else echo "FAIL $what"; tail -n 12 /tmp/said | sed 's/^/     /'; bad=$((bad+1)); fi; }
t0=$SECONDS
if command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive; apt-get update -qq >/dev/null
  check "the package installs with what it needs" apt-get install -y -qq /dist/OpenView-linux.deb
  apt-get install -y -qq xvfb xauth dbus-x11 desktop-file-utils procps >/dev/null 2>&1; off="apt-get remove -y -qq openview"
elif command -v dnf >/dev/null; then
  check "the package installs with what it needs" dnf install -y -q /dist/OpenView-linux.rpm
  dnf install -y -q xorg-x11-server-Xvfb xorg-x11-xauth dbus-daemon desktop-file-utils procps-ng >/dev/null 2>&1; off="dnf remove -y -q openview"
else
  pacman -Syu --noconfirm --quiet >/dev/null 2>&1
  check "the package installs with what it needs" pacman -U --noconfirm /dist/OpenView-linux-arch.pkg.tar.zst
  pacman -S --noconfirm --quiet xorg-server-xvfb xorg-xauth desktop-file-utils procps-ng >/dev/null 2>&1; off="pacman -R --noconfirm openview"
fi
echo "   installed after $((SECONDS-t0)) s"
check "the menu entry is right" desktop-file-validate /usr/share/applications/org.tandem.Tandem.desktop
useradd -m ann
as() { su ann -c "cd ~; export XDG_RUNTIME_DIR=/tmp/run-ann; mkdir -p -m 700 /tmp/run-ann; $1"; }
t0=$SECONDS
echo "   space for programs: $(df -h --output=avail / | tail -n1)"
# without a terminal: the small window appears, does its work and goes away; then the asked window opens
as 'xvfb-run -a dbus-run-session -- timeout -s INT 900 openview --version-of-nothing > ~/first.txt 2>&1 < /dev/null'
check "the first start prepares everything in its window" as 'ls ~/.local/share/tandem/runtime/*/complete'
echo "   first start: $((SECONDS-t0)) s, $(du -sm /home/ann/.local/share/tandem 2>/dev/null | cut -f1) MB"
bad_first=$(grep -c "could not be set up" /home/ann/first.txt); [ "$bad_first" = 0 ] || cat /home/ann/first.txt
check "nothing was written outside the user's own folder" test -z "$(find /usr/lib/openview -newer /usr/bin/openview -user ann)"
as 'openview doctor' 2>&1 | sed 's/^/   /'
check "all its parts load" as '$(ls -d ~/.local/share/tandem/runtime/py*)/bin/python -c "
import gi
for n, v in ((\"Gtk\", \"3.0\"), (\"GtkLayerShell\", \"0.1\"), (\"Atspi\", \"2.0\"), (\"Gst\", \"1.0\"), (\"GstApp\", \"1.0\")): gi.require_version(n, v)
from gi.repository import Atspi, Gst, GstApp, Gtk, GtkLayerShell
Gst.init(None)
assert Gst.ElementFactory.find(\"pipewiresrc\") and Gst.ElementFactory.find(\"appsink\") and Gst.ElementFactory.find(\"videoconvert\"), \"a GStreamer part is missing\"
import onnxruntime, cryptography, segno, anthropic, google.genai, numpy, PIL, tandem.session, tandem.backends.wayland
from tandem import app, input_watch
assert \"/usr/bin/openview app\" in app.desktop_entry()
assert str(input_watch.build()).startswith(\"/usr/lib/openview\")"'
check "its keyboard helper runs here" sh -c 'ldd /usr/lib/openview/tandem/native/idle_watch | tee /dev/stderr | grep -vq "not found"'
for w in settings welcome add-service; do
  as "xvfb-run -a dbus-run-session -- timeout -s TERM 12 openview $w > ~/w.txt 2>&1 < /dev/null; echo \$? > ~/code.txt"
  check "the $w window opens" sh -c "cat /home/ann/w.txt; test \"\$(cat /home/ann/code.txt)\" = 124 && ! grep -q Traceback /home/ann/w.txt"
done
if command -v npm >/dev/null; then check "the voice is there" test -d /home/ann/.local/share/tandem/node/node_modules/kokoro-js; else echo "   no npm here: OpenView writes instead of speaking"; fi
check "a second start is quick" as 'timeout 15 openview quit'
check "it can be removed" $off
check "and is gone" test ! -e /usr/lib/openview -a ! -e /usr/bin/openview
[ "$bad" = 0 ] && echo "ALL PASS" || echo "$bad FAILED"
exit "$bad"
