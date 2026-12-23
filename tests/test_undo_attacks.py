"""Undo where names, folders and links changed places (review of 22 and 23 December 2026). Every case: the folder is afterwards as it was before the task."""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from tests import fakes  # noqa: E402,F401  (first: it points the trash and the data folder at a temporary place)
from tandem import files as fileops, rewind, whatchanged as W  # noqa: E402
from tandem.rewind import Rewind  # noqa: E402

BIG, OTHER = b"F" * 5000, b"G" * 6000


def tree(top: Path) -> dict:
    return {p.relative_to(top).as_posix(): "-> " + os.readlink(p) if p.is_symlink() else "folder" if p.is_dir() else p.read_bytes() for p in sorted(top.rglob("*"))}


class UndoCase(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="undo-", dir=fakes.TMP if hasattr(fakes, "TMP") else None))
        self.addCleanup(self.clean)
        clock = mock.patch.object(rewind, "CLOCK", 0.0)              # "these files were written more than three seconds ago"
        clock.start()
        self.addCleanup(clock.stop)

    def clean(self):
        for p in [self.dir, *(p for p in self.dir.rglob("*") if p.is_dir() and not p.is_symlink())]:
            p.chmod(0o700)
        shutil.rmtree(self.dir, ignore_errors=True)

    def start(self, files: dict, way=None, cap=2_000_000_000, when=1_600_000_000):
        """way: True the drive shares blocks (btrfs), False real copies (ext4, NTFS), None as this drive is."""
        self.n = getattr(self, "n", 0) + 1
        self.docs = self.dir / f"c{self.n}/Documents"
        self.docs.mkdir(parents=True)
        for name, what in files.items():
            p = self.docs / name
            p.parent.mkdir(parents=True, exist_ok=True)
            if what is None:
                p.mkdir(exist_ok=True)
            else:
                p.write_bytes(what if isinstance(what, bytes) else what.encode())
                os.utime(p, (when, when))
        time.sleep(0.02)
        self.before, self.store = tree(self.docs), self.dir / f"c{self.n}/store"
        self.rw = Rewind("t", [str(self.docs)], store=self.store, copy_cap_bytes=cap)
        with mock.patch.object(rewind, "_shares", lambda *a: way) if way is not None else mock.MagicMock():
            self.rw.snapshot("the task")
        time.sleep(0.02)
        return self.docs

    def undo(self):
        time.sleep(0.02)
        self.rw.mark_end()
        return self.rw.restore(0)

    def as_before(self):
        said = self.undo()
        self.assertEqual(tree(self.docs), self.before, said)


class NamesTest(UndoCase):
    def test_pictures_that_exchanged_their_names(self):
        for user in (lambda d: os.unlink(d / "1.jpg"), lambda d: (d / "1.jpg").write_text("the cat, brighter")):
            d = self.start({"1.jpg": "the sea", "2.jpg": "the hill", "3.jpg": "the cat"})
            for a, b in (("3", "x"), ("2", "3"), ("1", "2"), ("x", "1")):
                os.rename(d / f"{a}.jpg", d / f"{b}.jpg")
            time.sleep(0.02)
            self.rw.mark_end()
            user(d)                          # the user goes on with one of them, then says "undo that"
            self.rw.restore(0)
            left = tree(d).values()
            self.assertIn(b"the sea", left)
            self.assertIn(b"the hill", left)

    def test_folders_that_exchanged_their_names(self):
        same = {"current/v.txt": "1.0.0 stable", "current/s.ini": "limit = 100", "next/v.txt": "1.0.1 canary", "next/s.ini": "limit = 999"}
        for way in (None, False):
            d = self.start(same, way=way, when=315_532_800)
            for a, b in (("current", "x"), ("next", "current"), ("x", "next")):
                os.rename(d / a, d / b)
            self.assertTrue(self.rw.changes(0))
            self.as_before()
            d = self.start(same, way=way, when=315_532_800)
            os.rename(d / "current", d / "old")
            os.rename(d / "next", d / "current")
            self.as_before()

    def test_originals_too_large_for_the_copy(self):
        def compress(d):
            os.rename(d / "film.mp4", d / "film-original.mp4")
            (d / "film.mp4").write_text("small")

        def rotate(d):
            os.rename(d / "b-1.img", d / "b-2.img")
            os.rename(d / "b.img", d / "b-1.img")

        def swap(d):
            for a, b in (("b", "x"), ("b-1", "b"), ("x", "b-1")):
                os.rename(d / f"{a}.img", d / f"{b}.img")

        def burst(d):
            for i in (1, 2, 3):
                os.rename(d / f"IMG_{i}.raw", d / f"trip-{4 - i}.raw")

        for files, task in (({"film.mp4": BIG}, compress), ({"b.img": BIG, "b-1.img": OTHER}, rotate), ({"b.img": BIG, "b-1.img": OTHER}, swap), ({f"IMG_{i}.raw": bytes([64 + i]) * 5000 for i in (1, 2, 3)}, burst)):
            d = self.start(files, way=False, cap=1000)
            task(d)
            with self.subTest(task.__name__):
                self.as_before()


