"""Reads what a program tells about its windows, many questions at a time.

On the accessibility bus every fact is a question of its own: what are you, how are you, what is your name, where are you, who
is in you. A web page has some hundred elements, and listing them takes thousands of answers. libatspi, the usual library, sends one question and
waits for its answer before it sends the next; most of the time nobody works, everybody waits. Here the questions go out over a
connection of our own as soon as it is known that they will be needed, hundreds at a time, in the order in which the list is made.

`Node` behaves like the library's own object as far as a11y_linux.snapshot needs it, so there is one way to make the list, not two.
What was not asked in advance is asked on the spot. To act on a thing (click it, ask again where it is), the library's own object is
used: real(). It is looked up by the way to it from the top, and taken only if it has the same address on the bus.

Nothing here is kept: every reading asks everything anew. If it does not work, the caller reads in the old way."""
from __future__ import annotations

import heapq
import os
import re
import socket
import struct
import time
from urllib.parse import unquote_to_bytes

ACC, COMPONENT, TEXT = "org.a11y.atspi.Accessible", "org.a11y.atspi.Component", "org.a11y.atspi.Text"
PROPS, DBUS = "org.freedesktop.DBus.Properties", "org.freedesktop.DBus"
AHEAD = 320             # questions on their way at the same time
KIDS = 600              # of a longer list only so many entries are read, as in a11y_linux.snapshot
PATIENCE = 0.7          # seconds without any answer (as long as a11y_linux lets the library wait); three times in a row: the program hangs
FEW = 8                 # so few questions without an answer, after all others had one: they will not get one any more
REPLY = b"\5\1u\0"      # the header field "this answers question number"
_III, _I, _i = struct.Struct("<III"), struct.Struct("<I"), struct.Struct("<i")
_BOX, _QQ = struct.Struct("<iiii"), struct.Struct("<II")
LONG = {"table", "tree", "tree table", "list", "list box", "icon view", "layered pane", "document spreadsheet"}       # may hold very many things: first ask how many


class Broken(Exception):
    """This way of reading does not work here; read in the old way."""


class Slow(Exception):
    """No answer came for a while."""


def _late():
    """What the library says when a program does not answer."""
    from gi.repository import GLib
    return GLib.Error("the program does not answer")


def _field(code: int, sig: str, text: str) -> bytes:
    b = text.encode()
    raw = (bytes((code, 1, ord(sig), 0, len(b))) if sig == "g" else struct.pack("<BBBBI", code, 1, ord(sig), 0, len(b))) + b + b"\0"
    return raw + b"\0" * (-len(raw) % 8)


def _str(text: str) -> bytes:
    b = text.encode()
    return _I.pack(len(b)) + b + b"\0"


def _two(a: str, b: str) -> bytes:
    a = _str(a)
    return a + b"\0" * (-len(a) % 4) + _str(b)


def _said(buf, at: int) -> str:
    n = _I.unpack_from(buf, at)[0]
    return buf[at + 4:at + 4 + n].decode("utf-8", "replace")


def _refs(buf, at: int) -> list[tuple[str, str]]:
    """a(so): the programs' names on the bus and the addresses of things in them."""
    end, p, out = at + 8 + _I.unpack_from(buf, at)[0], at + 8, []
    while p < end:
        n = _I.unpack_from(buf, p)[0]
        who = buf[p + 4:p + 4 + n].decode()
        p += 5 + n
        p += -(p - at) % 4
        n = _I.unpack_from(buf, p)[0]
        out.append((who, buf[p + 4:p + 4 + n].decode()))
        p += 5 + n
        p += -(p - at) % 8
    return out


def _faces(buf, at: int) -> list[str]:
    end, p, out = at + 4 + _I.unpack_from(buf, at)[0], at + 4, []
    while p < end:
        name = _said(buf, p)
        out.append(name.rpartition(".")[2])
        p += 5 + len(name)
        p += -(p - at) % 4
    return out


class Gone:
    """Stands for a thing that is not there any more: every question to it fails, as with the library's own objects."""

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def gone(*_, **__):
            from gi.repository import GLib
            raise GLib.Error("it does not exist any more")       # words that a11y_linux.GONE knows: 22 December 2026, a click on a line that had just gone went to the next one
        return gone


