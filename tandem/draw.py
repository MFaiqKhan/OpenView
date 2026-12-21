"""Drawing on the screen: circles, boxes, arrows, underlines and short notes over any program.

`layout` turns marks into plain shapes and finds a free place for every note. It needs no screen, so it can be tested.
`paint` draws the shapes with Cairo (Linux); overlay_tk.py draws the same ones on Windows. Nobody can click on them:
every click goes to the program below.

A mark: {"shape": "circle" | "box" | "underline" | "arrow" | "text" | "number", "box": [x, y, w, h], "to": [x, y, w, h] (arrow),
"note": "Click here", "number": 1, "color": "orange" | "blue" | "green" | "red"}
"number" is a numbered tag only (show numbers): up to MAX_NUMBERS of them, at the top left of their boxes.
"""
from __future__ import annotations

import math
import textwrap

SHAPES = ("circle", "box", "underline", "arrow", "text")
COLORS = {"orange": "#ff7a45", "blue": "#4c8dff", "green": "#35b26a", "red": "#e5484d"}
MAX_MARKS, LINE, GAP = 8, 32, 44
MAX_NUMBERS = 99


def center(b):
    return b[0] + b[2] / 2, b[1] + b[3] / 2


def edge(b, to, pad=0.0):
    """Where the line from the middle of this box towards a point leaves the box."""
    cx, cy = center(b)
    dx, dy = to[0] - cx, to[1] - cy
    if not dx and not dy:
        return cx, cy
    k = min((b[2] / 2 + pad) / abs(dx) if dx else math.inf, (b[3] / 2 + pad) / abs(dy) if dy else math.inf)
    return cx + dx * min(k, 1), cy + dy * min(k, 1)


def overlap(a, b) -> float:
    return max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))


def grown(b, by):
    return b[0] - by, b[1] - by, b[2] + 2 * by, b[3] + 2 * by


def clip(b, W, H):
    """The part of a box that is on the screen, or nothing."""
    x, y = max(0, b[0]), max(0, b[1])
    w, h = min(b[0] + b[2], W) - x, min(b[1] + b[3], H) - y
    return (x, y, w, h) if w > 0 and h > 0 else None


def place(size, target, taken, W, H):
    """A free spot for a note next to its target: the side with the least in the way."""
    w, h = size
    x, y, tw, th = target
    cx, cy = center(target)
    spots = [(x + tw + GAP, cy - h / 2), (x - GAP - w, cy - h / 2), (cx - w / 2, y + th + GAP), (cx - w / 2, y - GAP - h),
             (x + tw + GAP, y + th + GAP), (x - GAP - w, y + th + GAP), (x + tw + GAP, y - GAP - h), (x - GAP - w, y - GAP - h)]
    best = None
    for n, (sx, sy) in enumerate(spots):
        nx, ny = min(max(sx, 8), W - w - 8), min(max(sy, 8), H - h - 8)
        b = (nx, ny, w, h)
        cost = sum(overlap(b, t) for t in taken) + 6 * overlap(b, grown(target, 6)) + 40 * (abs(nx - sx) + abs(ny - sy)) + n
        if best is None or cost < best[0]:
            best = (cost, b)
    return best[1]


