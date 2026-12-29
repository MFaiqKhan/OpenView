"""Another model at the hard moments (tandem/helper.py): when it is asked, what it may do, and that a task never depends on it."""
from __future__ import annotations

import http.server
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.fakes import TMP, FakeBackend, FakeBrain, el  # noqa: E402
from tandem import cloud, helper  # noqa: E402
from tandem.agent import Agent, Options  # noqa: E402
from tandem.helper import FEW, LONG, MOST, Helper, hard  # noqa: E402

OK, NOT, SAME = "click 'A' -> clicked 'A'", "click 'B' -> NOT clicked: it is not there", "click 'C' -> clicked 'C' (screen did not change)"


class WhenTest(unittest.TestCase):
    def test_plain_steps_and_one_slip_are_not_hard(self):
        for h in ([], [OK] * 9, [NOT], [OK, NOT], [NOT, OK], [NOT, NOT, OK], [OK, "(the user took the mouse for a while; look at the screen again)"]):
            self.assertEqual(hard(h), "", h)

    def test_hard_moments(self):
        self.assertEqual(hard([OK, NOT, SAME]), "failed")
        self.assertEqual(hard([NOT, OK, NOT]), "failed")
        self.assertEqual(hard([OK, "x -> NOT done: you did exactly this 3 times already from this same screen"]), "loop")
        self.assertEqual(hard([OK, OK + ". NOTE: the last 5 steps, with the one you just chose, are the same as the 5 before them."]), "loop")
        self.assertEqual(hard([OK, "done -> a second look at the screen doubts it: C2 is empty"]), "doubt")
        self.assertEqual(hard([OK, "done -> NOT YET: a second look found a mistake, and it was checked once more: C2 is empty"]), "doubt")

    def test_what_is_nobodys_fault_does_not_count(self):
        moved = "click 'B' -> NOT clicked: what you pointed at changed while you were deciding: look again"
        self.assertEqual(hard([moved, moved, moved]), "")
        self.assertEqual(hard([OK, "Send -> NOT done: the user said no", "Send -> NOT done: the user said no"]), "")

    def test_a_few_steps_each_time_and_not_more_than_so_many(self):
        h = Helper("think")
        self.assertEqual([h.turn([OK, NOT, NOT] if s == 3 else [OK], s) for s in range(1, 7)], [False, False, True, True, False, False])
        h.begin()
        self.assertEqual(sum(h.turn([NOT, NOT], s) for s in range(1, 60)), MOST)
        h.begin()
        self.assertFalse(h.turn([OK], 1))

    def test_a_long_task_also_if_that_very_step_was_sent_along(self):
        h = Helper("think")
        self.assertEqual([s for s in (13, 14, 17, 18, 19, 20) if h.turn([OK], s)], [17, 18])
        self.assertEqual(h.why, "long")
        self.assertGreater(LONG, FEW)


class Other:
    """Stands for the brain at the other service."""
    model, sees = "big-one", True

    def __init__(self, *answers):
        self.answers, self.asked, self.calls, self.temperature = list(answers), [], [], 0

    def _chat(self, msgs, schema=None, timeout=0):
        self.asked.append(msgs)
        self.calls.append({"t": 1})
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a if isinstance(a, str) else json.dumps(a), 0.5


def go(other, steps, screen=None, confirm=lambda d, a: False, goal="press the right button", which="there:big-one"):
    b = FakeBackend(screen or [el(1, "button", "Wrong"), el(2, "button", "Right", box=(200, 10, 60, 30))])
    brain = FakeBrain(steps)
    brain.calls, brain.temperature, brain.series = [], 0.0, True
    a = Agent(b, brain, home=tempfile.mkdtemp(dir=TMP), options=Options(speed="fast", done_check=False, quick=False, route=False), on_confirm=confirm)
    a._helper = Helper(which)
    with mock.patch.object(helper, "make", side_effect=[other] if not isinstance(other, Exception) else other):
        return b, brain, a.run(goal)


LOST = {"action": "click", "id": 99}      # there is no such item


