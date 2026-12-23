"""Asking the model as soon as the screen seems at rest, and looking again while it thinks (tandem/settle.py)."""
from __future__ import annotations

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.test_offline import TMP, FakeBackend, FakeBrain, el  # noqa: E402  (sets the test folders before anything of OpenView is loaded)
from tandem import settle  # noqa: E402
from tandem.agent import Agent, Options  # noqa: E402


class Clock:
    """Time that passes only when somebody waits, and a screen that is a function of it."""

    def __init__(self, paint):
        self.t, self.paint, self.n = 0.0, paint, 0

    def now(self): return self.t
    def sleep(self, s): self.t += s

    def frame(self):
        self.n += 1
        a = np.full((40, 64, 3), 200, np.uint8)
        self.paint(a, self.t)
        return a

    def look(self, before=True, own=lambda: ()):
        blank = np.full((40, 64, 3), 200, np.uint8)
        return settle.Look(self.frame, blank if before else None, own, clock=self.now, sleep=self.sleep)


def at(t0, value=0, until=9e9):
    def paint(a, t):
        if t0 <= t < until:
            a[10:30, 10:50] = value
    return paint


def flicker(until=9e9, box=(10, 30, 10, 50)):
    def paint(a, t):
        if t < until:
            a[box[0]:box[1], box[2]:box[3]] = 0 if round(t * 100) % 2 or round(t * 50) % 2 else 120
        else:
            a[box[0]:box[1], box[2]:box[3]] = 99
    return paint


class LookTest(unittest.TestCase):
    def wait(self, paint, **kw):
        c = Clock(paint)
        look = c.look(**kw)
        _, changed, secs, how = look.wait()
        return how, changed, secs

    def test_the_model_can_be_asked_a_tenth_of_a_second_after_the_step_shows(self):
        how, changed, secs = self.wait(at(0.05))
        self.assertEqual((how, changed), ("soon", True))
        self.assertTrue(0.14 < secs < 0.22, secs)

    def test_a_step_that_does_nothing_is_not_waited_for_long(self):
        how, changed, secs = self.wait(lambda a, t: None)
        self.assertEqual((how, changed), ("nothing", False))
        self.assertTrue(0.34 < secs < 0.42, secs)

    def test_an_animation_is_waited_for_and_an_endless_one_is_not(self):
        how, changed, secs = self.wait(flicker(0.3))
        self.assertEqual((how, changed), ("soon", True))
        self.assertTrue(0.38 < secs < 0.48, secs)
        how, _, secs = self.wait(flicker())
        self.assertEqual(how, "moving")
        self.assertTrue(0.58 < secs < 0.66, secs)

    def test_something_that_only_flashed_is_no_change(self):
        how, changed, _ = self.wait(at(0.04, until=0.1))
        self.assertEqual((how, changed), ("nothing", False))

    def test_a_blinking_caret_is_no_movement(self):
        def caret(a, t):
            if int(t * 10) % 2:
                a[10:26, 20:22] = 0
        self.assertEqual(self.wait(caret)[0], "nothing")

    def test_openviews_own_island_does_not_count_wherever_it_goes(self):
        c = Clock(flicker(box=(0, 20, 0, 60)))
        self.assertEqual(c.look(own=lambda: [(0, 0, 60, 20)]).wait()[3], "nothing")
        c = Clock(lambda a, t: a.__setitem__((slice(0, 10) if t < 0.1 else slice(30, 40), slice(0, 60)), 0))      # it steps aside
        self.assertEqual(c.look(own=lambda: [(0, 0, 60, 10) if c.t < 0.1 else (0, 30, 60, 10)]).wait()[3], "nothing")

    def test_nobody_waits_for_the_end_of_what_never_ends(self):
        """22 December 2026: a page with a video on it. Each answer waited up to 1.5 s for a rest that could not come, and the early way was slower than the careful one."""
        for paint, longest in ((flicker(), 0.05), (flicker(1.6), 0.05), (flicker(0.5), 0.3)):           # endless; endless as far as one can know; soon over
            c = Clock(paint)
            look = c.look()
            while c.t < (1.2 if longest < 0.1 else 0.4):
                c.t += 0.03
                look.see()
            t = c.t
            look.rest()
            self.assertLess(c.t - t, longest + (0.1 if longest > 0.1 else 0))

    def test_stop_ends_the_wait(self):
        stop = threading.Event()
        stop.set()
        c = Clock(flicker())
        self.assertEqual(c.look().wait(stop=stop)[3], "stopped")
        self.assertLess(c.t, 0.05)


