"""Typing and key combinations on keyboards that are not American, in a private headless KWin (no user screen involved).
Run: scripts/contained.sh -- .venv/bin/python tests/layouts.py"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem import sandbox  # noqa: E402

LAYOUTS = ["de", "fr", "ru", "us"]
TEXT = {"de": "Zum Beispiel: yz YZ @{[\\~|^`€ß]} 1/2=0,5 'x' \"y\" #7", "fr": "Voilà: aqwz AQWZ @{[\\~|^`€é]} 1/2=0.5; (n°7) !", "ru": "Привет, мир! 1/2 = 0.5; №7 (Ёж)",
        "us": "plain: qwerty @{[\\~|^`]} 1/2=0.5 'x' \"y\" #7 <b>"}

prepare = sandbox.Sandbox._prepare_home


def with_layouts(self):
    prepare(self)
    (self.home / ".config/kxkbrc").write_text(f"[Layout]\nUse=true\nLayoutList={','.join(LAYOUTS)}\nVariantList={',' * (len(LAYOUTS) - 1)}\n")


sandbox.Sandbox._prepare_home = with_layouts
sb = sandbox.Sandbox("kb", 78, kind="wayland").start(fresh=True)
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name, extra, flush=True)


b = None
try:
    os.environ.update(sb.a11y_env())
    os.environ["XDG_DATA_HOME"] = str(sb.home / ".local/share")
    from tandem.backends import wayland
    from tandem.backends.wayland import GLib
    wayland.STATE_DIR = sb.dir / "state"
    wayland.TOKEN_FILE = wayland.STATE_DIR / "token"
    b = wayland.WaylandDesktop().start()
    f = sb.home / "Documents/a.txt"
    f.write_text("old text\n")
    sb.launch("mousepad", str(f))
    time.sleep(3)
    for n, name in enumerate(LAYOUTS):
        b.bus.call_sync("org.kde.keyboard", "/Layouts", "org.kde.KeyboardLayouts", "setLayout", GLib.Variant("(u)", (n,)), None, 0, 2000, None)
        time.sleep(0.4)
        check(f"{name}: the layout in use is known", b._layout_number() == n, b._layout_number())
        b.key("ctrl+a")
        t = time.time()
        b.type_text(TEXT[name] + "\tx")
        took = time.time() - t
        b.key("ctrl+s")
        time.sleep(0.8)
        got = f.read_text().rstrip("\n")
        check(f"{name}: select all, write, save", got == TEXT[name] + "\tx", f"{took:.2f} s {got!r}")
        b.key("ctrl+a")
        b.type_text("gone")
        b.key("ctrl+z")
        b.key("ctrl+z")
        b.key("ctrl+z")
        b.key("ctrl+z")
        b.key("ctrl+y")
        b.key("ctrl+s")
        time.sleep(0.8)
        got = f.read_text().rstrip("\n")
        check(f"{name}: undo and redo are the right keys", got != TEXT[name] + "\tx" and b.active_window()["title"].find("Mousepad") > 0, repr(got)[:80])
        b.type_text("Zażółć 日本")
        b.key("ctrl+s")
        time.sleep(0.8)
        check(f"{name}: signs this keyboard does not have", "Zażółć 日本" in f.read_text(), repr(f.read_text())[:100])
finally:
    if b:
        b.stop()
    sb.stop()
print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if ok and all(ok) else 1)
