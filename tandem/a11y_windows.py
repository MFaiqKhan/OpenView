"""The semantic view of the screen on Windows, from UI Automation. Same functions as a11y_linux.

Real Windows hands over a whole window in one answer. Where that does not work (Wine, some old
programs) the window is read piece by piece, or from its classic controls."""
from __future__ import annotations

import contextlib
import re
import sys
import threading
import time

if not hasattr(sys, "coinit_flags"):
    sys.coinit_flags = 0   # any thread may read the screen; must be set before comtypes is loaded
import comtypes  # noqa: E402

from . import win32 as w32  # noqa: E402
from .backends import uia  # noqa: E402
from .elements import INTERACTIVE, other_words, PROSE, SAYS, SKIP_SUBTREE, TEXT_ROLES, Element, tidy_page  # noqa: E402,F401

PROPS = (uia.RECTANGLE, uia.PID, uia.CONTROL_TYPE, uia.NAME, uia.FOCUSED, uia.FOCUSABLE, uia.ENABLED, uia.CLASS, uia.PASSWORD, uia.HANDLE,
         uia.OFFSCREEN, uia.FRAMEWORK, uia.REQUIRED, uia.VALUE, uia.READ_ONLY, uia.EXPANDED, uia.SELECTED, uia.TOGGLE, uia.ARIA_ROLE, uia.HEADING)
ROLES = {"Button": "button", "CheckBox": "check box", "ComboBox": "combo box", "Edit": "entry", "Hyperlink": "link", "Image": "image", "ListItem": "list item",
         "MenuItem": "menu item", "RadioButton": "radio button", "Slider": "slider", "Spinner": "spin button", "TabItem": "page tab", "Text": "static",
         "TreeItem": "tree item", "DataItem": "table cell", "SplitButton": "button", "Document": "text"}
EM_GETSEL, EM_SETSEL, EM_SCROLLCARET = 0xB0, 0xB1, 0xB7

_tls = threading.local()
_shared: dict = {}


def _auto():
    """The automation object; made once, usable from every thread."""
    if not getattr(_tls, "ready", False):
        try:
            comtypes.CoInitializeEx(0)
        except OSError:
            pass   # this thread has its own kind of COM already, which works too
        _tls.ready = True
    if "a" not in _shared:
        a = uia.create()
        cond = a.ControlViewCondition()
        one, all_below = a.CreateCacheRequest(), a.CreateCacheRequest()
        for p in PROPS:
            one.AddProperty(p)
            all_below.AddProperty(p)
        try:
            all_below.put_TreeScope(7)   # the element and everything below it
            all_below.put_TreeFilter(cond)
        except (comtypes.COMError, OSError):
            all_below = None
        _shared.update(a=a, cond=cond, one=one, all=all_below, up=a.CreateTreeWalker(a.RawViewCondition()))
    return _shared


def _ask(call, prop: int, default):
    """A property, or the default if this thing has none or does not answer."""
    try:
        v = call(prop, True)
    except (comtypes.COMError, OSError, ValueError):
        return default
    return default if v is None or isinstance(v, comtypes.IUnknown) else v


