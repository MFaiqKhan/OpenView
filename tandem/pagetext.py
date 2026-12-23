"""The text of a whole web page, as a person would read it: headings, paragraphs, lists, tables, one after the other.

The list that a11y_linux.snapshot makes is for clicking: every button and link with its place, a paragraph once whole and once more
in its links. For reading, the page is taken in differently: all of it, also what one would have to scroll to, in the order of the
page, without its menus and side parts, and with every word only once. A PDF that is open in the browser is read page by page.

It uses the connection of bulk.py: hundreds of questions at a time, so a long article is there in a fraction of a second."""
from __future__ import annotations

import heapq
import re
import time
from typing import NamedTuple

from . import bulk
from .bulk import ACC, COMPONENT, NAME, PROPS, SCREEN, TEXT, Broken, Slow
from .elements import SIGNS

HERE = "\ufffc"             # stands in a text for a thing in it (a link, a picture)
ROOM = 60_000               # characters of a page that are kept
MANY = 40_000               # things on a page that are asked about
HYPERLINK, DOCUMENT = "org.a11y.atspi.Hyperlink", "org.a11y.atspi.Document"

INLINE = {"static", "link", "image", "icon", "superscript", "subscript", "mark", "push button", "button", "toggle button", "entry", "text", "password text",
          "combo box", "check box", "radio button", "spin button", "slider", "label", "math", "suggestion", "content insertion", "content deletion", "level bar", "progress bar"}
BUTTONS = {"push button", "button", "toggle button"}
SILENT = {"separator", "scroll bar", "canvas", "video", "audio", "tool tip"}
ASIDE = {"navigation", "banner", "contentinfo", "complementary", "search", "dialog", "alertdialog", "menubar", "toolbar", "menu"}      # what a page says a part is
ASIDE_ROLES = {"dialog", "menu bar", "menu", "tool bar"}
CELLS = {"table cell", "row header", "column header", "table row header", "table column header"}
MARKS = re.compile(r"^\s*[•◦▪▫‣⁃●○■□–·*]\s+")
FOOTNOTE = re.compile(r"\[(\d+|[a-z]|note \d+|citation needed|edit)\]", re.I)
UNNAMED = "To get missing image descriptions, open the context menu."        # what Chrome says in place of a picture's words if the page gives none


class Found(NamedTuple):
    """One page."""
    text: str
    links: dict[str, str]        # the words of its links -> their addresses
    whole: bool                  # is it all of the page?
    title: str
    address: str
    main: int = 1 << 20          # characters of the page itself, without its menus and side parts
    sheets: int = 0              # it shows a PDF with so many pages, by itself or in a part of the page
    had: int = 0                 # so many of them are in the text
    full: bool = False           # there was no room for more
    pdf: bool = False            # it is a PDF and nothing else
    waits: bool = False          # it shows a PDF of which no page is there yet


class Knot:
    """One thing of the page."""
    __slots__ = ("who", "path", "key", "role", "bits", "name", "box", "kids", "text", "tags", "link", "left", "open", "gone", "pdf")

    def __init__(self, who, path, key):
        self.who, self.path, self.key = who, path, key
        self.role, self.bits, self.name, self.box, self.kids, self.text, self.tags, self.link = "", 0, "", None, [], None, {}, ""
        self.left, self.open, self.gone = None, 0, False        # left: of the first questions about it (None: not asked yet); open: of all of them
        self.pdf = None              # it shows a PDF: ([(number of a page, the page), ...] as far as they are known, how many it has)


def _pairs(buf, at: int) -> dict[str, str]:
    """a{ss}: the attributes of a thing."""
    end, p, out = at + 8 + bulk._I.unpack_from(buf, at)[0], at + 8, {}
    while p < end:
        n = bulk._I.unpack_from(buf, p)[0]
        k = buf[p + 4:p + 4 + n].decode("utf-8", "replace")
        p += 5 + n
        p += -(p - at) % 4
        n = bulk._I.unpack_from(buf, p)[0]
        out[k] = buf[p + 4:p + 4 + n].decode("utf-8", "replace")
        p += 5 + n
        p += -(p - at) % 8
    return out


