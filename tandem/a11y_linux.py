"""The semantic view of the screen on Linux, from the accessibility bus (AT-SPI)."""
from __future__ import annotations

import re
import time

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, GLib  # noqa: E402

from . import bulk  # noqa: E402
from .elements import col_number, INTERACTIVE, last_lines, other_words, PROSE, SAYS, SKIP_SUBTREE, TEXT_ROLES, Element, repeats, tidy_page  # noqa: E402,F401

S = Atspi.StateType
Atspi.set_timeout(700, 1500)  # ms: a busy app must not freeze the agent (the default waits 15 s)


WOKEN: set[int] = set()     # processes that were asked once; they keep telling from then on


def on_bus(pid: int) -> bool:
    """Is this program on the accessibility bus at all? A browser started while accessibility was off is not, and no
    asking wakes it: only a new start does (tested 21 December 2026 with Chrome 156: chrome://accessibility switches
    turned on at run time do not bring it onto the bus)."""
    desk = Atspi.get_desktop(0)
    for i in range(desk.get_child_count()):
        try:
            app = desk.get_child_at_index(i)
            if app is not None and app.get_process_id() == pid:
                return True
        except GLib.Error:
            continue
    return False


def wake(pid: int, ready, limit: float = 2.5) -> bool:
    """Chrome, Edge, VS Code and others built on Chromium tell nothing about the inside of their windows until some program
    asks one of these windows for its attributes; from then on they tell everything. So ask, once per program, and wait
    until ready() says that the window can be read. Not possible in a browser that was started while accessibility was
    switched off on this desktop: it is not on the accessibility bus at all."""
    if pid in WOKEN:
        return False
    desk, asked = Atspi.get_desktop(0), False
    for i in range(desk.get_child_count()):
        try:
            app = desk.get_child_at_index(i)
            if app is None or app.get_process_id() != pid or app.get_toolkit_name() != "Chromium":
                continue
            for j in range(app.get_child_count()):
                win = app.get_child_at_index(j)
                if win is not None:
                    win.get_attributes(), win.get_relation_set()
                    asked = True
        except GLib.Error:
            continue
    if not asked:
        return False
    WOKEN.add(pid)
    t0 = time.time()
    while time.time() - t0 < limit:
        if ready():
            return True
        time.sleep(0.1)
    return False


def _states(acc) -> set[str]:
    st = acc.get_state_set()
    out = set()
    for key, name in ((S.FOCUSED, "focused"), (S.CHECKED, "checked"), (S.SELECTED, "selected"),
                      (S.EDITABLE, "editable"), (S.EXPANDED, "expanded"), (S.SHOWING, "showing"),
                      (S.VISIBLE, "visible"), (S.FOCUSABLE, "focusable"), (S.ACTIVE, "active"), (S.REQUIRED, "required"), (S.MODAL, "modal"), (S.EXPANDABLE, "expandable")):
        if st.contains(key):
            out.add(name)
    if not st.contains(S.ENABLED) and not st.contains(S.SENSITIVE):
        out.add("disabled")
    return out


def _between(t, a: int, b: int) -> str:
    """The characters a to b of a text, from the library or from what was read in bulk."""
    return t.between(a, b) if isinstance(t, bulk.Words) else Atspi.Text.get_text(t, a, b)


BLOCKS = ("section", "paragraph", "heading", "list item", "block quote", "list")


def _embedded(acc, text: str) -> list:
    """The things that stand behind the marks in this text, in order. Chrome lists plain words as parts of a block as well ("static"),
    but there is no mark for them: they are in the text itself."""
    marks, n = text.count("\ufffc"), acc.get_child_count()
    kids = [acc.get_child_at_index(i) for i in range(min(n, 400))]
    if n == marks:
        return kids

    def plain(c) -> bool:
        if c is None or c.get_role_name() != "static":
            return False
        t = c.get_text_iface()
        words = _between(t, 0, min(t.get_character_count(), 4000)) if t is not None else c.get_name() or ""
        return "\ufffc" not in words and words.strip() in text       # an emphasized word is "static", too, but only its mark is in the text
    return [c for c in kids if not plain(c)]


def _flat(acc, text: str, depth: int = 0) -> str:
    """The text of a rich text box, with each embedded object (a line, a link, a mention) put in its place."""
    out = []
    try:
        there = iter(_embedded(acc, text))
    except Exception:
        there = iter(())
    for ch in text:
        if ch != "\ufffc":
            out.append(ch)
            continue
        c = next(there, None)
        if c is None:
            continue
        try:
            t = c.get_text_iface()
            sub = _between(t, 0, min(t.get_character_count(), 4000)) if t is not None else (c.get_name() or "")
        except Exception:
            sub = c.get_name() or ""
        sub = _flat(c, sub, depth + 1) if "\ufffc" in sub and depth < 6 else sub
        block = c.get_role_name() in BLOCKS
        if block and out and out[-1] != "\n":
            out.append("\n")
        out.append(sub)
        if block:
            out.append("\n")
    return "".join(out).strip("\n") if depth == 0 else "".join(out)


def editing_host(acc) -> bool:
    """The outer element of an editable area of a web page (contenteditable): editable itself, its parent not."""
    try:
        if not acc.get_state_set().contains(S.EDITABLE):
            return False
        parent = acc.get_parent()
        return parent is None or not parent.get_state_set().contains(S.EDITABLE)
    except Exception:
        return False


def date_parts(acc) -> list:
    """The parts of a date or time field on a web page (datefield.Part), in the order they stand there; [] if it is something else.
    Chrome tells them as number fields without a text; what they show is in an attribute, and "0" means empty."""
    from . import datefield
    out, others = [], []

    def look(a, depth):
        for i in range(min(a.get_child_count(), 20)):
            c = a.get_child_at_index(i)
            if c is None:
                continue
            role = c.get_role_name()
            if role == "spin button":
                real = bulk.own(c)
                v, text = Atspi.Accessible.get_value_iface(real), (real.get_attributes() or {}).get("valuetext")
                if v is None:
                    raise LookupError
                low, high, now = Atspi.Value.get_minimum_value(real), Atspi.Value.get_maximum_value(real), Atspi.Value.get_current_value(real)
                text = "" if text in ("0", "") else text if text is not None else "" if now < low or now == 0 else f"{now:.0f}"
                out.append(datefield.Part(text, low, high, focused=real.get_state_set().contains(S.FOCUSED)))
            elif "button" in role:
                others.append(c)
            elif depth < 5:
                look(c, depth + 1)
    try:
        look(acc, 0)
        what = (bulk.own(acc).get_attributes() or {}).get("text-input-type", "")
    except Exception:
        return []
    if not datefield.name_parts(out, what):
        return []
    out[0].buttons = others
    return out


def _value(acc, role: str) -> str | None:
    if role == "date editor":
        from . import datefield
        return datefield.value(date_parts(acc))
    if role == "combo box":
        try:
            sel = acc.get_selection_iface()
            if sel and sel.get_n_selected_children():
                return sel.get_selected_child(0).get_name()
        except Exception:
            pass
        return _chosen(acc)  # Firefox marks the choice itself
    if role not in TEXT_ROLES or role == "password text":
        return None
    try:
        t = acc.get_text_iface()
        if t is None:
            return None
        n = t.get_character_count()
        if role == "entry" and n <= 4000 and "\ufffc" in (whole := _between(t, 0, n)):
            return _flat(acc, whole)    # a rich text box: its lines are objects of their own
        if role == "terminal":
            return last_lines(_between(t, max(0, n - 12000), n))
        if role != "text" or n <= 4000:
            return _between(t, 0, min(n, 4000 if role == "text" else 400))
        return _between(t, 0, 2800) + f"\n[... {n - 3800} more characters ...]\n" + _between(t, n - 1000, n)
    except Exception:
        return None


def full_text(acc, limit: int = 200_000) -> str | None:
    try:
        t = acc.get_text_iface()
        n = t.get_character_count() if t is not None else limit + 1
        return Atspi.Text.get_text(t, 0, n) if n <= limit else None
    except Exception:
        return None


def rows_shown(el: Element) -> list[str]:
    """What a terminal shows right now, line by line. The part above its window is told only after it is scrolled."""
    text = full_text(el.acc) or ""
    return [x.rstrip() for x in text.rstrip().splitlines()]


