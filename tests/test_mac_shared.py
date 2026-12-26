"""The parts of the Mac version that need no Mac."""
import os
import plistlib
import sys

import pytest

from tandem import mac
from tandem.mac_keys import code_of, on_mac


@pytest.mark.parametrize("said, app, typing, keys", [
    ("ctrl+s", "textedit", False, "cmd s"), ("ctrl+c", "terminal", False, "ctrl c"), ("ctrl+shift+c", "terminal", False, "cmd c"), ("ctrl+c", "iterm2", False, "ctrl c"),
    ("Home", "textedit", True, "cmd left"), ("shift+End", "textedit", True, "shift cmd right"), ("ctrl+Home", "textedit", True, "cmd up"), ("ctrl+Left", "textedit", True, "alt left"),
    ("alt+Left", "google chrome", False, "cmd ["), ("alt+Left", "google chrome", True, "alt left"), ("F5", "firefox", True, "cmd r"), ("ctrl+l", "google chrome", False, "cmd l"),
    ("F2", "finder", False, "return"), ("Return", "finder", True, "return"), ("Return", "finder", False, "cmd down"), ("Delete", "finder", False, "cmd backspace"),
    ("alt+F4", "textedit", False, "cmd w"), ("cmd+space", "", False, "cmd space"), ("cmd+shift+g", "textedit", True, "shift cmd g"), ("control+a", "", False, "ctrl a"),
    ("ctrl+Tab", "google chrome", False, "ctrl tab"), ("ctrl+pagedown", "google chrome", False, "ctrl pagedown"), ("alt+Tab", "", False, "cmd tab"), ("a", "", False, "a")])
def test_keys(said, app, typing, keys):
    assert on_mac(said, app, typing) == keys.split()


def test_codes():
    assert code_of("a") == (0, False) and code_of("+") == (24, True)
    with pytest.raises(ValueError):
        code_of("nokey")


def test_programs(tmp_path):
    def app(folder, name, **d):
        (tmp_path / folder / f"{name}.app/Contents").mkdir(parents=True)
        (tmp_path / folder / f"{name}.app/Contents/Info.plist").write_bytes(plistlib.dumps(d))
    app("Applications", "Google Chrome", CFBundleIdentifier="com.google.Chrome", CFBundleURLTypes=[{"CFBundleURLSchemes": ["http", "https"]}])
    app("Applications/Utilities", "Terminal", CFBundleIdentifier="com.apple.Terminal")
    app("Applications", "Helper", LSBackgroundOnly=True)
    (tmp_path / "Applications/Broken.app/Contents").mkdir(parents=True)
    (tmp_path / "Applications/Broken.app/Contents/Info.plist").write_text("no plist")
    got = {p["name"]: p for p in mac.programs([str(tmp_path / "Applications")])}
    assert set(got) == {"Google Chrome", "Terminal"}
    assert got["Google Chrome"]["links"] and not got["Google Chrome"]["terminal"] and got["Terminal"]["terminal"]


def test_what_the_tools_say():
    assert mac.level(lambda *a: "output volume:44, input volume:50, alert volume:100, output muted:true\n") == (44, True)
    assert mac.level(lambda *a: "output volume:missing value, output muted:missing value\n") is None
    batt = "Now drawing from 'AC Power'\n -InternalBattery-0 (id=1)\t85%; charging; 1:20 remaining present: true\n"
    assert mac.battery(lambda *a: batt) == "The battery is at 85 percent, and it is charging."
    assert mac.battery(lambda *a: batt.replace("charging;", "discharging;")) == "The battery is at 85 percent."
    assert mac.battery(lambda *a: "Now drawing from 'AC Power'\n") == "This computer has no battery."


def test_a_shell_that_waits():
    from tandem import shells
    ps = """  10     1    10 ??           0 /System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal
  11    10    11 ttys001     12 login
  12    11    12 ttys001     12 -zsh
  21    10    21 ttys002     23 login
  22    21    22 ttys002     23 -zsh
  23    22    23 ttys002     23 vim
"""
    assert shells.running(10, mac.stats(ps)) == [{"shell": "zsh", "pid": 12, "runs": None}, {"shell": "zsh", "pid": 22, "runs": "vim"}]


