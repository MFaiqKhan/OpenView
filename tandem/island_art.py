"""The island drawn without GTK: numpy for every shape, Pillow for the words. Used on Windows (overlay_tk.py) and the Mac (overlay_mac.py).

The same island as in overlay.py (cairo), from the same colours, eye and signs: one flat dark or light body with an edge and a soft
shadow, the eye, one line of words (two at most), Stop, and a second row with the small controls while the pointer is on it. Shapes are
drawn from signed distances (how far each pixel is from the edge), which gives smooth edges without any supersampling. The result is a
premultiplied BGRA picture (per-pixel transparency: clicks pass through where it is transparent), plus
where each button is.

Shown: what the island shows, worked out from the messages by the same rules as in overlay.py. IslandArt: the picture of it.
Nothing here needs Windows, so it is tested and looked at on Linux too."""
from __future__ import annotations

import math
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .overlay import HOLDING, LABEL, NARROW, REST, SIGN, STAYS, WIDE, blink, colours, eye, human, left_text, question_parts, rgb, signs

FACES = {400: ["segoeui.ttf", "arial.ttf", "tahoma.ttf", "Arial.ttf", "NotoSans-Regular.ttf", "DejaVuSans.ttf"],
         600: ["seguisb.ttf", "segoeuib.ttf", "arialbd.ttf", "tahomabd.ttf", "Arial Bold.ttf", "NotoSans-SemiBold.ttf", "NotoSans-Bold.ttf", "DejaVuSans-Bold.ttf"]}


def load_font(size: int, weight: int = 400):
    if sys.platform == "darwin":
        try:                                  # the Mac's own letters: one file that holds every weight
            f = ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", size)
            f.set_variation_by_name("Semibold" if weight > 500 else "Regular")
            return f
        except (OSError, ValueError, AttributeError):
            pass
    for n in FACES[weight]:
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


def sdf_line(xx, yy, points):
    d = None
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        s = sdf_segment(xx, yy, ax, ay, bx, by)
        d = s if d is None else np.minimum(d, s)
    return d


def cover(d):
    """Pixel coverage of a shape from its signed distance (smooth, one pixel wide edge)."""
    return np.clip(0.5 - d, 0.0, 1.0)


def over(dst, colour, a):
    """Paint a colour with alpha a over a premultiplied RGBA picture (in place)."""
    a = a[..., None] if np.ndim(a) else a
    dst[..., :3] = np.asarray(colour, dtype=np.float32) * a + dst[..., :3] * (1 - a)
    dst[..., 3:] = a + dst[..., 3:] * (1 - a)


