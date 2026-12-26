"""The semantic view of the screen on a Mac, from Apple's Accessibility interface. Same functions as a11y_linux.

Places are in points, counted from the top left corner of the main screen, as the mouse counts them. A program tells about its windows only if
the user has allowed OpenView in System Settings > Privacy & Security > Accessibility."""
from __future__ import annotations

import re
import time

import ApplicationServices as AX
from Foundation import NSURL

from .elements import INTERACTIVE, last_lines, other_words, PROSE, SAYS, SKIP_SUBTREE, TEXT_ROLES, Element, name_by_label, tidy_page  # noqa: F401
from .mac_keys import BROWSERS, TERMINALS
from .mac_lazy import guard

guard()

ROLES = {"AXButton": "button", "AXCheckBox": "check box", "AXRadioButton": "radio button", "AXPopUpButton": "combo box", "AXComboBox": "combo box", "AXTextField": "entry",
         "AXTextArea": "text", "AXLink": "link", "AXImage": "image", "AXMenuItem": "menu item", "AXMenuBarItem": "menu", "AXMenuButton": "button", "AXStaticText": "static",
         "AXCell": "table cell", "AXHeading": "heading", "AXWebArea": "document web", "AXSlider": "slider", "AXIncrementor": "spin button", "AXDisclosureTriangle": "toggle button",
         "AXDateField": "entry", "AXTimeField": "entry", "AXColorWell": "button", "AXRow": "table row"}
SUBROLES = {"AXSecureTextField": "password text", "AXTabButton": "page tab", "AXToggle": "toggle button", "AXSwitch": "check box", "AXOutlineRow": "tree item"}
ASK = ["AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXPosition", "AXSize", "AXChildren", "AXEnabled", "AXFocused", "AXSelected", "AXExpanded", "AXHelp",
       "AXPlaceholderValue", "AXTitleUIElement", "AXRequired", "AXIdentifier"]
BUTTONS = {"AXCloseButton": "Close window", "AXMinimizeButton": "Minimize window", "AXZoomButton": "Zoom window", "AXFullScreenButton": "Full screen"}
POPUPS = ()
WOKEN: set[int] = set()


def program(pid: int):
    a = AX.AXUIElementCreateApplication(pid)
    AX.AXUIElementSetMessagingTimeout(a, 1.5)
    return a


def get(el, name: str, default=None):
    if el is None:
        return default
    err, v = AX.AXUIElementCopyAttributeValue(el, name, None)
    return default if err or v is None else v


def put(el, name: str, value) -> bool:
    return AX.AXUIElementSetAttributeValue(el, name, value) == 0


def many(el, names=ASK) -> dict:
    """All of these facts in one question."""
    err, vs = AX.AXUIElementCopyMultipleAttributeValues(el, names, 0, None)
    if err or vs is None:
        return {}
    return {n: v for n, v in zip(names, vs) if v is not None and not _is_error(v)}


def _is_error(v) -> bool:
    try:
        return AX.CFGetTypeID(v) == AX.AXValueGetTypeID() and AX.AXValueGetType(v) == AX.kAXValueAXErrorType
    except (TypeError, ValueError, AttributeError):
        return False


def _point(v):
    ok, p = AX.AXValueGetValue(v, AX.kAXValueCGPointType, None) if v is not None else (False, None)
    return (p.x, p.y) if ok else None


def _size(v):
    ok, s = AX.AXValueGetValue(v, AX.kAXValueCGSizeType, None) if v is not None else (False, None)
    return (s.width, s.height) if ok else None


def box_of(el, facts: dict | None = None):
    f = facts if facts is not None else many(el, ["AXPosition", "AXSize"])
    p, s = _point(f.get("AXPosition")), _size(f.get("AXSize"))
    return tuple(int(round(v)) for v in (*p, *s)) if p and s else None


def pid_of(el) -> int:
    err, pid = AX.AXUIElementGetPid(el, None)
    return 0 if err else pid


def actions(el) -> list[str]:
    err, names = AX.AXUIElementCopyActionNames(el, None)
    return [] if err or names is None else [str(n) for n in names]


def act(el, name: str) -> bool:
    return AX.AXUIElementPerformAction(el, name) == 0


def windows_of(pid: int) -> list:
    return list(get(program(pid), "AXWindows") or [])