def test_the_command_that_starts_a_program():
    assert mac.open_with("/A/X.app", ["/f.txt"]) == ["open", "-a", "/A/X.app", "/f.txt"]
    assert mac.open_with("/A/X.app", (), ["--p"], own_copy=True) == ["open", "-n", "-a", "/A/X.app", "--args", "--p"]


@pytest.mark.parametrize("line, what", [("diskutil eraseDisk APFS X disk2", "a disk"), ("sudo diskutil apfs deleteContainer disk1", "a disk"), ("diskutil list", ""), ("diskutil info disk1", ""),
                                        ("tmutil deletelocalsnapshots /", "the backups"), ("tmutil listbackups", ""), ("rm -rf ~/Movies", "the whole folder Movies")])
def test_what_is_never_run(line, what):
    from tandem.wipes import destroys
    assert destroys(line, "/Users/me") == what


@pytest.mark.skipif(sys.platform == "win32", reason="file rights and links of a Mac")
def test_the_small_app(tmp_path, monkeypatch):
    from tandem import app
    ran = []
    monkeypatch.setattr(app.subprocess, "run", lambda cmd, **k: ran.append(cmd[0]))
    top = app._mac_app(tmp_path)
    info = plistlib.loads((top / "Contents/Info.plist").read_bytes())
    assert "tandem.cli app" in (top / "Contents/Resources/openview.applescript").read_text() and info["NSMicrophoneUsageDescription"]
    assert ran == ["osacompile", "iconutil", "codesign"]
    assert app._mac_app(tmp_path) == top and len(ran) == 3          # unchanged: the permissions stay
    note = top / "Contents/Resources/openview.applescript"
    text = note.read_text()
    note.write_text(text.replace('"CFBundleShortVersionString": "', '"CFBundleShortVersionString": "9.'))
    assert app._mac_app(tmp_path) == top and len(ran) == 3          # only another version: they stay, too


