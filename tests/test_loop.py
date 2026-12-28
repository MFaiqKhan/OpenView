"""The step loop (tandem/agent.py): what the model gets to see, when work counts as finished, what the user is asked and what they are told."""
from __future__ import annotations

import base64
import contextlib
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.fakes import TMP, FakeBackend, FakeBrain, el  # noqa: E402  (first: it points the data folder somewhere else)
from tandem import agent as agent_mod  # noqa: E402
from tandem.agent import Agent, Options  # noqa: E402
from tandem.rewind import Rewind  # noqa: E402

RED, BLUE = (220, 0, 0), (0, 0, 220)          # the user's own window, which the model must not see; the program it works in


def win(id, title, app, colour, box=(0, 0, 640, 400), **kw):
    return {"id": id, "title": title, "app": app, "pid": len(title), "box": box, "colour": colour, "min": False, **kw}


MAIL, PAINT = win("m", "My private mail", "mail", RED), win("p", "Paint", "paint", BLUE)
LETTER = [el(1, "label", "Dear Anna, the code is 4711", app="mail", win="My private mail")]
TOOLS = [el(1, "button", "Pencil", app="paint", win="Paint"), el(2, "button", "Save", app="paint", win="Paint", box=(200, 10, 90, 30))]


class Desk(FakeBackend):
    """A desktop drawn from its list of windows, the lowest first. The picture follows the list `late` seconds later, as on a real one."""
    frame_size = (640, 400)

    def __init__(self, *wins, late=0.0):
        super().__init__()
        self.now, self.before, self.since, self.late, self.menus, self.reads, self.on_read = wins, wins, 0.0, late, [], 0, None

    def show(self, *wins):
        self.before, self.now, self.since = self.now, wins, time.monotonic()

    def frame(self):
        a = np.zeros((400, 640, 3), np.uint8)
        wins = self.now if time.monotonic() - self.since >= self.late else self.before
        for w in [w for w in wins if not w["min"]]:
            for x, y, ww, h in [w["box"], *(self.menus if w is wins[-1] else [])]:
                a[y:y + h, x:x + ww] = w["colour"]
        return a, time.time()

    def windows(self):
        front = next(w for w in reversed(self.now) if not w["min"])
        return [{**w, "active": w is front} for w in self.now]

    def active_window(self): return next(w for w in self.windows() if w["active"])
    def focus_boxes(self): return [self.active_window()["box"], *self.menus]

    def snapshot(self, max_elems=400):
        self.reads += 1
        self.els = {"mail": LETTER, "paint": TOOLS}[self.active_window()["app"]]
        if self.on_read:
            self.on_read()               # what happens while the list is being read: its texts are still those from before
        return super().snapshot(max_elems)


class Eyes(FakeBrain):
    """A model that sees. It keeps the pictures it got."""
    sees = True

    def __init__(self, script=(), **kw):
        super().__init__(script, **kw)
        self.pics = []

    def decide(self, obs, img=None):
        self.pics.append(img and np.asarray(Image.open(io.BytesIO(base64.b64decode(img))).convert("RGB")).astype(int))
        return super().decide(obs, img)


def share(pic, colour) -> float:
    """How much of the picture has this colour."""
    return round(float((np.abs(pic - np.array(colour)).max(axis=2) < 60).mean()), 2)


def sees(b, read=None, **kw):
    """One question about this desktop. -> (what the model read, the picture it got)"""
    brain = Eyes([{"action": "done", "summary": "x"}])
    a = Agent(b, brain, home=TMP, options=Options(max_steps=1, hard_steps=1, done_check=False, blackout_titles=["private"], **kw))
    with mock.patch.multiple(a.eyes, can_read=lambda: read is not None, elements=read):          # all agents share these eyes
        a.run("draw a circle in paint")
    return brain.seen[0], brain.pics[0]


