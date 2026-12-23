#!/usr/bin/env bash
# OpenView installer for Linux. Run it from the repo folder:   bash scripts/install.sh
# Safe to run again: it only adds what is missing.
#   --yes          take the default answer to every question (no sudo without asking: system packages are skipped)
#   --no-models    do not download the voice and speech models now (they come on first use)
#   --autostart    start OpenView at login
#   --uninstall    remove the menu entry and the autostart entry (keeps settings, keys and the .venv)
set -u
cd "$(dirname "$0")/.." || exit 1
ROOT=$(pwd)
YES=0; MODELS=1; AUTO=0
for a in "$@"; do
  case "$a" in
    --yes) YES=1 ;;
    --no-models) MODELS=0 ;;
    --autostart) AUTO=1 ;;
    --uninstall)
      rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/org.tandem.Tandem.desktop" \
            "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/org.tandem.Tandem.desktop"
      echo "OpenView removed from the app menu and from login. Settings and keys stay in ~/.config/tandem; delete that folder to remove them too."
      exit 0 ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "unknown option $a"; exit 2 ;;
  esac
done

bold=$(tput bold 2>/dev/null || true); dim=$(tput dim 2>/dev/null || true); off=$(tput sgr0 2>/dev/null || true)
step() { printf '\n%s==> %s%s\n' "$bold" "$1" "$off"; }
ok()   { printf '  \342\234\223 %s\n' "$1"; }
miss() { printf '  \342\234\227 %s\n' "$1"; }
ask()  { # ask "question" default(y/n)
  if [ "$YES" = 1 ]; then [ "$2" = y ]; return; fi
  local d=$([ "$2" = y ] && echo "Y/n" || echo "y/N"); read -r -p "  $1 [$d] " r
  r=${r:-$2}; [[ "$r" =~ ^[Yy] ]]
}

# ---------- 1. system parts ----------
step "Checking this computer"
PY=$(command -v python3 || true)
if [ -z "$PY" ] || ! "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
  miss "Python 3.12 or newer"; NEED_PY=1
else ok "Python $("$PY" -c 'import platform; print(platform.python_version())')"; NEED_PY=0; fi
[ "${XDG_SESSION_TYPE:-}" = wayland ] && ok "Wayland session" || echo "  ${dim}! not a Wayland session: OpenView also works on X11, with fewer tests behind it${off}"
case "${XDG_CURRENT_DESKTOP:-}" in *KDE*) ok "KDE Plasma" ;; *) echo "  ${dim}! not KDE Plasma: on Wayland only KDE Plasma 6 is supported${off}" ;; esac

missing=()
gi_has() { "$PY" - "$@" <<'EOF' 2>/dev/null
import sys, gi
ns, v = sys.argv[1], sys.argv[2]
gi.require_version(ns, v)
__import__("gi.repository", fromlist=[ns])
EOF
}
check() { # check "label" key test...
  local label=$1 key=$2; shift 2
  if "$@"; then ok "$label"; else miss "$label"; missing+=("$key"); fi
}
py_ok() { "$PY" -c "$1" >/dev/null 2>&1; }
check "Python GObject"            gobject   py_ok 'import gi' 
check "GTK 3 (the island)"        gtk3      gi_has Gtk 3.0
check "GTK 4 + libadwaita (windows)" adw    gi_has Adw 1
check "gtk-layer-shell"           layer     gi_has GtkLayerShell 0.1
check "GStreamer PipeWire"        gstpw     py_ok 'import gi, sys; gi.require_version("Gst","1.0"); from gi.repository import Gst; Gst.init(None); sys.exit(Gst.ElementFactory.find("pipewiresrc") is None)' 
check "accessibility (at-spi)"    atspi     gi_has Atspi 2.0
check "screen-share portal (KDE)" portal    test -e /usr/share/xdg-desktop-portal/portals/kde.portal
has() { command -v "$1" >/dev/null 2>&1; }
check "microphone tools (pw-record)" pw     has pw-record
check "ffmpeg"                    ffmpeg    has ffmpeg
check "Node.js + npm (the voice)" node      has npm

