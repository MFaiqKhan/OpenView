"""What OpenView reads from the screen, the same on every system: a list of Elements.

Each visible, named or interactive element becomes an Element with a short numeric id. The brain picks
ids instead of guessing pixels whenever it can. Roles are named as on Linux (AT-SPI); the Windows side
translates its own names to these."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

INTERACTIVE = {
    "push button", "toggle button", "check box", "radio button", "menu", "menu item",
    "check menu item", "radio menu item", "page tab", "list item", "table cell",
    "tree item", "link", "entry", "text", "password text", "combo box", "spin button",
    "slider", "icon", "tool bar item", "toggle", "editbar", "document web", "heading",
    "label", "static", "image", "table row", "button", "terminal",
}
SKIP_SUBTREE = {"menu"}  # closed menus report off-screen children; walk them only when showing
PROSE = {"text", "paragraph", "label", "heading", "static", "terminal", "list item", "block quote", "table cell",
         "definition", "caption", "note", "seen text", "comment", "alert", "pre", "description value", "description term"}
TEXT_ROLES = {"entry", "text", "password text", "terminal", "editbar", "spin button"}


def mark_split(els: list[Element]):
    """Buttons of a tool bar with a small arrow at their right end (LibreOffice names only the button): they are wider than the others.
    In its side panel the arrow is a narrow button of its own, named "Menu" like all the others: it becomes a part of its button."""
    ends = {(e.win, e.box[0] + e.box[2], e.box[1], e.box[3]): e for e in els if e.role == "push button" and not e.page and e.box[2] >= 24}
    for e in [e for e in els if e.role == "toggle button" and not e.page and e.box[2] <= 20 and 20 <= e.box[3] <= 44]:
        if (main := ends.get((e.win, e.box[0], e.box[1], e.box[3]))) is not None and "disabled" not in e.states:
            main.box = (*main.box[:2], main.box[2] + e.box[2], main.box[3])
            main.states.add("split")
            els.remove(e)
    bars: dict[tuple, list[Element]] = {}
    for e in els:
        if "split" not in e.states and e.role in ("push button", "toggle button") and not e.page and 20 <= e.box[3] <= 44:
            bars.setdefault((e.win, e.box[1], e.box[3]), []).append(e)
    for (_, _, h), row in bars.items():
        small = min(e.box[2] for e in row)
        if len(row) >= 4 and small <= h + 4:
            for e in row:
                if e.role == "push button" and small + 8 <= e.box[2] <= small + 16:
                    e.states.add("split")


MANY = ("list item", "table cell", "tree item", "menu item", "seen text", "static", "label", "paragraph", "link", "shape", "slide", "icon")


def popup_place(size: tuple, boxes: list) -> tuple[int, int] | None:
    """Where a pop-up window of this size begins, as its program counts. GTK 3 counts the shadow of a menu too (7 px on each side), the
    window system does not. With exact sizes only, no right-click menu of LibreOffice was ever listed (26 December 2026)."""
    if exact := next((b for b in boxes if tuple(b[2:]) == tuple(size)), None):
        return tuple(exact[:2])
    near = [(size[0] - b[2] + size[1] - b[3], b) for b in boxes
            if 0 <= size[0] - b[2] <= 60 and 0 <= size[1] - b[3] <= 60 and abs((size[0] - b[2]) - (size[1] - b[3])) <= 12]
    if not near:
        return None
    b = min(near, key=lambda x: x[0])[1]
    return b[0] - (size[0] - b[2]) // 2, b[1] - (size[1] - b[3]) // 2


def fit(els: list, most: int) -> list:
    """At most so many elements, in their order. Long lists are shortened first: a dialog with 150 colors must not lose its OK button."""
    if len(els) <= most:
        return els
    # of a web page, what is scrolled out of view goes first: an open calendar at the end of a long page must keep its days
    out_of_view = [e for e in els if e.page and "offscreen" in e.states]
    if out_of_view:
        gone = {id(e) for e in out_of_view[max(0, most - (len(els) - len(out_of_view))):]}
        els = [e for e in els if id(e) not in gone]
        if len(els) <= most:
            return els
    # then buttons without a name: nobody can say what they do, and they pushed the cells of a table off the list
    bare = [e for e in els if "button" in e.role and not (e.page or e.name or e.value or e.place or e.near) and e.layer]
    if bare:
        gone = {id(e) for e in bare[max(0, most - (len(els) - len(bare))):]}
        els = [e for e in els if id(e) not in gone]
        if len(els) <= most:
            return els
    keep = [e for e in els if e.role not in MANY]
    room = max(0, most - len(keep))
    out = []
    for e in els:
        if e.role in MANY:
            if room <= 0:
                continue
            room -= 1
        out.append(e)
    return out[:most]


def col_number(s: str) -> int:
    """Column of a spreadsheet, counted from 0: A is 0, AA is 26."""
    n = 0
    for ch in s.upper():
        n = n * 26 + ord(ch) - 64
    return n - 1


def last_lines(text: str, limit: int = 3500) -> str:
    """Of a terminal the end counts: the last command and what it said. Empty lines and padding are dropped."""
    lines = [x.rstrip() for x in text.splitlines()]
    text = "\n".join(x for x in lines if x)
    return text if len(text) <= limit else "[...]\n" + text[-limit:].split("\n", 1)[-1]


def squeezed(text: str) -> str:
    return "".join(text.split())


def above(page: list[str], rest: list[str]) -> list[str]:
    """Two pages of a terminal put together; the last scroll often goes up by less than a page."""
    for k in range(min(len(page), len(rest)), 0, -1):
        if page[-k:] == rest[:k]:
            return page + rest[k:]
    return page + rest


def ends_of(text: str, limit: int) -> str:
    """The start and the end of a long output."""
    if len(text) <= limit:
        return text
    a, b = text[:limit * 2 // 5].rsplit("\n", 1)[0], text[-limit * 3 // 5:].split("\n", 1)[-1]
    return f"{a}\n[... {len(text) - len(a) - len(b)} characters left out ...]\n{b}"


# things that do something when clicked: what they say must still be what the model read
SAYS = ("push button", "button", "toggle button", "link", "menu item", "list item", "check box", "radio button", "page tab")


def other_words(was: str, now: str) -> bool:
    """Does it say something else? Numbers do not count: "Resend in 29 s", "Inbox (4)"."""
    a, b = (" ".join(re.sub(r"[\d\W_]+", " ", s).lower().split()) for s in (was or "", now or ""))
    return bool(a and b) and a != b


@dataclass
class Element:
    id: int
    role: str
    name: str
    box: tuple[int, int, int, int]  # x, y, w, h in screen pixels
    app: str
    pid: int
    states: set[str] = field(default_factory=set)
    actions: list[str] = field(default_factory=list)
    value: str | None = None  # text content for text fields (never for password fields)
    acc: object = field(default=None, repr=False, compare=False)
    win: str = ""            # title of the top-level window it belongs to
    layer: int = 1           # 0 = open menu or dialog (on top), 1 = normal window
    page: bool = False       # part of a web page (not of the browser's own bars)
    near: str = ""           # what a button or link on a page belongs to: the heading and text before it
    twin: bool = False       # the page has other controls with the same name
    form: int = 0            # which form of the page it is in (0 = none)
    options: list[str] = field(default_factory=list)  # choices of a closed drop-down
    off: tuple[int, int] = (0, 0)  # where its window sits on the screen
    place: str = ""          # a shape on a slide: where it is and how large
    host: tuple | None = field(default=None, repr=False, compare=False)   # a shape: (the slide, its number on it)
    raw: tuple | None = field(default=None, repr=False, compare=False)     # what the program said when it was read: x, y, w, h, name (now_at)
    doc: object = field(default=None, repr=False, compare=False)       # the web page it is in, as the browser lists it: it can be asked what is at a point
    moving: str = field(default="", repr=False, compare=False)     # a click at its place is no good: "listed" (it does not come to rest, the program says where it is), "drawn" (it is somewhere else, only the picture shows it), "covered", "behind" (covered since the model looked)
    still: object = field(default=None, repr=False, compare=False)     # known from the picture only: the picture it was seen in (aim.py)
    pane: tuple | None = field(default=None, compare=False)  # the part of the window it scrolls in, for programs that cannot scroll to it themselves

    @property
    def center(self) -> tuple[int, int]:
        x, y, w, h = self.box
        return x + w // 2, y + h // 2

    def line(self) -> str:
        if self.role == "sheet":
            return f"[{self.id}] spreadsheet {self.name!r}{f' ({self.place})' if self.place else ''}, its cells:\n{self.value or '(empty)'}"
        bits = [f"[{self.id}] {self.role}"]
        prose = self.role in PROSE
        if self.name:
            bits.append(repr(self.name[:400 if prose else 70]))
        elif self.role == "text" and self.win:
            bits.append(f"(text area of {self.win[:50]!r})" if self.box[3] > 48 else "(one-line field)")
        if self.value:
            bits.append("value=" + repr(self.value if self.role in ("text", "shape", "terminal") else self.value[:100]))
        if self.place:
            bits.append(f"({self.place})")
        if self.options:
            bits.append("options: " + " / ".join(self.options))
        if self.near and self.twin:
            bits.append(f"- belongs to: {self.near!r}")
        shown = {"checked", "selected", "disabled", "expanded", "required", "content unknown", "empty", "drop-down", "choices show when you click it"}
        if self.role in TEXT_ROLES or "button" in self.role:
            shown.add("focused")  # on list items "focused" reads like "selected" and misleads the model
        flags = sorted(self.states & shown)
        if "split" in self.states:
            flags.append("split button")
        if self.role == "toggle button" and "expandable" in self.states and "expanded" not in self.states:
            flags.append("folded: click to open")
        if flags:
            bits.append("(" + ",".join(flags) + ")")
        return " ".join(bits)


NAMELESS = {"push button", "button", "toggle button", "combo box", "check box", "radio button", "entry", "text", "spin button", "slider"}


def _own_object(name: str):
    """A field with a thing of the program. The list is made from facts read in bulk; whoever acts on a thing gets the library's own object."""
    def get(self):
        v = self.__dict__.get(name)
        if v is not None and hasattr(type(v), "real"):
            from .bulk import own
            v = self.__dict__[name] = own(v)
        return v

    def put(self, v):
        self.__dict__[name] = v
    return property(get, put)


