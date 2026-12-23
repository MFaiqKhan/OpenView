"""Undo must never lose anything, and must say what it could not do. Each test is a way in which it did, found by a review on 22 December 2026."""
import errno
import os
import shutil
import stat
import sys
import tempfile
import time
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fakes import TMP  # noqa: E402  (first: it points trash and data at a temporary folder)
from tandem import files as fileops, osp, pages, rewind, whatchanged as W  # noqa: E402
from tandem.rewind import Gone, Rewind, first_copy, prune  # noqa: E402

LONG_AGO = time.time() - 3600
LINUX = unittest.skipIf(osp.WINDOWS, "not on Windows")


class Base(unittest.TestCase):
    way = None                        # None: the way of this drive

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=TMP)).resolve()
        self.docs, self.store = self.dir / "Documents", self.dir / "store"
        self.docs.mkdir()
        if self.way is not None:
            p = mock.patch.object(rewind, "_shares", lambda *a: self.way)
            p.start()
            self.addCleanup(p.stop)

    def put(self, name, text="x", when=LONG_AGO):
        p = self.docs / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode())
        if when:
            os.utime(p, (when, when))
        return p

    def task(self, does, name="t", **kw):
        rw = Rewind(name, [str(self.docs)], store=self.store, **kw)
        rw.snapshot("tidy up")
        does()
        rw.mark_end()
        return rw

    def here(self):
        return sorted(p.relative_to(self.docs).as_posix() + "/" * (p.is_dir() and not p.is_symlink()) for p in self.docs.rglob("*"))

    def trashed(self):
        d = fileops.trash_dir() / "files"
        return sorted(os.listdir(d)) if d.is_dir() else []


class NoCopyNoUndoTest(Base):
    """The worst one: a copy that was no longer there looked like an empty folder, so everything in Documents was "new" and went to the trash."""
    way = False

    def test_a_copy_that_is_gone_undoes_nothing(self):
        for i in range(5):
            self.put(f"mine{i}.txt")
        rw = self.task(lambda: self.put("mine0.txt", "changed", None))
        before = self.here()
        shutil.rmtree(self.store / "t" / "000")
        for what in (lambda: rw.restore(0), lambda: rw.changes(0), lambda: W.gather(rw), lambda: W.put_back(rw, W.Change("edited", str(self.docs), "mine0.txt"))):
            with self.assertRaises(Gone) as e:
                what()
            self.assertIn("no longer there", str(e.exception))
        self.assertEqual(self.here(), before)

    def test_half_of_a_copy_undoes_nothing(self):
        self.put("a.txt")
        rw = self.task(lambda: None)
        rw.snaps[0]["roots"][0]["unfinished"] = True
        self.assertRaises(Gone, rw.restore, 0)
        self.assertEqual(self.here(), ["a.txt"])

    def test_the_task_that_has_just_ended_keeps_its_copy(self):
        """The copy made at the start was finished later than the task's own, so it looked newer, and the task's own went when space was short."""
        self.put("big", "b" * 1000)
        real, done = rewind.shutil.copy2, []

        def slow(src, dst, **kw):                            # the task starts and ends while the first copy is being made
            real(src, dst, **kw)
            if "start-" in str(dst) and not done:
                done.append(self.task(lambda: self.put("note.txt", "new", None), "20261222-101010"))
        with mock.patch.object(rewind.shutil, "copy2", slow):
            first_copy([str(self.docs)], self.store)
        os.utime(self.store / "20261222-101010/snapshots.json", (1, 1))
        prune(self.store, keep=20, room=10)
        self.assertEqual([p.name for p in self.store.iterdir()], ["20261222-101010"])
        self.assertIn("moved note.txt to the trash (it did not exist before)", done[0].restore(0))
        self.assertEqual(self.here(), ["big"])

    def test_also_the_last_one_that_changed_something(self):
        """"What time is it?" after a task must not cost the task its undo."""
        self.put("big", "b" * 1000)
        self.task(lambda: self.put("note.txt", "new", None), "a")
        for n in "bcd":
            self.put("big", n * 1000, None)
            self.task(lambda: None, n)
            time.sleep(0.002)
        prune(self.store, keep=20, room=10)
        self.assertEqual(sorted(p.name for p in self.store.iterdir()), ["a", "d"])

    def test_a_task_that_is_still_running_keeps_its_copy(self):
        self.put("a.txt")
        rw = Rewind("running", [str(self.docs)], store=self.store)
        rw.snapshot("s")
        time.sleep(0.002)
        self.task(lambda: None, "later")
        prune(self.store, keep=1, days=0, room=0)
        self.assertEqual(rw.changes(0), [])
        rw.snaps[0]["t"] -= 2 * 86400                        # it crashed two days ago
        rewind._note(rw.store / "snapshots.json", rw.snaps)
        prune(self.store, keep=1, days=0, room=0)
        self.assertEqual([p.name for p in self.store.iterdir()], ["later"])

    def test_the_copy_made_at_the_start_belongs_to_no_task(self):
        self.put("a.txt")
        first_copy([str(self.docs)], self.store)
        [name] = os.listdir(self.store)
        self.put("b.txt")
        rw = Rewind.load(name, self.store)
        self.assertRaises(Gone, rw.restore, 0)
        self.assertEqual(self.here(), ["a.txt", "b.txt"])

    def test_a_copy_leaves_under_another_name(self):
        """Half deleted it would look like a whole one with fewer files, and what is missing would be "new"."""
        self.put("a.txt")
        rw, seen = self.task(lambda: None), []
        real = shutil.rmtree
        with mock.patch.object(rewind.shutil, "rmtree", lambda p, *a, **k: (seen.append((Path(p).name, (self.store / "t").exists())), real(p, *a, **k))):
            rw.cleanup()
        self.assertTrue(seen[0][0].startswith(".t-") and not seen[0][1])
        self.assertEqual(os.listdir(self.store), [])

    @LINUX
    def test_what_lies_in_a_folder_nobody_may_write_in_goes_too(self):
        p = self.put("Archive/scan.pdf")
        p.parent.chmod(0o555)
        rw = self.task(lambda: None)
        rw.cleanup()
        self.assertEqual(os.listdir(self.store), [])
        self.assertEqual(stat.S_IMODE(p.parent.stat().st_mode), 0o555)
        p.parent.chmod(0o755)


