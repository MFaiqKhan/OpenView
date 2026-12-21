"""The island drawn without GTK: numpy for every shape, Pillow for the words. Used on Windows (overlay_tk.py).

It draws the same island as overlay.py (cairo): a soft shadow, one solid dark or light body with a hairline, a
state icon (dot, voice bars, turning arc, tick, pause, mark), one short light travelling around the edge while it
works, and the buttons (gear and close only while the pointer is on it). Shapes are
drawn from signed distances (how far each pixel is from the edge), which gives smooth edges without any
supersampling. The result is a premultiplied BGRA picture for a Windows layered window (per-pixel transparency:
clicks pass through where it is transparent), plus where each button is.

Nothing here needs Windows, so it is tested and looked at on Linux too."""
from __future__ import annotations

import math
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .overlay import COLOR, HOLDING, LABEL, NARROW, PULSE, WIDE, human, spring_step

RED, BLUE = (1.0, 0.27, 0.23), (0.04, 0.52, 1.0)


def load_font(size: int, bold: bool = False, italic: bool = False):
    if bold:
        names = ["segoeuib.ttf", "seguisb.ttf", "arialbd.ttf", "tahomabd.ttf", "DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf"]
    elif italic:
        names = ["segoeuii.ttf", "ariali.ttf", "DejaVuSans-Oblique.ttf", "NotoSans-Italic.ttf", "segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"]
    else:
        names = ["segoeui.ttf", "arial.ttf", "tahoma.ttf", "DejaVuSans.ttf", "NotoSans-Regular.ttf"]
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:          # Pillow older than 10.1
        return ImageFont.load_default()


def sdf_rrect(xx, yy, x, y, w, h, r):
    """Signed distance to a rounded rectangle: negative inside, positive outside (pixels)."""
    r = min(r, w / 2, h / 2)
    qx = np.abs(xx - (x + w / 2)) - (w / 2 - r)
    qy = np.abs(yy - (y + h / 2)) - (h / 2 - r)
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r


def sdf_segment(xx, yy, ax, ay, bx, by):
    """Distance to a line segment (for round-ended strokes)."""
    px, py, dx, dy = xx - ax, yy - ay, bx - ax, by - ay
    t = np.clip((px * dx + py * dy) / max(1e-6, dx * dx + dy * dy), 0, 1)
    return np.hypot(px - t * dx, py - t * dy)


def cover(d):
    """Pixel coverage of a shape from its signed distance (smooth, one pixel wide edge)."""
    return np.clip(0.5 - d, 0.0, 1.0)


def over(dst, rgb, a):
    """Paint a colour with alpha a over a premultiplied RGBA picture (in place)."""
    a = a[..., None] if np.ndim(a) else a
    rgb = np.asarray(rgb, dtype=np.float32)
    dst[..., :3] = rgb * a + dst[..., :3] * (1 - a)
    dst[..., 3:] = a + dst[..., 3:] * (1 - a)


def left_text(left) -> str:
    """Seconds left on a question: "45", or "29:12" when it stays open for minutes."""
    if left in ("", None):
        return ""
    left = int(left)
    return f"{left // 60}:{left % 60:02d}" if left >= 100 else str(left)


