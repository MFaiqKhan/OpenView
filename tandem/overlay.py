"""Overlay: an island at the top middle of the screen (its own process) showing what OpenView hears, thinks
and does, with Stop and the buttons of a question. At rest it is only the eye of the logo; it grows with what it says.

It is a layer-shell surface without keyboard focus, so it never steals typing from the app
the agent (or the user) is working in. On X11 it is a window of its own kind that the window manager leaves alone; elsewhere a plain window.

How it looks (22 December 2026, after a study of what desktop guides and other agents do): one line in the words of the task, in
the desktop's own font; the eye carries the state and is the only thing that moves; one accent colour, used only while OpenView
has the mouse; Stop is the strongest thing on it. Every pair of colours is tested for contrast (tests/test_island.py).

Parent -> overlay (JSON lines on stdin):
  {"state": "listening|thinking|acting|checking|waiting|paused|blocked|done|guide|idle", "text": "..."}
  {"heard": "..."}  {"say": "..."}  {"confirm": {"id": 1, "text": "...", "seconds": 15, "yes": "Send it", "no": "Don't send"}}
  {"timer": {"until": <epoch s>, "total": <s>} | null}  {"key": "yes|no|move"}  {"keys": {"yes": "Meta+Shift+Enter", "no": "...", "move": "..."}}
  {"busy": true|false}  {"level": 0.0-1.0}  {"mic": true|false|null} (on, off, there is none)  {"confirm_done": 1}  {"target": [x, y, w, h] | null}
  {"aim": {"box": [x, y, w, h], "label": "Click Save", "hold": false} | null}  {"marks": [see draw.py] | null, "moved": false}  {"edge": "top|bottom"}  {"recording": true|false}  {"quit": true}
  {"can_undo": true|false, "changes": 3} (how many files the last task changed)  {"type": true|false} (open or close the text bar)
  {"sees": "Sees only Firefox. Goes to DeepSeek."} (shown while the pointer is on the island)
  {"preview": {"jpeg": base64, "w": 240, "h": 150} | null} (the background desktop, background.py)  {"preview_big": true|false}
Overlay -> parent (JSON lines on stdout):
  {"ready": true, "layer": true}  {"island": {"cx": 960, "top": 0} | null}  {"layout": {"size": [w, h], "stop": [x, y, w, h] | null, ...}}  {"stop": true}  {"close": true}  {"confirm": {"id": 1, "ok": true|false, "why": "button|timeout"}}
  {"typed": "a task"} (the text bar)  {"typing": true|false} (it opened or closed)  {"undo": true} (the Undo button)  {"changes": true} (the button that shows what changed)
  {"mic": true|false} (the microphone switch)

The text bar lets the user type instead of talk in the same session. The island takes the keyboard only while the bar is
open, and closes the bar when a question comes: typed words never answer one (session.py).
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import draw

NARROW, WIDE = 44, 520   # the island: its width at rest (only the eye) and at most
HOLDING = "holding still"  # in the status while the user has the mouse or keyboard: the island makes itself small
SHADOW = 16              # room around the island for its shadow
REST, STAYS = 5.0, 12.0  # seconds: after a remark, and after an answer, it goes back to being only the eye


def pos_file() -> Path:
    """Where the island was dragged to, kept for the next start."""
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "tandem" / "island.json"


def load_pos():
    try:
        d = json.loads(pos_file().read_text())
        return {"cx": int(d["cx"]), "top": int(d["top"])}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_pos(pos):
    f = pos_file()
    try:
        if pos is None:
            f.unlink(missing_ok=True)
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(pos))
    except OSError:
        pass


# ---------- colours ----------
# act: the accent, only while OpenView has the mouse. ask: it needs you. All flat; text has at least 4.5:1, signs and buttons 3:1.
LOOK = {
    "dark": {"body": "#17181b", "line": "#3a3c43", "text": "#ffffff", "soft": "#b9bbc2", "button": "#33353b", "button_on": "#454850", "button_text": "#ffffff",
             "stop": "#ffffff", "stop_on": "#dcdee3", "stop_text": "#16181d", "yes": "#1f62e0", "yes_on": "#2a69e2", "yes_text": "#ffffff",
             "field": "#292b30", "act": "#74a5ff", "ask": "#ffb340", "done": "#3dd56d", "blocked": "#ff7b73", "on_sign": "#16181d"},
    "light": {"body": "#ffffff", "line": "#c9cbd1", "text": "#16181d", "soft": "#565960", "button": "#e8e9ec", "button_on": "#d9dbe0", "button_text": "#16181d",
              "stop": "#16181d", "stop_on": "#34373e", "stop_text": "#ffffff", "yes": "#1a5bd6", "yes_on": "#1450c2", "yes_text": "#ffffff",
              "field": "#eeeff1", "act": "#1a5bd6", "ask": "#a85500", "done": "#1a7f37", "blocked": "#c8102e", "on_sign": "#ffffff"},
}
# the desktop asks for more contrast: nothing in grey, and a line around everything
MORE = {"dark": {"body": "#000000", "line": "#ffffff", "soft": "#ffffff"}, "light": {"body": "#ffffff", "line": "#000000", "soft": "#000000"}}
SIGN = {"acting": "act", "waiting": "ask", "done": "done", "checking": "done", "blocked": "blocked", "paused": "soft", "guide": "act"}      # the eye's colour; otherwise like the text


def clock_words(left: int) -> str:
    """Seconds as "1:13" or "1:05:00"."""
    return f"{left // 3600}:{left // 60 % 60:02d}:{left % 60:02d}" if left >= 3600 else f"{left // 60}:{left % 60:02d}"


def colours(theme: str, more: bool = False) -> dict:
    return {**LOOK[theme], **(MORE[theme] if more else {})}


def rgb(c: str) -> tuple[float, float, float]:
    return tuple(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))


def contrast(a: str, b: str) -> float:
    """The contrast of two colours as the web standard WCAG measures it: 1 to 21."""
    def light(c):
        r, g, b_ = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb(c))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_
    x, y = sorted((light(a), light(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def css(c: dict, z: float) -> bytes:
    """z: how much bigger than usual the desktop's own letters are. The font is the desktop's."""
    p = lambda n: f"{round(n * z)}px"                    # noqa: E731
    return f"""
window {{ background: rgba(0,0,0,0); }}
.island {{ background: none; border: none; }}            /* the body, the eye and the words are drawn by hand */
.question {{ color: {c['text']}; font-size: {p(14)}; font-weight: 600; }}
.reason {{ color: {c['soft']}; font-size: {p(13)}; }}
.clock {{ color: {c['text']}; font-weight: 600; font-size: {p(14)}; font-feature-settings: "tnum"; }}
.hint {{ color: {c['soft']}; font-size: {p(12)}; }}
.rec {{ color: {c['blocked']}; font-weight: 700; font-size: {p(12)}; }}
button {{ background-image: none; border: none; box-shadow: none; text-shadow: none; outline: none; border-radius: {p(8)}; background-color: {c['button']};
         padding: 0 {p(12)}; min-height: {p(28)}; min-width: 0; transition: background-color 100ms ease-out; }}
button label {{ color: {c['button_text']}; font-weight: 600; font-size: {p(13)}; }}
button:hover {{ background-color: {c['button_on']}; }}
button.tool {{ background-color: transparent; padding: 0; min-width: {p(28)}; }} button.tool:hover {{ background-color: {c['button']}; }}
button.stop {{ background-color: {c['stop']}; }} button.stop:hover {{ background-color: {c['stop_on']}; }} button.stop label {{ color: {c['stop_text']}; }}
button.yes {{ background-color: {c['yes']}; padding: 0 {p(18)}; }} button.yes:hover {{ background-color: {c['yes_on']}; }} button.yes label {{ color: {c['yes_text']}; }}
button.no {{ padding: 0 {p(18)}; }}
entry.bar {{ background-color: {c['field']}; background-image: none; color: {c['text']}; caret-color: {c['text']}; border: none; box-shadow: none;
            border-radius: {p(8)}; padding: 0 {p(10)}; min-height: {p(32)}; font-size: {p(14)}; }}
