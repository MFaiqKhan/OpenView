"""tandem/bulk.py against a stand-in program on a bus of our own: right answers, a silent program, a cut line, a part that never answers.
Run: python -m pytest tests/test_bulk.py. Whether the lists of real programs stay the same: tests/read_same.py."""
import os
import random
import socket
import struct
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if sys.platform == "win32":
    pytest.skip("only Linux has this bus", allow_module_level=True)
pytest.importorskip("gi")
from tandem import bulk  # noqa: E402

SHOWS = 1 << 25 | 1 << 30
ROLE = {"application": 75, "frame": 23, "push button": 43, "entry": 79, "dialog": 16, "document web": 95, "paragraph": 73, "label": 29, "combo box": 11, "menu item": 35, "list": 31, "filler": 20}


class Thing:
    def __init__(self, role, name="", box=(10, 10, 50, 20), kids=(), states=SHOWS, text=None):
        self.role, self.name, self.box, self.kids, self.states, self.text = role, name, box, list(kids), states, text


def text(s):
    b = s.encode()
    return struct.pack("<I", len(b)) + b + b"\0"


def pad(b, n):
    return b + b"\0" * (-len(b) % n)


class Program(threading.Thread):
    """Answers like a program on the accessibility bus. silent: addresses that never answer; stop_after: hangs after so many answers; cut_after: hangs up."""

    def __init__(self, folder, top, silent=(), stop_after=None, cut_after=None, mixed=False, chop=None):
        super().__init__(daemon=True)
        self.path = os.path.join(folder, "bus")
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.bind(self.path)
        self.s.listen(4)
        self.silent, self.stop_after, self.cut_after, self.mixed, self.chop = set(silent), stop_after, cut_after, mixed, chop
        self.at, self.asked, self.where = {}, [], {}
        self.put(top, "/root")
        self.start()

    def put(self, t, path):
        self.at[path], self.where[id(t)] = t, path
        for i, k in enumerate(t.kids):
            self.put(k, f"{path}/{i}")

    def run(self):
        while True:
            c, _ = self.s.accept()
            threading.Thread(target=self.serve, args=(c,), daemon=True).start()

    def serve(self, c):
        line = b""
        while not line.endswith(b"BEGIN\r\n"):
            line += c.recv(1)
            if line.endswith(b"\r\n") and b"AUTH" in line and b"OK" not in line and not line.endswith(b"BEGIN\r\n"):
                c.sendall(b"OK 1234\r\n")
        buf, answered = b"", 0
        while True:
            more = c.recv(1 << 16)
            if not more:
                return
            buf += more
            out = []
            while len(buf) >= 16:
                body, serial, fields = struct.unpack_from("<III", buf, 4)
                start = 16 + (fields + 7 & ~7)
                if len(buf) < start + body:
                    break
                q = self.parse(buf[16:16 + fields], buf[start:start + body])
                buf = buf[start + body:]
                self.asked.append(q[:2])
                if q[0] in self.silent or self.stop_after is not None and answered >= self.stop_after:
                    continue
                answered += 1
                out.append(self.answer(serial, *q))
                if self.cut_after is not None and answered >= self.cut_after:
                    c.close()
                    return
            if self.mixed:
                random.Random(1).shuffle(out)
            raw = b"".join(out)
            for i in range(0, len(raw), self.chop or len(raw) or 1):      # answers can arrive in pieces
                c.sendall(raw[i:i + (self.chop or len(raw))])

    @staticmethod
    def parse(head, body):
        said, p = {}, 0
        while p < len(head):
            code, sig = head[p], chr(head[p + 2])
            p += 4
            if sig == "g":
                n = head[p]
                said[code], p = head[p + 1:p + 1 + n].decode(), p + 2 + n
            else:
                n = struct.unpack_from("<I", head, p)[0]
                said[code], p = head[p + 4:p + 4 + n].decode(), p + 5 + n
            p += -p % 8
        words = []
        if said.get(8) == "ss":
            p = 0
            for _ in range(2):
                p += -p % 4
                n = struct.unpack_from("<I", body, p)[0]
                words.append(body[p + 4:p + 4 + n].decode())
                p += 5 + n
        elif said.get(8) in ("ii", "i", "u"):
            words = list(struct.unpack("<" + ("i" * len(said[8])), body))
        return said[1], said[3] + (":" + words[1] if said[3] == "Get" else ""), words

    def answer(self, serial, path, what, words):
        t, sig, body = self.at.get(path), "", b""
        if what == "Hello":
            sig, body = "s", text(":1.7")
        elif t is None or what in ("Get:CharacterCount", "GetText") and t.text is None:
            return self.message(3, serial, "s", text("no such thing"))
        elif what == "GetRole":
            sig, body = "u", struct.pack("<I", ROLE[t.role])
        elif what == "GetState":
            sig, body = "au", struct.pack("<III", 8, t.states & 0xffffffff, t.states >> 32)
        elif what == "Get:Name":
            sig, body = "v", b"\1s\0\0" + text(t.name)
        elif what == "Get:ChildCount":
            sig, body = "v", b"\1i\0\0" + struct.pack("<i", len(t.kids))
        elif what == "Get:CharacterCount":
            sig, body = "v", b"\1i\0\0" + struct.pack("<i", len(t.text))
        elif what == "GetText":
            sig, body = "s", text(t.text[words[0]:None if words[1] < 0 else words[1]])
        elif what == "GetExtents":
            sig, body = "(iiii)", struct.pack("<iiii", *t.box)
        elif what == "GetChildren":
            rows = b""
            for i in range(len(t.kids)):
                rows = pad(rows, 8) + pad(text(":1.9"), 4) + text(f"{path}/{i}")
            sig, body = "a(so)", struct.pack("<II", len(rows), 0) + rows
        elif what == "GetChildAtIndex":
            sig, body = "(so)", pad(text(":1.9"), 4) + text(f"{path}/{words[0]}")
        else:
            return self.message(3, serial, "s", text("what?"))
        return self.message(2, serial, sig, body)

    @staticmethod
    def message(kind, serial, sig, body):
        g = sig.encode()
        fields = b"\5\1u\0" + struct.pack("<I", serial) + pad(b"\x08\1g\0" + bytes((len(g),)) + g + b"\0", 8)
        return b"l" + bytes((kind, 1, 1)) + struct.pack("<III", len(body), 5, len(fields)) + pad(fields, 8) + body