def many(n, role="paragraph", name="line"): return [el(i, role, f"{name} {i}") for i in range(1, n + 1)]


class DiffersTest(unittest.TestCase):
    def d(self, was, now, later=False): return settle.differs(settle.keys(was), settle.keys(now), later)

    def test_right_after_a_step_every_word_counts(self):
        a = [el(1, "label", "Total 20"), el(2, "button", "Pay")]
        self.assertFalse(self.d(a, list(reversed(a))))
        self.assertTrue(self.d(a, [el(1, "label", "Total 30"), el(2, "button", "Pay")]))
        self.assertTrue(self.d([el(1, "entry", "Name")], [el(1, "entry", "Name", value="Sam")]))
        self.assertTrue(self.d([el(1, "check box", "News")], [el(1, "check box", "News", states=("checked",))]))
        self.assertFalse(self.d([el(1, "button", "Pay")], [el(9, "button", "Pay", box=(300, 10, 100, 30))]))        # it moved: that is looked up again at the click

    def test_a_clock_does_not_count(self):
        self.assertFalse(self.d([el(1, "label", "14:02")], [el(1, "label", "14:03")]))
        self.assertFalse(self.d([el(1, "label", "posted 12 seconds ago")], [el(1, "label", "posted 13 seconds ago")]))
        self.assertTrue(self.d([el(i, "label", f"1{i}:02") for i in range(6)], [el(i, "label", f"1{i}:03") for i in range(6)]))

    def test_later_only_what_can_be_used_or_must_be_answered_counts(self):
        a = many(5)
        self.assertFalse(self.d(a, a + [el(9, "paragraph", "a new message")], later=True))
        self.assertFalse(self.d(a, a + [el(9, "link", "an advertisement")], later=True))
        self.assertTrue(self.d(a, a + [el(9, "button", "Accept")], later=True))
        dialog = el(9, "label", "Connection lost")
        dialog.layer = 0
        self.assertTrue(self.d(a, a + [dialog], later=True))
        self.assertTrue(self.d(a, many(9, name="another page"), later=True))

    def test_what_is_done_to_the_list_for_the_model_is_no_change(self):
        els = [el(1, "terminal", "Terminal", value="$ ls"), el(2, "entry", "")]
        k = settle.keys(els)
        els[0].value, els[1].name = "[older lines] $ ls", "Street"
        self.assertEqual(k, settle.keys([el(1, "terminal", "Terminal", value="$ ls"), el(2, "entry", "")]))

    def test_the_log_gets_no_texts(self):
        said = self.d([el(1, "label", "My secret diary")], [el(1, "label", "PIN 4921"), el(2, "button", "Pay Sam")])
        self.assertFalse(any(w in said for w in ("secret", "4921", "Sam")), said)
        self.assertIn("label", said)


class RepaintedTest(unittest.TestCase):
    """Which changes of the picture alone are worth a new question? The list of elements stayed the same."""
    window = (0, 40, 640, 360)

    def new(self, *boxes, color=(0, 150, 0), window=None, was=240):
        a = np.full((400, 640, 3), was, np.uint8)
        b = a.copy()
        for x, y, w, h in boxes:
            b[y:y + h, x:x + w] = color
        return settle.repainted(a, b, window or self.window)

    def test_one_large_thing_is_new(self):
        self.assertTrue(self.new((40, 60, 560, 320)))                                             # a photo
        self.assertTrue(self.new((200, 60, 240, 320)))                                            # one in portrait
        self.assertTrue(self.new((100, 45, 440, 350), color=(255, 255, 255), was=225))            # a white page on light grey
        self.assertTrue(self.new((10, 60, 280, 300), window=(0, 40, 300, 360)))                   # in a small window beside another one

    def test_many_small_ones_are(self):
        self.assertFalse(self.new(*[(20 + 155 * i, 60 + 110 * j, 120, 80) for i in range(4) for j in range(3)]))       # the pictures of a shop
        self.assertFalse(self.new((20, 60, 600, 90)))                                             # a banner
        self.assertFalse(self.new(*[(40, 60 + 24 * i, 500, 10) for i in range(13)]))              # lines of text: the list tells them
        self.assertFalse(self.new((0, 0, 640, 40)))                                               # outside of the window
        self.assertFalse(self.new())

    def test_a_window_at_the_edge_and_a_tiny_one(self):
        self.assertFalse(self.new((0, 0, 640, 400), window=(-500, -300, 510, 310)))
        self.assertTrue(self.new((0, 0, 640, 400), window=(-300, 100, 640, 600)))