Element.acc, Element.doc = _own_object("acc"), _own_object("doc")


def name_by_label(els: list[Element]):
    """Fields without a name get the words left of them (or right above them), as a person reads a form."""
    labels = [e for e in els if e.role == "label" and 1 < len(e.name) <= 60]
    for e in els:
        if e.name or e.page or e.role not in NAMELESS or e.box[3] > 60:
            continue
        x, y, w, h = e.box
        row = [(x - (b[0] + b[2]), k) for k in labels if k.win == e.win and abs((b := k.box)[1] + b[3] / 2 - y - h / 2) < h / 2 and -4 <= x - (b[0] + b[2]) < 90]
        if row:
            gap, k = min(row, key=lambda p: p[0])
            # not if something else stands between them: then the label belongs to that
            if any(o is not e and o is not k and o.role in NAMELESS and abs(o.center[1] - y - h / 2) < h / 2 and k.box[0] + k.box[2] - 4 <= o.box[0] and o.box[0] + o.box[2] <= x + 4 for o in els):
                continue
        else:
            above = [(y - (b[1] + b[3]), k) for k in labels if k.win == e.win and k.name.endswith(":") and abs((b := k.box)[0] - x) < 24 and -2 <= y - (b[1] + b[3]) < 16]
            if not above:
                continue
            gap, k = min(above, key=lambda p: p[0])
        e.name = k.name.rstrip(": ")
        if e.role == "toggle button" and w > 2.5 * h:
            e.states.add("drop-down")