def layout(marks: list[dict], W: int, H: int, measure, avoid=()) -> list[tuple]:
    """Plain shapes: ("ellipse"|"rect", x, y, w, h, color), ("line"|"arrow", x1, y1, x2, y2, color),
    ("bubble", x, y, w, h, [lines], color), ("badge", x, y, text, color). measure(text) -> (width, height) of one line."""
    out, notes = [], []
    taken = [tuple(b) for b in avoid]
    good = []
    # show numbers (numbers.py): a small tag at the top left of each control, many of them, and no cap of MAX_MARKS
    for m in [m for m in marks if m.get("shape") == "number"][:MAX_NUMBERS]:
        b = clip(m["box"], W, H) if m.get("box") else None
        if b is not None and m.get("number"):
            out.append(("tag", min(max(0, b[0] - 2), W - 28), min(max(0, b[1] - 2), H - 18), str(m["number"]), COLORS.get(m.get("color"), COLORS["blue"])))
    marks = [m for m in marks if m.get("shape") != "number"]
    for m in marks[:MAX_MARKS]:
        b = clip(m["box"], W, H) if m.get("box") else None
        to = clip(m["to"], W, H) if m.get("to") else None
        if m.get("box") and b is None:
            continue   # it has left the screen
        good.append((m, b, to))
        taken += [grown(x, 6) for x in (b, to) if x]
    for m, b, to in good:
        color, shape = COLORS.get(m.get("color"), COLORS["orange"]), m.get("shape", "circle")
        if b and shape == "circle":
            k = min(14, 6 + max(b[2], b[3]) * 0.08)   # a wide button gets a flat ellipse just around it
            out.append(("ellipse", b[0] - k - b[2] * 0.06, b[1] - k, b[2] * 1.12 + 2 * k, b[3] + 2 * k, color))
        elif b and shape == "box":
            out.append(("rect", *grown(b, 5), color))
        elif b and shape == "underline":
            out.append(("line", b[0], b[1] + b[3] + 3, b[0] + b[2], b[1] + b[3] + 3, color))
        elif b and shape == "arrow" and to:
            out.append(("arrow", *edge(b, center(to), 4), *edge(to, center(b), 6), color))
        if b and m.get("number"):
            out.append(("badge", max(14, b[0] - 8), max(14, b[1] - 8), str(m["number"]), color))
        note = " ".join(str(m.get("note") or "").split())
        if note:
            lines = textwrap.wrap(note, LINE)[:4]
            sizes = [measure(x) for x in lines]
            notes.append((m, b, to, lines, (max(s[0] for s in sizes) + 24, sum(s[1] for s in sizes) + 18), color))
    for m, b, to, lines, size, color in sorted(notes, key=lambda n: n[1] is None):   # free notes take what is left
        if b is None:   # a note on its own: where the model said, or at the top
            spots = [m["at"]] if m.get("at") else [(W * fx - size[0] / 2, H * fy) for fy in (0.06, 0.18, 0.85, 0.5) for fx in (0.5, 0.25, 0.75)]
            spots = [(min(max(x, 8), W - size[0] - 8), min(max(y, 8), H - size[1] - 8), *size) for x, y in spots]
            spot = min(spots, key=lambda s: sum(overlap(s, t) for t in taken))
        else:
            spot = place(size, b if not (to and m.get("shape") == "arrow") else (*[(p + q) / 2 for p, q in zip(center(b), center(to))], 1, 1), taken, W, H)
            if m.get("shape") != "arrow":
                k = min(14, 6 + max(b[2], b[3]) * 0.08)
                drawn = (b[0] - k - b[2] * 0.06, b[1] - k, b[2] * 1.12 + 2 * k, b[3] + 2 * k) if m.get("shape", "circle") == "circle" else grown(b, 5)
                a = edge(spot, center(b)), edge(drawn, center(spot), 5)
                if math.dist(*a) > 16:
                    out.append(("arrow", *a[0], *a[1], color))
        taken.append(spot)
        out.append(("bubble", *spot, lines, color))
    return out


def head(x1, y1, x2, y2, size=13):
    """The three corners of an arrow's point."""
    a = math.atan2(y2 - y1, x2 - x1)
    return [(x2, y2), *((x2 - size * math.cos(a + s), y2 - size * math.sin(a + s)) for s in (0.45, -0.45))]


def rgb(color):
    return tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))