def front_pid() -> int:
    """The program that gets the keys now."""
    el = get(AX.AXUIElementCreateSystemWide(), "AXFocusedApplication")
    return pid_of(el) if el is not None else 0


def wake(pid: int, ready=None, limit: float = 2.5) -> bool:
    """Chrome and programs built on it (VS Code, Slack) tell nothing about the inside of their windows until somebody says that it is needed."""
    if pid in WOKEN:
        return False
    WOKEN.add(pid)
    a = program(pid)
    if not (put(a, "AXManualAccessibility", True) | put(a, "AXEnhancedUserInterface", True)):
        return False
    t = time.time()
    while ready is not None and time.time() - t < limit:
        if ready():
            return True
        time.sleep(0.1)
    return ready is None


# ---------------- one element ----------------
def _text(v) -> str:
    return str(v) if isinstance(v, str) else ""


def _name(f: dict, role: str) -> str:
    if role in ("static", "heading"):
        own = _text(f.get("AXValue")) or _text(f.get("AXTitle")) or _text(f.get("AXDescription"))
        if own or role == "static":
            return own
    if f.get("AXSubrole") in BUTTONS:
        return BUTTONS[f["AXSubrole"]]
    name = _text(f.get("AXTitle")) or _text(f.get("AXDescription"))
    if not name and f.get("AXTitleUIElement") is not None:
        t = f["AXTitleUIElement"]
        name = _text(get(t, "AXValue")) or _text(get(t, "AXTitle"))
    return name or _text(f.get("AXPlaceholderValue")) or _text(f.get("AXHelp"))


def _role(f: dict, app: str, page: bool) -> str:
    role = SUBROLES.get(f.get("AXSubrole"), "") or ROLES.get(f.get("AXRole"), "")
    if role == "text":
        if any(t in app for t in TERMINALS):
            return "terminal"
    if role == "button" and f.get("AXRole") == "AXCheckBox":
        return "toggle button"
    return role


def _value(f: dict, role: str) -> str | None:
    if role == "password text" or role not in TEXT_ROLES and role != "combo box":
        return None
    v = f.get("AXValue")
    if v is None:
        return _text(f.get("AXTitle")) or None if role == "combo box" else None
    s = str(v).replace("\r\n", "\n").replace("\r", "\n")
    if role == "terminal":
        return last_lines(s)
    if role == "text":
        return s if len(s) <= 4000 else s[:2800] + f"\n[... {len(s) - 3800} more characters ...]\n" + s[-1000:]
    return s[:400]


def _states_of(f: dict, role: str) -> set[str]:
    out = {"visible", "showing"}
    if f.get("AXEnabled") is not None and not f["AXEnabled"]:
        out.add("disabled")
    for k, name in (("AXFocused", "focused"), ("AXSelected", "selected"), ("AXExpanded", "expanded"), ("AXRequired", "required")):
        if f.get(k):
            out.add(name)
    if role in ("check box", "radio button", "toggle button", "page tab"):
        try:
            if int(f.get("AXValue") or 0) == 1:
                out.add("selected" if role == "page tab" else "checked")
        except (TypeError, ValueError):
            pass
    if role in TEXT_ROLES and "disabled" not in out:
        out.add("editable")
    return out


def typing_in(pids) -> str | None:
    """What stands in the field that gets the keys now."""
    pid = front_pid()
    if pids and pid not in pids:
        return None
    el = get(program(pid), "AXFocusedUIElement")
    v = get(el, "AXValue") if el is not None else None
    return v if isinstance(v, str) else None


def line_field():
    """The field of one line that gets the keys now, if it is the program's own and not one of a page (mac_typing.py)."""
    from .mac_typing import Field
    el = get(program(front_pid()), "AXFocusedUIElement")
    f = many(el, ["AXRole", "AXSubrole", "AXValue", "AXSelectedTextRange", "AXDOMClassList"]) if el is not None else {}
    if f.get("AXRole") not in ("AXTextField", "AXComboBox") or "AXDOMClassList" in f:
        return None
    v, r = f.get("AXValue"), f.get("AXSelectedTextRange")
    secret = f.get("AXSubrole") == "AXSecureTextField"
    if not isinstance(v, str) and not (v is None and secret):
        return None
    ok, at = AX.AXValueGetValue(r, AX.kAXValueCFRangeType, None) if r is not None else (False, None)
    return Field(el, str(v or ""), ((at.location, at.length) if hasattr(at, "location") else tuple(at)) if ok else None, secret)