def select_range(acc, start: int, end: int) -> bool:
    """Put the cursor at `start` and select up to `end` in a text area."""
    try:
        t = acc.get_text_iface()
        for i in range(Atspi.Text.get_n_selections(t)):
            Atspi.Text.remove_selection(t, i)
        if not Atspi.Text.set_caret_offset(t, start):
            return False
        return start == end or bool(Atspi.Text.add_selection(t, start, end))
    except Exception:
        return False


READ_POPUP = [0.0]


def before_exit():
    """LibreOffice 7.3 crashes when a reader of one of its lists ends in the moment the list closes (17 December 2026)."""
    time.sleep(max(0.0, min(2.0, READ_POPUP[0] + 2.0 - time.time())))


def _rank(app, i: int) -> int:
    """Lists and dialogs come first, then the window in front, then the program's other windows."""
    try:
        c = app.get_child_at_index(i)
        return 0 if c.get_role_name() in bulk.FRONT else 1 if c.get_state_set().contains(S.ACTIVE) else 2
    except Exception:
        return 2


EVERYTHING = False          # for tests: read the windows behind the one in front, too


def _is_window(c) -> bool:
    """A window of its own. (Qt tells parts of a window as if they were windows: "filler", without a title.)"""
    try:
        return c is not None and c.get_role_name() == "frame" and bool(c.get_name())
    except Exception:
        return False


def _behind(app, n: int) -> set[int]:
    """Windows with the same title as the one in front: nothing else tells them apart later, and a click would go to the wrong one."""
    wins = []
    for i in range(n):
        try:
            c = app.get_child_at_index(i)
            if c is not None and c.get_role_name() == "frame":
                wins.append((i, c.get_name(), c.get_state_set().contains(S.ACTIVE)))
        except Exception:
            continue
    front = {name for _, name, active in wins if active}
    return {i for i, name, active in wins if name in front and not active}


def selected_range(acc) -> tuple[int, int] | None:
    """Which characters of a text are selected; None if none are."""
    try:
        t = acc.get_text_iface()
        if not Atspi.Text.get_n_selections(t):
            return None
        r = Atspi.Text.get_selection(t, 0)
        return min(r.start_offset, r.end_offset), max(r.start_offset, r.end_offset)
    except Exception:
        return None


def _chosen(acc, depth: int = 0) -> str | None:
    try:
        for i in range(min(acc.get_child_count(), 300)):
            c = acc.get_child_at_index(i)
            if c is None:
                continue
            if c.get_role_name() in ("menu item", "list item", "option"):
                if c.get_state_set().contains(S.SELECTED):
                    return (c.get_name() or "").strip()
            elif depth < 3:
                got = _chosen(c, depth + 1)
                if got is not None:
                    return got
    except Exception:
        pass
    return None


def _options(acc, limit: int = 15) -> list[str]:
    out = []

    def walk(a, depth):
        for i in range(min(a.get_child_count(), 300)):
            c = a.get_child_at_index(i)
            if c is None or len(out) >= limit:
                return
            if c.get_role_name() in ("menu item", "list item", "option") and c.get_name():
                out.append(c.get_name().strip()[:100])
            elif depth < 3:
                walk(c, depth + 1)
    try:
        walk(acc, 0)
    except Exception:
        pass
    return out