class SecondTest(unittest.TestCase):
    """The second look, with a clock of its own."""

    def second(self, paint, lists, sure=False, picture=None, window=None):
        """lists: {time: elements from then on}; their window is w1, or w2 for a tuple."""
        c = Clock(paint)
        look = c.look()
        self.reads = 0

        def read():
            self.reads += 1
            now = [v for t, v in sorted(lists.items()) if t <= c.t][-1]
            return (settle.keys(now[0]), now[1]) if isinstance(now, tuple) else (settle.keys(now), "w1")
        return c, settle.Second(look, read, settle.keys(lists[0]), "w1", sure, picture, **({"window": window} if window else {}))

    def think(self, c, s, secs):
        end = c.t + secs
        while c.t < end:
            c.t += 0.03
            if why := s():
                return why, round(c.t, 2)
        return "", round(c.t, 2)

    def test_a_screen_that_stays_is_read_once_more_and_then_left_alone(self):
        c, s = self.second(lambda a, t: None, {0: many(5)})
        self.assertEqual(self.think(c, s, 3)[0], "")
        self.assertEqual(self.reads, 1)
        self.assertEqual((s.last(), self.reads, s.sure), ("", 1, True))

    def test_a_page_that_comes_later_is_noticed_as_soon_as_it_rests(self):
        c, s = self.second(at(0.5), {0: many(5), 0.5: many(5, name="other")})
        why, t = self.think(c, s, 3)
        self.assertTrue(why)
        self.assertTrue(0.75 <= t <= 0.85, t)

    def test_an_answer_that_comes_before_the_second_look_waits_for_it(self):
        c, s = self.second(at(0.1), {0: many(5), 0.1: many(5, name="other")})
        self.assertEqual(self.think(c, s, 0.12)[0], "")
        self.assertTrue(s.last())
        self.assertLess(c.t, 0.4)

    def test_movement_at_the_very_end_counts_too(self):
        c, s = self.second(at(1.0), {0: many(5), 1.0: [el(1, "button", "Accept")]})
        self.assertEqual(self.think(c, s, 0.97)[0], "")
        c.t = 1.01
        self.assertTrue(s.last())

    def test_an_endless_movement_costs_no_wait(self):
        c, s = self.second(flicker(), {0: many(5)})
        self.assertEqual(self.think(c, s, 3)[0], "")
        self.assertTrue(3 <= self.reads <= 5, self.reads)
        t = c.t
        self.assertEqual(s.last(), "")
        self.assertLess(c.t - t, 0.05)

    def test_another_window_in_front(self):
        c, s = self.second(at(1.0), {0: many(5), 1.0: (many(5), "w2")}, sure=True)
        self.assertIn("another window", self.think(c, s, 3)[0])

    def test_once_it_was_at_rest_a_new_line_of_text_does_not_count_but_a_button_does(self):
        c, s = self.second(at(1.0), {0: many(5), 1.0: many(6)})
        self.assertEqual(self.think(c, s, 3)[0], "")
        c, s = self.second(at(1.0), {0: many(5), 1.0: many(5) + [el(9, "button", "Accept")]})
        self.assertTrue(self.think(c, s, 3)[0])

    def test_a_sheet_whose_cells_are_not_in_the_list(self):
        blank = np.full((40, 64, 3), 200, np.uint8)
        c, s = self.second(at(0.1), {0: many(2)}, picture=blank)
        self.assertIn("picture", self.think(c, s, 3)[0])
        c, s = self.second(lambda a, t: None, {0: many(2)}, picture=blank)
        self.assertEqual(self.think(c, s, 3)[0], "")

    def test_a_photo_that_comes_after_the_question(self):
        """The buttons around it were there at once, the photo 0.6 s later: "the window is empty" was the answer (22 December 2026)."""
        blank = np.full((40, 64, 3), 200, np.uint8)
        shown = blank, (0, 0, 64, 40)
        for came in (0.1, 0.6, 1.5):
            c, s = self.second(at(came), {0: many(3)}, window=shown)
            why, t = self.think(c, s, 3)
            self.assertIn("picture", why)
            self.assertLess(t, came + 0.35)
        c, s = self.second(at(0.6), {0: many(3)})                                                  # a model that was not shown the picture
        self.assertEqual(self.think(c, s, 3)[0], "")
        c, s = self.second(lambda a, t: a.__setitem__((slice(10, 14), slice(10, 50)), 0) if t > 0.6 else None, {0: many(3)}, window=shown)       # something small
        self.assertEqual(self.think(c, s, 3)[0], "")

    def test_what_is_only_there_for_a_moment(self):
        """The screen is read when it has come to rest, not at the first movement: a question was asked anew for a button that flashed up."""
        c, s = self.second(at(1.5, until=1.6), {0: many(3), 1.5: many(3) + [el(9, "button", "Loading")], 1.6: many(3)})
        self.assertEqual((self.think(c, s, 3)[0], self.reads), ("", 2))
        for secs in (0.69, 0.7, 0.71, 0.72, 0.73, 0.75):                                            # it is read while it moves, and that was its last movement
            c, s = self.second(lambda a, t: a.__setitem__((slice(10, 30), slice(10, 50)), 0 if int(t * 50) % 2 else 120) if t < secs else None, {0: many(3), secs + 0.05: many(3) + [el(9, "button", "Accept")]})
            self.assertTrue(self.think(c, s, 3)[0], secs)

    def test_what_moves_all_the_time_is_not_another_picture(self):
        """The dashes that run around copied cells: every early question of a task was asked twice for them."""
        blank = np.full((40, 64, 3), 200, np.uint8)
        c, s = self.second(flicker(box=(8, 10, 4, 60)), {0: many(2)}, picture=blank)
        self.assertEqual((self.think(c, s, 3)[0], s.last()), ("", ""))
        c, s = self.second(flicker(box=(2, 38, 2, 62)), {0: many(2)}, window=(blank, (0, 0, 64, 40)))       # a video
        self.assertEqual((self.think(c, s, 3)[0], s.last()), ("", ""))

    def test_a_window_that_cannot_be_read_just_now_is_read_again(self):
        c = Clock(lambda a, t: None)
        said = [OSError("closing"), (settle.keys(many(3)), "w1")]

        def read():
            x = said.pop(0)
            if isinstance(x, Exception):
                raise x
            return x
        s = settle.Second(c.look(), read, settle.keys(many(3)), "w1")
        self.assertEqual(self.think(c, s, 2)[0], "")
        self.assertEqual(said, [])