class LeftOutTest(Base):
    """Files that are not in the copy (too large, not readable): undo took their new place for a new file and put them in the trash."""
    way = False

    def setUp(self):
        super().setUp()
        self.film, _ = self.put("film.mkv", "f" * 5000), self.put("notes.txt", "n")

    def rw(self, does):
        return self.task(does, copy_cap_bytes=1000)

    def test_moved_and_renamed(self):
        (self.docs / "Films").mkdir()
        rw = self.rw(lambda: self.film.rename(self.docs / "Films/The film.mkv"))
        self.assertEqual([c.words() for c in W.gather(rw)], ["moved film.mkv to Documents/Films as The film.mkv"])
        self.assertEqual(rw.restore(0), ["moved Films/The film.mkv back to film.mkv"])
        self.assertEqual(self.here(), ["Films/", "film.mkv", "notes.txt"])

    def test_in_a_new_folder(self):
        def does():
            (self.docs / "Films").mkdir()
            self.film.rename(self.docs / "Films/film.mkv")
        rw = self.rw(does)
        rw.restore(0)
        self.assertEqual(self.here(), ["film.mkv", "notes.txt"])

    def test_in_the_trash(self):
        rw = Rewind("t", [str(self.docs)], store=self.store, copy_cap_bytes=1000)
        rw.snapshot("s")
        rw.binned = {str(self.film): fileops.trash(str(self.film))}
        rw.mark_end()
        [c] = W.gather(Rewind.load("t", self.store))
        self.assertEqual((c.kind, c.lost), ("trashed", False))
        self.assertEqual(Rewind.load("t", self.store).restore(0), ["took film.mkv out of the trash again"])
        self.assertEqual(self.film.read_text(), "f" * 5000)

    def test_overwritten_it_cannot_come_back_and_that_is_said(self):
        rw = self.rw(lambda: self.film.write_text("short"))
        [c] = W.gather(rw)
        self.assertTrue(c.kind == "edited" and c.lost and "too large to be saved" in W.difference(c).note)
        done = rw.restore(0)
        self.assertEqual(done, ["could not put back film.mkv (it was too large to be saved before the task, or could not be read)"])
        self.assertEqual(W.why_left(done), "I could not put back film.mkv: it was too large to be saved before the task, or could not be read.")
        self.assertEqual(self.film.read_text(), "short")

    def test_untouched_it_is_no_change(self):
        rw = self.rw(lambda: self.put("notes.txt", "changed", None))
        self.assertEqual([c["path"] for c in rw.changes(0)], ["notes.txt"])
        self.assertEqual((rw.saved(str(self.film)), rw.saved(str(self.docs / "notes.txt")), rw.saved(str(self.docs / "nothing here")), rw.saved("/elsewhere")), (False, True, True, True))

    @LINUX
    def test_a_folder_that_cannot_be_looked_into(self):
        if os.geteuid() == 0:
            self.skipTest("root sees everything")
        shut = self.docs / "Shut"
        shut.mkdir()
        (shut / "in.txt").write_text("x")
        shut.chmod(0)
        rw = self.rw(lambda: None)
        shut.chmod(0o755)                                   # after the task it can be read again: nothing in it is "new"
        self.assertEqual(rw.changes(0), [])
        self.assertFalse(rw.saved(str(shut / "in.txt")))
        self.assertEqual(rw.restore(0), [])
        self.assertTrue((shut / "in.txt").exists())

    def test_a_path_too_long_for_the_store(self):
        """Windows: one folder deep in node_modules, and no task had a restore point any more."""
        self.put("deep/er/x.txt")
        real = Path.mkdir

        def mkdir(p, *a, **k):
            if p.name == "er" and osp.slashes(str(self.store)) in osp.slashes(str(p)):
                raise OSError(206, "the name is too long")
            return real(p, *a, **k)
        with mock.patch.object(Path, "mkdir", mkdir):
            rw = Rewind("t", [str(self.docs)], store=self.store)
            r = rw.snapshot("s")["roots"][0]
        self.assertIn("deep/er", r["missing"])
        self.assertEqual(rw.changes(0), [])
        self.put("notes.txt", "changed", None)
        rw.mark_end()
        rw.restore(0)
        self.assertEqual((self.docs / "notes.txt").read_text(), "n")
        self.assertTrue((self.docs / "deep/er/x.txt").exists())


