"""Talk in the room (a TV, guests) while OpenView listens: it is not written down, it does not hold a task for long, and
only OpenView's name counts once there has been some of it."""
import json
import sys
import time
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fakes import FakeBackend, FakeBrain, FakeOverlay, el, home_with_docs  # noqa: E402

from tandem import session as sm  # noqa: E402
from tandem.agent import Options  # noqa: E402
from tandem.session import Session  # noqa: E402
from tandem.voice import Speech  # noqa: E402


class ForWhomTest(unittest.TestCase):
    """By the words alone, while a task runs: for OpenView (True), not (False), or only the model can tell (None)."""

    def test_orders_and_corrections(self):
        for t in ("Make that the electrician, not the plumber", "Call it Journeys instead", "No, copy budget.txt instead", "Put it in Documents instead",
                  "Actually, name it errands.txt", "Wait, not old1, delete old2.txt", "Use the city Bergen, not Oslo", "Take the yearly plan instead",
                  "And also add bread", "Leave out West", "I meant the monthly plan", "Make it Thursday, not Friday", "no, the other one",
                  "no that one", "and then save it", "but not the second one", "in bold please", "on the second page", "right the second line as hello",
                  "without the date", "oh sorry, only the first two", "click it twice please", "and click the first one", "no, all of them"):
            self.assertIs(Session._plainly_for_us(t), True, t)

    def test_talk_that_only_sounds_like_it(self):
        for t in ("And now the weather for the coming days", "and the doctor said no", "but the south stays dry with temperatures around twenty degrees",
                  "in the north there will be rain and snow", "with temperatures around twenty degrees in most places", "No comment from the ministry so far",
                  "are you coming to dinner", "wait for me at the station", "right now the president is speaking", "right, so what happened next",
                  "Actually Sandra has a new job", "no way, mum", "take your shoes off", "and that is all from the studio in Berlin tonight",
                  "make " + "it a good day and tell all of them that the show goes on and on for a very long time today and tomorrow and also on Sunday evening"):
            self.assertIsNone(Session._plainly_for_us(t), t)
        self.assertIs(Session._plainly_for_us("hm"), False)