def open_list(els) -> bool:
    """Is the list of a drop-down or a color palette open (not just a tooltip)?"""
    return any("in a list" in e.states and e.role in ("list item", "table cell", "menu item", "push button", "toggle button", "radio button", "check box", "entry") for e in els)


SIGNS = re.compile("[\ue000-\uf8ff\U000f0000-\U0010ffff]")      # places in the character set where icon fonts keep their drawings


FIELDS = TEXT_ROLES | {"combo box", "check box", "radio button", "spin button", "slider", "password text"}


def _inside(e: Element, n: Element) -> bool:
    (x, y, w, h), (a, b, c, d) = e.box, n.box
    return n.role in INTERACTIVE and n.role not in PROSE and e.name.strip() in n.name and x >= a - 2 and y >= b - 2 and x + w <= a + c + 2 and y + h <= b + d + 2


SAYS_ONLY = {"static", "paragraph", "label", "heading", "image", "caption", "section"}      # roles that only show words
EMPTY_ROWS = {"list item", "table row", "landmark", "paragraph", "section"}


def repeats(e: Element, before: list[Element]) -> bool:
    """On a web page: does this one only say again what was just listed at the same place (a paragraph, then its words), or nothing at all?
    Such lines were a quarter of the long lists, and the end of the page was cut off for them."""
    if not e.page or e.value or "focusable" in e.states or "focused" in e.states:
        return False
    if not e.name.strip():
        return e.role in EMPTY_ROWS and "selected" not in e.states and "checked" not in e.states
    if e.role == "static" and e.name.strip() in "\u2022\u25e6\u25aa\u2023\u00b7":
        return True         # the dot in front of a list row
    if e.role not in SAYS_ONLY:
        return False
    (x, y, w, h), said = e.box, squeezed(e.name)
    if e.role in ("static", "paragraph"):          # a piece of a paragraph that was listed as a whole, between two of its links
        for n in reversed(before[-60:]):
            if n.page and n.win == e.win and n.role in ("paragraph", "list item", "block quote", "table cell", "heading", "caption") and said in squeezed(n.name):
                a, b, c, d = n.box
                if x >= a - 3 and y >= b - 3 and x + w <= a + c + 3 and y + h <= b + d + 3:
                    return True
    for n in before[-4:]:
        a, b, c, d = n.box
        if n.page and n.win == e.win and said == squeezed(n.name) and x >= a - 3 and y >= b - 3 and x + w <= a + c + 3 and y + h <= b + d + 3:
            return True
    return False