class Page:
    """Takes in everything below one document, first what comes first on the page."""

    def __init__(self, bus: bulk.Bus, who: str, path: str, gecko: bool, room: int = ROOM):
        self.bus, self.gecko, self.room = bus, gecko, room
        self.queue, self.n, self.flying, self.said, self.whole = [], 0, 0, 0, False
        self.names = bulk.ROLES.setdefault("names", {})
        self.asked_role: dict[int, list] = {}
        self.top = Knot(who, path, ())
        self.seen = {path}
        self.bare: list[Knot] = []             # links whose address was not told
        self.linked = False
        self.sheets: list[Knot] | None = []    # the pages of a PDF in Firefox
        self.frames: list[Knot] = []           # a PDF in Chrome
        self.plugs: list[Knot] = []            # what shows it there
        self.is_pdf = False                    # and there is nothing else on this page

    def _push(self, d: Knot):
        self.n += 1
        heapq.heappush(self.queue, (d.key, self.n, d))

    def take(self, seconds: float = 3.0, stop=None) -> bool:
        """True: the page is here as a whole. Otherwise its beginning, as far as there was time and room."""
        self.whole = self._take(self.top, seconds, stop)
        if self.whole:
            self._ask_again()
        return self._pdfs(seconds, stop) and self.whole

    def _take(self, first: Knot, seconds: float, stop=None) -> bool:
        bus, t0, silent = self.bus, time.monotonic(), 0
        bus.forget()
        bus.tree, self.queue, self.flying, self.seen = self, [], 0, {first.path}
        self._push(first)
        while self.queue or self.flying:
            if self.said > self.room or self.n > MANY or time.monotonic() - t0 > seconds or stop is not None and stop.is_set():
                bus.forget()
                return False
            q = self.queue
            while q and self.flying < bulk.AHEAD:
                self._ask(heapq.heappop(q)[2])
            if not self.flying:
                break
            try:
                bus.read()
                silent = 0
            except Slow:
                silent += 1
                if len(bus.waiting) <= bulk.FEW:       # these will not be answered any more
                    bus.give_up()
                elif silent > 2:
                    bus.forget()
                    return False
        return True

    def prime(self):
        """Firefox begins to collect some facts (what a part of the page is, where a link goes) only when somebody asks for them
        for the first time, and that question is answered with nothing."""
        for _ in range(12):
            if self.bus.ask(self.top.who, self.top.path, ACC, "GetAttributes", "", b"", _pairs):
                return
            time.sleep(0.04)

    def _ask_again(self):
        """The same for the addresses of links: if not one of them was told, they are on their way."""
        for _ in range(8 if self.gecko and self.bare and not self.linked else 0):
            time.sleep(0.04)
            todo, self.bare = self.bare, []
            for d in todo:
                self._send(d, HYPERLINK, "GetURI", "i", bulk._i.pack(0), self._link)
            try:
                while self.flying:
                    self.bus.read()
            except Slow:
                self.bus.forget()
                self.flying = 0
            if self.linked:
                return

    # ---- a PDF in the browser's own viewer ----
    def _above(self, d: Knot, role: str) -> Knot | None:
        """The nearest thing of this kind around it."""
        at, hit = self.top, self.top if self.top.role == role else None
        while at is not None and len(at.key) < len(d.key) - 1:
            at = next((k for k in at.kids if k.key == d.key[:len(k.key)]), None)
            if at is not None and at.role == role:
                hit = at
        return hit

    def _pdfs(self, seconds: float, stop) -> bool:
        """False: not all of its pages are here."""
        cut = not self.whole
        for f in self.frames:             # Chrome has the words of all pages, one page after the other as it gets to them
            pages = [k for k in f.kids if not any(x.role == "status bar" for x in k.kids)]
            if cut:                       # there was no time or no room for the last ones
                pages = pages[:next((i for i, k in enumerate(pages) if not self._answered(k)), len(pages))] or [k for k in pages[:1] if self._words(k)]
            n = re.search(r"\d+", f.name)
            n = max(len(pages), int(n[0]) if n else 0)
            around = self._above(f, "internal frame") or self.top
            around.pdf, self.is_pdf = (list(enumerate(pages, 1)), n), self._only(around)
            self.whole = self.whole and len(pages) == n
        if self.plugs and not self.frames:
            self.is_pdf = self._only(self._above(self.plugs[0], "internal frame") or self.top)
        sheets, self.sheets = sorted(self.sheets, key=lambda d: d.key), None
        for holder in {id(h): h for d in sheets if (h := self._above(d, "document web")) is not None}.values():
            if self.kind(holder) == "application/pdf":              # else it is an ordinary page that calls its parts so, too
                mine = [d for d in sheets if self._above(d, "document web") is holder]
                here = self._unroll(mine, holder, 4 * seconds, stop)
                holder.pdf, self.is_pdf = (here, len(mine)), holder is self.top
                self.whole = len(here) == len(mine) and (self.whole or cut and self.said <= self.room)
        return self.whole

    def _only(self, d: Knot) -> bool:
        """Is there nothing else on the page?"""
        at = self.top
        while at is not d and len(at.kids) == 1:
            at = at.kids[0]
        return at is d

    def kind(self, d: Knot) -> str:
        return self.bus.ask(d.who, d.path, DOCUMENT, "GetAttributeValue", "s", bulk._str("MimeType"), bulk._said) or ""

    @staticmethod
    def _answered(d: Knot) -> bool:
        todo = [d]
        while todo:
            d = todo.pop()
            if d.left is None or d.left or d.open and not (d.role == "static" and d.name):      # of plain words the name is all there is
                return False
            todo += d.kids
        return True

    @staticmethod
    def _words(d: Knot) -> bool:
        todo = [d]
        while todo:
            d = todo.pop()
            if d.text or d.role == "static" and d.name:
                return True
            todo += d.kids
        return False

    def _unroll(self, sheets: list[Knot], holder: Knot, seconds: float, stop) -> list[tuple[int, Knot]]:
        """Firefox has the words of a page only while it is near the part in view. So each page is brought into view for a moment (about
        30 ms), and at the end the view is where it was. Nothing is clicked. A tab behind another one draws nothing: it has to wait."""
        if not self.top.bits >> bulk.SHOWING & 1:
            return []
        bus, t0, here, slow = self.bus, time.monotonic(), {}, []
        ask = lambda d, face, member, sig="", body=b"", read=None: bus.ask(d.who, d.path, face, member, sig, body, read)      # noqa: E731
        top = (holder.box or (0, 0, 0, 0))[1]
        view = next((d for d in sheets if d.box and d.box[1] + d.box[3] > top), sheets[0])
        self.said = 0
        showing = lambda: bool((ask(self.top, ACC, "GetState", read=lambda buf, at: bulk._QQ.unpack_from(buf, at + 4)[0]) or 0) >> bulk.SHOWING & 1)      # noqa: E731
        over = lambda: self.said > self.room or time.monotonic() - t0 > seconds or stop is not None and stop.is_set()      # noqa: E731

        def fetch(i: int, d: Knot, most: float) -> bool:
            asked, t1 = False, time.monotonic()
            while len(ask(d, ACC, "GetChildren", read=bulk._refs) or ()) < 2:         # the picture of the page, and its words
                if not asked:
                    ask(d, COMPONENT, "ScrollTo", "u", bulk._I.pack(TOP_EDGE))
                    asked = True
                elif time.monotonic() - t1 > most or stop is not None and stop.is_set() or not showing():
                    return False
                time.sleep(0.004)
            here[i] = Knot(d.who, d.path, d.key)
            return self._take(here[i], 1.0, stop) or bool(here.pop(i) and False)
        for i, d in enumerate(sheets, 1):
            if over() or len(slow) > 3 or slow and not showing():
                break
            if not fetch(i, d, 0.7):
                slow.append((i, d))
        for i, d in slow[:3]:              # large pictures take their time
            if not over() and showing():
                fetch(i, d, 2.0)
        for d in (view, self._above(holder, "internal frame")):              # in the viewer, and the page that the viewer stands in
            if d is not None and d.box:
                ask(d, COMPONENT, "ScrollToPoint", "uii", bulk._I.pack(0) + bulk._i.pack(d.box[0]) + bulk._i.pack(d.box[1]))
        return sorted(here.items())

    # ---- questions ----
    def _send(self, d, face, member, sig, body, then):
        self.flying += 1
        d.open += 1
        self.bus.send(d.who, d.path, face, member, sig, body, then, d)

    def _back(self, d):
        self.flying -= 1
        d.open -= 1

    def _ask(self, d: Knot):
        d.left = 4
        self._send(d, ACC, "GetRole", "", b"", self._role)
        self._send(d, ACC, "GetState", "", b"", self._state)
        self._send(d, PROPS, "Get", "ss", NAME, self._name)
        self._send(d, COMPONENT, "GetExtents", "u", SCREEN, self._place)

    def _role(self, d, buf, at):
        if buf is not None:
            d.role = bulk._I.unpack_from(buf, at)[0]
        self._got(d)

    def _state(self, d, buf, at):
        if buf is not None and bulk._I.unpack_from(buf, at)[0] >= 8:
            a, b = bulk._QQ.unpack_from(buf, at + 4)
            d.bits = a | b << 32
        self._got(d)

    def _name(self, d, buf, at):
        if buf is not None:
            d.name = bulk._said(buf, at + 4)
            if UNNAMED in d.name:
                d.name = d.name.replace(UNNAMED, "").strip()
        self._got(d)

    def _place(self, d, buf, at):
        if buf is not None:
            d.box = bulk._BOX.unpack_from(buf, at)
        self._got(d)

    def _got(self, d):
        self._back(d)
        d.left -= 1
        if d.left == 0:
            self._known(d)

    def _known(self, d: Knot):
        """What it is, is known now: what will be asked about it next?"""
        role = self.names.get(d.role)
        if role is None and d.role not in self.names:
            role = self.names[d.role] = bulk._library_name(d.role)
        d.role = role or ""
        if not role:                                   # only the program knows what it is
            self._send(d, ACC, "GetRoleName", "", b"", self._own_role)
            return
        self._further(d)

    def _own_role(self, d, buf, at):
        self._back(d)
        d.role = bulk._said(buf, at) if buf is not None else "unknown"
        self._further(d)

    def _further(self, d: Knot):
        role = d.role
        if not d.bits >> bulk.SHOWING & 1 and not d.bits >> bulk.VISIBLE & 1 or role in SILENT:
            d.gone = True
            return
        if not self.gecko and role in ("document frame", "embedded"):
            (self.frames if role == "document frame" else self.plugs).append(d)
        if role in ("landmark", "heading", "section", "panel", "grouping", "article") and (role != "section" or not self.gecko):
            self._send(d, ACC, "GetAttributes", "", b"", self._tags)
        if role == "link":
            self._send(d, HYPERLINK, "GetURI", "i", bulk._i.pack(0), self._link)
        if role in ("entry", "text", "password text", "spin button") or self.gecko and role not in ("table", "table row", "list", "image", "document web", "internal frame"):
            if role != "password text":
                self._send(d, TEXT, "GetText", "ii", bulk._i.pack(0) + bulk._i.pack(-1), self._text)
        elif role == "static":
            self.said += len(d.name)
        if role not in ("combo box", "image", "password text", "slider"):
            self._send(d, ACC, "GetChildren", "", b"", self._kids)

    def _tags(self, d, buf, at):
        self._back(d)
        if buf is not None:
            d.tags = _pairs(buf, at)
            if self.gecko and self.sheets is not None and d.role == "landmark" and "page" in d.tags.get("class", "").split():
                self.sheets.append(d)

    def _link(self, d, buf, at):
        self._back(d)
        if buf is not None:
            d.link = bulk._said(buf, at)
        if d.link:
            self.linked = True
        else:
            self.bare.append(d)

    def _text(self, d, buf, at):
        self._back(d)
        if buf is not None:
            d.text = bulk._said(buf, at)
            self.said += len(d.text)

    def _kids(self, d, buf, at):
        self._back(d)
        if buf is None:
            return
        for i, (who, path) in enumerate(bulk._refs(buf, at)):
            if path.endswith("/null") or path in self.seen:
                continue
            self.seen.add(path)
            k = Knot(who, path, (*d.key, i))
            d.kids.append(k)
            self._push(k)

    def address(self) -> str:
        """The page's web address."""
        for key in ("DocURL", "URI"):          # Firefox, Chrome
            if u := self.bus.ask(self.top.who, self.top.path, DOCUMENT, "GetAttributeValue", "s", bulk._str(key), bulk._said):
                return u
        return ""