class HiddenWindowTest(unittest.TestCase):
    """22 December 2026: the words of a window were read from its picture, which took two seconds. Meanwhile another window opened, and by its place
    the picture from before was cut: 97% of what the model got was the user's own hidden window behind the first one."""

    def test_a_window_that_opens_while_the_words_are_read_from_the_picture(self):
        small = win("p0", "Paint is starting", "paint", (120, 120, 120), (200, 150, 100, 60))
        for hidden in (MAIL, win("n", "Notes of the user", "notes", RED)):         # hidden, or only another window that is none of the model's business
            b = Desk(hidden, small)
            b.snapshot = lambda max_elems=400: []                 # it tells nothing about its inside

            def read(*_):
                b.show(hidden, PAINT)
                return [el(0, "seen text", "Paint", app="paint", win="Paint is starting", box=(210, 160, 40, 12), states=("seen",))]
            _, pic = sees(b, read)
            self.assertEqual(share(pic, RED), 0, hidden["title"])
            self.assertGreater(share(pic, BLUE), 0.9)

    def test_the_user_puts_their_window_away_while_the_list_is_read(self):
        """Neither its text (read a moment ago) nor its picture (which still shows it for a moment) may go out."""
        for after in ((PAINT,), ({**MAIL, "min": True}, PAINT), (MAIL, PAINT)):              # closed, minimised, lowered
            b = Desk(PAINT, MAIL, late=0.15)
            b.on_read = lambda: b.reads == 3 and b.show(*after)              # in the last of the readings of a new window
            text, pic = sees(b)
            self.assertNotIn("4711", text)
            self.assertIn("Pencil", text)
            self.assertEqual(share(pic, RED), 0)
            self.assertGreater(share(pic, BLUE), 0.9)

    def test_a_hidden_window_that_never_rests(self):
        """The picture is always a little older than the list: nothing is shown from where it was or is."""
        b, x = Desk(PAINT, MAIL), [0]
        clock = mock.Mock(wraps=time, sleep=lambda s: None)                  # nobody has to wait here

        def windows():
            x[0] += 40
            return [{**PAINT, "active": True}, {**MAIL, "active": False, "box": (x[0], 100, 60, 60)}]
        b.windows, b.focus_boxes = windows, lambda: [PAINT["box"]]

        def frame():
            pic = np.full((400, 640, 3), BLUE, np.uint8)
            pic[100:160, x[0]:x[0] + 60] = RED                               # where it was when the list was asked for last
            return pic, time.time()
        b.frame = frame
        a = Agent(b, Eyes(), home=TMP, options=Options(blackout_titles=["private"]))
        with mock.patch.object(agent_mod, "time", clock):
            pic = a._model_frame().astype(int)
        self.assertEqual(share(pic, RED), 0)
        self.assertGreater(share(pic, BLUE), 0.9)

    def test_a_minimised_one_covers_nothing(self):
        text, pic = sees(Desk(PAINT, {**MAIL, "min": True}))
        self.assertIn("Pencil", text)
        self.assertGreater(share(pic, BLUE), 0.9)

    def test_its_menus_are_hidden_like_the_window(self):
        b = Desk(PAINT, {**MAIL, "box": (100, 100, 200, 100)})
        b.menus = [(250, 150, 200, 200)]                                     # reaches out of the window
        text, pic = sees(b)
        self.assertEqual(share(pic, RED), 0)
        self.assertNotIn("4711", text)

    def test_its_file_dialog_is_not_told(self):
        dialog = {"title": "Attach a file", "folder": "Divorce papers"}
        with mock.patch.object(agent_mod.a11y, "file_dialog", lambda pids=None, fresh=False: dialog):
            self.assertNotIn("Divorce", sees(Desk(PAINT, MAIL))[0])
            self.assertIn("Divorce", sees(Desk(MAIL, PAINT))[0])             # the program's own dialog is

    def test_one_that_stays_where_it_is_costs_nothing(self):
        b = Desk(MAIL, PAINT)
        a = Agent(b, Eyes(), home=TMP, options=Options(blackout_titles=["private"]))
        a._fresh("draw")
        a.observe([], "draw", [], True)
        n, t = b.reads, time.perf_counter()
        a.observe([], "draw", [], True)
        self.assertEqual(b.reads - n, 1)
        self.assertLess(time.perf_counter() - t, 0.15)


class Strong(FakeBrain):
    """A cloud model: several steps in one reply, and a second look at the result."""
    series, check_steers, saw_right = True, False, True

    def __init__(self, script=(), against=(), **kw):
        super().__init__(script, **kw)
        self.against, self.looks, self.judged = list(against), 0, []

    def review(self, obs, summary, img=None):
        self.looks += 1
        said = self.against.pop(0) if self.against else ""
        return (said() if callable(said) else said) or "", 0.0

    def judge(self, words, action):
        self.judged.append(action)
        return super().judge(words, action)