def write_in(pids, text: str) -> bool:
    """Put this into the field that gets the keys now, at once instead of key by key, with the cursor after it."""
    pid = front_pid()
    el = get(program(pid), "AXFocusedUIElement") if not pids or pid in pids else None
    return el is not None and isinstance(get(el, "AXValue"), str) and put(el, "AXValue", text) and select_range(el, len(text), len(text))


def _states(acc, role: str = "") -> set[str]:
    f = many(acc)
    return _states_of(f, role or _role(f, "", False))


def full_text(acc, limit: int = 200_000) -> str | None:
    """The whole text of a text area, with \\n between its lines."""
    v = get(acc, "AXValue")
    if not isinstance(v, str) or len(v) > limit:
        return None
    return str(v).replace("\r\n", "\n").replace("\r", "\n")


text_of = full_text


def _utf16(s: str) -> int:
    return len(s.encode("utf-16-le", "surrogatepass")) // 2


def select_range(acc, start: int, end: int) -> bool:
    """Put the cursor at `start` and select up to `end` (counted in the text from full_text)."""
    text = full_text(acc)
    if text is None:
        return False
    a, b = _utf16(text[:start]), _utf16(text[:end])
    if not put(acc, "AXSelectedTextRange", AX.AXValueCreate(AX.kAXValueCFRangeType, (a, b - a))):
        return False
    got = selected_range(acc)
    return got is None or got == (start, end)


def selected_range(acc) -> tuple[int, int] | None:
    """Which characters of a text are selected; None if it does not tell."""
    v = get(acc, "AXSelectedTextRange")
    ok, r = AX.AXValueGetValue(v, AX.kAXValueCFRangeType, None) if v is not None else (False, None)
    text = full_text(acc) if ok else None
    if text is None:
        return None
    at, n = (r.location, r.length) if hasattr(r, "location") else r
    raw = text.encode("utf-16-le", "surrogatepass")
    first = len(raw[:at * 2].decode("utf-16-le", "replace"))
    return first, first + len(raw[at * 2:(at + n) * 2].decode("utf-16-le", "replace"))


def read_value(el: Element) -> str | None:
    """The field's text right now (None for password fields or if it cannot be read)."""
    return _value(many(el.acc), el.role) if el.acc is not None else None


def set_text(el: Element, text: str) -> bool:
    if el.acc is None or "password" in el.role or el.page:       # a page does not notice that its field was changed this way
        return False
    err, able = AX.AXUIElementIsAttributeSettable(el.acc, "AXValue", None)
    return not err and bool(able) and put(el.acc, "AXValue", text)


def focus(el: Element) -> bool:
    """Give an element the keyboard focus without clicking it."""
    return el.acc is not None and put(el.acc, "AXFocused", True)


def has_focus(el: Element) -> bool | None:
    """Does the keyboard write into this element? None: it cannot be told."""
    v = get(el.acc, "AXFocused")
    return None if v is None else bool(v)


def do_action(el: Element, prefer=("press", "pick", "confirm")) -> bool:
    have = actions(el.acc) if el.acc is not None else []
    for p in prefer:
        name = {"click": "AXPress", "press": "AXPress", "activate": "AXPress", "toggle": "AXPress", "pick": "AXPick", "confirm": "AXConfirm"}.get(p)
        if name in have:
            return act(el.acc, name)
    return False


def options(el: Element) -> tuple[list[str], str]:
    """All choices of a drop-down and the one that is chosen now. Most are listed only while it is open: open it, read them, close it again."""
    now = (read_value(el) or "").strip()[:100]
    items = _items(el.acc)
    if not items and act(el.acc, "AXPress"):
        t = time.time()
        while time.time() - t < 1.0 and not items:
            time.sleep(0.05)
            items = _items(el.acc) or _open_menu(el.pid)
        m = _menu_of(el.acc) or _find_menu(el.pid)
        if m is not None:
            act(m, "AXCancel")
    return items, now


def _menu_of(acc):
    return next((c for c in get(acc, "AXChildren") or [] if get(c, "AXRole") == "AXMenu"), None)