class IslandArt:
    """Keeps the animation (colours easing, the ring turning, the width on a spring) between frames."""

    def __init__(self, z: float = 1.0):
        self.z = z
        self.pad = round(18 * z)
        self.f_bold = load_font(round(13 * z), bold=True)
        self.f_text = load_font(round(13 * z))
        self.f_heard = load_font(round(12 * z))
        self.f_q = load_font(round(14 * z))
        self.f_btn = load_font(round(12 * z), bold=True)
        self.f_over = load_font(round(10 * z), bold=True)
        self.state = None
        self.ring_pos = 0.0
        self.sky = None
        self.phase = self.ring_rot = 0.0
        self.width = float(NARROW * z)
        self.wv = 0.0
        self.last = time.time()
        self.t0 = time.time()
        self._grid = {}
        self._lut = {}
        self._text_key = None
        self._text = None

    # ---------- measuring ----------
    def _tw(self, font, text) -> float:
        return font.getlength(text) if text else 0.0

    def _ellipsize(self, font, text, room) -> str:
        if self._tw(font, text) <= room:
            return text
        while text and self._tw(font, text + "…") > room:
            text = text[:-1]
        return text + "…" if text else ""

    def _wrap(self, font, text, room, max_lines=9) -> list[str]:
        out = []
        for para in text.split("\n"):
            words, cur = para.split(), ""
            for w in words:
                t = (cur + " " + w).strip()
                if self._tw(font, t) <= room or not cur:
                    cur = t
                else:
                    out.append(cur)
                    cur = w
            out.append(cur)
        if len(out) > max_lines:
            out = out[:max_lines]
            out[-1] = self._ellipsize(font, out[-1] + " …", room)
        return out

    @staticmethod
    def two_lines(m) -> bool:
        """As on Linux: a small coloured state word over the sentence; at rest one word, the sentence on hover."""
        if m.get("confirm") or m.get("compact"):
            return False
        return bool(m.get("heard") or m.get("text") and (m["state"] != "idle" or m.get("hover")))

    @staticmethod
    def sentence(m) -> str:
        if m.get("heard"):
            return "“" + m["heard"] + "”"
        return human(m.get("text", "")) if m["state"] == "acting" else m.get("text", "")

    def goal_width(self, m) -> float:
        z = self.z
        if m.get("confirm"):
            return WIDE * z
        if m.get("compact"):
            return NARROW * z
        lab = LABEL.get(m["state"], m["state"])
        if self.two_lines(m):
            tw = max(self._tw(self.f_over, lab.upper()), self._tw(self.f_text, self.sentence(m)))
        else:
            tw = self._tw(self.f_bold, lab)
        want = (12 + 24 + 8) * z + tw + 8 * z
        want += (m.get("timer") and 44 * z or 0) + (60 * z if m.get("busy") else 0) + (64 * z if m.get("hover") else 0) + 10 * z
        return max(NARROW * z, min(WIDE * z, want))

    def _outline(self, x, y, w, h, r, n=480):
        """Points along the island's edge, evenly spaced, starting at the top middle and going clockwise."""
        r = min(r, h / 2, w / 2)
        segs = [("l", (x + w / 2, y), (x + w - r, y)), ("a", (x + w - r, y + r), -math.pi / 2, 0),
                ("l", (x + w, y + r), (x + w, y + h - r)), ("a", (x + w - r, y + h - r), 0, math.pi / 2),
                ("l", (x + w - r, y + h), (x + r, y + h)), ("a", (x + r, y + h - r), math.pi / 2, math.pi),
                ("l", (x, y + h - r), (x, y + r)), ("a", (x + r, y + r), math.pi, 1.5 * math.pi),
                ("l", (x + r, y), (x + w / 2, y))]
        lens = [math.dist(a, b) if k == "l" else r * (b - a) for k, *rest in segs for a, b in [(rest[0], rest[1]) if k == "l" else (rest[1], rest[2])]]
        total = sum(lens)
        pts = []
        for i in range(n):
            u = i / n * total
            for (k, *rest), L in zip(segs, lens):
                if u <= L or (k, *rest) == segs[-1]:
                    f = u / L if L else 0
                    if k == "l":
                        (ax, ay), (bx, by) = rest
                        pts.append((ax + (bx - ax) * f, ay + (by - ay) * f))
                    else:
                        (cx, cy), a0, a1 = rest
                        a = a0 + (a1 - a0) * f
                        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
                    break
                u -= L
        return np.array(pts, np.float32)

    # ---------- drawing ----------
    def frame(self, m: dict):
        """m: state, text, heard, busy, levels (list), levels_on, timer ("1:13" or ""), confirm ({"text", "left"}) or None,
        compact, theme ("light"/"dark"), hover ((x, y) inside the picture or None), blurred (False on Windows).
        Returns (BGRA uint8 premultiplied array, layout {name: [x, y, w, h]} in picture pixels)."""
        z, P = self.z, self.pad
        now = time.time()
        dt = min(0.2, max(0.0, now - self.last))
        self.last = now
        t = now - self.t0
        st, ask, light = m["state"], m.get("confirm") is not None, m.get("theme", "light") != "dark"
        # width on a spring, like the Linux island
        goal = self.goal_width(m)
        for _ in range(max(1, round(dt / 0.016))):
            self.width, self.wv = spring_step(self.width, self.wv, goal, 0.016)
        if abs(self.width - goal) < 0.6 and abs(self.wv) < 8:
            self.width, self.wv = goal, 0.0
        wd = int(round(max(NARROW * z * 0.9, self.width)))
        two = self.two_lines(m)
        row = round((50 if two else 40) * z)
        heard_h = 0                       # what was heard is the second line now
        qlines = self._wrap(self.f_q, m["confirm"]["text"], WIDE * z - 28 * z) if ask else []
        q_h = (len(qlines) * round(19 * z) + round(48 * z)) if ask else 0
        ht = row + heard_h + q_h + (round(4 * z) if heard_h or q_h else 0)
        W, H = wd + 2 * P, ht + 2 * P
        x, y = P, P
        r = 20 * z if ask else min(24 * z, ht / 2)
        key = (W, H)
        if key not in self._grid:
            self._grid = {key: np.mgrid[0:H, 0:W].astype(np.float32) + 0.5}
            self._cache = {}
        yy, xx = self._grid[key]
        sk = "waiting" if ask else st
        if self.state is not None and sk != self.state and sk != "paused":
            self.wv += 170 * z * (1.3 if sk in ("done", "blocked") else 1.0)     # something new: a small swell
        self.state = sk
        # the still parts (shadow, body, hairline) are made once per size and look
        bkey = ("base", light, ask)
        if bkey not in self._cache:
            base = np.zeros((H, W, 4), np.float32)
            d = sdf_rrect(xx, yy, x, y, wd, ht, r)
            inside = cover(d)
            ds = sdf_rrect(xx, yy, x, y + 5 * z, wd, ht, r)
            over(base, (0, 0, 0), (0.16 if light else 0.26) * np.clip(1 - ds / (11 * z), 0, 1) ** 2 * (ds > -2))
            over(base, (1.0, 1.0, 1.0) if light else (0.043, 0.047, 0.055), inside * 0.985)
            line = np.clip(1 - np.abs(d + 0.5 * z) / (0.6 * z), 0, 1)
            over(base, (0, 0, 0) if light else (1, 1, 1), line * 0.09)
            self._cache[bkey] = (base, inside, d)
        base, inside, d = self._cache[bkey]
        img = base.copy()
        c = COLOR.get(sk, COLOR["idle"])
        tm = m.get("timer_frac")
        if tm and not ask:                   # the time used so far: a thin line along the bottom
            im_ = img[int(y + ht - 2.5 * z):int(y + ht), int(x):int(x + wd * tm)]
            over(im_, c, inside[int(y + ht - 2.5 * z):int(y + ht), int(x):int(x + wd * tm)] * 0.9)
        # one short light travelling around the edge while it works
        if sk in PULSE or ask:
            if ("trail", ask) not in self._cache:
                band = np.nonzero((np.abs(d.ravel() + 0.7 * z) < 4.5 * z))[0]
                pts = self._outline(x + 0.7 * z, y + 0.7 * z, wd - 1.4 * z, ht - 1.4 * z, r - 0.7 * z)
                bx, by = xx.ravel()[band], yy.ravel()[band]
                pos = np.empty(band.size, np.float32)
                for k0 in range(0, band.size, 4096):      # each pixel's place along the edge, 0..1
                    dd = (bx[k0:k0 + 4096, None] - pts[None, :, 0]) ** 2 + (by[k0:k0 + 4096, None] - pts[None, :, 1]) ** 2
                    pos[k0:k0 + 4096] = dd.argmin(axis=1) / len(pts)
                dist = np.abs(d.ravel()[band] + 0.7 * z) / z
                glow = 0.95 * np.clip(1 - dist / 0.9, 0, 1) + 0.25 * np.exp(-dist / 1.3) + 0.10 * np.exp(-dist / 2.6)
                self._cache[("trail", ask)] = (band, pos, glow.astype(np.float32))
            band, pos, glow = self._cache[("trail", ask)]
            speed = {"acting": 0.55, "thinking": 0.32, "listening": 0.22, "waiting": 0.25}.get(sk, 0.3)
            self.ring_pos = (self.ring_pos + dt * speed) % 1.0
            seg = 0.16 if sk != "listening" else 0.10 + 0.25 * min(1.0, (m.get("levels") or [0.0])[-1])
            u = (pos - self.ring_pos) % 1.0
            a_ = (glow * (u < seg) * np.clip(np.minimum(u, seg - u) / (seg * 0.15), 0, 1))[:, None]
            flat = img.reshape(-1, 4)
            px = flat[band]
            px[:, :3] = np.asarray(c, np.float32) * a_ + px[:, :3] * (1 - a_)
            px[:, 3:] = a_ + px[:, 3:] * (1 - a_)
            flat[band] = px
        layout = {"size": [W, H]}
        cy = y + row / 2
        # the state icon
        ox, oy = x + 24 * z, cy
        x0, x1, y0, y1 = int(ox - 11 * z), int(ox + 11 * z), int(oy - 11 * z), int(oy + 11 * z)
        sub = img[y0:y1, x0:x1]
        sx, sy = xx[y0:y1, x0:x1], yy[y0:y1, x0:x1]
        dist = np.hypot(sx - ox, sy - oy)
        levels = m.get("levels") or [0.0]
        quiet = (0.0, 0.0, 0.0) if light else (1.0, 1.0, 1.0)
        if sk in ("listening", "guide") or sk == "idle" and max(levels[-3:]) > 0.12:
            col, al = (c, 1.0) if sk != "idle" else (quiet, 0.6)
            for k_, v in enumerate(levels[-4:]):
                hh = (3 + 11 * min(1.0, v * 1.5)) * z
                cxb = ox - 6 * z + k_ * 4 * z
                over(sub, col, cover(sdf_segment(sx, sy, cxb, oy - hh / 2, cxb, oy + hh / 2) - 1.2 * z) * al)
        elif sk in ("thinking", "acting"):
            ringd = np.abs(dist - 6.5 * z) - 1.1 * z
            over(sub, c, cover(ringd) * 0.22)
            a0 = (t * (5.2 if sk == "acting" else 3.6)) % (2 * math.pi)
            sweep = 1.6 + 0.9 * math.sin(t * 2.1)
            ang = (np.arctan2(sy - oy, sx - ox) - a0) % (2 * math.pi)
            over(sub, c, cover(ringd) * (ang < sweep))
        elif sk == "done":
            over(sub, c, cover(dist - 8 * z))
            tick = np.minimum(sdf_segment(sx, sy, ox - 3.6 * z, oy + 0.2 * z, ox - 1.0 * z, oy + 2.8 * z),
                              sdf_segment(sx, sy, ox - 1.0 * z, oy + 2.8 * z, ox + 3.8 * z, oy - 2.6 * z))
            over(sub, (1, 1, 1), cover(tick - 0.95 * z))
        elif sk == "paused":
            for dx in (-2.6, 2.6):
                over(sub, c, cover(sdf_rrect(sx, sy, ox + (dx - 1.3) * z, oy - 5 * z, 2.6 * z, 10 * z, 1.0 * z)))
        elif sk == "blocked":
            over(sub, c, cover(dist - 8 * z))
            over(sub, (1, 1, 1), cover(sdf_rrect(sx, sy, ox - 1.1 * z, oy - 4.6 * z, 2.2 * z, 5.6 * z, 1.0 * z)))
            over(sub, (1, 1, 1), cover(np.hypot(sx - ox, sy - (oy + 3.4 * z)) - 1.25 * z))
        else:
            if sk == "waiting":
                k = 0.5 + 0.5 * math.sin(t * 3.0)
                over(sub, c, cover(dist - (4.5 + 4 * k) * z) * 0.25 * (1 - k))
            over(sub, c if sk != "idle" else quiet, cover(dist - 4 * z) * (1.0 if sk != "idle" else 0.45))
        # buttons from the right: close and gear (only while the pointer is on the island), Stop, the clock
        hover = m.get("hover")
        ink = (0.07, 0.075, 0.09) if light else (1.0, 1.0, 1.0)

        def S(x0, y0, x1, y1):
            """A small part of the picture (and its pixel positions): shapes are only worked out where they are."""
            sl = (slice(max(0, int(y0) - 2), min(H, int(y1) + 3)), slice(max(0, int(x0) - 2), min(W, int(x1) + 3)))
            return img[sl], xx[sl], yy[sl]
        bx_ = x + wd - 7 * z

        def pill(name, w_, h_, fill, alpha, hv_alpha=None):
            nonlocal bx_
            px_ = bx_ - w_
            py_ = cy - h_ / 2
            hv = hover is not None and px_ <= hover[0] <= px_ + w_ and py_ <= hover[1] <= py_ + h_
            a_ = hv_alpha if hv and hv_alpha is not None else alpha
            if a_:
                im_, sx_, sy_ = S(px_, py_, px_ + w_, py_ + h_)
                over(im_, fill, cover(sdf_rrect(sx_, sy_, px_, py_, w_, h_, h_ / 2)) * a_)
            layout[name] = [int(px_), int(py_), int(w_), int(h_)]
            bx_ = px_ - 4 * z
            return px_, py_, hv
        ghost = (0.0, 0.0, 0.0) if light else (1, 1, 1)
        if hover is not None and not ask:
            px_, py_, hv = pill("close", 26 * z, 26 * z, ghost, 0.0, 0.08)
            ccx, ccy, e = px_ + 13 * z, py_ + 13 * z, 3.8 * z
            im_, sx_, sy_ = S(ccx - e - 2, ccy - e - 2, ccx + e + 2, ccy + e + 2)
            xs = np.minimum(sdf_segment(sx_, sy_, ccx - e, ccy - e, ccx + e, ccy + e), sdf_segment(sx_, sy_, ccx - e, ccy + e, ccx + e, ccy - e))
            over(im_, ink, cover(xs - 0.7 * z) * (1.0 if hv else 0.55))
            px_, py_, hv = pill("gear", 26 * z, 26 * z, ghost, 0.0, 0.08)
            gx, gy = px_ + 13 * z, py_ + 13 * z
            im_, sx_, sy_ = S(gx - 8 * z, gy - 8 * z, gx + 8 * z, gy + 8 * z)
            gd = np.hypot(sx_ - gx, sy_ - gy)
            ga = np.arctan2(sy_ - gy, sx_ - gx)
            teeth = 4.4 * z + 1.4 * z * (np.cos(ga * 8) > 0.35)
            over(im_, ink, cover(gd - teeth) * (1 - cover(gd - 2.0 * z)) * (1.0 if hv else 0.55))
        texts = []
        if m.get("busy") and not ask:
            px_, py_, hv = pill("stop", 54 * z, 26 * z, RED, 0.12 if light else 0.16, 1.0)
            texts.append((px_ + 27 * z, py_ + 13 * z, "Stop", self.f_btn, (255, 255, 255) if hv else (224, 53, 43) if light else (255, 105, 97), "mm"))
        if m.get("timer"):
            texts.append((bx_ - 4 * z, cy, m["timer"], self.f_bold, None, "rm"))
            bx_ -= 48 * z
        # words
        label_x = x + 40 * z
        if two:
            acc = tuple(int(255 * (v * 0.78 if light else min(1.0, v * 0.75 + 0.25))) for v in COLOR.get(sk, COLOR["idle"]))
            texts.append((label_x, cy - 8 * z, LABEL.get(st, st).upper(), self.f_over, acc, "lm"))
            texts.append((label_x, cy + 8 * z, self._ellipsize(self.f_text, self.sentence(m), max(0, bx_ - label_x - 6 * z)), self.f_text,
                          "heard" if m.get("heard") else None, "lm"))
        else:
            texts.append((label_x, cy, LABEL.get(st, st), self.f_bold, None, "lm"))
        yline = y + row
        if heard_h:
            texts.append((x + 16 * z, yline + heard_h / 2 - 3 * z, "“" + self._ellipsize(self.f_heard, m["heard"], wd - 40 * z) + "”", self.f_heard, "heard", "lm"))
            yline += heard_h
        if ask:
            for i, ln in enumerate(qlines):
                texts.append((x + 16 * z, yline + 4 * z + i * 19 * z, ln, self.f_q, None, "la"))
            by = y + ht - 12 * z - 30 * z
            yes_w, no_w = 78 * z, 104 * z
            yx = x + wd - 12 * z - yes_w
            nx = yx - 8 * z - no_w
            for name, px2, w2, fill, alpha, label in (("yes", yx, yes_w, BLUE, 1.0, "Do it"),
                                                       ("no", nx, no_w, ghost, 0.09, f"Cancel ({left_text(m['confirm'].get('left', ''))})".replace(" ()", ""))):
                hv = hover is not None and px2 <= hover[0] <= px2 + w2 and by <= hover[1] <= by + 30 * z
                im_, sx_, sy_ = S(px2, by, px2 + w2, by + 30 * z)
                over(im_, fill, cover(sdf_rrect(sx_, sy_, px2, by, w2, 30 * z, 15 * z)) * min(1.0, alpha * (1.6 if hv and alpha < 0.5 else 1.0)))
                layout[name] = [int(px2), int(by), int(w2), int(30 * z)]
                texts.append((px2 + w2 / 2, by + 15 * z, label, self.f_btn, (255, 255, 255) if name == "yes" else None, "mm"))
            if m["confirm"].get("hint"):
                texts.append((x + 16 * z, by + 15 * z, m["confirm"]["hint"], self.f_heard, "dim", "lm"))
        # words go on a layer of their own, kept while they do not change
        dark_ink, light_ink = (21, 24, 30), (255, 255, 255)
        colors = {None: (17, 19, 22) if light else light_ink, "dim": (112, 114, 118) if light else (162, 163, 165),
                  "heard": (130, 131, 134) if light else (133, 134, 136)}
        tkey = (W, H, tuple((round(a_), round(b_), s_, id(f_), str(c_), an) for a_, b_, s_, f_, c_, an in texts), light)
        if tkey != self._text_key:
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            dr = ImageDraw.Draw(lay)
            for tx, ty, s_, f_, c_, an in texts:
                col = c_ if isinstance(c_, tuple) else colors[c_]
                dr.text((tx, ty), s_, font=f_, fill=col + (255,), anchor=an)
            arr = np.asarray(lay, np.float32) / 255.0
            self._text, self._text_key = arr, tkey
        if tkey != getattr(self, "_text_band_key", None):
            self._text_band = np.nonzero(self._text[..., 3].ravel() > 0)[0]
            self._text_band_key = tkey
        flat, tf, band = img.reshape(-1, 4), self._text.reshape(-1, 4), self._text_band
        a_ = tf[band, 3:]
        px = flat[band]
        px[:, :3] = tf[band, :3] * a_ + px[:, :3] * (1 - a_)
        px[:, 3:] = a_ + px[:, 3:] * (1 - a_)
        flat[band] = px
        out = np.empty((H, W, 4), np.uint8)
        np.clip(img * 255 + 0.5, 0, 255, out=img)
        out[..., 0], out[..., 1], out[..., 2], out[..., 3] = img[..., 2], img[..., 1], img[..., 0], img[..., 3]
        return out, layout


def to_png(bgra: np.ndarray, path, backdrop=None):
    """For looking at a frame on any system: un-premultiplied, optionally over a backdrop picture."""
    a = bgra[..., 3:4].astype(np.float32) / 255.0
    rgb = bgra[..., [2, 1, 0]].astype(np.float32)
    if backdrop is None:
        Image.fromarray(np.dstack([np.clip(rgb / np.maximum(a, 1e-6), 0, 255), a * 255]).astype(np.uint8), "RGBA").save(path)
    else:
        bg = np.asarray(backdrop.convert("RGB").resize((bgra.shape[1], bgra.shape[0])), np.float32)
        Image.fromarray(np.clip(rgb + bg * (1 - a), 0, 255).astype(np.uint8), "RGB").save(path)