class Node:
    """One thing in a window. Keeps what was read in one go, and asks again for `now`."""
    __slots__ = ("el", "cached", "whole", "kids", "hwnd", "seen")

    def __init__(self, el, cached: bool, whole: bool = False):
        self.el, self.cached, self.whole, self.kids, self.hwnd, self.seen = el, cached, whole, None, None, {}

    def get(self, prop: int, default=None):
        if prop not in self.seen:
            self.seen[prop] = _ask(self.el.GetCachedPropertyValueEx if self.cached else self.el.GetCurrentPropertyValueEx, prop, None)
        v = self.seen[prop]
        return default if v is None else v

    def now(self, prop: int, default=None):
        return _ask(self.el.GetCurrentPropertyValueEx, prop, default)

    def text(self, prop: int) -> str:
        v = self.get(prop, "")
        return v if isinstance(v, str) else ""

    def box(self, now: bool = False):
        r = (self.now if now else self.get)(uia.RECTANGLE)
        try:   # left, top, width, height
            return tuple(int(round(v)) for v in r)
        except (TypeError, ValueError, OverflowError):
            return None

    def gone(self) -> bool:
        """Its window, or its part of the page, does not exist any more. (No answer in time says nothing.)"""
        try:
            self.el.GetCurrentPropertyValueEx(uia.RECTANGLE, True)
        except comtypes.COMError as e:
            return (e.hresult or 0) & 0xFFFFFFFF == 0x80040201      # UIA_E_ELEMENTNOTAVAILABLE
        except (OSError, ValueError):
            pass
        return False

    def kind(self) -> str:
        return uia.CONTROL_TYPES.get(self.get(uia.CONTROL_TYPE), "")

    def handle(self) -> int:
        if self.hwnd is None:
            self.hwnd = self.now(uia.HANDLE, 0) or 0
        return self.hwnd

    def children(self) -> list["Node"]:
        if self.kids is None:
            self.kids = []
            try:
                s = _auto()
                arr = self.el.GetCachedChildren() if self.whole else self.el.FindAllBuildCache(2, s["cond"], s["one"])   # 2 = its children
                self.kids = [Node(arr.GetElement(i), True, self.whole) for i in range(min(arr.Length(), 600))] if arr else []
            except (comtypes.COMError, OSError, ValueError):
                pass
        return self.kids

    def parent(self) -> "Node | None":
        try:
            p = _auto()["up"].GetParentElement(self.el)
            return Node(p, False) if p else None
        except (comtypes.COMError, OSError, ValueError):
            return None

    def pattern(self, name: str):
        return uia.pattern(self.el, name)


class Control:
    """A classic control read through its window handle, for programs that tell UI Automation nothing. Like a Node, it keeps
    what was read when it was listed, and asks again for `now`."""

    def __init__(self, hwnd: int):
        self.hwnd = hwnd
        self.seen = {uia.RECTANGLE: w32.box_of(hwnd), uia.NAME: w32.control_text(hwnd) or ""}

    def handle(self) -> int:
        return self.hwnd

    def pattern(self, name: str):
        return None

    def parent(self):
        return None

    def now(self, prop: int, default=None):
        v = w32.control_text(self.hwnd) if prop == uia.NAME else None
        return default if v is None else v

    def text(self, prop: int) -> str:
        return self.seen.get(prop) or ""

    def gone(self) -> bool:
        return not w32.user32.IsWindowVisible(self.hwnd)

    def box(self, now: bool = False):
        if not now:
            return self.seen[uia.RECTANGLE]
        x, y, w, h = w32.box_of(self.hwnd)
        return (x, y, w, h) if w32.user32.IsWindowVisible(self.hwnd) else (x, y, 0, 0)      # hidden, or its window is closed


def _root(hwnd: int) -> Node | None:
    try:
        s = _auto()
        el = s["a"].ElementFromHandle(hwnd)
        if not el:
            return None
        if s["all"] is not None:
            try:
                return Node(el.BuildUpdatedCache(s["all"]), True, whole=True)
            except (comtypes.COMError, OSError, ValueError):
                pass   # too big or too slow in one answer
        return Node(el, False)
    except (comtypes.COMError, OSError, ValueError):
        return None


def _states(n, role: str = "", now: bool = True) -> set[str]:
    if isinstance(n, Control):
        out = {"showing", "visible"}
        if not w32.user32.IsWindowEnabled(n.hwnd):
            out.add("disabled")
        if w32.class_of(n.hwnd) == "Button" and w32.send_message(n.hwnd, 0xF0) == 1:   # BM_GETCHECK
            out.add("checked")
        if _focused_control(n.hwnd) == n.hwnd:
            out.add("focused")
        return out
    ask = n.now if now else n.get
    out = {"visible"} | ({"showing"} if not ask(uia.OFFSCREEN, False) else set())
    for prop, name in ((uia.FOCUSED, "focused"), (uia.FOCUSABLE, "focusable"), (uia.SELECTED, "selected"), (uia.REQUIRED, "required")):
        if ask(prop, False) is True:
            out.add(name)
    kind = n.kind()
    if ask(uia.TOGGLE, 0) == 1:
        out.add("checked")
    if kind == "RadioButton" and "selected" in out:
        out.discard("selected")
        out.add("checked")
    if ask(uia.EXPANDED, 3) == 1:
        out.add("expanded")
    if ask(uia.ENABLED, True) is False:
        out.add("disabled")
    if kind in ("Edit", "Document") and not ask(uia.READ_ONLY, True):
        out.add("editable")
    return out