LIST = "milk\nbread\neggs\ntea\n"
DONE = {"action": "done", "summary": "The list is written."}


def write(name="new.txt", text="milk", **kw):
    return {"action": "write_file", "path": f"~/Documents/{name}", "text": text, **kw}


def work(goal, brain, b=None, answer=True, files=(("list.txt", LIST),), **kw):
    """One task in a new home. -> the agent, with .result, .asked (the questions the user got), .claims (what on_claim said) and .docs"""
    home = tempfile.mkdtemp(dir=TMP)
    docs = Path(home, "Documents")
    docs.mkdir()
    for name, text in files:
        (docs / name).write_text(text)
    asked, claims = [], []

    def ask(dec, act):
        asked.append(dec.reason)
        return answer() if callable(answer) else answer
    a = Agent(b or FakeBackend([el(1, "button", "Ok")]), brain, home=home, options=Options(speed="fast", **kw), on_confirm=ask,
              rewind=Rewind("s" + Path(home).name, [home], store=Path(tempfile.mkdtemp(dir=TMP))))
    a.on_claim, a.asked, a.claims, a.docs, brain.agent = claims.append, asked, claims, docs, a
    a.result = a.run(goal)
    return a


class Editor:
    """list.txt is open in the text editor: a change is typed there, and it is on the disk only after Ctrl+S."""

    def __init__(self, f):
        self.f, self.text, self.sel, self.w = f, f.read_text(), (0, 0), {"id": "e1", "title": f"~/Documents/{f.name} - Mousepad", "app": "org.xfce.mousepad", "pid": 7,
                                                                        "box": (0, 0, 640, 400), "active": True}

    def put(self, t):
        s, e = self.sel
        self.text, self.sel, self.w["title"] = self.text[:s] + t + self.text[e:], (s + len(t),) * 2, "*" + self.w["title"].lstrip("*")
        return len(t)

    def key(self, k):
        if k.lower() == "ctrl+s":
            self.f.write_text(self.text)
            self.w["title"] = self.w["title"].lstrip("*")

    @contextlib.contextmanager
    def on(self, a, b):
        b.windows, b.active_window, b.key = lambda: [self.w], lambda: self.w, self.key
        a._type, a._editor_area = self.put, lambda: (mock.Mock(acc=self), self.text)
        with mock.patch.object(agent_mod.a11y, "select_range", lambda acc, s, e: (setattr(self, "sel", (s, e)), True)[1], create=True), \
                mock.patch.object(agent_mod.a11y, "full_text", lambda acc: self.text, create=True):
            yield


