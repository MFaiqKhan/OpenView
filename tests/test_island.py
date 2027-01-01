"""The island: its colours, its eye, its words, when it goes back to being only the eye, and how the Windows drawing lays it out. Without a screen."""
import itertools
import os
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fakes import FakeBackend, el  # noqa: E402
from test_session_words import World  # noqa: E402
from tandem import overlay as O  # noqa: E402
from tandem.island_art import IslandArt, Shown  # noqa: E402
from tandem.voice import CHUNK, Mic, QueueMic  # noqa: E402

LONG = ("click button 'Place order'\nSpends money or makes a binding order.\nThe order: Product: Wall paint, matt; Colour: Forest green; Tin: 5 litres; "
        "Delivery: Saturday 19 December; Name: Ann Lee; Street: Sea Road 5, Bergen. Should I?\nOr just say “yes” or “no”.")


class Colours(unittest.TestCase):
    def test_everything_can_be_read(self):
        for theme, more in itertools.product(O.LOOK, (False, True)):
            c = O.colours(theme, more)
            for ink, ground, least in (("text", "body", 7), ("soft", "body", 4.5), ("text", "field", 7), ("button_text", "button", 4.5), ("button_text", "button_on", 4.5),
                                       ("stop_text", "stop", 7), ("stop_text", "stop_on", 7), ("yes_text", "yes", 4.5), ("yes_text", "yes_on", 4.5),
                                       ("stop", "body", 3), ("yes", "body", 2.5), ("act", "body", 3), ("ask", "body", 3), ("done", "body", 3), ("blocked", "body", 3),
                                       ("on_sign", "done", 3), ("on_sign", "blocked", 3)):
                self.assertGreaterEqual(O.contrast(c[ink], c[ground]), least, (theme, more, ink, ground))

    def test_the_contrast_is_measured_as_the_standard_says(self):
        self.assertAlmostEqual(O.contrast("#000000", "#ffffff"), 21, 3)
        self.assertAlmostEqual(O.contrast("#777777", "#ffffff"), 4.48, 2)

    def test_more_contrast_leaves_nothing_grey(self):
        for theme in O.LOOK:
            c = O.colours(theme, True)
            self.assertEqual((c["soft"], c["line"]), (c["text"].replace("16181d", "000000"),) * 2)


class Eye(unittest.TestCase):
    STATES = ("idle", "listening", "thinking", "acting", "waiting", "paused", "checking", "done", "blocked", "guide")

    def test_every_state_stays_in_its_box(self):
        for st, still, t in itertools.product(self.STATES, (False, True), (0.03, 0.5, 2.0, 3.3)):
            for kind, *a in O.eye(st, t, [1, 1, 1], (0.7, 0.7), still):
                for x, y in ([a[:2]] if kind == "dot" else a[1]):
                    self.assertLessEqual(max(abs(x), abs(y)), 13, (st, kind))

    def test_each_state_looks_different(self):
        seen = {}
        for st in self.STATES:
            seen.setdefault(repr(O.eye(st, 1.0, still=True)), []).append(st)
        alike = [set(v) for v in seen.values() if len(v) > 1]
        self.assertLessEqual({frozenset(a) for a in alike}, {frozenset({"idle", "listening"}), frozenset({"thinking", "acting", "waiting", "guide"})}, alike)     # those differ by colour and words

    def test_closed_only_when_the_microphone_is_off(self):
        closed = O.eye("idle", 1.0, mic=False)
        self.assertNotEqual(closed, O.eye("idle", 1.0, mic=True))
        self.assertEqual(O.eye("acting", 1.0, mic=False), O.eye("acting", 1.0, mic=True))      # while it works it is awake

    def test_a_still_eye_does_not_move(self):
        for st in self.STATES:
            self.assertEqual(O.eye(st, 0.02, still=True), O.eye(st, 4.0, still=True), st)

    def test_it_blinks_shortly(self):
        half = [t / 100 for t in range(610) if O.blink(t / 100) < 0.6]
        self.assertTrue(half and max(half) < 0.2, half)


class Words(unittest.TestCase):
    def test_a_question_says_what_it_does(self):
        q, why = O.question_parts("click button 'Send'\nThis sends the mail to sara@example.org. Should I?\nOr just say “yes” or “no”.")
        self.assertEqual((q, why), ("Click “Send”?", "This sends the mail to sara@example.org."))
        self.assertEqual(O.question_parts("Press Shift+Delete?\nThis deletes for good.")[0], "Press Shift+Delete?")
        self.assertEqual(O.question_parts("type 'hello' into entry 'Message' + Return\nIt goes out.")[0], "Type “hello” into “Message” and press Enter?")

    def test_nothing_of_the_reason_is_lost(self):
        _, why = O.question_parts(LONG)
        for part in ("Wall paint, matt", "Forest green", "Sea Road 5, Bergen"):
            self.assertIn(part, why)

    def test_steps_in_plain_words(self):
        for said, shown in (("click button 'Save'", "Clicking “Save”"), ("open firefox", "Opening firefox"), ("key ctrl+s", "Pressing Ctrl+S"), ("", "")):
            self.assertEqual(O.human(said), shown)