def _focused_control(hwnd: int) -> int:
    import ctypes
    from ctypes import wintypes as wt

    class GUITHREADINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), *[(x, wt.HWND) for x in ("active", "focus", "capture", "menu", "move", "caret")], ("rc", wt.RECT)]
    g = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    tid = w32.user32.GetWindowThreadProcessId(hwnd, None)
    return g.focus or 0 if w32.user32.GetGUIThreadInfo(tid, ctypes.byref(g)) else 0


def _lines(s: str | None) -> str | None:
    return None if s is None else s.replace("\r\n", "\n").replace("\r", "\n")


def _is_edit(n) -> bool:
    return bool(n.handle()) and "edit" in w32.class_of(n.handle()).lower()


def full_text(n, limit: int = 200_000) -> str | None:
    """The whole text of a text area, with \\n between its lines."""
    if n is None:
        return None
    if _is_edit(n):
        s = _lines(w32.control_text(n.handle(), limit))
        if s is not None:
            return s
    try:
        t = n.pattern("text")
        if t is not None:
            s = t.DocumentRange().GetText(limit + 1) or ""
            return _lines(s) if len(s) <= limit else None
        v = n.pattern("value")
        return _lines(v.CurrentValue() or "") if v is not None else None
    except (comtypes.COMError, OSError, ValueError):
        return None


def _utf16(s: str) -> int:
    return len(s.encode("utf-16-le", "surrogatepass")) // 2


def select_range(n, start: int, end: int) -> bool:
    """Put the cursor at `start` and select up to `end` (counted in the text from full_text)."""
    if _is_edit(n):
        h = n.handle()
        raw = w32.control_text(h) or ""
        text = _lines(raw)
        wide = 2 if "\r\n" in raw and not w32.class_of(h).lower().startswith("rich") else 1   # what one line break counts for
        a, b = (_utf16(text[:i]) + (wide - 1) * text.count("\n", 0, i) for i in (start, end))
        if w32.send_message(h, EM_SETSEL, a, b) is not None:
            w32.send_message(h, EM_SCROLLCARET)
            sel = w32.send_message(h, EM_GETSEL)
            if sel is None or max(a, b) > 0xFFFF or (sel & 0xFFFF, sel >> 16 & 0xFFFF) == (a, b):
                return True
    try:
        t = n.pattern("text")
        if t is None:
            return False
        want = (full_text(n) or "")[start:end]
        doc = t.DocumentRange()
        r = doc.Clone()
        r.MoveEndpointByRange(1, doc, 0)          # the end to the start of the text: an empty range at 0
        if start:
            r.Move(0, start)                      # 0 = by character
        if end > start:
            r.MoveEndpointByUnit(1, 0, end - start)
            if _lines(r.GetText(-1) or "") != want:   # this program counts differently: look for the words instead
                r, skip = doc.Clone(), (full_text(n) or "")[:start].count(want)
                for i in range(skip + 1):
                    hit = r.FindText(want, False, False)
                    if not hit:
                        return False
                    if i < skip:
                        r.MoveEndpointByRange(0, hit, 1)
                r = hit
        r.Select()
        try:
            r.ScrollIntoView(True)
        except (comtypes.COMError, OSError):
            pass
        return True
    except (comtypes.COMError, OSError, ValueError):
        return False


