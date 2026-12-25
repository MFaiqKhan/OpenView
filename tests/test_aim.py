"""A click by position: is the place still what the model pointed at (follow.py, aim.py, and the agent that asks them)?
Drawn pictures here; real pages are in bench/follow_eval.py, a real desktop in tests/moving_page.py."""
import base64
import io
import os
import struct
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import fakes
from fakes import FakeBackend, FakeBrain, el
from tandem import aim, follow, lead
from tandem.agent import Agent, Options
from tandem.backends.base import Film, Late
from tandem.elements import Element

W, H = 900, 620
FONT = ImageFont.load_default(17)
NAMES = ["Ann Archer", "Bob Baker", "Cid Carter", "Dora Dunn", "Eve Eaton", "Finn Fox", "Gus Gray", "Hal Hill"]


def page(names=NAMES, top=60, button="Follow", hide=(), extra=None, color=(40, 90, 220)):
    """A list of people, each with the same button at the right."""
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    d.text((40, 20), "People you may know", "black", FONT)
    for i, n in enumerate(names):
        y = top + i * 60
        d.text((40, y + 12), n, "black", FONT)
        d.text((40, y + 32), f"{n.split()[0].lower()}@mail.example  {len(n) * 37} friends", (120, 120, 120), FONT)
        d.line((30, y + 58, 870, y + 58), (220, 220, 220))
        if n not in hide:
            d.rounded_rectangle((740, y + 8, 850, y + 44), 8, color)
            d.text((765, y + 14), button if isinstance(button, str) else button.get(n, "Follow"), "white", FONT)
    if extra:
        extra(d)
    return np.asarray(im)


def at(names, who, top=60):
    return 795, top + names.index(who) * 60 + 26


def ringed(gap, thick, who="Cid Carter", names=NAMES, top=60, **kw):
    y = top + names.index(who) * 60
    r = gap + thick
    return page(names, top, extra=lambda d: d.rounded_rectangle((740 - r, y + 8 - r, 850 + r, y + 44 + r), 8 + r, outline=(47, 125, 225), width=thick), **kw)


TITLES = ["Kernel notes", "A smaller parser", "What the cache does", "Reading old disks", "Fonts on a grid", "The second clock", "Waiting for paint", "A list of lists", "Rounding down",
          "Seven kinds of zero", "Where threads sleep", "Boring colors", "The long way home", "Tables all the way", "One pixel off", "Late answers", "How doors work", "Small maps"]
MENU = ["Home", "Popular", "Newest", "Archive", "Settings", "About"]


def site(scroll):
    """A column that stays, and a page that scrolls beside it."""
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    for i, t in enumerate(TITLES):
        y = 30 + i * 70 - scroll
        d.text((260, y), t, "black", FONT)
        d.text((260, y + 24), f"{13 + i * 7 % 50} points by reader{i * 31 % 97}, {i + 2} hours ago", (120, 120, 120), FONT)
        d.text((760, y), f"{(i * 37 + 11) % 90} comments", (40, 90, 220), FONT)
    d.rectangle((0, 0, 200, H), "white")
    d.line((200, 0, 200, H), (225, 225, 225))
    for i, m in enumerate(MENU):
        d.text((30, 30 + i * 44), m, (40, 90, 220), FONT)
    return np.asarray(im)


