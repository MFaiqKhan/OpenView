#!/bin/bash
# Makes dist/OpenView.app and dist/OpenView-mac.zip. Run it on a Mac, from the repo folder, in the Python that has OpenView installed
# (pip install -e ".[phone,claude,live,voice]" pyinstaller).
# The app is not signed by Apple: the first time, macOS wants a yes under System Settings > Privacy & Security > Open Anyway.
set -eu
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
set=$work/openview.iconset; mkdir "$set"
for n in 16 32 128 256; do
  cp "tandem/icons/openview-$n.png" "$set/icon_${n}x$n.png"
  cp "tandem/icons/openview-$((2 * n)).png" "$set/icon_${n}x$n@2x.png"
done
iconutil -c icns "$set" -o "$work/openview.icns"
python -m PyInstaller --noconfirm --clean --log-level WARN --windowed --name OpenView --icon "$work/openview.icns" \
  --osx-bundle-identifier org.tandem.OpenView --workpath "$work/build" --specpath "$work" --distpath dist --paths . \
  --collect-data tandem --collect-submodules tandem --collect-submodules segno --collect-data google.genai --collect-data certifi \
  --exclude-module tkinter --exclude-module gi --exclude-module matplotlib --exclude-module pytest packaging/mac/start.py
app=dist/OpenView.app; plist=$app/Contents/Info.plist
version=$(python -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')
put() { /usr/libexec/PlistBuddy -c "Delete :$1" "$plist" 2>/dev/null || true; /usr/libexec/PlistBuddy -c "Add :$1 $2 $3" "$plist"; }
put LSUIElement bool true
put CFBundleShortVersionString string "$version"
put LSMinimumSystemVersion string 14.0
put NSMicrophoneUsageDescription string "OpenView listens for what you ask it to do. The words are worked out on this Mac."
put NSAppleEventsUsageDescription string "OpenView works in other programs for you."
codesign --force --deep --sign - "$app"
codesign --verify --deep "$app"
rm -f dist/OpenView-mac.zip
ditto -c -k --keepParent "$app" dist/OpenView-mac.zip
mkdir "$work/disk"; cp -R "$app" "$work/disk/"; ln -s /Applications "$work/disk/Applications"      # a window to drag the app from
rm -f dist/OpenView-mac.dmg
for i in 1 2 3; do hdiutil create -quiet -volname OpenView -srcfolder "$work/disk" -format UDZO dist/OpenView-mac.dmg && break; sleep 5; done
du -sh "$app" dist/OpenView-mac.zip dist/OpenView-mac.dmg
