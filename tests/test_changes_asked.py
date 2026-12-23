""""What did you change?", "put budget.txt back", the island's Changes button and the phone's list: answered from the disk, without a model."""
import json
import threading
import time
import types
from pathlib import Path
from unittest import mock

import pytest
from fakes import FakeBackend, FakeBrain, FakeOverlay, NoCalls, home_with_docs

from tandem import app as app_mod
from tandem import whatchanged as W
from tandem.agent import Options
from tandem.session import Session
from tandem.voice import Speech


class World:
    """A session whose model changes two files, moves one and then says it is done."""

    def __init__(self, more=()):
        self.home, self.docs = home_with_docs()
        for name, text in (("budget.txt", "rent 900\nfood 240\n"), ("letter.txt", "Dear Sara\n"), ("scan.pdf", "%PDF 1")):
            (self.docs / name).write_text(text)
        (self.docs / "Old").mkdir()
        time.sleep(0.05)
        self.brain, self.ov, self.said = FakeBrain([self.work, *more]), FakeOverlay(), []
        self.s = Session(FakeBackend(), self.brain, self.home, lambda *a: None, [str(self.docs)], Options(speed="fast", done_check=False), overlay=self.ov, log=lambda t: None)
        self.s.speaker = types.SimpleNamespace(say=lambda *t: self.said.append(" ".join(x for x in t if x)), busy=lambda: False, stop=lambda: None)

    def work(self):
        (self.docs / "budget.txt").write_text("rent 950\nfood 240\n")
        (self.docs / "letter.txt").write_text("Dear Sara,\nsee you on Friday\n")
        (self.docs / "scan.pdf").rename(self.docs / "Old/scan.pdf")
        return {"action": "done", "summary": "All three are done."}

    def task(self, words="Tidy up my documents"):
        self.s.start_task(words)
        self.ends()

    def ends(self, t=8):
        t0 = time.time()
        while (self.s.running() or self.s.result is not None) and time.time() - t0 < t:
            if not self.s.running():
                self.s._finish()
            time.sleep(0.05)
        self.counted()

    def counted(self, t=3):
        t0 = time.time()
        while self.shown() is None and time.time() - t0 < t:
            time.sleep(0.05)

    def shown(self):
        """What the island's button says: the last count that was sent."""
        sent = [d for d in self.ov.sent if "can_undo" in d]
        return sent[-1]["changes"] if sent and (sent[-1]["changes"] or not sent[-1]["can_undo"]) else None

    def hear(self, words):
        self.said.clear()
        now = time.time()
        self.s.handle(Speech("final", words, now, now))
        return " ".join(self.said)


@pytest.fixture
def world():
    return World()


def test_the_question_is_answered_from_the_disk_and_no_model_is_asked(world):
    world.task()
    assert world.shown() == 3
    world.s.brain = NoCalls()
    assert world.hear("OpenView, what did you change?") == "I changed budget.txt and letter.txt and moved scan.pdf to Documents/Old."
    with mock.patch.object(app_mod, "launch") as go:
        assert world.hear("OpenView, show me the changes.").startswith("I changed budget.txt")
        go.assert_called_once_with("changes", world.s.last_rewind.session)


def test_nothing_changed_is_said_plainly(world):
    world.s.brain = NoCalls()
    assert world.hear("OpenView, what did you change?") == "I have not changed anything yet."
    world.s.brain = FakeBrain([{"action": "done", "summary": "It is four."}])
    world.task("What is two plus two?")
    world.s.brain = NoCalls()
    assert world.hear("OpenView, which files did you change?") == "The last task changed no files." and world.shown() == 0


def test_one_file_goes_back_by_its_name_and_the_others_stay(world):
    world.task()
    world.s.brain = NoCalls()
    assert world.hear("OpenView, put the budget back.") == "budget.txt is as it was before the task."
    assert (world.docs / "budget.txt").read_text() == "rent 900\nfood 240\n"
    assert (world.docs / "letter.txt").read_text() == "Dear Sara,\nsee you on Friday\n" and (world.docs / "Old/scan.pdf").exists()
    time.sleep(0.2)
    assert world.shown() == 2
    assert world.hear("OpenView, undo the scan.") == "scan.pdf is back in Documents." and (world.docs / "scan.pdf").exists()
    assert world.hear("OpenView, undo that.").startswith("Undone. 1 file")
    assert (world.docs / "letter.txt").read_text() == "Dear Sara\n"


def test_words_that_name_no_changed_file_are_a_task_for_the_model(world):
    world.task()
    world.brain.script = [{"action": "done", "summary": "The chair is back in the cart."}]
    seen = len(world.brain.seen)
    world.hear("OpenView, put the chair back in the cart.")
    world.ends()
    assert len(world.brain.seen) == seen + 1 and (world.docs / "budget.txt").read_text().startswith("rent 950")


def test_a_file_the_user_changed_since_is_left_alone(world):
    world.task()
    time.sleep(0.05)
    (world.docs / "budget.txt").write_text("rent 950\nfood 240\nmine 5\n")
    world.s.brain = NoCalls()
    assert "changed after the task" in world.hear("OpenView, put budget.txt back.")
    assert (world.docs / "budget.txt").read_text().endswith("mine 5\n")


