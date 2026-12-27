"""Fewer questions to the model: steps for controls that a step before them opens (tandem/ahead.py), and commands that OpenView waits for by itself."""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.fakes import TMP, FakeBackend, FakeBrain, el  # noqa: E402
from tandem import ahead  # noqa: E402
from tandem.agent import ALONG, Agent, Options  # noqa: E402
from tandem.brain import SERIES, SERIES_AHEAD, system_for  # noqa: E402

MENU = [el(1, "menu", "Tools", app="soffice"), el(2, "button", "Save", app="soffice", box=(200, 10, 60, 30))]
ENTRIES = [el(3, "menu item", "Options…", app="soffice", box=(10, 60, 100, 20)), el(4, "menu item", "Save", app="soffice", box=(10, 90, 100, 20))]
DIALOG = [el(1, "entry", "Width:", app="soffice", win="Options", box=(50, 60, 90, 20)), el(2, "button", "OK", app="soffice", win="Options", box=(50, 200, 60, 20))]


class Office(FakeBackend):
    """A menu that opens after a click, and a dialog behind its entry. late: so many looks until the menu shows."""
    def __init__(self, late=0, entries=ENTRIES, dialog=DIALOG):
        super().__init__(MENU)
        self.late, self.entries, self.dialog, self.menu = late, entries, dialog, None

    def windows(self): return [{"id": self.front, "title": "Options" if self.front == "w2" else "Page", "app": "soffice", "pid": 1, "box": (0, 0, 640, 400), "active": True}]
    def active_window(self): return self.windows()[0]

    def snapshot(self, max_elems=400):
        if self.menu is not None:
            self.menu -= 1
            self.els = MENU + (self.entries if self.menu < 0 else [])
        return super().snapshot(max_elems)

    def click(self, x, y, button="left", count=1, steps=1, duration=0.0, add=False):
        hit = next((e for e in reversed(self.els) if e.box[0] <= x <= e.box[0] + e.box[2] and e.box[1] <= y <= e.box[1] + e.box[3]), None)
        self._do("click", hit.name if hit else None)
        if hit and hit.name == "Tools":
            self.menu = self.late
        elif hit and hit.name == "Options…":
            self.menu, self.front, self.els = None, "w2", list(self.dialog)
        elif hit and hit.name == "OK":
            self.front, self.els = "w1", list(MENU)


def go(more, b=None, confirm=lambda d, a: False, goal="set the width to 5", **o):
    b = b or Office()
    brain = FakeBrain([{"action": "click", "id": 1, "more": more}, {"action": "done", "summary": "x"}])
    a = Agent(b, brain, home=tempfile.mkdtemp(dir=TMP), options=Options(speed="fast", **{"fewer_turns": True, **o}), on_confirm=confirm)
    return b, brain, a.run(goal)


def clicks(b): return [c[1] for c in b.did if c[0] == "click"]


