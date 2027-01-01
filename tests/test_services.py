"""The connection to the model services against stand-ins on this computer: a question that nobody waits for any more, two questions at the
same time, and what OpenView remembers about a service. No real service is asked."""
import http.server
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import fakes
from fakes import FakeBackend
from test_wire import Proxy, Service, soon, through_a_proxy
from tandem import cloud, providers, settle, wire
from tandem.agent import Agent, Options
from tandem.brain import Brain

WAIT = '{"thought": "t", "action": "wait"}'
OURS = ("TANDEM_", "ANTHROPIC_", "DEEPSEEK_")


def says(text=WAIT, **usage):
    """An answer, in the shape of the OpenAI-style services and in Anthropic's."""
    return 200, {"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 9, "completion_tokens": 9, "input_tokens": 9, "output_tokens": 9, **usage},
                 "id": "m", "type": "message", "role": "assistant", "model": "x", "stop_reason": "end_turn", "stop_sequence": None,
                 "content": [{"type": "text", "text": text}]}


def no(code, text="", **headers):
    return code, {"error": {"message": text}}, headers


class Case(unittest.TestCase):
    def setUp(self):
        self.addCleanup(mock.patch.stopall)
        self.dir = tempfile.mkdtemp(dir=fakes.TMP)
        mock.patch.dict(os.environ, {"TANDEM_DATA": os.environ["TANDEM_DATA"]}).start()
        for k in [k for k in os.environ if k.startswith(OURS) and k != "TANDEM_DATA" or k.lower().endswith("_proxy")]:
            del os.environ[k]
        mock.patch.object(cloud, "KEY_FILE", Path(self.dir, "cfg/deepseek-key")).start()
        mock.patch.object(cloud, "_ENV", {}).start()

    def service(self, on):
        s = Service(on)
        s.base = s.url.removesuffix("/chat")
        self.addCleanup(s.stop)
        return s

    def two(self, a, b=lambda n, body: says()):
        """Two saved services, the first one in use."""
        a, b = self.service(a), self.service(b)
        for n, s in (("a", a), ("b", b)):
            cloud.save_extra(n, s.base, n + "-model", False, "key-" + n)
            time.sleep(0.002)                            # they are used in the order in which they were added
        (cloud.services_dir() / "last-ok").unlink(missing_ok=True)
        brain = cloud.make_brain("cloud")
        self.assertEqual((brain.name, brain.model), ("a", "a-model"))
        return brain, a, b

    def one(self, on, model="m"):
        s = self.service(on)
        cloud.save_extra("a", s.base, model, False, "k")
        return cloud.make_brain("cloud"), s

    def remembered(self, model="m"):
        return {k: v for k, v in cloud.known("127.0.0.1", model).items() if k != "when"}

    @staticmethod
    def together(*ask):
        """These at the same time. What each of them ended with."""
        got = {}

        def run(i, f):
            try:
                got[i] = f()
            except Exception as e:  # noqa: BLE001
                got[i] = e
        ts = [threading.Thread(target=run, args=x) for x in enumerate(ask)]
        [t.start() for t in ts]
        [t.join(20) for t in ts]
        return [got.get(i) for i in range(len(ask))]