def entries(menu, places, off=(0, 0)) -> list[tuple]:
    """What an open menu of a GTK 2 program (GIMP 2) offers: [(entry, box)]; nothing if it is closed. Such a program never
    says that an entry is showing, and entries keep their last place after the menu has closed. So a menu counts as open
    only if one of the program's pop-up windows (places) lies exactly where its entries are."""
    found = []
    for i in range(min(menu.get_child_count(), 200)):
        k = menu.get_child_at_index(i)
        if k is None or not k.get_state_set().contains(S.VISIBLE):
            continue
        e = k.get_extents(Atspi.CoordType.SCREEN)
        if e.width > 1 and e.height > 1 and e.x > -9999:       # a menu that was never open has no places at all
            found.append((k, (e.x + off[0], e.y + off[1], e.width, e.height)))
    if not found:
        return []
    left, top = min(b[0] for _, b in found), min(b[1] for _, b in found)
    right, end = max(b[0] + b[2] for _, b in found), max(b[1] + b[3] for _, b in found)
    for x, y, w, h in places:
        if abs(x - left) < 12 and abs(x + w - right) < 12 and (abs(y - top) < 12 or top < y) and (abs(y + h - end) < 12 or end > y + h):
            return [(k, b) for k, b in found if y <= b[1] + b[3] // 2 < y + h]      # a menu longer than the screen shows a part
    return []


def is_old_gtk(acc) -> bool:
    try:
        return (acc.get_application().get_toolkit_name() or "").lower() == "gail"
    except Exception:
        return False


def is_qt(acc) -> bool:
    """Qt programs (most of KDE, VLC) give a drop-down its present choice as its name, and tell all choices while it is closed."""
    try:
        return (acc.get_application().get_toolkit_name() or "").lower() == "qt"
    except Exception:
        return False


def qt_choices(acc) -> list[str]:
    """What a drop-down of a Qt program offers; nothing if one can write in it or if the list is very long."""
    try:
        kids = [acc.get_child_at_index(i).get_role_name() for i in range(min(acc.get_child_count(), 5))]
    except Exception:
        return []
    if not is_qt(acc) or any(k in TEXT_ROLES for k in kids):
        return []
    out = _options(acc, 41)
    return out if len(out) <= 40 else []


def folded(acc):
    """LibreOffice (GTK) draws a drop-down as a button without a name and hides the drop-down behind it, so neither what it is
    for nor what is chosen is told. Returns (the button, what it is for) if this box is such a thing."""
    try:
        n = acc.get_child_count()
        if not 2 <= n <= 4:
            return None
        kids = [acc.get_child_at_index(i) for i in range(n)]
        shown = [k for k in kids if k.get_state_set().contains(S.SHOWING)]
        combo = next((k for k in kids if k.get_role_name() == "combo box"), None)
        if combo is None or len(shown) != 1 or shown[0].get_role_name() != "toggle button" or (shown[0].get_name() or "").strip():
            return None
        name = (combo.get_name() or "").strip().rstrip(":") or _label_of(combo)
        up = acc.get_parent()
        for _ in range(4):          # else the title of the group it is in: "Sort Key 1"
            if name or up is None or up.get_role_name() not in ("panel", "filler", "grouping", "scroll pane", "viewport"):
                break
            name = "" if up.get_role_name() in ("scroll pane", "viewport") else (up.get_name() or "").strip()
            up = up.get_parent()
        return shown[0], name
    except Exception:
        return None


def focus(el: Element) -> bool:
    """Give an element the keyboard focus without clicking it."""
    try:
        return bool(el.acc.get_component_iface().grab_focus())
    except Exception:
        return False


def has_focus(el: Element) -> bool | None:
    """Does the keyboard write into this element? None: it cannot be told."""
    try:
        return el.acc.get_state_set().contains(S.FOCUSED)
    except Exception:
        return None


def options(el: Element) -> tuple[list[str], str]:
    """All choices of a drop-down and the one that is chosen now."""
    now = el.acc.get_name() if not el.page and is_qt(el.acc) else _value(el.acc, "combo box")
    return _options(el.acc, 300), (now or "").strip()[:100]


def inner(a: tuple, b: tuple | None) -> tuple[int, int, int, int]:
    """What two boxes have in common; no width or height if nothing."""
    if b is None:
        return a
    x, y = max(a[0], b[0]), max(a[1], b[1])
    return x, y, max(0, min(a[0] + a[2], b[0] + b[2]) - x), max(0, min(a[1] + a[3], b[1] + b[3]) - y)


def seen_part(box: tuple, pane: tuple) -> tuple | None:
    """The part of it that shows in the pane, if it is enough to click."""
    x, y, w, h = inner(box, pane)
    return (x, y, w, h) if w >= min(10, box[2]) and h >= min(8, box[3]) else None


def into_pane(el: Element, wheel) -> bool:
    """Qt programs say where a thing is even when it is scrolled out of sight, far outside of the window. They know no "scroll to",
    so this turns the wheel at the empty left edge of the pane, where no slider or number field takes it."""
    px, py, pw, ph = el.pane
    last, step, still = None, 0.0, 0
    for _ in range(80):
        try:
            e = el.acc.get_extents(Atspi.CoordType.SCREEN)
        except Exception:
            return False
        box = (e.x + el.off[0], e.y + el.off[1], e.width, e.height)
        if (part := seen_part(box, el.pane)) and (part[3] == box[3] or box[3] > ph or still):
            el.box = part
            el.raw = (e.x, e.y, e.width, e.height, el.raw[4] if el.raw else el.name)
            el.states.discard("offscreen")
            return True
        if last is not None:
            moved = abs(box[1] - last)
            still = still + 1 if moved < 2 else 0
            step = max(step, moved / max(1, n))
            if still > 2:
                return False
        last = box[1]
        far = box[1] + box[3] - (py + ph) if box[1] + box[3] > py + ph else box[1] - py     # below: positive, above: negative
        n = max(1, min(10, int(abs(far) / step))) if step else 1
        wheel(px + 5, py + ph // 2, n if far > 0 else -n)
        time.sleep(0.12)
    return False


def bring_into_view(el: Element, top: bool = False) -> bool:
    """Scroll the page until this element shows, and update where it is."""
    try:
        el.acc.scroll_to(Atspi.ScrollType.TOP_EDGE if top else Atspi.ScrollType.ANYWHERE)
        last = None
        for _ in range(20):
            time.sleep(0.05)
            e = el.acc.get_extents(Atspi.CoordType.SCREEN)
            now = (e.x, e.y)
            if now == last and el.acc.get_state_set().contains(S.SHOWING):
                el.box = (e.x + el.off[0], e.y + el.off[1], e.width, e.height)
                el.raw = (e.x, e.y, e.width, e.height, el.raw[4] if el.raw else el.name)
                el.states.discard("offscreen")
                return True
            last = now
    except Exception:
        pass
    return False


GONE = re.compile(r"no longer|not exist|doesn.t exist|unknown ?(object|method|interface)|no such|defunct|not provided", re.I)


def now_at(el: Element) -> str:
    """Right before a click: the model looked at the screen seconds ago, and a page may have moved since (a banner that
    came late, a new message at the top). Its box is set to where it is now. Returns "" or why it must not be clicked."""
    if el.raw is None or el.acc is None:
        return ""
    last, el.moving, rests = el.raw[:4], "", 1      # it is somewhere else than before: it has to be there three times in a row
    try:
        for n in range(12):
            e = el.acc.get_extents(Atspi.CoordType.SCREEN)
            now = (e.x, e.y, e.width, e.height)
            if now == last:
                rests -= 1
                if now == el.raw[:4] or rests < 0:
                    break
            else:
                last, rests = now, 1
            time.sleep(0.04)               # still moving: wait until it rests
        else:
            el.moving = "listed"
        name, st = (el.acc.get_name() or "").strip(), el.acc.get_state_set()
    except GLib.Error as err:
        return "it is no longer on the screen" if GONE.search(err.message or "") else ""      # no answer in time says nothing
    if st.contains(S.DEFUNCT) or (el.raw[2] > 1 and el.raw[3] > 1 and (last[2] <= 1 or last[3] <= 1)):
        return "it is no longer on the screen"
    if el.role in SAYS and other_words(el.raw[4], name):
        return f"it says {name[:80]!r} now"
    if last != el.raw[:4]:
        _moved_to(el, last, st)
    return ""


def _moved_to(el: Element, last: tuple, st):
    """The program says that it is there now (x, y, w, h)."""
    if last[2:] == el.raw[2:4]:            # moved: the part of it that showed moves along
        el.box = (el.box[0] + last[0] - el.raw[0], el.box[1] + last[1] - el.raw[1], el.box[2], el.box[3])
    else:
        el.box = (last[0] + el.off[0], last[1] + el.off[1], min(last[2], el.box[2]) if "expandable" in el.states else last[2], last[3])
    el.raw = (*last, el.raw[4])
    part = seen_part(el.box, el.pane) if el.pane and not el.page else el.box
    if part is None or (el.page and not st.contains(S.SHOWING)):
        el.states.add("offscreen")         # it has to be scrolled to again
    else:
        el.box = part


def lists_old(el: Element) -> bool:
    """Is it in Chrome or something built on it? When a script or an animation moves a part of a page, they go on listing what is in
    it at the old place, also seconds after it came to rest (measured 22 December 2026 with Chrome 156)."""
    try:
        return el.acc is not None and el.page and el.acc.get_application().get_toolkit_name() == "Chromium"
    except GLib.Error:
        return False


def _part_of(r, acc, up: int = 8) -> bool:
    """Is it this thing, or something inside of it?"""
    for _ in range(up):
        if r is None or r == acc:
            break
        r = r.get_parent()
    return r is not None and r == acc


def lands(el: Element, limit: float = 0.06) -> bool | None:
    """Would a click in its middle land on it? The browser is asked what is at that point, and it looks into the page as it is now:
    at what covers the thing, and at what has moved and is still listed at its old place. None: it cannot be asked.
    Chrome answers from its memory at once, and with the truth a few milliseconds later. Its one blind spot: when something that is
    listed elsewhere has moved to that point, it goes by its list again (aim.belied sees that)."""
    if el.doc is None:
        return None
    x, y = el.center[0] - el.off[0], el.center[1] - el.off[1]
    try:
        page, t0 = el.doc.get_component_iface(), time.time()
        while True:
            on, t = _part_of(page.get_accessible_at_point(x, y, Atspi.CoordType.SCREEN), el.acc), time.time() - t0
            if t > (0.015 if on else limit):
                return on
            time.sleep(0.003)
    except GLib.Error:
        return None


def words(el: Element, limit: int = 120) -> tuple[list, list]:
    """What is written in it and right around it: the box each piece of text is listed in now. Chrome lists a whole card at its
    old place, so what is around a button tells as much as the button itself (aim.belied reads the picture there)."""
    left, showing = [limit], S.SHOWING

    def leaves(acc) -> list:
        left[0] -= 1
        if acc.get_role_name() == "static":
            if not re.search(r"\w", acc.get_name() or "") or not acc.get_state_set().contains(showing):
                return []           # nothing, or only a sign: the "/" between the parts of a date is too small to be told apart in the picture
            e = acc.get_extents(Atspi.CoordType.SCREEN)
            return [(e.x + el.off[0], e.y + el.off[1], e.width, e.height)]
        out = []
        for i in range(min(acc.get_child_count(), 60)):
            ch = acc.get_child_at_index(i) if left[0] > 0 else None
            if ch is not None:
                out += leaves(ch)
        return out

    own, around, acc = leaves(el.acc), [], el.acc
    for _ in range(6):
        up = acc.get_parent()
        if up is None or up.get_role_name() in ("frame", "application"):
            break
        at, n = acc.get_index_in_parent(), up.get_child_count()
        for i in sorted(range(max(0, at - 12), min(n, at + 13)), key=lambda i: abs(i - at)):      # the nearest first
            ch = up.get_child_at_index(i) if i != at and left[0] > 0 and len(around) < 12 else None
            if ch is not None:
                around += leaves(ch)
        if len(around) >= 3:
            break
        acc = up
    x, y = el.raw[0] + el.off[0] + el.raw[2] / 2, el.raw[1] + el.off[1] + el.raw[3] / 2
    return own, sorted(around, key=lambda q: abs(q[0] + q[2] / 2 - x) + abs(q[1] + q[3] / 2 - y))[:6]


# Browsers put running text into the Text interface of blocks that have no name.
UNLISTED = ("filler", "panel", "scroll pane", "viewport", "frame", "window", "application", "layered pane", "root pane", "split pane", "menu bar", "tool bar",
            "status bar", "separator", "scroll bar", "internal frame", "section", "unknown", "redundant object", "page tab list", "list", "table", "tree table",
            "tree", "grouping", "form", "paragraph")        # what only holds other things
TEXT_BLOCKS = {"paragraph", "section", "block quote", "article", "static", "table cell", "list item", "definition",
               "caption", "description value", "description term", "label", "heading", "note", "comment", "alert",
               "landmark", "table row", "pre", "unknown", "text container", "footer", "page header"}


def _own_text(acc, limit: int = 500) -> str:
    """Text written directly in this block, without its child elements."""
    try:
        t = acc.get_text_iface()
        if t is None:
            return ""
        n = min(t.get_character_count(), 4 * limit)
        s = _between(t, 0, n) if n > 0 else ""
        return " ".join(s.replace("\ufffc", " ").split())[:limit]
    except Exception:
        return ""


IN_LINE = {"link", "static", "mark", "superscript", "subscript", "content insertion", "content deletion", "text", "label", "math", "suggestion", "footnote", "code"}


def _in_line(acc) -> bool:
    """Is this a part of the line around it? <b lang="la"> is told as a section; that it stands in the line, the browser says as well."""
    role = acc.get_role_name()
    return role in IN_LINE or role == "section" and (acc.get_attributes() or {}).get("display") == "inline"


def _running_text(acc, limit: int = 500, depth: int = 0) -> str:
    """The words of a block as one reads them, with those of its links and marked words in their places. Without them a model read
    "The ( ; ) is a native to ." and made up the rest. Blocks, buttons and pictures in it are left out: they are listed by themselves."""
    try:
        t = acc.get_text_iface()
        n = min(t.get_character_count(), 4 * limit) if t is not None else 0
        s = _between(t, 0, n) if n > 0 else (acc.get_name() or "") if depth else ""
        out, there = [], iter(_embedded(acc, s) if "\ufffc" in s else ())
        for ch in s:
            if ch != "\ufffc":
                out.append(ch)
                continue
            c = next(there, None)
            inside = c is not None and depth < 5 and _in_line(c)
            out.append(_running_text(c, limit, depth + 1) if inside else " ")
        s = "".join(out)
        return s if depth else " ".join(s.split())[:limit]
    except Exception:
        return _own_text(acc, limit)


def _beside(acc) -> str:
    """The text of the line a box sits in (its own words, without the box): "[x] Share my details with ..." """
    try:
        parent = acc.get_parent()
        if parent is None or parent.get_child_count() > 6:
            return ""
        return _own_text(parent, 80)
    except Exception:
        return ""


def _label_of(acc) -> str:
    try:
        for rel in acc.get_relation_set():
            if rel.get_relation_type() == Atspi.RelationType.LABELLED_BY and rel.get_n_targets():
                by = rel.get_target(0)
                if by.get_role_name() in ("panel", "grouping", "group", "filler", "frame"):
                    continue        # the title of the box around it, not its own label
                return (by.get_name() or "").strip().rstrip(":")
    except Exception:
        pass
    return ""


class Popups:
    """Qt leaves popup menus out of the accessibility tree, but it announces each one with a
    'showing' event whose source can be walked. Events wait in the main context until pump()."""

    def __init__(self):
        self.open: list = []
        self._listener = None

    def enable(self):
        if self._listener is None:
            self._listener = Atspi.EventListener.new(self._on_event)
            self._listener.register("object:state-changed:showing")

    def _on_event(self, ev, *_):
        try:
            if ev.source.get_role_name() != "popup menu":
                return
            self.open = [p for p in self.open if p != ev.source]
            if ev.detail1:
                self.open.append(ev.source)
        except Exception:
            pass

    def pump(self, limit: float = 0.15):
        self.enable()
        ctx = GLib.MainContext.default()
        t = time.time()
        while time.time() - t < limit and ctx.iteration(False):
            pass

    def alive(self) -> list:
        out = []
        for p in self.open:
            try:
                st = p.get_state_set()
                if st.contains(S.SHOWING) and not st.contains(S.DEFUNCT):
                    out.append(p)
            except Exception:
                continue
        self.open = out
        return out


POPUPS = Popups()


def file_dialog(pids: set[int] | None = None, fresh: bool = False) -> dict | None:
    """If a file chooser is showing: its title and current folder (from the checked path button). fresh: one that has come up since the last list, too."""
    desk = Atspi.get_desktop(0)
    found = {}

    def walk(a, depth):
        if depth > 30 or found.get("done"):
            return
        try:
            role = a.get_role_name()
            st = a.get_state_set()
        except Exception:
            return
        if depth > 1 and not st.contains(S.SHOWING):
            return
        if role == "file chooser" and "title" not in found:
            found["title"] = a.get_name() or "file dialog"
        if "title" in found and role == "toggle button" and st.contains(S.CHECKED):
            found["folder"] = a.get_name() or ""
        if role.startswith("document"):         # it is a window of its own, never a part of a page
            return
        for i in range(min(a.get_child_count(), 200)):
            ch = a.get_child_at_index(i)
            if ch is not None:
                walk(ch, depth + 1)
    for i in range(desk.get_child_count()):
        app = desk.get_child_at_index(i)
        if app is not None and (app.get_name() or "") not in ("kwin", "xdg-desktop-portal-kde", "ksecretd") \
                and (pids is None or app.get_process_id() in pids):
            try:
                walk(LAST[2].top if not fresh and LAST[1] == app.get_process_id() and time.time() - LAST[0] < 1.0 else app, 0)     # read a moment ago: no need to ask it all again
            except (bulk.Broken, OSError, LookupError):
                bulk.drop()
                found.clear()
                walk(app, 0)
    return found or None


def _shifted(acc, around) -> tuple[int, int]:
    """LibreOffice forgets its own menu bar: everything below it is reported as much too high as the bar is tall. The pane
    fills its container exactly, so the two positions must be the same. (Asked for its parent, it names the wrong one.)"""
    try:
        own, outer = (x.get_extents(Atspi.CoordType.SCREEN) for x in (acc, around))
        if (own.width, own.height) == (outer.width, outer.height) and max(abs(outer.x - own.x), abs(outer.y - own.y)) < 120:
            return outer.x - own.x, outer.y - own.y
    except Exception:
        pass
    return 0, 0


def _right_again(acc, around, lift) -> bool:
    """Inside that pane the side panel tells its true places: where they begin, a part fills the one around it and seems to lie
    below it by exactly what LibreOffice forgot."""
    try:
        own, outer = (x.get_extents(Atspi.CoordType.SCREEN) for x in (acc, around))
        return (own.width, own.height) == (outer.width, outer.height) and (own.x - outer.x, own.y - outer.y) == lift
    except Exception:
        return False


def only_a_bar(box, wide: int) -> bool:
    """A narrow strip across the whole window ("Chrome is not your default browser") covers nothing: it is no dialog."""
    return wide > 0 and box.width >= 0.9 * wide and 0 < box.height < 120


def _window_of(acc, around, off, pane):
    """A part of a Qt window that is larger than the part around it: that one is the window it is scrolled in."""
    a, b = acc.get_extents(Atspi.CoordType.SCREEN), around.get_extents(Atspi.CoordType.SCREEN)
    if b.width < 40 or b.height < 40 or (a.height <= b.height + 8 and a.width <= b.width + 8):
        return pane
    return inner((b.x + off[0], b.y + off[1], b.width, b.height), pane)


def snapshot(screen: tuple[int, int] = (1280, 800), max_elems: int = 400,
             skip_apps: tuple[str, ...] = ("kwin", "xdg-desktop-portal-kde", "ksecretd",
                                           "xdg-desktop-portal-gtk", "tandem"),
             pids: set[int] | None = None, origin=None, popups=()) -> list[Element]:
    """popups: places of the pop-up windows of these programs. pids: only these processes. origin(pid, title, (w, h), role) -> (dx, dy, title) to use, or None to skip
    the window; needed on Wayland, where apps report positions inside their own window."""
    POPUPS.pump()
    desk = Atspi.get_desktop(0)
    W, H = screen
    out: list[Element] = []
    ctx = {"win": "", "wide": 0, "layer": 1, "off": (0, 0), "page": False, "near": [], "form": 0, "forms": 0, "clip": None, "slow": 0, "lift": (0, 0), "list": False, "pane": None, "qt": False, "at": None, "said": None, "doc": None, "away": 0}

    def wanted(w, pid):
        """Is this window of a program to be read?"""
        if origin is None:
            return True
        try:
            b = w.get_extents(Atspi.CoordType.SCREEN)
            return origin(pid, w.get_name() or "", (b.width, b.height), w.get_role_name()) is not None
        except Exception:
            return False

    def visible_box(acc):
        try:
            e = acc.get_extents(Atspi.CoordType.SCREEN)
        except Exception:
            return None
        ctx["at"] = (acc, e.x, e.y, e.width, e.height)
        ox, oy = ctx["off"]
        ex, ey = e.x + ox, e.y + oy
        if ctx["pane"] and not ctx["page"] and not seen_part((ex, ey, e.width, e.height), ctx["pane"]):      # scrolled out of a pane
            return (ex, ey, e.width, e.height) if e.width > 1 and e.height > 1 else None
        if ctx["page"] and not acc.get_state_set().contains(S.SHOWING):  # scrolled out of view, but on the page
            return (ex, ey, e.width, e.height) if e.width > 1 and e.height > 1 and 0 <= ex < W else None
        if e.width <= 1 or e.height <= 1 or ex < -5 or ey < -5 or ex >= W or ey >= H:
            return None
        x = max(0, ex); y = max(0, ey)
        w, h = min(e.width, W - x), min(e.height, H - y)
        if ctx["pane"] and not ctx["page"]:
            x, y, w, h = seen_part((x, y, w, h), ctx["pane"])
        if ctx["clip"] and not ctx["page"] and acc.get_role_name() in ("list item", "table cell", "tree item"):
            # file managers also list rows below the edge of their window; a click there would miss
            cx, cy, cw, ch = ctx["clip"]
            x2, y2 = min(x + w, cx + cw), min(y + h, cy + ch)
            x, y = max(x, cx), max(y, cy)
            if x2 - x < min(12, w) or y2 - y < min(12, h):
                return None
            w, h = x2 - x, y2 - y
        return (x, y, w, h)

    def add(acc, role, name, box, app, pid, actions, value):
        e = Element(len(out) + 1, role, name, box, app, pid, _states(acc), actions, value, acc, ctx["win"], ctx["layer"])
        if role == "toggle button" and "expandable" in e.states and box[2] > 8 * box[3]:
            e.box = (box[0], box[1], 2 * box[3], box[3])     # GTK's fold-out line: only its arrow and words react, not the whole line
        e.off, e.page, e.form, e.doc = ctx["off"], ctx["page"], ctx["form"], ctx["doc"]
        if ctx["at"] and ctx["at"][0] is acc:
            e.raw = (*ctx["at"][1:], ctx["said"][1] if ctx["said"] and ctx["said"][0] is acc else "")      # its own words, not a label found beside it
        if ctx["list"]:
            e.states.add("in a list")
        if ctx["pane"] and not ctx["page"]:
            e.pane = ctx["pane"]
            if not seen_part(box, e.pane):
                e.states.add("offscreen")
        if ctx["page"]:
            if not acc.get_state_set().contains(S.SHOWING):
                e.states.add("offscreen")
            if repeats(e, out):
                return
            if "offscreen" in e.states:
                ctx["away"] += 1
            if role == "combo box":
                e.options = _options(acc)
            if role == "heading":
                ctx["near"] = [name]
            elif role in ("button", "push button", "link", "combo box", "check box", "radio button"):
                e.near = " | ".join(x[:60] for x in ctx["near"][:1] + ctx["near"][1:][-3:])
                if "button" in role and role != "radio button":
                    ctx["near"] = ctx["near"][:1] if ctx["form"] else []
            elif role in PROSE and role != "label" and len(name) > 1:
                ctx["near"].append(name)
        out.append(e)

    def unfold(inside, app, pid):
        before, ctx["layer"] = ctx["layer"], 0
        READ_POPUP[0] = time.time()
        for k, box in inside:
            if (name := (k.get_name() or "").strip()) and len(out) < max_elems:
                add(k, k.get_role_name(), name, box, app, pid, [], None)
                out[-1].states.add("showing")
                if k.get_role_name() == "menu" and (more := entries(k, popups, ctx["off"])):
                    unfold(more, app, pid)
        ctx["layer"] = before

    def walk(acc, app, pid, depth, parent="", around=None):
        if len(out) >= max_elems or depth > (72 if ctx["page"] else 40):   # X puts its post box 42 levels deep
            return
        try:
            role = acc.get_role_name()
            st = acc.get_state_set()
        except Exception:
            return
        showing = st.contains(S.SHOWING)
        if role == "menu" and popups and is_old_gtk(acc) and (inside := entries(acc, popups, ctx["off"])):
            if showing and (box := visible_box(acc)):
                add(acc, role, (acc.get_name() or "").strip(), box, app, pid, [], None)
            unfold(inside, app, pid)
            return
        if role == "table" and (parent == "document spreadsheet" or not ctx["page"] and is_sheet(acc)):   # a million rows: never walked, read by read_cells
            box = visible_box(acc)
            if showing and box:
                add(acc, "sheet", (acc.get_name() or "").strip(), box, app, pid, [], None)
            return
        if not showing and role not in ("application",) and not ctx["page"]:
            return
        if parent in ("document presentation", "document frame") and around is not None and role != "table":   # LibreOffice Impress
            drawn = role != "paragraph" and _drawn(acc, around, parent)
            if drawn:
                box = visible_box(acc)
                if box and drawn[0]:
                    add(acc, *drawn[:2], box, app, pid, [], drawn[2] or None)
                    out[-1].place, out[-1].host = drawn[3], (bulk.own(around), acc.get_index_in_parent())
                return
        if not showing and ctx["page"] and (not st.contains(S.VISIBLE) or ctx["away"] >= max_elems // 2):
            return          # the rest of a long page may not take the room of what is on the screen: an open calendar often comes last
        if depth == 1:
            ctx["page"], ctx["pane"], ctx["qt"] = False, None, is_qt(acc)
            ctx["win"] = acc.get_name() or ""
            ctx["wide"] = acc.get_extents(Atspi.CoordType.SCREEN).width
            if origin is not None:
                e = acc.get_extents(Atspi.CoordType.SCREEN)
                off = origin(pid, ctx["win"], (e.width, e.height), role)
                if off is None:
                    return
                ctx["win"] = off[2]
                if role != "popup menu":
                    # Firefox draws its own shadow and counts from the shadow's corner, so its window is not at (0, 0)
                    off = (off[0] - e.x, off[1] - e.y)
                ctx["off"] = off[:2]
                ctx["clip"] = (e.x + off[0], e.y + off[1], e.width, e.height) if e.width > 50 and e.height > 50 else None
            # a window without a title is what a drop-down or a color field opens
            ctx["layer"] = 0 if role in ("dialog", "alert", "file chooser", "popup menu") or (role == "window" and (app == "soffice" or not (acc.get_name() or "").strip())) else 1    # the lists of LibreOffice are windows with a name
            ctx["list"] = ctx["layer"] == 0 and role == "window"
            if ctx["layer"] == 0:
                READ_POPUP[0] = time.time()
        elif role in ("dialog", "alert", "popup menu") and not (role == "alert" and only_a_bar(acc.get_extents(Atspi.CoordType.SCREEN), ctx["wide"])):
            ctx["layer"] = 0
        elif role == "menu bar" and acc.get_extents(Atspi.CoordType.SCREEN).height < 2:
            return      # LibreOffice keeps a second, folded menu bar
        before = ctx["off"]
        if ctx["qt"] and around is not None and not ctx["page"] and role in ("filler", "panel") and parent in ("filler", "panel", "viewport", "scroll pane", "layered pane"):
            try:
                ctx["pane"] = _window_of(acc, around, before, ctx["pane"])
            except Exception:
                pass
        if role == "root pane" and around is not None:
            dx, dy = ctx["lift"] = _shifted(acc, around)
            ctx["off"] = (before[0] + dx, before[1] + dy)
        elif ctx["lift"] != (0, 0) and role in ("panel", "filler") and around is not None and _right_again(acc, around, ctx["lift"]):
            ctx["off"] = (before[0] - ctx["lift"][0], before[1] - ctx["lift"][1])
            ctx["lift"] = (0, 0)
        name = (acc.get_name() or "").strip()
        ctx["said"] = (acc, name)
        if not name and role in TEXT_ROLES:
            name = _label_of(acc)
            if not name and len(about := (acc.get_description() or "").strip().split("\n")[0]) <= 40:
                name = about        # GIMP's spin scales draw "Brightness" inside the slider and say it only as their description
        elif not name and role in ("push button", "button", "toggle button", "menu item", "combo box", "radio button", "check box", "icon"):
            name = (acc.get_description() or "").strip().split("\n")[0][:80]      # what its tooltip says
            if not name and role in ("check box", "radio button"):
                name = _beside(acc)      # a box on a web page without a <label>: the words written next to it
        elif not name and role in TEXT_BLOCKS:
            own = _own_text(acc)
            if ctx["page"] and own:         # without words of its own, its parts (a label, a link) are listed by themselves
                own = _running_text(acc)
            b = visible_box(acc) if len(own) > 1 else None
            if b:
                add(acc, "paragraph" if role in ("section", "article", "landmark", "unknown") else role, own, b, app, pid, [], None)
        if ctx["page"] and role not in TEXT_ROLES and role not in ("document web", "document frame") and editing_host(acc):
            # a rich text box (X's post box, Gmail, Notion, Slack): an editable section with paragraphs in it. Listed as one
            # field with all its text, else the model sees no field to type into and clicks into the middle of the words
            if b := visible_box(acc):
                add(acc, "entry", name or _label_of(acc) or (acc.get_description() or "").strip()[:60] or "text box", b, app, pid, [],
                    _value(acc, "entry"))
                out[-1].states.add("rich text")
                return
        box = visible_box(acc)
        if role == "date editor" and ctx["page"] and box and (dates := date_parts(acc)):
            from . import datefield
            before = len(out)
            add(acc, role, name, box, app, pid, [], datefield.value(dates))
            if len(out) > before:
                out[-1].place = f"type it like {datefield.shape(dates)}"
            for b in dates[0].buttons:
                walk(b, app, pid, depth + 1, role, acc)
            return
        if role == "filler" and box and not ctx["page"] and (drop := folded(acc)):
            add(drop[0], "combo box", drop[1], box, app, pid, [], None)
            out[-1].states = (out[-1].states & {"disabled", "showing", "visible", "focused"}) | {"drawn"}      # what is chosen is only in the picture
            return
        if role == "combo box" and box and not ctx["page"] and (choices := qt_choices(acc)):
            add(acc, role, _label_of(acc), box, app, pid, [], name)
            out[-1].options = choices       # its entries count as showing even while it is closed, so they are not listed one by one
            return
        if box and (name or role in INTERACTIVE) and role not in UNLISTED or (box and role in TEXT_ROLES):
            if name or role not in ("image", "icon", "label", "static", "heading"):
                add(acc, role, name, box, app, pid, [], _value(acc, role))
                if ctx["page"] and role == "entry" and acc.get_child_count() > 0 and editing_host(acc):
                    out[-1].states.add("rich text")
        elif box and role == "paragraph" and name:
            add(acc, "text", name, box, app, pid, [], None)
        elif box and role in ("list", "table", "tree table", "tree") and not ctx["page"] and box[3] > 24:
            label = name or _label_of(acc)
            if not label and out and out[-1].role == "label" and 0 <= box[1] - out[-1].box[1] < 60 and abs(box[0] - out[-1].box[0]) < 40:
                label = out[-1].name.rstrip(":")     # the words right above it
            if label or acc.get_child_count() == 0:   # an empty one is where things are dropped
                add(acc, "list area", label, box, app, pid, [], None)
                if acc.get_child_count() == 0:
                    out[-1].states.add("empty")
        if ctx["page"] and role == "combo box":
            return  # its choices are listed with it
        try:
            n = acc.get_child_count()
        except Exception:
            return
        n = min(n, 600)  # huge lists/tables: only walk the visible part
        layer, page, form, doc = ctx["layer"], ctx["page"], ctx["form"], ctx["doc"]
        if role == "document web" and showing:
            ctx["page"], ctx["near"], ctx["doc"] = True, [], doc or acc
        elif role == "form" and ctx["page"]:
            ctx["forms"] += 1
            ctx["form"] = ctx["forms"]
        page_in, form_in, off_in, lift_in, pane_in, clip = ctx["page"], ctx["form"], ctx["off"], ctx["lift"], ctx["pane"], ctx["clip"]
        if ctx["qt"] and not ctx["page"] and role in ("table", "tree", "tree table", "list") and box and box[3] > 24:
            ctx["clip"] = inner(box, clip)      # its last row is often half hidden behind its lower edge
        order = range(n)
        if depth == 0 and n > 1:       # lists and dialogs first: the read ends after max_elems things, and they are what counts now
            behind = _behind(acc, n)
            rank = {i: _rank(acc, i) for i in order if i not in behind}
            if not EVERYTHING and any(r == 1 and wanted(acc.get_child_at_index(i), pid) for i, r in rank.items()):
                rank = {i: r for i, r in rank.items() if r < 2 or not _is_window(acc.get_child_at_index(i))}      # what a program has behind the window in front is not shown to the model anyway
            order = sorted(rank, key=rank.get)
        for i in order:
            try:
                ch = acc.get_child_at_index(i)
            except Exception:
                continue
            if ch is not None:
                try:
                    walk(ch, app, pid, depth + 1, role, acc)
                except LookupError:         # it went away while the window was read
                    pass
                except GLib.Error:          # one part of a busy window did not answer: the rest of it still counts
                    ctx["slow"] += 1
                    if ctx["slow"] > 2:     # the program hangs
                        raise
                ctx["layer"], ctx["page"], ctx["form"], ctx["off"], ctx["lift"], ctx["pane"] = layer, page_in, form_in, off_in, lift_in, pane_in
        ctx["clip"] = clip
        ctx["page"], ctx["form"], ctx["off"], ctx["doc"] = page, form, before, doc

    for pop in POPUPS.alive():
        try:
            app = pop.get_application()
            if pids is not None and app.get_process_id() not in pids:
                continue
            if (app.get_name() or "") not in skip_apps:
                walk(pop, app.get_name() or "", app.get_process_id(), 1)
        except Exception:
            continue
    for i in range(desk.get_child_count()):
        app = desk.get_child_at_index(i)
        if app is None:
            continue
        try:
            aname = app.get_name() or ""
            pid = app.get_process_id()
        except Exception:
            continue
        if aname in skip_apps or (pids is not None and pid not in pids):
            continue
        had, before = len(out), dict(ctx)
        try:
            tree = bulk.tree(app, pid, enough=max_elems, takes=lambda w: wanted(w, pid),     # noqa: B023
                             texts=TEXT_ROLES, blocks=TEXT_BLOCKS, unlisted=UNLISTED, wide=W)
            tree.look_ahead()
            walk(tree.top, aname, pid, 0)
            LAST[:] = [time.time(), pid, tree]
        except (bulk.Broken, OSError) as e:       # read it in the old way, question by question
            if str(e) != "switched off":
                bulk.drop()
            del out[had:]
            ctx.clear()
            ctx.update(before)
            walk(app, aname, pid, 0)
    return tidy_page(out)


LAST: list = [0.0, 0, None]        # when a program was read in bulk, which one, and what it told


# ---------- spreadsheets ----------
CELL_NAME = re.compile(r"([A-Z]{1,3})(\d+)$")


def is_sheet(acc) -> bool:
    try:
        t = acc.get_table_iface()
        return t is not None and t.get_n_rows() >= 60000
    except Exception:
        return False


def _cell(table, r: int, c: int) -> str:
    try:
        t = Atspi.Table.get_accessible_at(table, r, c).get_text_iface()
        n = Atspi.Text.get_character_count(t)
        return Atspi.Text.get_text(t, 0, min(n, 500)) if n else ""
    except Exception:
        return ""


def formula(table, r: int, c: int) -> str:
    """The formula behind a cell. LibreOffice gives it without the = and only up to its first colon."""
    try:
        f = (Atspi.Table.get_accessible_at(table, r, c).get_attributes() or {}).get("Formula") or ""
        return ("=" + f.lstrip("=").removesuffix("\\") + (":..." if f.endswith("\\") else "")) if f else ""
    except Exception:
        return ""


def read_cells(el: Element, r1: int, c1: int, r2: int, c2: int, errors: bool = False) -> dict[tuple[int, int], str]:
    """What the cells show. errors: also find cells whose formula failed (LibreOffice gives those no text at all)."""
    table, got = el.acc.get_table_iface(), {}
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            if v := _cell(table, r, c):
                got[r, c] = v
            elif errors and (f := formula(table, r, c)):
                got[r, c] = f"#ERROR in {f}"
    return got


def cell_box(el: Element, r: int, c: int) -> tuple[int, int, int, int] | None:
    """Where a cell is on the screen; None if it is scrolled away."""
    try:
        e = el.acc.get_table_iface().get_accessible_at(r, c).get_extents(Atspi.CoordType.SCREEN)
    except Exception:
        return None
    x, y = e.x + el.off[0], e.y + el.off[1]
    (a, b, w, h) = el.box
    return (x, y, e.width, e.height) if e.width > 2 and e.height > 2 and a <= x + e.width // 2 < a + w and b <= y + e.height // 2 < b + h else None


def hidden(el: Element) -> tuple[list[int], list[int]]:
    """Rows and columns between those on the screen that have no place there: the user or a filter hid them."""
    r1, c1, r2, c2 = in_view(el)
    if (r2 - r1) > 400 or (c2 - c1) > 200:
        return [], []
    row = next((r for r in range(r1, r2 + 1) if cell_box(el, r, c1) or cell_box(el, r, c2)), None)
    col = next((c for c in range(c1, c2 + 1) if row is not None and cell_box(el, row, c)), None)
    if col is None:
        return [], []
    rows = [r for r in range(r1, r2 + 1) if cell_box(el, r, col)]
    cols = [c for c in range(c1, c2 + 1) if cell_box(el, row, c)]
    return [r for r in range(rows[0], rows[-1]) if r not in rows], [c for c in range(cols[0], cols[-1]) if c not in cols]


def in_view(el: Element) -> tuple[int, int, int, int]:
    """First and last row and column on the screen."""
    comp = el.acc.get_component_iface()
    e = comp.get_extents(Atspi.CoordType.SCREEN)

    def at(x, y):
        try:
            a = comp.get_accessible_at_point(x, y, Atspi.CoordType.SCREEN)
            m = CELL_NAME.search(a.get_name() or "")
            return int(m[2]) - 1, col_number(m[1])
        except Exception:
            return None
    W, H = el.box[2], el.box[3]
    a = at(e.x + 4, e.y + 4) or (0, 0)
    b = next((p for d in (6, 30, 60, 120) if (p := at(e.x + W - d, e.y + H - d))), None) or (a[0] + 30, a[1] + 12)
    return a[0], a[1], max(a[0], b[0]), max(a[1], b[1])


def read_sheet(el: Element, seconds: float = 1.5, most: int = 4000) -> tuple[dict[tuple[int, int], str], bool]:
    """Everything in the sheet: from A1 on, as far as something stands there. False = there is more than was read."""
    table, t0, n = el.acc.get_table_iface(), time.time(), 0
    r1, c1, r2, c2 = in_view(el)
    R, C = table.get_n_rows(), table.get_n_columns()
    r2, c2 = min(r2, r1 + 60), min(c2, c1 + 30)
    got = read_cells(el, r1, c1, r2, c2)          # what the user sees comes first
    done = {(r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)}

    def read(r, cols) -> bool:
        nonlocal n
        some = False
        for c in cols:
            if (r, c) not in done:
                done.add((r, c))
                n += 1
                if v := _cell(table, r, c):
                    got[r, c] = v
            some = some or (r, c) in got
        return some
    cols = list(range(0, c2 + 1))
    for r in range(0, r2 + 1):
        read(r, cols)
        if time.time() - t0 > seconds or n > most:
            return got, False
    if got:                                         # cells in between that show no text: LibreOffice keeps quiet about #N/A and other errors
        rows, columns = sorted({k[0] for k in got}), sorted({k[1] for k in got})
        blank = [(r, c) for r in range(rows[0], rows[-1] + 1) for c in range(columns[0], columns[-1] + 1) if (r, c) not in got]
        for k in blank[:500]:
            if time.time() - t0 > seconds * 0.7:
                break
            if f := formula(table, *k):
                got[k] = "#N/A" if f.replace(" ", "") == "=NA()" else f"(an error or nothing)  {{{f[:80]}}}"
    for k in list(got)[:600]:
        if not got[k].startswith(("#N/A", "(an error")) and (f := formula(table, *k)) and time.time() - t0 < seconds:
            got[k] += f"  {{{f[:80]}}}"
    empty, c = 0, c2 + 1                            # to the right: two empty columns end it
    while empty < 2 and c < C and any(k[1] >= c2 - 1 for k in got):
        some = any([read(r, [c]) for r in range(0, min(r2 + 1, 12))])
        empty = 0 if some else empty + 1
        cols.append(c)
        c += 1
        if time.time() - t0 > seconds:
            return got, False
    used = sorted({k[1] for k in got})
    empty, r = 0, r2 + 1                            # down: three empty rows end it
    while empty < 3 and r < R and used and any(k[0] >= r2 - 2 for k in got):
        empty = 0 if read(r, used) else empty + 1
        r += 1
        if time.time() - t0 > seconds or n > most:
            return got, False
    return got, True


def last_row(el: Element, cells: dict, seconds: float = 0.4) -> int | None:
    """The last row that holds something, for a sheet too long to be read whole. It is looked for in big steps and then by halves, so a hundred
    thousand rows cost a few dozen questions. Three empty rows in a row end it, as in read_sheet. None = it could not be told in time."""
    table, t0 = el.acc.get_table_iface(), time.time()
    R, used = table.get_n_rows(), {}
    for r, c in cells:
        used[c] = used.get(c, 0) + 1
    cols = sorted(used, key=lambda c: (-used[c], c))[:4]
    if not cols:
        return None

    def filled(r) -> bool:
        if time.time() - t0 > seconds:
            raise TimeoutError
        return r < R and any(_cell(table, r, c) for c in cols)

    def goes_on(r) -> bool:
        return any(filled(r + i) for i in range(3))
    try:
        low, step = max(r for r, _ in cells), 64
        while low + step < R and goes_on(low + step):
            low, step = low + step, step * 2
        high = min(low + step, R)               # something at low, nothing from high on
        while high - low > 1:
            mid = (low + high) // 2
            low, high = (mid, high) if goes_on(mid) else (low, mid)
        return max((r for r in range(low, min(low + 3, R)) if filled(r)), default=low)
    except TimeoutError:
        return None


# what LibreOffice calls the empty boxes of a slide says nothing ("PlaceHolder 3"); their style tells what each is for
BOX_STYLES = {"notes": "speaker notes of this slide", "page": "picture of the slide, not a text box", "number": "slide number"}


def _box_kind(acc, name: str) -> str:
    if not name.lower().startswith("placeholder"):
        return ""
    try:
        style = str((acc.get_attributes() or {}).get("style") or "").strip()
    except Exception:
        return ""
    return BOX_STYLES.get(style.lower(), style.lower())


def _drawn(acc, slide, kind: str) -> tuple[str, str, str, str] | None:
    """(role, name, text, place) of a shape on the slide, or of a slide in the list at the side. Role "" = not worth listing."""
    name = (acc.get_name() or "").strip()
    if kind == "document frame":
        return ("slide", name, "", "") if (acc.get_description() or "").strip() and acc.get_role_name() == "panel" else None
    if name.startswith("PageShape"):
        return "", name, "", ""
    try:
        page, e = (x.get_extents(Atspi.CoordType.SCREEN) for x in (slide.get_child_at_index(0), acc))
        share = [round(100 * a / max(1, b)) for a, b in ((e.x - page.x, page.width), (e.y - page.y, page.height), (e.width, page.width), (e.height, page.height))]
        place = "left {}%, top {}%, {}% wide, {}% high of the slide".format(*share)
    except Exception:
        place = ""
    role, about = acc.get_role_name(), (acc.get_description() or "").strip() or _box_kind(acc, name)
    return "shape", (name or role) + (f" ({about[:80]})" if about else ""), " / ".join(x for x in map(text_of, _paragraphs(acc)) if x.strip()), \
        ("picture, " if role in ("image", "icon") else "") + place


def _paragraphs(acc, depth: int = 0) -> list:
    out = []
    for i in range(min(acc.get_child_count(), 60)):
        c = acc.get_child_at_index(i)
        if c is None:
            continue
        if c.get_role_name() in ("paragraph", "heading") and "Text" in c.get_interfaces():
            out.append(c)
        elif depth < 4:
            out += _paragraphs(c, depth + 1)
    return out


def cell_paragraphs(el: Element) -> list:
    """The paragraphs of a table cell on a slide."""
    try:
        return _paragraphs(el.acc)
    except Exception:
        return []


def text_parts(el: Element) -> list:
    """The accessible texts of an element: its own, or those of the paragraphs in a shape."""
    try:
        if el.acc is None:
            return []
        return _paragraphs(el.acc) if el.role == "shape" else [el.acc] if "Text" in el.acc.get_interfaces() else []
    except Exception:
        return []


def text_of(acc) -> str:
    try:
        t = acc.get_text_iface() if isinstance(acc, bulk.Node) else acc
        return _between(t, 0, t.get_character_count() if t is not acc else Atspi.Text.get_character_count(acc)) or ""
    except Exception:
        return ""


def parts(el: Element) -> list[str]:
    return [text_of(p) for p in text_parts(el)]


def put_text(acc, text: str) -> bool:
    try:
        return bool(Atspi.EditableText.set_text_contents(acc, text))
    except Exception:
        return False


def swap(acc, i: int, char: str):
    """Put another character in this place."""
    try:
        Atspi.EditableText.insert_text(acc, i, char, len(char.encode()))
        Atspi.EditableText.delete_text(acc, i + 1, i + 2)
    except Exception:
        pass


def caret(acc, at: int) -> bool:
    try:
        acc.grab_focus()
        return bool(Atspi.Text.set_caret_offset(acc, at))
    except Exception:
        return False


def pick(els: list[Element]) -> bool:
    """Select these shapes of one slide, and nothing else."""
    try:
        slide = els[0].host[0]
        Atspi.Selection.clear_selection(slide)
        done = [Atspi.Selection.select_child(slide, e.host[1]) for e in els if e.host and e.host[0] is slide]
        return len(done) == len(els) and all(done)
    except Exception:
        return False


def keys_on_slide(el: Element) -> bool:
    """Does the keyboard belong to the slide this shape is on? Selecting a shape does not move it there: it may still be in the list
    of slides, where "Delete" deletes the whole slide."""
    try:
        slide = el.host[0]
        return any((k := slide.get_child_at_index(i)) is not None and k.get_state_set().contains(S.FOCUSED) for i in range(min(slide.get_child_count(), 400)))
    except Exception:
        return False


def name_box(pids: set[int] | None = None, known=None):
    """The small field that names the selected cells, once it has the keyboard; None if it has not."""
    def right(a, role):
        return role in ("text", "entry", "editbar") and a.get_state_set().contains(S.FOCUSED) and \
            bool(re.fullmatch(r"[^\s=]{1,60}", _value(a, "text") or ""))
    if known is not None:
        try:
            return known if right(known, known.get_role_name()) else None
        except Exception:
            pass
    desk = Atspi.get_desktop(0)
    for i in range(desk.get_child_count()):
        app = desk.get_child_at_index(i)
        try:
            if app is None or (pids and app.get_process_id() not in pids):
                continue
        except Exception:
            continue
        hit = _find(app, right)
        if hit is not None:
            return hit
    return None


def _find(acc, right, depth: int = 0):
    if depth > 14:
        return None
    for i in range(min(acc.get_child_count(), 80)):
        try:
            c = acc.get_child_at_index(i)
            if c is None or c.get_role_name() == "table":
                continue
            if right(c, c.get_role_name()):
                return c
            if c.get_state_set().contains(S.SHOWING) and (hit := _find(c, right, depth + 1)) is not None:
                return hit
        except Exception:
            continue
    return None


def windows(skip_apps=("kwin", "xdg-desktop-portal-kde", "ksecretd", "xdg-desktop-portal-gtk",
                       "tandem")) -> list[dict]:
    """Top-level windows: title, app, pid, box, active."""
    desk = Atspi.get_desktop(0)
    res = []
    for i in range(desk.get_child_count()):
        app = desk.get_child_at_index(i)
        if app is None or (app.get_name() or "") in skip_apps:
            continue
        for j in range(app.get_child_count()):
            w = app.get_child_at_index(j)
            if w is None:
                continue
            try:
                e = w.get_extents(Atspi.CoordType.SCREEN)
                st = w.get_state_set()
                res.append({"title": w.get_name() or "", "app": app.get_name(),
                            "pid": app.get_process_id(), "box": (e.x, e.y, e.width, e.height),
                            "active": st.contains(S.ACTIVE), "showing": st.contains(S.SHOWING)})
            except Exception:
                continue
    return res


def do_action(el: Element, prefer=("click", "press", "activate", "jump", "toggle", "check", "uncheck", "select", "switch", "dodefault", "clickancestor")) -> bool:
    act = el.acc.get_action_iface() if el.acc is not None else None
    if act is None:
        return False
    for _ in range(12 if el.page else 1):        # Firefox knows of none when it is asked for the first time, and of all a moment later
        if names := [(Atspi.Action.get_action_name(act, i) or "").lower() for i in range(act.get_n_actions())]:
            break
        time.sleep(0.012)
    for p in prefer:
        if p in names:
            return bool(act.do_action(names.index(p)))
    return False


def parent_text(el: Element) -> str:
    """The text of the block that a link stands in ("" if that is the page itself)."""
    p = el.acc.get_parent()
    return "" if p.get_role_name() == "document web" else _own_text(p)


def read_value(el: Element) -> str | None:
    """The field's text right now (None for password fields or if it cannot be read)."""
    return _value(el.acc, el.role) if el.acc is not None else None


def set_text(el: Element, text: str) -> bool:
    if el.acc is None or "password" in el.role:
        return False
    try:
        et = el.acc.get_editable_text_iface()
        if et is None:
            return False
        return bool(et.set_text_contents(text))
    except Exception:
        return False


if __name__ == "__main__":
    t = time.time()
    els = snapshot()
    for e in els:
        print(e.line(), e.box)
    print(f"{len(els)} elements in {time.time() - t:.3f}s")


_TELLS_LINKS: dict[int, float] = {}        # browser (process) -> since when it is known to tell where its links go; negative: when it last told nothing


def _leads_to(acc, pid: int | None = None) -> str:
    """The address behind a link. Firefox begins to collect them only when it is asked for one for the first time, and that
    question gets no answer: a link saved from it had no address until 22 December 2026. So it is asked again."""
    pid = pid or acc.get_process_id()
    for _ in range(12):
        hl = acc.get_hyperlink()
        u = hl.get_uri(0) if hl is not None else ""
        if u:
            _TELLS_LINKS[pid] = time.time()
        if u or hl is None or _TELLS_LINKS.get(pid, 0) > 0 or time.time() + _TELLS_LINKS.get(pid, 0) < 10:
            break
        time.sleep(0.04)
    else:
        _TELLS_LINKS[pid] = -time.time()      # links without an address: not waited for again soon
    return u if isinstance(u, str) and re.match(r"https?://", u) else ""


def link_url(el: Element) -> str:
    """The web address of a link on a page ("" for anything else). Firefox and Chromium give it as the link's hyperlink."""
    if el is None or el.role != "link" or el.acc is None:
        return ""
    try:
        return _leads_to(el.acc, el.pid)
    except Exception:  # noqa: BLE001
        return ""


def is_busy(doc) -> bool:
    """Does this page say that it is still loading?"""
    try:
        return doc.get_state_set().contains(S.BUSY)
    except Exception:  # noqa: BLE001
        return False


def links_in(el: Element, limit: int = 80) -> list[str]:
    """The web addresses of the links inside one element (a post), read from it directly: the screen list may stop before them."""
    if el is None or el.acc is None:
        return []
    out, todo, seen = [], [(el.acc, 0)], 0
    while todo and seen < limit:
        acc, depth = todo.pop()
        seen += 1
        try:
            role = acc.get_role_name()
            if role == "link" and (u := _leads_to(acc)):
                out.append(u)
            if depth < 12:
                n = acc.get_child_count()
                todo += [(acc.get_child_at_index(i), depth + 1) for i in reversed(range(min(n, 40)))]
        except Exception:  # noqa: BLE001
            continue
    return out