def _find_menu(pid: int):
    """An open menu that belongs to the program itself and not to its menu bar."""
    a = program(pid)
    el = get(a, "AXFocusedUIElement")
    for _ in range(12):
        if el is None:
            break
        if get(el, "AXRole") == "AXMenu":
            return el
        el = get(el, "AXParent")
    return next((c for c in get(a, "AXChildren") or [] if get(c, "AXRole") == "AXMenu"), None)


def _entries(menu) -> list[str]:
    return [n[:100] for c in (get(menu, "AXChildren") or [])[:300] if (n := (_text(get(c, "AXTitle")) or _text(get(c, "AXValue"))).strip())]


def _items(acc) -> list[str]:
    m = _menu_of(acc)
    return _entries(m) if m is not None else []


def _open_menu(pid: int) -> list[str]:
    m = _find_menu(pid)
    return _entries(m) if m is not None else []


def now_at(el: Element) -> str:
    """Right before a click: the model looked at the screen seconds ago, and a page may have moved since. Its box is set to where it is now.
    Returns "" or why it must not be clicked."""
    was = el.raw
    if el.acc is None or not was:
        return ""
    last, still = was[:4], False
    for _ in range(12):
        f = many(el.acc, ["AXPosition", "AXSize", "AXTitle", "AXDescription", "AXValue", "AXSubrole", "AXPlaceholderValue", "AXHelp", "AXTitleUIElement"])
        now = box_of(el.acc, f)
        if now is None or now == last:
            still = True
            break
        last = now
        time.sleep(0.04)
    if now is None:
        return "it is no longer on the screen" if AX.AXUIElementCopyAttributeValue(el.acc, "AXRole", None)[0] == AX.kAXErrorInvalidUIElement else ""
    if was[2] > 1 and was[3] > 1 and (now[2] <= 1 or now[3] <= 1):
        return "it is no longer on the screen"
    name = _name(f, el.role)
    if el.role in SAYS and other_words(was[4], name):
        return f"it says {name.strip()[:80]!r} now"
    if not still:
        el.moving = "listed"
    if now != was[:4]:
        same = now[2:] == was[2:4]
        el.box = (el.box[0] + now[0] - was[0], el.box[1] + now[1] - was[1], el.box[2], el.box[3]) if same else now
        el.raw = (*now, was[4])
    return ""


def bring_into_view(el: Element, top: bool = False) -> bool:
    """Scroll the page until this element shows, and update where it is."""
    if el.acc is None or not act(el.acc, "AXScrollToVisible"):
        return False
    last = None
    for _ in range(20):
        time.sleep(0.05)
        b = box_of(el.acc)
        if b and b == last:
            el.box, el.raw = b, (*b, el.raw[4] if el.raw else el.name)
            if el.pane and not _overlap(b, el.pane):
                return False
            el.states.discard("offscreen")
            return True
        last = b
    return False


def _overlap(a, b) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def parent_text(el: Element) -> str:
    """The text of the block that a link stands in ("" if that is the page itself)."""
    p = get(el.acc, "AXParent")
    if p is None or get(p, "AXRole") in ("AXWebArea", "AXWindow"):
        return ""
    return " ".join(x for c in (get(p, "AXChildren") or [])[:60] if (x := _name(many(c), ROLES.get(get(c, "AXRole"), ""))))[:500]


def _url(acc) -> str:
    v = get(acc, "AXURL")
    s = str(v.absoluteString()) if isinstance(v, NSURL) else _text(v)
    return s if re.match(r"https?://", s) else ""


def link_url(el: Element) -> str:
    """The web address of a link on a page ("" for anything else)."""
    return _url(el.acc) if el is not None and el.role == "link" and el.acc is not None else ""


def links_in(el: Element, limit: int = 80) -> list[str]:
    out, todo, seen = [], [el.acc] if el is not None and el.acc is not None else [], 0
    while todo and seen < limit:
        acc = todo.pop()
        seen += 1
        if get(acc, "AXRole") == "AXLink" and (u := _url(acc)):
            out.append(u)
        todo += list(reversed((get(acc, "AXChildren") or [])[:40]))
    return out


def is_busy(doc) -> bool:
    """Does this page say that it is still loading?"""
    return bool(get(doc, "AXElementBusy"))