class SlowTest(Case):
    """23 December 2026: a free service took up to 33 s for an answer while two others with the same model were saved. Only a refusal went on
    to the next one."""

    def setUp(self):
        super().setUp()
        mock.patch.object(cloud, "HERE", ()).start()             # the stand-ins count as services on the internet
        mock.patch.object(cloud, "LATE", 0.3).start()

    def pair(self, a, b, models=("x/deepseek-v4.1-flash-1214-free", "deepseek-v4.1-flash"), pictures=(False, False)):
        a, b = self.service(a), self.service(b)
        for n, s, m, p in zip("ab", (a, b), models, pictures):
            cloud.save_extra(n, s.base, m, p, "key-" + n)
            time.sleep(0.002)
        (cloud.services_dir() / "last-ok").unlink(missing_ok=True)
        return cloud.make_brain("cloud"), a, b

    @staticmethod
    def ask(brain):
        t = time.time()
        said, seconds = brain._chat([{"role": "user", "content": "OBS"}])
        return said, seconds, time.time() - t

    def test_the_same_model_is_known_by_other_names(self):
        same = ("deepseek/deepseek-v4.1-flash-1214-free", "deepseek-v4.1-flash", "deepseek/deepseek-v4.1-flash:free", "DeepSeek-V4.1-Flash")
        self.assertEqual({cloud.kin(m) for m in same}, {"deepseek-v4.1-flash"})
        for a, b in (("deepseek-v4.1-flash", "deepseek-v4-pro"), ("claude-opus-5-5", "claude-opus-5"), ("qwen/qwen3.8-27b", "qwen3.8-7b"), ("gpt-4o", "gpt-4o-mini")):
            self.assertNotEqual(cloud.kin(a), cloud.kin(b))
        self.assertEqual(cloud.kin("gpt-4o-2024-08-06"), "gpt-4o")

    def test_a_quick_answer_asks_nobody_else(self):
        brain, a, b = self.pair(lambda n, body: says("one"), lambda n, body: says("two"))
        self.assertEqual([self.ask(brain)[0] for _ in range(3)], ["one"] * 3)
        time.sleep(0.4)
        self.assertEqual(len(b.asked), 0)

    def test_one_question_is_thought_about_for_long_and_the_others_are_not(self):
        """An objection of the last check is worth long thinking. That is no slow service: nobody else is asked, and its pace is not noted. What is asked
        meanwhile by others is answered at once."""
        long_, came = threading.Event(), []

        def one(n, body):
            if json.loads(body).get("reasoning_effort") == "max":
                long_.set()
                time.sleep(0.8)
                return says('{"why": "it stands there", "right": "no", "wrong": ""}')
            return says("quick")
        brain, a, b = self.pair(one, lambda n, body: says("two"))
        t = threading.Thread(target=lambda: came.append(brain.confirm("GOAL: x", "line 3 is gone")))
        t.start()
        self.assertTrue(long_.wait(5))
        self.assertEqual(self.ask(brain)[0], "quick")
        t.join(5)
        self.assertEqual((came[0][0], brain.why), ("", "it stands there"))
        self.assertEqual(len(b.asked), 0)
        slow, quick = (next(x for x in map(json.loads, a.asked) if ("reasoning_effort" in x) == how) for how in (True, False))
        self.assertEqual((slow["max_tokens"], quick["max_tokens"], quick["thinking"]), (cloud.LONG, 8000, {"type": "disabled"}))
        self.assertNotIn("thinking", slow)
        self.assertEqual((slow["stream"], quick["stream"], "stream_options" in quick), (True, False, False))
        self.assertLess(brain._pace[brain.who, brain.model], 0.5)
        self.assertFalse(cloud._long())

    def test_a_service_that_does_not_know_the_longest_thinking(self):
        """It is asked for the most that it has. And the refusal is not held against the quick questions: their word for "answer at once" can be the same setting, and without
        it a model thinks at every step."""
        for named in (True, False):
            with self.subTest(named=named):
                def one(n, body):
                    d = json.loads(body)
                    if "thinking" in d:
                        return 400, {"error": {"message": "Unknown parameter: 'thinking'.", "param": "thinking"}}
                    how = d.get("reasoning_effort")
                    if how == "max":
                        return 400, {"error": {"message": "Invalid value: 'max'. Supported values are: 'none', 'low', 'medium', 'high'.", "param": "reasoning_effort"} if named else
                                     {"message": "Unsupported parameter value"}}
                    return says('{"why": "", "right": "no", "wrong": ""}' if how == "high" else f"quick {how}")
                brain, a, b = self.pair(one, lambda n, body: says("two"))
                self.ask(brain)                                    # here it learns this service's word for "at once"
                self.assertEqual(self.ask(brain)[0], "quick none")
                for _ in range(4):
                    brain.confirm("GOAL: x", "line 3 is gone")
                self.assertEqual(self.ask(brain)[0], "quick none")
                self.assertEqual([json.loads(x).get("reasoning_effort") for x in a.asked][-9:], ["max", "high"] * 4 + ["none"])

    def test_long_thinking_comes_as_a_stream(self):
        """29 December 2026: TokenRouter's gateway gave up on every answer from which it had heard nothing for about 100 s, so long thinking never came through."""
        def piece(**kw):
            return b"data: " + json.dumps(kw).encode() + b"\n\n"
        words = '{"why": "\u017eluta \u2028 line", "right": "yes", "wrong": "C2"}'
        said = [b": keep-alive\n\n", *[piece(choices=[{"delta": {"role": "assistant", "content": None, "reasoning_content": "hm"}}]) for _ in range(4)],
                *[piece(choices=[{"delta": {"content": words[i:i + 7]}}]) for i in range(0, len(words), 7)], piece(choices=[{"delta": {}, "finish_reason": "stop"}]),
                piece(choices=[], usage={"prompt_tokens": 9, "completion_tokens": 40, "completion_tokens_details": {"reasoning_tokens": 30}}), b"data: [DONE]\n\n"]
        gaps = []

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                gaps.append(asked["stream"])
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                for x in said:
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(x), x))
                    self.wfile.flush()
                    time.sleep(0.06)
                self.wfile.write(b"0\r\n\r\n")

            def log_message(self, *a): pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        cloud.save_extra("a", f"http://127.0.0.1:{srv.server_port}/v1", "m", False, "k")
        brain = cloud.make_brain("cloud")
        with cloud.thinking_long():
            t = time.monotonic()
            text, _ = brain._chat([{"role": "user", "content": "x"}], timeout=0.5)         # it takes longer than that, but it is never silent for so long
        self.assertGreater(time.monotonic() - t, 0.7)
        self.assertEqual((text, gaps, brain.calls[-1]["thought_tokens"], brain.calls[-1]["out_tokens"]), (words, [True], 30, 40))
        said[:] = [piece(error={"message": "Provider returned error"}), b"data: [DONE]\n\n"]
        with cloud.thinking_long(), self.assertRaisesRegex(cloud.CloudError, "Provider returned error"):
            brain._chat([{"role": "user", "content": "x"}], timeout=0.5)

    def test_what_is_no_stream(self):
        self.assertEqual(cloud.whole(b' {"a": "\\ndata: 1"}'), {"a": "\ndata: 1"})
        self.assertEqual(cloud.whole(b'{\n  "data": 1\n}'), {"data": 1})
        for bad in (b"", b"<html>busy</html>", b"data: {broken\n\n"):
            with self.assertRaises(ValueError):
                cloud.whole(bad)

    def test_the_second_one_answers_for_a_slow_one_and_then_goes_first(self):
        gone = []

        def slow(n, body):
            gone.append(a.cut(5))
            return says("one")
        brain, a, b = self.pair(slow, lambda n, body: says("two"))
        said, seconds, took = self.ask(brain)
        self.assertEqual((said, brain.name), ("two", "a"))
        self.assertLess(took, 1.5)
        self.assertGreater(seconds, 0.3)
        self.assertEqual(self.ask(brain)[0], "two")
        self.assertEqual((brain.name, brain.model), ("b", "deepseek-v4.1-flash"))         # twice in a row: it is asked first now
        self.assertEqual([r["name"] for r in brain.routes], ["a"])
        n = len(a.asked)
        said, _, took = self.ask(brain)
        self.assertEqual(said, "two")
        self.assertLess(took, 0.3)
        self.assertEqual(len(a.asked), n)                                                 # and the slow one is left alone
        soon(lambda: len(gone) == 2)
        self.assertEqual(gone, [True, True])                                              # its lines were cut: nobody waited for these
        self.assertEqual((cloud.services_dir() / "last-ok").read_text().strip(), "b")     # the next start begins there as well

    def test_one_that_is_known_to_be_quicker_is_asked_sooner(self):
        brain, a, b = self.pair(lambda n, body: a.cut(5) and None or says("one"), lambda n, body: says("two"))
        brain._go_first = lambda *x: None
        first, then = self.ask(brain)[2], self.ask(brain)[2]
        self.assertGreater(first, 0.3)
        self.assertLess(then, 0.28)

    def test_never_another_model_and_never_one_that_sees_differently(self):
        for models, pictures in ((("m-large", "m-small"), (False, False)), (("m", "m"), (True, False)), (("m", "m"), (False, True))):
            with self.subTest(models=models, pictures=pictures):
                brain, a, b = self.pair(lambda n, body: time.sleep(0.6) or says("one"), lambda n, body: says("two"), models, pictures)
                self.assertEqual(self.ask(brain)[0], "one")
                self.assertEqual(len(b.asked), 0)

    def test_a_second_one_that_fails_does_no_harm(self):
        for bad in (lambda n, body: no(402), lambda n, body: no(401), lambda n, body: None):
            with self.subTest(), mock.patch.object(cloud, "pause", lambda s, real=cloud.pause: real(min(s, 0.02))):
                brain, a, b = self.pair(lambda n, body: time.sleep(0.8) or says("one"), bad)
                self.assertEqual(self.ask(brain)[0], "one")
                n = len(b.asked)
                self.assertEqual(self.ask(brain)[0], "one")
                self.assertEqual((len(b.asked), brain.name), (n, "a"))                    # not asked again for a while

    def test_a_first_one_that_is_full_does_not_hold_up_the_answer(self):
        with mock.patch.object(cloud, "pause", lambda s, real=cloud.pause: real(min(s, 1.5))):
            brain, a, b = self.pair(lambda n, body: no(429), lambda n, body: says("two"))
            said, _, took = self.ask(brain)
            self.assertEqual(said, "two")
            self.assertLess(took, 1.2)

    def test_a_refusal_goes_on_as_before(self):
        brain, a, b = self.pair(lambda n, body: no(402), lambda n, body: says("two"))
        self.assertEqual((self.ask(brain)[0], brain.name), ("two", "b"))
        brain, a, b = self.pair(lambda n, body: no(402), lambda n, body: no(401))
        self.assertRaises(cloud.CloudError, self.ask, brain)

    def test_a_dropped_question_drops_both(self):
        gone = []
        brain, a, b = self.pair(lambda n, body: gone.append(a.cut(5)) or says(), lambda n, body: gone.append(b.cut(5)) or says())
        q, end = wire.Question(), []

        def run():
            with q:
                try:
                    self.ask(brain)
                except BaseException as e:  # noqa: BLE001
                    end.append(type(e).__name__)
        t = threading.Thread(target=run, daemon=True)
        t.start()
        soon(lambda: a.asked and b.asked)
        t0 = time.time()
        q.drop()
        t.join(3)
        self.assertLess(time.time() - t0, 0.5)
        self.assertEqual(end, ["Dropped"])
        soon(lambda: len(gone) == 2)
        self.assertEqual(gone, [True, True])
        self.assertEqual(brain.name, "a")

    def test_it_can_be_switched_off(self):
        for name, value in (("TANDEM_SECOND", "off"), ("TANDEM_ONLY_SERVICE", "1")):
            with self.subTest(name), mock.patch.dict(os.environ, {name: value, "TANDEM_SERVICE": "a"}):
                brain, a, b = self.pair(lambda n, body: time.sleep(0.6) or says("one"), lambda n, body: says("two"))
                self.assertEqual(self.ask(brain)[0], "one")
                self.assertEqual(len(b.asked), 0)

    def test_two_questions_at_once(self):
        brain, a, b = self.pair(lambda n, body: a.cut(5) and None or says("one"), lambda n, body: time.sleep(0.1) or says("two"))
        got = self.together(*[lambda: self.ask(brain)[0]] * 4)
        self.assertEqual(got, ["two"] * 4)
        self.assertEqual((brain.name, len(brain.switches)), ("b", 1))