def paint(cr, shapes, done: float = 1.0, font: str = "Sans", size: float = 14):
    """Cairo. done: 0 to 1, how much of each stroke is there, so that it looks drawn by hand."""
    cr.set_line_cap(1)
    for s in shapes:
        kind, color = s[0], rgb(s[-1])
        if kind in ("ellipse", "rect", "line", "arrow"):
            for width, rgba in ((7, (0, 0, 0, 0.28)), (4, (*color, 0.96))):   # a dark edge: visible on white and on black
                cr.set_source_rgba(*rgba)
                cr.set_line_width(width)
                cr.new_path()
                if kind == "ellipse":
                    x, y, w, h = s[1:5]
                    cr.save()
                    cr.translate(x + w / 2, y + h / 2)
                    cr.scale(w / 2, h / 2)
                    cr.arc(0, 0, 1, -math.pi / 2, -math.pi / 2 + 2 * math.pi * done)
                    cr.restore()
                elif kind == "rect":
                    x, y, w, h = s[1:5]
                    r = min(9, w / 2, h / 2)
                    for cx, cy, a in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90), (x + r, y + r, 180)):
                        cr.arc(cx, cy, r, math.radians(a), math.radians(a + 90))
                    cr.close_path()
                else:
                    x1, y1, x2, y2 = s[1:5]
                    cr.move_to(x1, y1)
                    cr.line_to(x1 + (x2 - x1) * done, y1 + (y2 - y1) * done)
                cr.stroke()
                if kind == "arrow" and done >= 1:
                    pts = head(*s[1:5])
                    cr.move_to(*pts[0])
                    cr.line_to(*pts[1])
                    cr.line_to(*pts[2])
                    cr.close_path()
                    cr.fill()
    cr.select_font_face(font, 0, 1)
    for s in shapes:
        if s[0] == "bubble":
            _, x, y, w, h, lines, color = s
            cr.set_font_size(size)
            cr.new_path()
            for a in ((x + w - 10, y + 10, -90), (x + w - 10, y + h - 10, 0), (x + 10, y + h - 10, 90), (x + 10, y + 10, 180)):
                cr.arc(a[0], a[1], 10, math.radians(a[2]), math.radians(a[2] + 90))
            cr.close_path()
            cr.set_source_rgba(0.086, 0.094, 0.114, 0.95 * min(1, done * 1.5))
            cr.fill_preserve()
            cr.set_source_rgba(*rgb(color), 0.96)
            cr.set_line_width(2)
            cr.stroke()
            cr.set_source_rgba(1, 1, 1, min(1, done * 1.5))
            step = (h - 18) / len(lines)
            asc = cr.font_extents()[0]
            for n, ln in enumerate(lines):
                cr.move_to(x + 12, y + 9 + n * step + asc)
                cr.show_text(ln)
        elif s[0] == "tag":
            _, x, y, text, color = s
            cr.set_font_size(max(10.0, size - 2))
            e = cr.text_extents(text)
            w, h = max(18.0, e[2] + 10), 18.0
            cr.new_path()
            r = h / 2
            cr.arc(x + w - r, y + r, r, -math.pi / 2, math.pi / 2)
            cr.arc(x + r, y + r, r, math.pi / 2, 3 * math.pi / 2)
            cr.close_path()
            cr.set_source_rgba(0.07, 0.08, 0.10, 0.92)
            cr.fill_preserve()
            cr.set_source_rgba(*rgb(color), 1)
            cr.set_line_width(1.5)
            cr.stroke()
            cr.set_source_rgba(1, 1, 1, 1)
            cr.move_to(x + w / 2 - e[2] / 2 - e[0], y + h / 2 - e[3] / 2 - e[1])
            cr.show_text(text)
        elif s[0] == "badge":
            _, x, y, text, color = s
            cr.new_path()
            cr.arc(x, y, 13, 0, 2 * math.pi)
            cr.set_source_rgba(*rgb(color), 1)
            cr.fill()
            cr.set_source_rgba(1, 1, 1, 1)
            cr.set_font_size(size)
            e = cr.text_extents(text)
            cr.move_to(x - e[2] / 2 - e[0], y - e[3] / 2 - e[1])
            cr.show_text(text)
