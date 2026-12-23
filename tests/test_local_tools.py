"""Show numbers, dry runs, the island's text bar and Undo button, local commands without a model, and the mouse speed."""
import io
import sys
import threading
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fakes import FakeBackend, FakeBrain, FakeOverlay, NoCalls, el, home_with_docs, tree  # noqa: E402  (sets the temporary folders first)

from tandem import app, draw, numbers  # noqa: E402
from tandem.agent import Agent, Options, answers_own_question  # noqa: E402
from tandem.backends.base import MOUSE_SPEEDS, Backend  # noqa: E402
from tandem.brain import NO_MODEL, NoModel, NoModelError  # noqa: E402
from tandem.cloud import make_brain  # noqa: E402
from tandem.dryrun import DryRunBackend  # noqa: E402
from tandem.session import Session  # noqa: E402
from tandem.voice import Speech  # noqa: E402


def agent(els, brain=None, **kw):
    home, docs = home_with_docs()
    b = FakeBackend(els)
    a = Agent(b, brain or NoCalls(), home=home, options=Options(speed="fast", **kw), allowed_roots=[str(docs)])
    return a, b, docs


def inside(point, box):
    x, y = point
    return box[0] <= x <= box[0] + box[2] and box[1] <= y <= box[1] + box[3]


SCREEN = [el(1, "push button", "Save", box=(400, 20, 60, 24)), el(2, "entry", "Search", box=(20, 20, 200, 24)),
          el(3, "paragraph", "Hello there", box=(20, 100, 300, 20)), el(4, "link", "Help", box=(20, 200, 40, 20)),
          el(5, "push button", "Off the screen", box=(700, 20, 40, 20)), el(6, "push button", "Hidden", box=(20, 300, 40, 20), states=("offscreen",))]


