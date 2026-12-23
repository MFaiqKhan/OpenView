#!/bin/bash
# OpenView's packages are thousands of small files. When its folder is on an old hard disk, a Windows partition or a network drive, the
# start waits for them: 3 to 13 s instead of 1 to 2 (measured on 22 December 2026). This keeps them on the disk of your home folder,
# with a link in their old place. Nothing else moves, and OpenView's own code stays where it is.
#
#   scripts/fast_disk.sh           move them, if this folder is on a slow disk and your home folder is not
#   scripts/fast_disk.sh --where   only print the folder they belong in (nothing when they are fine where they are)
#
# Every copy of OpenView has its own folder there. To undo it: delete the link .venv (or node/node_modules) and move the folder it
# pointed to back in its place.
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
TO=${XDG_DATA_HOME:-$HOME/.local/share}/tandem/packages/$(basename "$ROOT")-$(printf %s "$ROOT" | cksum | cut -d' ' -f1)

slow() {   # a disk that turns, a Windows file system, a network drive
  local kind disk
  kind=$(findmnt -no FSTYPE -T "$1" 2>/dev/null) || return 1
  case "$kind" in fuse*|ntfs*|exfat|vfat|nfs*|cifs|smb*|9p) return 0;; esac
  disk=$(findmnt -no SOURCE -T "$1" 2>/dev/null) || return 1
  [ "$(lsblk -dno ROTA "${disk%%[*}" 2>/dev/null | tr -d ' ')" = 1 ]
}

near=$TO; while [ ! -e "$near" ]; do near=$(dirname "$near"); done
if ! slow "$ROOT" || slow "$near"; then
  [ "${1:-}" = --where ] || echo "Nothing to do: OpenView's folder is not on a slower disk than your home folder."
  exit 0
fi
[ "${1:-}" = --where ] && { echo "$TO"; exit 0; }

move() {   # FOLDER NEW_PLACE CHECK...   the old folder goes only when the check has worked through the link
  local from=$1 to=$2 size free aside=$1.moving-$$ before=$2.before-$$; shift 2
  [ -L "$from" ] && { echo "  $from is a link already"; return; }
  [ -d "$from" ] || return 0
  size=$(du -sm "$from" | cut -f1); free=$(df -m --output=avail "$near" | tail -n 1 | tr -d ' ')
  [ "$free" -gt $((size + 1024)) ] || { echo "  $from stays: it needs $size MB, and only $free MB are free in your home folder"; return; }
  echo "  $from ($size MB) → $to"
  mkdir -p "$(dirname "$to")"
  rm -rf "$to.new"; cp -a "$from" "$to.new" || { rm -rf "$to.new"; echo "  it could not be copied, so everything is as before"; return; }
  if [ -e "$to" ]; then mv "$to" "$before"; fi        # left there by an earlier try
  mv "$to.new" "$to"
  trap : INT TERM                                     # ctrl+c during the check counts as "it did not work"
  mv -T "$from" "$aside"; ln -s "$to" "$from"
  if "$@" >/dev/null 2>&1; then rm -rf "$aside" "$before"
  else
    rm "$from"; mv -T "$aside" "$from"; rm -rf "$to"
    if [ -e "$before" ]; then mv "$before" "$to"; fi
    echo "  it did not work from there, so everything is as before"
  fi
  trap - INT TERM
}

cd "$ROOT"
move .venv "$TO/venv" .venv/bin/python -c "import numpy"
move node/node_modules "$TO/node/node_modules" bash -c 'cd node && node -e "import(\"kokoro-js\").then(m => process.exit(m.KokoroTTS ? 0 : 1), () => process.exit(1))"'
echo "Done."