class Slow(FakeBrain):
    """A cloud model: it takes its time, and a question to it can be dropped."""
    hasty = True

    def __init__(self, script, secs=0.7):
        super().__init__([])
        self.script, self.secs, self.asked_at = script, secs, []

    def decide(self, obs, img=None):
        self.asked_at.append(time.time())
        self.seen.append(obs)
        s = self.script(obs) if callable(self.script) else self.script.pop(0) if self.script else {"action": "done", "summary": "end"}
        time.sleep(self.secs)
        return dict(s), self.secs, ""


class Page(FakeBackend):
    """After each click the pages follow at their times. pages: [(seconds after the click, picture, elements)]"""

    def __init__(self, first, pages):
        super().__init__(first)
        self.pages, self.t0 = pages, None

    def click(self, x, y, **kw):
        super().click(x, y, **kw)
        if self.t0 is None:
            self.t0 = time.time()

    def now(self):
        t = time.time() - self.t0 if self.t0 else -1
        return [p for p in self.pages if p[0] <= t][-1:] or None

    def frame(self):
        p = self.now()
        return (np.full((40, 64, 3), p[0][1], np.uint8), time.time()) if p else super().frame()

    def snapshot(self, max_elems=400):
        p = self.now()
        self.els = p[0][2] if p else self.els
        return super().snapshot(max_elems)


def go(b, brain, goal="do it", **kw):
    a = Agent(b, brain, home=tempfile.mkdtemp(dir=TMP), options=Options(done_check=False, **kw))
    log = []
    a.log = log
    return a, a.run(goal)


def by_screen(*rules):
    """A model that does what fits the screen: the first rule whose word is among the elements."""
    def decide(obs):
        screen = obs.split("ELEMENTS:")[-1].split("HISTORY:")[0]
        return next((act for word, act in rules if word in screen), {"action": "done", "summary": "end"})
    return decide