def _value(n, role: str, now: bool = True) -> str | None:
    if role == "password text" or role not in TEXT_ROLES and role != "combo box":
        return None
    if role == "text":
        s = full_text(n)
        if s is not None and len(s) > 4000:
            s = s[:2800] + f"\n[... {len(s) - 3800} more characters ...]\n" + s[-1000:]
        return s
    if isinstance(n, Control):
        return (_lines(w32.control_text(n.hwnd)) or "")[:400]
    v = (n.now if now else n.get)(uia.VALUE)
    if role == "combo box" and not v:
        v = next((c.text(uia.NAME) for c in _choices(n) if c.get(uia.SELECTED, False) is True), v)
    return _lines(v)[:400] if isinstance(v, str) else None   # None: the program does not say, which is not "empty"


def _choices(n, limit: int = 300) -> list[Node]:
    """The items of a drop-down, also while it is closed (web pages list them; Windows' own boxes do not)."""
    out: list[Node] = []

    def walk(x, depth):
        for c in x.children():
            if len(out) >= limit:
                return
            if c.kind() in ("ListItem", "MenuItem"):
                out.append(c)
            elif depth < 4:
                walk(c, depth + 1)
    if isinstance(n, Node):
        walk(n, 0)
    return out


def _top_windows(pid: int) -> dict:
    """The windows of a program that lie on the desktop itself, by their number."""
    a = _auto()["a"]
    return {w.CurrentNativeWindowHandle(): w for w in _list(a.GetRootElement().FindAll(2, a.CreateTrueCondition())) if w.CurrentProcessId() == pid}


def _popup_choices(n, before) -> list[str]:
    """The items of an open drop-down list: below the box in the raw tree, or in a window that came with it. before: the windows there were
    already; a page has lists of its own."""
    try:
        a = _auto()["a"]
        items = a.CreatePropertyCondition(30003, 50007)          # ControlType = ListItem, in every view
        places = [n.el] + [w for h, w in _top_windows(n.el.CurrentProcessId()).items() if h not in before]
    except (AttributeError, comtypes.COMError, OSError, ValueError):
        return []
    for place in places:
        try:
            names = [(x.CurrentName() or "").strip()[:100] for x in _list(place.FindAll(4, items))]   # 4 = everything below
        except (comtypes.COMError, OSError, ValueError):
            continue
        if any(names):
            return names
    return []


def _list(arr) -> list:
    return [arr.GetElement(i) for i in range(min(arr.Length(), 600))] if arr else []


_told: dict[tuple, list[str]] = {}      # (window, name) of a drop-down -> its choices, as they were when it was open


def _is_open(ex) -> bool | None:
    try:
        return ex.CurrentExpandCollapseState() == 1
    except (comtypes.COMError, OSError):
        return None