class DroppedTest(Case):
    """Nobody waits for the answer any more: the screen changed (the question was asked early), the user said something else, or stopped."""

    def agent(self, brain):
        return Agent(FakeBackend(), brain, home=tempfile.mkdtemp(dir=self.dir), options=Options(speed="fast"))

    def test_the_task_goes_on_at_the_second_service(self):
        """22 December 2026: the thread of a dropped question lived on. The first service was down, both questions went on to the next one, one
        after the other, and the second one skipped the service that worked: the task ended with "does not know this address or model"."""
        for code in (402, 503):
            with self.subTest(code=code), mock.patch.object(cloud, "pause", lambda s, real=cloud.pause: real(min(s, 0.05))):
                saw = []

                def first(n, body):
                    if n == 1:
                        saw.append(a.cut(1))
                    return no(code)
                brain, a, b = self.two(first, lambda n, body: says() if json.loads(body)["model"] == "b-model" else no(404, "no such model"))
                agent = self.agent(brain)

                class Changed:                           # settle.Second: looks at the screen while the model thinks
                    def __call__(self):
                        return "another window is in front" if a.asked else ""

                    def last(self, stop):
                        return ""
                self.assertIs(agent._ask_model("OBS", None, 0, again=Changed()), settle.Second)
                self.assertEqual(agent._ask_model("OBS", None, 0)[0]["action"], "wait")
                self.assertEqual((saw, len(brain.switches), len(b.asked)), ([True], 1, 1))
                self.assertEqual(b.heads[0]["authorization"], "Bearer key-b")

    def test_stop_and_new_words_end_the_question(self):
        for what in ("stop", "words"):
            with self.subTest(what=what):
                saw = []
                brain, s = self.one(lambda n, body: saw.append(s.cut()))
                agent = self.agent(brain)

                def user():
                    soon(lambda: s.asked)
                    agent.stop_event.set() if what == "stop" else agent.extra_user_text.append("no, the other one")
                threading.Thread(target=user).start()
                self.assertIsNone(agent._ask_model("OBS", None, 0))
                self.assertTrue(soon(lambda: saw))
                self.assertEqual(saw, [True])

    def test_a_dropped_question_does_nothing_more(self):
        """Dropped while the service thinks, or just when its "no" comes in. Whatever that says: it does not ask again, does not change the
        service, says nothing on the island, and writes nothing down."""
        comes_in = wire.Wire._said
        for name, answer in (("down", no(503)), ("full", no(429)), ("full until", no(429, **{"retry-after": "20"})),
                             ("unknown word", no(400, "unknown field 'thinking'")), ("no balance", no(402)),
                             ("answer", says(completion_tokens_details={"reasoning_tokens": 500}))):
            for late in (False, True)[:1 if name == "answer" else 2]:          # an answer that is complete may be used
                with self.subTest(name, late=late), mock.patch.object(wire.Wire, "_said", lambda w, got: late and q.drop() or comes_in(w, got)):
                    q, told = cloud.Question(), []
                    brain, a, b = self.two(lambda n, body: (None if late else q.drop()) or answer)
                    brain.on_busy = told.append
                    t = time.monotonic()
                    with q, self.assertRaises(wire.Dropped):
                        brain.decide("OBS")
                    self.assertLess(time.monotonic() - t, 1)
                    self.assertEqual((len(a.asked), b.asked, brain.switches, told, self.remembered("a-model")), (1, [], [], [], {}))
                    self.assertFalse((cloud.services_dir() / "last-ok").exists())

    def test_its_waits_end_with_it(self):
        """A service that is full: 2 s until the next try, and half a minute once every service was."""
        for name, answer in (("next try", no(429)), ("every service", no(429, **{"retry-after": "99"}))):
            with self.subTest(name):
                q, told = cloud.Question(), []
                brain, a = self.one(lambda n, body: answer)
                brain.on_busy = lambda text: told.append(text) or threading.Timer(0.05, q.drop).start()
                t = time.monotonic()
                with q, self.assertRaises(wire.Dropped):
                    brain.decide("OBS")
                self.assertLess(time.monotonic() - t, 1.5)
                self.assertEqual((len(a.asked), len(told), brain.switches), (1, 1, []))

    def test_the_model_on_this_computer_is_let_go(self):
        saw = []
        s = self.service(lambda n, body: q.drop() or saw.append(s.cut()))
        with cloud.Question() as q, self.assertRaises(wire.Dropped):
            Brain("m", url=s.base).decide("OBS")
        self.assertTrue(soon(lambda: saw))
        self.assertEqual(saw, [True])
        s.on = lambda n, body: (200, {"message": {"content": WAIT}, "prompt_eval_count": 3, "eval_count": 4})
        brain = Brain("m", url=s.base)
        self.assertEqual((brain.decide("OBS")[0]["action"], brain.calls[0]["prompt_tokens"]), ("wait", 3))

    def test_nothing_follows_a_dropped_question_to_claude(self):
        """Its line belongs to Anthropic's own program and cannot be cut; that program also tries again by itself, twice."""
        for code in (529, 402):
            with self.subTest(code=code):
                s, b = self.service(lambda n, body: q.drop() or no(code)), self.service(lambda n, body: says())
                os.environ["ANTHROPIC_BASE_URL"] = s.url
                providers.add("anthropic", "k", "claude-opus-5-6")
                cloud.save_extra("b", b.base, "m", False, "k")
                brain = cloud.make_brain("cloud")
                self.assertEqual(brain.kind, "anthropic")
                with cloud.Question() as q, mock.patch.object(wire.time, "sleep", lambda s: None), self.assertRaises(wire.Dropped):
                    brain.decide("OBS")
                self.assertEqual((len(s.asked), b.asked, brain.switches), (1, [], []))


