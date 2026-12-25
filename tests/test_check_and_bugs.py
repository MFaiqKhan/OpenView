"""The bugs read out of the failed OSWorld tasks (26 December 2026), each with other content than the task it was found in."""
from __future__ import annotations

import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.fakes import TMP, FakeBackend, el  # noqa: E402  (first: it points the data folder somewhere else)
from tests.test_loop import DONE, Strong, work, write  # noqa: E402
from tandem import agent as agent_mod, brain as brain_mod  # noqa: E402
from tandem.agent import Agent, Options, asks_to_be_told, today  # noqa: E402
from tandem.brain import Brain  # noqa: E402
from tandem.rewind import Rewind  # noqa: E402


class Checker(Strong):
    """Strong, and it notes what the check got to read. unseen: what each look cannot tell."""

    def __init__(self, script, against=(), unseen=()):
        super().__init__(script, against)
        self.got, self.todo, self.unseen, self.saw_right = [], list(unseen), [], False

    def review(self, obs, answer="", img=None):
        self.got.append((obs, answer))
        self.unseen = self.todo.pop(0) if self.todo else []
        self.saw_right = not self.unseen and not self.against
        return super().review(obs, answer, img)


class CheckTest(unittest.TestCase):
    goal = "Write a file new.txt in my Documents with the word milk"

    def test_the_story_of_the_worker_is_not_shown(self):
        b = Checker([write(thought="I am sure (really) that milk is right"), {"action": "done", "summary": "PERFECT, all done"}])
        work(self.goal, b)
        obs, answer = b.got[0]
        self.assertNotIn("I am sure", obs)
        self.assertNotIn("PERFECT", obs + answer)
        self.assertIn("1. write", obs)                      # what was done, and what came of it, stays
        self.assertIn("I am sure", b.seen[1])               # the worker itself keeps its reasons

    def test_an_answer_is_a_part_of_the_result(self):
        b = Checker([write(), {"action": "done", "summary": "It has 4 letters"}])
        work(self.goal + " and tell me how many letters it has", b)
        self.assertEqual(b.got[0][1], "It has 4 letters")

    def test_who_asks_to_be_told(self):
        for yes in ("What is the total of the bill?", "Could you tell me which photo is the newest?", "Move it to Music. Is it there now?", "Rename it and tell me the new size", "Can you check whether the shop is open?"):
            self.assertTrue(asks_to_be_told(yes), yes)
        for no in ("Can you make the title bold?", "How can I make the page green?", "Copy a.txt to Music", "Hey, could you please turn the sound down?", "Would you mind closing the window?"):
            self.assertFalse(asks_to_be_told(no), no)

    def test_what_nothing_shows_is_looked_at_once_more(self):
        b = Checker([write(), DONE, {"action": "read_files", "files": ["~/Documents/new.txt"]}, DONE], unseen=[["the word milk"], []])
        a = work(self.goal, b)
        self.assertIn("NOT SHOWN YET", b.seen[2])
        self.assertIn("the word milk", b.seen[2])
        self.assertEqual((b.looks, a.result["status"]), (2, "done-checked"))
        self.assertEqual(a.claims, ["The list is written.", "", "The list is written."])

    def test_but_never_twice(self):
        b = Checker([write(), DONE, DONE, DONE], unseen=[["a"], ["a"], ["a"]])
        a = work(self.goal, b)
        self.assertEqual((b.looks, len(b.seen), a.result["status"]), (2, 3, "done-unchecked"))

    def test_a_mistake_found_at_the_second_look_is_still_told(self):
        b = Checker([write(), DONE, DONE, DONE], against=["", "it says bread"], unseen=[["the word"], []])
        work(self.goal, b)
        self.assertIn("it says bread", b.seen[3])

    def test_cannot_tell_does_not_count_as_right(self):
        b = Brain(model="x")
        say = lambda *oks: mock.patch.object(b, "_chat", lambda *a, **k: ('{"parts": [%s], "wrong": ""}' % ", ".join('{"part": "p%d", "seen": "", "ok": "%s"}' % x for x in enumerate(oks)), 0.1))  # noqa: E731
        with say("yes", "cannot tell"):
            self.assertEqual(b.review("GOAL: x")[0], "")
        self.assertEqual((b.unseen, b.saw_right), (["p1"], False))
        with say("yes", "yes"):
            b.review("GOAL: x")
        self.assertEqual((b.unseen, b.saw_right), ([], True))


