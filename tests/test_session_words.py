"""What somebody says besides the task itself: while it runs, while it asks, right after its answer, and what stays possible then."""
import sys
import threading
import time
import types
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fakes import FakeBackend, FakeBrain, FakeOverlay, el, home_with_docs  # noqa: E402

from tandem import app as app_mod  # noqa: E402
from tandem import apps, everyday  # noqa: E402
from tandem.agent import Options  # noqa: E402
from tandem.session import THANKS, Session  # noqa: E402
from tandem.voice import Speech  # noqa: E402


class World:
    def __init__(self, script=None, launcher=None, **kw):
        self.home, self.docs = home_with_docs()
        (self.docs / "letter.txt").write_text("old words\n")
        self.gate = threading.Event()                    # the task works until this is set
        self.brain = FakeBrain(script if script is not None else [self.step] * 400)
        self.brain.asked_whom = []
        self.brain.addressed = lambda goal, heard: self.brain.asked_whom.append(heard) or True
        self.ov, self.said, self.did = FakeOverlay(), [], []
        self.s = Session(FakeBackend([el(1, "button", "Next")]), self.brain, self.home, launcher or (lambda *a: None), [str(self.docs)],
                         Options(speed="fast", done_check=False), overlay=self.ov, log=lambda t: None, **kw)
        self.s.speaker = types.SimpleNamespace(say=lambda *t: self.said.append(" ".join(x for x in t if x)), busy=lambda: False, stop=lambda: None, shutup=lambda: None)
        self.everyday = mock.patch.object(everyday, "do", lambda q, b, home: self.did.append(q["op"]) or "It is ten past four.")
        self.everyday.start()

    def step(self):
        time.sleep(0.02)
        return {"action": "done", "summary": "All pages are read."} if self.gate.is_set() else {"action": "click", "id": 1}

    def rewrite(self):
        """What a step would do. A real one waits for the restore point, this one changes the file while the model "thinks"."""
        t0 = time.time()
        while not self.s.agent.rewind.snaps and time.time() - t0 < 5:
            time.sleep(0.005)
        (self.docs / "letter.txt").write_text("new words\n")

    def hear(self, words, kind="final", **kw):
        now = time.time()
        self.s.handle(Speech(kind, words, now, now, **kw))

    def begin(self, words="OpenView, go through all the pages"):
        self.hear(words)
        t0 = time.time()
        while not self.brain.seen and time.time() - t0 < 3:
            time.sleep(0.01)
        assert self.s.running()
        return self.s.agent

    def ends(self, t=8):
        t0 = time.time()
        while (self.s.running() or self.s.result is not None) and time.time() - t0 < t:
            if not self.s.running():
                self.s._finish()
            time.sleep(0.01)

    def shown(self):
        return [d["text"] for d in self.ov.sent if d.get("text")]

    def close(self):
        self.everyday.stop()
        if self.s.running():
            self.s.stop_task("test")
            self.s.worker.join(5)


@pytest.fixture
def world():
    w = World()
    yield w
    w.close()


# ---------------- while a question is open ----------------
def test_everyday_words_are_no_answer(world):
    """22 December 2026: "what time is it?" while it asked "Buy the ticket?" was a no."""
    world.begin()
    world.s._awaiting = True
    for words, op in (("volume down", "volume"), ("what time is it?", "time"), ("mute", "mute"), ("stop the music", "pause")):
        world.s._voice_answer = None
        world.hear("OpenView, " + words)
        assert world.s._voice_answer is None and world.did.pop() == op and not world.s.agent.extra_user_text, words
        assert world.ov.sent[-1]["state"] == "waiting"
    world.hear("OpenView, what did you change?")
    assert world.s._voice_answer is None and not world.s.agent.extra_user_text and "changed" in world.said[-1]
    world.hear("OpenView, no")
    assert world.s._voice_answer is False


def test_a_stop_with_the_next_wish_in_one_sentence(world):
    """Only the stop was heard, and what followed was lost."""
    for words, goal in (("stop. Open the letter in my documents.", "Open the letter in my documents."), ("stop that and write a letter to Anna", "write a letter to Anna"),
                        ("cancel that, delete old2.txt instead", "delete old2.txt instead")):
        world.brain.seen.clear()
        first = world.begin()
        world.hear("OpenView, stop", "partial")          # its first words end the task already
        world.hear("OpenView, " + words)
        assert first.stop_event.is_set()
        world.gate.set()
        t0 = time.time()
        while world.s.agent is first and time.time() - t0 < 5:
            if not world.s.running() and world.s.result is not None:
                world.s._finish()
            time.sleep(0.01)
        world.ends()
        assert world.s.history[-1]["goal"] == goal and world.s.history[-2]["status"] == "stopped"
        world.gate.clear()
    before = len(world.s.history)
    world.gate.set()
    world.hear("OpenView, stop. Open the letter in my documents.")           # nothing runs
    world.ends()
    assert world.s.history[-1]["goal"] == "Open the letter in my documents." and len(world.s.history) == before + 1