if [ ${#missing[@]} -gt 0 ] || [ "$NEED_PY" = 1 ]; then
  declare -A ARCH=( [gobject]=python-gobject [gtk3]=gtk3 [adw]="gtk4 libadwaita" [layer]=gtk-layer-shell [gstpw]=gst-plugin-pipewire
                    [atspi]=at-spi2-core [portal]=xdg-desktop-portal-kde [pw]=pipewire [ffmpeg]=ffmpeg [node]="nodejs npm" )
  declare -A DEB=( [gobject]=python3-gi [gtk3]=gir1.2-gtk-3.0 [adw]="gir1.2-gtk-4.0 gir1.2-adw-1" [layer]=gir1.2-gtklayershell-0.1
                   [gstpw]=gstreamer1.0-pipewire [atspi]="at-spi2-core gir1.2-atspi-2.0" [portal]=xdg-desktop-portal-kde [pw]=pipewire-bin
                   [ffmpeg]=ffmpeg [node]="nodejs npm" )
  declare -A RPM=( [gobject]=python3-gobject [gtk3]=gtk3 [adw]="gtk4 libadwaita" [layer]=gtk-layer-shell [gstpw]=pipewire-gstreamer
                   [atspi]=at-spi2-core [portal]=xdg-desktop-portal-kde [pw]=pipewire-utils [ffmpeg]=ffmpeg-free [node]="nodejs npm" )
  pkgs=""; cmd=""
  if command -v pacman >/dev/null; then for k in "${missing[@]}"; do pkgs+=" ${ARCH[$k]}"; done; [ "$NEED_PY" = 1 ] && pkgs+=" python"; cmd="sudo pacman -S --needed$pkgs"
  elif command -v apt-get >/dev/null; then for k in "${missing[@]}"; do pkgs+=" ${DEB[$k]}"; done; [ "$NEED_PY" = 1 ] && pkgs+=" python3"; cmd="sudo apt-get install -y$pkgs python3-venv"
  elif command -v dnf >/dev/null; then for k in "${missing[@]}"; do pkgs+=" ${RPM[$k]}"; done; [ "$NEED_PY" = 1 ] && pkgs+=" python3"; cmd="sudo dnf install -y$pkgs"
  fi
  if [ -n "$cmd" ]; then
    echo; echo "  Missing system parts can be installed with:"; echo "    $cmd"
    if [ "$YES" = 0 ] && ask "Run that now? (asks for your password)" n; then $cmd || echo "  The install failed; OpenView may still start with fewer features."
    else echo "  ${dim}Skipped. Run it yourself, then run this installer again.${off}"; fi
  else
    echo "  Install the missing parts with your package manager, then run this installer again."
  fi
  PY=$(command -v python3 || true)
  [ -z "$PY" ] && { echo "Python is needed. Stopping."; exit 1; }
fi

# ---------- 2. OpenView itself ----------
step "Installing OpenView into .venv"
FAST=$(bash scripts/fast_disk.sh --where)      # this folder is on a slow disk: the packages go into your home folder, with a link here
[ -n "$FAST" ] && echo "  ${dim}This folder is on a slow disk, so the packages go to $FAST.${off}"
if [ -n "$FAST" ] && [ ! -e .venv ]; then mkdir -p "$FAST"; "$PY" -m venv --system-site-packages "$FAST/venv" && ln -s "$FAST/venv" .venv; fi
[ -x .venv/bin/python ] || "$PY" -m venv --system-site-packages .venv || { echo "Could not make .venv (on Debian/Ubuntu: sudo apt install python3-venv)"; exit 1; }
if command -v uv >/dev/null; then INST=(uv pip install --python .venv/bin/python -q); else INST=(.venv/bin/python -m pip install -q); fi
"${INST[@]}" -e '.[voice,phone,claude,live]' || "${INST[@]}" -e '.[phone]' || { echo "pip could not install OpenView"; exit 1; }
ok "Python parts"
if command -v npm >/dev/null; then
  if [ -d node/node_modules/kokoro-js ]; then ok "voice (kokoro-js) already there"
  else (cd node && npm install --no-audit --no-fund --silent) && ok "voice (kokoro-js)" || miss "voice: npm install failed; OpenView will only write"; fi
fi
[ -n "$FAST" ] && bash scripts/fast_disk.sh    # what was there before, and the voice, which npm puts here

# ---------- 3. models used on this computer ----------
if [ "$MODELS" = 1 ] && ask "Download the speech models now (about 440 MB, once)? Otherwise they come on first use." y; then
  step "Downloading speech models"
  .venv/bin/python -c 'from tandem.speech import fetch; fetch("quick")' && ok "listening (NVIDIA Parakeet, 131 MB)" || miss "listening model (will retry on first use)"
  if [ -d node/node_modules/kokoro-js ]; then
    (cd node && timeout 900 node -e 'import("kokoro-js").then(async ({KokoroTTS}) => { await KokoroTTS.from_pretrained("onnx-community/Kokoro-82M-v1.0-ONNX", {dtype: "fp32", device: "cpu"}); })') >/dev/null 2>&1 \
      && ok "speaking (Kokoro)" || miss "speaking model (will retry on first use)"
  fi
fi

# ---------- 4. the app menu ----------
step "Adding OpenView to the app menu"
if [ "$AUTO" = 1 ] || { [ "$YES" = 0 ] && ask "Start OpenView when you log in?" n; }; then
  .venv/bin/python -m tandem.cli install-app --autostart
else
  .venv/bin/python -m tandem.cli install-app
fi
mkdir -p "$HOME/.local/bin" && ln -sf "$ROOT/.venv/bin/openview" "$HOME/.local/bin/openview" 2>/dev/null && ok "command: openview (in ~/.local/bin)"

# ---------- 5. what is left ----------
step "Final check"
.venv/bin/python -m tandem.cli doctor 2>/dev/null | sed 's/^/  /' | tail -n 25
echo
echo "${bold}Done.${off} Open ${bold}OpenView${off} from the app menu. The first start walks you through the model, microphone and voice."
if [ "$YES" = 0 ] && [ -n "${WAYLAND_DISPLAY:-${DISPLAY:-}}" ] && ask "Open it now?" y; then
  setsid .venv/bin/python -m tandem.cli app >/dev/null 2>&1 < /dev/null &
fi