class AgentTest(unittest.TestCase):
    search = [el(1, "button", "Search")]
    old = [el(1, "button", "Search"), el(2, "label", "just a moment")]
    new = [el(1, "link", "Result one"), el(2, "button", "Open first")]

    def test_it_asks_early_and_again_when_the_page_came_after_the_question(self):
        b = Page(self.search, [(0, 90, self.old), (0.5, 160, self.new)])
        brain = Slow(by_screen(("Open first", {"action": "click", "id": 2}), ("Search", {"action": "click", "id": 1})))
        b.els[0].box = (10, 10, 100, 30)
        a, r = go(b, brain, max_steps=2, hard_steps=2)
        self.assertEqual(len(b.did), 2, (b.did, r))
        self.assertIn("just a moment", brain.seen[1])
        self.assertIn("Open first", brain.seen[2])                  # the question of the second step was asked anew
        self.assertNotIn("just a moment", brain.seen[2].split("HISTORY:")[0])
        early, again = brain.asked_at[1] - b.t0, brain.asked_at[2] - b.t0
        self.assertLess(early, 0.35)
        self.assertTrue(0.74 < again < 1.1, again)
        self.assertEqual(brain.seen[2].count("click button 'Search'"), 1)
        self.assertIn("Open first", brain.seen[2].split("HISTORY:")[1])       # what the step did is told about the new screen, not about the one in between
        self.assertNotIn("just a moment", brain.seen[2].split("HISTORY:")[1])

    def test_the_model_answers_about_the_photo_and_not_about_the_empty_window(self):
        bar = [el(i, "button", n) for i, n in enumerate(("Open", "Zoom in", "Zoom out", "Rotate", "Next picture"), 1)]
        for sees, questions in ((True, 3), (False, 2)):                                            # one that gets no pictures is not asked again for one
            b = Page([el(1, "list item", "holiday.jpg")], [(0, 90, bar), (0.5, 160, bar)])
            b.els[0].box = (10, 10, 100, 30)
            brain = Slow(by_screen(("Zoom in", {"action": "done", "summary": "end"}), ("holiday", {"action": "double_click", "id": 1})), 0.8)
            brain.sees = sees
            a, r = go(b, brain, goal="what does holiday.jpg show?", speed="default")
            self.assertEqual(len(brain.asked_at), questions, sees)
            self.assertLess(brain.asked_at[1] - b.t0, 0.35)
        self.assertEqual(a._early, [0, 1])

    def test_a_question_about_a_screen_that_is_gone_is_dropped_at_once(self):
        b = Page(self.search, [(0, 90, self.old), (0.5, 160, self.new)])
        brain = Slow(by_screen(("Open first", {"action": "done", "summary": "end"}), ("Search", {"action": "click", "id": 1})), 2.0)
        a, r = go(b, brain)
        self.assertEqual(len(brain.asked_at), 3)
        self.assertLess(brain.asked_at[2] - b.t0, 1.3)              # it does not wait for the answer it cannot use

    def test_where_it_is_not_asked_early(self):
        a = Agent(Page(self.search, []), Slow([]), home=tempfile.mkdtemp(dir=TMP), options=Options(done_check=False))
        self.assertTrue(a._hasty("click"))
        for early, right, ok in ((3, 0, True), (4, 0, False), (4, 1, True), (9, 4, False)):       # nearly always too early in this task: it only costs questions
            a._early = [early, right]
            self.assertEqual(a._hasty("click"), ok, (early, right))
        a._early = [0, 0]
        self.assertFalse(a._hasty("wait"))
        for name in ("_sight", "_canvas", "_game_seen", "_game_mouse"):                           # only the picture tells what is there
            was = getattr(a, name)
            setattr(a, name, True)
            self.assertFalse(a._hasty("click"), name)
            setattr(a, name, was)
        self.assertTrue(a._hasty("click"))

    def test_a_screen_that_is_at_rest_is_asked_about_once(self):
        b = Page(self.search, [(0, 90, self.new)])
        brain = Slow(by_screen(("Open first", {"action": "done", "summary": "end"}), ("Search", {"action": "click", "id": 1})))
        a, r = go(b, brain)
        self.assertEqual(len(brain.seen), 2)
        self.assertEqual(a._early, [0, 1])
        self.assertLess(brain.asked_at[1] - b.t0, 0.35)

    def test_an_answer_about_a_screen_that_is_gone_is_never_carried_out(self):
        gone = [el(1, "button", "Delete everything")]
        b = Page(self.search, [(0, 90, gone), (0.6, 160, [el(1, "button", "Keep"), el(2, "label", "All is well")])])
        brain = Slow(by_screen(("Delete everything", {"action": "click", "id": 1}), ("All is well", {"action": "done", "summary": "kept"}), ("Search", {"action": "click", "id": 1})), 0.65)
        a, r = go(b, brain, goal="delete everything")
        self.assertEqual(len(b.did), 1, b.did)
        self.assertEqual(r.get("summary"), "kept")

    def test_a_page_that_never_stops_changing_is_asked_about_three_times_at_most(self):
        class Ticker(Page):
            def snapshot(self, max_elems=400):
                if self.t0:
                    self.els = [el(1, "button", f"Offer {int((time.time() - self.t0) * 10)}"), el(2, "label", "prices")]
                return FakeBackend.snapshot(self, max_elems)

            def frame(self):
                return (np.full((40, 64, 3), int((time.time() - self.t0) * 10) % 5 * 50, np.uint8), time.time()) if self.t0 else super().frame()
        b = Ticker(self.search, [(0, 90, self.old)])
        brain = Slow(by_screen(("prices", {"action": "scroll", "dy": 1}), ("Search", {"action": "click", "id": 1})), 1.0)
        a, r = go(b, brain, max_steps=2, hard_steps=2)
        self.assertEqual(len(brain.seen), 4)                        # one for the first step, three for the second
        self.assertEqual(a._early[0], 2)

    def test_the_second_step_of_a_series_is_not_done_on_a_screen_in_between(self):
        b = Page(self.search, [(0, 90, self.new)])
        brain = Slow([{"action": "click", "id": 1, "more": [{"action": "click", "id": 1}]}, {"action": "done", "summary": "end"}])
        a, r = go(b, brain)
        self.assertEqual(len(b.did), 1)                             # what was sent along does not fit the new page
        self.assertEqual(len(brain.seen), 2)

    def test_stop_and_a_word_of_the_user_come_through_while_it_is_asked(self):
        b = Page(self.search, [(0, 90, self.old), (0.5, 160, self.new)])
        brain = Slow(by_screen(("Open first", {"action": "click", "id": 2}), ("Search", {"action": "click", "id": 1})), 5)
        brain.secs = 0.3
        a = Agent(b, brain, home=tempfile.mkdtemp(dir=TMP), options=Options(done_check=False))
        t = threading.Thread(target=lambda: setattr(a, "said", a.run("do it")))
        t.start()
        while b.t0 is None:
            time.sleep(0.01)
        brain.secs = 5
        time.sleep(0.4)
        a.stop_event.set()
        t0 = time.time()
        t.join(3)
        self.assertLess(time.time() - t0, 0.5)
        self.assertEqual(a.said["status"], "stopped")

    def test_not_with_a_model_on_this_computer_and_not_when_switched_off(self):
        for brain_hasty, on in ((False, True), (True, False)):
            b = Page(self.search, [(0, 90, self.new)])
            brain = Slow(by_screen(("Open first", {"action": "done", "summary": "end"}), ("Search", {"action": "click", "id": 1})), 0.1)
            brain.hasty = brain_hasty
            a, r = go(b, brain, hasty=on)
            self.assertGreater(brain.asked_at[1] - b.t0, 0.36)
            self.assertEqual(a._early, [0, 0])

    def test_a_step_said_to_have_done_nothing_is_corrected(self):
        b = Page(self.search, [(0, 0, self.search), (0.6, 160, self.new)])
        b.n = 0
        b._do = lambda *x: b.did.append(x)              # the click itself shows nothing
        brain = Slow(by_screen(("Open first", {"action": "done", "summary": "end"}), ("Search", {"action": "click", "id": 1})))
        a, r = go(b, brain)
        self.assertIn("(screen did not change)", brain.seen[1])
        self.assertNotIn("(screen did not change)", brain.seen[2])
        self.assertIn("Then on the screen", brain.seen[2])

    def test_a_screen_that_says_it_is_busy_is_waited_for(self):
        class Loads(Page):
            def frame(self):
                t, self.looks = time.time() - self.t0 if self.t0 else -1, getattr(self, "looks", 0) + 1
                return (np.full((40, 64, 3), self.looks % 2 * 90 + 40, np.uint8), time.time()) if 0 <= t < 1.4 else super().frame()
        b = Loads(self.search, [(0, 90, [el(1, "label", "Loading results")]), (1.4, 160, self.new)])
        brain = Slow(by_screen(("Loading", {"action": "wait"}), ("Open first", {"action": "done", "summary": "end"}), ("Search", {"action": "click", "id": 1})), 0.2)
        a, r = go(b, brain)
        self.assertEqual(len(brain.seen), 2, [s.split("ELEMENTS:")[-1][:200] for s in brain.seen])


if __name__ == "__main__":
    unittest.main()