class TogetherTest(Case):
    """The step, and "was this said to me?": two questions at the same time over one brain."""

    def test_both_go_on_to_the_same_service(self):
        both = threading.Barrier(2)

        def refuse(n, body):
            both.wait(5)
            return no(402)
        brain, a, b = self.two(refuse)
        got = self.together(*[lambda: brain.decide("OBS")[0]["action"]] * 2)
        self.assertEqual((got, len(brain.switches), len(b.asked)), (["wait", "wait"], 1, 2))
        self.assertEqual({h["authorization"] for h in b.heads}, {"Bearer key-b"})
        self.assertEqual({json.loads(x)["model"] for x in b.asked}, {"b-model"})

    def test_one_that_waits_for_its_next_try_follows_the_other(self):
        """After its wait it sent the name of the first service's model to the second service, which does not know it: 404, end of the task."""
        waits = threading.Event()
        brain, a, b = self.two(lambda n, body: no(503 if b"OBS-1" in body else 402),
                               lambda n, body: says() if json.loads(body)["model"] == "b-model" else no(404, "no such model"))
        with mock.patch.object(cloud, "pause", lambda s: waits.set() or soon(lambda: brain.switches)):
            got = self.together(lambda: brain.decide("OBS-1")[0]["action"], lambda: waits.wait(5) and brain.decide("OBS-2")[0]["action"])
        self.assertEqual((got, len(brain.switches), len(a.asked), len(b.asked)), (["wait", "wait"], 1, 2, 2))

    def test_what_a_service_could_not_do_is_not_put_down_to_the_next_one(self):
        """It answers, but thought although it was told not to; meanwhile the other question had moved on."""
        moved = lambda n, body: brain._next(cloud.failed("refused"), 0) and says(completion_tokens_details={"reasoning_tokens": 500})   # noqa: E731
        brain, a, b = self.two(moved)
        self.assertEqual(brain.decide("OBS")[0]["action"], "wait")
        self.assertEqual(brain.name, "b")
        self.assertEqual((self.remembered("a-model"), self.remembered("b-model")), ({"calm": 1}, {}))
        self.assertFalse((cloud.services_dir() / "last-ok").exists())            # b has not answered anything yet

    def test_meeting_a_model_ends_when_another_one_is_in_use(self):
        brain, a, b = self.two(lambda n, body: brain._next(cloud.failed("refused"), 0) and says("9.9"))
        brain.meet()
        self.assertEqual((self.remembered("a-model"), self.remembered("b-model"), b.asked), ({}, {}, []))

    def test_two_that_fail_on_the_same_word_count_once(self):
        """Two refusals of the first word skipped the second one, which this service knows; so did two answers with hidden thinking."""
        for name, bad in (("refused", no(400, "unknown parameter 'thinking'")), ("ignored", says(completion_tokens_details={"reasoning_tokens": 300}))):
            with self.subTest(name):
                both = threading.Barrier(2)
                brain, s = self.one(lambda n, body: (both.wait(5) or True) and bad if "thinking" in json.loads(body) else says(), name)
                self.assertEqual(self.together(*[lambda: brain.decide("OBS")[0]["action"]] * 2), ["wait", "wait"])
                self.assertEqual(self.remembered(name), {"calm": 1})