def tidy_page(els: list[Element]) -> list[Element]:
    """Drop labels that only repeat the field next to them, and mark controls that share a name."""
    out = []
    for i, e in enumerate(els):
        if e.page and e.role == "static" and (not SIGNS.sub("", e.name).strip() or any(_inside(e, n) for n in out[-4:])):
            continue        # a drawn icon, or the words of the button or link that was just listed
        if e.page and e.role in ("label", "static"):      # Chrome tells a label, then its words, then the field they belong to
            n = next((n for n in els[i + 1:i + 4] if n.role not in ("label", "static")), None)
            if n is not None and n.page and n.name and (e.name.startswith(n.name) or n.name.startswith(e.name)) and \
                    (n.role in FIELDS or (e.role == "label" and n is els[i + 1] and n.role not in PROSE)):
                continue
        if repeats(e, out):
            continue
        if e.page and e.role == "list item" and not e.value and not {"focusable", "selected", "checked", "expandable"} & e.states and i + 1 < len(els) and \
                els[i + 1].page and els[i + 1].role in ("link", "button", "push button") and squeezed(els[i + 1].name) == squeezed(e.name):
            continue        # the row of a menu, and then the link that is all of it
        out.append(e)
    for i, e in enumerate(out):     # Chrome's settings: a small bubble points at the row behind which the search found something
        if e.page and e.role == "paragraph" and (m := re.fullmatch(r"(\d+) results?", e.name)):
            row = next((n for n in out[i + 1:i + 4] if n.page and n.role in ("link", "button", "push button")), None)
            if row is not None and 0 < e.center[1] - row.center[1] < 90:
                row.place = f"{m[1]} found by the search inside this: open it"
    seen: dict = {}
    for e in out:
        if e.page and e.near:
            seen.setdefault((e.role, e.name), []).append(e)
    for same in seen.values():
        for e in same:
            e.twin = len(same) > 1
    for i, e in enumerate(out, 1):
        e.id = i
    return out