# ---------------- whole windows ----------------
def file_dialog(pids: set[int] | None = None, fresh: bool = False) -> dict | None:
    """If an Open or Save window is showing: its title, its folder and the name of its file name field. It is a sheet of its window or a window of its own."""
    for pid in pids or {front_pid()}:
        for w in windows_of(pid):
            for s in [w, *(c for c in get(w, "AXChildren") or [] if get(c, "AXRole") == "AXSheet")]:
                kind = {"save-panel": "Save", "open-panel": "Open"}.get(str(get(s, "AXIdentifier") or ""))
                if kind is None:
                    continue
                where, field = _panel(s)
                return {"title": _text(get(s, "AXTitle")) or kind, "folder": where, "field": field or "Save As", "pid": pid}
    return None


def _panel(s) -> tuple[str, str]:
    """(folder, name of the name field) of an Open or Save window."""
    where, field, todo, n = "", "", [s], 0
    while todo and n < 250:
        el, n = todo.pop(0), n + 1
        f = many(el, ["AXRole", "AXIdentifier", "AXValue", "AXTitle", "AXDescription", "AXChildren", "AXTitleUIElement", "AXPlaceholderValue"])
        ident = str(f.get("AXIdentifier") or "")
        if ident == "where popup" or f.get("AXRole") == "AXPopUpButton" and not where:
            where = _text(f.get("AXValue"))
        if ident == "saveAsNameTextField":
            field = _name(f, "entry").rstrip(":") or "Save As"
        if f.get("AXRole") not in ("AXOutline", "AXTable", "AXBrowser", "AXList"):
            todo += list(f.get("AXChildren") or [])
    return where, field


