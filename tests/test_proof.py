"""Honest last words: what is said at the end of a task is held against the disk and against the last look."""
import os
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from tandem import proof
from tests.test_loop import DONE, Strong, TMP, work, write
from tests import test_reading


def home(**files):
    h = Path(tempfile.mkdtemp(dir=TMP))
    (h / "Documents").mkdir()
    for name, data in files.items():
        (h / "Documents" / name.replace("_", ".")).write_bytes(data)
    return h


class ClaimsTest(unittest.TestCase):
    def test_only_what_the_report_says_was_made(self):
        for said, want in {
            "Saved it as ~/Documents/a.xlsx.": ["~/Documents/a.xlsx"],
            "Exported the photo to '~/My Pictures/a b.png', 3 MB": ["~/My Pictures/a b.png"],
            "I wrote ~/Desktop/resize.scm and created /home/anna/x.txt": ["~/Desktop/resize.scm", "/home/anna/x.txt"],
            "Made a copy of ~/a.txt": [], "Removed ~/Documents/old.txt.": [], "Moved ~/a.txt to ~/Music": ["~/Music"],
            "It is not saved as ~/a.txt": [], "I couldn't save it: ~/a.txt is locked": [], "It was never saved to ~/a.txt": [],
            "Saved the pages to ~/out/*.png": [], "Saved them as ~/out/page{1,2}.png": [], "Saved the file. The original is at ~/b.txt": [],
            "Opened https://example.com/a/b.html and saved the page": [], "Saved 3/4 of it": [], "": [],
        }.items():
            with self.subTest(said=said):
                self.assertEqual(proof.claimed(said), want)

    def test_a_missing_file_is_found_and_a_present_one_is_no_reproach(self):
        h = str(home(a_txt=b"x"))
        self.assertEqual(proof.absent("Saved as ~/Documents/a.txt", h), [])
        self.assertEqual(proof.absent("Saved as ~/Documents/b.txt", h), ["~/Documents/b.txt"])
        self.assertEqual(proof.absent("Saved as ~/Nowhere/b.txt", h), ["~/Nowhere/b.txt"])
        (Path(h) / "Documents/My report.pdf").write_bytes(b"%PDF-1")
        self.assertEqual(proof.absent("Saved as ~/Documents/My report.pdf", h), [])           # no quotes: the path seems to end at the space

    def test_a_file_that_is_not_what_it_is_called(self):
        h = home(a_docx=b"plain text", b_png=b"", c_png=b"\x89PNG\r\n", d_txt=b"", e_pdf=b"\n\n%PDF-1.7", f_jpg=b"<html>")
        d = h / "Documents"
        with zipfile.ZipFile(d / "g.xlsx", "w") as z:
            z.writestr("a", "b")
        got = {n: proof.broken(str(d / n)) for n in ("a.docx", "b.png", "c.png", "d.txt", "e.pdf", "f.jpg", "g.xlsx", "none.pdf")}
        self.assertEqual({k for k, v in got.items() if v}, {"a.docx", "b.png", "f.jpg"})
        self.assertEqual(got["b.png"], "is empty")
        self.assertIn("~/Documents/b.png is empty", proof.against("Saved as ~/Documents/b.png", str(h)))

    def test_a_name_with_spaces_without_quotes(self):
        h = home(a_txt=b"x")
        (h / "Documents/note for Ann.docx").write_bytes(b"plain text")
        (h / "Documents/note for").write_bytes(b"x")
        self.assertIn("~/Documents/note for Ann.docx cannot be opened", proof.against("Saved the note (about 12 May) as ~/Documents/note for Ann.docx.", str(h)))
        self.assertEqual(proof.against("Saved the note as ~/Documents/note.", str(h)), "")

    def test_only_files_written_in_the_task_are_named(self):
        h = home(old_txt=b"x", new_txt=b"y")
        now = time.time()
        os.utime(h / "Documents/old.txt", (now - 900,) * 2)
        ch = [{"root": str(h), "path": "Documents/" + n, "change": k} for n, k in (("old.txt", "modified"), ("new.txt", "modified"), ("gone.txt", "removed"))]
        self.assertEqual(proof.written([*ch, {"root": str(h), "path": "Documents/", "change": "modified"}], now - 60), ["new.txt", "gone.txt"])


    def test_a_file_outside_the_restore_points_is_told_by_its_date(self):
        h = home(a_txt=b"x", b_txt=b"y")
        now = time.time()
        os.utime(h / "Documents/b.txt", (now - 900,) * 2)
        got = [proof.facts(f"Saved ~/Documents/{n}.", [], str(h), now - 60)["files"] for n in ("a.txt", "b.txt")]
        self.assertEqual(got, [["a.txt"], []])