@pytest.mark.skipif(sys.platform == "win32", reason="file rights and links of a Mac")
def test_a_small_app_built_anew_asks_anew(tmp_path, monkeypatch):
    """The switch in System Settings stays on for the old build and does nothing for the new one (a user's Mac, 27 December 2026)."""
    from tandem import app
    ran = []
    monkeypatch.setattr(app.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(app.subprocess, "run", lambda cmd, **k: ran.append(cmd))
    note = app._mac_app() / "Contents/Resources/openview.applescript"
    assert not [c for c in ran if c[0] == "tccutil"]               # the first one: nothing was allowed yet
    note.write_text("something older")
    app._mac_app()
    assert [c for c in ran if c[0] == "tccutil"] == [["tccutil", "reset", w, "org.tandem.OpenView"] for w in ("Accessibility", "ScreenCapture")]


@pytest.mark.skipif(sys.platform == "win32", reason="file rights and links of a Mac")
def test_start_at_login_on_a_mac(tmp_path, monkeypatch):
    from tandem import app
    monkeypatch.setattr(app, "MAC", True)
    monkeypatch.setattr(app.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(app.subprocess, "run", lambda cmd, **k: None)
    app.set_autostart(True)
    f = tmp_path / "Library/LaunchAgents/org.tandem.OpenView.plist"
    assert plistlib.loads(f.read_bytes())["ProgramArguments"][-1].endswith("Applications/OpenView.app")
    app.set_autostart(False)
    app.set_autostart(False)
    assert not f.exists()


def test_other_windows_of_the_packaged_app(monkeypatch):
    from tandem import app
    assert app.command("settings")[1:] == ["-m", "tandem.cli", "settings"]
    monkeypatch.setattr(app.sys, "frozen", True, raising=False)
    assert app.command("phone", "--window")[1:] == ["phone", "--window"]


@pytest.mark.parametrize("action, name, asks", [
    ("click", "Allow", True), ("click", "Open", True), ("click", "OK", True), ("click", "Open System Settings", True), ("click", "Don\u2019t Allow", False), ("click", "Don't Allow", False),
    ("click", "Cancel", False), ("click", "Move to Trash", False), ("key", "", True)])
def test_a_question_of_macos_is_answered_by_the_user(action, name, asks):
    from tandem.elements import Element
    from tandem.safety import CONFIRM, Gate, Ledger
    el = Element(1, "button", name, (10, 10, 80, 30), "macos asks", 1, set(), [], None, None, "macOS asks", 0) if name else None
    d = Gate(Ledger("open chrome"), "/home/me").decide({"action": action, "id": 1, "keys": "Return"} if name else {"action": "key", "keys": "Return"}, el, None, "macos asks", [el] if el else [], "macOS asks")
    assert (d.kind == CONFIRM) == asks, d


def test_a_long_computer_name(tmp_path, monkeypatch):
    """GitHub's Mac has a name of 67 letters; a certificate takes 64."""
    pytest.importorskip("cryptography")
    from tandem import phone
    monkeypatch.setattr(phone, "CERT", tmp_path / "cert.pem")
    monkeypatch.setattr(phone, "KEY", tmp_path / "key.pem")
    monkeypatch.setattr(phone.socket, "gethostname", lambda: "x" * 70)
    assert phone.certificate("127.0.0.1").count(":") == 31


def hands_class(hands):
    return next(c for c in vars(hands).values() if hasattr(c, "_choose_from_menu"))


class Menu:
    """A Mac's drop-down: a click opens it, the arrow keys move the mark over what can be chosen, Return takes it."""
    names, off = ["Small", "Medium", "Large", "Extra large"], ()

    def __init__(self, slow=0):
        self.now, self.mark, self.open, self.slow, self.typed = 0, 0, False, slow, []

    def menu_open(self):
        return self.open

    def click(self, *a):
        self.slow -= 1
        self.open, self.mark = self.slow < 0, self.now

    def key(self, k):
        if not self.open:
            return
        step = {"Down": 1, "Up": -1}.get(k)
        if step:
            m = self.mark + step
            while m in self.off:
                m += step
            self.mark = m if 0 <= m < len(self.names) else self.mark
        else:
            self.now, self.open = self.mark if k == "Return" else self.now, False

    def type_text(self, t):
        self.typed.append(t)
        self.mark = self.names.index(t)


@pytest.mark.parametrize("off, at, want, typed", [((), 0, "Large", False), ((), 3, "Medium", False), ((1,), 0, "Large", True)])
def test_a_drop_down_is_chosen_from_its_menu(monkeypatch, off, at, want, typed):
    import threading
    from types import SimpleNamespace as NS
    from tandem import hands
    m = Menu()
    m.off, m.now = off, at
    H = hands_class(hands)
    me = NS(b=m, stop_event=threading.Event(), _click_el=m.click, _choice_of=H._choice_of, _all_there=set)
    monkeypatch.setattr(hands.osp, "MAC", True)
    monkeypatch.setattr(hands.a11y, "read_value", lambda el: m.names[m.now], raising=False)
    monkeypatch.setattr(hands.a11y, "options", lambda el: m.click() or (m.names, m.names[m.now]))        # asking for the choices opens the list
    pick = next(c for c in vars(hands).values() if hasattr(c, "_choose_from_menu"))._choose_from_menu
    said = pick(me, NS(name="Size", app="chrome", page=True), m.names, at, m.names.index(want))
    assert said.startswith(f"chose {want!r}") and not m.open and bool(m.typed) == typed


@pytest.mark.parametrize("want", ["Large", "Medium"])
def test_on_windows_a_drop_down_is_asked_for_its_choices_once(monkeypatch, want):
    """In Edge that opens the list. The present choice alone was asked for in the same way, so it opened and closed after every arrow key."""
    from types import SimpleNamespace as NS
    from tandem import hands
    names, state, asked = ["Small", "Medium", "Large"], {"now": 0}, []
    b = NS(key=lambda k: state.update(now=min(2, max(0, state["now"] + {"Down": 1, "Up": -1}.get(k, 0)))))
    H = hands_class(hands)
    el = NS(id=1, name="Size", app="edge", page=True, role="combo box", states=set())
    me = NS(b=b, _elements={1: el}, _into_view=lambda e: None, _choice_of=H._choice_of, _click_el=None)
    monkeypatch.setattr(hands.osp, "MAC", False)
    monkeypatch.setattr(hands.osp, "WINDOWS", True)
    monkeypatch.setattr(hands.a11y, "read_value", lambda e: names[state["now"]], raising=False)
    monkeypatch.setattr(hands.a11y, "focus", lambda e: True)
    monkeypatch.setattr(hands.a11y, "options", lambda e: asked.append(1) or (names, names[state["now"]]))
    assert H._choose(me, {"id": 1, "option": want}) == f"chose {want!r} in 'Size'" and len(asked) == 1


def test_a_drop_down_told_late_is_not_opened_again(monkeypatch):
    """A slow Mac: the page told the new choice only after seconds, the second click opened the list again, and it stayed open."""
    import threading
    import time
    from types import SimpleNamespace as NS
    from tandem import hands
    m, clicks, since = Menu(), [], []
    me = NS(b=m, stop_event=threading.Event(), _click_el=lambda el: (clicks.append(1), m.click()), _choice_of=hands_class(hands)._choice_of, _all_there=set)

    def value(el):
        if m.now and not since:
            since.append(time.time())
        return m.names[m.now if since and time.time() - since[0] > 2.5 else 0]
    monkeypatch.setattr(hands.osp, "MAC", True)
    monkeypatch.setattr(hands.a11y, "read_value", value, raising=False)
    pick = next(c for c in vars(hands).values() if hasattr(c, "_choose_from_menu"))._choose_from_menu
    assert pick(me, NS(name="Size", app="chrome", page=True), m.names, 0, 2).startswith("chose 'Large'")
    assert len(clicks) == 1 and not m.open


class SaveDialog:
    """The Mac's Save dialog on a slow machine: the sheet for the folder takes no Return for a while, and which field has the keys may be told wrong."""
    def __init__(self, path, slow, tells, counts, swallows=0, always=False):
        import time
        self.swallows, self.always = swallows, always        # so many letters are lost the first time, or every time
        self.path, self.slow, self.tells, self.counts, self.clock = path, slow, tells, counts, time.time
        self.sheet, self.open, self.name, self.folder, self.typed, self.at, self.extra = False, True, "Untitled", "/elsewhere", "", 0.0, 0

    def scope_pids(self):
        return {1}

    def focus_boxes(self):
        return [(0, 0, 9, 9)] * (2 + (self.sheet and self.counts))

    def field(self):
        return self.typed if self.sheet and self.tells else self.name

    def key(self, k):
        if k == "cmd+shift+g":
            self.sheet = True
        elif k == "Return" and self.sheet:
            if os.path.isabs(self.typed) and self.clock() - self.at > self.slow:
                self.sheet, self.folder = False, self.typed
        elif k == "Return" and self.open:
            self.open = False
            with open(f"{self.folder}/{self.name}", "w"):
                pass
        elif k == "Return":
            self.extra += 1                  # it went into the text

    end = named = False
    drops = 0                                # letters of the name of the file that are lost

    def write_in(self, pids, t):
        if not self.sheet:
            self.name, self.named = t, True
            return True
        self.typed, self.end = t, True
        return True

    def type_text(self, t):
        if self.sheet:
            if self.end:                     # typed after what was put there
                self.typed, self.at, self.end = self.typed + t, self.clock(), False
                return
            self.typed, self.at, self.swallows = t[self.swallows:], self.clock(), self.swallows if self.always else 0
        else:
            self.name, self.drops = self.name + t if self.named else t[self.drops:], self.drops if self.always else 0
            self.named = False


@pytest.mark.parametrize("slow, tells, counts, swallows", [(0, True, True, 0), (0, True, True, 9), (0, True, False, 9), (4, True, True, 0), (4, False, True, 0), (4, True, False, 0), (4, False, False, 0)])
def test_the_save_dialog_saves_in_the_folder(monkeypatch, tmp_path, slow, tells, counts, swallows):
    import threading
    from types import SimpleNamespace as NS
    from tandem import hands
    path = tmp_path / "list copy.txt"
    d = SaveDialog(path, slow, tells, counts, swallows)
    monkeypatch.setattr(hands.a11y, "file_dialog", lambda *a, **k: {"title": "Save"} if d.open else None)
    monkeypatch.setattr(hands.a11y, "typing_in", lambda pids: d.field(), raising=False)
    monkeypatch.setattr(hands.a11y, "write_in", d.write_in, raising=False)
    assert hands_class(hands)._save_panel(NS(b=d, stop_event=threading.Event()), str(path)) == ""
    assert path.exists() and not d.sheet and not d.open and not d.extra


@pytest.mark.parametrize("always", [True, False])
def test_the_first_letter_of_the_name_is_lost(monkeypatch, tmp_path, always):
    """GitHub's Intel Mac: "list copy.txt" was saved as "ist copy.txt"."""
    import threading
    from types import SimpleNamespace as NS
    from tandem import hands
    path = tmp_path / "list copy.txt"
    d = SaveDialog(path, 0, True, True, always=always)
    d.drops = 1
    monkeypatch.setattr(hands.a11y, "file_dialog", lambda *a, **k: {"title": "Save"} if d.open else None)
    monkeypatch.setattr(hands.a11y, "typing_in", lambda pids: d.field(), raising=False)
    monkeypatch.setattr(hands.a11y, "write_in", d.write_in, raising=False)
    assert hands_class(hands)._save_panel(NS(b=d, stop_event=threading.Event()), str(path)) == ""
    assert [p.name for p in tmp_path.iterdir()] == ["list copy.txt"] and not d.extra


def test_what_windows_tells_is_asked_for():
    """x.CurrentName without () is the question, not the answer: the choices of Edge's drop-downs were never read."""
    import ast
    from pathlib import Path
    f = Path(__file__).resolve().parent.parent / "tandem/a11y_windows.py"
    tree = ast.parse(f.read_text(encoding="utf-8"))
    called = {id(c.func) for c in ast.walk(tree) if isinstance(c, ast.Call)}
    for a in ast.walk(tree):
        if isinstance(a, ast.Attribute) and a.attr.startswith(("Current", "Cached")):
            assert id(a) in called, f"{a.attr} in line {a.lineno}"


@pytest.mark.parametrize("counts", [True, False])
@pytest.mark.parametrize("puts", [True, False])
def test_the_first_letters_of_the_folder_are_lost_every_time(monkeypatch, tmp_path, counts, puts):
    """GitHub's Intel Mac: typed three times, a part of it three times, and what was left was taken for the name of the file: the sheet stayed open."""
    import threading
    from types import SimpleNamespace as NS
    from tandem import hands
    path = tmp_path / "list copy.txt"
    d = SaveDialog(path, 0, True, counts, 9, always=True)
    monkeypatch.setattr(hands.a11y, "file_dialog", lambda *a, **k: {"title": "Save"} if d.open else None)
    monkeypatch.setattr(hands.a11y, "typing_in", lambda pids: d.field(), raising=False)
    monkeypatch.setattr(hands.a11y, "write_in", d.write_in if puts else lambda pids, t: False, raising=False)
    said = hands_class(hands)._save_panel(NS(b=d, stop_event=threading.Event()), str(path))
    if puts:
        assert said == "" and path.exists() and not d.sheet and not d.extra
    else:                                    # and it says so, instead of sending a part of it off
        assert said.startswith("error") and "whole name" in said and d.open and not path.exists()


def test_a_menu_that_is_gone_gets_no_return(monkeypatch):
    """Return went to the page behind it and sent the form off."""
    import threading
    from types import SimpleNamespace as NS
    from tandem import hands
    m, sent = Menu(), []

    def key(k):
        sent.append(k)
        m.open = False                  # something closes the list while the mark moves
    m.key = key
    monkeypatch.setattr(hands.osp, "MAC", True)
    monkeypatch.setattr(hands.a11y, "read_value", lambda el: m.names[m.now], raising=False)
    m.type_text = lambda t: setattr(m, "open", False)
    H = hands_class(hands)
    said = H._choose_from_menu(NS(b=m, stop_event=threading.Event(), _click_el=m.click, _choice_of=H._choice_of, _all_there=set), NS(name="Size", app="chrome", page=False), m.names, 0, 2)
    assert said.startswith("error") and "Return" not in sent


def test_what_macos_calls_back_returns_nothing():
    """A lambda handed to macOS that gives back False ended the whole program when the first picture stream began."""
    import ast
    from pathlib import Path
    top = Path(__file__).resolve().parent.parent / "tandem"
    for f in (top / "backends/mac.py", top / "ui_mac.py"):
        for c in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr.endswith("Handler_"):
                for a in c.args:
                    assert not isinstance(a, ast.Lambda) or isinstance(a.body, ast.Constant) and a.body.value is None, f"{f.name}:{a.lineno}"