class RoomTest(unittest.TestCase):
    def make(self, steps=60, ours=False, slow=0.0):
        home, docs = home_with_docs()
        self.log, ov = [], FakeOverlay()
        brain = FakeBrain([lambda: brain.told.append(1) or time.sleep(0.05) or {"action": "click", "id": 1}] * steps + [{"action": "done", "summary": "ok"}])
        brain.told = []
        self.asked = []
        brain.addressed = lambda goal, heard: self.asked.append(heard) or time.sleep(slow) or ours
        s = Session(FakeBackend([el(1, "button", "Next")]), brain, home, None, [str(docs)], Options(speed="fast"), overlay=ov, log=self.log.append)
        self.addCleanup(lambda: s.running() and (s.stop_task("test"), s.worker.join(5)))
        return s, ov

    def start(self, s):
        s.handle(Speech("start", t=time.time()))

    def end(self, s, text, **kw):
        s.handle(Speech("final", text, time.time(), time.time(), **kw))
        t0 = time.time()
        while time.time() - t0 < 0.5 and not s.events.empty():
            s.handle(s.events.get())

    def busy(self, s):
        self.end(s, "OpenView, go through all the pages")
        t0 = time.time()
        while not s.agent.brain.told and time.time() - t0 < 2:     # until it works on its first step
            time.sleep(0.01)

    def kept(self, s) -> str:
        """All that OpenView has written about this session: its log and what it printed."""
        return Path(s.rec.dir, "events.jsonl").read_text() + "\n".join(self.log)

    def held(self, s):
        return s.agent.pause_event.is_set()

    def test_talk_in_the_room_is_not_written_down(self):
        s, _ = self.make()
        self.start(s), self.end(s, "my pin is four seven one one")
        self.busy(s)
        self.start(s)
        s.handle(Speech("partial", "did you hear about Sandra", time.time(), over=True))
        self.end(s, "did you hear about Sandra and her new job")
        self.end(s, "and the doctor said no", more=True)
        for word in ("pin", "four seven", "Sandra", "doctor"):
            self.assertNotIn(word, self.kept(s))
        heard = [json.loads(x) for x in Path(s.rec.dir, "events.jsonl").read_text().splitlines() if '"heard"' in x]
        self.assertEqual([h.get("words") for h in heard[-4:]], [7, None, 9, 5])          # (sessions of the same second share a file)
        self.assertEqual(heard[-3]["text"], "OpenView, go through all the pages")

    def test_words_for_openview_are_written_down(self):
        s, _ = self.make(ours=True)
        self.busy(s)
        self.start(s), self.end(s, "twice as many of those please")          # only the model can tell that these are for it
        self.assertEqual(s.agent.extra_user_text, ["twice as many of those please"])
        self.assertIn("You: twice as many of those please", "\n".join(self.log))
        self.start(s), self.end(s, "no, the other one")
        self.assertIn("You: no, the other one", "\n".join(self.log))

    def test_after_some_talk_the_task_holds_still_only_for_its_name(self):
        s, ov = self.make()
        self.busy(s)
        for _ in range(2):
            self.start(s)
            self.assertTrue(self.held(s))
            self.end(s, "are you coming to dinner tonight")
            self.assertFalse(self.held(s))
        self.assertIn('Say "OpenView" first', ov.sent[-1]["text"])
        n, asked = len(ov.sent), len(self.asked)
        self.start(s)
        self.assertFalse(self.held(s))
        s.handle(Speech("partial", "and the kids are", time.time()))
        self.end(s, "and the kids are hungry again")
        self.assertFalse(self.held(s))
        self.assertEqual(len(self.asked), asked)                    # not even sent to the model
        self.assertFalse(any("heard" in m or m.get("state") == "listening" for m in ov.sent[n:]))
        self.start(s)
        s.handle(Speech("partial", "OpenView, take", time.time()))
        self.assertTrue(self.held(s))
        self.end(s, "OpenView, take the second page")
        self.assertFalse(self.held(s))
        self.assertEqual(s.agent.extra_user_text, ["take the second page"])

    def tv(self, s):
        self.end(s, "and now the weather for the coming days", more=True)         # one piece of it is enough
        self.assertTrue(s._room())

    COOKING = ("Now add the onions and the garlic", "Take the pan off the heat", "No, not that one, the big one", "Put it in the oven for ten minutes", "Make it a bit thinner",
               "Leave the lid on", "Don't open it too early", "Use the good olive oil", "Then remove the bay leaf", "Move it to a plate instead")

    def test_a_cooking_show_changes_nothing(self):
        """22 December 2026: 9 of 10 such sentences went into the running task, refused its question or started tasks of their own."""
        s, ov = self.make()
        self.tv(s)
        for t in self.COOKING:                                          # nothing runs
            s.goes_on_until = time.time() + 4                           # "scroll down" was just said by name
            self.start(s)
            self.end(s, t)
            self.assertFalse(s.running(), t)
        s.follow_up, s._ended_at = ("book it", "For how many people?", time.time() + 600, False), time.time()
        for t in (*self.COOKING, "yes", "four"):                        # the task before ended with a question
            self.end(s, t)
            self.assertFalse(s.running(), t)
        s.follow_up = None
        self.busy(s)
        for t in self.COOKING:
            self.start(s)
            self.assertFalse(self.held(s))
            self.end(s, t)
        self.assertEqual(s.agent.extra_user_text, [])
        s._awaiting = True
        for t in (*self.COOKING, "yes", "no", "no thanks"):             # a question is open
            s._voice_answer = None
            self.end(s, t)
            self.assertIsNone(s._voice_answer, t)
        s._awaiting = False
        self.assertEqual(self.asked, [])                                # and nothing of it was sent anywhere
        self.assertFalse(s.agent.stop_event.is_set())
        for t in self.COOKING:
            self.assertNotIn(t, self.kept(s))

    def test_the_words_of_the_tv_that_ran_when_a_task_ended(self):
        s, _ = self.make()
        self.tv(s)
        self.busy(s)
        self.start(s)                                                   # a sentence of the TV begins ...
        s.agent.stop_event.set()
        s.worker.join(5)
        s.result = None                                                 # ... and the task ends
        self.end(s, "Now add the onions and the garlic")
        self.assertFalse(s.running())
        self.assertEqual(self.asked, [])

    def test_only_stop_needs_no_name_then(self):
        s, _ = self.make()
        self.busy(s)
        self.tv(s)
        self.start(s)
        self.assertFalse(self.held(s))
        self.end(s, "no, the other one")
        self.assertEqual(s.agent.extra_user_text, [])
        self.end(s, "OpenView, no, the other one")
        self.assertEqual(s.agent.extra_user_text, ["no, the other one"])
        self.start(s)
        s.handle(Speech("partial", "stop", time.time()))
        self.assertTrue(s.agent.stop_event.is_set())

    def test_a_stop_with_the_words_of_the_tv_behind_it(self):
        for kind in ("partial", "final"):
            s, _ = self.make()
            self.busy(s)
            self.start(s)
            s.handle(Speech(kind, "OpenView, stop the president of France", time.time(), time.time()))
            self.assertFalse(s.agent.stop_event.is_set())               # a quiet room: that is a wish of its own
            self.tv(s)
            self.start(s)
            s.handle(Speech(kind, "OpenView, stop the music", time.time(), time.time()))
            self.assertFalse(s.agent.stop_event.is_set())
            self.start(s)
            s.handle(Speech(kind, "OpenView, stop the president of France", time.time(), time.time()))
            self.assertTrue(s.agent.stop_event.is_set(), kind)
            s.worker.join(5)
            s.result = None
            if kind == "partial":                                       # and the whole sentence comes after its first words have acted
                self.end(s, "OpenView, stop the president of France has said that")
                self.assertFalse(s.running())

    def test_the_hint_that_only_the_name_counts(self):
        s, ov = self.make()
        self.busy(s)
        self.tv(s)
        for t in ("no, the other one", "make it bigger"):
            self.end(s, t)
        self.assertEqual(sum("Start with" in (d.get("text") or "") for d in ov.sent), 1)          # once a minute

    def test_only_the_name_is_said_while_a_tv_talks(self):
        """"Yes?" and then 8 seconds in which every word counts: the next sentence of the TV was the task."""
        s, _ = self.make()
        self.end(s, "OpenView.")
        self.assertGreater(s.awake_until, time.time())                  # a quiet room
        s.awake_until = 0.0
        self.tv(s)
        self.end(s, "OpenView.")
        self.end(s, "Now add the onions and the garlic")
        self.assertFalse(s.running())
        self.assertTrue(any("in one go" in t for t in self.log))

    def test_the_phones_talk_button_holds_the_task_then_too(self):
        s, _ = self.make()
        self.busy(s)
        self.tv(s)
        s.handle(Speech("start", t=time.time(), ours=True))
        self.assertTrue(self.held(s))
        self.end(s, "")                                                 # nothing was understood
        self.assertFalse(self.held(s))
        s.handle(Speech("start", t=time.time(), ours=True))
        self.end(s, "OpenView, no, the other one")
        self.assertEqual(s.agent.extra_user_text, ["no, the other one"])

    def test_a_cough_or_the_opened_text_bar_changes_nothing_for_the_next_words(self):
        """The next typed task was first shown to the model: "was this meant for OpenView?"."""
        for begin, finish in ((lambda s: self.start(s), lambda s: self.end(s, "")),
                              (lambda s: s.handle(Speech("island_open", t=time.time())), lambda s: s.handle(Speech("island_closed", t=time.time())))):
            s, _ = self.make()
            self.busy(s)
            begin(s)
            self.assertTrue(self.held(s))
            finish(s)
            self.assertFalse(self.held(s))
            s.agent.stop_event.set()
            s.worker.join(5)
            s._finish()
            s.handle(Speech("island", "count the files in my documents", time.time(), time.time()))
            self.assertTrue(s.running())
            self.assertEqual(self.asked, [])
            s.stop_task("test")
            s.worker.join(5)

    def test_words_with_the_name_are_never_shown_to_the_model_first(self):
        s, _ = self.make()
        self.busy(s)
        self.start(s)
        s.agent.stop_event.set()
        s.worker.join(5)
        s._finish()                                                     # it ended while these words were being said
        self.end(s, "OpenView, count the files in my documents")
        self.assertEqual(self.asked, [])
        self.assertTrue(s.running())

    def test_with_a_tv_on_a_question_is_answered_only_by_name(self):
        s, ov = self.make()
        s._awaiting = True
        for said, answer in (("Yes.", True), ("No.", False), ("no, thanks", False)):
            s._voice_answer = None
            s._answer(said)
            self.assertIs(s._voice_answer, answer, said)             # a quiet room
        s._room_talk(4)
        s.agent = mock.Mock(stop_event=mock.Mock(), rewind=None)
        for said in ("Yes.", "yeah, sure", "No.", "no, thanks"):
            s._voice_answer = None
            self.end(s, said)
            self.assertIsNone(s._voice_answer, said)
            self.assertIn('Say "OpenView, yes"', ov.sent[-1]["text"])
        for said, answer in (("OpenView, yes.", True), ("OpenView, no", False), ("Stop.", False), ("cancel", False)):
            s._voice_answer = None
            s._answer(said)
            self.assertIs(s._voice_answer, answer, said)
        s._voice_answer = None
        s._answer("yes", sure=True)                                  # typed into the island
        self.assertIs(s._voice_answer, True)

    def test_it_ends_two_minutes_after_the_last_talk(self):
        s, _ = self.make()
        self.busy(s)
        self.end(s, "and now the weather for the coming days", more=True)
        s._room_until = time.time() - 1
        self.start(s)
        self.assertTrue(self.held(s))
        self.end(s, "")                                             # a cough
        self.assertFalse(self.held(s))

    def test_four_coughs_are_a_noisy_room_and_two_are_not(self):
        s, _ = self.make()
        self.busy(s)
        for i in range(4):
            self.assertFalse(s._room(), i)
            self.start(s), self.end(s, "you")
        self.assertTrue(s._room())

    def test_a_slow_model_does_not_hold_the_task(self):
        s, _ = self.make(slow=0.8, ours=True)
        self.busy(s)
        self.start(s)
        s.handle(Speech("final", "twice as many of those please", time.time(), time.time()))
        self.assertTrue(self.held(s))
        s._go_on_meanwhile()
        self.assertTrue(self.held(s))                               # for a moment it does
        s.marks["final"] -= sm.HELD + 1
        s._go_on_meanwhile()
        self.assertFalse(self.held(s))
        self.assertEqual(s.agent.extra_user_text, [])
        s.handle(s.events.get(timeout=3))                           # the answer: they were for OpenView
        self.assertEqual(s.agent.extra_user_text, ["twice as many of those please"])

    def test_while_somebody_types_or_has_the_mouse_it_stays_held(self):
        for name in ("_typing", "_taken_over", "_talking"):
            s, _ = self.make(slow=0.6)
            self.busy(s)
            self.start(s)
            s.handle(Speech("final", "twice as many of those please", time.time(), time.time()))
            s.marks["final"] -= sm.HELD + 1
            setattr(s, name, True)
            s._go_on_meanwhile()
            self.assertTrue(self.held(s), name)
            s.stop_task("test")

    def test_the_island_keeps_still_while_a_tv_talks_and_nothing_runs(self):
        s, ov = self.make()
        for _ in range(3):
            self.start(s), self.end(s, "and now the weather for the coming days")
        n = len(ov.sent)
        for _ in range(3):
            self.start(s)
            s.handle(Speech("partial", "and now the sports", time.time()))
            self.end(s, "and now the sports with all the results")
        self.assertEqual(ov.sent[n:], [])
        self.start(s)
        s.handle(Speech("partial", "OpenView, look", time.time()))
        self.assertIn({"state": "listening", "text": ""}, ov.sent[n:])
        self.end(s, "OpenView, look around")
        self.assertTrue(s.running())

    def test_the_listener_may_ask_whether_words_without_the_name_are_wanted(self):
        class Li:
            events, level, speaking = __import__("queue").Queue(), 0.0, False
        home, docs = home_with_docs()
        li = Li()
        s = Session(FakeBackend([]), FakeBrain([]), home, None, [str(docs)], Options(speed="fast"), listener=li, log=lambda t: None)
        self.assertFalse(li.wanted("and the kids are hungry"))
        self.assertFalse(li.noisy())
        s.awake_until = time.time() + 5
        self.assertTrue(li.wanted("four of us"))
        s._room_until = time.time() + 60                               # a TV: it would be written down as if it were dictated
        self.assertFalse(li.wanted("four of us"))
        s._room_until = 0.0
        s.awake_until, s._awaiting = 0.0, True
        self.assertTrue(li.wanted("four of us"))
        s._awaiting, s.follow_up, s._ended_at = False, ("book it", "For how many?", time.time() + 900, False), time.time()
        self.assertTrue(li.wanted("four of us"))
        s._ended_at -= 100
        self.assertFalse(li.wanted("four of us"))
        self.assertFalse(li.wanted("no, take the other one"))         # nothing runs that this could correct
        with mock.patch.object(s, "running", lambda: True):
            self.assertTrue(li.wanted("no, take the other one"))
            self.assertFalse(li.wanted("and now the weather"))
        s._room_talk(4)
        self.assertTrue(li.noisy())


if __name__ == "__main__":
    unittest.main()