class Lib:
    """The library's object for a thing of the program."""

    def __init__(self, prog, path):
        self.prog, self.path = prog, path
        self.app = type("App", (), {"bus_name": ":1.9"})()

    def get_child_count(self):
        return len(self.prog.at[self.path].kids)

    def get_child_at_index(self, i):
        t = self.prog.at[self.path]
        return Lib(self.prog, self.prog.where[id(t.kids[i])]) if i < len(t.kids) else None

    def get_name(self):
        return self.prog.at[self.path].name


def page(n=30):
    rows = [Thing("push button", f"Buy {i} 😀", (10, 20 * i, 80, 18)) for i in range(n)]
    return Thing("application", "shop", kids=[Thing("frame", "Shop", (0, 0, 800, 600), rows + [Thing("entry", "", (200, 10, 90, 20), text="grün"), Thing("paragraph", "", (200, 40, 90, 20), text="so it is")],
                                                     SHOWS | 1 << 1)])


@pytest.fixture
def tree(tmp_path, monkeypatch):
    def make(top, how=None, **kw):
        prog = Program(str(tmp_path), top, **kw)
        monkeypatch.setitem(os.environ, "AT_SPI_BUS_ADDRESS", f"unix:path={prog.path},guid=1")
        monkeypatch.delitem(os.environ, "TANDEM_BULK", raising=False)
        bulk.drop()
        return prog, bulk.tree(Lib(prog, "/root"), 1, texts={"entry"}, blocks={"paragraph"}, **(how or {}))
    yield make
    bulk.drop()


def names(node):
    return [node.get_child_at_index(i).get_name() for i in range(node.get_child_count())]


