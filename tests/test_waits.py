"""How long OpenView waits, and for what: a program that is starting, a small change on the screen, a window that is one large text field."""
import subprocess
import sys
import time as real_time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.fakes import TMP, FakeBackend, FakeBrain, el  # noqa: E402  (first: it points the data folder somewhere else)
from tandem import agent as agent_mod, settle, vision  # noqa: E402
from tandem.agent import Agent, Options  # noqa: E402


class Clock:
    """Time that passes only while somebody sleeps."""

    def __init__(self):
        self.now, self.at = 1000.0, []

    def time(self): return self.now
    monotonic = time

    def sleep(self, s):
        self.now += s
        for t, do in [x for x in self.at if x[0] <= self.now]:
            self.at.remove((t, do))
            do()

    def later(self, s, do): self.at.append((self.now + s, do))
    def __getattr__(self, name): return getattr(real_time, name)


class Screen(FakeBackend):
    """A desktop with a list of windows: [number, title, program]; the last one is in front."""

    def __init__(self, *wins):
        super().__init__([])
        self.wins = [list(w) for w in wins]

    def windows(self):
        return [{"id": i, "title": t, "app": a, "cls": a, "pid": 100 + i, "box": (0, 0, 640, 400), "active": n == len(self.wins) - 1} for n, (i, t, a) in enumerate(self.wins)]

    def active_window(self): return self.windows()[-1] if self.wins else None
    def focus_window(self, title, wid=None): return False


class Ended(subprocess.Popen):
    """A program that is over after some (pretended) seconds."""

    def __init__(self, clock, code, after=0.05): self.clock, self.code, self.end = clock, code, clock.now + after
    def poll(self): return self.code if self.clock.now >= self.end else None
    def __del__(self): pass


class OpenAppTest(unittest.TestCase):
    def start(self, screen, plan, app="text editor", code=None, after=0.05, text=None):
        """plan(clock, screen): what happens after the start. -> (what is said, seconds)"""
        clock = Clock()
        a = Agent(screen, FakeBrain([]), home=TMP, options=Options(speed="fast"),
                  launcher=lambda *_: plan(clock, screen) or (Ended(clock, code, after) if code is not None else None))
        a._fresh("open it")
        self.agent = a
        with mock.patch.object(agent_mod, "time", clock):
            t = clock.now
            said = a.execute({"action": "open_app", "app": app, "text": text})
            return said, clock.now - t

    def test_as_soon_as_the_window_is_there_and_keeps_its_title(self):
        def plan(c, s):
            c.later(0.2, lambda: s.wins.append([2, "Untitled 1 - Mousepad", "mousepad"]))
        said, t = self.start(Screen([1, "Page", "firefox"]), plan)
        self.assertEqual(said, "opened text editor: window 'Untitled 1 - Mousepad'")
        self.assertLess(t, 0.5)

    def test_a_title_that_is_still_changing_is_waited_for(self):
        def plan(c, s):
            c.later(0.2, lambda: s.wins.append([2, "Mozilla Firefox", "firefox"]))
            c.later(0.32, lambda: s.wins.__setitem__(-1, [2, "Weather — Mozilla Firefox", "firefox"]))
        said, t = self.start(Screen([1, "notes.txt - Mousepad", "mousepad"]), plan, app="browser", text="https://weather.example")
        self.assertIn("'Weather — Mozilla Firefox'", said)
        self.assertLess(t, 0.7)

    def test_a_window_that_stays_behind_is_named_after_a_moment(self):
        said, t = self.start(Screen([1, "Page", "firefox"]), lambda c, s: c.later(0.1, lambda: s.wins.insert(0, [2, "Untitled 1 - Mousepad", "mousepad"])))
        self.assertEqual(said, "opened text editor: window 'Untitled 1 - Mousepad'")
        self.assertLess(t, 0.9)

    def test_another_program_that_changes_its_title_is_not_taken_for_it(self):
        """A song that ends in a player behind, a page in front that has loaded: neither is the editor."""
        def plan(c, s):
            c.later(0.1, lambda: s.wins.__setitem__(0, [3, "Song 2 - Player", "player"]))
            c.later(0.15, lambda: s.wins.__setitem__(1, [1, "Page (1)", "firefox"]))
            c.later(0.9, lambda: s.wins.append([2, "Untitled 1 - Mousepad", "mousepad"]))
        said, _ = self.start(Screen([3, "Song 1 - Player", "player"], [1, "Page", "firefox"]), plan)
        self.assertEqual(said, "opened text editor: window 'Untitled 1 - Mousepad'")

    def test_a_new_tab_in_the_open_browser_counts(self):
        def plan(c, s): c.later(0.2, lambda: s.wins.__setitem__(-1, [1, "Weather — Mozilla Firefox", "firefox"]))
        said, t = self.start(Screen([1, "News — Mozilla Firefox", "firefox"]), plan, app="browser", text="https://weather.example", code=0)
        self.assertIn("window 'Weather — Mozilla Firefox'", said)
        self.assertLess(t, 0.6)

    def test_a_program_that_only_brings_its_old_window_forward(self):
        """It handed over to the copy that was open already and ended: 12 seconds of waiting for a new window were for nothing."""
        def plan(c, s): c.later(0.2, lambda: s.wins.append(s.wins.pop(0)))
        said, t = self.start(Screen([2, "Calculator", "kcalc"], [1, "Page", "firefox"]), plan, app="file manager", code=0)
        self.assertEqual(said, "it was already open; the window in front is now 'Calculator'")
        self.assertLess(t, 1.0)

    @unittest.skipIf(sys.platform == "win32", "Windows does not tell how a program it opened has ended")
    def test_a_program_that_ends_without_a_window(self):
        said, t = self.start(Screen([1, "Page", "firefox"]), lambda c, s: None, code=127)
        self.assertRegex(said, r"^error: text editor ended at once \(code 127\) and opened no window; the window in front is 'Page'")
        self.assertLess(t, 1.5)
        said, t = self.start(Screen([1, "Page", "firefox"]), lambda c, s: None, code=0)
        self.assertIn("a copy of it that was open already took over", said)
        self.assertLess(t, 5)

    def test_a_slow_start_is_still_waited_for(self):
        said, t = self.start(Screen([1, "Page", "firefox"]), lambda c, s: c.later(9, lambda: s.wins.append([2, "big.txt - Mousepad", "mousepad"])))
        self.assertIn("opened text editor", said)
        said, t = self.start(Screen([1, "Page", "firefox"]), lambda c, s: None)
        self.assertIn("no new window appeared yet", said)
        self.assertAlmostEqual(t, 12, delta=0.2)

    def test_stop_ends_the_wait(self):
        said, t = self.start(Screen([1, "Page", "firefox"]), lambda c, s: c.later(1, lambda: self.agent.stop_event.set()))
        self.assertTrue(said.startswith("NOT done: stopped"), said)
        self.assertLess(t, 1.2)