# ---------------- from the things to lines ----------------
def _close(a: str, b: str) -> bool:
    """Would these two words stick together?"""
    return bool(a and b) and not a[-1].isspace() and not b[0].isspace() and b[0] not in ",.;:!?)]}'’”%…" and a[-1] not in "([{'‘“"


GAP = 2             # pixels between two words that do not belong together


class Lines:
    """Writes lines. Things in a line follow each other, a block begins a new one."""

    def __init__(self):
        self.out: list[str] = []
        self.now, self.box, self.last, self.label = "", None, "", ""

    def end(self):
        line = self.now.rstrip()
        if line.strip():
            self.out.append(line)
        self.now, self.box, self.last, self.label = "", None, "", ""

    def say(self, text: str, kind: str = "", box=None):
        """Words in the line that is being written."""
        text = SIGNS.sub("", text)          # icons drawn with a font of their own
        if not text:
            return
        if self.label and text.strip():         # the words beside a tick box, which it has as its name already
            label, self.label = self.label, ""
            if bulk_same(text, label):
                return
        if self.box is not None and box is not None and _below(box, self.box) and not self.now.endswith((" ", "\xa0")) and text[0] not in " \xa0\n,.;:!?)":
            self.end()              # Chrome leaves out boxes that only hold text: that a new line begins shows in where the words are
        if self.now and _close(self.now, text):
            if kind == "link" or self.last == "link":
                self.now += " · " if kind == self.last else " "
            elif self.box is not None and box is not None and box[0] - self.box[0] - self.box[2] > GAP:
                self.now += " "             # two boxes side by side
        parts = text.split("\n")
        for i, p in enumerate(parts):
            if i:
                keep = self.box
                self.end()
                self.box = keep
            if not self.now:            # what stands before the first word of a line counts only in code
                lead = p[:len(p) - len(p.lstrip(" \t\xa0"))]
                self.now = lead.replace("\xa0", " ") if len(lead) > 1 else ""
                p = p[len(lead):]
            self.now += re.sub(r"[ \t\xa0]+", " ", p)
        self.last = kind
        if box is not None and box[2] > 1 and box[3] > 1:
            self.box = box