class SharedCopyTest(Base):
    """btrfs: what cannot share its data (the disk of a virtual machine) was copied in full before every task, however large."""
    way = True

    def clone(self, src, dst, share="auto"):
        """Stands in for cp --reflink=always: everything but disk.img."""
        if share != "always":
            return self.real(src, dst, share)
        shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns("disk.img"))
        return False

    def setUp(self):
        super().setUp()
        self.real = rewind._clone
        p = mock.patch.object(rewind, "_clone", self.clone)
        p.start()
        self.addCleanup(p.stop)
        self.put("vm/disk.img", "d" * 5000)
        self.put("a.txt")

    def test_up_to_the_limit_it_is_copied_once(self):
        with mock.patch.object(rewind.time, "time", lambda now=time.time: now() + 60):
            r = Rewind("one", [str(self.docs)], store=self.store).snapshot("s")["roots"][0]
            self.assertEqual((r["method"], r["bytes"], r["linked"]), ("reflink", 5000, 0))
            r = Rewind("two", [str(self.docs)], store=self.store).snapshot("s")["roots"][0]
        self.assertEqual((r["bytes"], r["linked"]), (0, 1))

    def test_above_the_limit_it_is_left_out(self):
        rw = self.task(lambda: (self.docs / "vm/disk.img").rename(self.docs / "disk.img"), copy_cap_bytes=1000)
        self.assertEqual(list(rw.snaps[0]["roots"][0]["missing"]), ["vm/disk.img"])
        rw.restore(0)
        self.assertEqual(self.here(), ["a.txt", "vm/", "vm/disk.img"])