class AheadTest(unittest.TestCase):
    def test_a_menu_a_dialog_and_back_in_one_reply(self):
        b, brain, r = go([{"action": "click", "called": "Options..."}, {"action": "type", "called": "Width", "text": "5"}, {"action": "click", "called": "OK"}, {"action": "key", "keys": "ctrl+s"}])
        self.assertEqual(clicks(b)[:2], ["Tools", "Options…"])
        self.assertEqual(clicks(b)[-1], "OK")
        self.assertIn(("type", "5"), b.did)
        self.assertIn(("key", "ctrl+s"), b.did)
        self.assertEqual(len(brain.seen), 2)

    def test_a_menu_that_comes_late(self):
        b, brain, r = go([{"action": "click", "called": "Options"}], Office(late=3))
        self.assertEqual(clicks(b), ["Tools", "Options…"])

    def test_saving_after_the_dialog_is_closed(self):
        for keys, done in (("ctrl+s", True), ("Delete", False)):
            b = Office()
            b.front, b.els = "w2", list(DIALOG)
            brain = FakeBrain([{"action": "type", "id": 1, "text": "5", "more": [{"action": "click", "id": 2}, {"action": "key", "keys": keys}]}, {"action": "done", "summary": "x"}])
            Agent(b, brain, home=tempfile.mkdtemp(dir=TMP), options=Options(speed="fast", fewer_turns=True)).run("set the width to 5")
            self.assertEqual(clicks(b)[-1], "OK")
            self.assertEqual(("key", keys) in b.did, done)

    def test_the_reminder_is_not_shown_to_the_second_look(self):
        a = Agent(Office(), FakeBrain(), home=tempfile.mkdtemp(dir=TMP), options=Options(speed="fast", fewer_turns=True))
        self.assertNotIn(ALONG, a._evidence(f"GOAL: x\n{ALONG}\nNext action?"))

    def test_what_is_not_there_is_told_and_nothing_else_is_done(self):
        t0 = time.time()
        b, brain, r = go([{"action": "click", "called": "Preferences..."}, {"action": "key", "keys": "ctrl+s"}])
        self.assertEqual(b.did, [("click", "Tools")])
        self.assertIn("no control called 'Preferences...'", brain.seen[1])
        self.assertIn("Options…", brain.seen[1])          # it sees the screen as it is now
        self.assertLess(time.time() - t0, 8)

    def test_an_answer_only_in_a_window_that_was_there(self):
        b, brain, r = go([{"action": "click", "called": "Options..."}, {"action": "click", "called": "OK"}])
        self.assertEqual(clicks(b), ["Tools", "Options…"])
        self.assertIn("have not seen yet", brain.seen[1])

    def test_two_of_the_same_name(self):
        b, brain, r = go([{"action": "click", "called": "Save"}], Office())       # the new one, in the menu
        self.assertEqual(clicks(b), ["Tools", "Save"])
        twice = [el(3, "menu item", "Style", app="soffice", box=(10, 60, 100, 20)), el(4, "menu item", "Style", app="soffice", box=(10, 90, 100, 20))]
        b, brain, r = go([{"action": "click", "called": "Style"}], Office(entries=twice))
        self.assertEqual(clicks(b), ["Tools"])
        self.assertIn("2 controls are called", brain.seen[1])

    def test_the_gate_judges_it_like_any_other_step(self):
        asked = []
        pay = [el(3, "button", "Pay now", app="firefox", page=True, box=(10, 60, 100, 20))]
        b, brain, r = go([{"action": "click", "called": "Pay now"}], Office(entries=pay), confirm=lambda d, a: asked.append(d.category), goal="look at the price")
        self.assertNotIn("Pay now", clicks(b))
        self.assertEqual(asked, ["purchase"])

    def test_no_text_into_a_window_nobody_named(self):
        b, brain, r = go([{"action": "click", "called": "Options..."}, {"action": "type", "text": "5"}])
        self.assertFalse([c for c in b.did if c[0] == "type"])

    def test_off(self):
        b, brain, r = go([{"action": "click", "called": "Options..."}], fewer_turns=False)
        self.assertEqual(clicks(b), ["Tools"])
        self.assertEqual(system_for(mock.Mock(series=True, by_name=False, sees=True, aims=True, opens_pages=False)).count(SERIES), 1)
        self.assertEqual(system_for(mock.Mock(series=True, by_name=True, sees=True, aims=True, opens_pages=False)).count(SERIES_AHEAD), 1)

    def test_on_unless_switched_off(self):
        self.assertIs(Options().fewer_turns, True)

    def test_words(self):
        for a, b in (("Options…", "options..."), ("Save As... (Ctrl+Shift+S)", "Save As"), ("Width:", "width"), ("Don’t Save", "Don't save")):
            self.assertEqual(ahead.plain(a), ahead.plain(b))
        for x in ("OK", "Yes", "Delete", "Don’t Save", "Replace", "Delete permanently", "Buy now"):
            self.assertTrue(ahead.ANSWERS.fullmatch(ahead.plain(x)), x)
        for x in ("Options...", "Insert", "Page Style...", "Order book of the shop and its long history", "Formatting"):
            self.assertFalse(ahead.ANSWERS.fullmatch(ahead.plain(x)), x)
        off = el(1, "button", "Go", states={"disabled"})
        self.assertIsInstance(ahead.find({"action": "click", "called": "Go"}, [off], [], True), str)
        self.assertIsInstance(ahead.find({"action": "type", "called": "Go"}, [el(1, "button", "Go")], [], True), str)
        self.assertIsInstance(ahead.find({"action": "click", "called": ""}, [el(1, "button", "")], [], True), str)
        self.assertIsInstance(ahead.find({"action": "click", "called": "Go"}, [el(1, "paragraph", "Go")], [], True), str)


class CommandTest(unittest.TestCase):
    def use(self, busy, script, arm=lambda a: None, **o):
        """busy: seconds the command takes."""
        class Term(FakeBackend):
            t = None
            def windows(self): return [{"id": "w1", "title": "bash", "app": "konsole", "pid": 1, "box": (0, 0, 640, 400), "active": True}]
            def active_window(self): return self.windows()[0]
            def snapshot(self, max_elems=400): return [el(1, "terminal", "Terminal", app="konsole", win="bash", box=(0, 0, 640, 400), value="u@pc:~$ ", states={"focused"})]
            def key(self, combo):
                self._do("key", combo)
                if combo == "Return" and self.t is None:
                    self.t = time.time()
        b = Term()
        brain = FakeBrain(script)
        a = Agent(b, brain, home=tempfile.mkdtemp(dir=TMP), options=Options(speed="fast", **{"fewer_turns": True, **o}), on_confirm=lambda d, x: True)
        a._working = lambda: "the command in the terminal" if b.t and time.time() - b.t < busy else ""
        t0 = time.time()
        arm(a)
        a.run("list the files")
        return b, brain, time.time() - (b.t or t0)

    RUN = {"action": "type", "text": "ls -R", "enter": True}

    def test_the_model_is_asked_after_the_end(self):
        b, brain, t = self.use(2, [self.RUN, {"action": "done", "summary": "x"}])
        self.assertGreater(t, 2)
        self.assertNotIn("still going on", brain.seen[1])

    def test_a_silent_program_is_not_waited_for_long(self):
        b, brain, t = self.use(60, [{**self.RUN, "more": [{"action": "type", "text": "pwd", "enter": True}]}, {"action": "done", "summary": "x"}])
        self.assertLess(t, 12)
        self.assertIn("the command is still going on", brain.seen[1])
        self.assertNotIn(("type", "pwd"), b.did)            # nothing is typed into a command that still runs

    def test_off(self):
        b, brain, t = self.use(60, [self.RUN], fewer_turns=False)
        self.assertLess(t, 4)

    def test_stop_ends_the_wait(self):
        import threading
        b, brain, t = self.use(60, [self.RUN], arm=lambda a: threading.Timer(2, a.stop_event.set).start())
        self.assertLess(t, 4)
        self.assertEqual(len(brain.seen), 1)


if __name__ == "__main__":
    unittest.main()
