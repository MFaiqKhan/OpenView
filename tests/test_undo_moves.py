"""Undo puts back what a task moved, renamed or trashed by moving it back: nothing is left over in the trash."""
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fakes import TMP, FakeBackend, FakeBrain  # noqa: E402

from tandem import files  # noqa: E402
from tandem.agent import Agent, Options  # noqa: E402
from tandem.rewind import Rewind, _index  # noqa: E402

N = [0]


def tree(root: Path) -> dict:
    return {k: v for k, v in sorted(_index(root).items())}


def in_trash() -> list[str]:
    d = files.trash_dir() / "files"
    return sorted(p.name for p in d.iterdir()) if d.is_dir() else []


def notes() -> list[str]:
    d = files.trash_dir() / "info"
    return sorted(p.name for p in d.iterdir()) if d.is_dir() else []


class UndoMovesTest(unittest.TestCase):
    def setUp(self):
        N[0] += 1
        self.base = Path(TMP, f"undo-moves-{N[0]}")
        self.docs, self.pics, self.store = self.base / "Documents", self.base / "Pictures", self.base / "store"
        (self.docs / "Trip" / "day 1").mkdir(parents=True)
        self.pics.mkdir()
        (self.docs / "report.txt").write_text("the report")
        (self.docs / "beach.png").write_bytes(os.urandom(4000))
        (self.docs / "Trip" / "plan.txt").write_text("plan")
        (self.docs / "Trip" / "day 1" / "a.png").write_bytes(os.urandom(100))
        (self.docs / "link").symlink_to("report.txt")
        os.utime(self.docs / "report.txt", (1_600_000_000, 1_600_000_000))
        self.trash = in_trash(), notes()
        self.rw = Rewind("s", [str(self.docs), str(self.pics)], store=self.store)
        self.rw.snapshot("start")
        self.was = tree(self.docs), tree(self.pics)

    def undone(self, rw=None):
        rw = rw or self.rw
        said = rw.restore(0)
        self.assertEqual((tree(self.docs), tree(self.pics)), self.was)
        self.assertEqual(rw.changes(0), [])
        return said

    def nothing_left(self):
        self.assertEqual((in_trash(), notes()), self.trash)
        self.assertFalse((self.store / "s" / "replaced").exists())
        self.assertFalse((self.store / "s" / "removed").exists())

    def test_moves_and_new_names(self):
        ino = (self.docs / "report.txt").stat().st_ino
        (self.docs / "beach.png").rename(self.pics / "beach.png")          # another folder
        (self.docs / "report.txt").rename(self.docs / "final.txt")          # another name
        (self.docs / "link").rename(self.pics / "to the report")
        self.rw.mark_end()
        said = self.undone()
        if sys.platform == "win32" and "to the report" in in_trash():       # there a moved link is made anew, and the moved one is kept in the trash
            files.trash_dir().joinpath("files", "to the report").unlink()
            files.trash_dir().joinpath("info", "to the report.trashinfo").unlink()
        self.nothing_left()
        self.assertEqual((self.docs / "report.txt").stat().st_ino, ino)     # the very same file
        self.assertIn("moved final.txt back to report.txt", said)

    def test_a_whole_folder(self):
        (self.docs / "Trip").rename(self.pics / "Holidays")
        self.rw.mark_end()
        self.undone()
        self.nothing_left()

    def test_copied_and_the_first_one_deleted_gets_its_date_back(self):
        (self.pics / "report.txt").write_text("the report")
        (self.docs / "report.txt").unlink()
        self.rw.mark_end()
        self.undone()
        self.nothing_left()
        self.assertEqual((self.docs / "report.txt").stat().st_mtime, 1_600_000_000)

    def test_a_copy_goes_to_the_trash_because_the_first_one_is_still_there(self):
        (self.pics / "report.txt").write_text("the report")
        self.rw.mark_end()
        self.undone()
        self.assertEqual(len(in_trash()), len(self.trash[0]) + 1)

    def test_what_openview_put_in_the_trash_comes_out_of_it(self):
        for p in (self.docs / "report.txt", self.docs / "Trip"):
            self.rw.binned[str(p)] = files.trash(str(p))
        self.assertEqual(len(in_trash()), len(self.trash[0]) + 2)
        self.rw.mark_end()
        said = self.undone(Rewind.load("s", self.store))                    # also after OpenView was closed (openview undo)
        self.nothing_left()
        self.assertIn("took Trip out of the trash again", said)

    def test_a_trashed_file_that_was_changed_or_emptied_away_comes_from_the_copy(self):
        for p in (self.docs / "report.txt", self.docs / "beach.png"):
            self.rw.binned[str(p)] = files.trash(str(p))
        Path(self.rw.binned[str(self.docs / "report.txt")]).write_text("something else")
        Path(self.rw.binned[str(self.docs / "beach.png")]).unlink()
        self.rw.mark_end()
        self.undone()

    def test_changed_after_the_task_is_left_alone(self):
        (self.docs / "report.txt").rename(self.pics / "report.txt")
        self.rw.mark_end()
        (self.pics / "report.txt").write_text("the user went on writing here")
        said = self.rw.restore(0)
        self.assertEqual((self.pics / "report.txt").read_text(), "the user went on writing here")
        self.assertEqual((self.docs / "report.txt").read_text(), "the report")
        self.assertTrue(any(x.startswith("left report.txt alone") for x in said))

    def test_only_one_path(self):
        (self.docs / "report.txt").rename(self.docs / "final.txt")
        (self.docs / "beach.png").rename(self.pics / "beach.png")
        self.rw.mark_end()
        self.rw.restore(0, "report.txt")
        self.assertTrue((self.docs / "report.txt").exists() and (self.docs / "final.txt").exists() and (self.pics / "beach.png").exists())

    def test_its_folder_is_a_file_now(self):
        import shutil
        (self.docs / "Trip" / "plan.txt").rename(self.pics / "plan.txt")
        shutil.rmtree(self.docs / "Trip")
        (self.docs / "Trip").write_text("a file with this name")
        self.rw.mark_end()
        self.undone()

    def test_two_files_with_the_same_content_keep_their_names(self):
        (self.docs / "copy.txt").write_text("the report")
        rw = Rewind("t", [str(self.docs), str(self.pics)], store=self.store)
        rw.snapshot("start")
        self.was = tree(self.docs), tree(self.pics)
        (self.docs / "copy.txt").rename(self.pics / "copy.txt")
        (self.docs / "report.txt").rename(self.pics / "report.txt")
        rw.mark_end()
        said = self.undone(rw)
        self.assertIn("moved copy.txt back to copy.txt", said)
        self.nothing_left()

    def test_the_task_tells_undo_what_it_put_in_the_trash(self):
        home = self.base / "home"
        docs = home / "Documents"
        docs.mkdir(parents=True)
        (docs / "old.txt").write_text("old")
        rw = Rewind("u", [str(docs)], store=self.store)
        b = FakeBackend([])
        b.windows = lambda: []
        a = Agent(b, FakeBrain([{"action": "move_files", "files": ["old.txt"], "from": "~/Documents", "to": "~/Trash"}, {"action": "done", "summary": "ok"}]),
                  home=str(home), options=Options(speed="fast"), rewind=rw, allowed_roots=[str(docs)], on_confirm=lambda *x: True)
        a.run("put old.txt from my Documents in the trash")
        self.assertFalse((docs / "old.txt").exists())
        rw.restore(0)
        self.assertEqual((docs / "old.txt").read_text(), "old")
        self.assertEqual((in_trash(), notes()), self.trash)
        self.assertEqual({p.replace("\\", "/") for p in json.loads((rw.store / "binned.json").read_text())}, {str(docs / "old.txt").replace("\\", "/")})


if __name__ == "__main__":
    unittest.main()