""".encode()


# ---------- the eye ----------
A, CORNER, LID = 10.5, 1.6, 13.3       # half its width, half the gap in its corners, how high its lids are drawn: the logo's own proportions
READS = (-1.0, -0.45, 0.1, 0.6, 1.0)   # where the pupil rests on its way along a line


def _lid(o: float, side: int) -> list:
    return [(A * (2 * u - 1), side * o * (((1 - u) ** 2 + u * u) * CORNER + 2 * u * (1 - u) * LID)) for u in (i / 14 for i in range(15))]


def blink(t: float) -> float:
    """How far the eye is open: it blinks every six seconds or so."""
    p = t % 6.1
    return 1 - 0.92 * p / 0.07 if p < 0.07 else 0.08 + 0.92 * (p - 0.07) / 0.11 if p < 0.18 else 1.0


def reading(t: float) -> tuple[float, float]:
    """Where the pupil is while it thinks: it moves like an eye that reads, in small jumps along a line and then down to the next."""
    n, p = divmod(t, 1.35)
    i = min(int(p / 0.27), len(READS) - 1)
    was, to = READS[i - 1], READS[i]
    k = min(1.0, (p - i * 0.27) / (0.14 if i == 0 else 0.07))
    down = (-0.8, 0.0, 0.8)
    return was + (to - was) * k, down[int(n) % 3] + (down[int(n - 1) % 3] - down[int(n) % 3]) * (1 - k) * (i == 0)


def eye(st: str, t: float = 0.0, levels=(), towards=(0.0, 0.0), still: bool = False, mic: bool | None = True) -> list[tuple]:
    """OpenView's sign: the eye with voice bars from its logo, as ("line", width, points), ("dot", x, y, radius) and ("cut", width, points)
    in a box of 28 by 28 around (0, 0). Bars: it hears. A pupil: it reads, or looks at what it is about to touch. Closed: the microphone is off."""
    if st in ("done", "blocked"):
        mark = [(-3.7, 0.3), (-1.1, 2.9), (3.9, -2.7)] if st == "done" else [(0, -4.6), (0, 0.6)]
        return [("dot", 0, 0, 8.6), ("cut", 2.0, mark)] + ([("cut", 2.4, [(0, 3.9), (0, 3.95)])] if st == "blocked" else [])
    if st == "checking":                 # the answer is there, the second look is not over
        ring = [(8.0 * math.cos(a), 8.0 * math.sin(a)) for a in (i * math.pi / 16 for i in range(33))]
        return [("line", 1.7, ring), ("line", 1.9, [(-3.4, 0.3), (-1.0, 2.6), (3.6, -2.5)])]
    if st == "idle" and mic is False:    # asleep
        lid = [(x, y - 3.0) for x, y in _lid(0.62, 1)]
        return [("line", 1.8, lid)] + [("line", 1.6, [(x, y), (x * 1.18, y + 3.0)]) for x, y in (lid[3], lid[7], lid[11])]
    o = 1.0 if still or st in ("acting", "paused") else blink(t)
    out = [("line", 1.8, _lid(o, -1)), ("line", 1.8, _lid(o, 1))]
    if o < 0.55:
        return out
    if st == "paused":
        return out + [("line", 2.3, [(x, -3.0), (x, 3.0)]) for x in (-2.3, 2.3)]
    if st in ("listening", "idle"):
        lv = [*(0.0, 0.0, 0.0), *levels][-3:]
        lv = (lv[1], lv[2], lv[0])       # the newest in the middle
        return out + [("line", 2.0, [(x, -h), (x, h)]) for x, h in ((3.5 * (i - 1), (1.0, 2.2, 1.0)[i] + (2.6, 3.4, 2.6)[i] * min(1.0, 1.5 * v)) for i, v in enumerate(lv))]
    x, y = (0.0, 0.0) if still else reading(t) if st == "thinking" else towards
    return out + [("dot", 3.7 * x, 2.4 * y, 3.0)]


def signs(kind: str) -> list[list]:
    """The small drawings of the controls, as lines in a box of 18 by 18 around (0, 0)."""
    if kind.startswith("mic"):
        arc = lambda r, x, y, a, b: [(x + r * math.cos(t), y + r * math.sin(t)) for t in (a + (b - a) * i / 10 for i in range(11))]      # noqa: E731
        top = arc(2.6, 0, -4.2, math.pi, 2 * math.pi)
        body = [*top, *arc(2.6, 0, -0.6, 0, math.pi), top[0]]
        return [body, arc(5.2, 0, -0.8, 0, math.pi), [(0, 4.6), (0, 7.0)], [(-2.4, 7.0), (2.4, 7.0)]] + ([[(-6.6, -7.0), (6.6, 6.6)]] if kind == "mic-off" else [])
    if kind == "keys":
        return [[(-8, -5), (8, -5), (8, 5), (-8, 5), (-8, -5)], *([(x, -1.7), (x + 0.1, -1.7)] for x in (-4.6, -1.5, 1.5, 4.6)), [(-3.2, 1.9), (3.2, 1.9)]]
    if kind == "settings":
        knob = lambda x, y: [(x + 2.1 * math.cos(t), y + 2.1 * math.sin(t)) for t in (i * math.pi / 8 for i in range(17))]      # noqa: E731
        return [[(-7, -3.4), (0.4, -3.4)], knob(2.6, -3.4), [(4.9, -3.4), (7, -3.4)], [(-7, 3.4), (-4.9, 3.4)], knob(-2.6, 3.4), [(-0.4, 3.4), (7, 3.4)]]
    return [[(-4.6, -4.6), (4.6, 4.6)], [(-4.6, 4.6), (4.6, -4.6)]]


# ---------- words ----------
_ROLE = r"(?:push button|toggle button|button|link|entry|text|check box|radio button|combo box|menu item|list item|page tab|icon|cell|heading|label|table cell|tree item|spin button|password text|document web|section|panel|item)"
LABEL = {"listening": "Listening", "thinking": "Thinking", "acting": "Working", "waiting": "Waiting for you",
         "paused": "Paused", "blocked": "Blocked", "idle": "Ready", "guide": "Your turn", "done": "Done", "checking": "Checking"}


def left_text(left) -> str:
    """Seconds left on a question: "45", or "29:12" when it stays open for minutes."""
    if left in ("", None):
        return ""
    left = int(left)
    return f"{left // 60}:{left % 60:02d}" if left >= 100 else str(left)


def human(text: str) -> str:
    """The agent's step as a person would say it: "click button 'Save'" -> "Clicking “Save”"."""
    t = (text or "").strip()
    q = lambda m: "“" + m.strip("'\"") + "”"      # noqa: E731
    m = re.match(rf"^(click|double_click|right_click)\s+{_ROLE}\s+('.*?'|\".*?\")(.*)$", t)
    if m:
        verb = {"click": "Clicking", "double_click": "Opening", "right_click": "Opening the menu of"}[m.group(1)]
        return f"{verb} {q(m.group(2))}"
    m = re.match(rf"^type\s+('.*?'|\".*?\")(?:\s+into\s+{_ROLE}\s*('.*?'|\".*?\")?)?.*?(\s*\+ Return)?$", t)
    if m:
        what = m.group(1).strip("'\"")
        where = f" into {q(m.group(2))}" if m.group(2) else ""
        return (f"Typing “{what[:40]}{'…' if len(what) > 40 else ''}”{where}" + (" and pressing Enter" if m.group(3) else ""))
    m = re.match(r"^choose\s+('.*?'|\".*?\")\s+in\s+('.*?'|\".*?\")", t)
    if m:
        return f"Choosing {q(m.group(1))} in {q(m.group(2))}"
    m = re.match(r"^key\s+(.+)$", t)
    if m:
        return "Pressing " + "+".join(k.capitalize() if len(k) > 1 else k.upper() for k in m.group(1).split("+"))
    m = re.match(r"^open\s+(.+)$", t)
    if m:
        return f"Opening {m.group(1)}"
    for a, b in (("move ", "Moving "), ("copy ", "Copying "), ("rename ", "Renaming "), ("save as ", "Saving as "),
                 ("write the new file ", "Writing "), ("make the folder ", "Making the folder "), ("scroll", "Scrolling"),
                 ("focus ", "Switching to "), ("select ", "Selecting "), ("replace ", "Replacing "), ("read ", "Reading ")):
        if t.startswith(a):
            return b + t[len(a):]
    return t[:1].upper() + t[1:]


ORDERS = {"Clicking": "Click", "Opening": "Open", "Typing": "Type", "Pressing": "Press", "Choosing": "Choose", "Moving": "Move", "Copying": "Copy", "Renaming": "Rename",
          "Saving": "Save", "Writing": "Write", "Making": "Make", "Scrolling": "Scroll", "Switching": "Switch", "Selecting": "Select", "Replacing": "Replace", "Reading": "Read"}


def question_parts(text: str) -> tuple[str, str]:
    """The question itself, and what there is to know about it: "click button 'Send'\\nThis sends the mail. Should I?" ->
    ("Click “Send”?", "This sends the mail.")."""
    head, _, rest = (text or "").strip().partition("\n")
    first, _, more = human(head).partition(" ")
    head = f"{ORDERS.get(first, first)} {more.replace(' and pressing Enter', ' and press Enter')}".strip()
    rest = re.sub(r"\s*(Should I\?|Or just say “yes” or “no”\.)", "", rest).strip()
    return (head if head[-1:] == "?" else head.rstrip(".") + "?") if head else "", rest


def theme_now() -> str:
    """The island's look from the saved settings: "light", "dark", or "auto" (like the desktop)."""
    try:
        from .app import load
        t = load().get("island_theme")
        return t if t in ("light", "dark") else "auto"
    except Exception:   # noqa: BLE001  a broken settings file never stops the island
        return "auto"