def _until(true, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while not true():
        if time.monotonic() > end:
            return False
        time.sleep(0.03)
    return True


def _read_open(n) -> list[str]:
    """Edge and Chrome tell a <select>'s choices only while it is open (Chromium, AXNode::IsCollapsedMenuListSelect): open it, read them, close it again."""
    ex, items = n.pattern("expand"), []
    if ex is None:
        return items

    def there():
        items[:] = [c.text(uia.NAME).strip()[:100] for c in _choices(Node(n.el, False))]
        if not any(items):
            items[:] = _popup_choices(n, before)       # the open list is a window of its own
        return any(items)
    try:
        before = set(_top_windows(n.el.CurrentProcessId()))
        with contextlib.suppress(comtypes.COMError):   # it opened by itself just now
            ex.Expand()
        _until(there, 2)                               # a slow computer takes its time to draw it
    except (comtypes.COMError, OSError):
        pass
    finally:
        # told to close before it knows that it is open, it refuses, and the list would stay open over the page
        if _until(lambda: _is_open(ex) is not False, 0.3):
            with contextlib.suppress(comtypes.COMError, OSError):
                ex.Collapse()
            _until(lambda: _is_open(ex) is not True, 1)
    return items


def options(el: Element) -> tuple[list[str], str]:
    """All choices of a drop-down and the one that is chosen now."""
    n = Node(el.acc.el, False) if isinstance(el.acc, Node) else el.acc   # fresh, not what was read before
    items = [c.text(uia.NAME).strip()[:100] for c in _choices(n)]
    if not any(items) and isinstance(n, Node):
        items = _read_open(n)
    items = [x for x in items if x]
    if items and el.name:
        if len(_told) > 200:
            _told.clear()
        _told[el.win, el.name] = items
    return items, (_value(n, "combo box") or "").strip()[:100]


def _known(win: str, name: str, value: str | None) -> list[str]:
    """What this drop-down offered when it was open. Not if it shows something else now: then it is another one, or it was filled anew."""
    had = _told.get((win, name), [])
    return had[:15] if (value or "").strip()[:100] in had else []


def focus(el: Element) -> bool:
    """Give an element the keyboard focus without clicking it."""
    try:
        el.acc.el.SetFocus()
        return True
    except (AttributeError, comtypes.COMError, OSError):
        return False


def has_focus(el: Element) -> bool | None:
    """Does the keyboard write into this element? None: it cannot be told."""
    try:
        return bool(el.acc.el.CurrentHasKeyboardFocus())
    except (AttributeError, comtypes.COMError, OSError):
        return None


def now_at(el: Element) -> str:
    """Right before a click: the model looked at the screen seconds ago, and a page may have moved since. Its box is set
    to where it is now. Returns "" or why it must not be clicked."""
    n = el.acc
    was = n.box() if n is not None else None
    if not was:
        return ""
    last = was
    for _ in range(12):
        now = n.box(now=True)
        if not now or now == last:
            break
        last = now
        time.sleep(0.04)                   # still moving: wait until it rests
    if not now:
        return "it is no longer on the screen" if n.gone() else ""      # "": it does not tell
    if was[2] > 1 and was[3] > 1 and (now[2] <= 1 or now[3] <= 1):
        return "it is no longer on the screen"
    name = n.now(uia.NAME, "")
    if el.role in SAYS and isinstance(name, str) and other_words(n.text(uia.NAME), name):
        return f"it says {name.strip()[:80]!r} now"
    if now != was:
        moved = now[2:] == was[2:]
        el.box = (el.box[0] + now[0] - was[0], el.box[1] + now[1] - was[1], el.box[2], el.box[3]) if moved else now
        n.seen[uia.RECTANGLE] = now
        if el.page and n.now(uia.OFFSCREEN, False):
            el.states.add("offscreen")     # it has to be scrolled to again
    return ""


def bring_into_view(el: Element, top: bool = False) -> bool:
    """Scroll the page until this element shows, and update where it is."""
    n = el.acc
    s = n.pattern("scroll into view") if n is not None else None
    if s is None:
        return False
    try:
        s.ScrollIntoView()
    except (comtypes.COMError, OSError):
        return False
    last = None
    for _ in range(20):
        time.sleep(0.05)
        b = n.box(now=True)
        if b and b == last and not n.now(uia.OFFSCREEN, True):
            el.box = n.seen[uia.RECTANGLE] = b
            el.states.discard("offscreen")
            return True
        last = b
    return False


def parent_text(el: Element) -> str:
    """The text of the block that a link stands in ("" if that is the page itself)."""
    p = el.acc.parent() if el.acc is not None else None
    if p is None or p.kind() in ("Document", "Window"):
        return ""
    return " ".join(c.text(uia.NAME) for c in p.children() if c.kind() in ("Text", "Hyperlink"))[:500]


def read_value(el: Element) -> str | None:
    """The field's text right now (None for password fields or if it cannot be read)."""
    return _value(el.acc, el.role) if el.acc is not None else None


# ---------------- whole windows ----------------
FILE_VIEWS = {"SHELLDLL_DefView", "DUIViewWndClassName", "DirectUIHWND", "ComboBoxEx32"}


def file_dialog(pids: set[int] | None = None, fresh: bool = False) -> dict | None:
    """If an Open or Save window is showing: its title, its folder and the name of its file name field."""
    for h in w32.top_windows():
        if w32.class_of(h) != "#32770" or not w32.user32.IsWindowVisible(h) or (pids is not None and w32.pid_of(h) not in pids):
            continue
        kids = w32.child_windows(h)
        if not any(w32.class_of(k) in FILE_VIEWS for k in kids):
            continue
        folder = next((t.partition(":")[2].strip() for k in kids if w32.class_of(k) == "ToolbarWindow32" and re.match(r"^\w+: ?\S", t := w32.title_of(k))), "")
        return {"title": w32.title_of(h) or "file dialog", "folder": folder.replace("\\", "/"), "field": "File name", "hwnd": h}
    return None


def _role(n: Node, page: bool, browser: bool) -> str:
    kind = n.kind()
    role = ROLES.get(kind, "")
    aria = n.text(uia.ARIA_ROLE)
    level = n.get(uia.HEADING, 0)
    if (isinstance(level, int) and 80051 <= level <= 80059) or aria == "heading":
        return "heading"
    if kind == "Document" and (browser or page or n.text(uia.FRAMEWORK) in ("Chrome", "Gecko")):
        return "document web"
    if kind == "Edit":
        if n.get(uia.PASSWORD, False) is True:
            return "password text"
        if not page and _multiline(n):
            return "text"
    if kind == "Group" and aria == "form":
        return "form"
    if kind == "Custom" and aria in ("cell", "gridcell", "columnheader", "rowheader"):
        return "table cell"
    return role


def _multiline(n: Node) -> bool:
    h = n.get(uia.HANDLE, 0)
    if h and "edit" in w32.class_of(h).lower():
        return bool(w32.style_of(h) & 0x4)   # ES_MULTILINE
    b = n.box()
    return bool(b and b[3] > 60)


def snapshot(windows: list[dict], screen: tuple[int, int] = (1280, 800), max_elems: int = 400) -> list[Element]:
    """windows: the front window and what belongs to it, as {hwnd, title, app, pid, layer}."""
    W, H = screen
    out: list[Element] = []
    ctx = {"near": [], "forms": 0}

    def visible(box, page, off):
        if not box or box[2] <= 1 or box[3] <= 1:
            return None
        x, y, w, h = box
        if page and off:   # scrolled out of view, but on the page
            return box if 0 <= x < W else None
        if x < -5 or y < -5 or x >= W or y >= H:
            return None
        return max(0, x), max(0, y), min(w, W - max(0, x)), min(h, H - max(0, y))

    def add(win, n, role, name, box, layer, page, form, value=None, states=None):
        e = Element(len(out) + 1, role, name, box, win["app"], win["pid"], states if states is not None else _states(n, role, now=False), [], value, n, win["title"], layer)
        e.page, e.form = page, form
        if value is None and role in ("entry", "combo box"):
            e.states.add("content unknown")
        if page:
            if "showing" not in e.states:
                e.states.add("offscreen")
            if role == "combo box":
                e.options = [c.text(uia.NAME).strip()[:100] for c in _choices(n, 15)] or _known(e.win, name, e.value)
                if not e.options:
                    e.states.add("choices show when you click it")
            if role == "heading":
                ctx["near"] = [name]
            elif role in ("button", "link", "combo box", "check box", "radio button"):
                e.near = " | ".join(x[:60] for x in ctx["near"][:1] + ctx["near"][1:][-3:])
                if role == "button":
                    ctx["near"] = ctx["near"][:1] if form else []
            elif role in PROSE and role != "label" and len(name) > 1:
                ctx["near"].append(name)
        out.append(e)

    def walk(win, n, layer, page, form, depth):
        if len(out) >= max_elems or depth > 60:
            return
        browser = any(b in win["app"] for b in ("firefox", "chrome", "chromium", "msedge", "brave", "opera", "vivaldi"))
        run: list[Node] = []   # pieces of text that follow each other: one line for the reader

        def flush():
            words = " ".join(" ".join(t.text(uia.NAME).split()) for t in run).strip()
            boxes = [b for t in run if (b := t.box()) and b[2] > 1]
            if len(words) > (1 if page else 0) and boxes:
                off = all(t.get(uia.OFFSCREEN, False) is True for t in run)
                x1, y1 = min(b[0] for b in boxes), min(b[1] for b in boxes)
                box = visible((x1, y1, max(b[0] + b[2] for b in boxes) - x1, max(b[1] + b[3] for b in boxes) - y1), page, off)
                if box and (page or not off):
                    add(win, run[0], "paragraph" if page else "static", words[:500], box, layer, page, form)
            run.clear()

        for c in n.children():
            role = _role(c, page, browser)
            if role == "static":
                run.append(c)
                continue
            flush()
            off = c.get(uia.OFFSCREEN, False) is True
            if off and not page and role != "document web":
                continue
            name = " ".join(c.text(uia.NAME).split()) if role != "text" else c.text(uia.NAME).strip()
            box = visible(c.box(), page, off)
            if role == "document web":
                ctx["near"] = []
                if box and not off:
                    add(win, c, role, name, box, layer, True, form, states=_states(c, role, now=False) - {"editable"})
                walk(win, c, layer, True, form, depth + 1)
                continue
            if role == "form":
                ctx["forms"] += 1
                walk(win, c, layer, page, ctx["forms"] if page else form, depth + 1)
                continue
            if role and box and (name or role in TEXT_ROLES or role in ("button", "combo box", "link")):
                if role == "heading" and not name:
                    name = " ".join(x.text(uia.NAME) for x in c.children()).strip()
                add(win, c, role, name, box, layer, page, form, _value(c, role, now=False))
            if role in ("combo box", "heading", "button", "link", "check box", "radio button") and page or role in ("text", "entry", "password text"):
                continue   # what is inside repeats its name or its value
            walk(win, c, layer, page, form, depth + 1)
        flush()

    for win in windows:
        before = len(out)
        root = _root(win["hwnd"])
        if root is not None:
            walk(win, root, win["layer"], False, 0, 0)
        if len(out) == before:
            _controls(win, add, visible)
    for i, e in enumerate(out[:-1]):   # "Full name" in front of the field "Full name" says nothing new
        if e.page and e.role == "paragraph" and out[i + 1].role not in PROSE - TEXT_ROLES and out[i + 1].name and \
                (e.name.rstrip(": *").lower() == out[i + 1].name.rstrip(": *").lower()):
            e.role = "label"
    return tidy_page(out)


def _controls(win: dict, add, visible):
    """The classic controls of a window, for programs that tell UI Automation nothing."""
    label = ""
    for h in w32.child_windows(win["hwnd"]):
        if not w32.user32.IsWindowVisible(h):
            continue
        cls, style, role = w32.class_of(h), w32.style_of(h), ""
        low = cls.lower()
        if "edit" in low and "combo" not in low:
            role = "password text" if style & 0x20 else "text" if style & 0x4 else "entry"
        elif low == "button":
            kind = style & 0xF
            role = "check box" if kind in (2, 3, 5, 6) else "radio button" if kind in (4, 9) else "" if kind == 7 else "button"
        elif low == "static":
            role = "static"
        elif low == "combobox":
            if any("edit" in w32.class_of(k).lower() for k in w32.child_windows(h)):
                continue   # its text field comes next and gets the label
            role = "combo box"
        if not role:
            continue
        name = (w32.control_text(h) or "" if role not in ("text", "entry", "password text", "combo box") else label).replace("&", "").strip()
        n, box = Control(h), visible(w32.box_of(h), False, False)
        if box and (name or role in TEXT_ROLES):
            add(win, n, role, name[:400], box, win["layer"], False, 0, _value(n, role), _states(n))
        label = name.rstrip(":") if role == "static" else ""


def windows(skip_apps=()) -> list[dict]:
    return []


def link_url(el: Element) -> str:
    """The web address of a link on a page: Edge and Chrome give it as the link's value."""
    if el is None or el.role != "link" or el.acc is None or isinstance(el.acc, Control):
        return ""
    try:
        v = el.acc.now(uia.VALUE)
    except Exception:  # noqa: BLE001
        return ""
    return v if isinstance(v, str) and re.match(r"https?://", v) else ""


def is_busy(doc) -> bool:
    """Not asked on Windows: pages are not read as a whole there yet (pages.py)."""
    return False


def links_in(el: Element, limit: int = 80) -> list[str]:
    """Not read on Windows yet: the post's links come from the screen list only."""
    return []