class Bus:
    """The accessibility bus over a socket of our own."""

    def __init__(self, address: str):
        m = re.search(r"unix:(path|abstract)=([^,;]+)", address or "")
        if m is None:
            raise Broken(f"no way to {address!r}")
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self.s.settimeout(PATIENCE)
            where = unquote_to_bytes(m[2])
            self.s.connect(b"\0" + where if m[1] == "abstract" else where)
            self.s.sendall(b"\0AUTH EXTERNAL " + str(os.getuid()).encode().hex().encode() + b"\r\n")
            line = b""
            while not line.endswith(b"\r\n"):
                more = self.s.recv(1)
                if not more or len(line) > 500:
                    raise Broken("the bus did not let us in")
                line += more
            if not line.startswith(b"OK"):
                raise Broken("the bus did not let us in")
            self.s.sendall(b"BEGIN\r\n")
        except OSError as e:
            self.s.close()
            raise Broken(str(e)) from None
        except Broken:
            self.s.close()
            raise
        self.waiting, self.out, self.rest, self.serial, self.heads, self.asked = {}, [], b"", 0, {}, 0
        self.name = self.ask(DBUS, "/org/freedesktop/DBus", DBUS, "Hello", get=_said)
        if not self.name:
            raise Broken("the bus did not greet us")

    def close(self):
        self.s.close()

    def send(self, who: str, path: str, face: str, member: str, sig: str, body: bytes, then, node):
        """One question; then(node, buffer or None, where) is called with the answer (None: it is not known there)."""
        head = self.heads.get((who, face, member))
        if head is None:
            head = self.heads[who, face, member] = _field(6, "s", who) + _field(2, "s", face) + _field(3, "s", member) + (_field(8, "g", sig) if sig else b"")
        self.serial = n = self.serial + 1 & 0x7fffffff or 1
        b = path.encode()
        size = len(head) + 9 + len(b)
        self.out.append(b"l\1\0\1" + _III.pack(len(body), n, size) + head + b"\1\1o\0" + _I.pack(len(b)) + b + b"\0" + b"\0" * (-size % 8) + body)
        self.waiting[n] = (then, node)

    def read(self):
        """Send what is to be sent and take in the answers that have come, at least one."""
        try:
            if self.out:
                self.s.sendall(b"".join(self.out))
                self.asked += len(self.out)
                self.out.clear()
            chunk = self.s.recv(1 << 18)
        except TimeoutError:
            raise Slow from None
        except OSError as e:
            raise Broken(f"no answer: {e}") from None
        if not chunk:
            raise Broken("the bus hung up")
        buf = self.rest + chunk if self.rest else chunk
        p, n, waiting, jobs = 0, len(buf), self.waiting, []
        while n - p >= 16:
            body, _, fields = _III.unpack_from(buf, p + 4)
            start = p + 16 + (fields + 7 & ~7)
            if start + body > n:
                break
            if buf[p] != 0x6c:
                raise Broken("an answer in another byte order")
            kind = buf[p + 1]
            if kind in (2, 3):
                i = buf.find(REPLY, p + 16, start)
                job = waiting.pop(_I.unpack_from(buf, i + 4)[0], None) if i > 0 else None
                if job is not None:
                    jobs.append((*job, buf if kind == 2 else None, start))
            p = start + body
        self.rest = buf[p:]              # before the answers are used: one of them may lead to another question, and that reads on here
        try:
            for then, node, answer, at in jobs:
                then(node, answer, at)
        except BaseException:            # the answers after it are lost
            self.close()
            raise

    def forget(self):
        """Answers still on their way are not needed any more."""
        self.waiting.clear()
        self.out.clear()

    def give_up(self):
        """The questions still open get no answer: they end like questions about something that is not there."""
        jobs = list(self.waiting.values())
        self.waiting.clear()
        for then, node in jobs:
            then(node, None, 0)

    def ask(self, who: str, path: str, face: str, member: str, sig: str = "", body: bytes = b"", get=None):
        """One question, and wait for its answer."""
        got = []
        self.send(who, path, face, member, sig, body, lambda _, buf, at: got.append(None if buf is None else get(buf, at) if get else True), None)
        n = self.serial
        while not got:
            try:
                self.read()
            except Slow:
                self.waiting.pop(n, None)
                raise _late() from None
        return got[0]


class Box:
    __slots__ = ("x", "y", "width", "height")

    def __init__(self, x, y, width, height):
        self.x, self.y, self.width, self.height = x, y, width, height


class States:
    __slots__ = ("bits",)

    def __init__(self, bits: int):
        self.bits = bits

    def contains(self, state) -> bool:
        return bool(self.bits >> int(state) & 1)