def rounded(cr, x, y, w, h, r):
    r = min(r, h / 2, w / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def frame_level(state: str, busy: bool) -> float:
    """A thin still line around the screen says that OpenView has the mouse; it is gone while the user has it."""
    return 1.0 if busy and state in ("acting", "thinking", "checking") else 0.0


def main():
    if sys.platform == "win32":
        from .overlay_tk import main as tk_main
        return tk_main()
    if sys.platform == "darwin":
        from .overlay_mac import main as mac_main
        return mac_main()
    import cairo
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Gdk, Gio, GLib, Gtk, Pango, PangoCairo
    layer = None
    try:
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell
        layer = GtkLayerShell if GtkLayerShell.is_supported() else None
    except (ImportError, ValueError):
        pass
    # what the desktop wants: its light or dark look, more contrast, no movement
    desk = {"color-scheme": 1, "contrast": 0, "reduced-motion": 0}
    state = {"confirm": None, "state": "idle", "levels": [0.0] * 3, "width": float(NARROW), "goal": NARROW, "from": float(NARROW), "since": 0.0,
             "edge": "top", "away": False, "t0": time.time(), "pos": load_pos(), "compact": False, "timer": None, "busy": False, "mic": None,
             "choice": theme_now(), "theme": "dark", "rest": True, "shown": False, "sees": "", "keys": {}}

    def out(d):
        sys.stdout.write(json.dumps(d) + "\n")
        sys.stdout.flush()

    GLib.set_prgname("org.tandem.Overlay")
    gtk = Gtk.Settings.get_default()
    font = Pango.FontDescription.from_string(gtk.get_property("gtk-font-name") or "Sans 10")
    px = font.get_size() / Pango.SCALE * (1 if font.get_size_is_absolute() else max(96, gtk.get_property("gtk-xft-dpi") / 1024) / 72)
    Z = min(2.0, max(1.0, px / 13.4))         # the desktop's letters are bigger than usual: so is the island
    look = {"c": colours("dark")}
    prov = Gtk.CssProvider()
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, 800)
    # on X11 the panel goes past the window manager: always on top, and never the active window
    free = layer is None and "X11" in type(Gdk.Display.get_default()).__name__
    win = Gtk.Window(type=Gtk.WindowType.POPUP if free else Gtk.WindowType.TOPLEVEL, title="OpenView panel")
    win.set_decorated(False)
    win.set_resizable(False)
    win.set_accept_focus(False)
    win.set_focus_on_map(False)
    win.set_keep_above(True)
    win.set_skip_taskbar_hint(True)
    vis = win.get_screen().get_rgba_visual()
    if vis:
        win.set_visual(vis)
    win.set_app_paintable(True)

    def still() -> bool:
        return bool(desk["reduced-motion"]) or not gtk.get_property("gtk-enable-animations")

    def screen():
        d = Gdk.Display.get_default()
        gw = win.get_window()
        m = (d.get_monitor_at_window(gw) if gw is not None else None) or d.get_primary_monitor() or d.get_monitor(0)
        return m.get_geometry() if layer is not None else m.get_workarea()

    def size():
        """The window's size as it will be: while the island grows, GTK still reports the old one."""
        w, h = win.get_size()
        return max(int(state["width"]) + 2 * SHADOW, 1), h

    def clamp(pos):
        g = screen()
        w, h = size()
        pos["cx"] = int(min(max(pos["cx"], w // 2), max(w // 2, g.width - w + w // 2)))
        pos["top"] = int(min(max(pos["top"], 0), max(0, g.height - h)))
        return pos

    def place():
        """An island at the top middle of the screen (or the bottom middle, if the parent asks),
        or where the user dragged it: then it keeps its middle there while it grows and shrinks."""
        top = state["edge"] == "top"
        pos = None if state["away"] else state["pos"]       # out of the way of a click: also a dragged island goes
        g = screen()
        w, h = size()
        if pos is not None:
            pos = clamp(dict(pos))        # its place stays the middle the user chose, also when a wide island has to give way at the edge
            left = pos["cx"] - w // 2
        if free:
            if pos is not None:
                win.move(g.x + left, g.y + pos["top"])
            else:
                win.move(g.x + (g.width - w) // 2, g.y if top else g.y + g.height - h)
        if layer is None:
            return
        E = layer.Edge
        if pos is not None:
            for e, on in ((E.TOP, True), (E.BOTTOM, False), (E.LEFT, True), (E.RIGHT, False)):
                layer.set_anchor(win, e, on)
            layer.set_margin(win, E.LEFT, left)
            layer.set_margin(win, E.TOP, pos["top"])
            return
        for e, on in ((E.TOP, top), (E.BOTTOM, not top), (E.LEFT, False), (E.RIGHT, False)):
            layer.set_anchor(win, e, on)
        layer.set_margin(win, E.TOP, 0)       # the shadow's room puts the island 16 px below the edge
        layer.set_margin(win, E.BOTTOM, 0)
        layer.set_margin(win, E.LEFT, 0)

    if layer is not None:
        layer.init_for_window(win)
        layer.set_namespace(win, "org.tandem.Overlay")
        layer.set_layer(win, layer.Layer.OVERLAY)
        layer.set_keyboard_mode(win, layer.KeyboardMode.NONE)
        layer.set_exclusive_zone(win, 0)
    place()

    def cls(w, *names):
        for n in names:
            w.get_style_context().add_class(n)
        return w

    def label(name, lines=1):
        lb = cls(Gtk.Label(xalign=0.0, wrap=lines > 1, lines=lines, ellipsize=Pango.EllipsizeMode.END), name)
        lb.set_max_width_chars(60)
        lb.set_no_show_all(True)
        return lb

    def button(text, *names, tip="", go=None):
        b_ = cls(Gtk.Button(label=text, can_focus=False, valign=Gtk.Align.CENTER, tooltip_text=tip or None), *names)
        b_.set_no_show_all(True)
        if go:
            b_.connect("clicked", lambda *_: go())
        return b_

    island = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "island")
    pad = round(8 * Z)
    inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=round(6 * Z), margin_start=pad, margin_end=pad, margin_top=round(4 * Z), margin_bottom=round(4 * Z))
    island.pack_start(inner, True, True, 0)
    row = Gtk.Box(spacing=pad)

    # ---------- the eye ----------
    light = Gtk.DrawingArea(valign=Gtk.Align.CENTER)
    light.set_size_request(round(28 * Z), round(32 * Z))

    def sign_state():
        st_ = "waiting" if state["confirm"] else state["state"]
        return "listening" if st_ == "idle" and state["mic"] is not False and max(state["levels"]) > 0.12 else st_

    def moves() -> bool:
        """Does the eye move by itself now?"""
        return not still() and sign_state() in ("thinking", "listening", "waiting") or bool(board.get("aim"))

    def draw_eye(w, cr):
        al = w.get_allocation()
        st_, c = sign_state(), look["c"]
        aim_ = board.get("aim")
        towards = (0.0, 0.0)
        if aim_:                           # it looks at what OpenView is about to touch
            g, (x, y, w_, h_) = screen(), aim_["box"]
            pos = state["pos"] if state["pos"] and not state["away"] else {"cx": g.width // 2, "top": 0 if state["edge"] == "top" else g.height}
            dx, dy = x + w_ / 2 - pos["cx"], y + h_ / 2 - pos["top"]
            n = math.hypot(dx, dy) or 1.0
            towards = (dx / n, dy / n)
        cr.translate(al.width / 2, al.height / 2)
        cr.scale(Z, Z)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        for kind, *a in eye(st_, time.time() - state["t0"], state["levels"], towards, still(), state["mic"]):
            cr.set_source_rgb(*rgb(c["on_sign"] if kind == "cut" else c[SIGN.get(st_, "text" if st_ != "idle" or state["mic"] is not False else "soft")]))
            if kind == "dot":
                cr.arc(*a, 0, 2 * math.pi)
                cr.fill()
            else:
                cr.set_line_width(a[0])
                cr.move_to(*a[1][0])
                for p in a[1][1:]:
                    cr.line_to(*p)
                cr.stroke()
        return False

    light.connect("draw", draw_eye)

    # ---------- the words: drawn by hand, so that a growing island uncovers them instead of breaking them anew ----------
    say = Gtk.DrawingArea(hexpand=True, valign=Gtk.Align.CENTER)
    say.set_no_show_all(True)
    words = {"now": "", "next": None, "alpha": 1.0, "at": 0.0}

    def lay(text, w, size_=14, weight=600, lines=2):
        l_ = w.create_pango_layout(text)
        fd = font.copy()
        fd.set_absolute_size(size_ * Z * Pango.SCALE)
        fd.set_weight(weight)
        l_.set_font_description(fd)
        l_.set_wrap(Pango.WrapMode.WORD_CHAR)
        l_.set_ellipsize(Pango.EllipsizeMode.END)
        l_.set_height(-lines)
        return l_

    def text_size(text, most):
        """How wide and high the words are when they may take `most` pixels, in one line or two."""
        l_ = lay(text, say)
        w_, h_ = l_.get_pixel_size()
        if w_ > most:
            l_.set_width(int(most * Pango.SCALE))
            w_, h_ = l_.get_pixel_size()
            for part in (0.62, 0.72, 0.84):      # two lines of about the same length, not one long and one word
                l_.set_width(int(most * part * Pango.SCALE))
                if l_.get_line_count() <= 2 and not l_.is_ellipsized():
                    return int(most * part) + 1, l_.get_pixel_size()[1]
            return int(most), h_
        return w_ + 1, h_

    def draw_words(w, cr):
        if not words["now"]:
            return False
        l_ = lay(words["now"], w)
        l_.set_width(int(words.get("w", 1) * Pango.SCALE))
        al = w.get_allocation()
        cr.rectangle(0, 0, al.width, al.height)
        cr.clip()
        cr.set_source_rgba(*rgb(look["c"]["text"]), words["alpha"])
        cr.move_to(0, max(0, (al.height - l_.get_pixel_size()[1]) / 2))
        PangoCairo.show_layout(cr, l_)
        return False

    say.connect("draw", draw_words)

    def tell(text, at_once=False):
        """New words take the place of the old ones: out in 60 ms, in within 100 ms. The same words again change nothing."""
        text = " ".join((text or "").split())
        if text == (words["next"] if words["next"] is not None else words["now"]):
            return
        words["at"] = time.time()
        if at_once or not words["now"] or not text or still() or not say.get_mapped():
            words["now"], words["next"], words["alpha"] = text, None, 1.0 if at_once or still() else 0.0
        else:
            words["next"] = text
        reshape()

    # ---------- buttons ----------
    def tool(kind, tip, go):
        """A small sign of one's own drawing, so that it does not depend on which letters the desktop's font has."""
        b_ = button("", "tool", tip=tip, go=go)
        pic = Gtk.DrawingArea()
        pic.set_size_request(round(18 * Z), round(18 * Z))

        def draw_tool(w, cr):
            al = w.get_allocation()
            cr.translate(al.width / 2, al.height / 2)
            cr.scale(Z, Z)
            cr.set_source_rgb(*rgb(look["c"]["text" if b_.get_state_flags() & Gtk.StateFlags.PRELIGHT else "soft"]))
            cr.set_line_width(1.6)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            for line_ in signs(kind if kind != "mic" or state["mic"] else "mic-off"):
                cr.move_to(*line_[0])
                for p in line_[1:]:
                    cr.line_to(*p)
                cr.stroke()
            return False
        pic.connect("draw", draw_tool)
        b_.remove(b_.get_child()) if b_.get_child() else None
        b_.add(pic)
        pic.show()
        return b_

    def close_now():
        show_ring(None)
        win.hide()   # at once: ending the task and the microphone takes a moment
        out({"close": True})

    def switch_mic(on=None):
        if state["mic"] is None:
            return
        state["mic"] = not state["mic"] if on is None else on
        state["levels"] = [0.0] * 3
        out({"mic": state["mic"]})
        mic_shown()

    def mic_shown():
        mic_b.set_visible(state["mic"] is not None)
        mic_b.set_tooltip_text("Microphone on. Click to turn it off." if state["mic"] else "Microphone off. Click to turn it on.")
        mic_b.queue_draw()
        light.queue_draw()
        inform()
        wake()

    clock = label("clock")              # a timed task ("for 100 seconds"): the time left
    clock.set_valign(Gtk.Align.CENTER)
    rec = label("rec")
    rec.set_text("● REC")
    stop = button("Stop", "stop", tip="Stop (also Meta+Shift+Esc, or say “OpenView, stop”)", go=lambda: out({"stop": True}))
    undo_b = button("Undo", tip="Put back the files the last task changed", go=lambda: (undo_b.hide(), changes_b.hide(), out({"undo": True}), reshape()))
    changes_b = button("Changes", tip="See what the last task changed in your files, line by line", go=lambda: out({"changes": True}))
    for w, grow in ((light, False), (say, True), (clock, False), (rec, False), (changes_b, False), (undo_b, False), (stop, False)):
        row.pack_start(w, grow, grow, 0)
    say.set_margin_end(round(6 * Z))
    # below it, only while the pointer is on the island: what OpenView sees now, and the small controls. Below and not beside, so that Stop
    # does not slide away from a hand that reaches for it
    tools = Gtk.Box(spacing=round(2 * Z))
    tools.set_no_show_all(True)
    info = label("hint")
    info.set_margin_start(round(6 * Z))
    mic_b = tool("mic", "", switch_mic)
    kbd = tool("keys", "Type a task instead of saying it", lambda: open_bar(not bar.get_visible()))
    gear = tool("settings", "Settings and more (or right-click the island)", lambda: show_menu())
    close = tool("close", "Close OpenView", close_now)
    tools.pack_start(info, True, True, 0)
    for w in (mic_b, kbd, gear, close):
        tools.pack_start(w, False, False, 0)
    for w in (info, kbd, gear, close):
        w.show()
    bar = cls(Gtk.Entry(placeholder_text="Type a task, then Enter. Esc closes."), "bar")
    bar.set_no_show_all(True)
    # --background (background.py): a live picture of the desktop OpenView works in; a click makes it bigger or smaller
    shot = Gtk.Image()
    shot_box = Gtk.EventBox(tooltip_text="The desktop OpenView works in. Click: bigger or smaller.")
    shot_box.add(shot)
    shot.show()
    shot_box.set_no_show_all(True)
    # a question: what it is about in the top row, what there is to know below, then how to answer
    question = label("question", 4)
    question.set_valign(Gtk.Align.CENTER)
    row.pack_start(question, True, True, 0)
    row.reorder_child(question, 1)
    reason = label("reason", 12)
    reason.set_margin_start(round(36 * Z))
    btns = Gtk.Box(spacing=pad)
    btns.set_no_show_all(True)
    btns.set_margin_start(round(36 * Z))
    btns.set_margin_bottom(round(4 * Z))
    hint = label("hint")
    no = button("Don't", "no", go=lambda: answer(False, "button"))
    yes = button("Do it", "yes", go=lambda: answer(True, "button"))
    btns.pack_start(hint, True, True, 0)
    btns.pack_end(yes, False, False, 0)
    btns.pack_end(no, False, False, 0)
    for w in (hint, no, yes):
        w.show()
    for w in (row, reason, bar, shot_box, btns, tools):      # the top row never moves: Stop stays where a hand reaches for it
        inner.pack_start(w, False, False, 0)
    room = Gtk.Box(margin=SHADOW)
    room.pack_start(island, True, True, 0)
    win.add(room)

    def paint(w, cr):
        """The island's shadow, body and edge, under its buttons and words."""
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        al, c = island.get_allocation(), look["c"]
        x, y, wd, ht = al.x, al.y, al.width, al.height
        r = min(20 * Z, ht / 2)
        for i in range(8, 0, -1):         # a soft shadow, deeper below than above
            rounded(cr, x - i, y - i * 0.5 + 4, wd + i * 2, ht + i * 1.4, r + i)
            cr.set_source_rgba(0, 0, 0, 0.030 * (1 - i / 9))
            cr.fill()
        rounded(cr, x, y, wd, ht, r)
        cr.set_source_rgb(*rgb(c["body"]))
        cr.fill()
        tm = state["timer"]
        if tm and not state["confirm"]:       # the time used so far: a thin line along the bottom
            cr.save()
            rounded(cr, x, y, wd, ht, r)
            cr.clip()
            cr.rectangle(x, y + ht - 3, wd * min(1.0, max(0.0, 1 - (tm["until"] - time.time()) / max(1.0, tm["total"]))), 3)
            cr.set_source_rgb(*rgb(c["act"]))
            cr.fill()
            cr.restore()
        rounded(cr, x + 0.5, y + 0.5, wd - 1, ht - 1, r - 0.5)
        cr.set_source_rgb(*rgb(c["line"]))
        cr.set_line_width(1.0)
        cr.stroke()
        return False

    win.connect("draw", paint)

    # ---------- how wide ----------
    def measure():
        """How wide the island wants to be for what it shows now; the words get their place on the way."""
        most = WIDE * Z
        if state["confirm"] or bar.get_visible() or shot_box.get_visible():
            wide = most
        else:
            wide = 2 * pad + 28 * Z
            for p_ in (clock, rec, changes_b, undo_b, stop):
                if p_.get_visible():
                    wide += p_.get_preferred_width()[1] + pad
        text = words["next"] if words["next"] is not None else words["now"]
        on = bool(text) and not state["rest"] and not state["confirm"]
        say.set_visible(on)
        if on:
            room_ = most - (2 * pad + 28 * Z + sum(p_.get_preferred_width()[1] + pad for p_ in (clock, rec, changes_b, undo_b, stop) if p_.get_visible()) + pad + 6 * Z)
            w_, h_ = text_size(text, room_)
            words["w"] = max(w_, 1) if words["next"] is None else words.get("w", w_)
            words["goal"] = w_
            say.set_size_request(-1, max(round(32 * Z), h_ + round(8 * Z)))
            wide += w_ + pad + 6 * Z
        if tools.get_visible():
            wide = max(wide, 2 * pad + 6 * Z + lay(info.get_text(), info, 12, 400, 1).get_pixel_size()[0] + 4 * 30 * Z + 8)
        return int(max(NARROW * Z, min(most, wide)))

    anim = {"id": 0, "last": 0.0}

    def frame(_w, _clock):
        """The short movements: the island's width (180 ms) and the words. It runs only as long as something moves."""
        now = time.time()
        dt, anim["last"] = min(0.2, now - anim["last"]), now
        busy = False
        k = 1.0 if still() else min(1.0, (now - state["since"]) / 0.18)
        k = 1 - (1 - k) ** 3
        w_ = state["from"] + (state["goal"] - state["from"]) * k
        if drag["at"] is None and abs(w_ - state["width"]) > 0.4:       # never change size under a dragging hand: the island would slide
            state["width"] = w_
            island.set_size_request(int(round(w_)), -1)
            win.resize(1, 1)
            if free or state["pos"] is not None:
                place()
        busy |= k < 1.0
        if words["next"] is not None:
            words["alpha"] -= dt / 0.06
            if words["alpha"] <= 0:
                words["now"], words["next"], words["alpha"] = words["next"], None, 0.0
                words["w"] = words.get("goal", words.get("w", 1))
            busy = True
            say.queue_draw()
        elif words["alpha"] < 1.0:
            words["alpha"] = min(1.0, words["alpha"] + dt / 0.10)
            busy = True
            say.queue_draw()
        if state.get("frame", 0.0) != (want := frame_level(state["state"], state["busy"]) if not state["confirm"] else 0.0):      # the line around the screen
            step_ = 1.0 if still() else dt / 0.2
            was, state["frame"] = state.get("frame", 0.0), min(want, state.get("frame", 0.0) + step_) if want else max(0.0, state["frame"] - step_)
            if was and state["frame"] and board["win"] is not None:         # only the edges: the sheet is as big as the screen
                bw = board["win"]
                W_, H_ = bw.get_allocated_width(), bw.get_allocated_height()
                for r_ in ((0, 0, W_, EDGE + 1), (0, H_ - EDGE - 1, W_, EDGE + 1), (0, 0, EDGE + 1, H_), (W_ - EDGE - 1, 0, EDGE + 1, H_)):
                    bw.queue_draw_area(*r_)
            else:
                show_marks(board["marks"], moved=True)
            busy = True
        if not busy:
            anim["id"] = 0
            return False
        return True

    def go():
        if not anim["id"]:
            anim["last"] = time.time()
            anim["id"] = win.add_tick_callback(frame)

    def reshape():
        g = measure()
        if g != state["goal"]:
            state["goal"], state["from"], state["since"] = g, state["width"], time.time()
        say.queue_draw()
        go()
        wake()

    beats = {"on": False}

    def beat():
        """What goes on for longer: the moving eye, the clock, the ring around a target. 25 times a second at most, and nothing at rest."""
        now = time.time()
        going = moves() or blink(now - state["t0"]) < 1.0
        light.queue_draw()
        if state["timer"]:
            show_clock()
        aim_ = board.get("aim")
        if aim_ is not None:
            going = True
            if board["win"] is not None and (now - aim_["t"] < 0.4 or not aim_["hold"] and now - aim_["t"] > AIM_LIFE - 0.4):
                aim_area()
            if not aim_["hold"] and now - aim_["t"] > AIM_LIFE:
                board["aim"] = None
                show_marks(board["marks"], moved=True)
        beats["on"] = going
        if state["timer"] and not going and not beats.get("clock"):       # only a clock runs (perhaps for an hour): once a second is enough
            beats["clock"] = True
            GLib.timeout_add(int(1000 * ((state["timer"]["until"] - now) % 1.0)) + 5, lambda: beats.update(clock=False) or wake() or False)
        return going

    def show_clock():
        left = max(0, int(state["timer"]["until"] - time.time() + 0.999))
        txt = clock_words(left)
        if clock.get_text() != txt:
            longer = len(txt) != len(clock.get_text())
            clock.set_text(txt)
            win.queue_draw()
            if longer:
                reshape()

    def wake():
        if not beats["on"]:
            beats["on"] = True
            GLib.timeout_add(40, beat)

    def blink_next():
        wake()
        GLib.timeout_add(int(6100 - 1000 * ((time.time() - state["t0"]) % 6.1)) + 5, lambda: blink_next() and False)

    # ---------- at rest it is only the eye ----------
    def rest_later(after):
        """Back to the eye alone, unless something new has come meanwhile."""
        state["seq"] = seq = state.get("seq", 0) + 1

        def later():
            if state["seq"] == seq and not state["confirm"] and not state["shown"]:
                state["rest"] = True
                if state["state"] in ("done", "blocked"):
                    state["state"] = "idle"
                    tell("Ready", at_once=True)
                    GLib.timeout_add(48000, lambda: state["seq"] == seq and not state["shown"] and offer(False) and False)
                reshape()
            elif state["seq"] == seq and state["shown"]:
                rest_later(1.0)
            return False
        GLib.timeout_add(int(after * 1000), later)

    def offer(on):
        """The buttons "3 changes" and "Undo": there for a minute after a task, later only while the pointer is on the island."""
        on = on and bool(state.get("can_undo")) and not state["busy"]
        undo_b.set_visible(on)
        changes_b.set_visible(on)
        reshape()

    def inform():
        """The small line of the opened island: what OpenView sees and where it goes; otherwise how to begin."""
        info.set_text(state["sees"] or ("Microphone off. You can type." if state["mic"] is False else "Say “OpenView, …” or type." if state["mic"] else "Type what you need."))

    def hover(on):
        """Pointing at the island opens it: its words, and a row with the controls. Leaving closes it again after a short moment."""
        state["hover"] = on
        state["hover_t"] = time.time()

        def soon():
            if state["hover"] == on and time.time() - state["hover_t"] >= (0.13 if on else 0.55) and drag["at"] is None:
                reveal(on)
            return False
        GLib.timeout_add(150 if on else 600, soon)

    def reveal(on):
        if drag["at"] is not None:
            return
        on = on or (menu["w"] is not None and menu["w"].get_visible())
        if on == state["shown"]:
            return
        state["shown"] = on
        inform()
        if on:
            state["rest"] = False
            if not (words["next"] or words["now"]):
                tell("Ready", at_once=True)
        elif state["state"] == "idle" or state["compact"]:
            state["rest"] = True
        tools.set_visible(on and not state["confirm"])
        if on or state["rest"] and state["state"] == "idle":
            offer(on)
        reshape()
        win.resize(1, 1)

    win.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
    win.connect("enter-notify-event", lambda w, e: hover(True))
    win.connect("leave-notify-event", lambda w, e: e.detail == Gdk.NotifyType.INFERIOR or hover(False))

    def report(*_):
        """Where the buttons are on the screen, for tests that press them like a hand would."""
        def box(w):
            if not w.is_drawable():
                return None
            r = w.translate_coordinates(win, 0, 0)   # (x, y), or None; older bindings put a flag first
            if not r:
                return None
            x, y = r[-2:]
            al = w.get_allocation()
            return [x, y, al.width, al.height]
        sw, sh = win.get_size()
        out({"layout": {"size": [sw, sh], "stop": box(stop), "close": box(close), "yes": box(yes), "no": box(no), "yes_text": yes.get_label(), "no_text": no.get_label(),
                        "clock": box(clock), "clock_text": clock.get_text(), "gear": box(gear), "mic": box(mic_b), "mic_on": state["mic"], "eye": box(light), "info": info.get_text(),
                        "text": "" if state["rest"] else words["next"] or words["now"], "question": question.get_text(), "reason": reason.get_text(), "state": sign_state(),
                        "type": box(kbd), "bar": box(bar), "undo": box(undo_b), "changes": box(changes_b), "changes_text": changes_b.get_label(), "preview": box(shot_box),
                        "preview_big": bool(state.get("preview_big")),
                        "menu_open": bool(menu["w"] is not None and menu["w"].get_visible()), "theme": state["theme"], "still": still()}})

    island.connect("size-allocate", lambda *_: GLib.idle_add(lambda: report() and False))

    def shape(*_):
        """Only the island itself catches clicks: the room around it for the shadow lets them through to the app below."""
        gw = win.get_window()
        if gw is None:
            return False
        al = island.get_allocation()
        gw.input_shape_combine_region(cairo.Region(cairo.RectangleInt(al.x, al.y, al.width, al.height)), 0, 0)
        return False

    island.connect("size-allocate", lambda *_: GLib.idle_add(shape))

    # ---------- its look ----------
    def dress(choice=None):
        """Light or dark, as chosen or as the desktop has it; with more contrast when the desktop asks for it."""
        state["choice"] = choice or state["choice"]
        state["theme"] = state["choice"] if state["choice"] in LOOK else "light" if desk["color-scheme"] == 2 else "dark"
        look["c"] = colours(state["theme"], bool(desk["contrast"]))
        prov.load_from_data(css(look["c"], Z))
        win.queue_draw()
        report()

    def save_theme(t):
        try:
            from .app import load, save
            s_ = load()
            s_["island_theme"] = t
            save(s_)
        except Exception:   # noqa: BLE001
            pass
        dress(t)

    seen_mtime = {"t": None}

    def watch_settings():
        """The settings window may change the look while the island runs."""
        try:
            from .app import SETTINGS
            m = SETTINGS.stat().st_mtime
        except (OSError, ImportError):
            return True
        if m != seen_mtime["t"]:
            if seen_mtime["t"] is not None and theme_now() != state["choice"]:
                dress(theme_now())
            seen_mtime["t"] = m
        return True

    GLib.timeout_add(2000, watch_settings)

    def ask_desktop():
        """The desktop's own wishes, and every later change of them (the settings portal, the same on KDE and GNOME)."""
        name = "org.freedesktop.appearance"

        def heard(_p, _s, sig, args):
            if sig == "SettingChanged" and args[0] == name and args[1] in desk:
                desk[args[1]] = int(args[2])
                dress()

        def got(p_, res):
            try:
                desk.update({k_: int(v) for k_, v in p_.call_finish(res).unpack()[0].get(name, {}).items() if k_ in desk})
            except (GLib.Error, TypeError, ValueError):
                return
            dress()

        def ready(_o, res):
            try:
                state["portal"] = p_ = Gio.DBusProxy.new_for_bus_finish(res)
            except GLib.Error:
                return
            p_.connect("g-signal", heard)
            p_.call("ReadAll", GLib.Variant("(as)", ([name],)), Gio.DBusCallFlags.NONE, 3000, None, got)
        Gio.DBusProxy.new_for_bus(Gio.BusType.SESSION, Gio.DBusProxyFlags.DO_NOT_LOAD_PROPERTIES, None, "org.freedesktop.portal.Desktop",
                                  "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Settings", None, ready)

    # ---------- the menu: gear button or right click on the island ----------
    menu = {"w": None}

    def launch(sub):
        try:
            from .app import launch as app_launch
            app_launch(sub)
        except Exception:   # noqa: BLE001
            pass

    def open_log():
        try:
            from .app import LOG
            Gio.AppInfo.launch_default_for_uri(LOG.as_uri(), None)
        except Exception:   # noqa: BLE001
            pass

    def pick(key):
        out({"menu_pick": key})
        {"type": lambda: open_bar(True), "mic": switch_mic, "undo": undo_b.clicked, "changes": lambda: out({"changes": True}),
         "settings": lambda: launch("settings"), "phone": lambda: launch("phone"), "log": open_log, "top": lambda: move_to(None), "corner": next_place,
         "light": lambda: save_theme("light"), "dark": lambda: save_theme("dark"), "quit": close_now}[key]()

    def build_menu():
        m = Gtk.Menu()
        for key, text in (("type", "Type a task…"), *((("mic", "Turn the microphone off" if state["mic"] else "Turn the microphone on"),) if state["mic"] is not None else ()),
                          ("changes", "What changed…"), *((("undo", "Undo last task"),) if state.get("can_undo") and not state["busy"] else ()), (None, None),
                          ("settings", "Settings…"), ("phone", "Phone…"), ("log", "Open the log"), (None, None),
                          ("top", "Back to the top middle"), ("corner", "Next corner   (Meta+Shift+M)"),
                          ("light" if state["theme"] == "dark" else "dark", "Light look" if state["theme"] == "dark" else "Dark look"),
                          (None, None), ("quit", "Quit OpenView")):
            if key is None:
                m.append(Gtk.SeparatorMenuItem())
                continue
            it = Gtk.MenuItem(label=text)
            it.connect("activate", lambda _w, k=key: pick(k))
            m.append(it)
        m.show_all()
        m.connect("deactivate", lambda *_: GLib.timeout_add(50, lambda: report() and False))
        m.connect("deactivate", lambda *_: GLib.timeout_add(400, lambda: reveal(state.get("hover", False)) and False))
        menu["w"] = m
        return m

    def show_menu(event=None):
        reveal(True)
        m = build_menu()
        if event is not None:
            m.popup_at_pointer(event)
        else:
            m.popup_at_widget(gear, Gdk.Gravity.SOUTH_EAST, Gdk.Gravity.NORTH_EAST, None)
        out({"menu_shown": True})
        GLib.timeout_add(80, lambda: report() and False)

    # ---------- dragging the island by its body (not its buttons); a double click puts it back at the top middle ----------
    drag = {"at": None, "moved": False}

    def presets():
        g = screen()
        w, h = size()
        return [None, {"cx": g.width - w // 2, "top": 0}, {"cx": g.width - w // 2, "top": g.height - h},
                {"cx": g.width // 2, "top": g.height - h}, {"cx": w // 2, "top": g.height - h}, {"cx": w // 2, "top": 0}]

    def move_to(pos, tell_=True):
        state["pos"] = clamp(pos) if pos is not None else None
        state["edge"], state["away"] = "top", False
        place()
        save_pos(state["pos"])
        if tell_:
            out({"island": state["pos"]})

    def next_place():
        """The move key: the island goes round the screen's corners and edges."""
        ps = presets()
        cur = state["pos"]
        i = 0
        if cur is not None:
            near = [abs(p["cx"] - cur["cx"]) + abs(p["top"] - cur["top"]) if p else 1e9 for p in ps]
            i = near.index(min(near)) if min(near) < 40 else 0
        move_to(ps[(i + 1) % len(ps)])

    def press(w, e):
        if e.button == 3:
            show_menu(e)
            return True
        if e.button != 1:
            return False
        if e.type == Gdk.EventType._2BUTTON_PRESS:
            drag["at"] = None
            move_to(None)
            return True
        drag["at"], drag["moved"] = (e.x - win.get_allocated_width() / 2, e.y), False
        return True

    def motion(w, e):
        if drag["at"] is None:
            return False
        # measured from the island's middle: it grows and shrinks evenly around it, so a size change under a
        # still hand (it opens up when pointed at) does not count as moving
        dx, dy = e.x - win.get_allocated_width() / 2 - drag["at"][0], e.y - drag["at"][1]
        if not drag["moved"] and abs(dx) + abs(dy) < 5:
            return True
        if not drag["moved"]:
            drag["moved"] = True
            if state["pos"] is None or state["away"]:
                g = screen()
                w_, h_ = size()
                state["pos"] = {"cx": g.width // 2, "top": 0 if state["edge"] == "top" else g.height - h_}
                state["away"] = False
        # the surface moves under the pointer: the press point stays where it was inside the island
        state["pos"]["cx"] += int(dx)
        state["pos"]["top"] += int(dy)
        clamp(state["pos"])
        place()
        return True

    def release(w, e):
        if drag["at"] is not None and drag["moved"]:
            save_pos(state["pos"])
            out({"island": state["pos"]})
        drag["at"] = None
        reshape()
        return False

    win.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.BUTTON_MOTION_MASK)
    win.connect("button-press-event", press)
    win.connect("motion-notify-event", motion)
    win.connect("button-release-event", release)

    # ---------- a question ----------
    def ask(c):
        open_bar(False)                  # typed words never answer a question; the buttons and keys do
        state["confirm"] = {"id": c["id"], "until": time.time() + c.get("seconds", 15), "spoken": "say “yes”" in c["text"]}
        state["state"], state["rest"], state["compact"] = "waiting", False, False
        head, rest_ = question_parts(c["text"])     # the question says what goes out: all of it must be readable
        question.set_text(head)
        reason.set_text(rest_)
        yes.set_label(c.get("yes") or "Do it")
        no.set_label(c.get("no") or "Don't")
        for w in (question, btns):
            w.show()
        reason.set_visible(bool(rest_))
        tools.hide()
        tick()
        win.queue_draw()
        GLib.timeout_add(250, tick)

    def asked():
        """The question is over."""
        state["confirm"] = None
        for w in (question, reason, btns):
            w.hide()
        tools.set_visible(state["shown"])
        if state["state"] == "waiting":
            state["state"] = "thinking" if state["busy"] else "idle"
        if board.get("aim") and board["aim"]["hold"]:
            board["aim"] = None
            show_marks(board["marks"], moved=True)
        win.queue_draw()
        reshape()

    def answer(ok, why):
        c = state["confirm"]
        if c:
            asked()
            out({"confirm": {"id": c["id"], "ok": ok, "why": why}})

    def tick():
        c = state["confirm"]
        if not c:
            return False
        left = c["until"] - time.time()
        if left <= 0:
            answer(False, "timeout")  # no answer means no
            return False
        t, k = left_text(int(left) + 1), state["keys"]
        first = f"{t if ':' in t else t + ' s'} left." + (" You can also say yes or no." if c["spoken"] else "")
        hint.set_text(f"{first}\n{k['yes']}: yes, {k['no']}: no" if k.get("yes") and k.get("no") else first)
        return True

    # ---------- typing ----------
    grab = {"seat": None}

    def keyboard(on):
        """The island takes the keyboard only while its text bar is open; otherwise typing goes to the app below."""
        if layer is not None:
            mode = getattr(layer.KeyboardMode, "ON_DEMAND", None)
            if mode is not None:
                layer.set_keyboard_mode(win, mode if on else layer.KeyboardMode.NONE)
            elif hasattr(layer, "set_keyboard_interactivity"):     # gtk-layer-shell before 0.6
                layer.set_keyboard_interactivity(win, on)
            return
        win.set_accept_focus(on)
        if on:
            win.present()
            if free and win.get_window() is not None:          # an X11 popup window gets keys only through a grab
                seat = Gdk.Display.get_default().get_default_seat()
                if seat.grab(win.get_window(), Gdk.SeatCapabilities.KEYBOARD, True, None, None, None, None) == Gdk.GrabStatus.SUCCESS:
                    grab["seat"] = seat
        elif grab["seat"] is not None:
            grab["seat"].ungrab()
            grab["seat"] = None

    def open_bar(on):
        if on == bar.get_visible():
            if on:
                bar.grab_focus()
            return
        if on and state["confirm"]:
            return                       # a question is open: its buttons, its keys or the voice answer it
        if on:
            bar.set_text("")
            bar.show()
            if state["state"] == "idle":     # GTK hides an entry's own hint as soon as it has the keyboard
                state["rest"] = False
                tell("Type a task, then Enter. Esc closes.")
            keyboard(True)
            bar.grab_focus()
            state["bar_t"] = time.time()
            GLib.timeout_add(1000, bar_idle)
        else:
            bar.hide()
            keyboard(False)
            if state["state"] == "idle":
                tell("Ready")
                rest_later(1.0)
        out({"typing": bool(on)})
        reshape()
        win.resize(1, 1)
        GLib.idle_add(lambda: report() and False)

    def bar_idle():
        """An open bar that nobody types into gives the keyboard back after a minute."""
        if not bar.get_visible():
            return False
        if time.time() - state.get("bar_t", 0) > 60:
            open_bar(False)
            return False
        return True

    def submit(*_):
        text = bar.get_text().strip()
        if text:
            out({"typed": text})
        open_bar(False)

    def bar_key(w, e):
        state["bar_t"] = time.time()
        if e.keyval == Gdk.KEY_Escape:
            open_bar(False)
            return True
        return False

    bar.connect("activate", submit)
    bar.connect("key-press-event", bar_key)

    def show_preview():
        p = state.get("preview")
        if not p:
            shot_box.hide()
            reshape()
            return
        try:
            import base64
            gi.require_version("GdkPixbuf", "2.0")
            from gi.repository import GdkPixbuf
            loader = GdkPixbuf.PixbufLoader.new_with_type("jpeg")
            loader.write(base64.b64decode(p["jpeg"]))
            loader.close()
            pb = loader.get_pixbuf()
            wide = round(WIDE * Z) - 2 * pad if state.get("preview_big") else p.get("w", 240)
            shot.set_from_pixbuf(pb.scale_simple(wide, max(1, round(pb.get_height() * wide / pb.get_width())), GdkPixbuf.InterpType.BILINEAR))
        except Exception:   # noqa: BLE001  a picture that does not decode is skipped
            return
        if not shot_box.get_visible():
            shot_box.show()
            reshape()
            GLib.idle_add(lambda: report() and False)

    def toggle_preview(*_):
        state["preview_big"] = not state.get("preview_big")
        show_preview()
        reshape()
        win.resize(1, 1)
        GLib.timeout_add(120, lambda: report() and False)
        return True

    shot_box.connect("button-press-event", toggle_preview)

    # ---------- drawings over the whole screen; every click goes through them ----------
    board = {"win": None, "marks": [], "t0": 0.0}
    AIM_LIFE, EDGE = 2.2, 4         # seconds the ring stays after a step; pixels of the line around the screen

    def draw_board(w, cr):
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        al = w.get_allocation()
        if state.get("frame", 0) > 0:
            paint_frame(cr, al.width, al.height, state["frame"])
        if board.get("aim"):
            paint_aim(cr, al.width, al.height)
        if not board["marks"]:
            return False
        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(14)
        high = cr.font_extents()[2] + 3
        top = state["edge"] == "top"
        shapes = draw.layout(board["marks"], al.width, al.height, lambda t: (cr.text_extents(t)[4], high),
                             avoid=[((al.width - WIDE) // 2, 0 if top else al.height - 220, WIDE, 220)])
        draw.paint(cr, shapes, min(1.0, (time.time() - board["t0"]) / 0.35))
        return False

    def paint_frame(cr, W_, H_, level):
        """The still line around the screen, dark and light side by side, so that it is seen on every background."""
        for inset, wide, colour in ((EDGE - 0.5, 1, (0, 0, 0)), ((EDGE - 1) / 2, EDGE - 1, rgb(LOOK["dark"]["act"]))):
            cr.rectangle(inset, inset, W_ - 2 * inset, H_ - 2 * inset)
            cr.set_source_rgba(*colour, (0.35 if wide == 1 else 0.9) * level)
            cr.set_line_width(wide)
            cr.stroke()

    def aim_rect(W_, H_):
        """Where the label goes: right of the thing, or left of it near the right edge; never over the thing itself."""
        a_ = board["aim"]
        x, y, w_, h_ = a_["box"]
        lw, lh = a_.get("size", (160, 30))
        gx = x + w_ + 12 if x + w_ + 12 + lw < W_ - 8 else x - 12 - lw
        gy = y + h_ / 2 - lh / 2
        return max(8, min(W_ - lw - 8, gx)), max(8, min(H_ - lh - 8, gy)), lw, lh

    def aim_area():
        bw = board["win"]
        W_, H_ = bw.get_allocated_width(), bw.get_allocated_height()
        x_, y_, w2, h2 = board["aim"]["box"]
        lx, ly, lw, lh = aim_rect(W_, H_)
        x0_, y0_ = int(min(x_, lx) - 24), int(min(y_, ly) - 24)
        bw.queue_draw_area(x0_, y0_, int(max(x_ + w2, lx + lw) + 24 - x0_), int(max(y_ + h2, ly + lh) + 24 - y0_))

    def paint_aim(cr, W_, H_):
        """A ring around the thing OpenView acts on, or asks about, and beside it what it does there: "Click Save"."""
        a_ = board["aim"]
        age = time.time() - a_["t"]
        if age > AIM_LIFE and not a_["hold"]:
            return
        k_in = 1.0 if still() else min(1.0, age / 0.16)
        k_in = 1 - (1 - k_in) ** 3
        al_ = k_in * (1.0 if a_["hold"] or still() else min(1.0, max(0.0, (AIM_LIFE - age) / 0.3)))
        colour, c = rgb(LOOK["dark"]["ask" if a_["hold"] else "act"]), look["c"]
        x, y, w_, h_ = a_["box"]
        pad_ = 5 + 7 * (1 - k_in)                        # the ring settles onto the thing
        for wide, col in ((5.5, (0.05, 0.06, 0.08)), (2.5, colour)):      # dark on both sides of the bright line: seen on every background
            rounded(cr, x - pad_, y - pad_, w_ + 2 * pad_, h_ + 2 * pad_, min(10, (h_ + 2 * pad_) / 2))
            cr.set_source_rgba(*col, (0.75 if wide > 3 else 1.0) * al_)
            cr.set_line_width(wide)
            cr.stroke()
        lay_ = lay(a_["label"], win, 13, 600, 1)
        tw, th = lay_.get_pixel_size()
        a_["size"] = (tw + 24, th + 12)
        lx, ly, lw, lh = aim_rect(W_, H_)
        rounded(cr, lx, ly, lw, lh, 8)
        cr.set_source_rgba(*rgb(c["body"]), al_)
        cr.fill_preserve()
        cr.set_source_rgba(*rgb(c["line"]), al_)
        cr.set_line_width(1)
        cr.stroke()
        cr.move_to(lx + 12, ly + (lh - th) / 2)
        cr.set_source_rgba(*rgb(c["text"]), al_)
        PangoCairo.show_layout(cr, lay_)

    def board_window():
        rw = Gtk.Window(title="OpenView board") if layer is not None else Gtk.Window(type=Gtk.WindowType.POPUP, title="OpenView board")
        rw.set_visual(win.get_screen().get_rgba_visual())
        rw.set_app_paintable(True)
        rw.set_accept_focus(False)
        if layer is not None:
            layer.init_for_window(rw)
            layer.set_namespace(rw, "org.tandem.Ring")
            layer.set_layer(rw, layer.Layer.OVERLAY)
            layer.set_keyboard_mode(rw, layer.KeyboardMode.NONE)
            layer.set_exclusive_zone(rw, -1)
            if board.get("monitor") is not None:
                layer.set_monitor(rw, board["monitor"])
            for e in (layer.Edge.TOP, layer.Edge.BOTTOM, layer.Edge.LEFT, layer.Edge.RIGHT):
                layer.set_anchor(rw, e, True)
        else:   # X11, also through XWayland on desktops without layer-shell
            scr = win.get_screen()
            rw.set_default_size(scr.get_width(), scr.get_height())
            rw.move(0, 0)
        rw.connect("draw", draw_board)
        # Clicks must pass through it, every time it comes up: a hidden window loses this on Wayland,
        # and a full-screen window without it would take every click on the desktop.
        rw.connect("map", lambda w: w.get_window().input_shape_combine_region(cairo.Region(), 0, 0))
        rw.show_all()
        return rw

    def on_sheet(things: list[dict]) -> list[dict]:
        """The sheet covers one monitor. With several, it goes to the one with the first of these things; their places, given
        on the whole screen, are told as places on it."""
        d = Gdk.Display.get_default()
        if layer is None or d.get_n_monitors() < 2:
            return things
        x, y, w_, h_ = next(([*(t.get("box") or [*t["at"], 0, 0])] for t in things if t.get("box") or t.get("at")), (0, 0, 0, 0))
        m = d.get_monitor_at_point(int(x + w_ / 2), int(y + h_ / 2)) if w_ or x or y else board.get("monitor")
        if m is not None and m is not board.get("monitor"):
            board["monitor"], board["marks"], board["aim"] = m, [], None      # what was drawn belongs to the other monitor
            if board["win"] is not None:
                layer.set_monitor(board["win"], m)
        if m is None:
            return things
        g = m.get_geometry()
        return [{**t, **{k: [t[k][0] - g.x, t[k][1] - g.y, *t[k][2:]] for k in ("box", "to", "at") if t.get(k)}} for t in things]

    def show_marks(marks, moved=False):
        """moved: the same marks at a new place, so they are not drawn stroke by stroke again."""
        board["marks"] = marks or []
        more = state.get("frame", 0.0) > 0 or bool(board.get("aim"))
        if board["win"] is None:
            if not marks and not more:
                return
            if win.get_screen().get_rgba_visual() is None:
                return
            board["win"] = board_window()
        board["win"].set_visible(bool(marks) or more)
        if marks and not moved:
            board["t0"] = time.time() - (1 if still() else 0)
            GLib.timeout_add(16, lambda: (board["win"].queue_draw(), time.time() - board["t0"] < 0.5)[1])
        board["win"].queue_draw()

    def show_ring(box):
        show_marks(on_sheet([{"shape": "box", "box": box}]) if box else [])

    # ---------- messages ----------
    def turn(d):
        """A new state and its words."""
        st_, text = d["state"], d.get("text") or ""
        was, state["state"] = state["state"], "waiting" if state["confirm"] else st_
        state["seq"] = state.get("seq", 0) + 1
        # the user has the mouse or keyboard: a short word, then only the eye and Stop, out of their way
        state["compact"] = st_ == "paused" and HOLDING in text
        if state["compact"]:
            text = "You have the mouse. I go on when you let go."
        elif st_ == "acting":
            text = human(text)
        if text:
            tell(text)
        elif st_ == "listening":
            tell("Listening")
        elif st_ == "idle" or st_ != was and not (words["next"] or words["now"]):
            tell(LABEL.get(st_, st_))
        elif st_ == "thinking":              # the words of the step stay until there is something new; after a while it says what it waits for
            seq = state["seq"]
            GLib.timeout_add(2500, lambda: state["seq"] == seq and tell("Thinking") and False)
        state["rest"] = st_ == "idle" and not text and not state["shown"]
        if st_ == "idle" and text or st_ in ("done", "blocked") and not state["busy"]:
            rest_later(max(REST if st_ == "idle" else STAYS, len(text) / 14))        # long enough to read it
        elif state["compact"]:
            rest_later(2.5)
        win.resize(1, 1)

    def handle(d):
        if "target" in d:
            show_ring(d["target"])
        if "aim" in d:
            a_ = on_sheet([d["aim"]])[0] if d["aim"] else None
            board["aim"] = {"box": a_["box"], "label": a_["label"].replace(" · ", " "), "t": time.time(), "hold": bool(a_.get("hold"))} if a_ else None
            show_marks(board["marks"], moved=True)
        if "marks" in d:
            show_marks(on_sheet(d["marks"] or []), d.get("moved", False))
        if "quit" in d:
            Gtk.main_quit()
            return False
        if d.get("show"):        # the app was started again while it ran: bring the island back
            win.show()
            turn({"state": state["state"], "text": words["now"] or "Ready"})
        if "theme" in d:
            dress(d["theme"])
        for k in ("contrast", "reduced-motion", "color-scheme"):        # tests: as if the desktop had said so
            if k in d:
                desk[k] = d[k]
                dress()
        if d.get("menu") == "open":          # tests: the gear's menu
            show_menu()
        elif d.get("menu") == "close" and menu["w"] is not None:
            menu["w"].popdown()
        if d.get("pick"):
            pick(d["pick"])
        if "hover" in d:                    # tests: the pointer on the island
            hover(bool(d["hover"]))
        if "busy" in d:
            state["busy"] = bool(d["busy"])
            stop.set_visible(state["busy"])
            if not state["busy"] and state["away"]:      # not sooner: it could come back under a click of the agent
                state["edge"], state["away"] = "top", False
                place()
        if "state" in d:
            turn(d)
        if "can_undo" in d:
            state["can_undo"] = bool(d["can_undo"])
            n = int(d.get("changes") or 0)
            changes_b.set_label(f"{n:,} change{'s' * (n != 1)}" if n else "Changes")
            offer(True)
        if "preview" in d:
            state["preview"] = d["preview"]
            show_preview()
        if d.get("preview_big") is not None:          # tests: bigger or smaller
            if bool(d["preview_big"]) != bool(state.get("preview_big")):
                toggle_preview()
        if d.get("type") is not None:      # tests and the menu: open or close the text bar
            open_bar(bool(d["type"]))
        if "level" in d:              # the voice shows in the eye; no separate meter
            state["levels"] = state["levels"][1:] + [min(1.0, max(0.0, float(d["level"])))]
            light.queue_draw()
        if "mic" in d:
            state["mic"] = d["mic"]
            mic_shown()
        if "sees" in d:
            state["sees"] = d["sees"] or ""
            inform()
        if d.get("heard"):            # the user's only check that they were understood: the main words, in full contrast
            state["rest"] = False
            tell("“" + d["heard"] + "”", at_once=True)
            if state["state"] == "idle":
                rest_later(REST)
        if d.get("say"):
            state["rest"] = False
            tell(d["say"])
            if state["state"] in ("idle", "done", "blocked"):     # also after a task: its own time may be over in a moment, and would take a reminder with it
                rest_later(max(REST if state["state"] == "idle" else STAYS, len(d["say"]) / 14))
        if "timer" in d:
            state["timer"] = d["timer"]
            clock.set_visible(bool(d["timer"]))
            if d["timer"]:
                show_clock()
            else:
                clock.set_text("")
            win.queue_draw()
            reshape()
        if "keys" in d:
            state["keys"] = d["keys"] or {}
        if "key" in d:
            if d["key"] in ("yes", "no") and state["confirm"]:
                answer(d["key"] == "yes", "key")
            elif d["key"] == "move":
                next_place()
        if "recording" in d:
            rec.set_visible(bool(d["recording"]))
        if "edge" in d:
            state["edge"], state["away"] = "bottom" if d["edge"] == "bottom" else "top", True
            place()
        if "confirm" in d:
            ask(d["confirm"])
        if "confirm_done" in d and state["confirm"] and state["confirm"]["id"] == d["confirm_done"]:
            asked()
        reshape()
        return False

    def reader():
        for ln in sys.stdin:
            try:
                d = json.loads(ln)
            except json.JSONDecodeError:
                continue
            GLib.idle_add(handle, d)
        GLib.idle_add(Gtk.main_quit)

    state["shown"] = False
    dress()
    ask_desktop()
    win.show_all()
    row.show()
    blink_next()
    reshape()
    threading.Thread(target=reader, daemon=True).start()
    out({"ready": True, "layer": layer is not None})
    Gtk.main()


class Overlay:
    """Parent side."""

    def __init__(self, on_stop=None, env: dict | None = None):
        """env: the session the island appears in (background.py works in another desktop, and its island stays on the real screen)."""
        self.on_stop = on_stop or (lambda: None)
        self.on_typed = lambda text: None      # the island's text bar
        self.on_typing = lambda on: None
        self.on_undo = lambda: None            # its Undo button
        self.on_changes = lambda: None         # its button that shows what the last task changed
        self.on_mic = lambda on: None          # its microphone switch
        self._on_close = lambda: None
        self.close_asked = False       # X pressed; kept, because it can come before anyone listens (while starting)
        self.lock = threading.Lock()   # several threads write to the panel
        env = {k: v for k, v in (env if env is not None else os.environ).items() if k != "GTK_MODULES"}
        env.update(PYTHONUTF8="1", NO_AT_BRIDGE="1")  # keep our own buttons out of the accessibility tree the agent reads
        self.p = subprocess.Popen([sys.executable, *(("overlay",) if getattr(sys, "frozen", False) else ("-m", "tandem.overlay"))], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, encoding="utf-8", cwd=Path(__file__).resolve().parent.parent, env=env,
                                  creationflags=0x08000000 if sys.platform == "win32" else 0)   # no console window
        self.n = 0
        self.answers: dict[int, dict] = {}
        self.ready = threading.Event()
        self.layer = None
        self.layout: dict = {}         # where the panel's buttons are, inside the panel
        self.island = None             # the place the user moved the island to, once they do
        self.watchers: list = []       # called with every message sent to the panel (the screen recorder's captions)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for ln in self.p.stdout:
            try:
                d = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if d.get("ready"):
                self.layer = d.get("layer")
                self.ready.set()
            if d.get("stop"):
                self.on_stop()
            if isinstance(d.get("typed"), str):
                self.on_typed(d["typed"])
            if "typing" in d:
                self.on_typing(bool(d["typing"]))
            if d.get("undo"):
                self.on_undo()
            if d.get("changes"):
                self.on_changes()
            if isinstance(d.get("mic"), bool):
                self.on_mic(d["mic"])
            if d.get("close"):
                self.press_close()
            if "layout" in d:
                self.layout = d["layout"]
            if "island" in d:
                self.island = d["island"]       # where the user dragged it (None: the top middle)
            if "confirm" in d:
                self.answers.setdefault(d["confirm"]["id"], d["confirm"])      # the first answer counts, also against the phone's

    def press_close(self):
        """X on the island, or `openview quit` on Windows."""
        self.close_asked = True
        self._on_close()

    @property
    def on_close(self):
        return self._on_close

    @on_close.setter
    def on_close(self, f):
        self._on_close = f
        if self.close_asked:           # X was pressed before this was set: act on it now
            f()

    def send(self, **d):
        for w in self.watchers:
            try:
                w(d)
            except Exception:   # noqa: BLE001  a caption never stops the agent
                pass
        try:
            with self.lock:
                self.p.stdin.write(json.dumps(d) + "\n")
                self.p.stdin.flush()
        except (OSError, ValueError):   # the panel is closed (Windows says "invalid argument" for that)
            pass

    def confirm(self, text: str, seconds: int = 15, also=None, stop=None, **buttons) -> bool:
        """Ask and wait. `also()` may return True/False from another channel (voice). buttons: yes="Send it", no="Don't send".
        No answer in time = None: nothing is done, but it is not told as a no."""
        self.n += 1
        cid = self.n
        self.send(confirm={"id": cid, "text": text, "seconds": seconds, **buttons})
        t0 = time.time()
        while time.time() - t0 < seconds + 2:
            if cid in self.answers:
                a = self.answers[cid]
                if a.get("elsewhere"):
                    self.send(confirm_done=cid)
                return None if a.get("why") == "timeout" and not a.get("ok") else bool(a["ok"])
            if stop is not None and stop.is_set():
                break
            a = also() if also is not None else None
            if a is not None:
                self.send(confirm_done=cid)
                return a
            time.sleep(0.05)
        self.send(confirm_done=cid)
        return False if stop is not None and stop.is_set() else None

    def answered_elsewhere(self, cid: int, ok: bool) -> bool:
        """The phone has answered the question the island shows. False: somebody was faster."""
        return self.answers.setdefault(cid, mine := {"ok": ok, "elsewhere": True}) is mine

    def close(self):
        self.send(quit=True)
        try:
            self.p.wait(2)
        except subprocess.TimeoutExpired:
            self.p.terminate()


if __name__ == "__main__":
    main()