def snapshot(windows: list[dict], screen: tuple[int, int] = (1280, 800), max_elems: int = 400) -> list[Element]:
    """windows: the front window and what belongs to it, as {ax, title, app, pid, layer}."""
    W, H = screen
    out: list[Element] = []
    ctx = {"near": []}

    def seen(box, page, pane):
        """(the part that shows, is it scrolled away?) or None"""
        if page and pane and box and min(box[2:]) == 1 < max(box[2:]) and (box[1] in (pane[1], pane[1] + pane[3] - 1, pane[1] + pane[3]) or box[0] in (pane[0], pane[0] + pane[2] - 1, pane[0] + pane[2])):
            return box, True         # Chrome puts everything that is scrolled away at the edge, one point high
        if not box or box[2] <= 1 or box[3] <= 1:
            return None
        x, y, w, h = box
        if pane and not _overlap(box, pane):
            return (box, True) if page and x < W and x + w > 0 else None
        if x >= W or y >= H or x + w <= 0 or y + h <= 0:
            return None
        l, t, r, b = max(0, x), max(0, y), min(x + w, W), min(y + h, H)
        if pane:
            l, t, r, b = max(l, pane[0]), max(t, pane[1]), min(r, pane[0] + pane[2]), min(b, pane[1] + pane[3])
        return (l, t, r - l, b - t), False

    def add(win, el, f, role, name, box, off, page, doc, pane, raw):
        e = Element(len(out) + 1, role, name[:500], box, win["app"], win["pid"], _states_of(f, role), [], _value(f, role), el, win["title"], win["layer"])
        e.page, e.doc, e.pane, e.raw = page, doc, pane, (*raw, name)
        if e.value is None and role in ("entry", "combo box"):
            e.states.add("content unknown")
        elif e.value == "" and role in TEXT_ROLES:
            e.states.add("empty")
        if off:
            e.states.add("offscreen")
            e.states.discard("showing")
        if page:
            if role == "combo box":
                e.options = _items(el)[:15]
            if role == "heading":
                ctx["near"] = [name]
            elif role in ("button", "link", "combo box", "check box", "radio button"):
                e.near = " | ".join(x[:60] for x in ctx["near"][:1] + ctx["near"][1:][-3:])
                if role == "button":
                    ctx["near"] = ctx["near"][:1]
            elif role in PROSE and role != "label" and len(name) > 1:
                ctx["near"].append(name)
        out.append(e)

    def walk(win, el, f, page, doc, pane, depth):
        if len(out) >= max_elems or depth > 70:
            return
        run = []          # pieces of text that follow each other on a page: one line for the reader

        def flush():
            if run:
                words = " ".join(" ".join(n.split()) for _, _, n, _ in run).strip()
                boxes = [b for *_, b in run]
                x, y = min(b[0] for b in boxes), min(b[1] for b in boxes)
                raw = (x, y, max(b[0] + b[2] for b in boxes) - x, max(b[1] + b[3] for b in boxes) - y)
                hit = seen(raw, page, pane)
                if hit and len(words) > 1:
                    add(win, run[0][0], {}, "paragraph", words, hit[0], hit[1], page, doc, pane, raw)
                run.clear()

        for c in (f.get("AXChildren") or [])[:600]:
            if len(out) >= max_elems:
                break
            cf = many(c)
            r = cf.get("AXRole")
            role = _role(cf, win["app"], page)
            raw = box_of(c, cf)
            if role == "static" and page:
                name = _name(cf, role)
                if name.strip() and raw and raw[2] > 1:
                    run.append((c, cf, name, raw))
                continue
            flush()
            if r in ("AXMenuBar", "AXScrollBar", "AXSheet") or r == "AXMenu" and not raw:
                continue
            name = _name(cf, role)
            name = name.strip() if role == "text" else " ".join(name.split())
            hit = seen(raw, page, pane)
            if role == "document web":
                ctx["near"] = []
                here = (raw if pane is None else hit[0]) if hit else pane
                area = _clip(raw, pane) if raw else pane
                if hit and not hit[1]:
                    add(win, c, cf, role, name, hit[0], False, True, c, pane, raw)
                walk(win, c, cf, True, c, area or here, depth + 1)
                continue
            if role == "table row":            # a row is what one clicks in a list; what stands in it is its name
                words = _row_words(c, cf)
                if hit and words and not page and r == "AXRow":
                    add(win, c, cf, "tree item" if cf.get("AXSubrole") == "AXOutlineRow" else "list item", words, *hit, page, doc, pane, raw)
                    continue
            if role and role != "table row" and hit and (name or role in TEXT_ROLES or role in ("button", "combo box", "link", "check box", "radio button")):
                if role == "heading" and not name:
                    name = " ".join(_name(many(x), "static") for x in cf.get("AXChildren") or []).strip()
                if role == "link" and not name:
                    name = _row_words(c, cf)
                add(win, c, cf, role, name, *hit, page, doc, pane, raw)
            if role in ("combo box", "heading", "button", "check box", "radio button", "link") and page or role in TEXT_ROLES or role == "combo box":
                continue                       # what is inside repeats its name or its value
            inner = _clip(raw, pane) if r == "AXScrollArea" and raw else pane
            walk(win, c, cf, page, doc, inner, depth + 1)
        flush()

    for win in windows:
        if win.get("ax") is not None:
            walk(win, win["ax"], many(win["ax"]), False, None, None, 0)
    name_by_label(out)
    for i, e in enumerate(out[:-1]):       # "Full name" in front of the field "Full name" says nothing new
        if e.page and e.role == "paragraph" and out[i + 1].role not in PROSE - TEXT_ROLES and out[i + 1].name and e.name.rstrip(": *").lower() == out[i + 1].name.rstrip(": *").lower():
            e.role = "label"
    return tidy_page(out)


def _clip(a, b):
    if not b:
        return a
    x, y, r, d = max(a[0], b[0]), max(a[1], b[1]), min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return (x, y, max(0, r - x), max(0, d - y))


def _row_words(el, f: dict) -> str:
    out, todo, n = [], list(f.get("AXChildren") or [])[:20], 0
    while todo and n < 40:
        c, n = todo.pop(0), n + 1
        cf = many(c, ["AXRole", "AXValue", "AXTitle", "AXDescription", "AXChildren"])
        if cf.get("AXRole") in ("AXStaticText", "AXTextField", "AXHeading"):
            if (w := " ".join((_text(cf.get("AXValue")) or _text(cf.get("AXTitle"))).split())):
                out.append(w)
        else:
            todo[:0] = list(cf.get("AXChildren") or [])[:20]
    return " · ".join(out)[:300]


def windows(skip_apps=()) -> list[dict]:
    return []


def is_browser(app: str) -> bool:
    return any(b in app for b in BROWSERS)