class OddThingsTest(Base):
    """One thing that cannot be put back must not keep the others from it, nor end the program."""

    @LINUX
    def test_a_name_that_is_not_utf8(self):
        """An old zip file from Windows holds them."""
        self.put("gone.txt", "mine")
        odd = os.fsencode(self.docs) + b"/Pr\xfcfung.txt"

        def does():
            (self.docs / "gone.txt").unlink()
            with open(odd, "wb") as f:
                f.write(b"exam")
        rw = self.task(does)
        [new, gone] = W.gather(rw)
        self.assertEqual((new.words(), gone.words()), ("made Pr\ufffdfung.txt", "deleted gone.txt"))
        self.assertIn("Pr\ufffdfung.txt", W.as_text([new, gone]).encode().decode())
        done = rw.restore(0)
        self.assertEqual(done, ["moved Pr\ufffdfung.txt to the trash (it did not exist before)", "restored gone.txt"])
        [note] = [x for x in os.listdir(fileops.trash_dir() / "info") if x.startswith("Pr")]
        self.assertIn("/Pr%FCfung.txt", (fileops.trash_dir() / "info" / note).read_text())

    def test_the_user_edits_a_file_that_was_a_folder(self):
        self.put("Notes/a.txt", "a")
        self.put("b.txt", "b")

        def does():
            shutil.rmtree(self.docs / "Notes")
            self.put("Notes", "joined", None)
            (self.docs / "b.txt").unlink()
        rw = self.task(does)
        self.put("Notes", "joined, and my own line", None)
        done = rw.restore(0)
        self.assertIn("left Notes alone (it was changed after the task)", done)
        self.assertEqual(((self.docs / "Notes").read_text(), (self.docs / "b.txt").read_text()), ("joined, and my own line", "b"))

    def test_the_user_puts_a_file_in_a_folder_that_was_a_file(self):
        """It went along into a hidden folder, and undo said "left alone"."""
        self.put("plan", "the plan")

        def does():
            (self.docs / "plan").unlink()
            self.put("plan/part1.txt", "one", None)
        rw = self.task(does)
        self.put("plan/user.txt", "mine", None)
        rw.restore(0)
        self.assertEqual(self.here(), ["plan/", "plan/user.txt"])

    def test_a_folder_that_takes_the_place_of_a_file_and_came_from_elsewhere(self):
        """Found by the random test: the folder went back, and the file that had stood there was forgotten."""
        self.put("Taxes/inner.txt", "in")
        self.put("plan", "the plan")

        def does():
            (self.docs / "plan").unlink()
            (self.docs / "Taxes").rename(self.docs / "plan")
        rw = self.task(does)
        self.assertEqual(sorted(c.words() for c in W.gather(rw)), ["deleted plan", "renamed the folder Taxes to plan"])
        rw.restore(0)
        self.assertEqual((self.here(), (self.docs / "plan").read_text()), (["Taxes/", "Taxes/inner.txt", "plan"], "the plan"))

    def test_a_folder_that_has_to_stay_keeps_what_is_in_it(self):
        """Found by the random test: the user had taken its old place, so it stayed, but the file in it went to the trash."""
        self.put("Taxes/inner.txt", "in")
        self.put("plan", "the plan")

        def does():
            (self.docs / "plan").unlink()
            (self.docs / "Taxes").rename(self.docs / "plan")
        rw = self.task(does)
        self.put("Taxes", "my own file", None)
        done = rw.restore(0)
        self.assertEqual((self.here(), (self.docs / "plan/inner.txt").read_text(), (self.docs / "Taxes").read_text()), (["Taxes", "plan/", "plan/inner.txt"], "in", "my own file"))
        self.assertIn("left plan where it is (something new is in its old place, Taxes)", done)
        self.assertIn("could not put back plan (something else is in its place)", done)

    def test_a_folder_renamed_in_capitals_only(self):
        """On Windows "Taxes" and "taxes" are one folder: what lay in it went to the trash with the new name."""
        self.put("Taxes/inner.txt", "in")
        self.put("IMG_1.JPG", "photo")
        if not (self.docs / "taxes").exists():
            self.skipTest("this drive tells capitals from small letters")

        def does():
            (self.docs / "Taxes").rename(self.docs / "taxes")
            self.put("taxes/new.txt", "new", None)
            (self.docs / "IMG_1.JPG").rename(self.docs / "img_1.jpg")
        rw = self.task(does)
        rw.restore(0)
        self.assertEqual((self.here(), (self.docs / "Taxes/inner.txt").read_text()), (["IMG_1.JPG", "Taxes/", "Taxes/inner.txt"], "in"))
        self.assertTrue(any(x.startswith("new") for x in self.trashed()))

    @LINUX
    def test_folders_nobody_may_write_in(self):
        if os.geteuid() == 0:
            self.skipTest("root may write everywhere")
        for d in ("Archive", "Old"):
            self.put(f"{d}/x.txt", d).parent.chmod(0o555)
        self.put("b.txt", "b")

        def does():
            (self.docs / "Archive").rename(self.docs / "Papers")
            (self.docs / "Old").chmod(0o755)
            shutil.rmtree(self.docs / "Old")
            (self.docs / "b.txt").unlink()
        rw = self.task(does)
        rw.restore(0)
        self.assertEqual(self.here(), ["Archive/", "Archive/x.txt", "Old/", "Old/x.txt", "b.txt"])
        self.assertEqual([stat.S_IMODE((self.docs / d).stat().st_mode) for d in ("Archive", "Old")], [0o555] * 2)
        self.assertEqual(rw.changes(0), [])
        for d in ("Archive", "Old"):
            (self.docs / d).chmod(0o755)

    def test_notes_that_are_damaged(self):
        self.put("a.txt")
        self.task(lambda: self.put("a.txt", "changed", None))
        (self.store / "t/end.json").write_text("")
        with self.assertRaises(Gone) as e:
            Rewind.load("t", self.store).restore(0)
        self.assertIn("damaged", str(e.exception))
        self.assertEqual((self.docs / "a.txt").read_text(), "changed")
        (self.store / "t/snapshots.json").write_text("[")
        self.assertRaises(Gone, Rewind.load, "t", self.store)

    def test_a_full_disk_at_the_end_of_the_task(self):
        self.put("a.txt", "old")
        rw = Rewind("t", [str(self.docs)], store=self.store)
        rw.snapshot("s")
        self.put("a.txt", "new", None)
        real = Path.write_text

        def full(p, *a, **k):
            if "end.json" in p.name:
                real(p, "")
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(p, *a, **k)
        with mock.patch.object(Path, "write_text", full):
            self.assertFalse(rw.mark_end())
        self.assertFalse((self.store / "t/end.json").exists())           # none is better than an empty one
        rw.restore(0)
        self.assertEqual((self.docs / "a.txt").read_text(), "old")

    def test_a_full_disk_during_undo_leaves_the_file_whole(self):
        self.put("film.raw", "old" * 100)
        self.put("b.txt", "b")

        def does():
            self.put("film.raw", "new" * 100, None)
            self.put("b.txt", "changed", None)
        rw, real = self.task(does), rewind._clone

        def clone(src, dst, share="auto"):
            if Path(src).name != "film.raw":
                return real(src, dst, share)
            Path(dst).write_text("ol")
            return False
        with mock.patch.object(rewind, "_clone", clone), mock.patch.object(rewind.shutil, "disk_usage", lambda p: mock.Mock(free=10)):
            done = rw.restore(0)
        self.assertIn("could not put back film.raw (the disk is full)", done)
        self.assertEqual(((self.docs / "film.raw").read_text(), (self.docs / "b.txt").read_text()), ("new" * 100, "b"))
        self.assertEqual(self.here(), ["b.txt", "film.raw"])