@pytest.mark.parametrize("words", ["stop the music and open the mail", "cancel the booking", "stop using the blue one", "stop. And now the weather", "stop it please"])
def test_no_second_wish(world, words):
    assert world.s._stop_then(words) == ""


# ---------------- while a task runs ----------------
def test_the_changes_so_far_can_be_shown_while_it_runs(world):
    """It became a task of its own for the model, after the running one."""
    def work():
        world.rewrite()
        world.brain.script = [world.step] * 400
        return {"action": "click", "id": 1}
    world.brain.script = [work]
    world.begin()
    t0 = time.time()
    while "new" not in (world.docs / "letter.txt").read_text() and time.time() - t0 < 3:
        time.sleep(0.01)
    with mock.patch.object(app_mod, "launch") as go:
        world.hear("OpenView, show me the changes")
        go.assert_called_once_with("changes", world.s.agent.rewind.session)
    assert world.s.queue == [] and world.said[-1] == "I changed letter.txt." and not world.s.agent.pause_event.is_set()


def test_a_correction_of_the_running_task_leaves_the_waiting_one_alone(world):
    """The words of the running task were read from a place that does not exist, so every word they share counted for the waiting one."""
    world.begin("OpenView, write a letter to Anna about the garden")
    world.s.queue.append("open the mail and send the letter to Anna")
    world.hear("OpenView, no, the letter is for Anna Berg")
    assert world.s.queue == ["open the mail and send the letter to Anna"] and world.s.agent.extra_user_text == ["no, the letter is for Anna Berg"]
    world.hear("OpenView, actually use my work mail for that")
    assert "Change: actually use my work mail" in world.s.queue[0]


def test_thanks_are_no_task(world):
    for t in ("thanks", "Thank you very much!", "perfect, thank you", "great job", "that's great", "Okay, thanks for your help."):
        assert THANKS.match(t), t
    for t in ("thank Anna for the flowers", "great, now open the mail", "ok", "okay and", "thanks but no", "good morning", "that's right"):
        assert not THANKS.match(t), t
    world.begin()
    world.hear("OpenView, thank you")
    assert not world.s.agent.extra_user_text and world.said[-1] == "You're welcome." and not world.s.agent.pause_event.is_set()
    world.gate.set()
    world.ends()
    world.hear("OpenView, thanks!")
    assert not world.s.running() and world.said[-1] == "You're welcome."


# ---------------- right after the answer, while the second look still runs ----------------
class Looking(World):
    """The task has changed letter.txt and says so; the second look at the result takes until `look` is set."""

    def __init__(self):
        self.look = threading.Event()
        super().__init__([self.work])
        self.s.o.done_check = True
        self.brain.review = lambda *a, **k: self.look.wait(6) and {"ok": True} or {"ok": True}

    def work(self):
        self.rewrite()
        return {"action": "done", "summary": "I rewrote letter.txt."}

    def answered(self):
        self.hear("OpenView, rewrite the letter in my documents")
        self.s.agent.on_claim("I rewrote letter.txt.")     # what the agent calls when the look begins
        assert self.s._claimed


def test_words_after_the_answer_are_done_after_it():
    """22 December 2026: "undo that" became a change of the finished task, and the voice said "something is not right yet"."""
    for words, done in (("undo that", lambda w: (w.docs / "letter.txt").read_text() == "old words\n" and "put back" in w.said[-1]),
                        ("put letter.txt back", lambda w: (w.docs / "letter.txt").read_text() == "old words\n"),
                        ("what did you change?", lambda w: w.said[-1] == "I changed letter.txt."),
                        ("open the budget", lambda w: w.s.history[-1]["goal"] == "open the budget")):
        w = Looking()
        try:
            w.answered()
            agent = w.s.agent
            w.hear("OpenView, " + words)
            assert w.s._then == [words] and not agent.extra_user_text, words
            w.look.set()
            w.ends()
            assert done(w), (words, w.said, w.s.history)
            assert not [t for t in w.said if "not right" in t]
        finally:
            w.close()


def test_a_doubt_is_told_while_it_is_thought_through():
    """That takes a minute or two. The user has the answer already and must not think that nothing happens any more, or that nothing will change any more."""
    w = Looking()
    try:
        w.answered()
        w.s.agent.on_doubt("Row 9 of the list is missing.")
        assert "not sure about one thing" in w.said[-1]
        assert (w.ov.sent[-1]["state"], w.shown()[-1]) == ("checking", "I rewrote letter.txt. One thing I am not sure about, I am thinking it through: Row 9 of the list is missing.")
        assert w.s._claimed == "I rewrote letter.txt."        # the answer stays the answer
        w.hear("OpenView, open the budget")                    # and nobody has to wait for the end of it
        assert w.s._then == ["open the budget"] and w.s.agent.enough.is_set()
        n = len(w.said)
        w.s._claim("")
        w.s.agent.on_doubt("too late")                         # the user has said more: that look is over
        assert len(w.said) == n
    finally:
        w.close()


