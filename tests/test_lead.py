"""Things that keep moving: followed through what the screen showed while the model was thinking, and aimed ahead of (lead.py,
aim.py), and listed buttons whose place a browser does not keep up to date or that something covers (aim.belied, a11y_linux.lands).
Drawn pictures and stand-ins here; real browsers are in bench/moving_targets.py, bench/chrome_ask.py and tests/moving_page.py."""
import math
import os
import sys
import time
import unittest
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from fakes import FakeBackend, el
from tandem import aim, follow, lead
from tandem.agent import Agent, Options

W, H = 1000, 640
FONT = ImageFont.load_default(16)
WORDS = "Amber Blue Cedar Dawn Ember Fern Gold Hazel Iris Jade Koral Lime Moss Nova Opal Pearl Quartz Rose Sage Teal".split()


def card(name, i):
    im = Image.new("L", (210, 150), 255)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 209, 149), outline=180)
    d.text((12, 12), name + " lamp", 20, FONT)
    d.text((12, 45), f"{19 + i * 37 % 80}.90", 20, FONT)
    d.rectangle((12, 103, 122, 137), 90)
    d.text((50, 110), "Buy", 255, FONT)
    return np.array(im)


def row(name, i):
    im = Image.new("L", (700, 56), 255)
    d = ImageDraw.Draw(im)
    d.line((0, 55, 700, 55), 200)
    d.text((14, 14), name + " lamp", 20, FONT)
    d.text((160, 14), f"{19 + i * 37 % 80}.90", 20, FONT)
    d.rectangle((576, 11, 686, 45), 90)
    d.text((605, 18), "Follow", 255, FONT)
    return np.array(im)


CARDS = [card(n, i) for i, n in enumerate(WORDS)]
ROWS = [row(n, i) for i, n in enumerate(WORDS)] + [row("New " + n, i + 3) for i, n in enumerate(WORDS)]


def paste(g, a, x, y):
    x, y = round(x), round(y)
    l, t, r, b = max(0, x), max(0, y), min(W, x + a.shape[1]), min(H, y + a.shape[0])
    if r > l and b > t:
        g[t:b, l:r] = a[t - y:b - y, l - x:r - x]


def desk():
    im = Image.new("L", (W, H), 250)
    ImageDraw.Draw(im).text((20, 20), "Things that stand still", 30, FONT)
    return np.array(im)


def strip(v, t):
    """Cards with the same button slide to the left. (the picture, where the button of card k is)"""
    g = desk()
    for k, a in enumerate(CARDS):
        paste(g, a, 40 + k * 230 - v * t, 200)
    return g, lambda k: (40 + k * 230 - v * t + 67, 320)