class Shown:
    """What the island shows now. Messages in, words and buttons out; step() does what time does (back to the eye alone, "Thinking")."""

    def __init__(self):
        self.state, self.words, self.rest, self.open, self.compact, self.busy = "idle", "", True, False, False, False
        self.mic: bool | None = None
        self.levels = [0.0] * 3
        self.timer = self.confirm = None
        self.can_undo, self.changes, self.sees, self.keys = False, "Changes", "", {}
        self.offered = 0.0             # until when "3 changes" and Undo stay without the pointer
        self.rest_at = self.think_at = None

    def tell(self, text):
        self.words = " ".join((text or "").split())

    def turn(self, d, now):
        st, text = d["state"], str(d.get("text") or "")
        was, self.state = self.state, "waiting" if self.confirm else st
        self.rest_at = self.think_at = None
        self.compact = st == "paused" and HOLDING in text
        if self.compact:
            text = "You have the mouse. I go on when you let go."
        elif st == "acting":
            text = human(text)
        if text:
            self.tell(text)
        elif st == "listening":
            self.tell("Listening")
        elif st == "idle" or st != was and not self.words:
            self.tell(LABEL.get(st, st))
        elif st == "thinking":
            self.think_at = now + 2.5
        self.rest = st == "idle" and not text and not self.open
        if st == "idle" and text or st in ("done", "blocked") and not self.busy:
            self.rest_at = now + max(REST if st == "idle" else STAYS, len(text) / 14)
        elif self.compact:
            self.rest_at = now + 2.5

    def handle(self, d, now=None):
        now = time.time() if now is None else now
        if "busy" in d:
            self.busy = bool(d["busy"])
        if "state" in d:
            self.turn(d, now)
        if "can_undo" in d:
            self.can_undo, n = bool(d["can_undo"]), int(d.get("changes") or 0)
            self.changes = f"{n:,} change{'s' * (n != 1)}" if n else "Changes"
            self.offered = now + STAYS + 48 if self.can_undo else 0.0
        if "level" in d:
            self.levels = self.levels[1:] + [min(1.0, max(0.0, float(d["level"])))]
        if "mic" in d:
            self.mic = d["mic"]
            self.levels = [0.0] * 3
        if "sees" in d:
            self.sees = d["sees"] or ""
        for k, form in (("heard", "“{}”"), ("say", "{}")):
            if d.get(k):
                self.rest = False
                self.tell(form.format(d[k]))
                if self.state == "idle" or k == "say" and self.state in ("done", "blocked"):     # also after a task: its own time may be over in a moment
                    self.rest_at = now + max(REST if self.state == "idle" else STAYS, len(str(d[k])) / 14)
        if "timer" in d:
            self.timer = d["timer"]
        if "keys" in d:
            self.keys = d["keys"] or {}
        if "confirm" in d:
            c = d["confirm"]
            head, more = question_parts(c["text"])
            self.confirm = {"id": c["id"], "until": now + c.get("seconds", 15), "question": head, "reason": more, "spoken": "say “yes”" in c["text"],
                            "yes": c.get("yes") or "Do it", "no": c.get("no") or "Don't"}
            self.state, self.rest, self.compact = "waiting", False, False
        if "confirm_done" in d and self.confirm and self.confirm["id"] == d["confirm_done"]:
            self.asked()

    def asked(self):
        self.confirm = None
        if self.state == "waiting":
            self.state = "thinking" if self.busy else "idle"
            self.rest = self.state == "idle" and not self.open

    def point(self, on: bool):
        """The pointer came onto the island, or left it."""
        if on == self.open:
            return
        self.open = on
        if on:
            self.rest = False
            self.words = self.words or "Ready"
        elif self.state == "idle" or self.compact:
            self.rest = True

    def step(self, now):
        if self.think_at and now >= self.think_at:
            self.think_at = None
            self.tell("Thinking")
        if self.rest_at and now >= self.rest_at and not self.confirm:
            if self.open:
                self.rest_at = now + 1.0
            else:
                self.rest_at, self.rest = None, True
                if self.state in ("done", "blocked"):
                    self.state = "idle"
                    self.tell("Ready")

    def info(self) -> str:
        return self.sees or ("Microphone off. You can type." if self.mic is False else "Say “OpenView, …” or type." if self.mic else "Type what you need.")

    def sign(self) -> str:
        return "waiting" if self.confirm else "listening" if self.state == "idle" and self.mic is not False and max(self.levels) > 0.12 else self.state

    def offers(self, now) -> bool:
        return self.can_undo and not self.busy and not self.confirm and (self.open or now < self.offered)

    def clock(self, now) -> str:
        left = max(0, int(self.timer["until"] - now + 0.999)) if self.timer else 0
        return (f"{left // 3600}:{left // 60 % 60:02d}:{left % 60:02d}" if left >= 3600 else f"{left // 60}:{left % 60:02d}") if self.timer else ""

    def moves(self, still: bool, t: float) -> bool:
        """Does the eye move by itself now? If not, the island need not be drawn again (the seconds of a clock: a few times a second)."""
        return not still and (self.sign() in ("thinking", "listening", "waiting") or blink(t) < 1.0)