def test_a_correction_of_the_answer_goes_to_the_task():
    w = Looking()
    try:
        w.answered()
        w.hear("OpenView, no, make it shorter")
        assert w.s._then == [] and w.s.agent.extra_user_text == ["no, make it shorter"]
        w.s._claim("")                                    # the agent takes its answer back because of those words
        assert w.s._claimed == "" and not [t for t in w.said if "not right" in t]
        w.s._claimed = "I rewrote it."
        w.s._claim(None)                                  # ... or because it found something itself
        assert "not right" in w.said[-1]
    finally:
        w.close()


# ---------------- afterwards ----------------
def test_the_undo_button_stays_after_a_small_command(world):
    def work():
        world.rewrite()
        return {"action": "done", "summary": "Done."}
    world.brain.script = [work]
    world.hear("OpenView, rewrite the letter")
    world.ends()
    world.hear("OpenView, what time is it?")
    world.ends()
    t0 = time.time()
    while not [d for d in world.ov.sent if d.get("changes")] and time.time() - t0 < 3:
        time.sleep(0.01)
    time.sleep(0.2)
    last = [d for d in world.ov.sent if "can_undo" in d][-1]
    assert last["can_undo"] and last["changes"] == 1
    world.hear("OpenView, undo that")
    assert (world.docs / "letter.txt").read_text() == "old words\n"


def test_what_a_short_wish_refers_to_after_a_small_command(world):
    world.brain.script = [{"action": "done", "summary": "The letter to Anna is written."}]
    world.hear("OpenView, write a letter to Anna")
    world.ends()
    world.hear("OpenView, what time is it?")
    world.ends()
    told = world.s._before("make it shorter")
    assert "write a letter to Anna" in told and told.index("letter") < told.index("what time")
    world.s.history[0]["at"] -= 700                       # that was too long ago
    assert "letter" not in world.s._before("make it shorter")


def test_a_small_command_does_not_answer_the_question_of_the_task_before():
    w = World([{"action": "ask", "question": "Which folder should I use?"}, {"action": "done", "summary": "ok"}])
    try:
        w.hear("OpenView, sort my invoices")
        w.ends()
        for words in ("mute", "volume up", "what time is it?"):
            assert w.s.follow_up
            w.hear("OpenView, " + words)
            w.ends()
            assert len(w.brain.seen) == 1, words
        assert not w.s._answers_follow_up(True, "open the calculator")
        w.hear("OpenView, the one in my documents")
        w.ends()
        assert "My answer: the one in my documents" in w.s.history[-1]["goal"]
    finally:
        w.close()


def test_the_agent_is_told_that_a_task_goes_back_to_the_one_before(world):
    world.gate.set()
    world.hear("OpenView, open the letter in my documents")
    assert world.s.agent.goes_back is False
    world.ends()
    world.s.follow_up = ("book it", "For how many people?", time.time() + 600, False)
    world.hear("OpenView, four of us")
    assert world.s.agent.goes_back is True


# ---------------- a program that is started while its name is still being said ----------------
def test_what_was_started_early():
    app = apps.App("Discord", ["discord"], {"discord"}, {"Network"})
    with mock.patch.object(apps, "_found", (time.time() + 1e6, [app])):
        for title, words, starts in (("letter.txt", "open Discord", True), ("Chat - Mozilla Firefox", "open Discord", False), ("Chat - Mozilla Firefox", "open the text editor", True)):
            calls = []

            class Go:
                my_browser = False

                def __call__(self, app, *a): calls.append(app)
            w = World([{"action": "done", "summary": "ok"}] * 3, launcher=Go())
            try:
                w.s.b.active_window = lambda t=title: {"id": "w1", "title": t, "pid": 1}
                w.hear("", "start")
                w.hear("OpenView, " + words, "partial", quiet=True)
                time.sleep(0.05)
                assert bool(calls) is starts, (title, words)
                w.hear("no, wait, not that")              # no task came of it
                assert w.s._early is None
            finally:
                w.close()


def test_what_was_started_early_is_forgotten_when_something_is_typed():
    w = World([{"action": "done", "summary": "ok"}] * 3)
    try:
        w.s._early = {"app": "text editor", "at": time.time(), "ready": threading.Event()}
        w.s.handle(Speech("island", "count my files", time.time(), time.time()))
        assert w.s.agent.early is None
    finally:
        w.close()
