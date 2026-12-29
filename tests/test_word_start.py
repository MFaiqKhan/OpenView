"""A new letter as a Word document begins in the word processor, not in the text editor (headstart.wants_word)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.test_offline import TMP, FakeBackend, FakeBrain  # noqa: E402  (sets the test folders before anything of OpenView is loaded)
from tandem import headstart
from tandem.agent import Agent, Options
from tandem.apps import App, word_processor


class WantsWordTest(unittest.TestCase):
    def test_a_new_document(self):
        for goal in ('Write a polite letter to my landlord. Save it as "letter to Khan.docx" in Documents.',
                     "Draft a letter to Ines, ask her to open the gate and to change the lock, and save it as ~/Documents/gate.docx",
                     "Please write to the school that Ali is ill. It should be a Word document, \"school.docx\", in Documents.",
                     "Create a Word document with a short poem about rain",
                     "write my shopping list in Word",
                     "Read notes.txt and prepare a summary as summary.odt"):
            self.assertTrue(headstart.wants_word(goal, ["/home/u/Documents/notes.txt"]), goal)

    def test_not_a_new_document(self):
        there = ["/home/u/Documents/report.docx", "/home/u/Documents/Budget plan 2026.docx"]
        for goal in ("Make the title of report.docx bold and save it",
                     "Write a summary of report.docx and save it as summary.docx",
                     "Create a copy with a new title of Budget plan 2026 as a Word document",
                     "Convert notes.md to notes.docx, I need it in Word",
                     "Save this letter as letter.docx and write my name under it",
                     "Write a python script that creates out.docx",
                     "Write hello to notes.txt",
                     "Write the words in alphabetical order",
                     "Create one letter for Ali as ali.docx and one for Sara as sara.docx",
                     "Rename old.docx to new.docx",
                     "Send me letter.docx"):
            self.assertFalse(headstart.wants_word(goal, there), goal)

    def test_which_program(self):
        writer = App("LibreOffice Writer", ["libreoffice", "--writer"], {"libreoffice writer", "word processor"}, {"WordProcessor"})
        word, other = App("Word", ["Word.lnk"], {"word"}), App("Kate", ["kate"], {"kate"}, {"TextEditor"})
        self.assertEqual(word_processor([other, writer]), "LibreOffice Writer")
        self.assertEqual(word_processor([other, writer, word]), "Word")
        self.assertEqual(word_processor([other, App("Pages", ["Pages.app"], {"pages"}, {"WordProcessor"})]), "")
        self.assertEqual(word_processor([other]), "")


class Strong(FakeBrain):
    series = True


class AgentTest(unittest.TestCase):
    GOAL = "Write a letter to Ines about the tap and save it as tap.docx in Documents"

    def go(self, goal, script=(), brain=Strong, processor="LibreOffice Writer"):
        home = tempfile.mkdtemp(dir=TMP)
        b, model, opened, windows = FakeBackend([]), brain(script), [], []

        def launch(app, *args, **k):
            opened.append((app, len(model.seen)))
            windows.append({"id": f"w{len(opened) + 1}", "title": f"Untitled {len(opened)} \u2014 LibreOffice Writer" if "Writer" in app else "Untitled 1 - Mousepad",
                            "app": "soffice" if "Writer" in app else "mousepad", "pid": 1, "box": (0, 0, 640, 400), "active": True})
            b.front = windows[-1]["id"]
        b.windows = lambda: windows
        b.focus_window = lambda title, **k: True
        a = Agent(b, model, home=home, options=Options(speed="fast"), launcher=launch)
        with mock.patch("tandem.agent.word_processor", lambda: processor):
            a.run(goal)
        return opened, model, home

    def test_it_is_open_before_the_model_is_asked(self):
        opened, model, _ = self.go(self.GOAL)
        self.assertEqual(opened, [("LibreOffice Writer", 0)])

    def test_the_text_editor_becomes_the_word_processor(self):
        for brain, goal in (FakeBrain, self.GOAL), (Strong, "Look up Ada Lovelace on Wikipedia and write two sentences about her as ada.docx"):
            opened, model, _ = self.go(goal, [{"action": "open_app", "app": "text editor"}], brain)
            self.assertEqual([x for x, _ in opened], ["LibreOffice Writer"], goal)
            self.assertIn("not the text editor", model.seen[-1])

    def test_only_one_empty_document(self):
        opened, model, _ = self.go(self.GOAL, [{"action": "open_app", "app": "libreoffice writer"}])
        self.assertEqual(len(opened), 1)

    def test_without_a_word_processor_and_for_plain_text_nothing_changes(self):
        for goal, processor in (self.GOAL, ""), ("Write a letter to Ines and save it as tap.txt", "LibreOffice Writer"):
            opened, _, _ = self.go(goal, [{"action": "open_app", "app": "text editor"}], processor=processor)
            self.assertEqual(opened, [("text editor", 1)], goal)

    def test_plain_text_is_never_written_under_the_name_of_a_document(self):
        _, model, home = self.go("Write hello as a file", [{"action": "write_file", "path": "~/tap.docx", "text": "hello"}])
        self.assertFalse(os.path.exists(os.path.join(home, "tap.docx")))
        self.assertIn("NOT written", model.seen[-1])


if __name__ == "__main__":
    unittest.main()