class TaskTest(unittest.TestCase):
    def test_it_takes_over_and_gives_back(self):
        o = Other({"action": "click", "id": 2}, {"action": "click", "id": 1})
        b, brain, r = go(o, [LOST, LOST, {"action": "done", "summary": "x"}])
        self.assertEqual([c[1] for c in b.did if c[0] == "click"].__len__(), 2)
        self.assertEqual((len(o.asked), len(brain.seen)), (2, 3))
        self.assertEqual(r["status"], "done-claimed")
        self.assertEqual([c.get("helper") for c in brain.calls], [True, True])

    def test_it_sees_the_same_and_gets_the_same_rules(self):
        o = Other({"action": "done", "summary": "x"})
        go(o, [LOST, LOST])
        self.assertIn("GOAL: press the right button", o.asked[0][1]["content"])
        self.assertIn("NOT", o.asked[0][1]["content"])
        self.assertEqual(o.asked[0][0]["role"], "system")

    def test_a_refusal_or_nonsense_never_ends_the_task(self):
        for bad in (cloud.CloudError("full"), "sorry, I cannot", "{}", ValueError("x"), OSError("no line")):
            o = Other(bad, bad)
            b, brain, r = go(o, [LOST, LOST, {"action": "click", "id": 2}, {"action": "done", "summary": "x"}])
            self.assertEqual(r["status"], "done-claimed", bad)
            self.assertEqual(len([c for c in b.did if c[0] == "click"]), 1)

    def test_who_refused_is_left_alone(self):
        o = Other(cloud.CloudError("full"))
        go(o, [LOST] * 3 + [{"action": "done", "summary": "x"}])
        self.assertEqual(len(o.asked), 1)

    def test_a_service_that_is_not_there(self):
        b, brain, r = go(cloud.CloudError("no saved service named there"), [LOST, LOST, {"action": "done", "summary": "x"}])
        self.assertEqual(r["status"], "done-claimed")

    def test_its_steps_are_asked_about_like_any_other(self):
        asked = []
        o = Other({"action": "click", "id": 2}, {"action": "done", "summary": "x"})
        b, brain, r = go(o, [LOST, LOST, {"action": "done", "summary": "x"}], [el(1, "button", "Next"), el(2, "button", "Delete account", box=(200, 10, 60, 30))],
                         confirm=lambda d, a: asked.append(d.category) or False, goal="show me the settings")
        self.assertEqual(len(asked), 1)
        self.assertEqual([c for c in b.did if c[0] == "click"], [])

    def test_think_asks_nobody_else(self):
        thought = []

        class B(FakeBrain):
            def decide(self, obs, img=None):
                thought.append(self.think)
                return super().decide(obs, img)
        b = FakeBackend([el(1, "button", "A")])
        brain = B([LOST, LOST, {"action": "wait"}, {"action": "wait"}, {"action": "done", "summary": "x"}])
        a = Agent(b, brain, home=tempfile.mkdtemp(dir=TMP), options=Options(speed="fast", done_check=False, quick=False, route=False))
        a._helper = Helper("think")
        with mock.patch.object(helper, "make", side_effect=AssertionError):
            a.run("press A")
        self.assertEqual(thought[2:4], [True, True])

    def test_nobody_unless_named(self):
        a = Agent(FakeBackend([]), FakeBrain([{"action": "done", "summary": "x"}]), home=tempfile.mkdtemp(dir=TMP), options=Options(speed="fast"))
        self.assertEqual(Options().helper, "")
        a.run("press A")
        self.assertIsNone(a._helper)


class LineTest(unittest.TestCase):
    def test_a_full_service_is_asked_once_and_no_other(self):
        hits = []

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_POST(self):
                d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                hits.append((self.path, d["model"], self.headers["Authorization"]))
                self.send_response(429)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        h = Helper("x:big")
        h.brain = helper.at({"name": "x", "url": f"http://127.0.0.1:{srv.server_port}/v1", "model": "big", "pictures": False, "key": "k"})
        first = FakeBrain([])
        first.calls = []
        with self.assertRaises(cloud.CloudError):
            h.decide(cloud_like(), "GOAL: x", None)
        self.assertEqual(hits, [("/v1/chat/completions", "big", "Bearer k")])
        self.assertIsNone(h.decide(cloud_like(), "GOAL: x", None))
        self.assertEqual(len(hits), 1)

    def test_only_what_the_user_named(self):
        two = [{"name": "a", "url": "https://a.test/v1", "model": "m1", "pictures": True, "key": "ka"}, {"name": "b", "url": "https://b.test/v1", "model": "m2", "pictures": False, "key": "kb"}]
        with mock.patch.object(cloud, "extra_services", return_value=two):
            b = helper.make("b:other/m:free")
            self.assertEqual((b.model, b.url, b.sees, b.routes), ("other/m:free", "https://b.test/v1/chat/completions", False, []))
            self.assertEqual(helper.make("a").model, "m1")
            with self.assertRaises(cloud.CloudError):
                helper.make("c:m")


def cloud_like():
    return mock.Mock(series=True, by_name=True, sees=True, aims=True, opens_pages=False, temperature=0.0, calls=[])


if __name__ == "__main__":
    unittest.main()