class Words:
    """The text of a node: what get_text_iface() gives, as far as it is needed to make the list."""
    __slots__ = ("node", "n", "have")

    def __init__(self, node):
        self.node, self.n, self.have = node, None, None      # have: (end, text from the start to there)

    def get_character_count(self) -> int:
        return self.n

    def between(self, a: int, b: int) -> str:
        if self.have and a == 0 and (b == self.have[0] or b < self.have[0] and max(self.have[1], default="") <= "\uffff"):     # programs count an emoji as one or as two
            return self.have[1][:b]
        n = self.node
        return n.tree.bus.ask(n.who, n.path, TEXT, "GetText", "ii", _i.pack(a) + _i.pack(b), _said) or ""


class Node:
    """A thing on the screen, as its program tells it."""
    __slots__ = ("tree", "who", "path", "up", "at", "key", "depth", "page", "inner", "left", "role", "bits", "name", "box", "count", "kids", "asked", "words",
                 "_real", "_role", "_states", "__weakref__")

    def __init__(self, tree, who, path, up, at, key):
        self.tree, self.who, self.path, self.up, self.at, self.key = tree, who, path, up, at, key
        self.depth = up.depth + 1 if up is not None else 0
        self.page = self.inner = False
        self.left = None            # of the basic facts, how many answers are missing; None: not asked yet
        self.role = self.bits = 0
        self.name, self.box, self.count, self.kids, self.asked, self.words = None, None, None, None, False, None
        self._real = self._role = self._states = None

    # ---- what the list needs ----
    def _basics(self):
        if self.left != 0:
            self.tree.fetch(self, lambda: self.left == 0)

    def _children(self) -> list:
        if self.kids is None:
            self._basics()
            if self.kids is None:
                self.tree.fetch(self, lambda: self.kids is not None, kids=True)
        return self.kids

    def get_role(self):
        self._basics()
        return self.role

    def get_role_name(self) -> str:
        if self._role is None:
            self._basics()
            self._role = self.tree.role_name(self)
        return self._role

    def get_state_set(self) -> States:
        if self._states is None:
            self._basics()
            self._states = States(self.bits)
        return self._states

    def get_name(self) -> str:
        self._basics()
        return self.name or ""

    def get_extents(self, kind=0) -> Box:
        if int(kind) != 0:
            return self.real().get_extents(kind)
        self._basics()
        if self.box is None:
            raise LookupError("it has no place on the screen")
        return self.box

    def get_child_count(self) -> int:
        if self.count is not None:
            return self.count
        return len(self._children())

    def get_child_at_index(self, i: int):
        if i >= KIDS and self.count is not None and self.count > KIDS:
            return self.real().get_child_at_index(i)
        kids = self._children()
        return kids[i] if 0 <= i < len(kids) else None

    def get_parent(self):
        return self.up if self.up is not None else self.tree.root.get_parent()

    def get_index_in_parent(self) -> int:
        return self.at

    def get_description(self) -> str:
        return self.tree.bus.ask(self.who, self.path, PROPS, "Get", "ss", _two(ACC, "Description"), lambda b, at: _said(b, at + 4)) or ""

    def get_interfaces(self) -> list[str]:
        return self.tree.bus.ask(self.who, self.path, ACC, "GetInterfaces", get=_faces) or []

    def get_text_iface(self):
        if self.words is None:
            w = self.words = Words(self)
            w.n = self.tree.bus.ask(self.who, self.path, PROPS, "Get", "ss", _two(TEXT, "CharacterCount"), lambda b, at: _i.unpack_from(b, at + 4)[0])
        elif self.words.n is None and self.words.have == ():        # asked in advance, the answer is on its way
            self.tree.until(lambda: self.words.have != ())
        return self.words if self.words.n is not None else None

    def get_application(self):
        return self.tree

    def get_process_id(self) -> int:
        return self.tree.pid

    def get_toolkit_name(self) -> str:
        return self.tree.get_toolkit_name()

    # ---- the library's own object, for everything else ----
    def real(self):
        """The library's object for this thing. LookupError if it is gone."""
        if self._real is None:
            if self.up is None:
                self._real = self.tree.root
            else:
                p = self.up.real()
                k = p.get_child_at_index(self.at)
                if k is None or k.path != self.path:        # something came or went before it
                    k = next((c for c in (p.get_child_at_index(i) for i in range(min(p.get_child_count(), 2000))) if c is not None and c.path == self.path), None)
                if k is None:
                    k = self._new_address(p)
                if k is None:
                    raise LookupError("it is not there any more")
                self._real = k
        return self._real

    def _new_address(self, p):
        """Qt gives the rows of its lists and trees a new address with every question (VLC's settings, 26 December 2026), so there the
        address proves nothing. If that is so here, it is the thing at the same place of the list with the same role, name and box."""
        a, b = p.get_child_at_index(self.at), p.get_child_at_index(self.at)
        if a is None or b is None or a.path == b.path or self.left != 0 or self.box is None:
            return None
        e, mine = a.get_extents(0), self.box
        same = (e.x, e.y, e.width, e.height) == (mine.x, mine.y, mine.width, mine.height)
        return a if same and int(a.get_role()) == self.role and (a.get_name() or "") == (self.name or "") else None

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return getattr(self.real(), name)