@pytest.mark.parametrize("kw", [{}, {"mixed": True}, {"chop": 7}])
def test_everything_is_read_ahead_and_right(tree, kw):
    prog, t = tree(page(), **kw)
    t.look_ahead()
    asked = len(prog.asked)
    win = t.top.get_child_at_index(0)
    assert (win.get_name(), win.get_role_name(), win.get_state_set().contains(1)) == ("Shop", "frame", True)
    assert names(win) == [f"Buy {i} 😀" for i in range(30)] + ["", ""]
    b = win.get_child_at_index(3).get_extents(0)
    assert (b.x, b.y, b.width, b.height) == (10, 60, 80, 18)
    field = win.get_child_at_index(30).get_text_iface()
    assert (field.get_character_count(), field.between(0, 4)) == (4, "grün")
    para = win.get_child_at_index(31).get_text_iface()
    assert para.between(0, para.get_character_count()) == "so it is"
    assert len(prog.asked) == asked           # making the list asks nothing any more
    assert win.get_child_at_index(3).get_text_iface() is None


def test_enough_is_enough(tree):
    prog, t = tree(page(600), {"enough": 40})
    t.look_ahead()
    first = len(prog.asked)
    assert first < 1400                   # of about 2,400 for all
    win = t.top.get_child_at_index(0)
    assert win.get_child_at_index(599).get_name() == "Buy 599 😀"       # what was not read ahead is asked for when it is needed


def test_a_very_long_list_is_read_only_at_its_start(tree):
    long = Thing("list", "", (0, 0, 300, 300), [Thing("label", f"row {i}") for i in range(900)])
    prog, t = tree(Thing("application", kids=[Thing("frame", "Files", (0, 0, 800, 600), [long], SHOWS | 2)]))
    t.look_ahead()
    rows = t.top.get_child_at_index(0).get_child_at_index(0)
    assert rows.get_child_count() == 900
    assert rows.get_child_at_index(599).get_name() == "row 599"
    assert not any(p.endswith("/700") for p, _ in prog.asked)


def test_a_part_that_never_answers_is_left_out(tree):
    prog, t = tree(page(), silent={"/root/0/4"})
    t0 = time.time()
    t.look_ahead()
    win = t.top.get_child_at_index(0)
    assert names(win)[:6] == ["Buy 0 😀", "Buy 1 😀", "Buy 2 😀", "Buy 3 😀", "", "Buy 5 😀"]
    with pytest.raises(LookupError):
        win.get_child_at_index(4).get_extents(0)
    assert time.time() - t0 < 2.5


def test_a_program_that_hangs_ends_the_reading_like_the_library(tree):
    from gi.repository import GLib
    prog, t = tree(page(200), stop_after=100)
    t0 = time.time()
    with pytest.raises(GLib.Error):
        t.look_ahead()
    assert 1.5 < time.time() - t0 < 3.5


def test_a_cut_line_means_the_old_way(tree):
    prog, t = tree(page(), cut_after=50)
    with pytest.raises(bulk.Broken):
        t.look_ahead()
        names(t.top.get_child_at_index(0))


def test_two_readings_do_not_mix(tree):
    prog, t = tree(page())
    other = bulk.tree(Lib(prog, "/root"), 1)
    with pytest.raises(bulk.Broken):          # its answers were thrown away when the second one began
        t.look_ahead()
        t.until(lambda: False)
    other.look_ahead()
    assert other.top.get_child_at_index(0).get_name() == "Shop"


def test_what_lies_behind_is_not_read_unless_a_dialog_is_in_front(tree):
    behind = Thing("frame", "Other", (0, 0, 800, 600), [Thing("push button", "Far away")])
    front = Thing("frame", "Front", (0, 0, 800, 600), [Thing("push button", "Here")], SHOWS | 2)
    prog, t = tree(Thing("application", kids=[behind, front]))
    t.look_ahead()
    assert not any(p == "/root/0/0" for p, _ in prog.asked) and any(p == "/root/1/0" for p, _ in prog.asked)


def test_a_part_of_the_window_in_front_that_poses_as_a_window_is_read(tree):
    # KDE's System Settings: the whole right side is a "filler" next to the window, and the first version of this rule left it out
    part = Thing("filler", "", (300, 0, 500, 600), [Thing("push button", "Wallpaper")])
    front = Thing("frame", "Settings", (0, 0, 800, 600), [Thing("push button", "Here")], SHOWS | 2)
    prog, t = tree(Thing("application", kids=[part, front]))
    t.look_ahead()
    assert {"/root/0/0", "/root/1/0"} <= {p for p, _ in prog.asked}