class WhichIsWhichTest(Base):
    def test_two_photos_of_the_same_size_and_date(self):
        size = rewind.HASH_LIMIT + 1
        for i, c in ((1, b"A"), (2, b"B")):
            self.put(f"photo{i}.arw", c * size)

        def does():
            (self.docs / "photo1.arw").rename(self.docs / "holiday-2.arw")
            (self.docs / "photo2.arw").rename(self.docs / "holiday-1.arw")
        rw = self.task(does)
        self.assertEqual(sorted(c.words() for c in W.gather(rw)), ["renamed photo1.arw to holiday-2.arw", "renamed photo2.arw to holiday-1.arw"])
        rw.restore(0)
        self.assertEqual([(self.docs / f"photo{i}.arw").read_bytes()[:1] for i in (1, 2)], [b"A", b"B"])

    def test_swapped_they_are_noticed(self):
        size = rewind.HASH_LIMIT + 1
        a, b = self.put("a.arw", b"A" * size), self.put("b.arw", b"B" * size)

        def does():
            a.rename(self.docs / "t")
            b.rename(a)
            (self.docs / "t").rename(b)
        rw = self.task(does)
        self.assertEqual([c["path"] for c in rw.changes(0)], ["a.arw", "b.arw"])
        rw.restore(0)
        self.assertEqual((a.read_bytes()[:1], b.read_bytes()[:1]), (b"A", b"B"))

    def test_the_old_place_of_a_moved_file_was_taken_again(self):
        """The original went to the trash: it "did not exist before" where it was."""
        self.put("statement.pdf", "January")
        (self.docs / "Taxes").mkdir()
        rw = self.task(lambda: (self.docs / "statement.pdf").rename(self.docs / "Taxes/statement.pdf"))
        self.put("statement.pdf", "February", None)
        done = rw.restore(0)
        self.assertIn("left Taxes/statement.pdf where it is (it is what statement.pdf was before you changed it)", done)
        self.assertEqual(((self.docs / "Taxes/statement.pdf").read_text(), (self.docs / "statement.pdf").read_text()), ("January", "February"))
        [c] = [c for c in W.gather(rw) if c.kind == "new"]
        self.assertIn("because there is a new file in its old place", W.back_words(c, done))

    def test_sorted_photos_are_not_read(self):
        """A task that sorts a holiday moves gigabytes; each file was read four times afterwards."""
        for i in range(6):
            self.put(f"photo{i}.jpg", bytes([i]) * (rewind.SMALL + 10), LONG_AGO + i)

        def does():
            for i in range(6):
                (self.docs / f"day{i % 2}").mkdir(exist_ok=True)
                (self.docs / f"photo{i}.jpg").rename(self.docs / f"day{i % 2}/photo{i}.jpg")
        real, read = rewind.hashlib.sha1, []
        with mock.patch.object(rewind.hashlib, "sha1", lambda data=b"": (read.append(len(data)), real(data))[1]):
            rw = self.task(does)
            self.assertEqual(W.tell(W.gather(rw)), "I made 2 folders and moved 6 files to 2 folders.")
            rw.restore(0)
        self.assertLess(max(read, default=0), rewind.SMALL)
        self.assertEqual(self.here(), [f"photo{i}.jpg" for i in range(6)])

    def test_a_new_folder_goes_to_the_trash_as_one_thing(self):
        def does():
            for i in range(30):
                self.put(f"unpacked/d{i % 3}/f{i}.txt", str(i), None)
        rw, before = self.task(does), self.trashed()
        self.assertEqual(rw.restore(0), ["moved unpacked to the trash (it did not exist before)"])
        self.assertEqual([x for x in self.trashed() if x not in before], ["unpacked"])

    def test_lock_files_are_no_changes(self):
        self.put("budget.ods", "1")

        def does():
            self.put("budget.ods", "2", None)
            self.put(".~lock.budget.ods#", "me", None)
            self.put("~$letter.docx", "me", None)
        self.assertEqual(W.tell(W.gather(self.task(does))), "I changed budget.ods.")

    def test_a_group_of_five_hundred(self):
        for i in range(500):
            self.put(f"f{i}.txt", f"text {i}")

        def does():
            (self.docs / "Taxes").mkdir()
            for i in range(500):
                (self.docs / f"f{i}.txt").rename(self.docs / f"Taxes/f{i}.txt")
        rw = self.task(does)
        every = W.gather(rw)
        some = max(W.together(every), key=len)
        self.assertEqual((len(some), W.count(every)), (500, 500))
        done = W.put_back(rw, some, every)
        self.assertEqual((sum(bool(W.stayed(c, done)) for c in some), len(list(self.docs.glob("*.txt")))), (0, 500))