class AnotherPictureTest(unittest.TestCase):
    def setUp(self):
        self.a = np.full((800, 1280, 3), 255, np.uint8)

    def differs(self, *boxes):
        b = self.a.copy()
        for x, y, w, h in boxes:
            b[y:y + h, x:x + w] = 0
        return vision.another(self.a, b)

    def test_a_letter_counts_and_a_blinking_caret_does_not(self):
        self.assertFalse(self.differs())
        for x in (50, 51):
            for w in (1, 2):
                self.assertFalse(self.differs((x, 100, w, 18)), (x, w))
        self.assertTrue(self.differs((50, 100, 6, 2), (50, 106, 6, 2)))                 # a dash or an x that became a blank
        self.assertTrue(self.differs((50, 100, 2, 18), (90, 100, 2, 18)))              # the caret is somewhere else now
        self.assertTrue(self.differs((50, 100, 60, 12)))
        self.assertTrue(vision.another(self.a, self.a[:400]))

    def test_one_changed_letter_ends_the_wait_after_a_step(self):
        """"[x] Passport" became "[ ] Passport": it counted as "nothing happened", and the model was told so."""
        clock, now = Clock(), self.a.copy()
        now[100:109:2, 50:57] = 0
        look = settle.Look(lambda: now, self.a, clock=clock.time, sleep=clock.sleep)
        _, changed, t, how = look.wait()
        self.assertEqual((changed, how), (True, "soon"))
        self.assertLess(t, 0.2)
        b = FakeBackend()
        b.frame = lambda: (now, 0.0)
        self.assertTrue(vision.wait_settled(b, self.a, quiet=0.05)[1])

    def test_a_blinking_caret_is_neither_a_change_nor_unrest(self):
        clock, dark = Clock(), self.a.copy()
        dark[100:118, 50:52] = 0
        look = settle.Look(lambda: dark if int(clock.now * 5) % 2 else self.a, self.a, clock=clock.time, sleep=clock.sleep)
        _, changed, t, how = look.wait()
        self.assertEqual((changed, how), (False, "nothing"))


class OneLargeFieldTest(unittest.TestCase):
    """A plain text editor has hardly a named button. It is not a window that keeps to itself what is in it."""
    WIN = {"title": "Page", "id": "w1", "box": (0, 0, 640, 400), "pid": 1}

    def mute(self, *els): return Agent._mute(list(els), self.WIN)

    def test_a_text_editor_is_not_read_from_its_picture(self):
        menus = [el(i, "menu", n) for i, n in enumerate(("File", "Edit", "Search", "View"))]
        self.assertFalse(self.mute(*menus, el(9, "text", "", value="milk\neggs", box=(0, 60, 640, 330))))
        self.assertFalse(self.mute(el(9, "terminal", "", value="$ ls", box=(0, 0, 640, 400))))
        self.assertTrue(self.mute(*menus))
        self.assertTrue(self.mute(*menus, el(9, "text", "", value="100 %", box=(500, 380, 80, 20))))            # a small field: what is above it is not told
        self.assertTrue(self.mute(*menus, el(9, "text", "", value="", box=(0, 60, 640, 330))))                 # empty, or it does not tell: the picture knows
        self.assertTrue(self.mute(*menus, el(9, "text", "", value="other window", box=(0, 60, 640, 330), win="Other")))

    def test_the_model_is_asked_early_in_a_text_editor(self):
        b = FakeBackend([el(1, "text", "", value="milk\neggs", box=(0, 60, 640, 330))])
        b.active_window = lambda: dict(self.WIN, app="mousepad")
        a = Agent(b, FakeBrain([]), home=TMP, options=Options(speed="fast"))
        a._after = None
        with mock.patch.object(type(a.eyes), "can_read", return_value=True), mock.patch.object(type(a.eyes), "elements", side_effect=AssertionError("read from the picture")), \
                mock.patch.object(type(b), "focus_boxes", lambda s: [(0, 0, 640, 400)], create=True):
            self.assertEqual([e.role for e in a._read_screen()], ["text"])
        self.assertFalse(a._sight)


if __name__ == "__main__":
    unittest.main()