def test_behind_a_dialog_everything_is_read(tree):
    behind = Thing("frame", "Other", (0, 0, 800, 600), [Thing("push button", "Far away")])
    ask = Thing("dialog", "Save?", (0, 0, 300, 100), [Thing("push button", "Yes")], SHOWS | 2)
    prog, t = tree(Thing("application", kids=[behind, ask]))
    t.look_ahead()
    assert {"/root/0/0", "/root/1/0"} <= {p for p, _ in prog.asked}


def test_the_library_object_is_found_again(tree):
    prog, t = tree(page())
    t.look_ahead()
    node = t.top.get_child_at_index(0).get_child_at_index(5)
    win = prog.at["/root/0"]
    win.kids.insert(0, Thing("label", "a banner"))      # something came before it; the program keeps the addresses of its things
    prog.at["/root/0/new"], prog.where[id(win.kids[0])] = win.kids[0], "/root/0/new"
    assert bulk.own(node).path == "/root/0/5"
    del win.kids[7]
    assert isinstance(bulk.own(t.top.get_child_at_index(0).get_child_at_index(6)), bulk.Gone)


def test_without_an_address_the_old_way_is_used(monkeypatch):
    monkeypatch.delitem(os.environ, "TANDEM_BULK", raising=False)
    with pytest.raises(bulk.Broken):
        bulk.tree(object(), 1)
    monkeypatch.setitem(os.environ, "AT_SPI_BUS_ADDRESS", "unix:path=/nowhere/at/all")
    bulk.drop()
    with pytest.raises(bulk.Broken):
        bulk.tree(Lib(None, "/root"), 1)


def test_a_thing_that_is_gone_says_so_in_words_that_are_known():
    from tandem.a11y_linux import GONE
    with pytest.raises(Exception) as e:
        bulk.Gone().get_name()
    assert GONE.search(str(e.value))


def test_only_what_is_gone_counts_as_gone(tree, monkeypatch):
    """A click by number on a line that had just gone went to the line that had taken its place; and a busy program is not gone."""
    from gi.repository import GLib
    _, t = tree(page())
    t.look_ahead()
    node = t.top.get_child_at_index(0).get_child_at_index(5)
    for error, gone in ((LookupError("x"), True), (GLib.Error("The application no longer exists"), True), (GLib.Error("Unknown object '/a/b'"), True), (GLib.Error("Timeout was reached"), False)):
        def fails(self, error=error):
            raise error
        monkeypatch.setattr(bulk.Node, "real", fails)
        assert isinstance(bulk.own(node), bulk.Gone) == gone, error


@pytest.mark.parametrize("chop", [None, 333, 1000])
def test_a_question_that_comes_up_while_reading(tree, monkeypatch, chop):
    """A kind of thing the installed library has no word for: its name is asked in the middle of the answers, and one of those may be cut in two."""
    monkeypatch.setitem(ROLE, "brand new", 200)
    known = Program.answer
    monkeypatch.setattr(Program, "answer", lambda self, serial, path, what, words: self.message(2, serial, "s", text("switch")) if what == "GetRoleName" else known(self, serial, path, what, words))
    rows = [Thing("brand new" if i % 9 == 0 else "push button", f"Row {i}", (10, 20 * i, 80, 18)) for i in range(60)]
    prog, t = tree(Thing("application", "shop", kids=[Thing("frame", "Shop", (0, 0, 800, 600), rows, SHOWS | 2)]), chop=chop)
    for _ in range(3):
        t.look_ahead()
        win = t.top.get_child_at_index(0)
        assert names(win) == [f"Row {i}" for i in range(60)]
        assert win.get_child_at_index(9).get_role_name() == "switch"
        t = bulk.tree(Lib(prog, "/root"), 1, texts={"entry"}, blocks={"paragraph"})