class SentAlongTest(unittest.TestCase):
    """"done" in the same reply as the step before it: it was written before anybody knew how that step went."""

    def test_the_text_stands_in_the_editor_and_is_not_saved(self):
        for goal in ("Change milk to tea on my shopping list", "Change milk to tea in list.txt"):
            home = tempfile.mkdtemp(dir=TMP)
            f = Path(home, "Documents/list.txt")
            f.parent.mkdir()
            f.write_text(LIST)
            brain = Strong([{"action": "edit_text", "path": "~/Documents/list.txt", "old": "milk", "new": "tea", "more": [{"action": "done", "summary": "I changed it."}]},
                            {"action": "key", "keys": "ctrl+s"}, {"action": "done", "summary": "Saved."}])
            b, claims = FakeBackend(), []
            a = Agent(b, brain, home=home, options=Options(speed="fast"), on_confirm=lambda d, x: True)
            a.on_claim = claims.append
            with Editor(f).on(a, b):
                r = a.run(goal)
            self.assertTrue(f.read_text().startswith("tea"), (goal, f.read_text(), r["summary"]))
            self.assertEqual((r["summary"], claims), ("Saved.", ["Saved."]))           # and nobody heard before that it was finished

    def test_the_link_belongs_to_nobody_in_the_notes(self):
        right, wrong = "https://x.com/wai_zns/status/123", "https://x.com/wai_zns/status/999"
        brain = Strong([{"action": "remember", "note": "Wai's thread about agents", "link": right},
                        write("posts.txt", f"Wai: agents {wrong}\n", more=[{"action": "done", "summary": "Saved with its link."}]),
                        {"action": "edit_text", "path": "~/Documents/posts.txt", "old": wrong, "new": right}, {"action": "done", "summary": "Fixed."}])
        with mock.patch.dict(os.environ, {"TANDEM_MEMORY_VAULT": tempfile.mkdtemp(dir=TMP)}):
            a = work("Collect the posts about agents on X and write them with their links to posts.txt", brain, FakeBackend([el(1, "link", "Wai", value=right)]))
        self.assertIn(right, (a.docs / "posts.txt").read_text())
        self.assertEqual(a.result["summary"], "Fixed.")

    def test_the_step_changed_nothing(self):
        brain = Strong([{"action": "move_files", "files": ["~/Documents/a.txt"], "to": "~/Documents", "more": [{"action": "done", "summary": "Moved."}]}, {"action": "done", "summary": "It was there already."}])
        a = work("I want to find a.txt in my Documents, please see to it", brain, files=(("a.txt", "x"),))
        self.assertEqual((a.result["summary"], len(brain.seen)), ("It was there already.", 2))

    def test_when_everything_worked_the_model_is_asked_once(self):
        brain = Strong([write(more=[write("two.txt", "tea"), {"action": "rename_file", "path": "~/Documents/two.txt", "name": "three.txt"}, DONE])])
        a = work("Write new.txt with milk and two.txt with tea in my Documents, then call the second one three.txt", brain)
        self.assertEqual(sorted(x.name for x in a.docs.iterdir()), ["list.txt", "new.txt", "three.txt"])
        self.assertEqual((len(brain.seen), a.result["summary"]), (1, "The list is written."))


class LastWordsTest(unittest.TestCase):
    """What the user hears at the end of a task."""

    def test_nothing_was_changed_is_corrected_before_it_is_said(self):
        a = work("Write a file new.txt in my Documents with the word milk", Strong([write(), {"action": "done", "summary": "Nothing was changed."}]))
        self.assertEqual(a.claims, ["Done. Files added: new.txt."])
        self.assertEqual(a.result["summary"], a.claims[0])

    def test_a_wish_of_the_user_during_the_second_look_is_no_mistake_of_the_work(self):
        brain = Strong([write(), DONE, write("two.txt", "tea"), {"action": "done", "summary": "Both are written."}],
                       against=[lambda: brain.agent.steer("and one with tea, two.txt")])
        a = work("Write a file new.txt in my Documents with the word milk", brain)
        self.assertEqual(a.claims, ["The list is written.", "", "Both are written."])           # "" = taken back without a word, None = "something is not right yet"
        self.assertTrue((a.docs / "two.txt").exists())

    def test_what_the_look_finds_is_still_told(self):
        a = work("Write a file new.txt in my Documents with the word milk", Strong([write(), DONE, DONE], against=["the word tea is missing"]))
        self.assertEqual(a.claims[:2], ["The list is written.", None])

    def test_after_new_words_the_result_is_looked_at_again(self):
        """Else "checked by a second look" was said about work which nobody had looked at."""
        brain = Strong([write(), DONE, {"action": "scroll", "dy": 3}, DONE], against=[lambda: brain.agent.steer("and tick the box for a window seat")])
        a = work("Write a file new.txt in my Documents with the word milk", brain)
        self.assertEqual(brain.looks, 2)
        brain = Strong([write(), DONE, {"action": "scroll", "dy": 3}, DONE], against=["the list may be longer"])
        work("Write a file new.txt in my Documents with the word milk", brain)
        self.assertEqual(brain.looks, 2)                 # it went on because of the doubt: whether that helped, only another look can tell (6 of 17 saved runs were right)
        brain = Strong([write(), DONE, DONE], against=["the list may be longer"])
        work("Write a file new.txt in my Documents with the word milk", brain)
        self.assertEqual(brain.looks, 1)                 # nothing was done since: one look is enough