class ImpossibleTest(unittest.TestCase):
    def go(self, ideas):
        b = Strong([{"action": "click", "id": 1}, {"action": "scroll", "dy": 3}, {"action": "done", "summary": "Paint has no such feature", "impossible": True}, {"action": "done", "summary": "Paint has no such feature", "impossible": True}])
        b.ask_text = lambda *a, **k: (ideas, 0.0)
        return b, work("Record my voice in Paint", b)

    def test_without_another_way_the_answer_stands(self):
        for ideas in ("NONE", "None.", "**NONE**\n"):
            b, a = self.go(ideas)
            self.assertEqual((len(b.seen), a.result["impossible"]), (3, True), ideas)

    def test_a_real_way_is_still_tried(self):
        b, _ = self.go("1. Tools > Sound > Record")
        self.assertIn("Tools > Sound", b.seen[3])


class HomeTest(unittest.TestCase):
    """Restore points keep Documents, Downloads, Desktop and Pictures. A file directly in ~ was "no file has changed"."""

    def go(self, goal, does):
        home = Path(tempfile.mkdtemp(dir=TMP))
        (home / "Documents").mkdir()
        (home / "old.txt").write_text("x")
        b = Strong([{"action": "click", "id": 1}, DONE, DONE, DONE])
        back = FakeBackend([el(1, "button", "Ok")])
        back.click = lambda *a, **k: does(home)
        a = Agent(back, b, home=str(home), options=Options(speed="fast"), on_confirm=lambda *x: True, allowed_roots=[str(home)],
                  rewind=Rewind("h" + home.name, [str(home / "Documents")], store=Path(tempfile.mkdtemp(dir=TMP))))
        a._front_kind = lambda: "editor-less"         # in a browser this is never said
        a.run(goal)
        return any("no file or folder has changed" in x for x in b.seen)

    def test_changes_in_the_home_folder_count(self):
        goal = "Save the letter as a new file"
        self.assertFalse(self.go(goal, lambda h: (h / "letter.txt").write_text("hi")))
        self.assertFalse(self.go(goal, lambda h: (h / "old.txt").write_text("other")))
        self.assertFalse(self.go(goal, lambda h: ((h / "Letters").mkdir(), (h / "Letters/a.txt").write_text("hi"))))
        self.assertFalse(self.go(goal, lambda h: (h / "Documents/a.txt").write_text("hi")))

    def test_nothing_done_is_still_noticed(self):
        self.assertTrue(self.go("Save the letter as a new file", lambda h: None))

    def test_a_place_nobody_looks_at_says_nothing(self):
        for where in ("/srv/letters", "~/.config/letters.conf"):
            self.assertFalse(self.go(f"Save the letter as a file in {where}", lambda h: None), where)


class SmallTest(unittest.TestCase):
    def test_the_model_knows_the_date(self):
        b = Strong([DONE])
        work("Write down when next Friday is", b)
        self.assertIn("\nTODAY: " + today() + "\n", b.seen[0])
        with mock.patch.object(agent_mod.time, "localtime", lambda *a: time.struct_time((2027, 3, 1, 9, 0, 0, 0, 60, 0))):
            self.assertEqual(today(), "Monday, 1 March 2027")

    def test_a_number_field_is_clicked_where_the_number_is(self):
        a = Agent(FakeBackend([]), Strong([]), home=tempfile.mkdtemp(dir=TMP), options=Options(speed="fast"))
        at = lambda role, app="soffice", **kw: a._press_at(el(1, role, "Width", app=app, box=(100, 50, 150, 34), **kw))  # noqa: E731
        self.assertEqual(at("spin button"), (116, 67))
        self.assertEqual((at("entry"), at("spin button", "gimp-2.10")), ((175, 67),) * 2)

    def test_a_program_that_hangs_does_not_end_the_task(self):
        back, n = FakeBackend([el(1, "button", "Ok")]), [0]
        real = back.snapshot

        def snap(*a, **k):
            n[0] += 1
            if 2 <= n[0] < 40:
                raise RuntimeError("the program does not answer")
            return real(*a, **k)
        back.snapshot = snap
        b = Strong([DONE, DONE])
        a = Agent(back, b, home=tempfile.mkdtemp(dir=TMP), options=Options(speed="fast"))
        n[0] = 1
        with mock.patch.object(agent_mod.time, "sleep", lambda s: None):
            r = a.run("Look at the page")
        self.assertIn("does not answer right now", b.seen[0])
        self.assertTrue(r["status"].startswith("done"), r)


if __name__ == "__main__":
    unittest.main()