def test_an_error_in_the_middle_of_the_answers_ends_the_connection(tree):
    """The answers after it are lost, so nobody may go on waiting for them."""
    _, t = tree(page())
    bus = t.bus

    def bad(*_):
        raise ZeroDivisionError
    bus.send(":1.9", "/root", bulk.ACC, "GetRole", "", b"", bad, None)
    with pytest.raises(ZeroDivisionError):
        bus.read()
    with pytest.raises((bulk.Broken, OSError)):
        bus.ask(":1.9", "/root", bulk.ACC, "GetRole")


def test_a_dialog_that_has_just_come_up_is_seen_at_once(tmp_path, monkeypatch):
    """hands._save_as made a list right before, and for a second the dialog was looked for in that one."""
    import importlib.util
    from gi.repository import Atspi
    spec = importlib.util.spec_from_file_location("tandem.a11y_linux_alone", bulk.__file__.replace("bulk.py", "a11y_linux.py"))      # other tests put a stand-in into the module itself
    a11y = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(a11y)
    monkeypatch.setitem(ROLE, "file chooser", 19)
    monkeypatch.setattr(a11y.POPUPS, "pump", lambda *a: None)
    monkeypatch.setattr(a11y.POPUPS, "alive", lambda *a: [])

    class Whole(Lib):
        def get_child_at_index(self, i):
            kid = super().get_child_at_index(i)
            return kid and Whole(kid.prog, kid.path)

        def get_role_name(self): return self.prog.at[self.path].role
        def get_process_id(self): return 4242
        def get_toolkit_name(self): return "gtk"

        def get_state_set(self):
            return bulk.States(self.prog.at[self.path].states)

        def get_extents(self, *_):
            return bulk.Box(*self.prog.at[self.path].box)

    win = Thing("frame", "a.txt", (0, 0, 640, 400), [Thing("entry", "", (0, 60, 640, 300), text="hello")], SHOWS | 2)
    prog = Program(str(tmp_path), Thing("application", "mousepad", kids=[win]))
    monkeypatch.setitem(os.environ, "AT_SPI_BUS_ADDRESS", f"unix:path={prog.path},guid=1")
    monkeypatch.delitem(os.environ, "TANDEM_BULK", raising=False)
    bulk.drop()
    desk = type("Desk", (), {"get_child_count": lambda s: 1, "get_child_at_index": lambda s, i: Whole(prog, "/root")})()
    monkeypatch.setattr(Atspi, "get_desktop", lambda i: desk)
    a11y.snapshot(screen=(1280, 800), pids={4242})
    chooser = Thing("file chooser", "Save As", (50, 50, 400, 300), [Thing("entry", "Name:", (60, 60, 200, 20), text="")], SHOWS | 2)
    prog.put(chooser, "/root/9")
    prog.at["/root"].kids.append(chooser)
    assert a11y.file_dialog({4242}, fresh=True) == {"title": "Save As"}
    bulk.drop()


def test_rows_with_a_new_address_for_every_question(tree, monkeypatch):
    """Qt's lists and trees. Every row of VLC's settings counted as gone the moment it was read, and no click on one was ever made."""
    from types import SimpleNamespace as NS
    prog, t = tree(page())
    t.look_ahead()
    win, n = t.top.get_child_at_index(0), [0]

    class Row(Lib):
        def get_extents(self, _):
            return NS(**dict(zip(("x", "y", "width", "height"), self.prog.at[self.real].box)))

        def get_role(self):
            return ROLE[self.prog.at[self.real].role]

        def get_name(self):
            return self.prog.at[self.real].name

    def child(self, i):
        t = self.prog.at[self.path]
        if i >= len(t.kids):
            return None
        row, n[0] = Row(self.prog, f"/somewhere/{n[0]}"), n[0] + 1
        row.real = self.prog.where[id(t.kids[i])]
        return row if self.path != "/root" else Lib(self.prog, row.real)
    monkeypatch.setattr(Lib, "get_child_at_index", child)
    assert bulk.own(win.get_child_at_index(5)).get_name() == "Buy 5 😀"
    rows = prog.at["/root/0"].kids
    del rows[7]                                             # another row stands there now
    assert isinstance(bulk.own(win.get_child_at_index(7)), bulk.Gone)
    rows[8].box = (10, 500, 80, 18)                         # it is somewhere else now
    assert isinstance(bulk.own(win.get_child_at_index(8)), bulk.Gone)
