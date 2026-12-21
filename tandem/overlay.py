"""Overlay: an island at the top middle of the screen (its own process) showing what OpenView hears, thinks
and does, with Stop and the confirmation buttons. It is narrow at rest and grows smoothly with what it says.

It is a layer-shell surface without keyboard focus, so it never steals typing from the app
the agent (or the user) is working in. On X11 it is a window of its own kind that the window manager leaves alone; elsewhere a plain window.

Parent -> overlay (JSON lines on stdin):
  {"state": "listening|thinking|acting|waiting|paused|blocked|idle", "text": "..."}
  {"heard": "..."}  {"say": "..."}  {"confirm": {"id": 1, "text": "...", "seconds": 15}}
  {"timer": {"until": <epoch s>, "total": <s>} | null}  {"key": "yes|no|move"}  {"keys": {"yes": "Meta+Shift+Enter", "no": "...", "move": "..."}}
  {"busy": true|false}  {"level": 0.0-1.0}  {"confirm_done": 1}  {"target": [x, y, w, h] | null}  {"marks": [see draw.py] | null, "moved": false}  {"edge": "top|bottom"}  {"recording": true|false}  {"quit": true}
  {"can_undo": true|false}  {"type": true|false} (open or close the text bar)
  {"preview": {"jpeg": base64, "w": 240, "h": 150} | null} (the background desktop, background.py)  {"preview_big": true|false}
Overlay -> parent (JSON lines on stdout):
  {"ready": true, "layer": true}  {"island": {"cx": 960, "top": 0} | null}  {"layout": {"size": [w, h], "stop": [x, y, w, h] | null, ...}}  {"stop": true}  {"close": true}  {"confirm": {"id": 1, "ok": true|false, "why": "button|timeout"}}
  {"typed": "a task"} (the text bar)  {"typing": true|false} (it opened or closed)  {"undo": true} (the Undo button)

The text bar lets the user type instead of talk in the same session. The island takes the keyboard only while the bar is
open, and closes the bar when a question comes: typed words never answer one (session.py).
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import draw

W, H = 430, 150          # the old corner panel (Windows still uses this size)
NARROW, WIDE = 112, 640  # the island: its width at rest and at most
HOLDING = "holding still"  # in the status while the user has the mouse or keyboard: the island makes itself small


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
CSS = b"""
window { background: rgba(0,0,0,0); }
.island { background: none; border: none; }      /* drawn by hand: one solid body, a hairline, one accent */
.island label { font-family: "Inter", "SF Pro Text", "Segoe UI Variable", "Noto Sans", "Cantarell", sans-serif; }
.state { color: #ffffff; font-weight: 600; font-size: 13px; letter-spacing: 0.1px; }
.state.over { font-size: 10px; font-weight: 700; letter-spacing: 0.9px; color: rgba(255,255,255,0.50); }
.state.over.s-listening, .state.over.s-guide { color: #64aaff; } .state.over.s-thinking { color: #c58bff; }
.state.over.s-acting, .state.over.s-done { color: #4cd964; } .state.over.s-waiting { color: #ffb340; }
.state.over.s-paused { color: #70d7ff; } .state.over.s-blocked { color: #ff6961; }
.line { color: #ffffff; font-size: 13px; font-weight: 500; }
.question { color: #ffffff; font-size: 14px; }
.heard { color: rgba(255,255,255,0.50); font-size: 12px; }
.clock { color: #ffffff; font-weight: 600; font-size: 13px; font-feature-settings: "tnum"; }
.hint { color: rgba(255,255,255,0.40); font-size: 11px; }
.rec { color: #ff453a; font-weight: 700; font-size: 11px; }
button { background-image: none; border: none; box-shadow: none; text-shadow: none; border-radius: 13px; color: white;
         padding: 2px 12px; min-height: 26px; transition: background-color 120ms ease-out, opacity 180ms ease-out; }
button label { color: white; font-weight: 600; font-size: 12px; }
button.close, button.gear { background-color: transparent; padding: 0; min-width: 26px; min-height: 26px; border-radius: 13px; }
button.close label, button.gear label { color: rgba(255,255,255,0.55); font-weight: 400; font-size: 13px; }
button.close:hover, button.gear:hover { background-color: rgba(255,255,255,0.10); }
button.close:hover label, button.gear:hover label { color: #ffffff; }
button.stop { background-color: rgba(255,69,58,0.16); padding: 2px 12px; }
button.stop label { color: #ff6961; }
button.stop:hover { background-color: #ff453a; } button.stop:hover label { color: #ffffff; }
button.yes { background-color: #0a84ff; padding: 4px 18px; } button.yes:hover { background-color: #2f96ff; }
button.undo { background-color: rgba(255,255,255,0.10); padding: 2px 12px; } button.undo:hover { background-color: rgba(255,255,255,0.18); }
entry.bar { background-color: rgba(255,255,255,0.10); background-image: none; color: #ffffff; caret-color: #ffffff; border: none;
            box-shadow: none; border-radius: 10px; padding: 3px 10px; min-height: 26px; font-size: 13px; }
entry.bar image { color: rgba(255,255,255,0.5); }
window.light entry.bar { background-color: rgba(17,19,22,0.07); color: #111316; caret-color: #111316; }
window.light button.undo { background-color: rgba(17,19,22,0.07); } window.light button.undo label { color: #111316; }
button.no { background-color: rgba(255,255,255,0.10); padding: 4px 18px; } button.no:hover { background-color: rgba(255,255,255,0.16); }
window.light .state, window.light .question, window.light .clock { color: #111316; }
window.light .line { color: #111316; }
window.light .state.over { color: rgba(17,19,22,0.45); }
window.light .state.over.s-listening, window.light .state.over.s-guide { color: #0062cc; } window.light .state.over.s-thinking { color: #8a3ad6; }
window.light .state.over.s-acting, window.light .state.over.s-done { color: #1f9d3c; } window.light .state.over.s-waiting { color: #c26a00; }
window.light .state.over.s-paused { color: #0a84b8; } window.light .state.over.s-blocked { color: #d70015; }
window.light .heard, window.light .hint { color: rgba(17,19,22,0.45); }
window.light button.close label, window.light button.gear label { color: rgba(17,19,22,0.50); }
window.light button.close:hover, window.light button.gear:hover { background-color: rgba(17,19,22,0.07); }
window.light button.close:hover label, window.light button.gear:hover label { color: #111316; }
window.light button.stop { background-color: rgba(255,59,48,0.10); } window.light button.stop label { color: #e0352b; }
window.light button.stop:hover { background-color: #ff3b30; } window.light button.stop:hover label { color: #ffffff; }
window.light button.no { background-color: rgba(17,19,22,0.07); } window.light button.no label { color: #111316; }
window.light button.yes { background-color: #007aff; }
"""
LABEL = {"listening": "Listening", "thinking": "Thinking", "acting": "Working", "waiting": "Waiting for you",
         "paused": "Paused", "blocked": "Blocked", "idle": "Ready", "guide": "Your turn", "done": "Done"}
COLOR = {"listening": (0.04, 0.52, 1.0), "thinking": (0.75, 0.35, 0.95), "acting": (0.19, 0.82, 0.35),
         "waiting": (1.0, 0.62, 0.04), "paused": (0.39, 0.82, 1.0), "blocked": (1.0, 0.27, 0.23),
         "done": (0.19, 0.82, 0.35), "guide": (0.04, 0.52, 1.0), "idle": (0.56, 0.56, 0.58)}
PULSE = {"listening", "thinking", "acting", "waiting"}
# The island's moving background: three soft colour clouds per state, how bright they are and how fast they drift.
AURORA = {
    "idle":      ([(0.30, 0.40, 0.68), (0.40, 0.30, 0.62), (0.18, 0.46, 0.55)], 0.20, 0.10),
    "listening": ([(0.30, 0.55, 1.00), (0.18, 0.80, 0.95), (0.55, 0.40, 1.00)], 0.34, 0.30),
    "guide":     ([(0.30, 0.55, 1.00), (0.18, 0.80, 0.95), (0.55, 0.40, 1.00)], 0.30, 0.22),
    "thinking":  ([(0.95, 0.62, 0.22), (0.86, 0.34, 0.66), (0.56, 0.38, 1.00)], 0.40, 0.75),
    "acting":    ([(0.20, 0.78, 0.48), (0.12, 0.66, 0.80), (0.50, 0.84, 0.34)], 0.40, 0.55),
    "waiting":   ([(1.00, 0.48, 0.27), (1.00, 0.34, 0.55), (1.00, 0.70, 0.30)], 0.44, 0.40),
    "paused":    ([(0.72, 0.42, 1.00), (0.40, 0.45, 1.00), (0.90, 0.45, 0.85)], 0.30, 0.10),
    "blocked":   ([(0.92, 0.26, 0.30), (0.86, 0.42, 0.20), (0.74, 0.20, 0.46)], 0.42, 0.25),
    "done":      ([(0.20, 0.78, 0.48), (0.14, 0.70, 0.66), (0.62, 0.90, 0.55)], 0.36, 0.22),
}
# each cloud's path: x frequency, y frequency, phase
CLOUDS = [(0.61, 0.93, 0.0), (0.83, 0.57, 2.1), (0.47, 0.71, 4.2)]


# the ring of light that runs around the island while it works (a turning, angular gradient, as on phones' assistants)
RING = {
    "listening": ([(0.25, 0.55, 1.0), (0.20, 0.85, 0.95), (0.62, 0.40, 1.0), (0.25, 0.55, 1.0)], 0.10),
    "guide":     ([(0.25, 0.55, 1.0), (0.20, 0.85, 0.95), (0.62, 0.40, 1.0), (0.25, 0.55, 1.0)], 0.08),
    "thinking":  ([(0.62, 0.36, 1.0), (0.25, 0.55, 1.0), (0.20, 0.85, 0.95), (1.0, 0.38, 0.65), (1.0, 0.62, 0.25), (0.62, 0.36, 1.0)], 0.28),
    "acting":    ([(0.20, 0.80, 0.55), (0.20, 0.85, 0.95), (0.40, 0.55, 1.0), (0.55, 0.88, 0.40), (0.20, 0.80, 0.55)], 0.18),
    "waiting":   ([(1.0, 0.48, 0.27), (1.0, 0.36, 0.60), (1.0, 0.72, 0.30), (1.0, 0.48, 0.27)], 0.12),
}
SPRING_K, SPRING_DAMP = 520.0, 0.58        # stiffness and damping ratio: a quick move with a small overshoot


def spring_step(x: float, v: float, goal: float, dt: float) -> tuple[float, float]:
    """One step of a damped spring (semi-implicit Euler): the island's size moves like a physical object."""
    c = 2 * math.sqrt(SPRING_K) * SPRING_DAMP
    v += (-SPRING_K * (x - goal) - c * v) * dt
    return x + v * dt, v


def ring_color(stops, f: float):
    """The ring's colour at a fraction f (0..1) of the way round."""
    f = f % 1.0
    n = len(stops) - 1
    i = min(n - 1, int(f * n))
    k = f * n - i
    a, b = stops[i], stops[i + 1]
    return tuple(a[j] + (b[j] - a[j]) * k for j in range(3))


def aurora_target(st: str, ask: bool, level: float):
    """Colours, brightness and speed the background moves towards. Speaking makes it brighter."""
    cols, glow, speed = AURORA.get("waiting" if ask else st, AURORA["idle"])
    if st in ("idle", "listening", "guide") and not ask:
        glow = glow + 0.30 * min(1.0, max(0.0, level))
    return cols, glow, speed


def ease(cur, want, k):
    """Move a colour/number a share k of the way to its goal (smooth state changes)."""
    if isinstance(cur, (int, float)):
        return cur + (want - cur) * k
    return tuple(c + (w - c) * k for c, w in zip(cur, want))
SHADOW = 16               # room around the island for its shadow
GLOW = 26                 # width of the light along the screen edges while OpenView works
GLOW_COLORS = [(0.30, 0.55, 1.0), (0.62, 0.40, 1.0), (1.0, 0.42, 0.62), (0.21, 0.78, 0.62)]


_ROLE = r"(?:push button|toggle button|button|link|entry|text|check box|radio button|combo box|menu item|list item|page tab|icon|cell|heading|label|table cell|tree item|spin button|password text|document web|section|panel|item)"


def human(text: str) -> str:
    """The agent's step as a person would say it: "click button 'Save'" -> "Clicking “Save”"."""
    import re
    t = (text or "").strip()
    q = lambda m: "“" + m.strip("'\"") + "”"      # noqa: E731
    m = re.match(rf"^(click|double_click|right_click)\s+{_ROLE}\s+('.*?'|\".*?\")(.*)$", t)
    if m:
        verb = {"click": "Clicking", "double_click": "Opening", "right_click": "Opening the menu of"}[m.group(1)]
        return f"{verb} {q(m.group(2))}"
    m = re.match(rf"^type\s+('.*?'|\".*?\")(?:\s+into\s+{_ROLE}\s*('.*?'|\".*?\")?)?(\s*\+ Return)?", t)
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
                 ("focus ", "Switching to "), ("select ", "Selecting "), ("replace ", "Replacing ")):
        if t.startswith(a):
            return b + t[len(a):]
    return t[:1].upper() + t[1:]


def theme_now() -> str:
    """The island's look from the saved settings: light or dark."""
    try:
        from .app import load
        return "light" if load().get("island_theme") == "light" else "dark"
    except Exception:   # noqa: BLE001  a broken settings file never stops the island
        return "dark"


def island_radius(ht: int, ask: bool) -> int:
    return 20 if ask else int(min(24, ht / 2))


def rounded(cr, x, y, w, h, r):
    import math
    r = min(r, h / 2, w / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def glow_level(state: str, busy: bool) -> float:
    """How strongly the screen edges glow: bright while OpenView acts on the computer, faint while it thinks."""
    if not busy:
        return 0.0
    return {"acting": 1.0, "thinking": 0.45, "listening": 0.3}.get(state, 0.0)


def main():
    if sys.platform == "win32":
        from .overlay_tk import main as tk_main
        return tk_main()
    import math
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk, Pango
    layer = None
    try:
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell
        layer = GtkLayerShell if GtkLayerShell.is_supported() else None
    except (ImportError, ValueError):
        pass
    state = {"confirm": None, "state": "idle", "levels": [0.0] * 7, "width": float(NARROW), "goal": NARROW,
             "edge": "top", "away": False, "rec": False, "t0": time.time(), "pos": load_pos(), "compact": False, "timer": None,
             "sky": None, "sky_t": time.time(), "phase": 0.0, "theme": theme_now()}

    def out(d):
        sys.stdout.write(json.dumps(d) + "\n")
        sys.stdout.flush()

    GLib.set_prgname("org.tandem.Overlay")
    prov = Gtk.CssProvider()
    prov.load_from_data(CSS)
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
    if state["theme"] == "light":
        win.get_style_context().add_class("light")
    try:
        from .blur import Blur
        blur = Blur()
    except Exception:   # noqa: BLE001  no blur is fine
        blur = None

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
            clamp(pos)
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

    def label(name, lines=1, xalign=0.0):
        lb = cls(Gtk.Label(xalign=xalign, wrap=lines > 1, lines=lines, ellipsize=Pango.EllipsizeMode.END), name)
        lb.set_line_wrap(lines > 1)
        if lines == 1:          # never ask for the whole text's width: the island sets its own (at most WIDE) and the text ends in "…"
            lb.set_max_width_chars(60)
        return lb

    island = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4), "island")
    island.set_size_request(NARROW, -1)
    inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=12, margin_end=8, margin_top=7, margin_bottom=7)
    island.pack_start(inner, True, True, 0)
    row = Gtk.Box(spacing=8)

    # the light: a dot that breathes while OpenView listens, thinks or works
    light = Gtk.DrawingArea()
    light.set_size_request(24, 24)

    def draw_light(w, cr):
        """One small icon that says the state: a dot when ready, voice bars while it listens, a turning arc
        while it thinks or works, a pause sign, a tick when done, a mark when something was stopped."""
        al = w.get_allocation()
        cx, cy = al.width / 2, al.height / 2
        st_ = "waiting" if state["confirm"] else state["state"]
        r, g, b = COLOR.get(st_, COLOR["idle"])
        t = time.time() - state["t0"]
        cr.set_line_cap(1)
        cr.set_line_join(1)
        if st_ in ("listening", "guide") or st_ == "idle" and max(state["levels"][-3:]) > 0.12:
            lv = state["levels"][-4:]
            cr.set_line_width(2.4)
            cr.set_source_rgb(r, g, b) if st_ != "idle" else cr.set_source_rgba(1, 1, 1, 0.7) if state["theme"] != "light" else cr.set_source_rgba(0, 0, 0, 0.55)
            for k_, v in enumerate(lv):
                h = 3 + 11 * min(1.0, v * 1.5) + (1.2 * math.sin(t * 7 + k_) if st_ == "listening" else 0)
                x_ = cx - 6 + k_ * 4
                cr.move_to(x_, cy - h / 2)
                cr.line_to(x_, cy + h / 2)
            cr.stroke()
        elif st_ in ("thinking", "acting"):
            cr.set_line_width(2.2)
            cr.set_source_rgba(r, g, b, 0.22)
            cr.arc(cx, cy, 6.5, 0, 2 * math.pi)
            cr.stroke()
            a0 = t * (5.2 if st_ == "acting" else 3.6)
            sweep = 1.6 + 0.9 * math.sin(t * 2.1)
            cr.set_source_rgb(r, g, b)
            cr.arc(cx, cy, 6.5, a0, a0 + sweep)
            cr.stroke()
        elif st_ == "done":
            cr.set_source_rgb(r, g, b)
            cr.arc(cx, cy, 8, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgb(1, 1, 1) if state["theme"] != "light" else cr.set_source_rgb(1, 1, 1)
            cr.set_line_width(1.9)
            cr.move_to(cx - 3.6, cy + 0.2)
            cr.line_to(cx - 1.0, cy + 2.8)
            cr.line_to(cx + 3.8, cy - 2.6)
            cr.stroke()
        elif st_ == "paused":
            cr.set_source_rgb(r, g, b)
            for dx in (-2.6, 2.6):
                cr.rectangle(cx + dx - 1.3, cy - 5, 2.6, 10)
            cr.fill()
        elif st_ == "blocked":
            cr.set_source_rgb(r, g, b)
            cr.arc(cx, cy, 8, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgb(1, 1, 1)
            cr.rectangle(cx - 1.1, cy - 4.6, 2.2, 5.6)
            cr.arc(cx, cy + 3.4, 1.25, 0, 2 * math.pi)
            cr.fill()
        else:                       # ready, or waiting for an answer: a dot; waiting breathes
            k = 0.5 + 0.5 * math.sin(t * 3.0) if st_ == "waiting" else 0.0
            if st_ == "waiting":
                cr.set_source_rgba(r, g, b, 0.25 * (1 - k))
                cr.arc(cx, cy, 4.5 + 4 * k, 0, 2 * math.pi)
                cr.fill()
            cr.set_source_rgb(r, g, b) if st_ != "idle" else cr.set_source_rgba(*((1, 1, 1) if state["theme"] != "light" else (0, 0, 0)), 0.45)
            cr.arc(cx, cy, 4, 0, 2 * math.pi)
            cr.fill()
        return False

    light.connect("draw", draw_light)
    st = label("state")
    st.set_text("Ready")
    line = label("line")
    gap = Gtk.Box()      # takes the free room, so the buttons stay at the right end also while a question hides the line
    clock = label("clock")              # a timed task ("for 100 seconds"): the time left
    clock.set_no_show_all(True)
    rec = label("rec")
    rec.set_text("● REC")
    rec.set_no_show_all(True)

    # the microphone: seven small bars, newest on the right
    wave = Gtk.DrawingArea(tooltip_text="Microphone")
    wave.set_size_request(30, 22)
    wave.set_no_show_all(True)

    def draw_wave(w, cr):
        al = w.get_allocation()
        n = len(state["levels"])
        bw = al.width / (n * 1.6)
        for i, v in enumerate(state["levels"]):
            h = max(3.0, min(1.0, v * 1.4) * (al.height - 6))
            x = i * bw * 1.6
            cr.set_source_rgba(*((0.20, 0.26, 0.42) if state["theme"] == "light" else (0.92, 0.94, 1.0)), 0.45 + 0.55 * min(1.0, v * 2))
            cr.set_line_cap(1)            # round ends
            cr.set_line_width(bw)
            cr.move_to(x + bw / 2, (al.height - h) / 2 + bw / 2)
            cr.line_to(x + bw / 2, (al.height + h) / 2 - bw / 2)
            cr.stroke()
        return False

    wave.connect("draw", draw_wave)
    stop = cls(Gtk.Button(label="Stop", can_focus=False), "stop")
    stop.connect("clicked", lambda *_: out({"stop": True}))
    stop.set_no_show_all(True)

    def close_now(*_):
        show_ring(None)
        win.hide()   # at once: ending the task and the microphone takes a moment
        out({"close": True})

    close = cls(Gtk.Button(label="✕", can_focus=False, tooltip_text="Close OpenView"), "close")
    close.connect("clicked", close_now)
    gear = cls(Gtk.Button(label="⚙", can_focus=False, tooltip_text="Settings and more (or right-click the island)"), "gear")
    gear.set_no_show_all(True)          # shown while the pointer is on the island
    close.set_no_show_all(True)
    # typing instead of talking, in the same session: the bar below the top row (it takes the keyboard only while open)
    kbd = cls(Gtk.Button(label="⌨", can_focus=False, tooltip_text="Type a task instead of saying it"), "gear")
    kbd.set_no_show_all(True)
    undo_b = cls(Gtk.Button(label="Undo", can_focus=False, tooltip_text="Put back the files the last task changed"), "undo")
    undo_b.set_no_show_all(True)
    undo_b.connect("clicked", lambda *_: (undo_b.hide(), out({"undo": True}), reshape()))
    bar = cls(Gtk.Entry(placeholder_text="Type a task, then Enter. Esc closes."), "bar")
    bar.set_no_show_all(True)
    # --background (background.py): a live picture of the desktop OpenView works in; a click makes it bigger or smaller
    shot = Gtk.Image()
    shot_box = Gtk.EventBox(tooltip_text="The desktop OpenView works in. Click: bigger or smaller.")
    shot_box.add(shot)
    shot.show()
    shot_box.set_no_show_all(True)
    heard = label("heard", 2)
    heard.set_no_show_all(True)
    heard.set_max_width_chars(60)
    # two lines, as a phone's live activity: a small coloured word for the state over what is happening now
    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, valign=Gtk.Align.CENTER)
    texts.pack_start(st, False, False, 0)
    texts.pack_start(line, False, False, 0)
    texts.pack_start(heard, False, False, 0)
    for w in (clock, rec, stop, gear, close, light, kbd, undo_b):
        w.set_valign(Gtk.Align.CENTER)
    for w, grow in ((light, False), (texts, False), (gap, True), (clock, False), (rec, False), (wave, False), (undo_b, False), (stop, False),
                    (kbd, False), (gear, False), (close, False)):
        row.pack_start(w, grow, grow, 0)
    question = label("question", 12)
    question.set_no_show_all(True)
    question.set_max_width_chars(70)
    btns = Gtk.Box(spacing=8, halign=Gtk.Align.END)
    btns.set_no_show_all(True)
    no = cls(Gtk.Button(label="Cancel", can_focus=False), "no")
    yes = cls(Gtk.Button(label="Do it", can_focus=False), "yes")
    btns.pack_start(no, False, False, 0)
    btns.pack_start(yes, False, False, 0)
    hint = label("hint")
    hint.set_no_show_all(True)
    btns.pack_start(hint, False, False, 4)
    btns.reorder_child(hint, 0)
    no.show()
    yes.show()
    inner.pack_start(row, False, False, 0)      # the top row never moves: Stop stays where a hand reaches for it
    inner.pack_start(bar, False, False, 0)
    inner.pack_start(shot_box, False, False, 0)
    inner.pack_start(question, False, False, 0)
    inner.pack_start(btns, False, False, 0)
    room = Gtk.Box(margin=SHADOW)
    room.pack_start(island, True, True, 0)
    win.add(room)

    ring_cache = {}

    def ring_field(stops, W_, H_, cx_, cy_, rot):
        """The ring's colours as a picture: each pixel coloured by its angle around the island's middle, turned by rot.
        Stroking with a picture is several times cheaper than with a mesh gradient (about 1 ms a frame)."""
        import cairo
        import numpy as np
        W_, H_ = int(W_), int(H_)
        key = (W_, H_, round(cx_, 1), round(cy_, 1))
        if ring_cache.get("key") != key:
            yy, xx = np.mgrid[0:H_, 0:W_]
            ring_cache["ang"] = (np.arctan2(yy - cy_, xx - cx_) / (2 * math.pi)) % 1.0
            ring_cache["key"] = key
        if ring_cache.get("stops") is not stops:
            lut = np.zeros((256, 4), np.uint8)
            for i_ in range(256):
                c_ = ring_color(stops, i_ / 256)
                lut[i_] = (int(c_[2] * 255), int(c_[1] * 255), int(c_[0] * 255), 255)     # cairo's byte order: B, G, R, A
            ring_cache["lut"], ring_cache["stops"] = lut, stops
        idx = ((ring_cache["ang"] - rot / (2 * math.pi)) * 256).astype(np.int32) & 255
        buf = np.ascontiguousarray(ring_cache["lut"][idx])
        ring_cache["buf"] = buf                     # cairo reads it while painting: keep it alive
        return cairo.SurfacePattern(cairo.ImageSurface.create_for_data(memoryview(buf), cairo.FORMAT_ARGB32, W_, H_, W_ * 4))

    def paint(w, cr):
        """The island's shadow, body and border, under its buttons and text."""
        import cairo
        import math
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        al = island.get_allocation()
        x, y, wd, ht = al.x, al.y, al.width, al.height
        ask = state["confirm"] is not None
        r = island_radius(ht, ask)
        light_ = state["theme"] == "light"
        blurred = blur is not None and blur.ok
        for i in range(10, 0, -1):         # a soft shadow, deeper below than above
            rounded(cr, x - i * 0.8, y - i * 0.5 + 5, wd + i * 1.6, ht + i * 1.3, r + i)
            cr.set_source_rgba(0, 0, 0, (0.020 if light_ else 0.032) * (1 - i / 11))
            cr.fill()
        rounded(cr, x, y, wd, ht, r)
        if light_:
            cr.set_source_rgba(1, 1, 1, 0.86 if blurred else 0.985)
        else:
            cr.set_source_rgba(0.043, 0.047, 0.055, 0.88 if blurred else 0.985)
        cr.fill()
        st_ = "waiting" if ask else state["state"]
        c = COLOR.get(st_, COLOR["idle"])
        t = time.time() - state["t0"]
        now = time.time()
        dt = min(0.2, max(0.0, now - state["sky_t"]))
        state["sky_t"] = now
        tm = state["timer"]
        if tm and not ask:                  # the time used so far: a thin line in the accent along the bottom
            done = min(1.0, max(0.0, 1 - (tm["until"] - time.time()) / max(1.0, tm["total"])))
            cr.save()
            rounded(cr, x, y, wd, ht, r)
            cr.clip()
            cr.rectangle(x, y + ht - 2.5, wd * done, 2.5)
            cr.set_source_rgba(*c, 0.9)
            cr.fill()
            cr.restore()
        # the hairline that makes the shape crisp on any background
        rounded(cr, x + 0.5, y + 0.5, wd - 1, ht - 1, r - 0.5)
        cr.set_source_rgba(0, 0, 0, 0.09) if light_ else cr.set_source_rgba(1, 1, 1, 0.09)
        cr.set_line_width(1.0)
        cr.stroke()
        # while busy: one short light in the state's colour travelling around the edge
        if st_ in PULSE or ask:
            per = 2 * (wd + ht) - (8 - 2 * math.pi) * r
            seg = per * (0.16 if st_ != "listening" else 0.10 + 0.25 * min(1.0, state["levels"][-1]))
            speed = {"acting": 0.55, "thinking": 0.32, "listening": 0.22, "waiting": 0.25}.get(st_, 0.3)
            state["phase_ring"] = (state.get("phase_ring", 0.0) + dt * speed) % 1.0
            off = -state["phase_ring"] * per
            for lw, a_ in ((5.0, 0.10), (2.6, 0.25), (1.4, 0.95)):
                rounded(cr, x + 0.7, y + 0.7, wd - 1.4, ht - 1.4, r - 0.7)
                cr.set_dash([seg, per - seg], off)
                cr.set_source_rgba(*c, a_)
                cr.set_line_width(lw)
                cr.stroke()
            cr.set_dash([], 0)
        return False

    win.connect("draw", paint)

    def hover(on):
        """Pointing at the island makes it open up a little and show the gear and close buttons (the "peek" of
        notch apps); they take no room otherwise. Leaving hides them again after a short moment."""
        state["hover"] = on
        state["hover_t"] = time.time()
        if on:                              # after a short rest of the pointer, as notch apps do; never under a press
            def soon():
                if state["hover"] and time.time() - state["hover_t"] >= 0.2 and drag.get("at") is None:
                    reveal(True)
                return False
            GLib.timeout_add(250, soon)
        else:
            def later():
                if not state["hover"] and time.time() - state["hover_t"] >= 0.55:
                    reveal(False)
                return False
            GLib.timeout_add(600, later)

    def reveal(on):
        if drag.get("at") is not None:
            return
        on = on or (menu["w"] is not None and menu["w"].get_visible())
        state["shown"] = on
        if state["state"] == "idle" and not state["confirm"]:
            line.set_visible(on and bool(line.get_text()))
            restyle()
        if gear.get_visible() != on:
            gear.set_visible(on)
            close.set_visible(on)
        kbd.set_visible(on or bar.get_visible())
        reshape()

    win.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
    win.connect("enter-notify-event", lambda w, e: hover(True))
    win.connect("leave-notify-event", lambda w, e: e.detail == Gdk.NotifyType.INFERIOR or hover(False))

    def measure():
        """How wide the island wants to be for what it shows now."""
        if state["confirm"] or bar.get_visible() or shot_box.get_visible():
            return WIDE
        if state["compact"]:
            return NARROW
        # the row's own natural width: every part as wide as its content, the line of text unshortened
        want = 12 + 8 + 2
        parts = [light, clock, rec, undo_b, stop, kbd, gear, close]
        shown = [p_ for p_ in parts if p_.get_visible()]
        for p_ in shown:
            want += p_.get_preferred_width()[1]
        tw = 0                                    # the two lines take the width of the longer one
        for lb in (st, line, heard):
            if lb.get_visible() and lb.get_text():
                tw = max(tw, lb.create_pango_layout(fades.get(lb, lb.get_text())).get_pixel_size()[0])
        want += tw + 8 * len(shown) + 6
        if heard.get_visible():
            lay = heard.create_pango_layout(heard.get_text())
            want = max(want, lay.get_pixel_size()[0] + 12 + 8 + 4)
        return int(max(NARROW, min(WIDE, want)))

    def grow():
        """Move the width to its goal on a spring (about 0.3 s, a small overshoot), as one smooth shape."""
        if drag.get("at") is not None:        # never change size under a dragging hand: the island would slide
            return True
        g = state["goal"]
        w, v = state["width"], state.get("wv", 0.0)
        if abs(g - w) < 0.6 and abs(v) < 8:
            state["width"], state["wv"] = g, 0.0
            island.set_size_request(g, -1)
            win.resize(1, 1)
            if free or state["pos"] is not None:
                place()
            state["anim"] = None
            return False
        state["width"], state["wv"] = spring_step(w, v, g, 0.016)
        state["width"] = max(NARROW * 0.9, state["width"])
        island.set_size_request(int(round(state["width"])), -1)
        win.resize(1, 1)
        if free or state["pos"] is not None:
            place()
        return True

    fades = {}

    def fade_to(w_, text):
        """New words replace old ones as on a phone: the old ones fade out fast, the new ones fade in."""
        if w_.get_text() == text and w_ not in fades:
            return
        if not w_.get_text() or not w_.get_mapped():
            w_.set_text(text)
            w_.set_opacity(0.0)
            return
        fades[w_] = text

    def restyle():
        """One line: the state word alone. Two lines: a small coloured word over the sentence."""
        two = line.get_visible() and bool(fades.get(line, line.get_text())) or heard.get_visible()
        sc = st.get_style_context()
        now_ = "waiting" if state["confirm"] else state["state"]
        for k_ in LABEL:
            sc.remove_class("s-" + k_)
        sc.add_class("s-" + now_)
        (sc.add_class if two else sc.remove_class)("over")
        word = LABEL.get(now_, now_)
        fade_to(st, word.upper() if two else word)

    def bump(k=1.0):
        """Something new happened: the island swells a little and springs back."""
        state["wv"] = state.get("wv", 0.0) + 170 * k
        if not state.get("anim"):
            state["anim"] = GLib.timeout_add(16, grow)

    def reshape():
        state["goal"] = measure()
        if not state.get("anim"):
            state["anim"] = GLib.timeout_add(16, grow)

    def breathe():
        light.queue_draw()
        for w_ in (line, st):                 # old words out in about 0.1 s, new ones in over about 0.25 s
            o_ = w_.get_opacity()
            if w_ in fades:
                if o_ > 0.05:
                    w_.set_opacity(max(0.0, o_ - 0.4))
                else:
                    w_.set_text(fades.pop(w_))
                    reshape()
            elif o_ < 1.0:
                w_.set_opacity(min(1.0, o_ + 0.16))
        tm = state["timer"]
        if tm:
            left = max(0, int(tm["until"] - time.time() + 0.999))
            txt = f"{left // 60}:{left % 60:02d}"
            if clock.get_text() != txt:
                clock.set_text(txt)
                win.queue_draw()
        aim_ = board.get("aim")
        if aim_ is not None and board["win"] is not None:
            bw = board["win"]
            W_, H_ = bw.get_allocated_width(), bw.get_allocated_height()
            x_, y_, w2, h2 = aim_["box"]
            lx, ly, lw, lh = aim_rect(W_, H_)
            x0_, y0_ = int(min(x_, lx) - 24), int(min(y_, ly) - 24)
            bw.queue_draw_area(x0_, y0_, int(max(x_ + w2, lx + lw) + 24 - x0_), int(max(y_ + h2, ly + lh) + 30 - y0_))
            if time.time() - aim_["t"] > AIM_LIFE:
                board["aim"] = None
                show_marks(board["marks"], moved=True)
        state["tick"] = state.get("tick", 0) + 1
        if state["state"] in PULSE or state["confirm"] or state["tick"] % 2 == 0:   # calm states: 12 frames a second
            win.queue_draw()
        want = glow_level(state["state"], state.get("busy", False)) if not state["confirm"] else 0.0
        g = state.get("glow", 0.0)
        g += (want - g) * 0.12
        if abs(want - g) < 0.01:
            g = want
        was = state.get("glow", 0.0)
        state["glow"] = g
        if (g > 0.01) != (was > 0.01):
            show_marks(board["marks"], moved=True)     # shows or hides the edge light
        elif g > 0.01 and board["win"] is not None and (state["tick"] % 2 == 0 or abs(want - g) > 0.01):   # only the edges, 12 times a second
            bw = board["win"]
            W_, H_ = bw.get_allocated_width(), bw.get_allocated_height()
            for r_ in ((0, 0, W_, GLOW), (0, H_ - GLOW, W_, GLOW), (0, 0, GLOW, H_), (W_ - GLOW, 0, GLOW, H_)):
                bw.queue_draw_area(*r_)
        return True

    GLib.timeout_add(40, breathe)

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
        out({"layout": {"size": [sw, sh], "stop": box(stop), "close": box(close), "yes": box(yes), "no": box(no),
                        "clock": box(clock), "clock_text": clock.get_text(), "gear": box(gear),
                        "type": box(kbd), "bar": box(bar), "undo": box(undo_b), "preview": box(shot_box),
                        "preview_big": bool(state.get("preview_big")),
                        "menu_open": bool(menu["w"] is not None and menu["w"].get_visible()), "theme": state["theme"],
                        "blur": bool(blur is not None and blur.ok)}})

    island.connect("size-allocate", lambda *_: GLib.idle_add(lambda: report() and False))

    def shape(*_):
        """Only the island itself catches clicks: the room around it for the shadow lets them through to the app below."""
        import cairo
        gw = win.get_window()
        if gw is None:
            return False
        al = island.get_allocation()
        gw.input_shape_combine_region(cairo.Region(cairo.RectangleInt(al.x, al.y, al.width, al.height)), 0, 0)
        return False

    island.connect("size-allocate", lambda *_: GLib.idle_add(shape))

    def blur_now(*_):
        """Blur behind the island's rounded body only (not its shadow room)."""
        if blur is None or not blur.ok:
            return False
        from .blur import rounded_rects
        al = island.get_allocation()
        if al.width > 1 and blur.set(win.get_window(), rounded_rects(al.x, al.y, al.width, al.height, island_radius(al.height, state["confirm"] is not None))):
            win.queue_draw()          # the blur region takes effect with the next frame
        return False

    island.connect("size-allocate", lambda *_: GLib.idle_add(blur_now))
    win.connect("map-event", lambda *_: GLib.idle_add(blur_now) and False)
    win.connect("unmap", lambda *_: blur.forget() if blur is not None else None)

    def set_theme(t):
        t = "dark" if t == "dark" else "light"
        if t == state["theme"]:
            return
        state["theme"] = t
        sc = win.get_style_context()
        (sc.add_class if t == "light" else sc.remove_class)("light")
        win.queue_draw()
        wave.queue_draw()
        report()

    def save_theme(t):
        try:
            from .app import load, save
            s_ = load()
            s_["island_theme"] = t
            save(s_)
        except Exception:   # noqa: BLE001
            pass
        set_theme(t)

    seen_mtime = {"t": None}

    def watch_settings():
        """The settings window may change the look while the island runs."""
        try:
            from .app import SETTINGS
            m = SETTINGS.stat().st_mtime
        except (OSError, ImportError):
            return True
        if m != seen_mtime["t"]:
            if seen_mtime["t"] is not None:
                set_theme(theme_now())
            seen_mtime["t"] = m
        return True

    GLib.timeout_add(2000, watch_settings)

    # the menu: gear button or right click on the island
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
            Gio = __import__("gi.repository.Gio", fromlist=["Gio"])
            Gio.AppInfo.launch_default_for_uri(LOG.as_uri(), None)
        except Exception:   # noqa: BLE001
            pass

    def pick(key):
        out({"menu_pick": key})
        if key == "type":
            open_bar(True)
        elif key == "undo":
            undo_b.hide()
            out({"undo": True})
        elif key == "settings":
            launch("settings")
        elif key == "phone":
            launch("phone")
        elif key == "log":
            open_log()
        elif key == "top":
            move_to(None)
        elif key == "corner":
            next_place()
        elif key in ("light", "dark"):
            save_theme(key)
        elif key == "quit":
            close_now()

    def build_menu():
        m = Gtk.Menu()
        for key, text in (("type", "Type a task…"), *((("undo", "Undo last task"),) if undo_b.get_visible() else ()), (None, None),
                          ("settings", "Settings…"), ("phone", "Phone…"), ("log", "Open the log"), (None, None),
                          ("top", "Back to the top middle"), ("corner", "Next corner   (Meta+Shift+M)"), (None, None),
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

    gear.connect("clicked", lambda *_: show_menu())

    # dragging the island by its body (not its buttons); a double click puts it back at the top middle
    drag = {"at": None, "moved": False}
    island.set_tooltip_text("Drag to move. Double-click: back to the top middle.")

    def presets():
        g = screen()
        w, h = size()
        return [None, {"cx": g.width - w // 2, "top": 0}, {"cx": g.width - w // 2, "top": g.height - h},
                {"cx": g.width // 2, "top": g.height - h}, {"cx": w // 2, "top": g.height - h}, {"cx": w // 2, "top": 0}]

    def move_to(pos, tell=True):
        state["pos"] = clamp(pos) if pos is not None else None
        state["edge"], state["away"] = "top", False
        place()
        save_pos(state["pos"])
        if tell:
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
        return False

    win.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.BUTTON_MOTION_MASK)
    win.connect("button-press-event", press)
    win.connect("motion-notify-event", motion)
    win.connect("button-release-event", release)

    def small():
        btns.hide()
        question.hide()
        win.queue_draw()
        line.set_visible(not state["compact"])
        reshape()

    def answer(ok, why):
        c = state["confirm"]
        if c:
            state["confirm"] = None
            out({"confirm": {"id": c["id"], "ok": ok, "why": why}})
            small()

    yes.connect("clicked", lambda *_: answer(True, "button"))
    no.connect("clicked", lambda *_: answer(False, "button"))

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
            return                       # a question is open: Do it / Cancel, its keys or the voice answer it
        if on:
            bar.set_text("")
            bar.show()
            kbd.show()
            keyboard(True)
            bar.grab_focus()
            state["bar_t"] = time.time()
            GLib.timeout_add(1000, bar_idle)
        else:
            bar.hide()
            keyboard(False)
        out({"typing": bool(on)})
        reshape()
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
            wide = WIDE - 48 if state.get("preview_big") else p.get("w", 240)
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
        GLib.timeout_add(120, lambda: report() and False)
        return True

    shot_box.connect("button-press-event", toggle_preview)
    kbd.connect("clicked", lambda *_: open_bar(not bar.get_visible()))

    def tick():
        c = state["confirm"]
        if not c:
            return False
        left = c["until"] - time.time()
        if left <= 0:
            answer(False, "timeout")  # no answer means no
            return False
        from .island_art import left_text
        no.set_label(f"Cancel ({left_text(int(left) + 1)})")
        return True

    # drawings over the whole screen; every click goes through them
    board = {"win": None, "marks": [], "t0": 0.0}

    def draw_board(w, cr):
        cr.set_operator(1)  # clear, then draw
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(2)
        al = w.get_allocation()
        if state.get("glow", 0) > 0.01:
            paint_glow(cr, al.width, al.height, state["glow"])
        if board.get("aim"):
            paint_aim(cr, al.width, al.height)
        if not board["marks"]:
            return False
        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(14)
        high = cr.font_extents()[2] + 3
        top = state["edge"] == "top"
        shapes = draw.layout(board["marks"], al.width, al.height, lambda t: (cr.text_extents(t)[4], high),
                             avoid=[((al.width - WIDE) // 2, 0 if top else al.height - 260, WIDE, 260)])
        draw.paint(cr, shapes, min(1.0, (time.time() - board["t0"]) / 0.35))
        return False

    AIM_LIFE = 2.2         # seconds the label at OpenView's pointer stays after the step

    def aim_rect(W_, H_):
        """Where the label goes: right of the thing, or left of it near the right edge; never over the thing itself."""
        a_ = board["aim"]
        x, y, w_, h_ = a_["box"]
        lw, lh = a_.get("size", (160, 30))
        gx = x + w_ + 10 if x + w_ + 10 + lw < W_ - 8 else x - 10 - lw
        gy = y + h_ / 2 - lh / 2
        return max(8, min(W_ - lw - 8, gx)), max(8, min(H_ - lh - 8, gy)), lw, lh

    def paint_aim(cr, W_, H_):
        """A soft ring around the thing OpenView acts on and a small label beside it: "Click · Save"."""
        gi.require_version("PangoCairo", "1.0")
        from gi.repository import PangoCairo
        a_ = board["aim"]
        age = time.time() - a_["t"]
        if age > AIM_LIFE:
            return
        k_in = min(1.0, age / 0.22)
        k_in = 1 - (1 - k_in) ** 3                     # ease out
        k_out = min(1.0, max(0.0, (AIM_LIFE - age) / 0.45))
        al_ = k_in * k_out
        r_, g_, b_ = COLOR["acting"] if state["state"] != "waiting" else COLOR["waiting"]
        x, y, w_, h_ = a_["box"]
        pad = 4 + 8 * (1 - k_in)                        # the ring settles onto the thing
        rounded(cr, x - pad, y - pad, w_ + 2 * pad, h_ + 2 * pad, min(10, (h_ + 2 * pad) / 2))
        cr.set_source_rgba(r_, g_, b_, 0.18 * al_)
        cr.set_line_width(6)
        cr.stroke_preserve()
        cr.set_source_rgba(r_, g_, b_, 0.95 * al_)
        cr.set_line_width(2)
        cr.stroke()
        lay = PangoCairo.create_layout(cr)
        lay.set_font_description(Pango.FontDescription.from_string("Inter, SF Pro Text, Cantarell, Sans 600 10.5"))
        lay.set_text(a_["label"], -1)
        tw, th = lay.get_pixel_size()
        a_["size"] = (tw + 34, th + 14)
        lx, ly, lw, lh = aim_rect(W_, H_)
        ly += 6 * (1 - k_in)
        for i in range(6, 0, -1):                       # its shadow
            rounded(cr, lx - i * 0.5, ly - i * 0.3 + 3, lw + i, lh + i * 0.8, lh / 2 + i)
            cr.set_source_rgba(0, 0, 0, 0.05 * al_ * (1 - i / 7))
            cr.fill()
        rounded(cr, lx, ly, lw, lh, lh / 2)
        light_ = state["theme"] == "light"
        cr.set_source_rgba(*((1, 1, 1) if light_ else (0.043, 0.047, 0.055)), 0.96 * al_)
        cr.fill()
        rounded(cr, lx + 0.5, ly + 0.5, lw - 1, lh - 1, lh / 2 - 0.5)
        cr.set_source_rgba(*((0, 0, 0) if light_ else (1, 1, 1)), 0.10 * al_)
        cr.set_line_width(1)
        cr.stroke()
        cr.set_source_rgba(r_, g_, b_, al_)
        cr.arc(lx + 14, ly + lh / 2, 3.5, 0, 2 * math.pi)
        cr.fill()
        cr.move_to(lx + 24, ly + (lh - th) / 2)
        cr.set_source_rgba(*((0.07, 0.08, 0.09) if light_ else (1, 1, 1)), al_)
        PangoCairo.show_layout(cr, lay)

    def paint_glow(cr, W_, H_, level):
        """A soft light along all four screen edges, its colours flowing slowly around: OpenView has the computer."""
        import cairo
        t = time.time() - state["t0"]
        base = COLOR.get(state["state"], COLOR["acting"])
        lift = tuple(min(1.0, c_ * 0.55 + 0.45) for c_ in base)     # a lighter shade of the same colour
        cols = [base, lift, base, lift]
        n = len(cols)

        def along(x0, y0, x1, y1):
            g = cairo.LinearGradient(x0, y0, x1, y1)
            for i in range(n + 1):
                k = (i / n + t * 0.05) % 1.0
                g.add_color_stop_rgba(k, *cols[i % n], 1.0)
            return g

        for (x, y, w_, h_, ax, ay, bx, by, src) in (
                (0, 0, W_, GLOW, 0, 0, 0, GLOW, (0, 0, W_, 0)),
                (0, H_ - GLOW, W_, GLOW, 0, H_, 0, H_ - GLOW, (W_, 0, 0, 0)),
                (0, 0, GLOW, H_, 0, 0, GLOW, 0, (0, H_, 0, 0)),
                (W_ - GLOW, 0, GLOW, H_, W_, 0, W_ - GLOW, 0, (0, 0, 0, H_))):
            cr.save()
            cr.rectangle(x, y, w_, h_)
            cr.clip()
            cr.set_source(along(*src))
            fade = cairo.LinearGradient(ax, ay, bx, by)
            fade.add_color_stop_rgba(0, 0, 0, 0, 0.55 * level)
            fade.add_color_stop_rgba(0.35, 0, 0, 0, 0.18 * level)
            fade.add_color_stop_rgba(1, 0, 0, 0, 0)
            cr.mask(fade)
            cr.restore()

    def board_window():
        import cairo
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

    def show_marks(marks, moved=False):
        """moved: the same marks at a new place, so they are not drawn stroke by stroke again."""
        board["marks"] = marks or []
        glowing = state.get("glow", 0.0) > 0.01 or bool(board.get("aim"))
        if board["win"] is None:
            if not marks and not glowing:
                return
            if win.get_screen().get_rgba_visual() is None:
                return
            board["win"] = board_window()
        board["win"].set_visible(bool(marks) or glowing)
        if marks and not moved:
            board["t0"] = time.time()
            GLib.timeout_add(16, lambda: (board["win"].queue_draw(), time.time() - board["t0"] < 0.5)[1])
        board["win"].queue_draw()

    def show_ring(box):
        show_marks([{"shape": "box", "box": box}] if box else [])

    def handle(d):
        if "target" in d:
            show_ring(d["target"])
        if "aim" in d:
            a_ = d["aim"]
            board["aim"] = {"box": a_["box"], "label": a_["label"], "t": time.time()} if a_ else None
            show_marks(board["marks"], moved=True)
        if "marks" in d:
            show_marks(d["marks"], d.get("moved", False))
        if "quit" in d:
            Gtk.main_quit()
            return False
        if d.get("show"):        # the app was started again while it ran: bring the island back
            win.show()
        if "theme" in d:
            set_theme(d["theme"])
        if d.get("menu") == "open":          # tests: the gear's menu
            show_menu()
        elif d.get("menu") == "close" and menu["w"] is not None:
            menu["w"].popdown()
        if d.get("pick"):
            pick(d["pick"])
        if "hover" in d:                    # tests: the pointer on the island
            hover(bool(d["hover"]))
        if "state" in d:
            if d["state"] != state["state"] and d["state"] != "paused":
                bump(1.3 if d["state"] in ("done", "blocked") else 1.0)
            state["state"] = d["state"]
            state["seq"] = state.get("seq", 0) + 1
            if d["state"] == "done":       # a finished task settles back to "Ready" by itself: nothing runs any more
                seq_ = state["seq"]

                def settle():
                    if state.get("seq") == seq_ and state["state"] == "done" and not state["confirm"]:
                        handle({"state": "idle", "text": 'Ready for the next task. Say "OpenView, ..." or type it.'})
                    return False
                GLib.timeout_add(10000, settle)
            if d.get("text") is not None and "text" in d:
                fade_to(line, (human(d["text"]) if d["state"] == "acting" else d["text"]).replace("\n", "  "))
            # the user has the mouse or keyboard: only a small pill, out of their way; the words stay in the tooltip
            state["compact"] = d["state"] == "paused" and HOLDING in (d.get("text") or "")
            # at rest the island is one short word; its sentence shows when the pointer rests on it
            line.set_visible(not state["compact"] and not state["confirm"] and bool(fades.get(line, line.get_text()))
                             and (d["state"] != "idle" or bool(state.get("shown"))))
            restyle()
            island.set_tooltip_text((d.get("text") + "\n" if state["compact"] else "") + "Drag to move. Double-click: back to the top middle.")
            if d["state"] == "idle" and not d.get("text"):
                line.set_text("")
            light.queue_draw()
        if "busy" in d:
            state["busy"] = bool(d["busy"])
            stop.set_visible(bool(d["busy"]))
            if not state["busy"] and state["away"]:      # not sooner: it could come back under a click of the agent
                state["edge"], state["away"] = "top", False
                place()
        if "can_undo" in d:
            undo_b.set_visible(bool(d["can_undo"]) and not state["busy"])
        if "preview" in d:
            state["preview"] = d["preview"]
            show_preview()
        if d.get("preview_big") is not None:          # tests: bigger or smaller
            if bool(d["preview_big"]) != bool(state.get("preview_big")):
                toggle_preview()
        if d.get("type") is not None:      # tests and the menu: open or close the text bar
            open_bar(bool(d["type"]))
        if "level" in d:              # the voice shows in the state icon; no separate meter
            state["levels"] = state["levels"][1:] + [min(1.0, max(0.0, float(d["level"])))]
            light.queue_draw()
        if "heard" in d:
            heard.set_text("“" + d["heard"] + "”" if d["heard"] else "")
            heard.set_visible(bool(d["heard"]))
            restyle()
        if "say" in d:
            line.set_text(d["say"].replace("\n", "  "))
            restyle()
        if "timer" in d:
            state["timer"] = d["timer"]
            clock.set_visible(bool(d["timer"]))
            if not d["timer"]:
                clock.set_text("")
            win.queue_draw()
        if "keys" in d:
            k = d["keys"] or {}
            hint.set_text(f"{k['yes']}: Do it   {k['no']}: Cancel" if k.get("yes") and k.get("no") else "")
            hint.set_visible(bool(hint.get_text()))
        if "key" in d:
            if d["key"] in ("yes", "no") and state["confirm"]:
                answer(d["key"] == "yes", "key")
            elif d["key"] == "move":
                next_place()
        if "recording" in d:
            state["rec"] = bool(d["recording"])
            rec.set_visible(state["rec"])
        if "corner" in d:     # the old corner panel's message: the island goes to the top or the bottom middle
            state["edge"] = "bottom" if str(d["corner"]).startswith("bottom") else "top"
            place()
        if "edge" in d:
            state["edge"], state["away"] = "bottom" if d["edge"] == "bottom" else "top", True
            place()
        if "confirm" in d:
            c = d["confirm"]
            open_bar(False)                  # typed words never answer a question; the buttons and keys do
            state["confirm"] = {"id": c["id"], "until": time.time() + c.get("seconds", 15)}
            question.set_text(c["text"])     # the question says what goes out: all of it must be readable
            question.show()
            btns.show()
            line.hide()
            win.queue_draw()
            state["state"] = "waiting"
            restyle()
            GLib.timeout_add(250, tick)
        if "confirm_done" in d and state["confirm"] and state["confirm"]["id"] == d["confirm_done"]:
            state["confirm"] = None
            small()
            restyle()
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

    win.show_all()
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
        self._on_close = lambda: None
        self.close_asked = False       # X pressed; kept, because it can come before anyone listens (while starting)
        self.lock = threading.Lock()   # several threads write to the panel
        env = {k: v for k, v in (env if env is not None else os.environ).items() if k != "GTK_MODULES"}
        env.update(PYTHONUTF8="1", NO_AT_BRIDGE="1")  # keep our own buttons out of the accessibility tree the agent reads
        self.p = subprocess.Popen([sys.executable, "-m", "tandem.overlay"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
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
            if d.get("close"):
                self.close_asked = True
                self._on_close()
            if "layout" in d:
                self.layout = d["layout"]
            if "island" in d:
                self.island = d["island"]       # where the user dragged it (None: the top middle)
            if "confirm" in d:
                self.answers[d["confirm"]["id"]] = d["confirm"]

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

    def confirm(self, text: str, seconds: int = 15, also=None, stop=None) -> bool:
        """Ask and wait. `also()` may return True/False from another channel (voice).
        No answer in time = None: nothing is done, but it is not told as a no."""
        self.n += 1
        cid = self.n
        self.send(confirm={"id": cid, "text": text, "seconds": seconds})
        t0 = time.time()
        while time.time() - t0 < seconds + 2:
            if cid in self.answers:
                a = self.answers[cid]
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

    def close(self):
        self.send(quit=True)
        try:
            self.p.wait(2)
        except subprocess.TimeoutExpired:
            self.p.terminate()


if __name__ == "__main__":
    main()