class OneYesTest(unittest.TestCase):
    """Three lines to take out of one file are one wish. Only the second opinion was remembered, not the user's own yes: they were asked three times."""
    goal = "In list.txt I have bread, eggs and tea at home already"

    @staticmethod
    def out(x, name="list.txt"):
        return {"action": "edit_text", "path": f"~/Documents/{name}", "old": x + "\n", "new": ""}

    def test_one_question_for_one_file(self):
        steps = [self.out(x) for x in ("bread", "eggs", "tea")]
        for script in ([{**steps[0], "more": steps[1:]}], steps):
            brain = Strong([dict(s) for s in script], asked=False)
            a = work(self.goal, brain)
            self.assertEqual((a.docs / "list.txt").read_text(), "milk\n")
            self.assertEqual((len(a.asked), len(brain.judged)), (1, 1), a.asked)

    def test_a_no_is_not_a_yes(self):
        a = work(self.goal, Strong([self.out("bread"), self.out("eggs")], asked=False), answer=False)
        self.assertEqual((a.docs / "list.txt").read_text(), LIST)

    def test_another_file_and_new_words_are_asked_about_again(self):
        a = work(self.goal, Strong([self.out("bread"), self.out("bread", "party.txt"), self.out("eggs")], asked=False), files=(("list.txt", LIST), ("party.txt", LIST)))
        self.assertEqual(len(a.asked), 2, a.asked)
        brain = Strong([self.out("bread"), lambda: (brain.agent.steer("careful with the rest of it"), self.out("eggs"))[1], self.out("eggs")], asked=False)
        a = work(self.goal, brain)
        self.assertEqual(len(a.asked), 2, a.asked)


class Cloud(Strong, Eyes):
    """It is asked as soon as the screen seems at rest, and again if the screen turns out to be another one. secs: how long each answer takes."""
    hasty, think = True, False

    def __init__(self, script, secs):
        super().__init__(script)
        self.secs, self.thinks = secs, []

    def decide(self, obs, img=None):
        self.thinks.append(self.think)
        said = super().decide(obs, img)
        time.sleep(self.secs.pop(0) if self.secs else 0)
        return said


class AskedAnewTest(unittest.TestCase):
    """The screen becomes another one while the model is thinking, so it is asked again: with everything that belongs to the question."""

    def test_it_thinks_longer_only_while_a_step_seems_to_have_failed(self):
        """22 December 2026: a page came late. The switch for "think first" was set for the first question and stayed on: for the next one, for the second look, for the next task."""
        there = []

        class Book(FakeBackend):
            def frame(self): return np.full((40, 64, 3), 90 if there else 200, np.uint8), time.time()
            def snapshot(self, max_elems=400): return [el(1, "button", "Open"), el(2, "label", "Chapter one" if there else "Contents")]
            def _do(self, *a): self.did.append(a)

        def comes_now():
            there.append(True)
            return DONE
        brain = Cloud([{"action": "click", "id": 1}, comes_now, DONE], [0, 1.0])
        Agent(Book(), brain, home=tempfile.mkdtemp(dir=TMP), options=Options(speed="fast", review=False, max_steps=3, hard_steps=3)).run("open the book")
        self.assertEqual(["(screen did not change)" in x for x in brain.seen], [False, True, False])
        self.assertEqual(brain.thinks, [False, True, False])
        self.assertFalse(brain.think)

    def test_the_sheet_of_a_videos_scenes(self):
        """The picture after watch_video is that sheet, as HISTORY says: also when the question is asked a second time, and then never again."""
        cookies = win("c", "Cookies", "paint", (120, 120, 120), (100, 100, 200, 100))
        for speed in ("default", "fast"):
            b = Desk(PAINT)

            def asks_something():
                b.show(PAINT, cookies)
                return {"action": "click", "id": 1}
            brain = Cloud([{"action": "watch_video", "seconds": 5}, asks_something, {"action": "click", "id": 1}, DONE], [0, 1.0])
            a = Agent(b, brain, home=tempfile.mkdtemp(dir=TMP), options=Options(speed=speed, review=False, done_check=False, max_steps=4, hard_steps=4))

            def watch(act):
                a._video_sheet = np.full((300, 500, 3), (0, 200, 0), np.uint8)
                return "watched 0:05 of 'Page'. Your next picture is a sheet of its scenes with their times, not the screen."
            a._watch_video = watch
            a.run("what happens in this video?")
            self.assertEqual(["PICTURE: this time the picture is a sheet" in x for x in brain.seen], [False, True, True, False], speed)
            self.assertEqual([p is not None and share(p, (0, 200, 0)) > 0.9 for p in brain.pics], [False, True, True, False], speed)


if __name__ == "__main__":
    unittest.main()