class Rules(unittest.TestCase):
    """What the island shows when (the Windows side; the Linux side follows the same rules in GTK, tests/island_move.py)."""

    def test_a_reminder_after_a_task_has_its_own_time(self):
        m = Shown()
        m.handle({"state": "done", "text": "Clicked Book."}, 1000.0)
        m.handle({"say": "Reminder: take the bread out."}, 1000.0 + O.STAYS - 0.1)
        m.step(1000.0 + O.STAYS + 1)
        self.assertEqual((m.rest, m.words), (False, "Reminder: take the bread out."))
        m.step(1000.0 + 3 * O.STAYS)
        self.assertTrue(m.rest)

    def after(self, *msgs, wait=0.0):
        m, now = Shown(), 1000.0
        for d in msgs:
            m.handle(d, now)
        m.step(now + wait)
        return m

    def test_only_the_eye_at_rest(self):
        self.assertTrue(self.after({"state": "idle", "text": ""}).rest)
        self.assertFalse(self.after({"state": "idle", "text": "Say “OpenView, ...” and what you need."}).rest)
        self.assertTrue(self.after({"state": "idle", "text": "Say something."}, wait=O.REST + 0.1).rest)

    def test_a_long_answer_stays_long_enough_to_be_read(self):
        text = "word " * 60
        self.assertFalse(self.after({"state": "done", "text": text}, wait=20).rest)
        self.assertTrue(self.after({"state": "done", "text": text}, wait=23).rest)

    def test_the_answer_does_not_go_while_it_still_works(self):
        self.assertFalse(self.after({"busy": True}, {"state": "blocked", "text": "Trying another way"}, wait=60).rest)

    def test_a_short_think_does_not_replace_the_words_of_the_step(self):
        steps = ({"busy": True}, {"state": "acting", "text": "click button 'Save'"}, {"state": "thinking"})
        self.assertEqual(self.after(*steps, wait=1).words, "Clicking “Save”")
        self.assertEqual(self.after(*steps, wait=3).words, "Thinking")

    def test_the_user_has_the_mouse(self):
        steps = ({"busy": True}, {"state": "paused", "text": f"You are {O.HOLDING}. I wait."})
        self.assertIn("You have the mouse", self.after(*steps).words)
        m = self.after(*steps, wait=3)
        self.assertTrue(m.rest and m.busy)             # only the eye and Stop

    def test_a_question_stays_until_it_is_answered(self):
        m = self.after({"busy": True}, {"confirm": {"id": 1, "text": LONG, "seconds": 60}}, {"state": "thinking"}, wait=50)
        self.assertEqual((m.sign(), m.confirm["question"], m.confirm["yes"]), ("waiting", "Click “Place order”?", "Do it"))
        m.handle({"confirm_done": 2})
        self.assertIsNotNone(m.confirm)
        m.handle({"confirm_done": 1})
        self.assertEqual((m.confirm, m.state), (None, "thinking"))

    def test_pointing_at_it_opens_it(self):
        m = self.after({"state": "idle", "text": ""})
        m.point(True)
        self.assertEqual((m.rest, m.words), (False, "Ready"))
        m.point(False)
        self.assertTrue(m.rest)

    def test_undo_is_offered_for_a_minute_and_then_on_pointing(self):
        m = self.after({"state": "done", "text": "Done."}, {"can_undo": True, "changes": 1})
        self.assertEqual((m.changes, m.offers(1010.0), m.offers(1070.0)), ("1 change", True, False))
        m.point(True)
        self.assertTrue(m.offers(1070.0))
        m.handle({"busy": True}, 1071.0)
        self.assertFalse(m.offers(1071.5))