class RememberedTest(Case):
    def test_a_server_on_this_computer_is_one_however_it_was_saved(self):
        """"openview key --api-url http://localhost:1234/v1" counted as a service on the internet: early questions, which a model here has to
        finish one after the other (5.2 s for two steps instead of 3.6), and a notice that the screen leaves the computer."""
        cloud.save_service("http://localhost:1234/v1", "m", False)
        cloud.save_key("k")
        main = cloud.make_brain("deepseek")
        cloud.save_extra("mine", "http://localhost:1234/v1", "m", False, "k")
        extra = cloud.DeepSeek("deepseek", first="mine")
        for b in (main, extra):
            self.assertEqual((b.local, b.hasty), (True, False))
            self.assertIn("nothing leaves the PC", b.notice())
        self.assertEqual((main.name, extra.name), ("main", "mine"))

    def test_the_words_of_a_service_go_with_its_address(self):
        """The same for the services with their own settings: the main key at Groq asked for 8,000 tokens, which its free tier refuses."""
        ask = [{"role": "user", "content": "OBS"}]
        for url, key, value, most in (("https://api.groq.com/openai/v1", "reasoning_effort", "none", 900),
                                      ("https://openrouter.ai/api/v1", "reasoning", {"effort": "low", "exclude": True}, 8000),
                                      ("https://generativelanguage.googleapis.com/v1beta/openai", "reasoning_effort", "low", 8000)):
            with self.subTest(url):
                cloud.save_service(url, "m", False)
                body = cloud.DeepSeek(key="k")._request(ask, {})
                self.assertEqual((body.get(key), body["max_tokens"], "thinking" in body), (value, most, False))

    def test_nothing_of_the_service_before_is_left_after_a_switch(self):
        s = self.service(lambda n, body: no(402) if n == 1 else says())
        cloud.save_service(s.base, "main-model", True)
        cloud.save_key("main-key")
        cloud.save_extra("fast", s.base, "fast-model", False, "k", provider="groq")
        b = cloud.DeepSeek("deepseek", first="fast")
        self.assertEqual((b.groq, b.max_out, b.sees), (True, 900, False))
        b.decide("OBS")
        self.assertEqual((b.groq, b.max_out, b.sees, b.local, b.model), (False, 8000, True, True, "main-model"))
        self.assertEqual((s.heads[1]["authorization"], json.loads(s.asked[1])["max_tokens"]), ("Bearer main-key", 8000))

    def test_a_refusal_without_a_name_is_put_down_to_what_was_left_out_last(self):
        """It refused JSON mode without saying so. OpenView left out the word against thinking first, then JSON mode, and remembered both for two
        weeks; four questions later no word was left, and the model thought before every step."""
        def rule(n, body):
            d = json.loads(body)
            return no(400, "bad request") if "response_format" in d else says(completion_tokens_details={"reasoning_tokens": 0 if "thinking" in d else 500})
        brain, s = self.one(rule)
        for _ in range(cloud.UNCLEAR + 1):
            brain.decide("OBS")
        self.assertEqual(self.remembered(), {"less": ["response_format"]})
        last = json.loads(s.asked[-1])
        self.assertEqual((last["thinking"], "response_format" in last), ({"type": "disabled"}, False))
        self.assertEqual(brain.calls[-1]["thought_tokens"], 0)
        s.asked.clear()
        cloud.make_brain("cloud").decide("OBS")               # the next start knows it, too
        self.assertEqual(len(s.asked), 1)

    def test_a_refusal_now_and_then_teaches_nothing(self):
        """A gateway in front of the model says "400" at one question in three, whatever is in it."""
        brain, s = self.one(lambda n, body: no(400, "upstream error, try again") if n % 4 == 1 else says())
        for _ in range(8):
            self.assertEqual(brain.decide("OBS")[0]["action"], "wait")
        self.assertEqual(self.remembered(), {})
        self.assertIn("thinking", json.loads(s.asked[-1]))

    def test_a_setting_may_be_named_in_another_spelling(self):
        cloud.learn("127.0.0.1", "m", {"calm": 1})
        brain, s = self.one(lambda n, body: no(400, "Unexpected value for reasoningEffort") if "reasoning_effort" in json.loads(body) else says())
        brain.decide("OBS")
        self.assertEqual((len(s.asked), self.remembered()), (2, {"calm": 2}))
        self.assertIn("response_format", json.loads(s.asked[1]))

    def test_what_was_refused_is_not_sent_again_after_a_wrong_answer(self):
        def rule(n, body):
            return no(400, "unknown parameter 'thinking'") if "thinking" in json.loads(body) else says("no JSON" if n == 2 else WAIT)
        brain, s = self.one(rule)
        self.assertEqual(brain.decide("OBS")[0]["action"], "wait")
        self.assertEqual(["thinking" in json.loads(x) for x in s.asked], [True, False, False])


