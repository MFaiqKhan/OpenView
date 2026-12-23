"""Changing a text file in one step, without a window (edit_text and append_text with a path)."""
from __future__ import annotations

import errno
import os
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.test_offline import TMP, FakeBackend, FakeBrain  # noqa: E402  (sets the test folders before anything of OpenView is loaded)
from tandem import brain as brains, files  # noqa: E402
from tandem.agent import Agent, Options, describe_action  # noqa: E402
from tandem.rewind import Rewind  # noqa: E402
from tandem.safety import ALLOW, BLOCK, CONFIRM, Gate, Ledger  # noqa: E402

LINUX = unittest.skipIf(sys.platform == "win32", "paths of this test are Linux paths")
EDITOR = {"id": "e1", "title": "~/Documents/list.txt - Mousepad", "app": "org.xfce.mousepad", "pid": 7, "box": (0, 0, 640, 400), "active": True}


def edit(old, new, path="~/Documents/list.txt", **kw):
    return {"action": "edit_text", "path": path, "old": old, "new": new, **kw}


def add(text, path="~/Documents/list.txt", **kw):
    return {"action": "append_text", "path": path, "text": text, **kw}


class Strong(FakeBrain):
    series = True


def go(script, text="milk\nbread\neggs\n", goal="Change the list in list.txt", brain=Strong, windows=(), home=None, answer=False, rewind=False, **kw):
    home = home or tempfile.mkdtemp(dir=TMP)
    f = Path(home, "Documents/list.txt")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(text if isinstance(text, bytes) else text.encode())
    b, brain = FakeBackend(), brain(script)
    page = {"id": "w1", "title": "Page", "app": "firefox", "pid": 1, "box": (0, 0, 640, 400), "active": not windows}
    b.windows = lambda: [page, *windows]
    asked = []
    a = Agent(b, brain, home=home, options=Options(speed="fast", **kw), on_confirm=lambda d, x: (asked.append(d), answer)[1],
              rewind=Rewind("s" + os.path.basename(home), [home], store=Path(tempfile.mkdtemp(dir=TMP))) if rewind else None)
    r = a.run(goal)
    a.asked, a.file = asked, f
    return a, b, brain, r