class ShownTest(Base):
    def one(self, name, old, new):
        self.put(name, old)
        return W.difference(next(c for c in W.gather(self.task(lambda: self.put(name, new, None))) if c.path == name))

    def test_a_change_far_down_in_a_table(self):
        rows = [f"{i},{i * 10}" for i in range(1, 3001)]
        new = list(rows)
        new[2899] = "2900,999999"
        self.assertEqual([x.text() for x in self.one("orders.csv", "\n".join(rows), "\n".join(new)).lines], ["[-29000-]{+999999+}"])

    def test_a_change_at_the_end_of_a_long_text(self):
        lines = [f"{i:06d} " + "words " * 35 for i in range(12000)]
        d = self.one("journal.txt", "\n".join(lines), "\n".join([*lines, "the last one"]))
        self.assertEqual([x.text() for x in d.lines if x.changed], ["{+the last one+}"])

    def test_below_what_is_compared_it_is_said(self):
        with mock.patch.object(W, "ROWS", 10), mock.patch.object(W, "LOOK", 1000):
            self.assertIn("The first 10 rows are the same", self.one("a.csv", "1,2\n" * 20, "1,2\n" * 21).note)
        with mock.patch.object(W, "LOOK", 1_000_000):
            self.assertIn("The first 1 MB are the same", self.one("b.txt", "word\n" * 210_000, "word\n" * 210_001).note)

    def test_a_cell_with_several_lines(self):
        d = self.one("a.csv", 'name,note\nSara,"first\nsecond"\n', 'name,note\nSara,"first\nthird"\n')
        self.assertEqual([(x.at, x.text()) for x in d.lines], [("B2", "[-first\nsecond-]{+first\nthird+}")])
        self.assertIn("first ⏎ third", W.as_text([W.Change("edited", str(self.docs), "a.csv", before=self.store / "t/000/root0/a.csv", now=self.docs / "a.csv")]))

    def test_what_cannot_be_compared_does_not_take_the_others_along(self):
        for name, old, new in (("salaries.xlsx", b"PK\x03\x04 with a password", b"PK\x03\x04 with another one"), ("list.csv", 'a,"open\n' + "x,y\n" * 40000, 'b,"open\n' + "x,y\n" * 40000),
                               ("half.ods", b"half", b"half of it"), ("empty.xlsx", b"x", b"")):
            d = self.one(name, old, new)
            self.assertTrue(d.note or d.lines, name)
        if not osp.WINDOWS:
            rw = self.task(lambda: (self.docs / "latest").symlink_to("nowhere.txt"), "links")
            self.assertEqual(W.difference(W.gather(rw)[0]).note, "A link to nowhere.txt.")
            self.assertEqual(W.as_json(W.gather(rw))["items"][0]["note"], "A link to nowhere.txt.")

    def test_one_new_paragraph_is_one_change(self):
        """The paragraphs are numbered for the model; with the numbers every one below the new one had changed."""
        def docx(texts):
            space = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
            p = self.dir / "x.docx"
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("word/document.xml", f"<w:document {space}><w:body>" + "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in texts) + "</w:body></w:document>")
            return p.read_bytes()
        old = [f"This is paragraph {w}." for w in "one two three four five six seven eight".split()]
        d = self.one("letter.docx", docx(old), docx(["A new beginning.", *old]))
        self.assertEqual([x.text() for x in d.lines if x.changed], ["{+A new beginning.+}"])

    def test_the_code_of_a_web_page_whose_words_stayed(self):
        d = self.one("index.html", "<p class='a'>Hello</p>\n", "<p class='b'>Hello</p>\n")
        self.assertIn("{+b+}", " ".join(x.text() for x in d.lines))

    def test_signs_that_steer_a_terminal(self):
        rw = self.task(lambda: self.put("note.txt", "a\x1b]52;c;ZXZpbA==\x07b\u202etxt.exe", None))
        said = W.as_text(W.gather(rw))
        self.assertNotIn("\x1b", said)
        self.assertNotIn("\u202e", said)

    def test_the_reason_is_told_for_the_right_file(self):
        """"left a b alone" was taken for a reason why "a" had stayed."""
        self.put("a", "1")
        self.put("a b", "1")
        rw = self.task(lambda: (self.put("a", "2", None), self.put("a b", "2", None)))
        self.put("a b", "mine", None)
        every = W.gather(rw)
        done = W.put_back(rw, every, every)
        self.assertEqual({c.name: bool(W.stayed(c, done)) for c in every}, {"a": False, "a b": True})


class AskedTest(unittest.TestCase):
    """The session's side: "undo that" says what is so, and nothing it meets ends the program."""

    def session(self):
        from test_offline import FakeBackend, FakeBrain
        from tandem.agent import Options
        from tandem.session import Session
        home = Path(tempfile.mkdtemp(dir=TMP)).resolve()
        (home / "Documents").mkdir()
        s = Session(FakeBackend(), FakeBrain([]), str(home), lambda *a: None, [str(home / "Documents")], Options(speed="fast", done_check=False), log=lambda *a: None)
        said = []
        s.say = lambda text, aloud=None: said.append(text)
        return s, home / "Documents", said

    def ran(self, s, docs, does):
        rw = Rewind(f"asked-{time.time_ns()}", [str(docs)])
        rw.snapshot("s")
        does()
        rw.mark_end()
        s.last_rewind = rw
        self.addCleanup(rw.cleanup)
        return rw

    def test_what_undo_says(self):
        s, docs, said = self.session()
        (docs / "a.txt").write_text("1")
        (docs / "b.txt").write_text("1")
        rw = self.ran(s, docs, lambda: ((docs / "a.txt").write_text("2"), (docs / "b.txt").write_text("2")))
        (docs / "b.txt").write_text("mine")
        s.undo()
        self.assertEqual(said[-1], "1 file put back. I left b.txt as it is: you changed it after the task.")
        s.undo()
        self.assertEqual(said[-1], "I left b.txt as it is: you changed it after the task.")
        rw.cleanup()
        s.undo()
        self.assertEqual(said[-1], "The restore point of that task is no longer there, so I cannot put anything back.")
        s.undo()
        self.assertEqual(said[-1], "There is nothing to undo.")
        self.ran(s, docs, lambda: (docs / "Old").mkdir())
        s.undo()
        self.assertEqual(said[-1], "Undone.")

    def test_other_requests_do_not_wait_for_the_files(self):
        s, docs, said = self.session()
        self.ran(s, docs, lambda: (docs / "a.txt").write_text("2"))
        with mock.patch.object(W, "gather", side_effect=AssertionError("looked at the files")):
            for words in ("open the calculator", "what is the capital of France?", "write a letter to the bank"):
                self.assertFalse(s.about_changes(words))
        self.assertTrue(s.about_changes("put a.txt back"))

    def test_an_error_does_not_end_the_program(self):
        from tandem.voice import Speech
        s, docs, said = self.session()
        with mock.patch.object(s, "undo", side_effect=FileExistsError(17, "File exists")):
            s.events.put(Speech("undo", t=time.time()))
            s.events.put(Speech("eof", t=time.time()))
            s.run()
        self.assertTrue(any(x == "That went wrong: File exists. I am still here." for x in said), said)

    def test_a_count_that_comes_late_is_dropped(self):
        s, docs, said = self.session()
        sent = []
        s.overlay = types.SimpleNamespace(send=lambda **kw: sent.append(kw), close=lambda: None)
        rw = self.ran(s, docs, lambda: (docs / "a.txt").write_text("2"))
        real = W.gather
        with mock.patch.object(W, "gather", lambda rw: (time.sleep(0.1), real(rw))[1]):
            s._offer_undo(rw)
            s._offer_undo(None)
            time.sleep(0.3)
        self.assertEqual(sent[-1], {"can_undo": False, "changes": 0})

    def test_the_phone_shows_no_tick_for_what_stayed(self):
        s, docs, said = self.session()
        self.ran(s, docs, lambda: (docs / "a.txt").write_text("2"))
        self.assertEqual(s.put_back_one(str(docs / "a.txt"))[0], True)
        self.ran(s, docs, lambda: (docs / "a.txt").write_text("3"))
        (docs / "a.txt").write_text("mine")
        self.assertEqual(s.put_back_one(str(docs / "a.txt")), (False, "I left a.txt as it is, because it was changed after the task."))
        s.running = lambda: True
        self.assertEqual(s.put_back_one(str(docs / "a.txt")), (False, "Stop the task first, then put it back."))


class LinksThatActTest(unittest.TestCase):
    def test_by_their_address(self):
        for url in ("https://a.com/unsubscribe.php?u=1", "https://a.com/logout.php", "https://a.com/delete.php?id=3", "https://a.com/cart.php?action=add", "https://a.com/posts/3/delete",
                    "https://a.com/?add-to-cart=12", "https://a.com/cart?remove_item=9", "https://a.com/x.asp?op=order&id=1", "https://a.com/index.php?do=logout"):
            self.assertTrue(pages.why_not("See more", url), url)
        for url in ("https://a.com/wiki/Main?action=edit", "https://a.com/search?address=Main+Street", "https://a.com/remove-stains-from-silk", "https://a.com/news.php?id=4", "https://a.com/orders?mode=list",
                    "https://a.com/addons", "https://a.com/?additional=1"):
            self.assertEqual(pages.why_not("See more", url), "", url)


if __name__ == "__main__":
    unittest.main()