class TriesTest(Case):
    def setUp(self):
        super().setUp()
        mock.patch.object(wire.time, "sleep", lambda s: None).start()

    def test_a_service_that_says_how_long_it_is_full(self):
        """It names the seconds: before that it is of no use to ask, and after the last wait there has to be a question."""
        told = []
        brain, a, b = self.two(lambda n, body: no(429, **{"retry-after": "3"}))
        brain.on_busy = told.append
        brain.decide("OBS")
        self.assertEqual((set(told), len(a.asked), len(b.asked)), ({"The model service is busy. Trying again in 3 s."}, len(told) + 1, 1))
        brain, a, b = self.two(lambda n, body: no(429, **{"retry-after": "3600"}))
        brain.decide("OBS")
        self.assertEqual((len(a.asked), len(b.asked)), (1, 1))             # too long: the next service, at once

    def test_a_service_that_wants_ever_less(self):
        """The same refusal again, although it was asked for less: that went on until Python gave up."""
        brain, s = self.one(lambda n, body: no(429, "Request too large for model `m` on output tokens per minute (OTPM): Limit 600, Requested 900."))
        with self.assertRaises(cloud.CloudError):
            brain.decide("OBS")
        self.assertLess(len(s.asked), 20)
        self.assertEqual([json.loads(x)["max_tokens"] for x in s.asked[:3]], [8000, 500, 500])

    def test_no_second_round_for_one_that_refuses_for_good(self):
        """It was full at a question that was dropped in the half minute before the second round. Now it has no balance: nothing to wait for."""
        q, told = cloud.Question(), []
        brain, s = self.one(lambda n, body: no(429, **{"retry-after": "99"}) if n == 1 else no(402))
        brain.on_busy = lambda text: told.append(text) or q.drop()
        with q, self.assertRaises(wire.Dropped):
            brain.decide("OBS")
        with self.assertRaises(cloud.CloudError) as e:
            brain.decide("OBS")
        self.assertIn("balance", str(e.exception))
        self.assertEqual((len(s.asked), len(told)), (2, 1))

    def test_a_step_too_large_for_claude_goes_to_the_next_service(self):
        s, b = self.service(lambda n, body: no(413, "Request exceeds the maximum size")), self.service(lambda n, body: says())
        os.environ["ANTHROPIC_BASE_URL"] = s.url
        providers.add("anthropic", "k", "claude-haiku-5-5")
        cloud.save_extra("b", b.base, "m", False, "k")
        self.assertEqual(cloud.make_brain("cloud").decide("OBS")[0]["action"], "wait")
        self.assertEqual((len(s.asked), len(b.asked)), (1, 1))

    def test_an_answer_that_breaks_off_behind_a_proxy_is_asked_for_again(self):
        """In a network with a proxy, one answer that broke off half-way ended the whole task."""
        cloud.save_service("http://127.0.0.1:9/v1", "m", False)
        whole = json.dumps(says()[1]).encode()
        whole = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s" % (len(whole), whole)
        with Proxy([whole[:200], b"HTTP/1.1 503 Down\r\nContent-Length: 50\r\n\r\nhalf", whole]) as p:
            self.assertTrue(through_a_proxy("http://127.0.0.1:9/v1"))
            self.assertEqual(cloud.DeepSeek(key="k").decide("OBS")[0]["action"], "wait")
            self.assertEqual(len(p.asked), 3)

    def test_a_list_of_models_that_breaks_off(self):
        with Proxy([b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n{\"data\": ["]), self.assertRaises(cloud.CloudError):
            providers.fetch_models(providers.provider("custom"), "k", "http://127.0.0.1:9/v1")


class TryOutTest(Case):
    """Add a model service: the model is asked once before it is saved, and what is wrong is said in words (a friend's Mac said only "Saved")."""
    def tried(self, on, pictures=False, model="big:free", url=None):
        s = self.service(on)
        r = providers.entry("custom", "k-secret", model, pictures, url=url or s.base)
        with mock.patch.object(cloud, "pause", side_effect=AssertionError("it waited")):
            works, said = providers.try_out(r)
        self.assertNotIn("k-secret", said)
        self.assertEqual(cloud.extra_services(), [])             # trying saves nothing
        return works, said, s

    def test_a_model_that_answers(self):
        works, said, s = self.tried(lambda n, body: says('{"ok": true}'), pictures=True)
        self.assertTrue(works, said)
        self.assertIn("big:free answered in", said)
        self.assertEqual(s.heads[0]["authorization"], "Bearer k-secret")
        self.assertIn(b"image/jpeg", s.asked[0])

    def test_any_server_on_this_computer_needs_no_key(self):
        e = providers.entry("custom", None, "my-model", url="http://127.0.0.1:8080/v1", name="llamacpp")
        self.assertEqual(e["key"], "local")
        for url in ("https://api.example.com/v1", "https://localhost.example.com/v1"):
            with self.assertRaises(Exception):
                providers.entry("custom", None, "my-model", url=url)

    def test_a_key_of_another_service_is_named(self):
        """A key from Google AI Studio was pasted for OpenRouter (a user's Mac, 26 December 2026)."""
        s = self.service(lambda n, body: no(401, "Missing Authentication header"))
        r = providers.entry("custom", "AIza" + "x" * 35, "big:free", False, url=s.base)
        works, said = providers.try_out(r)
        self.assertFalse(works)
        self.assertIn("a key for Google Gemini", said)
        self.assertNotIn("xxxx", said)
        for key, url, owner in (("sk-or-1", providers.CATALOG["openrouter"]["url"], ""), ("AQ.x", "https://x.y", "Google Gemini"), ("sk-or-1", "https://x.y", "OpenRouter"), ("other", "https://x.y", "")):
            self.assertEqual(providers.other_owner(key, url), owner)

    def test_a_full_free_model_is_said_at_once(self):
        works, said, s = self.tried(lambda n, body: no(429, "Provider returned error: temporarily rate-limited upstream, limit_source upstream_provider_shared_pool"))
        self.assertEqual((works, len(s.asked)), (False, 1))
        self.assertIn("big:free at 127.0.0.1 is full right now", said)
        self.assertIn("Choose another model", said)

    def test_a_used_up_day_and_a_refused_key(self):
        self.assertIn("today's free questions", self.tried(lambda n, body: no(429, "Rate limit exceeded: free-models-per-day"))[1])
        works, said, _ = self.tried(lambda n, body: no(401, "User not found"))
        self.assertFalse(works)
        self.assertIn("refused the API key", said)
        self.assertIn("127.0.0.1 has no model named big:free", self.tried(lambda n, body: no(400, "big:free is not a valid model ID"))[1])
        self.assertNotIn("{", self.tried(lambda n, body: no(400, "something else"))[1])

    def test_a_model_that_cannot_read_pictures(self):
        works, said, s = self.tried(lambda n, body: no(404, "No endpoints found that support image input") if "image_url" in str(body) else says('{"ok": true}'), pictures=True)
        self.assertEqual((works, len(s.asked)), (False, 2))
        self.assertIn("cannot read pictures", said)

    def test_no_server_and_no_certificates(self):
        works, said, _ = self.tried(None, url="http://127.0.0.1:9/v1")
        self.assertFalse(works)
        self.assertIn("does not work yet", said)
        self.assertIn("certificate", providers.in_plain_words("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate"))

    def test_the_end_of_a_task_says_it_too(self):
        from tandem.session import in_words
        said = in_words(cloud.refusal(429, "temporarily rate-limited upstream", "openrouter.ai", "x:free"), False)
        self.assertIn("x:free at openrouter.ai is full right now", said)
        self.assertNotIn("Something went wrong", said)


class TrustTest(unittest.TestCase):
    """Python from python.org on a Mac has no list of certificate authorities until a script beside it is run."""
    def told(self, cafile, capath=None):
        import ssl
        import tandem
        with mock.patch.dict(os.environ), mock.patch.object(ssl, "get_default_verify_paths", return_value=mock.Mock(cafile=cafile, capath=capath)):
            os.environ.pop("SSL_CERT_FILE", None)
            tandem.trust()
            return os.environ.get("SSL_CERT_FILE")

    def test_the_list_that_comes_along_is_used_only_if_there_is_none(self):
        import certifi
        self.assertEqual(self.told(None), certifi.where())
        self.assertIsNone(self.told("/etc/ssl/cert.pem"))
        with tempfile.TemporaryDirectory(dir=fakes.TMP) as d:
            self.assertEqual(self.told(None, d), certifi.where())         # a folder that is there but empty
            Path(d, "a.pem").write_text("x")
            self.assertIsNone(self.told(None, d))


class WordsTest(Case):
    HALF = b"Caf\xe9.txt".decode("utf-8", "surrogateescape")                    # a file name with a byte that is no UTF-8, as os.listdir gives it

    def test_other_letters_are_not_written_six_times_as_long(self):
        """A screen in Russian, Urdu, Hindi or Chinese: every letter went out as \\u0436."""
        brain, s = self.one(lambda n, body: says())
        brain.decide("Настройки, ترتیبات, सेटिंग्स, 设置, " + self.HALF)
        self.assertIn("Настройки, ترتیبات, सेटिंग्स, 设置, Caf?.txt".encode(), s.asked[0])
        self.assertNotIn(b"\\u", s.asked[0])
        self.assertIn("Настройки, ترتیبات, सेटिंग्स, 设置, Caf?.txt", json.loads(s.asked[0])["messages"][-1]["content"])

    def claude(self, model):
        s = self.service(lambda n, body: says())
        os.environ["ANTHROPIC_BASE_URL"] = s.url
        providers.add("anthropic", "k", model)
        brain = cloud.make_brain("cloud")
        self.assertEqual(brain.decide("Привет " + self.HALF)[0]["action"], "wait")
        return brain, s.heads[0], json.loads(s.asked[0])

    def test_claude_reads_them_too(self):
        """Its own program cannot write half a letter: such a file name in the folder ended the task."""
        brain, _, body = self.claude("claude-sonnet-5-6")
        self.assertIn("Привет Caf?.txt", body["messages"][0]["content"][-1]["text"])
        self.assertTrue(brain.picture[2])                 # and a picture may be WebP, half the size

    def test_which_claude_may_hand_a_step_to_another_one(self):
        """platform.claude.com, "Server-side fallback", read 22 December 2026: these may, and Haiku refuses the setting."""
        may = {m: "fallbacks" in self.claude(m)[2] for m in providers.CATALOG["anthropic"]["suggest"] + ["claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5"]}
        self.assertEqual(may, {"claude-opus-5-6": True, "claude-sonnet-5-6": True, "claude-haiku-5-5": False, "claude-fable-5-2": True,
                               "claude-opus-5-5": True, "claude-sonnet-5": False})


if __name__ == "__main__":
    unittest.main()