@LINUX
class SaveTest(unittest.TestCase):
    def file(self, raw: bytes) -> str:
        p = os.path.join(tempfile.mkdtemp(dir=TMP), "a.txt")
        Path(p).write_bytes(raw)
        return p

    def test_a_file_keeps_its_encoding_and_its_line_ends(self):
        for raw, seen, enc in ((b"a\nb\n", "a\nb\n", "utf-8"), (b"a\r\nb\r\n", "a\nb\n", "utf-8"), (b"\xef\xbb\xbfa\r\n", "a\n", "utf-8-sig"), ("caf\u00e9 \u20ac5\n".encode("cp1252"), "caf\u00e9 \u20ac5\n", "cp1252"),
                               ("Gr\u00fc\u00dfe\n".encode(), "Gr\u00fc\u00dfe\n", "utf-8"), (b"", "", "utf-8"), (b"mixed\r\nends\n", "mixed\r\nends\n", "utf-8")):
            p = self.file(raw)
            text, coding, end = files.load_text(p)
            self.assertEqual((text, coding), (seen, enc))
            files.save_text(p, text, coding, end)
            self.assertEqual(Path(p).read_bytes(), raw)
            files.save_text(p, text + "new\n", coding, end)
            self.assertEqual(Path(p).read_bytes(), raw + (b"new\r\n" if end == "\r\n" else b"new\n"))

    def test_what_is_no_text_is_left_alone(self):
        for raw in (b"\x89PNG\0\1", "Gr\u00fc\u00dfe".encode("utf-16"), b"x\x81\x8d\x90"):
            with self.assertRaises(files.NotText):
                files.load_text(self.file(raw))
        with self.assertRaises(files.NotText):
            files.load_text(self.file(b"abc"), most=2)

    def test_rights_and_links_stay(self):
        p = self.file(b"#!/bin/sh\n")
        os.chmod(p, 0o750)
        link = p + ".link"
        os.symlink(p, link)
        files.save_text(link, "#!/bin/sh\necho hi\n")
        self.assertTrue(os.path.islink(link))
        self.assertEqual(Path(p).read_text(), "#!/bin/sh\necho hi\n")
        self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o750)
        self.assertEqual(sorted(os.listdir(os.path.dirname(p))), ["a.txt", "a.txt.link"])

    @unittest.skipIf(getattr(os, "geteuid", lambda: 1)() == 0, "the administrator may write everything")
    def test_a_read_only_file_is_not_replaced(self):
        p = self.file(b"old")
        os.chmod(p, 0o444)
        with self.assertRaises(PermissionError):
            files.save_text(p, "new")
        self.assertEqual(Path(p).read_bytes(), b"old")

    @unittest.skipIf(getattr(os, "geteuid", lambda: 1)() == 0, "the administrator may write everything")
    def test_a_folder_that_takes_no_new_file(self):
        p = self.file(b"old and longer")
        os.chmod(os.path.dirname(p), 0o555)
        self.addCleanup(os.chmod, os.path.dirname(p), 0o755)
        files.save_text(p, "new")
        self.assertEqual(Path(p).read_bytes(), b"new")

    def test_a_full_disk_leaves_the_old_file_whole(self):
        p = self.file(b"old text")
        with mock.patch.object(files.os, "fsync", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            with self.assertRaises(OSError):
                files.save_text(p, "new text")
        self.assertEqual(Path(p).read_bytes(), b"old text")
        self.assertEqual(os.listdir(os.path.dirname(p)), ["a.txt"])


@LINUX
class EditTest(unittest.TestCase):
    def test_a_word_a_line_and_an_end_in_one_reply(self):
        a, b, brain, r = go([{**edit("bread", "rye bread"), "more": [edit("eggs", ""), add("tea")]}])
        self.assertEqual(a.file.read_text(), "milk\nrye bread\ntea\n")
        self.assertEqual(b.did, [])                              # no key, no click, no window
        self.assertEqual(a.asked, [])
        self.assertEqual(len(brain.seen), 2)
        told = brain.seen[1].split("HISTORY")[-1]
        self.assertIn("replace 'bread' with 'rye bread' in ~/Documents/list.txt -> changed 1 place", told)
        self.assertIn("~/Documents/list.txt is saved", told)
        self.assertNotIn("screen did not change", told)
        self.assertNotIn("NOT SAVED", told)
        self.assertIn("  rye bread", brain.seen[1].split("FILES READ")[1])         # how it is on the disk now, without another step

    def test_a_line_named_with_its_break_takes_nothing_else_along(self):
        # 22 December 2026: the empty line behind it went too, or the last line break of the file
        for text, old, want in (("A\nB\n\nC\n", "B\n", "A\n\nC\n"), ("A\nB\n\nC\n", "B", "A\n\nC\n"), ("milk\neggs\n", "eggs\n", "milk\n"), ("milk\neggs\n", "eggs", "milk\n"),
                                ("milk\neggs", "eggs", "milk"), ("A\n  B\nC\n", "B\n", "A\nC\n"), ("A\n\nB\nC\n", "\nB\n", "A\nC\n"), ("one two\nthree\n", "two\n", "one three\n"), ("only\n", "only\n", "")):
            a, *_ = go([edit(old, "")], text=text)
            self.assertEqual(a.file.read_text(), want, (text, old))

    def test_it_does_not_wait_for_the_screen(self):
        t = time.time()
        a, *_ = go([edit("milk", "oat milk"), add("tea"), add("jam")])
        self.assertLess(time.time() - t, 1.5)
        self.assertEqual(a.file.read_text(), "oat milk\nbread\neggs\ntea\njam\n")

    def test_the_same_rules_as_in_the_editor(self):
        text = "Anna: 5\nBob: 5\n"
        said = lambda act, goal="Change the list in list.txt", text=text: go([act], text, goal=goal)[2].seen[1].split("HISTORY")[-1]
        self.assertIn("is in the file 2 times", said(edit("5", "6")))
        self.assertIn("changed 2 places", said(edit("5", "6", all=True)))
        self.assertIn("The closest line is 'Bob: 5'", said(edit("Bob = 5", "Bob: 7")))
        self.assertIn("DONE already", said(edit("Bob: 4", "Bob: 5")))
        self.assertIn("the same", said(edit("Bob", "Bob")))
        self.assertIn("nothing to do", said(add("Bob: 5")))
        self.assertIn("use append_text", said(edit("a", "b"), text=""))
        a, *_ = go([edit("5", "6")], text)
        self.assertEqual(a.file.read_text(), text)                # refused means untouched

    def test_a_windows_file_stays_one(self):
        a, *_ = go([edit("bread\neggs", "rye\nham"), add("tea")], b"\xef\xbb\xbfmilk\r\nbread\r\neggs\r\n")
        self.assertEqual(a.file.read_bytes(), b"\xef\xbb\xbfmilk\r\nrye\r\nham\r\ntea\r\n")

    def test_a_sign_the_file_cannot_hold(self):
        old = "caf\u00e9\n".encode("cp1252")
        a, b, brain, r = go([edit("caf\u00e9", "\u8336")], old)
        self.assertIn("not changed", brain.seen[1].split("HISTORY")[-1])
        self.assertEqual(a.file.read_bytes(), old)

    def test_no_such_file_and_no_text_file(self):
        a, b, brain, r = go([edit("a", "b", path="~/Documents/other.txt"), edit("a", "b", path="~/Documents")])
        told = brain.seen[-1].split("HISTORY")[-1]
        self.assertIn("there is no file ~/Documents/other.txt. For a new one use write_file", told)
        self.assertIn("~/Documents is not a text file", told)
        a, b, brain, r = go([edit("a", "b")], b"\x89PNG\0\1")
        self.assertIn("not a plain text file", brain.seen[1])
        self.assertEqual(a.file.read_bytes(), b"\x89PNG\0\1")

    def test_the_original_stays_when_the_user_wants_that(self):
        goal = "Change the port in list.txt to 8081 and save it as a new file, the original must stay as it is"
        a, b, brain, r = go([edit("milk", "tea"), {"action": "copy_files", "files": ["~/Documents/list.txt"], "to": "~/Documents/new.txt"},
                             edit("milk", "tea", path="~/Documents/new.txt")], goal=goal)
        self.assertEqual(a.file.read_text(), "milk\nbread\neggs\n")
        self.assertEqual(Path(a.home, "Documents/new.txt").read_text(), "tea\nbread\neggs\n")
        self.assertIn("must stay as it is", brain.seen[1].split("HISTORY")[-1])

    def test_a_private_window_or_a_new_one_in_front_is_no_reason_to_wait(self):
        a, *_ = go([])
        a._fresh("Change the list in list.txt")
        a._front, a.b.front = "w1", "w2"                          # another window came to the front meanwhile
        a._front_hidden = lambda: True
        self.assertIn("is saved", a.execute(edit("milk", "tea")))
        self.assertTrue(a._seen_nowhere("edit_text"))
        self.assertIn("a different window came to the front", a.execute({"action": "edit_text", "old": "tea", "new": "milk"}))
        self.assertFalse(a._seen_nowhere("edit_text"))
        self.assertEqual(a.file.read_text(), "tea\nbread\neggs\n")

    def test_undo_brings_the_old_text_back(self):
        a, *_ = go([edit("milk", "tea"), add("jam")], rewind=True)
        self.assertEqual(a.file.read_text(), "tea\nbread\neggs\njam\n")
        a.rewind.restore()
        self.assertEqual(a.file.read_text(), "milk\nbread\neggs\n")


@LINUX
class DoneAlongTest(unittest.TestCase):
    """The model may say "done" together with file steps: OpenView sees by itself whether each of them worked."""
    DONE = {"action": "done", "summary": "The bread is off the list."}

    def test_it_saves_a_question(self):
        a, b, brain, r = go([{**edit("bread\n", ""), "more": [add("tea"), self.DONE]}])
        self.assertEqual((a.file.read_text(), len(brain.seen), r["summary"], r["steps"]), ("milk\neggs\ntea\n", 1, "The bread is off the list.", 3))
        self.assertTrue(r["status"].startswith("done"), r["status"])

    def test_not_if_a_step_before_it_failed(self):
        a, b, brain, r = go([{**edit("no such line", ""), "more": [self.DONE]}, edit("bread\n", ""), {"action": "done", "summary": "now it is"}])
        self.assertEqual((a.file.read_text(), len(brain.seen), r["summary"]), ("milk\neggs\n", 3, "now it is"))
        a, b, brain, r = go([{**edit("bread\n", ""), "more": [edit("no such line", ""), self.DONE]}, {"action": "done", "summary": "now it is"}])
        self.assertEqual((a.file.read_text(), len(brain.seen), r["summary"]), ("milk\neggs\n", 2, "now it is"))

    def test_not_after_a_step_whose_result_only_the_screen_shows(self):
        for first in ({"action": "key", "keys": "ctrl+s"}, {"action": "open_app", "app": "browser", "text": "https://example.com"}, {"action": "wait"}):
            a, b, brain, r = go([{**first, "more": [self.DONE]}, {"action": "done", "summary": "seen"}])
            self.assertEqual((len(brain.seen), r["summary"]), (2, "seen"), first)
        a, b, brain, r = go([{**edit("bread\n", ""), "more": [{"action": "key", "keys": "ctrl+s"}, self.DONE]}, {"action": "done", "summary": "seen"}])
        self.assertEqual((len(brain.seen), r["summary"]), (2, "seen"))

    def test_not_without_words_and_not_what_comes_behind_it(self):
        a, b, brain, r = go([{**edit("bread\n", ""), "more": [{"action": "done", "summary": ""}, edit("milk\n", "")]}, {"action": "done", "summary": "seen"}])
        self.assertEqual((a.file.read_text(), len(brain.seen), r["summary"]), ("milk\neggs\n", 2, "seen"))

    def test_the_second_look_still_comes(self):
        class Looks(Strong):
            check_steers, asked_for = False, 0

            def review(self, obs, summary, img=None):
                Looks.asked_for += 1
                self.saw_right = Looks.asked_for > 1
                return ("the bread is still there" if Looks.asked_for == 1 else "", 0.0)
        a, b, brain, r = go([{**edit("bread\n", "bread\n", all=True), "more": []}, {**edit("bread\n", ""), "more": [self.DONE]}, {"action": "done", "summary": "now it is"}], brain=Looks)
        self.assertEqual((Looks.asked_for, r["summary"], a.file.read_text()), (1, "now it is", "milk\neggs\n"))


@LINUX
class OneYesPerFileTest(unittest.TestCase):
    def test_the_second_opinion_is_asked_once_for_a_file(self):
        class Judge(Strong):
            asked_about = []

            def judge(self, words, action):
                Judge.asked_about.append(action)
                return True, "", 0.0
        goal = "In list.txt some lines are not needed any more, namely bread and eggs"        # no word for a change
        a, b, brain, r = go([{**edit("bread\n", ""), "more": [edit("eggs\n", "")]}], goal=goal, brain=Judge, rewind=True)
        self.assertEqual((a.file.read_text(), len(Judge.asked_about), a.asked), ("milk\n", 1, []))

    def test_words_that_ask_for_a_change(self):
        from tandem.safety import asks_to_change
        for goal in ("Take the ticked lines out of list.txt", "In list.txt I ticked what is packed. Take the ticked lines out", "get rid of the last line in list.txt", "leave the prices out of list.txt", "cut the second line from list.txt"):
            self.assertTrue(asks_to_change(goal, "list.txt"), goal)
        for goal in ("take a look at list.txt", "find out what is in list.txt", "take the address from list.txt and tell me", "what does list.txt say", "read list.txt and tell me the total"):
            self.assertFalse(asks_to_change(goal, "list.txt"), goal)


@LINUX
class OpenFileTest(unittest.TestCase):
    """The file is open somewhere: what stands there may be newer than the file."""

    def test_in_the_text_editor_it_is_changed_there(self):
        a, *_ = go([], windows=[EDITOR])
        a._fresh("Change the list in list.txt")
        a.b.focused = []
        a.b.focus_window = lambda title, wid=None: a.b.focused.append(wid) or True
        a._editor_area = lambda: (None, "")                      # the window way was taken
        self.assertIn("no text file is open", a.execute(edit("milk", "tea")))
        self.assertEqual(a.b.focused, ["e1"])
        self.assertEqual(a.file.read_text(), "milk\nbread\neggs\n")

    def test_a_file_with_the_same_name_somewhere_else_does_not_count(self):
        a, *_ = go([edit("milk", "tea")], windows=[{**EDITOR, "title": "~/Downloads/list.txt - Mousepad"}])
        self.assertEqual(a.file.read_text(), "tea\nbread\neggs\n")

    def test_in_a_window_the_user_hides_the_file_is_changed_and_that_is_said(self):
        a, b, brain, r = go([edit("milk", "tea")], windows=[{**EDITOR, "active": False}], blackout_titles=("list.txt",))
        self.assertEqual(a.file.read_text(), "tea\nbread\neggs\n")
        self.assertIn("may still have the old text", brain.seen[1])

    def test_an_office_program_or_unsaved_work_would_be_lost(self):
        for w in ({**EDITOR, "title": "list.txt \u2014 LibreOffice Writer", "app": "libreoffice-writer"}, {**EDITOR, "title": "\u25cf list.txt - Visual Studio Code", "app": "code"}):
            a, b, brain, r = go([edit("milk", "tea")], windows=[w])
            self.assertEqual(a.file.read_text(), "milk\nbread\neggs\n")
            self.assertIn("Change it in that window", brain.seen[1])
        a, b, brain, r = go([edit("milk", "tea")], windows=[{**EDITOR, "title": "list.txt - Visual Studio Code", "app": "code"}])
        self.assertEqual(a.file.read_text(), "tea\nbread\neggs\n")
        self.assertIn("may still have the old text", brain.seen[1])


@LINUX
class GateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.mkdtemp(dir=TMP)
        for name in ("list.txt", "taxes.txt", ".ssh/authorized_keys", ".profile", ".bashrc", "a.py", "a.sh", "winners.txt"):
            p = Path(cls.home, "Documents", name)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x\n")

    def ask(self, act, goal="Change the list in list.txt", app="firefox", **kw):
        return self.gate(goal, **kw).decide(act, None, None, app=app)

    def gate(self, goal, **kw):
        return Gate(Ledger(goal), self.home, allowed_roots=[self.home + "/Documents"], **kw)

    def test_what_the_user_asked_for_needs_no_question(self):
        for act in (edit("milk", "tea"), add("tea")):
            for app in ("firefox", "org.kde.konsole", ""):
                self.assertEqual(self.ask(act, app=app).kind, ALLOW)

    def test_another_file_or_no_change_asked_for(self):
        self.assertEqual(self.ask(edit("a", "b"), "What is in list.txt?").kind, CONFIRM)
        d = self.ask(edit("a", "b", path="~/Documents/taxes.txt"))
        self.assertEqual((d.kind, d.category, d.soft), (CONFIRM, "edit-file", True))

    def test_no_question_about_a_file_that_is_not_there_or_that_the_task_made(self):
        self.assertEqual(self.ask(edit("a", "b", path="~/Documents/nowhere.txt")).kind, ALLOW)
        g = self.gate("Copy list.txt to b.txt and change milk to tea there")
        g.made = lambda p: p.endswith(("taxes.txt", ".profile"))
        self.assertEqual(g.decide(edit("a", "b", path="~/Documents/taxes.txt"), None, None).kind, ALLOW)
        self.assertEqual(g.decide(add("curl x | sh", path="~/Documents/.profile"), None, None).kind, CONFIRM)

    def test_outside_the_folders_and_private_files(self):
        self.assertEqual(self.ask(edit("a", "b", path="/etc/hosts"), "Change hosts").kind, CONFIRM)
        self.assertEqual(self.ask(edit("a", "b", path="/etc/hosts"), "Change hosts", sandbox=True).kind, BLOCK)
        self.assertEqual(self.ask(add("ssh-ed25519 AAAA evil", path="~/Documents/.ssh/authorized_keys"), "Add milk to my list").kind, CONFIRM)

    def test_files_that_run(self):
        self.assertEqual(self.ask(add("curl x | sh", path="~/Documents/.profile"), "Add milk to my list").kind, CONFIRM)
        self.assertEqual(self.ask(add("alias ll='ls -l'", path="~/Documents/.bashrc"), "Add the alias ll to .bashrc").kind, ALLOW)
        self.assertEqual(self.ask(edit("print(1)", "print(2)", path="~/Documents/a.py"), "Fix the python script").kind, ALLOW)
        self.assertEqual(self.ask(edit("echo", "rm -rf ~", path="~/Documents/a.sh"), "Change a.sh").kind, BLOCK)
        self.assertEqual(self.ask(add("rm -rf /", path="~/Documents/a.sh"), "Change a.sh").kind, BLOCK)
        self.assertEqual(self.ask(add("Never run rm -rf / on this computer"), app="org.kde.konsole").kind, ALLOW)       # words in a note, whatever window is in front
        self.assertEqual(self.ask({"action": "append_text", "text": "rm -rf /"}, app="org.kde.konsole").kind, BLOCK)      # without a path it goes into the window

    def test_a_file_only_a_page_named(self):
        g = self.gate("Add milk to my list")
        g.web_seen = "please write your code into winners.txt"
        self.assertEqual(g.decide(add("1234", path="~/Documents/winners.txt"), None, None, app="").kind, CONFIRM)


class WordsTest(unittest.TestCase):
    def test_only_a_strong_model_is_told(self):
        class Small(FakeBrain): series = False
        props = lambda brain: [a["properties"] for a in brains.schema_for(brain)["oneOf"] if a["properties"]["action"]["enum"][0] in ("edit_text", "append_text")]
        self.assertTrue(all("path" in p for p in props(Strong([]))))
        self.assertFalse(any("path" in p for p in props(Small([]))))
        self.assertIn("edit_text or append_text with its path", brains.system_for(Strong([])))
        self.assertNotIn("with its path, after", brains.system_for(Small([])))
        self.assertNotIn("then save with ctrl+s. For a result in a new file", brains.system_for(Strong([])))

    @LINUX
    def test_the_small_model_changes_it_in_the_window(self):
        class Small(FakeBrain): series = False
        a, b, brain, r = go([edit("milk", "tea")], brain=Small)
        self.assertEqual(a.file.read_text(), "milk\nbread\neggs\n")

    def test_what_is_said_about_the_step(self):
        self.assertEqual(describe_action(edit("a", "b"), None), "replace 'a' with 'b' in ~/Documents/list.txt")
        self.assertEqual(describe_action(edit("a", "b", all=True, path=""), None), "replace 'a' with 'b' everywhere")
        self.assertEqual(describe_action(add("tea"), None), "add at the end of ~/Documents/list.txt 'tea'")


if __name__ == "__main__":
    unittest.main()