class Tree:
    """Everything one program shows, read as the list needs it."""

    def __init__(self, bus: Bus, app, pid: int, enough: int = 400, takes=None, texts=(), blocks=(), unlisted=(), wide: int = 1 << 20):
        """app: the library's object for the program. takes(window): is this window wanted? texts, blocks: roles whose text will be asked for.
        unlisted: roles that are never listed for their name. wide: of the screen. The last two only tell when enough has been read."""
        self.bus, self.root, self.pid, self.enough, self.takes = bus, app, pid, enough, takes
        self.texts, self.blocks, self.unlisted, self.wide = frozenset(texts), frozenset(blocks), frozenset(unlisted), wide
        self.queue, self.flying, self.good, self.n, self.silent, self.lost = [], 0, 0, 0, 0, 0
        self.away = 0          # of the good ones, those scrolled out of view: the list takes only half of its length of them
        self.windows, self.front, self.behind = 0, False, []     # windows whose facts are still on their way; is an ordinary one in front? the others
        self._toolkit = None
        bus.forget()
        bus.tree = self         # who asks now; answers to an earlier reading are thrown away
        self.top = Node(self, app.app.bus_name, app.path, None, 0, ())
        self._push(self.top, "basics")

    def get_toolkit_name(self) -> str:
        if self._toolkit is None:
            self._toolkit = self.root.get_toolkit_name() or ""
        return self._toolkit

    def get_name(self) -> str:
        return self.root.get_name() or ""

    def get_process_id(self) -> int:
        return self.pid

    def role_name(self, node: Node) -> str:
        names = ROLES.setdefault("names", {})
        if node.role not in names:
            names[node.role] = _library_name(node.role)
        name = names[node.role]
        return name if name is not None else self.bus.ask(node.who, node.path, ACC, "GetRoleName", get=_said) or ""

    # ---- questions and answers ----
    def _push(self, node: Node, what: str):
        self.n += 1
        heapq.heappush(self.queue, (node.key, self.n, what, node))

    def _go(self):
        """Send questions, the ones first that come first on the screen's list."""
        send, q = self.bus.send, self.queue
        while q and self.flying < AHEAD:
            _, _, what, d = heapq.heappop(q)
            if what == "basics":
                if d.left is not None:
                    continue
                d.left = 4
                self.flying += 4
                send(d.who, d.path, ACC, "GetRole", "", b"", self._role, d)
                send(d.who, d.path, ACC, "GetState", "", b"", self._state, d)
                send(d.who, d.path, PROPS, "Get", "ss", NAME, self._name, d)
                send(d.who, d.path, COMPONENT, "GetExtents", "u", SCREEN, self._place, d)
            elif what == "kids":
                if d.asked:
                    continue
                d.asked = True
                self.flying += 1
                if d.count is None and (not d.page or self.role_name(d) in LONG):
                    send(d.who, d.path, PROPS, "Get", "ss", COUNT, self._count, d)
                else:
                    send(d.who, d.path, ACC, "GetChildren", "", b"", self._kids, d)
            else:
                self.flying += 1
                send(d.who, d.path, PROPS, "Get", "ss", LENGTH, self._length, d)

    def _role(self, d, buf, at):
        if buf is not None:
            d.role = _I.unpack_from(buf, at)[0]
        self._got(d)

    def _state(self, d, buf, at):
        if buf is not None and _I.unpack_from(buf, at)[0] >= 8:
            a, b = _QQ.unpack_from(buf, at + 4)
            d.bits = a | b << 32
        self._got(d)

    def _name(self, d, buf, at):
        if buf is not None:
            d.name = _said(buf, at + 4)
        self._got(d)

    def _place(self, d, buf, at):
        if buf is not None:
            d.box = Box(*_BOX.unpack_from(buf, at))
        self._got(d)

    def _got(self, d):
        self.flying -= 1
        d.left -= 1
        if d.left == 0:
            self._known(d)

    def _known(self, d: Node):
        """The basic facts of a node are there: what will be asked about it next?"""
        role, up = self.role_name(d), d.up
        if up is not None and up.page:
            d.page = True
        if d.depth != 1:
            return self._further(d, role)
        rank = 0 if role in FRONT else 1 if d.bits >> ACTIVE & 1 else 2
        d.key = (rank, d.at)                        # the same order as in the list
        self.windows -= 1
        if self.takes is None or self.takes(d):
            self.front |= rank == 1
            if rank == 2 and role == "frame" and d.name:
                self.behind.append((d, role))
            else:                   # Qt tells parts of the window in front as if they were windows of their own ("filler", without a title)
                self._further(d, role)
        if not self.windows and not self.front:     # what lies behind an ordinary window is not listed (a11y_linux.snapshot)
            for w in self.behind:
                self._further(*w)

    def _further(self, d: Node, role: str):
        showing, up = d.bits >> SHOWING & 1, d.up
        inner = up is not None and up.inner
        if inner or role == "combo box":
            d.inner = d.depth
            if inner and d.depth - self._outer(d).depth > 3:
                return
        elif not (showing or role == "application" or d.page and d.bits >> VISIBLE & 1) or d.depth >= (72 if d.page else 40):
            return
        if not showing and not inner and d.page and self.away >= self.enough // 2:
            return
        if (role in self.texts or d.name and role not in self.unlisted) and self._listed(d):
            self.good += 1
            self.away += not showing
        if role in self.texts and role not in ("password text", "terminal") or role in self.blocks and not (d.name or "").strip():
            d.words = Words(d)
            d.words.have = ()
            self._push(d, "text")
        if role == "document web" and showing:
            d.page = True
        if not (role == "table" and not d.page):        # a spreadsheet's table has a million rows; what it holds is asked for if it is needed after all
            self._push(d, "kids")

    def _listed(self, d: Node) -> bool:
        """Will it get a line in the list? Of a page, what is scrolled out of view is listed too."""
        b = d.box
        return b is not None and b.width > 1 and b.height > 1 and bool(d.bits >> SHOWING & 1 or d.page and 0 <= b.x < self.wide)

    @staticmethod
    def _outer(d: Node) -> Node:
        while d.up is not None and d.up.inner:
            d = d.up
        return d

    def _count(self, d, buf, at):
        self.flying -= 1
        d.count = _i.unpack_from(buf, at + 4)[0] if buf is not None else 0
        if d.count <= 0:
            d.count, d.kids = max(0, d.count), []
        elif d.count <= KIDS:
            self.flying += 1
            self.bus.send(d.who, d.path, ACC, "GetChildren", "", b"", self._kids, d)
        else:                       # one by one, only the first ones
            got: list = [None] * KIDS
            left = [KIDS]

            def one(i, b, p):
                self.flying -= 1
                left[0] -= 1
                if b is not None:
                    n = _I.unpack_from(b, p)[0]
                    q = p + 5 + n
                    got[i] = b[p + 4:p + 4 + n].decode(), _said(b, q + -(q - p) % 4)
                if not left[0]:
                    self._found(d, got)
            self.flying += KIDS
            for i in range(KIDS):
                self.bus.send(d.who, d.path, ACC, "GetChildAtIndex", "i", _i.pack(i), one, i)

    def _kids(self, d, buf, at):
        self.flying -= 1
        self._found(d, _refs(buf, at) if buf is not None else [])

    def _found(self, d, refs):
        d.kids = [None if r is None or r[1].endswith("/null") else Node(self, r[0], r[1], d, i, (*d.key, i)) for i, r in enumerate(refs)]
        if d.up is None:
            self.windows = sum(k is not None for k in d.kids)
        for k in d.kids[:16 if d.inner else KIDS]:       # of a drop-down's choices the first ones are listed
            if k is not None:
                self._push(k, "basics")

    def _length(self, d, buf, at):
        self.flying -= 1
        n = _i.unpack_from(buf, at + 4)[0] if buf is not None else None
        most = 4000 if self.role_name(d) in self.texts else 2000
        if n is None or n <= 0 or n > most and most == 4000:
            d.words.n, d.words.have = n, (0, "") if n == 0 else None
            return
        d.words.n = n
        self.flying += 1

        def text(_, b, p):
            self.flying -= 1
            d.words.have = (min(n, most), _said(b, p)) if b is not None else None
            if most == 2000 and b is not None and len(d.words.have[1].strip(" \n\t\ufffc")) > 1 and self._listed(d):
                self.good += 1
        self.bus.send(d.who, d.path, TEXT, "GetText", "ii", _i.pack(0) + _i.pack(min(n, most)), text, d)

    # ---- when the list needs something that is not there yet ----
    def _take(self):
        """Wait for the next answers."""
        try:
            self.bus.read()
            self.silent = 0
        except Slow:
            self.silent += 1
            if len(self.bus.waiting) <= FEW and self.lost < 2:
                self.lost += 1
                self.silent = 0
                self.bus.give_up()
            elif self.silent > 2:
                raise _late() from None

    def until(self, there):
        while not there():
            if self.bus.tree is not self:
                raise Broken("something else is being read by now")
            self._go()
            if not self.flying:
                raise Broken("a question got no answer")
            self._take()

    def fetch(self, node: Node, there, kids: bool = False):
        """The list has come to this node: get it, and what comes after it."""
        if there():
            return
        if kids and not node.asked:
            self._push(node, "kids")
        elif not kids and node.left is None and node.up is not None:
            for k in node.up.kids[node.at:node.at + 30]:
                if k is not None and k.left is None:
                    self._push(k, "basics")
        self.until(there)

    def look_ahead(self):
        """Read on until there is enough for the whole list."""
        while (self.queue or self.flying) and self.good < self.enough:
            self._go()
            if not self.flying:
                break
            self._take()