def _below(new, old) -> bool:
    """Does it begin below the last line of the one before?"""
    return new[1] >= old[1] + old[3] - 3 or new[1] + new[3] <= old[1]


def _begins(page: Page, axis: int, gap: int) -> int:
    """Where the page begins, across (0) or down (1). It may be scrolled: what lies before the part in view belongs to it as long as it
    hangs together. What lies far away from everything else is text for screen readers only."""
    start, spans, todo = (page.top.box or (0, 0))[axis], [], [page.top]
    while todo:
        d = todo.pop()
        todo += d.kids
        b = d.box
        if b is not None and b[2] > 1 and b[3] > 1 and b[axis] < start:
            spans.append((b[axis] + b[axis + 2], b[axis]))
    for end, begin in sorted(spans, reverse=True):
        if start - end > gap:
            break
        start = min(start, begin)
    return start


class Writer:
    def __init__(self, page: Page):
        self.page, self.aside, self.names, self.main = page, [], {}, 0
        self.sheets = self.had = 0
        self.at = (_begins(page, 0, 400), _begins(page, 1, 1500))

    def text(self) -> str:
        w = Lines()
        self.content(self.page.top, w)
        w.end()
        main = "\n".join(w.out)
        rest = "\n".join(self.aside)
        self.main = len(main)
        if len(main) < 300 and rest:        # a page of menus only
            return main + ("\n" if main else "") + rest
        return main + (f"\n[left out: the page's menus and side parts, {len(rest):,} characters]" if len(rest) > 80 else "")

    def unseen(self, d: Knot) -> bool:
        """Text for screen readers only: a person at the screen does not see it."""
        b = d.box
        if b is None or b[2] <= 0 and b[3] <= 0:
            return False                    # it takes no room itself, but what is in it may
        return b[2] <= 1 and b[3] <= 1 or b[0] + b[2] < self.at[0] - 20 or b[1] + b[3] < self.at[1] - 20

    def pdf(self, pages: list[tuple[int, Knot]], n: int, w: Lines):
        """The pages of a PDF."""
        self.sheets, self.had, at, last = self.sheets + n, self.had + len(pages), self.at, 0
        self.at = (-1 << 40, -1 << 40)           # its pages move under the window: none of it is hidden because of its place
        w.end()
        for i, d in [*pages, (n + 1, None)]:
            if i > last + 1:
                w.out.append(f"[page {last + 1} is not in this text]" if i == last + 2 else f"[pages {last + 1} to {i - 1} are not in this text]")
            last = i
            if d is None:
                break
            sub = Lines()
            self.sheet(d, sub) if self.page.gecko else self.content(d, sub)
            sub.end()
            if any(not x.startswith("[picture: ") for x in sub.out):
                w.out += [f"[page {i}]", *sub.out]
            else:
                w.out.append(f"[page {i} has no text: a picture, or an empty page]")
        self.at = at

    def sheet(self, d: Knot, w: Lines):
        """A page of a PDF in Firefox: every line, often every word that looks different, stands in a small box of its own."""
        for k in d.kids:
            if k.gone:
                continue
            if k.role == "link":
                if k.link.startswith(("http://", "https://")):
                    self.names.setdefault(" ".join(k.name.split()) or k.link, k.link)
            elif said := (k.text or "").replace(HERE, ""):
                if w.box is not None and k.box is not None and _below(k.box, w.box):
                    w.end()
                w.say(said, box=k.box)
            self.sheet(k, w)

    def content(self, d: Knot, w: Lines, plain: bool = False):
        """What is in it, in its order."""
        if d.pdf is not None:
            return self.pdf(*d.pdf, w)
        if d.text is not None and (HERE in d.text or not d.kids or d.text.strip()):        # Firefox: the words, and a sign for each thing between them
            kids = iter(d.kids)
            parts = d.text.split(HERE)
            for i, p in enumerate(parts):
                w.say(p, box=None)
                if i < len(parts) - 1 and (k := next(kids, None)) is not None:
                    self.put(k, w, plain)
            for k in kids:
                self.put(k, w, plain)
        elif d.kids:
            for k in d.kids:
                self.put(k, w, plain)
        elif d.role in ("static", "label", "paragraph", "math", "superscript", "subscript", "mark", "section", "caption"):
            w.say(d.name, box=d.box)

    def flat(self, d: Knot) -> str:
        """Its content in one line."""
        w = Lines()
        self.content(d, w, plain=True)
        w.end()
        return " ".join(" ".join(w.out).split())

    def put(self, d: Knot, w: Lines, plain: bool = False):
        if d.gone or d.left is None:
            return
        if self.unseen(d):
            said = d.name.strip() or self.flat(d)
            if len(said) <= 60 and re.search(r"\d", said):         # a price or a rating written for screen readers; never whole sentences nobody can see
                w.say(said, box=None)
            return
        role = d.role
        if role in ("internal frame", "embedded") and not d.kids and d.box and d.box[2] > 500 and d.box[3] > 350:
            w.end()
            w.out.append("[here stands a part, perhaps a PDF, that loads only when it is in view: scroll to it]")
            return
        kind = d.tags.get("xml-roles", "").split(" ")[0]
        if (kind in ASIDE or role in ASIDE_ROLES) and not plain:
            sub = Lines()
            self.content(d, sub)
            sub.end()
            self.aside += sub.out
            return
        if role == "heading":
            said = self.flat(d) or d.name.strip()
            if plain:
                return w.say(said, box=d.box)
            w.end()
            level = d.tags.get("level", "")
            w.say("#" * (int(level) if level.isdigit() and int(level) <= 6 else 2) + " " + FOOTNOTE.sub("", said).strip())
            return w.end()
        if role == "table" and not plain:
            w.end()
            self.table(d, w)
            return w.end()
        if role in ("list", "list box") and not plain:
            w.end()
            self.list(d, w)
            return w.end()
        if role in INLINE:
            return self.inline(d, w, role)
        if role == "section" and d.tags.get("display") == "inline":        # a <span> with a name of its own
            return self.content(d, w, plain)
        w.end()
        if role == "block quote":
            sub = Lines()
            self.content(d, sub, plain)
            sub.end()
            w.out += ["> " + x for x in sub.out]
            return
        self.content(d, w, plain)
        w.end()

    def inline(self, d: Knot, w: Lines, role: str):
        name = " ".join(d.name.split())
        if role == "superscript" and FOOTNOTE.fullmatch(self.flat(d)):
            return
        if role in ("image", "icon", "math"):
            if name and role == "math":
                w.say(name, box=d.box)
            elif name and len(name.split()) > 1 and name not in w.now and name not in "\n".join(w.out[-3:]):
                w.say(f"[picture: {name[:200]}]", "link", d.box)
            return
        if role == "link":
            sub = Lines()
            self.content(d, sub)
            sub.end()
            said = " ".join(" ".join(sub.out).split())
            if name and d.link.startswith(("http://", "https://", "file://")):
                self.names.setdefault(name, d.link)
            bare = said.replace("[picture: ", "").rstrip("]")
            if FOOTNOTE.fullmatch(said or name):
                return
            if len(sub.out) > 1 and (len(said) > 80 or any(x.startswith("#") for x in sub.out)):         # a whole card is one link: keep its lines
                w.end()
                w.out += sub.out
                return
            if not said or name and said != name and (bare in name):
                said = name
            return w.say(said, "link", d.box)
        if role in BUTTONS:
            said = (name or self.flat(d)).strip("[] ")
            return w.say(f"[{said[:80]}]", "link", d.box) if said else None
        if role in ("entry", "text", "password text", "spin button", "combo box", "slider"):
            value = "" if role == "password text" else " ".join((d.text or "").replace(HERE, "").split())[:300]
            if name or value:
                w.say(f"[{name or 'field'}: {value or '...'}]", "link", d.box)
            return
        if role in ("check box", "radio button"):
            if name:
                w.say(f"({'x' if d.bits >> CHECKED & 1 else ' '}) {name}", "link", d.box)
                w.label = name
            return
        if role in ("level bar", "progress bar"):
            return w.say(name, "link", d.box) if name else None
        self.content(d, w) if d.kids or d.text else w.say(d.name, box=d.box)

    def list(self, d: Knot, w: Lines):
        rows = []
        for k in d.kids:
            if k.gone or k.left is None:
                continue
            sub = Lines()
            if k.role in ("list item", "tree item"):
                self.content(k, sub)
            else:                          # a list in a list, or the terms of a glossary
                self.put(k, sub)
            sub.end()
            if sub.out:
                rows.append((k, sub.out))
        words = [x for k, out in rows for x in out]
        if len(rows) > 3 and all(len(out) == 1 and len(out[0]) < 60 and only_links(k) for k, out in rows):       # a menu, not a list to read
            w.out.append(" · ".join(MARKS.sub("", x) for x in words))
            return
        for k, out in rows:
            first = MARKS.sub("", out[0])
            if first.endswith(" ·"):
                first = first[:-2]
            if k.role in ("list item", "tree item"):
                w.out.append(first if re.match(r"\d+[.)]\s", first) else "- " + first)
                w.out += ["  " + x for x in out[1:]]
            else:
                w.out += out

    def table(self, d: Knot, w: Lines):
        def rows(n):
            for k in n.kids:
                if k.role == "table row":
                    yield k
                elif k.role not in ("table", *CELLS) and not k.gone:
                    if k.role in ("caption",) or not k.kids:
                        if said := self.flat(k) or k.name.strip():
                            w.out.append(said)
                    else:
                        yield from rows(k)
        for r in rows(d):
            cells = []
            for c in r.kids:
                if c.gone or c.left is None:
                    continue
                sub = Lines()
                self.content(c, sub)
                sub.end()
                cells.append(sub.out or ([c.name.strip()] if c.name.strip() and not c.kids else []))
            if all(len(c) < 12 and sum(map(len, c)) < 240 for c in cells) or sum(bool(c) for c in cells) > 1 and all(len(c) < 2 for c in cells):
                row = [", ".join(x[2:] for x in c) if len(c) > 1 and all(x.startswith("- ") for x in c) else MARKS.sub("", " ".join(x.strip() for x in c)) for c in cells]
                while row and not row[-1]:
                    row.pop()
                if row:
                    w.out.append(row[-1] if not any(row[:-1]) else " | ".join(row))
            else:                          # a table that only lays the page out, or cells with whole paragraphs
                for c in cells:
                    w.out += c