class NumbersTest(unittest.TestCase):
    def test_the_words(self):
        p = numbers.parse
        self.assertEqual(p("show numbers"), {"cmd": "show"})
        self.assertEqual(p("Please show me the numbers."), {"cmd": "show"})
        self.assertEqual(p("number the controls"), {"cmd": "show"})
        self.assertEqual(p("hide numbers"), {"cmd": "hide"})
        self.assertEqual(p("click 3"), {"cmd": "pick", "n": 3, "action": "click"})
        self.assertEqual(p("click number 12"), {"cmd": "pick", "n": 12, "action": "click"})
        self.assertEqual(p("double click four"), {"cmd": "pick", "n": 4, "action": "double_click"})
        self.assertEqual(p("right-click 2")["action"], "right_click")
        self.assertEqual(p("type into 2 Hello World"), {"cmd": "type", "n": 2, "text": "Hello World"})
        self.assertEqual(p("type “Dear Sam,” into 5"), {"cmd": "type", "n": 5, "text": "Dear Sam,"})
        for other in ("click twice", "press 3", "click Save", "type 'hello'", "open the browser", "show me the Save button"):
            self.assertIsNone(p(other), other)

    def test_reading_order_and_only_what_can_be_pointed_at(self):
        items = numbers.number(SCREEN, {"title": "Page", "box": (0, 0, 640, 400)}, (640, 400))
        self.assertEqual([(i["n"], i["name"]) for i in items], [(1, "Search"), (2, "Save"), (3, "Help")])

    def test_many_tags_are_drawn_where_circles_stop_at_eight(self):
        boxes = [[10 + 60 * (i % 10), 10 + 40 * (i // 10), 50, 30] for i in range(30)]
        measure = lambda t: (len(t) * 7, 14)  # noqa: E731
        tags = [s for s in draw.layout([{"shape": "number", "box": b, "number": i + 1} for i, b in enumerate(boxes)], 640, 400, measure) if s[0] == "tag"]
        self.assertEqual([s[3] for s in tags], [str(i) for i in range(1, 31)])
        for s, b in zip(tags, boxes):
            self.assertLessEqual(abs(s[1] - b[0]) + abs(s[2] - b[1]), 4)       # at the top left of its control
        circles = [s for s in draw.layout([{"shape": "circle", "box": b} for b in boxes], 640, 400, measure) if s[0] == "ellipse"]
        self.assertEqual(len(circles), draw.MAX_MARKS)

    def test_show_then_click_by_number_with_no_model(self):
        a, b, _ = agent(SCREEN)
        drawn, kept = [], []
        a.on_marks, a.on_numbers = (lambda marks, moved: drawn.append(marks)), kept.append
        r = a.run("show numbers")
        self.assertEqual((r["status"], r["numbers"]), ("done-quick", 3))
        self.assertEqual(len(drawn[-1]), 3)
        self.assertEqual(b.did, [])                         # showing numbers does nothing to any program
        items = kept[-1]
        for n, name in ((2, "Save"), (3, "Help")):
            a2, b2, _ = agent(SCREEN)
            a2.numbered = items
            r = a2.run(f"click {n}")
            self.assertEqual(r["status"], "done-quick", r)
            (kind, x, y), = b2.did
            box = next(e.box for e in SCREEN if e.name == name)
            self.assertTrue(kind == "click" and inside((x, y), box), (n, b2.did, box))
        a3, b3, _ = agent(SCREEN)
        a3.numbered = items
        r = a3.run("type into 1 Hello World")
        self.assertIn(("type", "Hello World"), b3.did)

    def test_a_changed_screen_asks_for_the_numbers_again(self):
        items = numbers.number(SCREEN, {"title": "Page", "box": (0, 0, 640, 400)}, (640, 400))
        moved = [el(1, "push button", "Save", box=(400, 300, 60, 24))]
        a, b, _ = agent(moved)
        a.numbered = items
        r = a.run("click 2")
        self.assertEqual((r["status"], b.did), ("numbers-gone", []))
        self.assertIn("show numbers", r["summary"])

    def test_without_numbers_click_3_is_the_button_named_3(self):
        a, b, _ = agent([el(1, "push button", "3", box=(10, 10, 30, 30))])
        r = a.run("click 3")
        self.assertEqual(r["status"], "done-quick")
        self.assertEqual([x[0] for x in b.did], ["click"])

    def test_a_circle_around_a_named_control_needs_no_model(self):
        a, b, _ = agent(SCREEN, brain=NoModel())          # with a model the model draws it, with its notes
        drawn = []
        a.on_marks = lambda marks, moved: drawn.append(marks)
        r = a.run("show me the Save button")
        self.assertEqual(r["status"], "done-quick", r)
        self.assertEqual(drawn[-1][0]["box"], [400, 20, 60, 24])
        self.assertEqual(b.did, [])


class DryRunTest(unittest.TestCase):
    def test_a_whole_plan_and_nothing_changes(self):
        home, docs = home_with_docs()
        (docs / "a.txt").write_text("keep me")
        before = tree(home)
        # the field holds a name already: in a dry run nothing gets typed, and an empty form is never sent, not even on paper
        els = [el(1, "push button", "Send", page=True, box=(10, 90, 100, 30)), el(2, "entry", "Name", page=True, box=(10, 50, 100, 30), value="Sam")]
        script = [{"action": "type", "id": 2, "text": "Sam"}, {"action": "click", "id": 1},
                  {"action": "write_file", "path": "~/Documents/b.txt", "text": "hi"},
                  {"action": "move_files", "files": ["~/Documents/a.txt"], "to": "the trash"},
                  {"action": "key", "keys": "ctrl+s"}, {"action": "open_app", "app": "text editor"},
                  {"action": "done", "summary": "all of it"}]
        b, launched, asked = FakeBackend(els), [], []
        a = Agent(b, FakeBrain(script), home=home, launcher=lambda *x, **k: launched.append(x), allowed_roots=[str(docs)],
                  options=Options(speed="fast", dry_run=True), on_confirm=lambda d, act: asked.append(d) or True)
        aims = []
        a.on_aim = lambda box, label: aims.append((box, label))
        r = a.run("Write Sam into the form, send it, write b.txt, trash a.txt, save and open the editor")
        self.assertEqual(r["status"], "done-dry-run", r)
        self.assertEqual([p["action"]["action"] for p in r["planned"]], ["type", "click", "write_file", "move_files", "key", "open_app"])
        self.assertIn("would_ask", r["planned"][1])                 # the gate still judges: Send would be asked about
        self.assertEqual((b.did, launched, asked), ([], [], []))
        self.assertEqual(tree(home), before)
        self.assertTrue(any(label.startswith("Dry run") and box == [10, 90, 100, 30] for box, label in aims))

    def test_a_quick_command_in_a_dry_run(self):
        a, b, _ = agent([], brain=NoCalls(), dry_run=True)
        r = a.run("scroll down")
        self.assertEqual((r["status"], b.did), ("done-dry-run", []))

    def test_the_second_wall_holds_every_input(self):
        real = FakeBackend([el(1, "push button", "OK")])
        held = []
        d = DryRunBackend(real, held)
        d.click(1, 2)
        d.key("ctrl+s")
        self.assertEqual(d.type_text("abc"), 3)
        d.focus_window("Notes")
        d.on_stop = "set"
        self.assertEqual((real.did, [h["call"] for h in held]), ([], ["click", "key", "type_text", "focus_window"]))
        self.assertEqual((d.screen_size(), len(d.snapshot()), real.on_stop), ((640, 400), 1, "set"))


class IslandTextBarTest(unittest.TestCase):
    """Typing in the island and speaking work in the same session; typed words never say yes."""

    def session(self, script, els=(), **kw):
        home, docs = home_with_docs()
        ov = FakeOverlay(**kw)
        b = FakeBackend(els)
        s = Session(b, FakeBrain(script), home, None, [str(docs)], Options(speed="fast"), overlay=ov, confirm_seconds=5, log=lambda t: None)
        return s, b, ov

    def pump(self, s):
        while not s.events.empty():
            s.handle(s.events.get())

    def drain(self, s, t=8):
        t0 = time.time()
        while (s.running() or s.result is not None) and time.time() - t0 < t:
            self.pump(s)
            if not s.running() and s.result is not None:
                s._finish()
            time.sleep(0.01)

    def test_the_overlay_passes_on_the_bar_and_the_undo_button(self):
        from tandem.overlay import Overlay
        ov = Overlay.__new__(Overlay)
        got = []
        ov.on_stop, ov._on_close, ov.close_asked, ov.answers, ov.ready, ov.layout, ov.island, ov.layer = \
            (lambda: None), (lambda: None), False, {}, threading.Event(), {}, None, None
        ov.on_typed, ov.on_typing, ov.on_undo = (lambda t: got.append(("typed", t))), (lambda on: got.append(("typing", on))), (lambda: got.append(("undo",)))
        ov.p = types.SimpleNamespace(stdout=io.StringIO('{"typing": true}\n{"typed": "open the browser"}\n{"typing": false}\n{"undo": true}\n'))
        ov._read()
        self.assertEqual(got, [("typing", True), ("typed", "open the browser"), ("typing", False), ("undo",)])

    def test_typed_and_spoken_in_one_session(self):
        s, b, ov = self.session([lambda: time.sleep(0.15) or {"action": "click", "id": 1}] * 40, [el(1, "button", "Next")])
        self.assertEqual(ov.on_typed, s.typed_from_island)
        ov.on_typed("go through all the pages")                 # typed: a task
        self.pump(s)
        self.assertTrue(s.running())
        time.sleep(0.1)
        ov.on_typing(True)                                      # the bar opens: the task holds still
        self.pump(s)
        self.assertTrue(s.agent.pause_event.is_set())
        ov.on_typed("make it bold")                             # typed while it runs: joins the task
        self.pump(s)
        self.assertEqual(s.agent.extra_user_text, ["make it bold"])
        self.assertFalse(s.agent.pause_event.is_set())
        s.handle(Speech("final", "OpenView, stop", time.time(), time.time()))   # and the voice still works
        self.drain(s)
        self.assertEqual(s.history[-1]["status"], "stopped")

    def test_typed_yes_never_approves(self):
        s, b, ov = self.session([{"action": "click", "id": 1}], [el(1, "push button", "Send", page=True)], answer=None, hold=True)
        s.handle(Speech("final", "OpenView, send the message", time.time(), time.time()))
        t0 = time.time()
        while not s._awaiting and time.time() - t0 < 5:
            time.sleep(0.01)
        self.assertTrue(s._awaiting)
        for yes in ("yes", "Yes, do it", "OpenView, yes"):
            ov.on_typed(yes)
            self.pump(s)
            self.assertIsNone(s._voice_answer, yes)
        ov.on_typed("no")
        self.pump(s)
        self.drain(s)
        self.assertEqual(b.did, [])
        self.assertFalse(s.history[-1].get("confirmations", [{}])[0].get("approved"))

    def test_spoken_yes_still_approves(self):
        s, b, ov = self.session([{"action": "click", "id": 1}], [el(1, "push button", "Send", page=True)], answer=None, hold=True)
        s.handle(Speech("final", "OpenView, send the message", time.time(), time.time()))
        t0 = time.time()
        while not s._awaiting and time.time() - t0 < 5:
            time.sleep(0.01)
        s.handle(Speech("final", "yes", time.time(), time.time()))
        self.drain(s)
        self.assertEqual([x[0] for x in b.did], ["click"])

    def test_the_undo_button_puts_the_files_back(self):
        s, b, ov = self.session([{"action": "write_file", "path": "~/Documents/n.txt", "text": "new"}, {"action": "done", "summary": "ok"}], answer=True)
        docs = s.roots[0]
        s.handle(Speech("final", "OpenView, write new into ~/Documents/n.txt", time.time(), time.time()))
        self.drain(s)
        self.assertTrue(any(m.get("can_undo") for m in ov.sent))
        ov.on_undo()
        self.pump(s)
        self.assertFalse(__import__("os").path.exists(f"{docs}/n.txt"))
        self.assertIs([m["can_undo"] for m in ov.sent if "can_undo" in m][-1], False)


class NoModelTest(unittest.TestCase):
    def test_skip_for_now_means_local_commands_only(self):
        brain = make_brain("none")
        self.assertIsInstance(brain, NoModel)
        with self.assertRaises(NoModelError):
            brain.decide("x")
        home, docs = home_with_docs()
        ov = FakeOverlay()
        b = FakeBackend(SCREEN)
        s = Session(b, brain, home, None, [str(docs)], Options(speed="fast"), overlay=ov, log=lambda t: None)
        s.handle(Speech("final", "OpenView, write a poem about the sea", time.time(), time.time()))
        self.assertFalse(s.running())
        self.assertIn({"say": NO_MODEL}, ov.sent)
        for cmd, did in (("scroll down", "scroll"), ("show numbers", None), ("click 2", "click")):
            s.handle(Speech("final", f"OpenView, {cmd}", time.time(), time.time()))
            t0 = time.time()
            while (s.running() or s.result is not None) and time.time() - t0 < 5:
                if not s.running() and s.result is not None:
                    s._finish()
                time.sleep(0.01)
            self.assertTrue(s.history[-1]["status"].startswith("done"), (cmd, s.history[-1]))
            if did:
                self.assertEqual(b.did[-1][0], did, cmd)
        self.assertEqual(len(s.numbers), 3)

    def test_the_settings(self):
        args = app.start_args({**app.DEFAULTS, "model": "none"})
        self.assertEqual(args[args.index("--model") + 1], "none")
        self.assertNotIn("--api-model", args)
        self.assertNotIn("--mouse-speed", app.start_args(dict(app.DEFAULTS)))
        args = app.start_args({**app.DEFAULTS, "mouse_speed": "deliberate"})
        self.assertEqual(args[args.index("--mouse-speed") + 1], "deliberate")


class MouseSpeedTest(unittest.TestCase):
    def test_speeds(self):
        b = Backend()
        self.assertEqual(b.glide_for(1, 0.0), (1, 0.0))                    # fast is the old behaviour: a jump
        for name, (steps, secs) in MOUSE_SPEEDS.items():
            b.set_mouse_speed(name)
            self.assertEqual(b.glide_for(1, 0.0), (steps, secs))
            self.assertEqual(b.glide_for(12, 0.25), (12, 0.25))            # a drag keeps its own path
        self.assertEqual(b.set_mouse_speed("nonsense").glide, MOUSE_SPEEDS["fast"])
        self.assertLess(MOUSE_SPEEDS["fast"][1], MOUSE_SPEEDS["balanced"][1])
        self.assertLess(MOUSE_SPEEDS["balanced"][1], MOUSE_SPEEDS["deliberate"][1])

    def test_the_wayland_pointer_glides_and_each_point_counts_as_its_own(self):
        try:
            from tandem.backends.wayland import WaylandDesktop
        except (ImportError, ValueError) as e:
            self.skipTest(f"no Wayland backend here: {e}")
        sent = []
        stub = types.SimpleNamespace(_cursor=(0.0, 0.0), _our_moves=[], _rd=lambda m, f, args: sent.append(args),
                                     stream=1, screen_size=lambda: (1920, 1080), glide_for=Backend.glide_for.__get__(Backend().set_mouse_speed("balanced")))
        WaylandDesktop.move(stub, 120, 60)
        self.assertEqual(len(sent), MOUSE_SPEEDS["balanced"][0])
        self.assertEqual(sent[-1][1:], (120.0, 60.0))
        self.assertGreaterEqual(len(stub._our_moves), len(sent))       # the hand watcher knows every one of them
        WaylandDesktop.move(stub, 5000, -7)                            # never outside of the screen
        self.assertEqual(sent[-1][1:], (1919.0, 0.0))


class AnswerKeysTest(unittest.TestCase):
    def test_the_islands_answer_keys(self):
        for k in ("meta+shift+return", "Meta+Shift+Enter", "super+shift+enter", "win+shift+backspace", "shift+meta+return"):
            self.assertTrue(answers_own_question(k), k)
        for k in ("ctrl+s", "meta+e", "shift+return", "meta+shift+m", ""):
            self.assertFalse(answers_own_question(k), k)

    def test_the_agent_never_presses_them(self):
        a, b, _ = agent([], brain=FakeBrain([{"action": "key", "keys": "meta+shift+return"}, {"action": "done", "summary": "x"}]))
        a.run("press the keys")
        self.assertEqual(b.did, [])
        self.assertIn("only the user may answer", a.brain.seen[-1])         # the model is told why, in its HISTORY


if __name__ == "__main__":
    unittest.main()