class IslandArt:
    """Keeps the short movements (the width, the words fading in) between frames."""

    def __init__(self, z: float = 1.0):
        self.z = z
        self.pad = round(16 * z)
        self.f = {(s, w): load_font(round(s * z), w) for s, w in ((14, 600), (13, 600), (13, 400), (12, 400))}
        self.width = self.goal = self.start = float(NARROW * z)
        self.since = self.words_at = 0.0
        self.words = None
        self.t0 = time.time()
        self._cache: dict = {}
        self._grid = (None, None)
        self._letters: dict = {}
        self.moving = False            # is it still growing, or are its words still coming in?

    # ---------- measuring ----------
    def tw(self, font, text) -> float:
        return font.getlength(text) if text else 0.0

    def cut(self, font, text, room) -> str:
        if self.tw(font, text) <= room:
            return text
        while text and self.tw(font, text + "…") > room:
            text = text[:-1]
        return text.rstrip() + "…"

    def wrap(self, font, text, room, most=9) -> list[str]:
        out = []
        for para in text.split("\n"):
            cur = ""
            for w in para.split():
                while self.tw(font, w) > room:          # one endless word (an address): broken where the line ends
                    k = max(1, next((i for i in range(len(w), 0, -1) if self.tw(font, w[:i]) <= room), 1))
                    if cur:
                        out.append(cur)
                    out.append(w[:k])
                    cur, w = "", w[k:]
                t = (cur + " " + w).strip()
                if self.tw(font, t) <= room or not cur:
                    cur = t
                else:
                    out.append(cur)
                    cur = w
            out.append(cur)
        if len(out) > most:
            out = [*out[:most - 1], self.cut(font, out[most - 1] + " " + out[most], room)]
        return out

    def two(self, font, text, room) -> list[str]:
        """One line, or two of about the same length."""
        if self.tw(font, text) <= room:
            return [text]
        for part in (0.62, 0.72, 0.84):
            lines = self.wrap(font, text, room * part)
            if len(lines) <= 2:
                return lines
        return self.wrap(font, text, room, 2)

    # ---------- drawing ----------
    def frame(self, m: Shown, theme: str = "dark", more: bool = False, still: bool = False, hover=None, now: float | None = None):
        """hover: where the pointer is inside the picture, or None. Returns (BGRA uint8 premultiplied, layout {name: [x, y, w, h]} in picture pixels)."""
        z, P, f, c = self.z, self.pad, self.f, colours(theme, more)
        now = time.time() if now is None else now
        t, ask, pad = now - self.t0, m.confirm, 8 * z
        bold, body, small = f[14, 600], f[13, 400], f[12, 400]
        layout: dict = {}
        # what stands in the top row, from the right: Stop, or what the last task changed
        right = []
        if m.busy:
            right.append(("stop", "Stop", c["stop"], c["stop_on"], c["stop_text"]))
        if m.offers(now):
            right += [("undo", "Undo", c["button"], c["button_on"], c["button_text"]), ("changes", m.changes, c["button"], c["button_on"], c["button_text"])]
        wide_of = lambda s, side=12: self.tw(f[13, 600], s) + 2 * side * z           # noqa: E731
        clock = m.clock(now)
        clock_w = self.tw(bold, "".join("0" if ch.isdigit() else ch for ch in clock)) if clock else 0          # always the same room: in Windows' font a 1 is narrower, and the island would change its width every second
        room = WIDE * z - (2 * pad + 28 * z) - sum(wide_of(b[1]) + pad for b in right) - (self.tw(bold, "00:00") + pad if clock else 0) - pad - 6 * z
        lines = [] if m.rest or ask or not m.words else self.two(bold, m.words, room)
        if (key := tuple(lines)) != self.words:
            self.words, self.words_at = key, now
        lh, bh, sh = round(19 * z), round(18 * z), round(16 * z)
        q = self.wrap(bold, ask["question"], WIDE * z - (2 * pad + 28 * z) - pad - (wide_of("Stop") + pad if m.busy else 0) - (clock_w + pad if clock else 0), 4) if ask else []
        why = self.wrap(body, ask["reason"], WIDE * z - 2 * pad - 36 * z, 12) if ask and ask["reason"] else []
        info = m.info() if m.open and not ask else ""
        # how wide, how high
        want = 2 * pad + 28 * z + sum(wide_of(b[1]) + pad for b in right) + (clock_w + pad if clock else 0)
        if lines:
            want += max(self.tw(bold, s) for s in lines) + pad + 6 * z
        if info:
            want = max(want, 2 * pad + 6 * z + self.tw(small, info) + 4 * 30 * z + 8 * z)
        want = max(NARROW * z, min(WIDE * z, WIDE * z if ask else want))
        if want != self.goal:
            self.goal, self.start, self.since = want, self.width, now
        k = 1.0 if still else min(1.0, (now - self.since) / 0.18)
        self.width = self.start + (self.goal - self.start) * (1 - (1 - k) ** 3)
        wd = int(round(self.width))
        top = max(round(32 * z), len(lines or q) * lh + round(8 * z))
        ht = top + round(8 * z)
        if why:
            ht += round(6 * z) + len(why) * bh
        if ask:
            ht += round(6 * z) + round(38 * z)
        if info:
            ht += round(6 * z) + round(28 * z)
        W, H, x, y = wd + 2 * P, ht + 2 * P, P, P
        if self._grid[0] != (W, H):
            self._grid = ((W, H), np.mgrid[0:H, 0:W].astype(np.float32) + 0.5)
            self._cache = {}
        yy, xx = self._grid[1]
        r = min(20 * z, ht / 2)
        if (look := (theme, more)) not in self._cache:      # shadow, body and edge: once per size and look
            base = np.zeros((H, W, 4), np.float32)
            d = sdf_rrect(xx, yy, x, y, wd, ht, r)
            inside = cover(d)
            ds = sdf_rrect(xx, yy, x, y + 4 * z, wd, ht, r)
            over(base, (0, 0, 0), 0.16 * np.clip(1 - ds / (9 * z), 0, 1) ** 2)
            over(base, rgb(c["body"]), inside)
            over(base, rgb(c["line"]), np.clip(1 - np.abs(d + 0.5) / 1.0, 0, 1))
            self._cache[look] = (base, inside)
        base, inside = self._cache[look]
        img = base.copy()

        def part(x0, y0, x1, y1):
            """A small part of the picture and its pixel positions: shapes are only worked out where they are."""
            sl = (slice(max(0, int(y0) - 2), min(H, int(y1) + 3)), slice(max(0, int(x0) - 2), min(W, int(x1) + 3)))
            return img[sl], xx[sl], yy[sl]

        def drawing(shapes, cx, cy, half, paint):
            """Lines and dots given in a box around (0, 0)."""
            im_, sx, sy = part(cx - half * z, cy - half * z, cx + half * z, cy + half * z)
            for kind, *a in shapes:
                if kind == "dot":
                    d_ = np.hypot(sx - (cx + a[0] * z), sy - (cy + a[1] * z)) - a[2] * z
                else:
                    d_ = sdf_line(sx, sy, [(cx + px_ * z, cy + py_ * z) for px_, py_ in a[1]]) - a[0] * z / 2
                over(im_, paint(kind), cover(d_))

        def button(name, text, bx, by, bw, bh_, fill, fill_on, ink):
            on = hover is not None and bx <= hover[0] <= bx + bw and by <= hover[1] <= by + bh_
            im_, sx, sy = part(bx, by, bx + bw, by + bh_)
            over(im_, rgb(fill_on if on else fill), cover(sdf_rrect(sx, sy, bx, by, bw, bh_, 8 * z)))
            layout[name] = [int(bx), int(by), int(bw), int(bh_)]
            texts.append((bx + bw / 2, by + bh_ / 2, text, f[13, 600], ink, "mm", 1.0))

        texts: list[tuple] = []
        if m.timer and not ask:                   # the time used so far: a thin line along the bottom
            used = min(1.0, max(0.0, 1 - (m.timer["until"] - now) / max(1.0, m.timer.get("total") or 1.0)))
            sl = (slice(int(y + ht - 3 * z), y + ht), slice(x, int(x + wd * used)))
            over(img[sl], rgb(c["act"]), inside[sl])
        cy, st = y + 4 * z + top / 2, m.sign()
        tint = rgb(c[SIGN.get(st, "text" if st != "idle" or m.mic is not False else "soft")])
        ex = x + pad + 14 * z
        drawing(eye(st, t, m.levels, (0.0, 0.0), still, m.mic), ex, cy, 15, lambda kind: rgb(c["on_sign"]) if kind == "cut" else tint)
        layout["eye"] = [int(ex - 14 * z), int(cy - 16 * z), int(28 * z), int(32 * z)]
        bx = x + wd - pad
        for name, text, fill, fill_on, ink in right:
            bw = wide_of(text)
            if bx - bw < x + pad + 28 * z:        # the island is still growing
                break
            button(name, text, bx - bw, cy - 14 * z, bw, 28 * z, fill, fill_on, ink)
            bx -= bw + pad
        if clock:
            texts.append((bx, cy, clock, bold, c["text"], "rm", 1.0))
            bx -= clock_w + pad
        left, fresh = x + pad + 36 * z, 1.0 if still else min(1.0, (now - self.words_at) / 0.10)
        for i, s in enumerate(lines or q):
            texts.append((left, cy + (i - (len(lines or q) - 1) / 2) * lh, s, bold, c["text"], "lm", 1.0 if ask else fresh))
        below = y + 4 * z + top
        if why:
            below += 6 * z
            for i, s in enumerate(why):
                texts.append((left, below + (i + 0.5) * bh, s, body, c["soft"], "lm", 1.0))
            below += len(why) * bh
        if ask:
            below += 6 * z
            tl = left_text(max(1, int(ask["until"] - now) + 1))
            keys = m.keys
            hint = [f"{tl if ':' in tl else tl + ' s'} left." + (" You can also say yes or no." if ask["spoken"] else "")]
            if keys.get("yes") and keys.get("no"):
                hint.append(f"{keys['yes']}: yes, {keys['no']}: no")
            yw, nw = wide_of(ask["yes"], 18), wide_of(ask["no"], 18)
            yx = x + wd - pad - yw
            button("yes", ask["yes"], yx, below + 3 * z, yw, 28 * z, c["yes"], c["yes_on"], c["yes_text"])
            button("no", ask["no"], yx - pad - nw, below + 3 * z, nw, 28 * z, c["button"], c["button_on"], c["button_text"])
            space = yx - pad - nw - pad - left
            for i, s in enumerate(hint):
                texts.append((left, below + 17 * z + (i - (len(hint) - 1) / 2) * sh, self.cut(small, s, space), small, c["soft"], "lm", 1.0))
        elif info and k >= 0.6:
            below += 6 * z
            bx = x + wd - pad
            for name, kind in (("close", "close"), ("gear", "settings"), ("type", "keys"), *((("mic", "mic" if m.mic else "mic-off"),) if m.mic is not None else ())):
                bx -= 28 * z
                on = hover is not None and bx <= hover[0] <= bx + 28 * z and below <= hover[1] <= below + 28 * z
                if on:
                    im_, sx, sy = part(bx, below, bx + 28 * z, below + 28 * z)
                    over(im_, rgb(c["button"]), cover(sdf_rrect(sx, sy, bx, below, 28 * z, 28 * z, 8 * z)))
                drawing([("line", 1.6, line) for line in signs(kind)], bx + 14 * z, below + 14 * z, 10, lambda _k, on=on: rgb(c["text" if on else "soft"]))
                layout[name] = [int(bx), int(below), int(28 * z), int(28 * z)]
                bx -= 2 * z
            texts.append((x + pad + 6 * z, below + 14 * z, self.cut(small, info, bx - x - pad - 6 * z), small, c["soft"], "lm", 1.0))
        self.write(img, texts, x, y, wd, ht)
        layout.update(size=[W, H], info=info, text="" if m.rest else m.words, question=ask["question"] if ask else "", reason=ask["reason"] if ask else "",
                      yes_text=ask["yes"] if ask else "", no_text=ask["no"] if ask else "", state=st, clock_text=clock, mic_on=m.mic, changes_text=m.changes)
        out = np.empty((H, W, 4), np.uint8)
        np.clip(img * 255 + 0.5, 0, 255, out=img)
        out[..., 0], out[..., 1], out[..., 2], out[..., 3] = img[..., 2], img[..., 1], img[..., 0], img[..., 3]
        self.moving = k < 1.0 or fresh < 1.0
        return out, layout

    def write(self, img, texts, x, y, wd, ht):
        """The words, one small picture each, kept while they are used; they never go past the island's edge."""
        H, W = img.shape[:2]
        used = {}
        for tx, ty, s, font, colour, anchor, alpha in texts:
            if not s:
                continue
            key = (s, id(font), anchor[0])
            if key not in self._letters:
                l_, t_, r_, b_ = font.getbbox(s, anchor="lm")
                pic = Image.new("L", (int(r_ - min(0, l_)) + 3, int(b_ - t_) + 3), 0)
                ImageDraw.Draw(pic).text((1 - min(0, l_), 1 - t_), s, font=font, fill=255, anchor="lm")
                self._letters[key] = (np.asarray(pic, np.float32) / 255.0, 1 - min(0, l_), 1 - t_)
            used[key] = self._letters[key]
            a, ax, ay = used[key]
            w_ = self.tw(font, s)
            x0 = int(round(tx - ax - (w_ if anchor[0] == "r" else w_ / 2 if anchor[0] == "m" else 0)))
            y0 = int(round(ty - ay))
            xa, xb, ya, yb = max(x0, x), min(x0 + a.shape[1], x + wd), max(y0, y), min(y0 + a.shape[0], y + ht)
            if xa < xb and ya < yb:
                over(img[ya:yb, xa:xb], rgb(colour), a[ya - y0:yb - y0, xa - x0:xb - x0] * alpha)
        self._letters = used