@unittest.skipIf(os.name == "nt", "links need rights of their own there")
class LinksTest(UndoCase):
    def test_a_link_left_in_the_old_place(self):
        pics = {"Photos/a.jpg": "picture a", "Photos/b.jpg": "picture b", "Archive": None, "note.txt": "n"}
        for more, how in (({}, {}), ({"Photos/film.mp4": BIG}, {"way": False, "cap": 1000})):
            d = self.start({**pics, **more}, **how)
            os.rename(d / "Photos", d / "Archive/Photos")
            os.symlink("Archive/Photos", d / "Photos")
            self.as_before()

    def test_one_file_never_goes_back_through_a_link(self):
        for work in ({"Work/report.txt": "ANOTHER report, never touched"}, {}):
            d = self.start({"Old/report.txt": "the old report", "Old/x.txt": "x", "Work/plan.txt": "p", **work})
            os.rename(d / "Old/report.txt", d / "old report.txt")
            shutil.rmtree(d / "Old")
            os.symlink("Work", d / "Old")
            time.sleep(0.02)
            self.rw.mark_end()
            was = {k: v for k, v in tree(d).items() if k.startswith("Work")}
            every = W.gather(self.rw)
            W.put_back(self.rw, next(x for x in every if x.was), every)
            self.assertEqual({k: v for k, v in tree(d).items() if k.startswith("Work")}, was)

    def test_a_folder_nobody_may_write_in(self):
        for name, files in (("Manual", {"note.txt": "n"}), ("Manual", {"Manual": "my notes about the manual"})):
            d = self.start(files)
            if (d / name).is_file():
                os.unlink(d / name)
            (d / name).mkdir()
            (d / name / "manual.txt").write_text("the manual")
            (d / name).chmod(0o555)
            self.as_before()


class BrokenOffTest(UndoCase):
    CHILD = ("import os, signal, sys\nfrom pathlib import Path\nfrom tests import fakes\nfrom tandem import rewind\nrewind.CLOCK = 0.0\nn, real, kill = [0], os.replace, int(sys.argv[2])\n"
             "def replace(*a):\n    n[0] += 1\n    if n[0] == kill:\n        os.kill(os.getpid(), signal.SIGKILL)\n    return real(*a)\n"
             "os.replace = replace\nrewind.Rewind.load('t', store=Path(sys.argv[1])).restore(0)\n")

    @unittest.skipUnless(hasattr(signal, "SIGKILL"), "Linux")
    def test_killed_in_the_middle_and_started_again(self):
        for kill in (1, 2, 3):
            d = self.start({f"{i}.txt": f"old {i}" for i in range(4)}, way=False)
            for i in range(4):
                (d / f"{i}.txt").write_text(f"changed {i}")
            (d / "new.txt").write_text("new")
            time.sleep(0.02)
            self.rw.mark_end()
            p = subprocess.run([sys.executable, "-W", "ignore", "-c", self.CHILD, str(self.store), str(kill)], cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True)
            self.assertEqual(p.returncode, -signal.SIGKILL, p.stderr[-300:])
            Rewind.load("t", store=self.store).restore(0)
            self.assertEqual(tree(d), self.before, f"killed at its step {kill}")


class FullDriveTest(UndoCase):
    def test_nothing_half_finished_stays_behind(self):
        for do in (fileops.copy, fileops.move):
            for what in ("film.mkv", "Photos") if sys.platform != "win32" else ("film.mkv",):       # there Python copies a folder without the function replaced here
                d = self.start({"film.mkv": BIG, "Photos/1.jpg": "one", "Photos/2.jpg": "two"})
                stick = self.dir / f"c{self.n}/stick"
                stick.mkdir()

                def full(*a, **k):
                    Path(a[1]).write_bytes(b"half")
                    raise OSError(28, "No space left on device")
                with mock.patch.object(shutil, "copy2", full), mock.patch.object(shutil, "copyfile", full), mock.patch.object(os, "rename", side_effect=OSError(18, "Invalid cross-device link")), \
                        self.assertRaises(OSError):
                    do(str(d / what), str(stick / what))
                self.assertEqual(tree(stick), {}, f"{do.__name__} {what}")
                self.assertEqual(tree(d), self.before)


if __name__ == "__main__":
    unittest.main()