NAME, COUNT, LENGTH, SCREEN = _two(ACC, "Name"), _two(ACC, "ChildCount"), _two(TEXT, "CharacterCount"), _I.pack(0)
SHOWING, VISIBLE, ACTIVE = 25, 30, 1       # the bits of the states; asked from the library in tree()
FRONT = {"window", "dialog", "alert", "file chooser", "popup menu"}       # what lies on top of the ordinary windows
ROLES: dict = {}
_bus: list = [None, None]       # the connection, and the address it leads to


def _library_name(role: int) -> str | None:
    """What the library calls this role; None: the program has to be asked."""
    from gi.repository import Atspi
    try:
        r = Atspi.Role(role)
        if r == Atspi.Role.EXTENDED:
            return None
        return Atspi.role_get_name(r)
    except Exception:  # noqa: BLE001  a role this library does not know yet
        return None


def address() -> str:
    """Where the accessibility bus of this session is."""
    if a := os.environ.get("AT_SPI_BUS_ADDRESS"):
        return a
    from gi.repository import Gio, GLib
    try:
        con = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        return con.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress", None, None, Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
    except GLib.Error as e:
        raise Broken(str(e)) from None


def connect() -> Bus:
    """The connection for reading in bulk, made at the first use."""
    global SHOWING, VISIBLE, ACTIVE
    if _bus[0] is None:
        from gi.repository import Atspi
        SHOWING, VISIBLE, ACTIVE = (int(getattr(Atspi.StateType, k)) for k in ("SHOWING", "VISIBLE", "ACTIVE"))
        _bus[0] = Bus(address())
    return _bus[0]


def tree(app, pid: int, **how) -> Tree:
    """The program's tree, ready to be walked. Broken if it cannot be read this way."""
    if os.environ.get("TANDEM_BULK") == "off":
        raise Broken("switched off")
    try:
        known = isinstance(app.app.bus_name, str)
    except Exception:  # noqa: BLE001
        known = False
    if not known:       # a library that does not tell the address of a thing
        raise Broken("switched off")
    return Tree(connect(), app, pid, **how)


def own(acc):
    """The library's own object for what the list was made from."""
    if not isinstance(acc, Node):
        return acc
    try:
        return acc.real()
    except LookupError:
        return Gone()
    except Exception as e:  # noqa: BLE001
        from .a11y_linux import GONE
        return Gone() if GONE.search(getattr(e, "message", "") or str(e)) else acc       # a busy program did not answer in time: it is asked again next time


def drop():
    """After a failure: the next reading starts with a new connection."""
    if _bus[0] is not None:
        _bus[0].close()
        _bus[0] = None