class SentencesTest(unittest.TestCase):
    def test_facts_only(self):
        self.assertEqual(proof.last_words({}), "")
        self.assertEqual(proof.last_words({"files": ["a.txt"]}), "Changed on the disk: a.txt.")
        self.assertEqual(proof.last_words({"files": ["a", "b", "c"]}, ended=False), "3 files changed on the disk so far.")
        t = proof.last_words({"files": [], "absent": ["~/b.txt"], "doubt": "It was made with ffmpeg, not with GIMP."})
        self.assertEqual(t, "But there is no ~/b.txt. Please look at it. One doubt from my second look: \u201cIt was made with ffmpeg, not with GIMP\u201d.")

    def test_a_long_doubt_is_cut_at_a_sentence(self):
        t = proof.shorter("The second table is missing from the sheet, only one is there. " + "More words follow here. " * 30)
        self.assertLessEqual(len(t), 260)
        self.assertTrue(t.startswith("The second table") and t.endswith("."))


class TaskTest(unittest.TestCase):
    GOAL = "Write a file new.txt in my Documents with the word milk"

    def test_a_report_about_a_file_that_is_not_there_goes_back_to_the_model(self):
        brain = Strong([write(), {"action": "done", "summary": "Saved it as ~/Documents/other.txt."}, {"action": "done", "summary": "Saved it as ~/Documents/new.txt."}])
        a = work(self.GOAL, brain)
        self.assertEqual(a.claims, ["Saved it as ~/Documents/new.txt."])          # the user never heard the wrong one
        self.assertIn("there is no ~/Documents/other.txt", brain.seen[2])
        self.assertEqual((a.result["proof"]["absent"], a.result["proof"]["files"]), ([], ["new.txt"]))

    def test_if_it_insists_the_user_is_told(self):
        wrong = {"action": "done", "summary": "Saved it as ~/Documents/other.txt."}
        a = work(self.GOAL, Strong([write(), wrong, wrong]))
        self.assertEqual((a.result["status"], a.result["proof"]["absent"]), ("done-unchecked", ["~/Documents/other.txt"]))

    def test_an_overruled_doubt_is_kept(self):
        a = work(self.GOAL, Strong([write(), DONE, DONE], against=["the word tea is missing"]))
        self.assertEqual(a.result["proof"]["doubt"], "the word tea is missing")
        self.assertEqual(a.brain.looks, 1)              # nothing was done since: another look would see the same
        self.assertNotEqual(a.result["status"], "done-checked")

    def test_after_a_repair_there_is_one_more_look(self):
        for second, doubt in (("", ""), ("it is still wrong", "it is still wrong")):
            a = work(self.GOAL, Strong([write(), DONE, {"action": "scroll", "dy": 3}, DONE, DONE], against=["the word tea is missing", second]))
            self.assertEqual((a.brain.looks, a.result["proof"]["doubt"]), (2, doubt))       # and then it ends

    def test_a_task_without_a_doubt_costs_no_more_than_before(self):
        a = work(self.GOAL, Strong([write(), DONE]))
        self.assertEqual((a.brain.looks, len(a.brain.seen), a.result["proof"]["doubt"]), (1, 2, ""))


class HeardTest(unittest.TestCase):
    go, STEP = test_reading.SessionTest.go, test_reading.SessionTest.STEP

    def test_the_user_hears_the_doubt_and_no_tick_is_shown(self):
        s, said, isl = self.go([self.STEP, {"action": "done", "summary": "The next page is open"}, {"action": "done", "summary": "The next page is open"}], ["the page is still 3"])
        self.assertIn("One doubt from my second look: \u201cthe page is still 3\u201d.", said[-1])
        self.assertEqual([x["state"] for x in isl.sent if "state" in x][-1], "idle")

    def test_no_empty_promise(self):
        _, said, _ = self.go([self.STEP, {"action": "done", "summary": "The next page is open"}], [""])
        self.assertNotRegex(" ".join(said), "I checked|could not check")


if __name__ == "__main__":
    unittest.main()