def feed(v, t, new=()):
    """Lines go up, and at the times in `new` one more is put in above the ones that can be seen."""
    g, order, came = desk(), list(range(len(WORDS))), [n for n in new if t >= n]
    for i, n in enumerate(came):
        order.insert(int(v * n) // 56 + 1, len(WORDS) + i)
    for q, i in enumerate(order):
        y = 60 + q * 56 - v * t
        if y > 3:
            paste(g, ROWS[i], 60, y)
    return g, lambda k: (60 + 631, 60 + order.index(k) * 56 - v * t + 28)


def alone(v, t):
    """One card crosses a page of others that stand still."""
    g = desk()
    for k in range(4):
        paste(g, CARDS[k + 1], 20 + k * 240, 60)
        paste(g, CARDS[k + 5], 20 + k * 240, 460)
    x, y = 40 + 0.8 * v * t, 80 + 0.6 * v * t
    paste(g, CARDS[0], x, y)
    return g, lambda k: (x + 67, y + 120)


def crossing(v, t):
    """One card slides along a row of others that stand still, right over their buttons."""
    g = desk()
    for k in range(4):
        paste(g, CARDS[k + 1], 20 + k * 240, 300)
    x = 30 + v * t
    paste(g, CARDS[0], x, 296)
    return g, lambda k: (x + 67, 416)


def framed(v, t):
    """Cards slide to the left in a frame between two bars that stand still."""
    s, where = strip(v, t)
    g = desk()
    for x in (40, 780):
        for i in range(8):
            ImageDraw.Draw(im := Image.fromarray(g)).text((x, 130 + 40 * i), f"Menu {WORDS[i + x // 80]}", 60, FONT)
            g = np.array(im)
    g[190:360, 290:750] = s[190:360, 290:750]
    return g, where


def went(scene, k, v, seconds=0.9, fps=30, **kw):
    """(where the replay ends, where it is really) in full pixels."""
    g, where = scene(v, 0, **kw)
    x, y = where(k)
    shots = []
    for i in range(1, int(seconds * fps) + 1):
        h, then = scene(v, i / fps, **kw)
        shots.append((i / fps, lead.shrink(h)))
    track = lead.replay(lead.shrink(g), shots, (x - 0.5) / 2, (y - 0.5) / 2, 0.0)
    return track and (2 * track[-1][1] + 0.5, 2 * track[-1][2] + 0.5), then(k)


class ReplayTest(unittest.TestCase):
    def right(self, scene, k, v, **kw):
        got, want = went(scene, k, v, **kw)
        self.assertIsNotNone(got, (scene.__name__, k, v))
        self.assertLess(math.dist(got, want), 4, (scene.__name__, k, v, got, want))

    def test_the_right_one_of_many_equal_buttons(self):
        for v, k in ((60, 1), (240, 2), (700, 3)):
            self.right(strip, k, v)

    def test_new_lines_come_in_between(self):
        for v in (60, 240):
            self.right(feed, 7, v, new=(0.25, 0.6))

    def test_one_thing_crosses_a_still_page(self):
        for v in (120, 500):
            self.right(alone, 0, v)

    def test_another_page_is_not_followed(self):
        x, y = strip(0, 0)[1](2)
        rnd = np.random.default_rng(3)
        other = [(0.1 * i, lead.shrink(np.repeat(np.repeat(rnd.integers(0, 255, (H // 8, W // 8), dtype=np.uint8), 8, 0), 8, 1))) for i in (1, 2, 3)]
        self.assertIsNone(lead.replay(lead.shrink(strip(0, 0)[0]), other, x / 2, y / 2, 0.0))

    def test_what_slides_out_of_a_frame(self):
        """The cards slide in a frame in the middle of the page. Those that went behind its edge did not become other cards."""
        for k, v, t in ((2, 240, 0.4), (2, 240, 0.8), (1, -240, 0.9)):
            (g, a), (now, b) = framed(v, 0), framed(v, t)
            shots = [(i / 30, lead.shrink(framed(v, i / 30)[0])) for i in range(1, round(t * 30) + 1)]
            track = lead.replay(lead.shrink(g), shots, (a(k)[0] - 0.5) / 2, (a(k)[1] - 0.5) / 2, 0.0)
            self.assertIsNotNone(track, k)
            self.assertLess(math.dist((2 * track[-1][1] + 0.5, 2 * track[-1][2] + 0.5), b(k)), 4, k)
            was, new = aim.Still(g), aim.Still(now)
            self.assertTrue(lead.kept(was, new, *a(k), *b(k)), k)
            for other in range(len(CARDS)):
                if other != k and 360 < b(other)[0] < 740:
                    self.assertFalse(lead.kept(was, new, *a(k), *b(other)), (k, other))

    def test_a_card_on_its_way_is_none_of_those_that_stand(self):
        """The second look, in full size: the same button, but it stood there before."""
        for v, t in ((120, 0.4), (240, 0.9), (500, 0.3)):
            (g, a), (now, b) = alone(v, 0), alone(v, t)
            was, new = aim.Still(g), aim.Still(now)
            self.assertTrue(lead.kept(was, new, *a(0), *b(0)), (v, t))
            for k in range(4):
                self.assertFalse(lead.kept(was, new, *a(0), 20 + k * 240 + 67, 460 + 120), (v, t, k))

    def test_what_left_the_picture_is_not_the_next_one(self):
        for v, k in ((240, 1), (480, 2)):
            for seconds in (1.6, 2.0, 2.4):
                got, want = went(strip, k, v, seconds)
                self.assertLess(want[0], -20)
                self.assertTrue(got is None or got[0] < 60, (v, k, seconds, got, want))

    def test_a_thing_on_its_way_is_not_what_stood_there_before(self):
        """It slides over others with just the same button: those have been where they are all the time."""
        for v in (150, 300, 600):
            for seconds in (0.5, 0.8, 1.1):
                got, want = went(crossing, 0, v, seconds)
                self.assertTrue(got is None or math.dist(got, want) < 4, (v, seconds, got, want))

    def test_another_card_in_its_place_is_not_it(self):
        """The strip jumps by one card: the button stands where it stood, but it belongs to another lamp now."""
        g, where = strip(230, 0)
        x, y = where(2)
        shots = [(0.1 * i, lead.shrink(strip(230, 1.0)[0])) for i in (1, 2, 3)]
        track = lead.replay(lead.shrink(g), shots, x / 2, y / 2, 0.0)
        self.assertTrue(track is None or abs(2 * track[-1][1] - (x - 230)) < 4, track and track[-1])


    def test_a_line_that_goes_away_is_not_the_next_one(self):
        """Its line is taken out, at once or folded up bit by bit: the next line with the same button stands in its place then."""
        def without(k, gone):
            g, order = desk(), list(range(len(WORDS)))
            y = 60
            for i in order:
                a = ROWS[i][:round(56 * (1 - gone))] if i == k else ROWS[i]
                if len(a) and y < H:
                    paste(g, a, 60, y)
                y += len(a)
            return g
        for k in (2, 5):
            for steps in ([1.0] * 4, [0.15, 0.3, 0.5, 0.7, 0.9, 1.0, 1.0]):
                b = Live(lambda v, t: (without(k, 1.0), None), 0)
                was = aim.Still(without(k, 0), ts=b.memory.begin)
                for i, q in enumerate(steps):
                    b.memory.add(was.ts + 0.05 * (i + 1), lambda: lead.shrink(without(k, q)))
                b.still = lambda fresh=False: aim.Still(without(k, 1.0), ts=was.ts + 0.05 * len(steps))
                self.assertIsNone(aim._by_film(b, was, 691, 88 + 56 * k, (W, H)), (k, steps))
                self.assertEqual(aim.check(b, was, 691, 88 + 56 * k, wait=0.3).say, "changed", (k, steps))


class CutTest(unittest.TestCase):
    """The film only tells what two pictures cannot if it shows the way: not if a line was swapped for the next one from one picture to the other."""

    def film(self, pictures, x, y):
        return lead.replay(lead.shrink(pictures[0]), [(0.04 * (i + 1), lead.shrink(g)) for i, g in enumerate(pictures[1:])], (x - 0.5) / 2, (y - 0.5) / 2, 0.0)

    def test_a_way_that_was_seen(self):
        for scene, k, v in ((strip, 1, 60), (strip, 2, 240), (strip, 3, 700), (feed, 7, 60), (feed, 7, 240), (alone, 0, 120), (alone, 0, 500), (crossing, 0, 150)):
            track = self.film([scene(v, 0.04 * i)[0] for i in range(20)], *scene(v, 0)[1](k))
            self.assertTrue(track is not None and len(track) > 5 and not track.cut, (scene.__name__, k, v, track and track.cut))

    def test_a_line_was_swapped_for_another(self):
        def lines(*names):
            g = desk()
            for i, n in enumerate(names):
                paste(g, ROWS[n], 60, 60 + 56 * i)
            return g
        old, new = lines(0, 1, 2, 3, 4, 5, 6, 7), lines(0, 1, 2, 4, 5, 6, 7, 8)
        for pictures in ([old, new], [old, old, new, new], [old] * 6 + [new] * 3):
            track = self.film(pictures, 691, 60 + 56 * 3 + 28)
            self.assertTrue(track is None or track.cut, len(pictures))

    def test_it_is_not_asked_then(self):
        """Two pictures say where the line went, and a film with nothing but that jump in it must not say otherwise, nor help out."""
        g, now = feed(0, 0)[0], feed(0, 1, new=(0.5,))[0]        # one more line at the top: every button looks the same as before
        b = Live(lambda v, t: (now, None), 0)
        was = aim.Still(g, ts=b.memory.begin)
        b.memory.add(was.ts + 0.05, lambda: lead.shrink(now))
        b.still = lambda fresh=False: aim.Still(now, ts=was.ts + 0.05)
        for k in (2, 4, 6):
            f = aim.check(b, was, 691, 88 + 56 * k, wait=0.2)
            self.assertIn((f.say, round(f.y)), (("moved", 88 + 56 * (k + 1)), ("changed", 88 + 56 * k)), (k, f))
        self.assertEqual(sum(aim.check(b, was, 691, 88 + 56 * k, wait=0.2).say == "moved" for k in (2, 4, 6)), 3)


class WayTest(unittest.TestCase):
    def test_pictures_in_a_bunch_say_nothing(self):
        self.assertEqual(lead.way([(0.0, 10.0, 5.0), (0.004, 16.0, 5.0)], 0.12), (16.0, 5.0, 0.0, 0.0))

    def test_straight_ahead(self):
        x, y, speed, off = lead.way([(t, 100 + 400 * t, 50.0) for t in np.arange(0, 0.5, 0.033)], 0.6)
        self.assertLess(abs(x - 340) + abs(y - 50) + abs(speed - 400) + off, 1)

    def test_it_just_turned_around(self):
        track = [(t, 100 + 400 * t if t < 0.4 else 260 - 400 * (t - 0.4), 50.0) for t in np.arange(0, 0.61, 0.033)]
        self.assertLess(abs(lead.way(track, 0.7)[0] - 140), 12)

    def test_around_a_circle(self):
        place = lambda t: (300 + 200 * math.cos(1.2 * t), 300 + 200 * math.sin(1.2 * t))  # noqa: E731
        x, y, _, _ = lead.way([(t, *place(t)) for t in np.arange(0, 1.0, 0.033)], 1.08)
        self.assertLess(math.dist((x, y), place(1.08)), 9)


def swing(v, t, m=300):
    """Three cards slide to the left and back again, m pixels each way."""
    g, d = desk(), v * t % (2 * m)
    d = d if d < m else 2 * m - d
    for k, a in enumerate(CARDS[:3]):
        paste(g, a, 320 + k * 230 - d, 200)
    return g, lambda k: (320 + k * 230 - d + 67, 320)


class BeforeTest(unittest.TestCase):
    """A way that was seen before tells what comes next."""
    @staticmethod
    def film(place, seconds):          # as replay() gives it: every 45 ms, to a pixel
        return [(float(t), *(float(round(v)) for v in place(t))) for t in np.arange(0, seconds, 0.045)]

    def test_it_turns_at_the_same_wall(self):
        place = lambda t: (400 - abs(480 * t % 600 - 300), 50.0)  # noqa: E731
        for turn in (2.5, 3.125):
            t = turn - 0.06
            track, at = self.film(place, t), t + 0.14
            self.assertGreater(math.dist(lead.way(track, at)[:2], place(at)), 50)         # straight on it would be far away
            self.assertLess(math.dist(lead.ahead(track, at)[:2], place(at)), 12)
        self.assertIsNone(lead.before(self.film(place, 0.5), 0.6)[0])                     # it was not there yet

    def test_each_direction_by_itself(self):
        """It bounces around a box: it never was at this very place, but it turned at this wall."""
        saw = lambda d, m: m - abs(d % (2 * m) - m)  # noqa: E731
        place = lambda t: (saw(384 * t, 2000), 20 + saw(288 * t, 300))  # noqa: E731
        t = 300 * 3 / 288 - 0.05
        track, at = self.film(place, t), t + 0.14
        u, v = lead.before(track, at)
        self.assertIsNone(u)
        self.assertLess(abs(v - place(at)[1]), 9)
        self.assertIsNone(lead.ahead(track, at))                                          # just before the turn: not now

    def test_around_a_circle_again(self):
        place = lambda t: (500 + 150 * math.cos(3.2 * t), 300 + 150 * math.sin(3.2 * t))  # noqa: E731
        for t in np.arange(2.4, 4.4, 0.17):
            self.assertLess(math.dist(lead.ahead(self.film(place, t), t + 0.14)[:2], place(t + 0.14)), 10, t)

    def test_what_happened_only_once_is_no_rule(self):
        """It stopped here a while ago. Now it goes on, and its last places say so."""
        place = lambda t: (300 * min(t, 1) if t < 2 else 300 * (3 - t) if t < 3 else 300 * (t - 3), 50.0)  # noqa: E731
        track = self.film(place, 4.3)
        self.assertLess(math.dist(lead.ahead(track, 4.4)[:2], place(4.4)), 6)

    def test_it_is_clicked_where_it_turns(self):
        """In real time. A computer that is short of time says no every time (which is right), so there are three tries. A wrong place fails at once."""
        for _ in range(3):
            said = [f.say for f in self.clicks_at_the_turns()]
            if said.count("moves") > 1:
                return
        if os.environ.get("CI"):
            self.skipTest(f"this shared computer is too slow for it: {said}")
        self.fail(said)

    def clicks_at_the_turns(self):
        b = Live(swing, 480)
        was = b.still()
        x, y = swing(480, was.ts - b.t0)[1](1)
        b.thinks(2.6)
        said = []
        for turn in (3.125, 3.75, 4.375, 5.0):                  # on a busy computer it may say no once or twice
            while time.monotonic() - b.t0 < turn - 0.1:
                b.thinks(0.01)
            f = aim.check(b, was, x, y)
            said.append(f)
            if f.say == "moves":
                self.assertLess(math.dist((f.x, f.y), swing(480, time.monotonic() + lead.LEAD - b.t0)[1](1)), 34, (turn, f))
        return said

    def test_it_does_not_jump_to_one_that_looks_like_it(self):
        """Something lies over its button in one picture, and beside it there is an equal one, further away than it can have come."""
        g, where = strip(240, 0)
        x, y = where(2)
        shots, t0 = [], time.monotonic() - 0.4           # (one clock for all: drawing them can take longer than the time between them)
        for i in range(1, 9):
            g2, w2 = strip(240, 0.03 * i)
            if i == 4:
                g2[290:360, round(w2(2)[0]) - 70:round(w2(2)[0]) + 70] = 250
                paste(g2, CARDS[2][90:150, 0:130], round(w2(2)[0]) - 67 + 44, 290)        # an equal button, 44 pixels beside it
            shots.append(aim.Still(g2, ts=t0 + 0.03 * i))
        now = aim.Still(g, ts=t0)

        class Film:
            def next(self, timeout): return shots.pop(0) if shots else None
            def waiting(self): return len(shots) > 2
            def alive(self): return True
        here = shots[-1].ts + 0.03                     # the clock stands still: how fast this computer is does not count
        with mock.patch.object(lead.time, "monotonic", lambda: here):
            go = lead.lock(Film(), now, lead.same(now, now, x, y, x, y), [(now.ts - 0.03 * i, x + 7.2 * i, y) for i in range(20, 0, -1)])
        self.assertGreater(go[2], 200)
        self.assertLess(abs(go[0] - (x - 240 * (here + lead.LEAD - now.ts))), 12, go)


class MemoryTest(unittest.TestCase):
    def test_the_last_picture_is_never_missing(self):
        """Nothing may come after it: a page that jumped sends one picture, and it may come right after another."""
        m, asked, small = lead.Memory(every=0.03), [], np.zeros((2, 2), np.uint8)
        for t in (0.0, 0.01, 0.02, 0.031, 0.04, 0.05):
            m.add(t, lambda t=t: asked.append(t) or small)
        self.assertEqual(asked, [0.0, 0.031])                   # the others cost nothing
        self.assertEqual([s[0] for s in m.since(-1)], [0.0, 0.031, 0.05])
        self.assertEqual([s[0] for s in m.since(0.05)], [])
        m.add(0.09, lambda: small)
        self.assertEqual([s[0] for s in m.since(-1)], [0.0, 0.031, 0.09])

    def test_a_long_thought_keeps_every_other_picture(self):
        m = lead.Memory(most=10, every=0.03)
        for i in range(400):
            m.add(i * 0.01, lambda: np.zeros((2, 2), np.uint8))
        shots = m.since(-1)
        self.assertLessEqual(len(shots), 10)
        self.assertGreater(shots[-1][0], 3.5)
        self.assertLess(shots[0][0], 0.1)

    def test_a_large_screen_does_not_keep_the_processor_busy(self):
        t = time.time()
        for _ in range(5):
            time.sleep(0.02)
        if os.environ.get("CI") and time.time() - t > 0.15:
            self.skipTest("this computer is too busy to keep time")
        m, small, asked = lead.Memory(every=0.03), np.zeros((2, 2), np.uint8), []

        def slow():
            asked.append(1)
            time.sleep(0.1 if len(asked) == 2 else 0.02)       # once something else was in the way
            return small
        for i in range(40):
            m.add(10 + i * 0.03, slow)
        self.assertLessEqual(len(asked), 1 + 40 * 0.03 / (0.02 / lead.LOAD))
        self.assertGreaterEqual(len(asked), 10)

    def test_pictures_of_a_large_screen_do_not_fill_the_memory(self):
        m = lead.Memory(every=0.03, room=20 * 400)
        for i in range(200):
            m.add(i * 0.03, lambda: np.zeros((20, 20), np.uint8))
        self.assertLessEqual(len(m.shots), 21)
        self.assertGreater(m.shots[-1][0], 5.4)


class Live:
    """A screen that is drawn anew whenever it is looked at."""
    overlay_hidden, frame_size, hurry = True, (W, H), False
    pointer_box = cursor = lambda self: None  # noqa: E731
    lag = lambda self: lead.LEAD  # noqa: E731

    def __init__(self, scene, v):
        self.scene, self.v, self.t0 = scene, v, time.monotonic()
        self.memory = lead.Memory()

    def screen_size(self): return W, H
    def active_window(self): return {"id": "w1"}
    def windows(self): return [{"id": "w1", "box": (0, 0, W, H)}]
    def focus_boxes(self): return [(0, 0, W, H)]

    def still(self, fresh=False):
        ts = time.monotonic()
        return aim.Still(self.scene(self.v, ts - self.t0)[0], ts=ts)

    def film(self):
        from tandem.backends.base import Film
        b = self

        class F(Film):
            def next(self, timeout):
                time.sleep(0.02)
                return b.still(True)
        return F(self)

    def thinks(self, seconds):
        t = time.monotonic()
        while time.monotonic() - t < seconds:
            s = self.still()
            self.memory.add(s.ts, lambda: lead.shrink(s.pixels))
            time.sleep(0.02)


class AheadTest(unittest.TestCase):
    def test_late_pictures_are_not_aimed_from(self):
        """A busy computer: the pictures come half a second late. The thing has long stopped where the next picture will show it."""
        b = Live(strip, 240)
        now = b.still()
        x, y = strip(240, now.ts - b.t0)[1](2)
        found = lead.same(now, now, x, y, x, y)

        class Late:
            shots = [aim.Still(strip(240, 0.05 * i)[0], ts=now.ts + 0.05 * i - 1.5) for i in range(1, 11)]

            def next(self, timeout): return self.shots.pop(0) if self.shots else None
            def waiting(self): return bool(self.shots)
            def alive(self): return True
        first = aim.Still(now.pixels, ts=now.ts - 1.5)
        go = lead.lock(Late(), first, found)
        self.assertLess(math.dist(go[:2], strip(240, 0.5)[1](2)), 4)

    def test_a_screen_that_is_always_late(self):
        """Every picture comes 0.18 s after it was taken (a Mac without a graphics card): a way that can be foretold that far is aimed
        at. One that jerks to and fro is not, and nothing is from pictures that are even older."""
        even = [(0.07 * i, 100 + 120 * 0.07 * i, 50.0) for i in range(15)]
        jerky = [(t, x + (18 if i // 3 % 2 else 0), y) for i, (t, x, y) in enumerate(even)]
        self.assertTrue(lead.foretold(even, 0.28))
        self.assertFalse(lead.foretold(jerky, 0.28))
        self.assertFalse(lead.foretold(even[-5:], 0.28))           # seen for too short a time to say
        for late, hit in (0.18, True), (0.4, False):
            t0, clock = 1000.0, [1000.0]

            class Film:
                shots = [aim.Still(strip(120, 1 + 0.07 * i)[0], ts=t0 + 0.07 * i) for i in range(1, 12)]

                def next(self, timeout):
                    if not self.shots:
                        return None
                    s = self.shots.pop(0)
                    clock[0] = max(clock[0], s.ts + late)
                    return s

                def waiting(self): return False
                def alive(self): return False
            now = aim.Still(strip(120, 1)[0], ts=t0)
            path = [(t0 - 0.07 * i, *strip(120, 1 - 0.07 * i)[1](2)) for i in range(14, 0, -1)]
            x, y = strip(120, 1)[1](2)
            with mock.patch.object(lead.time, "monotonic", lambda: clock[0]):
                go = lead.lock(Film(), now, lead.same(now, now, x, y, x, y), path)
            self.assertEqual(go is not None, hit, late)
            if go:
                self.assertLess(math.dist(go[:2], strip(120, 1 + clock[0] - t0 + lead.LEAD)[1](2)), 3)

    def test_moved_long_after_the_last_picture(self):
        """The screen stood still for a while before the model looked: that picture is old, and what comes after it still counts."""
        g, where = strip(230, 0)
        x, y = where(3)
        was = aim.Still(g, ts=time.monotonic() - 20)
        b = Live(lambda v, t: strip(230, 2.0), 0)              # two cards further: ten other buttons look the same
        b.still = lambda fresh=False: aim.Still(strip(230, 2.0)[0], ts=time.monotonic())
        for i in range(1, 16):
            b.memory.add(time.monotonic() + 0.04 * i - 0.6, lambda: lead.shrink(strip(230, 2.0 * i / 15)[0]))
        path = aim._followed(b, was, x, y, (W, H))
        self.assertTrue(path)
        self.assertLess(math.dist(path[-1][1:], strip(230, 2.0)[1](3)), 4)

    def test_the_click_goes_to_where_it_will_be(self):
        for scene, k, v in ((strip, 2, 240), (feed, 8, 120), (alone, 0, 200)):
            b = Live(scene, v)
            was = b.still()
            x, y = scene(v, was.ts - b.t0)[1](k)
            b.thinks(0.6)
            f = aim.check(b, was, x, y)
            at = time.monotonic() + lead.LEAD - b.t0
            self.assertEqual(f.say, "moves", (scene.__name__, f))
            self.assertLess(math.dist((f.x, f.y), scene(v, at)[1](k)), 0.05 * v + 3, (scene.__name__, f))
            self.assertTrue(aim.drifts(b, was, x, y))

    def test_not_yet_is_not_never(self):
        """Just now a click could hit another one (a lookalike is close by): it is aimed again in the next pictures."""
        for _ in range(3 if os.environ.get("CI") else 1):
            try:
                return self.not_yet()
            except AssertionError as e:
                last = e
        if os.environ.get("CI"):
            self.skipTest(f"this shared computer is too slow for it: {last}")
        raise last

    def not_yet(self):
        b = Live(alone, 200)
        was = b.still()
        x, y = alone(200, was.ts - b.t0)[1](0)
        b.thinks(0.5)
        for tries in (1, 3):
            said = [False] * tries + [True] * 9
            with mock.patch.object(lead, "spare", side_effect=lambda *k: said.pop(0)):
                f = aim.check(b, was, x, y)
            self.assertEqual((f.say, len(said)), ("moves", 8), (tries, f))
            self.assertLess(math.dist((f.x, f.y), alone(200, time.monotonic() + lead.LEAD - b.t0)[1](0)), 14, tries)
            b.t0 = time.monotonic() - 0.5                       # it starts over, or it would leave the screen
            b.memory = lead.Memory()
            was = b.still()
            x, y = alone(200, was.ts - b.t0)[1](0)
            b.thinks(0.4)

    def test_what_stands_still_does_not_drift(self):
        b = Live(strip, 0)
        was = b.still()
        x, y = strip(0, 0)[1](2)
        b.thinks(0.2)
        self.assertFalse(aim.drifts(b, was, x, y))
        self.assertFalse(aim.restless(b, x, y))
        self.assertEqual(aim.check(b, was, x, y).say, "same")
        b.v = 240
        self.assertTrue(aim.restless(b, *strip(240, time.monotonic() - b.t0)[1](2)))

    def test_what_came_to_rest_does_not_drift(self):
        """The last picture is one of the movement: a screen that stands still sends no more."""
        b = Live(strip, 240)
        was = b.still()
        x, y = strip(240, was.ts - b.t0)[1](2)
        b.thinks(0.5)
        self.assertTrue(aim.drifts(b, was, x, y))
        for last in ([], [was]):
            with mock.patch.object(b, "film") as film:
                film.return_value.__enter__.return_value.next.side_effect = lambda timeout, last=last: last.pop() if last else None
                self.assertFalse(aim.drifts(b, was, x, y))


    def test_a_click_too_early_or_late_must_not_hit_the_next_one(self):
        now = aim.Still(feed(0, 0)[0])
        x, y = feed(0, 0)[1](4)
        self.assertTrue(lead.spare(now, x, y, 0, 0))
        self.assertTrue(lead.spare(now, x, y, 0, -400))         # the next line comes after 56 pixels
        self.assertFalse(lead.spare(now, x, y, 0, -800))
        self.assertTrue(lead.spare(now, x, y, 800, 0))          # to the side there is none
        g, where = alone(0, 0)
        self.assertTrue(lead.spare(aim.Still(g), *where(0), 0, 2000))

    def test_its_own_edge_is_no_lookalike(self):
        """Pointed at the lower edge of a button: a bit further along it looks the same, and it is the same button. Five equal stars in a
        row are five things."""
        g, where = alone(0, 0)
        x, y = where(0)
        for dy in (0, 10, 14, 17):
            self.assertEqual([q for q in lead.twins(g, x, y + dy) if abs(q[0]) < 56 and abs(q[1]) < 24], [], dy)
            self.assertTrue(lead.spare(aim.Still(g), x, y + dy, 480, 0), dy)
        im = Image.fromarray(desk())
        for k in range(5):
            u = 300 + 24 * k
            ImageDraw.Draw(im).polygon([(u, 291), (u + 9, 300), (u, 309), (u - 9, 300)], 60)
        near = {round(q[0]) for q in lead.twins(np.array(im), 348, 300)}
        self.assertTrue({-24, 24} <= near, near)
        self.assertFalse(lead.spare(aim.Still(np.array(im)), 348, 300, 480, 0))

    def test_no_more_pictures(self):
        """It moved, and nothing comes any more: it came to rest where it was last, unless the whole desktop hangs."""
        class Ends:
            def __init__(self, alive):
                self.shots, self.up = [aim.Still(strip(240, 0.05 * i)[0], ts=t0 + 0.05 * i) for i in range(1, 4)], alive

            def next(self, timeout): return self.shots.pop(0) if self.shots else None
            def waiting(self): return bool(self.shots)
            def alive(self): return self.up
        t0 = time.monotonic() - 1
        now = aim.Still(strip(240, 0)[0], ts=t0)
        x, y = strip(240, 0)[1](2)
        found = lead.same(now, now, x, y, x, y)
        self.assertIsNone(lead.lock(Ends(False), now, found))
        self.assertLess(math.dist(lead.lock(Ends(True), now, found)[:2], strip(240, 0.15)[1](2)), 2)

    def test_the_film_knows_better_than_two_pictures(self):
        """Two pictures name a button that looks the same; the film shows that the one that was meant went somewhere else."""
        b = Live(strip, 240)
        was = b.still()
        k = strip(240, was.ts - b.t0)[1]
        b.thinks(0.5)
        now = b.still()
        b.memory.add(now.ts, lambda: lead.shrink(now.pixels))
        then = strip(240, now.ts - b.t0)[1]
        for other, right in ((2, True), (3, False), (1, False)):
            f = follow.Found("moved", *then(other), "", 0.9, 5)
            self.assertEqual(aim._agrees(b, was, now, *k(2), f, (W, H)), right, other)
        b.memory = None                                         # no film, no objection
        self.assertTrue(aim._agrees(b, was, now, *k(2), follow.Found("moved", *then(3), "", 0.9, 5), (W, H)))


def lit(scene, k, since, look=lambda a: a - np.minimum(a, 20)):
    """The same scene, but from the time `since` on the button of card k has another look: the pointer is over it."""
    def seen(v, t):
        g, where = scene(v, t)
        x, y = (round(q) for q in where(k))
        if t >= since:
            g[y - 17:y + 18, x - 55:x + 56] = look(g[y - 17:y + 18, x - 55:x + 56])
        return g, where
    return seen


class LitTest(unittest.TestCase):
    """A click on something that moves says how late it was: when the pointer reaches it, it gets another color (lead.Way)."""

    def followed(self, scene, v, k, t0=0.0):
        """For half a second, from t0 on."""
        g, where = scene(v, 0.5)
        still, (x, y) = aim.Still(g), where(k)
        piece, _, off = lead.same(still, still, x, y, x, y)
        return lead.Way([(t0 + i / 20, *scene(v, i / 20)[1](k)) for i in range(11)], piece, off)

    def seen(self, scene, v=240, k=2):
        """Followed, then clicked: what every later picture says, by the milliseconds after the click."""
        way = self.followed(scene, v, k)
        return {round(1000 * t): way.other(aim.Still(scene(v, 0.5 + t)[0], ts=0.5 + t)) for t in np.arange(0.025, 0.16, 1 / 60)}

    def first(self, seen):
        return next((ms for ms, other in seen.items() if other is not False), None), next((q for q in seen.values() if q is not False), False)

    def test_when_it_gets_another_color(self):
        for look in lambda a: a - np.minimum(a, 20), lambda a: a + np.minimum(255 - a, 6), lambda a: 255 - a:
            for v in 60, 240, 480:
                ms, other = self.first(self.seen(lit(strip, 2, 0.58, look), v))
                self.assertTrue(other, v)
                self.assertTrue(80 <= ms < 98, (v, ms))

    def test_a_button_without_such_a_look_says_nothing(self):
        for scene in strip, alone, crossing:
            self.assertEqual(self.first(self.seen(scene, k=0 if scene is not strip else 2)), (None, False), scene.__name__)

    def test_it_turned_around_or_is_gone(self):
        def turned(v, t):
            return strip(v, t if t < 0.52 else 1.04 - t)

        def gone(v, t):
            return (desk() if t > 0.55 else strip(v, t)[0]), strip(v, t)[1]

        for scene in turned, gone:
            self.assertIsNone(self.first(self.seen(scene, 480))[1], scene.__name__)

    def test_the_place_is_worked_out_again_right_before_the_click(self):
        """Half a tenth of a second went by since the aim was taken: the log lies on a slow disk."""
        b, t0 = FakeBackend(), time.monotonic() - 0.5
        b.way = self.followed(strip, 480, 2, t0)
        b.way.scale = 2.0, 2.0
        self.assertEqual(b.aim(5, 6), (5, 6))                   # an ordinary click
        time.sleep(0.05)
        b.hurry = time.monotonic() + 0.1
        x, y = b.aim(5, 6)
        self.assertLess(math.dist((2 * x, 2 * y), strip(480, time.monotonic() + lead.LEAD - t0)[1](2)), 4)

    def test_a_system_that_is_slow_to_say_which_window_is_in_front(self):
        """On a Mac that takes longer than the 60 ms the click had. It was given up when the mouse was on the button already, the button had
        turned dark under it, and the next try took it for another one: 5 of 8 were never clicked."""
        from tandem.backends import base
        from tandem.backends.base import Late
        now = [1000.0]                                          # its own clock: a busy computer took 60 ms more somewhere, and the test failed
        clock = mock.Mock(monotonic=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
        with mock.patch.object(base, "time", clock):
            b, t0 = FakeBackend(), clock.monotonic() - 0.5
            b.way = self.followed(strip, 480, 2, t0)
            b.active_window, b.echoes = lambda: clock.sleep(0.07) or {"cls": "shop"}, {"shop": [lead.LEAD]}
            b.hurry = clock.monotonic() + 0.13
            x, y = b.aim(5, 6)
            self.assertLess(math.dist((x, y), strip(480, clock.monotonic() + lead.LEAD - t0)[1](2)), 4)      # not where it was 70 ms ago
            b._on_time(b.hurry, aimed=True)                         # and there is time to press
            clock.sleep(0.07)
            with self.assertRaises(Late):                           # but not whenever: the aim is for now
                b._on_time(clock.monotonic() + 1, aimed=True)
            b.hurry = clock.monotonic() + 0.05
            with self.assertRaises(Late):                           # too late: known before the mouse goes there
                b.aim(5, 6)

    def test_a_program_that_is_slow_to_take_the_mouse(self):
        """The mouse needs 80 ms to get there. It is aimed at once more then, from the newest picture; and if that is not to be had, the
        mouse goes back: a button under it is dark, and the next try would take it for another one."""
        from tandem.backends.base import Late
        for pictures in True, False:
            b, t0, went = FakeBackend(), time.monotonic() - 0.5, []
            b.way, b.cursor = self.followed(strip, 480, 2, t0), lambda: (7, 8)

            def move(x, y, *k):
                b.glide_for(1, 0.0)
                went.append((x, y))
                if len(went) == 1:
                    time.sleep(0.08)
            b.move = move
            if pictures:
                b.newest = lambda: aim.Still(strip(480, time.monotonic() - t0)[0], ts=time.monotonic())
            b.hurry = time.monotonic() + (0.08 if not pictures else 0.03)
            if pictures:
                at, now = b._go(5, 6), time.monotonic()
                self.assertLess(math.dist(at, strip(480, now + lead.LEAD - t0)[1](2)), 12)
                self.assertEqual(went[-1], at)
            else:
                with self.assertRaises(Late):
                    b._go(5, 6)
                self.assertEqual((len(went), went[-1]), (2, (7, 8)))
            self.assertFalse(b.hurry)

    def test_too_late_from_the_start_does_not_refuse_the_next_click(self):
        from tandem.backends.base import Late
        b, went = FakeBackend(), []
        b.cursor, b.move = lambda: (7, 8), lambda x, y, *k: went.append((x, y))
        b.hurry = time.monotonic() - 0.1
        with self.assertRaises(Late):
            b._go(5, 6)
        self.assertEqual(went, [])                                   # known before the mouse goes there
        self.assertEqual(b._go(50, 60), (50, 60))

    def test_the_pause_before_the_press_is_not_counted_twice(self):
        """0.3.1 aimed 20 ms too far ahead: lag() holds the pause between move and press, and at the second aim that pause is over."""
        from tandem.backends.base import REST, Backend
        from tandem.backends.sent import Sent

        class Seen(Sent, Backend):
            def __init__(self):
                self.lags = []
            lag = lambda self: 0.1
            cursor = lambda self: (0, 0)
            move = lambda self, *a: None

            def aim(self, x, y, lag=None, rest=REST):
                self.lags.append(lag)
                self._aimed = time.monotonic()
                return x, y

        b = Seen()
        b.hurry = time.monotonic() + 1
        b._go(5, 6)
        self.assertEqual([round(v, 3) for v in b.lags], [0.1, round(0.1 - REST, 3)])

    def test_a_computer_that_needs_long_to_follow_it(self):
        """Half a second went by while its way was worked out. That was taken for a screen that stands still: it was not followed any further."""
        b = Live(strip, 240)
        was = b.still()
        x, y = strip(240, was.ts - b.t0)[1](2)
        b.thinks(1.0)
        real, n = aim._followed, []

        def slow(*a):
            path = real(*a)
            n.append(1)
            if len(n) == 1:
                time.sleep(0.45)
            return path
        with mock.patch.object(aim, "_followed", slow):
            f = aim.check(b, was, x, y)
        self.assertEqual((f.say, len(n)), ("moves", 1), f)

    def test_a_slow_computer_gets_more_than_one_try(self):
        """One look took longer than all the time there was for aiming (the Intel Mac on GitHub). Then a thing on its way was treated as one that stands
        still, and refused. Two such looks are made up for; it is not tried for ever."""
        for lost, says in (1, "moves"), (2, "moves"), (99, "changed"):
            b = Live(strip, 100)
            was = b.still()
            x, y = strip(100, was.ts - b.t0)[1](2)
            b.thinks(0.6)
            real, n = aim._ahead, []

            def slow(*a, **k):
                n.append(1)
                if len(n) <= lost:
                    b.thinks(0.7)
                    return None
                return real(*a, **k)
            t = time.monotonic()
            with mock.patch.object(aim, "_ahead", slow):
                f = aim.check(b, was, x, y)
            self.assertEqual(f.say, says, (lost, len(n), f))
            self.assertLess(time.monotonic() - t, 8)

    def test_a_late_picture_is_not_the_end_of_the_way(self):
        """No new picture for 0.4 s, and then it came (the Intel Mac on GitHub): the thing had not come to rest. It was refused as one that changed."""
        b = Live(strip, 100)
        was = b.still()
        x, y = strip(100, was.ts - b.t0)[1](2)
        b.thinks(0.6)
        real, late = aim._followed, []

        def followed(*a):
            path = real(*a)
            if not late:
                late.append(1)
                b.memory.shots[-1:] = []                        # what came last is not here yet
                old = [q for q in path if q[0] < path[-1][0] - lead.HALT - 0.02]
                b.thinks(0.1)                                   # now it comes
                return lead.Track(old)
            return path
        # ten equal buttons, and it is not where it was: two pictures alone cannot tell, as it was there
        with mock.patch.object(aim, "_followed", followed), mock.patch.object(aim, "compare", lambda *a: follow.Found("changed", x, y, "it is gone")):
            f = aim.check(b, was, x, y)
        self.assertEqual((f.say, late), ("moves", [1]), f)

    def test_a_fresh_picture_leaves_more_time(self):
        b = Live(strip, 240)
        was = b.still()
        x, y = strip(240, was.ts - b.t0)[1](2)
        b.thinks(1.0)
        f = aim.check(b, was, x, y)
        self.assertEqual(f.say, "moves", f)
        self.assertAlmostEqual(f.by - f.way.track[-1][0], lead.LATE + aim.ONTIME, delta=0.02)

    def test_what_the_last_clicks_say(self):
        b = FakeBackend()
        b.active_window = lambda: {"cls": "shop"}
        self.assertEqual(b.lag(), lead.LEAD)
        b.echoes = {"shop": [0.14, 0.09, 0.10]}
        self.assertEqual(b.lag(), 0.10)
        b.active_window = lambda: {"cls": "mail"}
        self.assertEqual(b.lag(), lead.LEAD)


class PressedTest(unittest.TestCase):
    """A listed button that does not stand still is pressed through the program that shows it."""

    def click(self, moving, works=True, role="push button"):
        e = el(1, role, "Buy", box=(100, 100, 80, 30))
        b = FakeBackend([e])
        a = Agent(b, None, home="/tmp/x", options=Options(), sandbox=True)
        a._fresh("buy it")

        def check(q):
            q.moving = moving
        with mock.patch.object(a, "_check_place", check), mock.patch("tandem.agent.a11y.do_action", return_value=works, create=True) as act, \
                mock.patch("tandem.agent.a11y.focus", return_value=works, create=True):
            try:
                a._click_el(e)
                said = ""
            except ValueError as err:
                said = str(err)
        return act.called, [x for x in b.did if x[0] == "click"], said

    def test_pressed_without_the_mouse(self):
        for moving in ("listed", "drawn"):
            self.assertEqual(self.click(moving), (True, [], ""))

    def test_at_rest_the_mouse_clicks(self):
        pressed, clicks, said = self.click("")
        self.assertEqual((pressed, len(clicks), said), (False, 1, ""))

    def test_nobody_knows_where_it_is(self):
        pressed, clicks, said = self.click("drawn", works=False)
        self.assertEqual(clicks, [])
        self.assertIn("does not say where it is now", said)


GOODS = ["Lamp", "Reading lamp", "Night light", "Rug", "Sun and stars", "Candle", "Old desk lamp", "Moon"]      # neighbours are not equally wide


def goods(first, x=40):
    """A shelf that begins with this one, and what is on each: (its name, its price, the word on its button) with their places."""
    im = Image.fromarray(desk())
    d, says = ImageDraw.Draw(im), {}
    for i, k in enumerate(range(first, min(first + 5, len(GOODS)))):
        l = x + i * 230
        d.rectangle((l, 200, l + 209, 349), 255, 180)
        d.rectangle((l + 12, 303, l + 122, 337), 90)
        for s, dx, dy, c in ((GOODS[k], 12, 12, 20), (f"{19 + k * 37 % 80}.90", 12, 45, 20), ("Buy", 50, 110, 255)):
            d.text((l + dx, 200 + dy), s, c, FONT)
            says.setdefault(k, []).append((l + dx, 200 + dy, round(FONT.getlength(s)), 20))
    return np.array(im), says


class BeliedTest(unittest.TestCase):
    """A browser says where the words of a button and the ones around it are. Are they drawn there?"""

    def ask(self, picture, k, off=0, screen=(W, H), own=True, around=None):
        """Number k of the shelf is listed where it stood in the beginning (and off to the side); around it are its name, its price and the ones of the next."""
        says = {i: [(x + off, *q) for x, *q in v] for i, v in goods(0)[1].items()}
        b = FakeBackend([])
        b.still, b.screen_size = lambda fresh=False: aim.Still(picture), lambda: screen
        (name, price, buy), after = says[k], says[k + 1][:2]
        return aim.belied(b, [buy] if own else [], [name, price, *after] if around is None else around)

    def test_listed_where_it_is(self):
        for k in (0, 1, 2):
            self.assertIs(self.ask(goods(0)[0], k), False)

    def test_a_lookalike_stands_there(self):
        """The shelf has gone on by one or two: the same button is at the old place, but the words around it are others. (If they
        are all as wide as the ones that were there, it cannot be seen this way.)"""
        for k in (0, 1, 2):
            for on in (1, 2):
                self.assertIs(self.ask(goods(on)[0], k), True, (k, on))

    def test_somewhere_else(self):
        for far in (17, 60, 115):
            self.assertIs(self.ask(goods(0)[0], 1, far), True, far)

    def test_nothing_is_written_there(self):
        self.assertIs(self.ask(desk(), 1), True)

    def test_a_button_without_words(self):
        """What is around it has to do: most of it."""
        self.assertIs(self.ask(goods(0)[0], 1, own=False), False)
        self.assertIs(self.ask(goods(0)[0], 1, 60, own=False), True)

    def test_it_cannot_be_told(self):
        photo = np.random.default_rng(1).integers(0, 255, (H, W), np.uint8)
        self.assertIsNone(self.ask(photo, 1))
        self.assertIsNone(self.ask(desk(), 1, own=False, around=[]))             # no words at all
        self.assertIsNone(self.ask(desk(), 1, 5000))                             # not on the screen

    def test_a_word_for_screen_readers(self):
        """Two words cannot be drawn at one place: the longer one is only read out."""
        g, says = goods(0)
        name, price, buy = says[1]
        b = FakeBackend([])
        b.still, b.screen_size = lambda fresh=False: aim.Still(g), lambda: (W, H)
        self.assertIs(aim.belied(b, [buy, (buy[0] - 20, buy[1], buy[2] + 60, buy[3])], [name, price]), False)

    def test_a_screen_with_twice_the_pixels(self):
        for on, want in ((0, False), (1, True)):
            self.assertIs(self.ask(np.kron(goods(on)[0], np.ones((2, 2), np.uint8)), 1), want)


class AlteredTest(unittest.TestCase):
    """Something covers a button: did the model see it like that, or did that come while it was thinking?"""

    def ask(self, g, old, new):
        b = FakeBackend([])
        b.still, b.screen_size = lambda fresh=False: aim.Still(g), lambda: (W, H)
        return aim.altered(b, aim.Still(goods(0)[0]), old, new)

    def test_it(self):
        (g, says), buy = goods(0), (52, 303, 110, 34)
        self.assertFalse(self.ask(g, buy, buy))
        self.assertTrue(self.ask((g * 0.5).astype(np.uint8), buy, buy))          # a dialog came up, and everything behind it is dark
        h = g.copy()
        h[290:420, 0:400] = 30
        self.assertTrue(self.ask(h, buy, buy))
        self.assertFalse(self.ask(goods(0, 340)[0], buy, (352, 303, 110, 34)))   # it only moved
        self.assertFalse(aim.altered(FakeBackend([]), None, buy, buy))           # no picture from then

    def test_is_it_to_be_seen_anywhere(self):
        b, was = FakeBackend([]), goods(0)[0]
        b.screen_size = lambda: (W, H)
        for what, now, want in (("nothing happened", was, False), ("it moved", goods(0, 340)[0], False), ("a message is in front of it", np.where(np.arange(H)[:, None] // 10 % 40 > 8, 30, was).astype(np.uint8), True)):
            b.still = lambda fresh=False, now=now: aim.Still(now)
            self.assertEqual(aim.hidden(b, aim.Still(was), 107, 320), want, what)


@unittest.skipIf(sys.platform == "win32", "pressing through the program that shows it")
class ActionTest(unittest.TestCase):
    def press(self, *known, page=True):
        """known: the actions the program knows of, each time it is asked."""
        from tandem import a11y_linux
        act, e, known = mock.Mock(), el(1, "push button", "Buy", box=(0, 0, 9, 9)), list(known)
        e.page, e.acc, now = page, mock.Mock(), []
        e.acc.get_action_iface.return_value = act
        act.get_n_actions.side_effect = lambda: (now.__setitem__(slice(None), known.pop(0) if len(known) > 1 else known[0]), len(now))[1]
        with mock.patch.object(a11y_linux.Atspi.Action, "get_action_name", side_effect=lambda a, i: now[i]):
            return a11y_linux.do_action(e), [c.args for c in act.do_action.call_args_list]

    def test_firefox_knows_of_none_at_first(self):
        self.assertEqual(self.press([], [], ["press"]), (True, [(0,)]))
        self.assertEqual(self.press([]), (False, []))
        self.assertEqual(self.press([], ["press"], page=False), (False, []))       # only pages are asked twice

    def test_the_one_that_is_a_click(self):
        self.assertEqual(self.press(["showContextMenu", "press"]), (True, [(1,)]))
        self.assertEqual(self.press(["open"]), (False, []))


@unittest.skipIf(sys.platform == "win32", "pressing through the program that shows it")
class AstrayTest(unittest.TestCase):
    """Before the click on a listed button of a page: what the browser says, what the picture says, and what is done about it."""

    def click(self, lands=True, belied=False, drifts=False, old=True, memory=True, moves=False, page=True, role="push button", works=True, altered=False, hidden=False, times=1, **how):
        e = el(1, role, "Buy", box=(100, 100, 110, 34))
        e.page, e.acc = page, mock.Mock()
        b = FakeBackend([e])
        b.did, b.memory = [], mock.Mock() if memory else None
        a = Agent(b, None, home="/tmp/x", options=Options(), sandbox=True)
        a._fresh("buy it")
        with mock.patch.multiple("tandem.agent.a11y", now_at=mock.Mock(return_value=""), lands=mock.Mock(return_value=lands), lists_old=mock.Mock(return_value=old),
                                 words=mock.Mock(return_value=([], [])), do_action=mock.Mock(return_value=works), focus=mock.Mock(return_value=works)) as _, \
                mock.patch.multiple(aim, drifts=mock.Mock(return_value=drifts), restless=mock.Mock(return_value=moves), belied=mock.Mock(return_value=belied),
                                    altered=mock.Mock(return_value=altered), hidden=mock.Mock(return_value=hidden)):
            from tandem import a11y
            for left in range(times, 0, -1):
                e.moving = ""
                try:
                    a._click_el(e, **how)
                except ValueError as err:
                    if left == 1:
                        return str(err).partition(":")[0] + (" behind" if "in front of" in str(err) else " moved")
            return "clicked" if any(x[0] == "click" for x in b.did) else "pressed" if a11y.do_action.called else "nothing"

    def test_both_say_that_it_is_there(self):
        self.assertEqual(self.click(), "clicked")
        self.assertEqual(self.click(lands=None, belied=None), "clicked")         # nobody can tell

    def test_one_of_them_does_not(self):
        self.assertEqual(self.click(lands=False), "pressed")                     # something covers it, or it is somewhere else
        self.assertEqual(self.click(belied=True), "pressed")                     # a lookalike stands there: Chrome's blind spot
        self.assertEqual(self.click(drifts=True), "pressed")

    def test_a_browser_that_keeps_its_list_up_to_date(self):
        """Firefox: what it lists is right, so the picture is not read. What covers a button still counts."""
        self.assertEqual(self.click(belied=True, old=False), "clicked")
        self.assertEqual(self.click(lands=False, old=False), "pressed")

    def test_without_a_film_it_is_looked_at_now(self):
        """A model that does not see pictures: nothing was kept while it was thinking."""
        self.assertEqual(self.click(memory=False, moves=True), "pressed")
        self.assertEqual(self.click(memory=False, moves=False), "clicked")
        self.assertEqual(self.click(memory=False, moves=True, old=False), "clicked")
        self.assertEqual(self.click(memory=True, moves=True), "clicked")         # the film has shown that it did not move

    def test_not_on_a_page(self):
        self.assertEqual(self.click(page=False, lands=False, belied=True), "clicked")

    def test_what_came_in_front_of_it_is_looked_at_first(self):
        """A dialog came up while the model was thinking. If it was there when the model looked, or is refused a second time, it is pressed."""
        self.assertEqual(self.click(lands=False, altered=True), "NOT clicked behind")
        self.assertEqual(self.click(lands=False, altered=True, button="right"), "NOT clicked behind")
        self.assertEqual(self.click(lands=False, altered=True, times=2), "pressed")
        self.assertEqual(self.click(altered=True), "clicked")                    # it only looks different: a highlight

    def test_it_moved_away_or_something_is_in_front_of_it(self):
        """In both cases the picture shows other words than the list. If the thing is to be seen somewhere else, it moved."""
        self.assertEqual(self.click(lands=False, belied=True, altered=True), "pressed")
        self.assertEqual(self.click(lands=False, belied=True, altered=True, hidden=True), "NOT clicked behind")
        self.assertEqual(self.click(lands=False, belied=True, altered=True, hidden=True, times=2), "pressed")
        self.assertEqual(self.click(lands=False, belied=True, hidden=True), "pressed")           # it looks as it did when the model decided

    def test_what_cannot_be_pressed(self):
        self.assertEqual(self.click(belied=True, works=False), "NOT clicked moved")
        self.assertEqual(self.click(lands=False, works=False), "clicked")        # the browser is wrong now and then

    def test_other_clicks_need_the_mouse(self):
        for how in ({"count": 2}, {"button": "right"}, {"add": True}):
            self.assertEqual(self.click(**how), "clicked")
            self.assertEqual(self.click(belied=True, **how), "NOT clicked moved")
            self.assertEqual(self.click(lands=False, **how), "clicked")          # the browser alone is wrong too often for that: a click is only lost


class Node:
    """A part of a page as a browser lists it."""

    def __init__(self, role, name="", box=(0, 0, 0, 0), kids=(), showing=True):
        self.role, self.name, self.box, self.kids, self.showing, self.up, self.asked = role, name, box, list(kids), showing, None, 0
        for k in self.kids:
            k.up = self

    def get_role_name(self):
        self.asked += 1
        return self.role

    def get_name(self):
        return self.name

    def get_extents(self, _):
        return mock.Mock(x=self.box[0], y=self.box[1], width=self.box[2], height=self.box[3])

    def get_state_set(self):
        return mock.Mock(contains=lambda s: self.showing)

    def get_child_count(self):
        return len(self.kids)

    def get_child_at_index(self, i):
        return self.kids[i]

    def get_index_in_parent(self):
        return self.up.kids.index(self)

    def get_parent(self):
        return self.up


@unittest.skipIf(sys.platform == "win32", "how Linux programs list things")
class WordsTest(unittest.TestCase):
    """What is written in a button and next to it, and where the browser lists that."""

    def shelf(self, n=6):
        """A list of cards: a name, a price, a button with a word on it."""
        cards = []
        for k in range(n):
            x = 40 + k * 230
            buy = Node("push button", "Buy", (x + 12, 303, 110, 34), [Node("static", "Buy", (x + 50, 310, 30, 20))])
            cards.append(Node("list item", "", (x, 200, 210, 150), [Node("heading", "Lamp", (x + 12, 212, 90, 20), [Node("static", "Lamp", (x + 12, 212, 90, 20))]), Node("static", "19.90", (x + 12, 245, 40, 20)), buy]))
        page = Node("document web", "Shop", (0, 0, 2000, 600), [Node("list", "", (0, 200, 2000, 150), cards)])
        return page, cards

    def ask(self, acc, off=(0, 0), **kw):
        from tandem import a11y_linux
        e = el(1, "push button", "Buy", box=acc.box)
        e.acc, e.raw, e.off = acc, (*acc.box, "Buy"), off
        return a11y_linux.words(e, **kw)

    def test_its_own_and_the_nearest_ones(self):
        _, cards = self.shelf()
        own, around = self.ask(cards[2].kids[2])
        x = 40 + 2 * 230
        self.assertEqual(own, [(x + 50, 310, 30, 20)])
        self.assertEqual(around[:2], [(x + 12, 245, 40, 20), (x + 12, 212, 90, 20)])      # its own card first
        self.assertEqual(len(around), 6)

    def test_where_the_window_is_counts(self):
        _, cards = self.shelf()
        own, _ = self.ask(cards[0].kids[2], off=(5, 25))
        self.assertEqual(own, [(95, 335, 30, 20)])

    def test_what_is_not_shown_does_not_count(self):
        _, cards = self.shelf(1)
        cards[0].kids[1].showing = False
        own, around = self.ask(cards[0].kids[2])
        self.assertEqual((len(own), len(around)), (1, 1))

    def test_a_long_page_is_not_read_through(self):
        page, cards = self.shelf(400)
        self.ask(cards[200].kids[2])
        self.assertLess(sum(q.asked for c in cards for q in (c, *c.kids, *c.kids[0].kids, *c.kids[2].kids)), 100)


@unittest.skipIf(sys.platform == "win32", "how Linux programs list things")
class LandsTest(unittest.TestCase):
    """The browser is asked what is at the point that will be clicked."""

    def ask(self, *answers, doc=True):
        """answers: (from this many seconds on, what it says)."""
        from tandem import a11y_linux
        word = Node("static", "Buy")
        button = Node("push button", "Buy", kids=[word])
        other = Node("push button", "Buy")
        card = Node("list item", kids=[button])
        say = {"button": button, "word": word, "lookalike": other, "card": card, "nothing": None}
        t0, asked = time.time(), []

        def at(x, y, _):
            asked.append((x, y))
            return say[[a for t, a in answers if time.time() - t0 >= t][-1]]
        e = el(1, "push button", "Buy", box=(105, 125, 80, 30))
        e.acc, e.off, e.doc = button, (5, 25), mock.Mock() if doc else None
        if doc:
            e.doc.get_component_iface.return_value.get_accessible_at_point.side_effect = at
        return a11y_linux.lands(e), time.time() - t0, asked

    def test_it_is_there(self):
        for a in ("button", "word"):
            on, took, asked = self.ask((0, a))
            self.assertIs(on, True)
            self.assertLess(took, 0.045)
            self.assertEqual(asked[0], (140, 115))              # in the middle, as the browser counts: without the window's place

    def test_something_else_is(self):
        for a in ("lookalike", "card", "nothing"):
            self.assertIs(self.ask((0, a))[0], False)

    def test_the_truth_comes_a_moment_later(self):
        self.assertIs(self.ask((0, "card"), (0.02, "word"))[0], True)
        self.assertIs(self.ask((0, "button"), (0.006, "card"))[0], False)

    def test_nobody_to_ask(self):
        self.assertIsNone(self.ask((0, "button"), doc=False)[0])


if __name__ == "__main__":
    unittest.main()