def test_a_change_of_the_user_in_another_file_does_not_make_this_one_stay(world):
    """The first version told "I left letter.txt as it is" although it had just been put back: budget.txt was the one that stayed."""
    world.task()
    time.sleep(0.05)
    (world.docs / "budget.txt").write_text("mine\n")
    world.s.brain = NoCalls()
    assert world.hear("OpenView, put the letter back.") == "letter.txt is as it was before the task."
    assert (world.docs / "letter.txt").read_text() == "Dear Sara\n" and (world.docs / "budget.txt").read_text() == "mine\n"


def test_several_go_back_together_and_each_that_stayed_says_why(world):
    world.task()
    time.sleep(0.05)
    (world.docs / "budget.txt").write_text("mine\n")
    rw = world.s.last_rewind
    every = W.gather(rw)
    done = W.put_back(rw, every, every)
    assert {c.name: bool(W.stayed(c, done)) for c in every} == {"budget.txt": True, "letter.txt": False, "scan.pdf": False}
    assert (world.docs / "scan.pdf").exists() and (world.docs / "letter.txt").read_text() == "Dear Sara\n"


def test_two_files_that_fit_open_the_list_instead_of_guessing(world):
    (world.docs / "Old/letter.txt").write_text("old\n")
    time.sleep(0.05)
    world.brain.script = [lambda: ((world.docs / "Old/letter.txt").write_text("new\n"), world.work())[1]]
    world.task()
    with mock.patch.object(app_mod, "launch") as go:
        assert world.hear("OpenView, put letter.txt back.").startswith("2 changes fit that")
        go.assert_called_once()
    assert (world.docs / "Old/letter.txt").read_text() == "new\n"


def test_the_question_during_a_task_is_answered_and_the_task_goes_on(world):
    gate, first = threading.Event(), threading.Event()

    def second():
        first.set()
        gate.wait(5)
        return {"action": "done", "summary": "done"}
    world.brain.script = [lambda: (world.work(), {"action": "wait", "seconds": 0.05})[1], second]
    world.s.start_task("Tidy up my documents")
    assert first.wait(5)
    world.s.agent.pause_event.set()                 # as when somebody begins to speak
    assert world.hear("OpenView, what did you change?").startswith("I changed budget.txt and letter.txt")
    assert world.s.running() and not world.s.agent.pause_event.is_set() and not world.s.queue
    gate.set()
    world.ends()
    assert world.shown() == 3


def test_the_buttons_and_the_phone(world):
    from tandem import phone
    world.task()
    with mock.patch.object(app_mod, "launch") as go:
        world.ov.on_changes()
        ev = world.s.events.get(timeout=1)
        world.s.handle(ev)
        go.assert_called_once_with("changes", world.s.last_rewind.session)
    p = types.SimpleNamespace(session=world.s, show_screen=True, hub=phone.Hub())
    got = phone.Phone.changes(p)
    assert json.loads(json.dumps(got)) == got and got["said"].startswith("I changed budget.txt")
    [b] = [i for i in got["items"] if i["name"] == "budget.txt"]
    assert ["".join(t for t, m in x["parts"] if m != "-") for x in b["lines"]][0] == "rent 950" and ["900", "-"] in b["lines"][0]["parts"]
    p.show_screen = False                            # a phone that may not see the screen sees no lines either
    assert all(not i["lines"] and not i["note"] for i in phone.Phone.changes(p)["items"])

    def session_loop():
        world.s.handle(world.s.events.get(timeout=5))
    t = threading.Thread(target=session_loop)
    t.start()
    assert phone.Phone.put_back(p, b["path"]) == {"ok": True, "done": True, "said": "budget.txt is as it was before the task."}
    t.join(5)
    assert (world.docs / "budget.txt").read_text().startswith("rent 900") and p.hub.s["log"][-1]["text"].startswith("budget.txt is as")
    p.hub.feed({"can_undo": True, "changes": 2})
    assert (p.hub.s["can_undo"], p.hub.s["changes"]) == (True, 2)
    p.hub.feed({"busy": True, "can_undo": False})
    assert (p.hub.s["can_undo"], p.hub.s["changes"]) == (False, 0)


def test_a_path_that_is_not_in_the_list_changes_nothing(world):
    world.task()
    assert world.s.put_back_one(str(Path(world.home) / "elsewhere.txt")) == (False, "That is not among the changes of the last task.")
    assert (world.docs / "budget.txt").read_text().startswith("rent 950")


@pytest.mark.parametrize("words,kind", [
    ("What did you change?", "say"), ("what have you changed", "say"), ("what's changed?", "say"), ("which files did you edit?", "say"), ("so, what did you just change", "say"),
    ("what changes did you make?", "say"), ("what did you change in my files?", "say"), ("show me what you changed", "show"), ("show the changes", "show"),
    ("let me see your changes", "show"), ("show changes", ""), ("what changed on this page?", ""), ("what changed in the report since yesterday?", ""),
    ("what should I change?", ""), ("open the changes folder", ""), ("show me the change in price", ""), ("what did the government change?", "")])
def test_how_people_ask(words, kind):
    assert W.asked(words) == kind