class Drawing(unittest.TestCase):
    def shots(self):
        start = time.time()
        for z, theme in ((1.0, "dark"), (1.5, "light")):
            for name, msgs, on in (("rest", (), False), ("open", ({"mic": True, "sees": "Reads Firefox. Goes to DeepSeek."},), True), ("no mic", ({"mic": None},), True),
                                   ("works", ({"busy": True, "state": "acting", "text": "click button 'Search'"},), True),
                                   ("timer", ({"busy": True, "timer": {"until": start + 60, "total": 100}, "state": "acting", "text": "Playing"},), False),
                                   ("asks", ({"busy": True, "keys": {"yes": "Win+Shift+Enter", "no": "Win+Shift+Backspace"}}, {"confirm": {"id": 1, "text": LONG, "seconds": 60, "yes": "Buy it", "no": "Don't buy"}}), False),
                                   ("done", ({"state": "done", "text": "I put 3 files into Papers and checked that they are there, all of them readable."}, {"can_undo": True, "changes": 1234}), False)):
                m, a = Shown(), IslandArt(z)
                now = time.time()          # each its own: on a slow computer the last ones came before the pointer had
                for d in msgs:
                    m.handle(d, now)
                if on:
                    m.point(True)
                a.frame(m, theme, now=now)
                pic, lay = a.frame(m, theme, now=now + 1)
                yield f"{name} {theme}", z, m, pic, lay

    def test_every_button_is_there_inside_and_apart(self):
        need = {"rest": set(), "open": {"mic", "type", "gear", "close"}, "no mic": {"type", "gear", "close"}, "works": {"stop", "type", "gear", "close"}, "timer": {"stop"},
                "asks": {"stop", "yes", "no"}, "done": {"undo", "changes"}}
        for name, z, _m, pic, lay in self.shots():
            boxes = {k: v for k, v in lay.items() if k in ("stop", "yes", "no", "undo", "changes", "mic", "type", "gear", "close")}
            self.assertEqual(set(boxes), need[name.rsplit(" ", 1)[0]], name)
            H, W = pic.shape[:2]
            self.assertEqual(lay["size"], [W, H])
            for k, (x, y, w, h) in boxes.items():
                self.assertTrue(16 * z <= x and x + w <= W - 16 * z and 16 * z <= y and y + h <= H - 16 * z, (name, k, boxes[k], lay["size"]))
                self.assertGreaterEqual(min(w, h), int(28 * z), (name, k))
            for (a, p), (b, q) in itertools.combinations(boxes.items(), 2):
                self.assertTrue(p[0] + p[2] <= q[0] or q[0] + q[2] <= p[0] or p[1] + p[3] <= q[1] or q[1] + q[3] <= p[1], (name, a, b))

    def test_a_running_clock_does_not_change_the_width(self):
        """In Segoe UI a 1 is narrower than a 0."""
        plain = IslandArt.tw
        IslandArt.tw = lambda self, f, s: plain(self, f, s) - 3 * self.z * s.count("1")
        self.addCleanup(setattr, IslandArt, "tw", plain)
        now = time.time()
        m, a = Shown(), IslandArt(1.0)
        m.handle({"busy": True, "timer": {"until": now + 75, "total": 100}, "state": "acting", "text": "Playing"}, now)
        a.frame(m, now=now)
        self.assertEqual(len({a.frame(m, now=now + 1 + i / 2)[1]["size"][0] for i in range(40)}), 1)

    def test_it_is_never_wider_than_allowed_and_solid_inside(self):
        for name, z, _m, pic, _lay in self.shots():
            H, W = pic.shape[:2]
            self.assertLessEqual(W, (O.WIDE + 32) * z + 2, name)
            self.assertEqual(int(pic[H // 2, W // 2, 3]), 255, name)              # solid: nothing of the desktop shines through
            self.assertEqual(int(pic[0, 0, 3]), 0, name)                          # its corners let clicks through

    def test_all_of_a_long_question_is_drawn(self):
        m, a = Shown(), IslandArt(1.0)
        now = time.time()
        m.handle({"confirm": {"id": 1, "text": LONG, "seconds": 60}}, now)
        lines = a.wrap(a.f[13, 400], m.confirm["reason"], O.WIDE - 52, 12)
        self.assertEqual(" ".join(lines).split(), m.confirm["reason"].split())
        self.assertFalse(any("…" in s for s in lines))

    def test_an_endless_word_is_broken_and_not_lost(self):
        a = IslandArt(1.0)
        s = "https://example.org/" + "x" * 300
        lines = a.wrap(a.f[13, 400], s, 400, 12)
        self.assertEqual("".join(lines), s)
        self.assertTrue(all(a.tw(a.f[13, 400], x) <= 400 for x in lines))

    def test_nothing_is_drawn_again_at_rest(self):
        m = Shown()
        self.assertFalse(m.moves(False, 1.0) or m.moves(True, 0.01))
        self.assertTrue(m.moves(False, 0.05))              # it blinks
        m.handle({"busy": True, "state": "thinking", "text": "Thinking"})
        self.assertTrue(m.moves(False, 1.0))
        self.assertFalse(m.moves(True, 1.0))               # no movement wanted


class Switch(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.addCleanup(self.w.close)
        self.s = self.w.s
        self.mic = QueueMic()
        self.s.listener = types.SimpleNamespace(mic=self.mic, level=0.3, events=None, speaking=False)

    def last(self, key):
        return next((d[key] for d in reversed(self.w.ov.sent) if key in d), "never")

    def test_the_island_switches_the_microphone(self):
        self.w.ov.on_mic(False)
        self.assertTrue(self.mic.off.is_set() and self.s.microphone_off())
        self.assertIs(self.last("mic"), False)
        self.s._meter()
        self.assertEqual(self.last("level"), "never")
        self.w.ov.on_mic(True)
        self.assertFalse(self.mic.off.is_set())
        self.assertIs(self.last("mic"), True)

    def test_asleep_only_its_name_and_wake_up_count(self):
        self.w.hear("OpenView, go to sleep.")
        self.assertTrue(self.s.asleep and not self.s.quit.is_set())
        self.assertIs(self.last("mic"), False)
        n = len(self.w.ov.sent)
        for words in ("open the mail", "OpenView, open the mail", "wake up", "yes", "OpenView"):
            self.w.hear("", "start")
            self.w.hear(words, "partial")
            self.w.hear(words)
        self.assertEqual((len(self.w.ov.sent), self.w.brain.seen, self.s.running()), (n, [], False))
        self.w.hear("OpenView, wake up.")
        self.assertFalse(self.s.asleep)
        self.assertIs(self.last("mic"), True)
        self.assertGreater(self.s.awake_until, time.time())

    def test_wake_up_and_do_something(self):
        self.w.hear("OpenView, stop listening")
        self.w.hear("OpenView, wake up and go through all the pages")
        self.assertTrue(self.s.running() and not self.s.asleep)

    def test_a_task_goes_on_while_it_sleeps_and_stop_still_stops_it(self):
        a = self.w.begin()
        self.w.hear("OpenView, go to sleep")
        self.assertTrue(self.s.asleep and self.s.running() and not a.stop_event.is_set())
        self.w.hear("stop")
        self.assertFalse(a.stop_event.is_set())          # without the name: the room
        self.w.hear("OpenView, stop", "partial")
        self.assertTrue(a.stop_event.is_set())

    def test_goodbye_still_ends_it(self):
        self.w.hear("OpenView, goodbye")
        self.assertTrue(self.s.quit.is_set())


class Asked(unittest.TestCase):
    def test_the_buttons_say_what_they_do_and_the_ring_stays(self):
        w = World(script=[{"action": "click", "id": 1, "effect": "sends"}] * 5)
        self.addCleanup(w.close)
        w.s.b = b = FakeBackend([el(1, "button", "Send")])
        b.overlay_hidden = True
        w.hear("OpenView, look at this page")
        t0 = time.time()
        while not w.ov.asked and time.time() - t0 < 5:
            time.sleep(0.01)
        self.assertEqual(w.ov.buttons, {"yes": "Send it", "no": "Don't send"})
        aim = [d["aim"] for d in w.ov.sent if d.get("aim")][-1]
        self.assertEqual((aim["label"], aim["hold"]), ("Click Send?", True))
        self.assertTrue(any("Reads" in d.get("sees", "") for d in w.ov.sent), [d for d in w.ov.sent if "sees" in d])


@unittest.skipIf(sys.platform == "win32", "PipeWire")
class RealSwitch(unittest.TestCase):
    """The program that reads the microphone is really gone while it is off (a stand-in for pw-record)."""

    def test_off_ends_the_program_and_on_starts_it_again(self):
        import tempfile
        d = Path(tempfile.mkdtemp())
        (d / "pw-record").write_text("#!/bin/sh\nexec cat /dev/zero\n")
        (d / "pw-record").chmod(0o755)
        got, mic = [], Mic()
        with mock.patch.dict(os.environ, PATH=f"{d}:{os.environ['PATH']}"):
            def read():
                for c in mic.chunks():
                    got.append(len(c))
                    time.sleep(0.002)
            t = threading.Thread(target=read, daemon=True)
            t.start()
            wait = lambda f: next((True for _ in range(300) if f() or time.sleep(0.01)), False)      # noqa: E731
            self.assertTrue(wait(lambda: len(got) > 5))
            first = mic.proc
            mic.switch(False)
            self.assertTrue(wait(lambda: first.poll() is not None))
            self.assertTrue(wait(lambda: got[-1] == 0))          # whoever was speaking is told: not heard to the end
            n = len(got)
            time.sleep(0.25)
            self.assertEqual((len(got), mic.problem), (n, ""))
            mic.switch(True)
            self.assertTrue(wait(lambda: len(got) > n + 5 and got[-1] == CHUNK))
            self.assertIsNot(mic.proc, first)
            mic.stop()
            t.join(3)
            self.assertFalse(t.is_alive())


if __name__ == "__main__":
    unittest.main()
