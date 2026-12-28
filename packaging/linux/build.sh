#!/bin/bash
# Makes dist/OpenView-linux.deb, dist/OpenView-linux.rpm and dist/OpenView-linux-arch.pkg.tar.zst. Needs docker (nfpm and a C compiler come from there).
set -eu
cd "$(dirname "$0")/../.."
VERSION=$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')
STAGE=$(mktemp -d "${TMPDIR:-/tmp}/openview-package.XXXXXX")
lib=$STAGE/lib; mkdir -p "$lib/node" "$lib/scripts" dist
cp -r tandem "$lib/"; find "$lib" -name __pycache__ -prune -exec rm -r {} +
cp packaging/linux/start.py "$lib/"; cp scripts/model-server.sh "$lib/scripts/"
cp node/kokoro_server.mjs node/package.json node/package-lock.json "$lib/node/"
python3 - "$lib/requirements.txt" <<'P'
import sys, tomllib
p = tomllib.load(open("pyproject.toml", "rb"))["project"]
extra = p["optional-dependencies"]
open(sys.argv[1], "w").write("\n".join([d for d in p["dependencies"]] + [d for e in ("voice", "phone", "claude", "live") for d in extra[e]]) + "\n")
P
cat > "$STAGE/org.tandem.Tandem.desktop" <<'D'
[Desktop Entry]
Type=Application
Name=OpenView
GenericName=Voice computer helper
Comment=Say "OpenView, ..." and it does it on your computer
Exec=/usr/bin/openview app
Icon=org.tandem.Tandem
Terminal=false
Categories=Utility;Accessibility;
Keywords=voice;assistant;agent;computer use;
StartupNotify=false
Actions=settings;

[Desktop Action settings]
Name=OpenView settings
Exec=/usr/bin/openview settings
D
# the small helper that notices the keyboard, so that nobody needs a compiler; Ubuntu 24.04 is the oldest system OpenView's Python runs on
made=${XDG_CACHE_HOME:-$HOME/.cache}/openview-build/idle_watch-$(cat tandem/native/* | sha256sum | cut -c1-12)
if [ ! -x "$made" ]; then
  mkdir -p "$(dirname "$made")"
  docker run --rm -v "$lib/tandem/native:/n" ubuntu:24.04 sh -ec '
    apt-get update -qq >/dev/null; DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends gcc libc6-dev libwayland-dev libwayland-bin pkg-config >/dev/null 2>&1
    cd /tmp; wayland-scanner client-header /n/ext-idle-notify-v1.xml ext-idle-notify-v1-client-protocol.h; wayland-scanner private-code /n/ext-idle-notify-v1.xml p.c
    gcc -O2 -s -I. -o /n/idle_watch /n/idle_watch.c p.c $(pkg-config --cflags --libs wayland-client); chmod 755 /n/idle_watch; chown '"$(id -u):$(id -g)"' /n/idle_watch'
  cp "$lib/tandem/native/idle_watch" "$made"
fi
cp "$made" "$lib/tandem/native/idle_watch"
chmod -R a+rX "$STAGE"
sed -e "s|\${VERSION}|$VERSION|" -e "s|\${STAGE}|$STAGE|" packaging/linux/nfpm.yaml > "$STAGE/nfpm.yaml"
for kind in deb:deb rpm:rpm archlinux:arch.pkg.tar.zst; do
  end=${kind#*:}; file=dist/OpenView-linux$([ "${kind%%:*}" = archlinux ] && echo - || echo .)$end
  rm -f "$file"
  docker run --rm -u "$(id -u):$(id -g)" -v "$PWD:/w" -v "$STAGE:$STAGE" -w /w goreleaser/nfpm:latest package -f "$STAGE/nfpm.yaml" -p "${kind%%:*}" -t "$file"
done
ls -la dist/OpenView-linux*