class FollowTest(unittest.TestCase):
    def go(self, before, now, who, old=NAMES):
        return follow.follow(before, now, *at(old, who))

    def test_nothing_changed(self):
        f = self.go(page(), page(), "Cid Carter")
        self.assertEqual((f.say, f.x, f.y), ("same", *at(NAMES, "Cid Carter")))

    def test_a_banner_pushed_the_list_down(self):
        f = self.go(page(), page(top=107), "Cid Carter")
        self.assertEqual((f.say, f.x, f.y), ("moved", *at(NAMES, "Cid Carter", 107)))

    def test_new_people_above_and_ten_same_buttons(self):
        new = ["Zed Zorn", *NAMES[:7]]
        f = self.go(page(), page(new), "Cid Carter")
        self.assertEqual((f.say, f.x, f.y), ("moved", *at(new, "Cid Carter")))

    def test_the_person_is_gone(self):
        f = self.go(page(), page([n for n in NAMES if n != "Cid Carter"]), "Cid Carter")
        self.assertEqual(f.say, "changed", f)

    def test_the_button_says_something_else(self):
        for word in ("Block", "Follow all", "Report"):
            f = self.go(page(), page(button={"Cid Carter": word}), "Cid Carter")
            self.assertEqual(f.say, "changed", (word, f))

    def test_a_label_that_got_longer_where_it_stands(self):
        a = page(extra=lambda d: d.text((400, 200), "acpi_call", "black", FONT))
        b = page(extra=lambda d: d.text((400, 200), "acpi_call-dkms", "black", FONT))
        self.assertEqual(follow.follow(a, b, 435, 210).say, "changed")

    def test_a_ring_around_a_short_link(self):
        """The link has the focus now, and the browser drew a ring around it. Longer words are something else, ring or not. (A ring
        that all but touches the letters is not told from more letters: refused, and the model looks again.)"""
        def words(text, ring=0, gap=2):
            def draw(d):
                d.text((400, 200), text, "black", FONT)
                l, t, r, b = d.textbbox((400, 200), text, FONT)
                if ring:
                    d.rounded_rectangle((l - gap - 1, t - gap - 1, r + gap + 1, b + gap + 1), ring, outline=(47, 125, 225), width=2)
            return page(extra=draw)
        for text in ("FUSE", "8h", "Berlin", "history"):
            for ring in (1, 4) if len(text) > 2 else (1,):      # two letters in a ring with round corners: refused now and then
                for gap in (3, 4, 6):
                    for y in (204, 210, 216):
                        f = follow.follow(words(text), words(text, ring, gap), 408, y)
                        self.assertEqual((f.say, f.x, f.y), ("same", 408, y), (text, ring, gap, f))
        for more in ("FUSE 2", "FUSE all", "FUSEs"):
            for ring in (0, 1, 4):
                self.assertEqual(follow.follow(words("FUSE"), words(more, ring), 415, 210).say, "changed", (more, ring))

    def test_a_ring_around_a_button_is_only_a_ring(self):
        for gap, thick in ((0, 2), (1, 2), (2, 2), (3, 1), (2, 3)):
            for who in ("Cid Carter", "Gus Gray"):
                f = follow.follow(page(), ringed(gap, thick, who), *at(NAMES, who))
                self.assertEqual(f.say, "same", (gap, thick, who, f))
                f = follow.follow(ringed(gap, thick, who), page(), *at(NAMES, who))
                self.assertEqual(f.say, "same", ("away", gap, thick, who, f))

    def test_a_ring_does_not_hide_another_word_on_the_button(self):
        for word in ("Block", "Follow all", "Report"):
            f = follow.follow(page(), ringed(2, 2, button={"Cid Carter": word}), *at(NAMES, "Cid Carter"))
            self.assertEqual(f.say, "changed", (word, f))

    def test_the_page_scrolled_and_the_column_beside_it_did_not(self):
        refused = []
        for s in (60, 140, 260):
            for i in range(len(MENU)):
                x, y = 30 + 20, 30 + i * 44 + 10
                f = follow.follow(site(0), site(s), x, y)
                self.assertEqual((f.x, f.y), (x, y), (s, MENU[i], f))
                refused += [(s, MENU[i])] if f.say == "changed" else []
            f = follow.follow(site(0), site(s), 800, 30 + 5 * 70 + 10)
            self.assertEqual((f.say, f.x, f.y), ("moved", 800, 30 + 5 * 70 + 10 - s), (s, f))
        self.assertLessEqual(len(refused), 2, refused)      # the first and the last one, now and then

    def test_what_is_gone_is_not_a_ring_that_went(self):
        """Its letters and its thin outline went together: nothing is left in the middle."""
        for x, y in ((500, 300), (505, 302), (520, 298)):
            one = lambda d: (d.rounded_rectangle((460, 280, 560, 320), 20, outline=(120, 120, 120)), d.text((482, 291), "Details", "black", FONT))      # noqa: E731
            self.assertEqual(follow.follow(page([], extra=one), page([]), x, y).say, "changed", (x, y))

    def test_a_message_in_a_thin_frame_covers_it(self):
        x, y = at(NAMES, "Cid Carter")
        for text, dy in (("New version available. Reload", -14), ("Saved", 6), ("Sent to 3 people", -4)):
            box = (x - 250, y - 40, x + 100, y + 50)
            f = follow.follow(page(), page(extra=lambda d: (d.rectangle(box, "white", (150, 150, 150)), d.text((x - 60, y + dy), text, "black", FONT))), x, y)
            self.assertEqual(f.say, "changed", (text, f))

    def test_what_is_lit_up_under_the_pointer_says_nothing(self):
        """The highlight stays with the pointer: now the next person's button has it."""
        x, y = at(NAMES, "Cid Carter")

        def lit(names, top=60):
            n = next((n for i, n in enumerate(names) if top + i * 60 + 8 <= y < top + i * 60 + 44), None)
            im = Image.fromarray(page(names, top))
            if n:
                t = top + names.index(n) * 60
                d = ImageDraw.Draw(im)
                d.rectangle((740, t + 8, 850, t + 44), (30, 75, 190), (0, 0, 0), 1)
                d.text((765, t + 14), "Follow", "white", FONT)
            return np.asarray(im)
        f = follow.follow(lit(NAMES), lit([n for n in NAMES if n != "Cid Carter"]), x, y, tip=(x, y))
        self.assertEqual(f.say, "changed", f)
        f = follow.follow(lit(NAMES), lit(["Zed Zorn", *NAMES[:7]]), x, y, tip=(x, y))
        self.assertEqual((f.say, f.x, f.y), ("moved", x, y + 60))
        f = follow.follow(lit(NAMES), lit(NAMES, 107), x, y, tip=(x, y))
        self.assertEqual((f.say, f.x, f.y), ("moved", x, y + 47))

    def test_something_lies_over_it(self):
        box = lambda d: (d.rectangle((600, 150, 890, 260), "black"), d.text((620, 190), "Saved. Undo?", "white", FONT))  # noqa: E731
        self.assertEqual(self.go(page(), page(extra=box), "Cid Carter").say, "changed")
        self.assertEqual(self.go(page(), page(extra=box), "Hal Hill").say, "same")
        self.assertEqual(self.go(page(), page() // 2, "Cid Carter").say, "changed")


def still(pixels, box=(0, 0, W, H), order="RGB", win="w1"):
    s = aim.Still(pixels if order == "RGB" else np.dstack([pixels[..., ::-1], np.full(pixels.shape[:2], 255, np.uint8)]), order)
    s.win, s.box, s.parts = win, box, [box]
    return s


class Screen:
    """A backend that shows one picture after the other; the last one stays."""
    overlay_hidden, memory = True, None
    pointer_box = cursor = lambda self: None  # noqa: E731

    def __init__(self, *shots, boxes=None):
        self.shots, self.boxes, self.n = list(shots), boxes, 0

    def lag(self): return 0.05
    def screen_size(self): return W, H
    def active_window(self): return {"id": "w1"}
    def windows(self): return [{"id": "w1", "box": self.boxes or (0, 0, W, H)}]
    def focus_boxes(self): return [self.boxes or (0, 0, W, H)]

    def film(self): return Film(self)

    def still(self, fresh=False):
        self.n += 1
        return aim.Still(self.shots.pop(0) if len(self.shots) > 1 else self.shots[0])


class AimTest(unittest.TestCase):
    def test_colors_in_any_order(self):
        x, y = at(NAMES, "Cid Carter")
        f = aim.compare(still(page(), order="BGRx"), still(page(top=90), order="BGRx"), x, y, (W, H))
        self.assertEqual((f.say, f.x, f.y), ("moved", x, y + 30))

    def test_another_color_is_another_thing(self):
        x, y = at(NAMES, "Cid Carter")
        dot = lambda c: page(extra=lambda d: d.ellipse((380, 300, 420, 340), c))  # noqa: E731
        red, green = (200, 40, 40), (40, 122, 40)       # the same gray
        self.assertLess(abs(int(follow.gray(dot(red))[320, 400]) - int(follow.gray(dot(green))[320, 400])), 4)
        self.assertEqual(aim.compare(still(dot(red)), still(dot(green)), 400, 320, (W, H)).say, "changed")
        self.assertEqual(aim.compare(still(dot(red)), still(dot(red)), 400, 320, (W, H)).say, "same")
        self.assertEqual(aim.compare(still(page()), still(page(color=(30, 80, 205))), x, y, (W, H)).say, "same")       # lit up a little

    def test_letters_a_pixel_further_are_no_other_color(self):
        def button(color, dx=0.0):
            big = Image.new("RGB", (4 * W, 4 * H), "white")
            d = ImageDraw.Draw(big)
            d.rounded_rectangle((4 * 340, 4 * 280, 4 * 460, 4 * 324), 30, color)
            d.text((4 * (362 + dx), 4 * 292), "Follow", "white", ImageFont.load_default(4 * 19))
            return still(np.asarray(big.resize((W, H), Image.BOX)))
        blue, gray, green = (40, 90, 220), (120, 120, 120), (30, 140, 60)
        for dx in (0, 0.5, 1, 1.5):
            self.assertFalse(aim._other_tint(button(blue), 400, 302, button(blue, dx), 400, 302, (W, H)), dx)
            for other in (gray, green):
                self.assertTrue(aim._other_tint(button(blue), 400, 302, button(other, dx), 400, 302, (W, H)), (other, dx))

    def test_the_window_was_moved(self):
        def desk(dx, dy):
            im = np.full((H, W, 3), 90, np.uint8)
            im[50 + dy:450 + dy, 20 + dx:720 + dx] = page()[:400, 200:900]
            return im
        x, y = 20 + 795 - 200, 50 + at(NAMES, "Cid Carter")[1]
        f = aim.compare(still(desk(0, 0), (20, 50, 700, 400)), still(desk(130, 60), (150, 110, 700, 400)), x, y, (W, H))
        self.assertEqual((f.say, f.x, f.y), ("moved", x + 130, y + 60))

    def test_a_scaled_screen(self):
        x, y = at(NAMES, "Cid Carter")
        f = aim.compare(still(page(), (0, 0, W / 1.5, H / 1.5)), still(page(top=90), (0, 0, W / 1.5, H / 1.5)), x / 1.5, y / 1.5, (W / 1.5, H / 1.5))
        self.assertEqual((f.say, round(f.x * 1.5), round(f.y * 1.5)), ("moved", x, y + 30))

    def test_a_pointer_near_the_button_sets_no_line_apart(self):
        """Covered in one line only, a button looked like no other, and was "still there" with another name beside it: 88 of 300 went wrong."""
        import random
        r, found = random.Random(5), 0
        for n in range(40):
            names = r.sample(NAMES, 8)
            who, there = names[r.randrange(1, 6)], n % 2
            x, y = at(names, who)
            now = ["Zed Zorn", *names[:7]] if there else [q for q in names if q != who]
            (px, py) = hand = x + r.randrange(-60, 40), y + r.randrange(-20, 16)
            if n % 5 == 0:
                hand = x + r.randrange(-60, 40), y + r.randrange(-100, 100)

            def shot(those, px, py):
                s = still(page(those, extra=lambda d: d.polygon([(px, py), (px, py + 19), (px + 13, py + 13)], "black", "white")))
                s.hand = (px - 8, py - 2, 26, 26)
                return s
            f = aim.compare(shot(names, px, py), shot(now, *hand), x, y, (W, H))
            if f.say != "changed":
                self.assertTrue(there and abs(f.y - y - 60) < 2, (n, who, f))
                found += 1
        self.assertGreaterEqual(found, 19)

    def test_a_pointer_that_covers_the_word(self):
        x, y = at(NAMES, "Cid Carter")

        def shot(names=NAMES, top=60):
            s = still(page(names, top, extra=lambda d: d.polygon([(x, y), (x, y + 19), (x + 13, y + 13)], "black", "white")))
            s.hand = (x - 8, y - 2, 26, 26)
            return s
        f = aim.compare(shot(), shot(top=107), x, y, (W, H))
        self.assertEqual((f.say, f.x, f.y), ("moved", x, y + 47))
        self.assertEqual(aim.compare(shot(), shot([n for n in NAMES if n != "Cid Carter"]), x, y, (W, H)).say, "changed")
        self.assertEqual(aim.compare(shot(), shot(["Zed Zorn", *NAMES[:7]]), x, y, (W, H)).y, y + 60)

    def test_openviews_own_panel_does_not_count(self):
        x, y = at(NAMES, "Cid Carter")
        island = lambda d: d.rectangle((300, 180, 700, 230), "black")  # noqa: E731
        a, b = still(page()), still(page(extra=island))
        b.own = [(300, 180, 401, 51)]
        self.assertEqual(aim.compare(a, b, x, y, (W, H)).say, "same")

    def test_waits_until_a_page_rests(self):
        x, y = at(NAMES, "Cid Carter")
        b = Screen(page(top=70), page(top=85), page(top=97), page(top=107))
        with mock.patch.object(aim, "RESTS", 5):        # on a slow machine one look takes so long that it counts as moving for good
            f = aim.check(b, still(page()), x, y)
        self.assertEqual((f.say, f.x, f.y), ("moved", x, y + 47))

    def test_gone_for_good_is_refused_in_time(self):
        x, y = at(NAMES, "Cid Carter")
        f = aim.check(Screen(page(hide=("Cid Carter",))), still(page()), x, y, wait=0.4)
        self.assertEqual(f.say, "changed")

    def test_a_video_never_stands_still(self):
        rnd = np.random.default_rng(1)
        shots = [rnd.integers(0, 255, (H, W, 3), dtype=np.uint8) for _ in range(12)]
        was = still(shots[0])
        self.assertEqual(aim.check(Screen(*shots[2:]), was, 400, 300, before=still(shots[1]), wait=0.4).say, "same")
        self.assertEqual(aim.check(Screen(*shots[2:]), was, 400, 300, wait=0.4).say, "changed")              # it stood still when the model looked
        self.assertEqual(aim.check(Screen(*shots[2:]), was, 400, 300, again=True, wait=0.4).say, "same")     # and is refused once only

    def test_it_came_to_rest_long_ago(self):
        """A screen that stands still sends no more pictures, so the film ends in the middle of the movement. It was waited for, 0.35 s, for nothing."""
        x, y = at(NAMES, "Cid Carter")
        for ago, waits in ((1.5, False), (0.0, True)):
            end = time.monotonic() - ago
            way, asked = lead.Track([(end - 0.05 * i, x, y + 47 - 12 * i) for i in range(4)][::-1]), []
            b = Screen(page(top=107))
            b.still = lambda fresh=False, end=end: aim.Still(page(top=107), ts=end)          # the newest picture is as old as that
            with mock.patch.object(aim, "_followed", lambda *a: way), mock.patch.object(aim, "_ahead", lambda *a, **k: asked.append(1)), mock.patch.object(Film, "alive", lambda s: True):
                f = aim.check(b, still(page()), x, y)
            self.assertEqual((f.say, f.y, bool(asked)), ("moved", y + 47, waits), ago)

    def test_a_slow_look_is_not_the_only_one(self):
        """On a 4K screen one comparison takes longer than all of the waiting: the page had come to rest, and was called moving."""
        x, y = at(NAMES, "Cid Carter")
        real = aim.compare

        def slow(*a, **k):
            time.sleep(0.25)
            return real(*a, **k)
        with mock.patch.object(aim, "compare", slow):
            f = aim.check(Screen(page(top=90), page(top=107)), still(page()), x, y, wait=0.2)
        self.assertEqual((f.say, f.y), ("moved", y + 47))

    def test_the_film_does_not_overrule_the_words_of_the_line(self):
        """Lines that differ in one digit look the same to the film. It said the next one, and the two pictures knew better."""
        x, y = at(NAMES, "Cid Carter")
        a, b = still(page()), still(page(["Zed Zorn", *NAMES[:7]]))
        for where, agrees in ((y, True), (y + 60, True), (y + 120, True)):       # the film may be right, or wrong: then it has no say
            way = lead.Track([(b.ts - 0.3, x, y), (b.ts - 0.1, x, where), (b.ts, x, where)])
            with mock.patch.object(aim, "_followed", lambda *q: way):
                f = aim.compare(a, b, x, y, (W, H))
                self.assertEqual((f.y, aim._agrees(Screen(page()), a, b, x, y, f, (W, H))), (y + 60, agrees), where)
        with mock.patch.object(aim, "_followed", lambda *q: lead.Track([(b.ts - 0.3, x, y), (b.ts, x, y)])):
            self.assertIsNone(aim._by_film(Screen(b.pixels), a, x, y, (W, H)))                                    # it would have clicked the next person's button

    def test_stop_ends_the_wait(self):
        stop, x_y = threading.Event(), at(NAMES, "Cid Carter")
        stop.set()
        b = Screen(page(hide=("Cid Carter",)))
        self.assertEqual(aim.check(b, still(page()), *x_y, stop=stop, wait=30).say, "changed")


class Desk(FakeBackend):
    """The fake desktop with a picture that changes when the test says so."""
    frame_size = (W, H)

    def __init__(self, shot, els=()):
        super().__init__(els)
        self.shot = shot

    def screen_size(self): return W, H
    def frame(self): return self.shot, 0.0
    def windows(self): return [{**super().windows()[0], "box": (0, 0, W, H)}]


class NothingIsKeptTest(unittest.TestCase):
    """What the screen showed while the model was thinking is needed for its click. When the task is over it goes, also after an error."""
    def task(self, *steps, **kw):
        kept, brain = [], FakeBrain(steps)
        b = Desk(page())
        b.remember = lambda on=True, only=None: kept.append(on)
        a = Agent(b, brain, home="/tmp/x", options=Options(speed="fast", done_check=False), sandbox=True, **kw)
        try:
            a.run("look")
        except OSError:
            kept.append("error")
        return kept, a

    def test_when_the_task_is_done(self):
        kept, a = self.task({"action": "wait", "seconds": 0.1}, {"action": "done", "summary": "seen"})
        self.assertEqual((kept[:2], kept[-1], kept.count(False)), ([True, True], False, 1))
        self.assertIsNone(a._still)

    def test_after_an_error(self):
        def broken(): raise RuntimeError("the model service is gone")
        kept, a = self.task(broken)
        self.assertEqual((kept[0], kept[-1], kept.count(False)), (True, False, 1))
        self.assertIsNone(a._still)

        def island(state, text=""):
            if state == "acting":
                raise OSError("the island is gone")
        kept, a = self.task({"action": "wait", "seconds": 0.1}, on_status=island)
        self.assertEqual(kept, [True, False, "error"])
        self.assertIsNone(a._still)


class AgentTest(unittest.TestCase):
    def agent(self, shot):
        b = Desk(shot)
        a = Agent(b, None, home="/tmp/x", options=Options(), sandbox=True)
        a._fresh("follow Cid")
        a._blind_guess = lambda *k: False
        a._front = "w1"
        a._still = a._take_still()
        return a, b

    def do(self, a, **act):
        try:
            return a.execute({"thought": "", **act})
        except ValueError as e:
            return str(e)

    def grid(self, x, y): return {"x": x / W * 1000, "y": y / H * 1000}

    def test_clicks_where_it_is_now(self):
        x, y = at(NAMES, "Cid Carter")
        a, b = self.agent(page())
        self.do(a, action="click", **self.grid(x, y))
        self.assertEqual(b.did[-1], ("click", x, y))
        a, b = self.agent(page())
        b.shot = page(top=107)
        self.do(a, action="click", **self.grid(x, y))
        self.assertEqual(b.did[-1], ("click", x, y + 47))

    def test_too_late_for_something_that_moves(self):
        """The computer was busy between the aim and the press: it is aimed anew, and after three times the model hears of it."""
        x, y = at(NAMES, "Cid Carter")
        for late, clicks in ((0, 1), (2, 1), (3, 0)):
            a, b = self.agent(page())
            made, click = [], b.click

            def busy(*q, **k):
                made.append(q)
                if len(made) <= late:
                    raise Late("too late")
                click(*q, **k)
            b.click = busy
            with mock.patch.object(aim, "check", side_effect=lambda *q, **k: follow.Found("moves", x + 10 * len(made), y, "", 1.0, 1, 5.0)):
                said = self.do(a, action="click", **self.grid(x, y))
            self.assertEqual([q[:3] for q in b.did if q[0] == "click"], [("click", x + 10 * late, y)] * clicks, late)
            self.assertEqual("too late" in str(said), not clicks)

    def test_an_aim_that_came_to_nothing_does_not_hurry_the_next_action(self):
        x, y = at(NAMES, "Cid Carter")
        a, b = self.agent(page())
        b.click = lambda *q, **k: b.did.append(("click", *q[:2], b.hurry))
        a._safe_point = mock.Mock(side_effect=[(x, y), ValueError("under OpenView's own panel")])
        with mock.patch.object(aim, "check", return_value=follow.Found("moves", x + 10, y, "", 1.0, 1, 5.0)):
            self.assertIn("own panel", self.do(a, action="click", **self.grid(x, y)))
        self.assertEqual((b.did, b.hurry), ([], 5.0))
        a._safe_point = lambda *q: q
        self.do(a, action="click", **self.grid(x, y))
        self.assertEqual(b.did, [("click", x, y, 0.0)])

    def test_no_click_when_it_is_gone(self):
        x, y = at(NAMES, "Cid Carter")
        a, b = self.agent(page())
        b.shot = page([n for n in NAMES if n != "Cid Carter"])
        for more in (False, True):
            said = self.do(a, action="click", **self.grid(x, y))
            self.assertTrue(said.startswith("NOT clicked: what you pointed at changed"), said)
            self.assertEqual("keeps changing" in said, more)
        self.assertEqual(b.did, [])

    def test_a_word_read_from_the_picture_goes_along(self):
        x, y = at(NAMES, "Cid Carter")
        a, b = self.agent(page())
        e = el(1, "seen text", "Follow", box=(x - 30, y - 10, 60, 20))
        e.still = a._still
        b.shot = page(top=107)
        a._click_el(e)
        self.assertEqual((e.box, b.did[-1]), ((x - 30, y + 37, 60, 20), ("click", x, y + 47)))

    def test_look_does_not_take_what_stood_there_before(self):
        """The list says Bob's button is at y; by the time the picture is searched, the page moved and Cid's button stands there."""
        from unittest import mock
        x, y = at(NAMES, "Bob Baker")
        a, b = self.agent(page())
        a._rec = mock.Mock()
        for moved in (False, True):
            e = el(1, "push button", "Follow Bob", box=(x - 30, y - 10, 60, 20))
            e.acc = object()
            a._elements = {1: e}

            def now_at(q):
                q.box = (q.box[0], q.box[1] + (60 if moved else 0), *q.box[2:])
                return ""
            finder = mock.Mock(seconds=0.1)
            finder.find.side_effect = lambda cut, what: (x * cut.shape[1] / W, y * cut.shape[0] / H)
            with mock.patch.object(a, "_finder", return_value=finder), mock.patch("tandem.agent.a11y.now_at", now_at), \
                    mock.patch.object(a, "_front_hidden", return_value=False):
                act = {"look": "the follow button"}
                self.assertEqual(a._look_for(act), "")
            self.assertEqual(a._elements[act["id"]].role, "seen thing" if moved else "push button")

    def test_what_it_points_at_and_where_the_click_starts_from_are_one_picture(self):
        """Pictures arrive in the background. The list slides down, and a new picture comes while the one for the model is made ready."""
        from unittest import mock
        x, y = at(NAMES, "Cid Carter")
        a, b = self.agent(page())
        a._rec, b.snapshot = mock.Mock(), lambda *k, **q: []
        shots, windows = iter(page(top=60 + 9 * i) for i in range(1, 99)), b.windows

        def later():
            b.shot = next(shots)
            return windows()
        b.windows = later
        finder = mock.Mock(seconds=0.1)
        finder.find.side_effect = lambda cut, what: (x * cut.shape[1] / W, y * cut.shape[0] / H)       # it points at the button in the picture it was given
        with mock.patch.object(a, "_finder", return_value=finder), mock.patch.object(a, "_front_hidden", return_value=False):
            act = {"look": "the follow button"}
            self.assertEqual(a._look_for(act), "")
        self.assertTrue((a._elements[act["id"]].still.pixels == page()).all())
        frame, still, _ = a._model_frame(both=True)
        self.assertEqual(frame.shape, still.pixels.shape)

    def read(self, sees):
        """A page that tells nothing about itself: its words are read from its picture, and by the time they are, the list is 90 pixels further down."""
        x, y = at(NAMES, "Cid Carter")
        b, brain, order = Desk(page()), FakeBrain([]), []
        brain.sees, brain.img = sees, None
        a = Agent(b, brain, home="/tmp/x", options=Options(), sandbox=True)
        a._fresh("follow Cid")
        a._rec, a._front, b.snapshot = mock.Mock(), "w1", lambda *k, **q: []
        b.focus_boxes = lambda: [(0, 0, W - 100, H)]                  # a window of someone else stands at the right
        b.remember = lambda on=True, only=None: order.append(("film", on))
        frame = b.frame
        b.frame = lambda: order.append(("picture", int(b.shot is not first))) or frame()

        def slowly(picture, *k):
            b.shot = page(top=150)
            return [Element(0, "seen text", "Follow", (int(x) - 25, int(y) - 9, 50, 18), "firefox", 1, {"seen"}, win="Page")]
        first = b.shot
        with mock.patch.object(type(a.eyes), "can_read", return_value=True), mock.patch.object(type(a.eyes), "elements", side_effect=slowly):
            _, img, raw, shown = a.observe([], "follow Cid", [])
        return a, b, first, order, img, raw, shown[0]

    def test_words_that_were_read_and_the_picture_are_one_moment(self):
        """Reading them takes up to a second. The model saw the button in another place than the list said, and the click started from the wrong one."""
        for sees in (True, False):
            a, b, first, order, img, raw, word = self.read(sees)
            self.assertIs(word.still, a._still)
            self.assertTrue((a._still.pixels == first).all())
            self.assertIs(raw, first)                                # "did my click change anything" compares with the screen as it was, not with what the model may see of it
            self.assertEqual(order[-3:], [("film", True), ("picture", 0), ("picture", 0)], order)      # the film begins before that picture (small, and in full size), and not anew after it
            if sees:
                got = np.asarray(Image.open(io.BytesIO(base64.b64decode(img))).convert("RGB").resize((W, H))).astype(int)
                self.assertLess(np.abs(got - first)[:, :W - 100].mean(), 4)
                self.assertLess(got[:, W - 60:].max(), 60)           # and nothing of the other window
            with mock.patch.object(a, "_blind_guess", return_value=False):
                a._elements = {word.id: word}
                self.do(a, action="click", id=word.id)
            x, y = at(NAMES, "Cid Carter", 150)
            self.assertTrue(b.did and b.did[0][0] == "click" and abs(b.did[0][1] - x) < 3 and abs(b.did[0][2] - y) < 3, b.did)

    def test_both_ends_of_a_drag(self):
        (x, y), (u, v) = at(NAMES, "Bob Baker"), at(NAMES, "Eve Eaton")
        a, b = self.agent(page())
        b.shot = page(top=107)
        self.do(a, action="drag", **self.grid(x, y), to_x=u / W * 1000, to_y=v / H * 1000)
        self.assertEqual(b.did[-1], ("drag", x, y + 47, u, v + 47))

    def test_not_in_a_game_and_not_for_the_users_own_command(self):
        x, y = at(NAMES, "Cid Carter")
        for how in ("_game_seen", "_direct"):
            a, b = self.agent(page())
            b.shot = page(hide=("Cid Carter",))
            setattr(a, how, True)
            self.do(a, action="click", **self.grid(x, y))
            self.assertEqual(b.did[-1], ("click", x, y), how)


@unittest.skipIf(sys.platform == "win32", "the accessibility bus of Linux")
class ByNumberTest(unittest.TestCase):
    """A click by number: the program is asked where that line is now. The program is a stand-in on a bus of our own (test_bulk.py); its list is read as a real one."""
    FILES = ["report.odt", "budget.ods", "old-draft.txt", "thesis-final.pdf", "photos", "letter.docx"]

    def click(self, wanted, change, files=FILES):
        """The model decides on the line `wanted`, and meanwhile change(lines, line) happens. Which line was clicked, and what did the model hear?"""
        import test_bulk as tb
        from gi.repository import Atspi
        from tandem import a11y, bulk
        win, made = tb.Thing("frame", "Documents", (0, 0, W, H), [], tb.SHOWS | 2), []

        class Program(tb.Program):
            def answer(self, serial, path, what, words):
                if what != "GetChildren" or path != "/root/0":
                    return super().answer(serial, path, what, words)
                rows = b""
                for k in win.kids:                 # a line keeps its address, wherever it is
                    rows = tb.pad(rows, 8) + tb.pad(tb.text(":1.9"), 4) + tb.text(self.where[id(k)])
                return self.message(2, serial, "a(so)", struct.pack("<II", len(rows), 0) + rows)

        class Lib(tb.Lib):
            def get_child_at_index(self, i): return (kid := super().get_child_at_index(i)) and Lib(kid.prog, kid.path)
            def get_role_name(self): return self.prog.at[self.path].role
            def get_process_id(self): return 4242
            def get_toolkit_name(self): return "gtk"
            def get_state_set(self): return bulk.States(self.prog.at[self.path].states)
            def get_extents(self, *_): return bulk.Box(*self.prog.at[self.path].box)

        class Files(Desk):
            def snapshot(self, max_elems=400): return a11y.snapshot(screen=(W, H), pids={4242})

        def line(name):
            made.append(tb.Thing("push button", name, states=tb.SHOWS | 1 << 8 | 1 << 24))       # it can be pressed
            prog.put(made[-1], f"/root/0/{len(made)}")
            return made[-1]

        def draw():
            for i, k in enumerate(win.kids):
                k.box = (20, 60 + 40 * i, 600, 30)
            for k in made:
                if k not in win.kids:              # what is gone does not answer any more
                    prog.at.pop(prog.where[id(k)], None)

        def decide():
            n = next(int(q[1:q.index("]")]) for q in brain.seen[-1].splitlines() if repr(wanted) in q and q.startswith("["))
            change(win.kids, line)
            draw()
            return {"action": "click", "id": n}
        with tempfile.TemporaryDirectory(dir=fakes.TMP) as d:
            prog = Program(d, tb.Thing("application", "thunar", kids=[win]))
            win.kids += [line(n) for n in files]
            draw()
            desk = type("All", (), {"get_child_count": lambda s: 1, "get_child_at_index": lambda s, i: Lib(prog, "/root")})()
            b, brain = Files(page()), FakeBrain([decide, {"action": "done", "summary": "end"}])
            with mock.patch.dict(os.environ, {"AT_SPI_BUS_ADDRESS": f"unix:path={prog.path},guid=1", "TANDEM_BULK": "on"}), mock.patch.object(Atspi, "get_desktop", lambda i: desk), \
                    mock.patch.object(a11y.POPUPS, "pump", lambda *q: None), mock.patch.object(a11y.POPUPS, "alive", lambda *q: []):
                bulk.drop()
                Agent(b, brain, home="/tmp/x", options=Options(speed="fast", done_check=False), sandbox=True).run(f"open {wanted}")
                bulk.drop()
        return [win.kids[(q[2] - 60) // 40].name for q in b.did if q[0] == "click"], brain.seen[-1]

    def test_the_line_that_took_its_place_is_not_clicked(self):
        """22 December 2026: 'old-draft.txt' went away while the model was deciding, the lines moved up, and 'thesis-final.pdf' was opened."""
        hit, heard = self.click("old-draft.txt", lambda lines, line: lines.pop(2))
        self.assertEqual(hit, [])
        self.assertIn("'old-draft.txt' changed while you were deciding: it is no longer on the screen", heard)

    def test_the_line_went_somewhere_else(self):
        self.assertEqual(self.click("old-draft.txt", lambda lines, line: lines.pop(0))[0], ["old-draft.txt"])
        self.assertEqual(self.click("old-draft.txt", lambda lines, line: lines.insert(1, line("a new one")))[0], ["old-draft.txt"])

    def test_a_list_that_was_only_built_anew(self):
        """Many programs throw a list away and make the same one again when anything changes: every line is a new thing with an old name."""
        def anew(names):
            def change(lines, line): lines[:] = [line(n) for n in names]
            return change
        for now, clicked in ((self.FILES, True), (["a new one", *self.FILES], True), ([n for n in self.FILES if n != "old-draft.txt"], False)):
            self.assertEqual(self.click("old-draft.txt", anew(now))[0], ["old-draft.txt"] * clicked, now)
        twice = ["notes.txt", "budget.ods", "notes.txt", "photos"]
        self.assertEqual(self.click("notes.txt", anew(twice[1:]), twice)[0], [])       # one of the two is left: which one was meant?
        self.assertEqual(self.click("notes.txt", anew(twice), twice)[0], ["notes.txt"])            # both where they were
        self.assertEqual(self.click("notes.txt", anew(["a new one", *twice]), twice)[0], [])         # both somewhere else

if __name__ == "__main__":
    unittest.main()