CHECKED = 4
TOP_EDGE = 2            # Atspi.ScrollType


def bulk_same(a: str, b: str) -> bool:
    return "".join(a.split()) == "".join(b.split())


def only_links(d: Knot) -> bool:
    """Is there nothing but links in it?"""
    if d.text is not None and MARKS.sub("", d.text.replace(HERE, "") + " ").strip():
        return False
    kids = [k for k in d.kids if not k.gone]
    return bool(kids) and all(k.role in ("link", "image") or k.role in ("static",) and not MARKS.sub("", k.name + " ").strip() or
                              k.role in ("paragraph", "section") and only_links(k) for k in kids)


def read(doc, seconds: float = 3.0, stop=None, room: int = ROOM) -> Found:
    """All of a page. doc: the library's object for it. Broken: this way does not work here. TimeoutError: the page does not answer now."""
    global CHECKED
    try:
        who, path = doc.app.bus_name, doc.path
        if not isinstance(who, str):
            raise Broken("no address")
        gecko = doc.get_application().get_toolkit_name() == "Gecko"
    except Exception as e:  # noqa: BLE001  the page is gone, or the library cannot tell where it is
        raise Broken(str(e)) from None
    from gi.repository import Atspi, GLib
    CHECKED = int(Atspi.StateType.CHECKED)
    try:
        page = Page(bulk.connect(), who, path, gecko, room)
        if gecko:
            page.prime()
        whole = page.take(seconds, stop)
        where = page.address()
        if gecko and page.kind(page.top) == "application/pdf":
            page.is_pdf = True
        waits = page.is_pdf and page.top.pdf is None if gecko else bool(page.plugs) and not page.frames
    except (Broken, OSError) as e:
        bulk.drop()
        raise Broken(str(e)) from None
    except GLib.Error as e:
        raise TimeoutError(e.message) from None
    w = Writer(page)
    text = w.text()
    full, had = len(text) > room or page.said > room, w.had
    if len(text) > room and w.sheets:
        had = max(0, len(re.findall(r"^\[page \d+[]:]", text[:room], re.M)) - 1)
    return Found(text[:room], w.names, whole and len(text) <= room, " ".join(page.top.name.split()), where, w.main, w.sheets, had, full, page.is_pdf, waits)
