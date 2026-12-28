"""The text of a release page: what CHANGELOG.md says about this version, and which file is for whom."""
import re
import sys
from pathlib import Path

version = sys.argv[1]
log = Path(__file__).resolve().parents[1].joinpath("CHANGELOG.md").read_text(encoding="utf-8")
m = re.search(rf"^## \[?{re.escape(version)}\b.*?\n(.*?)(?=^## |\Z)", log, re.S | re.M)
print((m[1].strip() + "\n\n" if m else "") + """## Which file?

| Your computer | File |
|---|---|
| Windows 10 or 11 | `OpenView-Setup.exe` |
| Ubuntu 24.04, Debian 13 or newer | `OpenView-linux.deb` |
| Fedora | `OpenView-linux.rpm` |
| Arch, CachyOS, Manjaro | `OpenView-linux-arch.pkg.tar.zst` |
| Mac with an Apple chip (preview) | `OpenView-mac-apple.dmg` |
| Mac with an Intel chip (preview) | `OpenView-mac-intel.dmg` |

The files are not signed with a paid certificate, so your computer warns you the first time. Windows: "More info", then "Run anyway".
Mac: System Settings, Privacy & Security, "Open Anyway". `SHA256SUMS.txt` has the fingerprints.""")
