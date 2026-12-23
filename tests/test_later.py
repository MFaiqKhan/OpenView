"""Timers, reminders, plans and "tell me when ...": the sentences, the list, and a real Session around them."""
import json
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

from tests.session_world import Quiet

from tandem.later import Later, following, parse

NOW = datetime(2026, 12, 23, 14, 0).timestamp()          # a Wednesday, two in the afternoon


def at(*a):
    return datetime(*a).timestamp()


class SentencesTest(unittest.TestCase):
    def test_timers(self):
        for text, seconds, name in (("set a timer for ten minutes", 600, ""), ("timer for an hour and a half", 5400, ""), ("start a 90 second timer", 90, ""),
                                    ("set a pasta timer for 12 minutes", 720, "pasta"), ("please set a timer for 1 hour 20 minutes", 4800, "")):
            q = parse(text, NOW)
            self.assertEqual((q["kind"], q["seconds"], q["name"]), ("timer", seconds, name), text)

    def test_reminders_and_plans(self):
        for text, kind, due, words in (("remind me at five to call the bank", "reminder", at(2026, 12, 23, 17), "call the bank"),
                                       ("remind me to call the bank tomorrow at nine", "reminder", at(2026, 12, 24, 9), "call the bank"),
                                       ("remind me in 20 minutes to check the oven", "reminder", NOW + 1200, "check the oven"),
                                       ("lock the screen in ten minutes", "job", NOW + 600, "lock the screen"),
                                       ("at 5 pm open the report", "job", at(2026, 12, 23, 17), "open the report")):
            q = parse(text, NOW)
            self.assertEqual((q["kind"], q["due"], q.get("text") or q.get("do")), (kind, due, words), text)
        self.assertEqual(parse("remind me to buy the blue one", NOW)["ask"], "When?")
        self.assertEqual(parse("remind me to buy the blue one at one", NOW)["due"], parse("remind me at one to buy it", NOW)["due"])
        q = parse("every weekday at eight open my mail", NOW)
        self.assertEqual((q["kind"], q["every"]["days"], q["do"]), ("job", [0, 1, 2, 3, 4], "open my mail"))

    def test_tell_me_when(self):
        for text, kind in (("tell me when this changes", "change"), ("let me know once the download is complete", "download"), ("notify me when it says ready", "words"),
                           ("tell me when the build is done", "command")):
            self.assertEqual(parse(text, NOW)["watch"], kind, text)
        self.assertEqual(parse("when the download is done, shut down the computer", NOW)["do"], "shut down the computer")

    def test_what_is_none_of_them(self):
        for text in ("open the timer app", "write a note about the meeting at five", "book a table for two at eight", "tomorrow at nine I have a meeting",
                     "delete the reminder.txt file", "move the files from ten minutes ago to the trash", "write an email that says remind me at five", "what is a timer",
                     "search for a kitchen timer", "open the mail", "stop", "stop the music", "cancel my order", "tell me the time", "tell me when the next train leaves",
                     "stop using the blue one", "close window three", "one look at the page"):
            self.assertIsNone(parse(text, NOW), text)


class ListTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.now, self.path = NOW, Path(self.dir.name) / "later.json"
        self.l = self.make()

    def make(self, **k):
        return Later(self.path, downloads=Path(self.dir.name), clock=lambda: self.now, **k)

    def said(self, seconds=0.0):
        self.now += seconds
        return [d["say"] for d in self.l.tick()]

    def test_a_timer_rings_once_more_and_is_over(self):
        self.l.answer("set a pasta timer for ten minutes")
        self.assertEqual(self.said(599), [])
        self.assertEqual(self.said(2), ["Your pasta timer is done."])
        self.assertEqual(self.said(31), ["Your pasta timer is done."])
        self.assertEqual(self.said(300), [])
        self.assertEqual(json.loads(self.path.read_text()), [])

    def test_heard_is_heard(self):
        self.l.answer("timer for one minute")
        self.said(61)
        self.assertTrue(self.l.hush())
        self.assertEqual(self.said(100), [])

    def test_left_more_cancel(self):
        self.l.answer("timer for ten minutes")
        self.now += 60
        self.assertEqual(self.l.answer("how much time is left on the timer"), "9 minutes left.")
        self.assertEqual(self.l.answer("add five minutes to the timer"), "14 minutes now.")
        self.assertTrue(self.l.answer("cancel the timer").startswith("Cancelled"))
        self.assertEqual(self.l.items, [])

    def test_when_was_left_out(self):
        self.assertEqual(self.l.answer("remind me to call the bank"), "When?")
        self.assertEqual(self.l.answer("at five"), "I will remind you at 17:00: call the bank.")

    def test_a_restart_keeps_the_list_and_tells_what_was_missed(self):
        self.l.answer("remind me at three to drink water")
        self.l.answer("remind me at five to call the bank")
        self.now += 2 * 3600
        self.l = self.make()
        self.assertEqual([i["text"] for i in self.l.missed], ["drink water"])
        self.assertEqual([i["text"] for i in self.l.items], ["call the bank"])
        self.assertIn("15:00", self.l.missed_line(self.l.missed[0]))

    def test_a_broken_list_is_an_empty_one(self):
        for text in ("{", "[1, null]", '{"a": 1}', '[{"id": "x"}]', '[{"id": "x", "kind": "timer", "due": "soon"}]', '[{"id": "x", "kind": "job", "due": 5, "every": {}}]'):
            self.path.write_text(text)
            self.assertEqual(self.make().items, [], text)

    def test_every_day_comes_again(self):
        self.l.answer("every day at eight open my mail")
        first = self.l.items[0]["due"]
        self.assertEqual(first, at(2026, 12, 24, 8))
        self.now = first + 1
        self.assertEqual([d["do"] for d in self.l.tick()], ["open my mail"])
        self.assertEqual(self.l.items[0]["due"], at(2026, 12, 25, 8))
        self.assertGreater(following(self.l.items[0]["every"], self.now + 10 * 86400), self.now + 10 * 86400)

    def test_a_download(self):
        self.assertIn("no download", self.l.answer("tell me when the download is done"))
        half = Path(self.dir.name) / "film.mkv.part"
        half.write_text("x")
        self.assertIn("I will tell you", self.l.answer("tell me when the download is done"))
        self.assertEqual(self.said(5), [])
        half.rename(half.with_suffix(""))
        self.assertEqual(self.said(5), ["The download is done: film.mkv."])

    def test_words_in_a_window(self):
        text = ["Building 3 of 9"]
        self.l = self.make(eyes={"window": lambda: {"id": 7, "name": "Konsole"}, "words": lambda w: text[0]})
        self.assertIn("I will tell you", self.l.answer("tell me when it says finished"))
        self.assertEqual(self.said(5), [])
        text[0] = "Building 9 of 9\nFinished"
        self.assertEqual(self.said(5), ["Konsole now says “finished”."])


class TroubleTest(unittest.TestCase):
    def test_no_error_numbers_for_the_user(self):
        from tandem.session import in_words
        for e in ("<urlopen error [Errno 111] Connection refused>", "<urlopen error [Errno -3] Temporary failure in name resolution>", "The read operation timed out"):
            for local in (True, False):
                self.assertNotRegex(in_words(e, local), r"Errno|urlopen|operation")
        self.assertIn("disk is full", in_words("disk is full", True))


class SessionTest(Quiet):
    def setUp(self):
        super().setUp()
        self.w = self.world()
        self.now = [time.time()]
        self.s = self.w.s
        self.s.awake_until = 0.0
        self.s.later = Later(Path(self.w.home) / "later.json", downloads=Path(self.w.home), clock=lambda: self.now[0])

    def due(self, seconds):
        self.now[0] += seconds
        self.s._later_at = 0.0
        self.s._tick_later()

    def test_a_timer_needs_no_model_and_shows_a_clock(self):
        self.s._while_idle("OpenView, set a timer for ten minutes")
        self.assertFalse(self.s.running())
        self.assertIn("10 minutes. Starting now.", " ".join(t for _, t in self.w.said))
        self.due(1)
        self.assertEqual(self.s._clock["total"], 600)
        self.due(600)
        self.assertIn("Your 10-minute timer is done.", " ".join(t for _, t in self.w.said))
        self.assertIsNone(self.s._clock)
        self.s._while_idle("stop")                      # without the name: it has just rung
        self.assertFalse(self.s.later.hush())

    def test_a_plan_becomes_a_task(self):
        self.s._while_idle("OpenView, in ten minutes open the report and fix the title")
        self.assertFalse(self.s.running())
        began = []
        self.s.start_task = lambda goal, **k: began.append(goal)
        self.due(601)
        self.assertEqual(began, ["open the report and fix the title"])

    def test_when_is_answered_without_the_name(self):
        self.s._while_idle("OpenView, remind me to call the bank")
        self.s._while_idle("in ten minutes")
        self.assertEqual([i["text"] for i in self.s.later.items], ["call the bank"])


if __name__ == "__main__":
    unittest.main()
