"""Restore points: what is compared without being read, and copies on drives where two files cannot share their data."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fakes import TMP  # noqa: E402  (first: it points trash and data at a temporary folder)
from tandem import osp, rewind  # noqa: E402
from tandem.rewind import Rewind, first_copy, prune  # noqa: E402

LONG_AGO = time.time() - 3600


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=TMP))
        self.root, self.store = self.dir / "Documents", self.dir / "store"
        self.root.mkdir()

    def put(self, name, text="x", old=True):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        if old:
            os.utime(p, (LONG_AGO, LONG_AGO))
        return p

    def rw(self, name="a", **kw):
        return Rewind(name, [str(self.root)], store=self.store, **kw)

    def ran(self, name, does=lambda: None, **kw):
        """A whole task: its restore point, what it does, and its end."""
        rw = self.rw(name, **kw)
        rw.snapshot("s")
        does()
        rw.mark_end()
        return rw

    def later(self):
        """As if the files had lain there for a while: the system's own note of their last change cannot be set back, so the clock of the test goes forward."""
        return mock.patch.object(rewind.time, "time", lambda now=time.time: now() + 60)

    @staticmethod
    def told(changes):
        return sorted((c["change"], c["path"]) for c in changes)


class NotReadTest(Base):
    def test_only_what_was_touched_is_read(self):
        for i in range(30):
            self.put(f"f{i}.txt", f"text {i}")
        rw, real, read = self.rw(), rewind._fingerprint, []
        with self.later():
            rw.snapshot("s")
        (self.root / "f3.txt").write_text("text X")                                  # as long as before
        with mock.patch.object(rewind, "_fingerprint", lambda p, *more: read.append(Path(p).name) or real(p, *more)), self.later():
            self.assertEqual(self.told(rw.changes(0)), [("modified", "f3.txt")])
            self.assertEqual(set(read), {"f3.txt"} if not osp.WINDOWS else set(read))

    @unittest.skipIf(osp.WINDOWS, "no such note there")
    def test_a_program_that_sets_the_date_back_is_noticed(self):
        """exiftool -P and others keep the date of a file; with the same size nothing else would tell."""
        p = self.put("photo.jpg", "AAAA")
        with self.later():
            rw = self.rw()
            rw.snapshot("s")
        st = p.stat()
        p.write_text("BBBB")
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
        with mock.patch.object(rw, "snaps", [{**rw.snaps[0], "t": time.time()}]):
            self.assertEqual(self.told(rw.changes(0)), [("modified", "photo.jpg")])

    def test_touched_but_the_same_is_no_change(self):
        p = self.put("a.txt")
        rw = self.rw()
        rw.snapshot("s")
        os.utime(p)
        p.write_text("x")
        self.assertEqual(rw.changes(0), [])

    def test_every_kind_of_change(self):
        for n in ("same", "edit", "go", "dir/in", "kind", "mode"):
            self.put(n)
        rw = self.rw()
        rw.snapshot("s")
        (self.root / "edit").write_text("yy")
        (self.root / "go").unlink()
        (self.root / "dir/new").write_text("n")
        (self.root / "newdir").mkdir()
        (self.root / "kind").unlink()
        (self.root / "kind").mkdir()
        want = [("added", "dir/new"), ("added", "newdir/"), ("modified", "edit"), ("removed", "kind"), ("added", "kind/"), ("removed", "go")]
        if not osp.WINDOWS:
            (self.root / "mode").chmod(0o700)
            (self.root / "link").symlink_to("same")
            want += [("modified", "mode"), ("added", "link")]
        self.assertEqual(self.told(rw.changes(0)), sorted(want))
        rw.mark_end(rw.changes(0))
        rw.restore(0)
        self.assertEqual(rw.changes(0), [])
        self.assertTrue((self.root / "kind").is_file())

    def test_the_end_is_not_worked_out_twice(self):
        self.put("a")
        rw = self.rw()
        rw.snapshot("s")
        (self.root / "a").write_text("2")
        ch = rw.changes(0)
        with mock.patch.object(rw, "changes", side_effect=AssertionError("again")):
            rw.mark_end(ch)
        (self.root / "a").write_text("the user's own")                                 # after the task: undo leaves it alone
        self.assertIn("left a alone (it was changed after the task)", rw.restore(0))
        self.assertEqual((self.root / "a").read_text(), "the user's own")


@mock.patch.object(rewind, "_shares", lambda root, store: False)
class RealCopyTest(Base):
    """ext4 and Windows: every task used to copy up to 2 GB of each folder again."""

    def two(self, change=lambda: None, **kw):
        a = self.rw("a", **kw)
        with self.later():
            first = a.snapshot("s")
        change()
        with self.later():
            b = self.rw("b", **kw)
            second = b.snapshot("s")
        return a, first["roots"][0], b, second["roots"][0]

    def inode(self, rw, name):
        return os.lstat(Path(rw.snaps[0]["roots"][0]["path"]) / name).st_ino

    def test_the_second_one_copies_only_what_changed(self):
        self.put("a.txt", "one")
        self.put("dir/b.txt", "two")
        self.put("c.txt", "three")
        a, first, b, second = self.two(lambda: self.put("c.txt", "THREE", old=False))
        self.assertEqual((first["method"], first["bytes"], first["linked"]), ("copy", 11, 0))
        self.assertEqual((second["bytes"], second["linked"]), (5, 2))
        self.assertEqual(self.inode(a, "a.txt"), self.inode(b, "a.txt"))
        self.assertNotEqual(self.inode(a, "c.txt"), self.inode(b, "c.txt"))
        self.assertNotEqual(self.inode(b, "a.txt"), (self.root / "a.txt").stat().st_ino)        # never the user's own file: it may be written in place

    def test_undo_from_a_linked_copy_and_the_older_one_stays_whole(self):
        p = self.put("a.txt", "one")
        a, _, b, _ = self.two()
        with open(p, "r+") as f:                    # in place, as some editors do
            f.write("ONE")
        b.mark_end()
        b.restore(0)
        self.assertEqual(p.read_text(), "one")
        with open(p, "r+") as f:
            f.write("two")
        for rw in (a, b):
            self.assertEqual((Path(rw.snaps[0]["roots"][0]["path"]) / "a.txt").read_text(), "one")

    def test_the_older_one_can_go(self):
        self.put("a.txt", "one")
        a, _, b, _ = self.two()
        a.cleanup()
        self.put("a.txt", "changed", old=False)
        b.restore(0)
        self.assertEqual((self.root / "a.txt").read_text(), "one")

    @unittest.skipIf(osp.WINDOWS, "no such note there")
    def test_a_file_changed_with_its_old_date_is_copied_again(self):
        p = self.put("a.txt", "one")
        a = self.rw("a")
        a.snapshot("s")
        st = p.stat()
        p.write_text("ONE")
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
        b = self.rw("b")
        self.assertEqual(b.snapshot("s")["roots"][0]["linked"], 0)
        self.assertEqual((Path(b.snaps[0]["roots"][0]["path"]) / "a.txt").read_text(), "ONE")

    def test_before_a_step_of_the_same_task(self):
        for i in range(5):
            self.put(f"f{i}", "text")
        rw = self.rw()
        with self.later():
            rw.snapshot("s")
            self.assertEqual(rw.snapshot("before step 2")["roots"][0]["linked"], 5)

    def test_of_a_large_folder_the_biggest_files_are_left_out(self):
        """Until 22 December 2026 a folder above the limit was not saved at all: "I cannot undo what I change in Downloads"."""
        self.put("film.mkv", "f" * 5000)
        self.put("notes.txt", "n")
        self.put("list.txt", "l" * 900)
        rw = self.rw(copy_cap_bytes=1000)
        r = rw.snapshot("s")["roots"][0]
        self.assertEqual((list(r["missing"]), r["bytes"]), (["film.mkv"], 901))
        self.assertEqual(rw.skipped(), [])
        (self.root / "notes.txt").write_text("changed")
        self.assertEqual(self.told(rw.changes(0)), [("modified", "notes.txt")])           # and the film is not taken for new
        rw.restore(0)
        self.assertEqual((self.root / "notes.txt").read_text(), "n")
        self.assertTrue((self.root / "film.mkv").exists())

    def test_a_full_disk(self):
        self.put("a.txt")
        with mock.patch.object(rewind.shutil, "disk_usage", lambda p: mock.Mock(free=1000)):
            r = self.rw().snapshot("s")["roots"][0]
        self.assertEqual((r["method"], r["why"]), ("skipped", "not enough free space on the disk"))

    def test_a_file_that_cannot_be_read_or_linked(self):
        self.put("a.txt")
        self.put("b.txt")
        real = rewind.shutil.copy2

        def copy2(src, dst, **kw):
            if str(src).endswith("a.txt"):
                Path(dst).write_text("ha")                    # half of it was there already
                raise PermissionError(13, "no")
            return real(src, dst, **kw)
        with mock.patch.object(rewind.shutil, "copy2", copy2):
            a = self.rw("a")
            with self.later():
                r = a.snapshot("s")["roots"][0]
        self.assertEqual((list(r["missing"]), self.told(a.changes(0))), (["a.txt"], []))
        self.assertIn("without files that could not be read", r["method"])
        self.assertFalse((Path(r["path"]) / "a.txt").exists())
        with mock.patch.object(rewind.os, "link", side_effect=OSError(31, "too many links")), self.later():
            b = self.rw("b")
            r = b.snapshot("s")["roots"][0]
        self.assertEqual(sorted(p.name for p in Path(r["path"]).iterdir()), ["a.txt", "b.txt"])

    def test_what_is_only_in_the_cloud_is_not_downloaded(self):
        self.put("here.txt")
        self.put("cloud.docx")
        real = rewind._stats

        def stats(root, *more):
            out = real(root, *more)
            if os.path.samefile(root, self.root):
                out["cloud.docx"] = mock.Mock(st_mode=out["cloud.docx"].st_mode, st_size=99, st_mtime_ns=1, st_ctime_ns=1, st_ino=7, st_file_attributes=0x400000 | 0x20)
            return out
        with mock.patch.object(rewind, "_stats", stats), mock.patch.object(rewind.shutil, "copy2", wraps=rewind.shutil.copy2) as copy:
            rw = self.rw()
            self.assertEqual(rw.snapshot("s")["roots"][0]["missing"], {"cloud.docx": [99, 1, 7]})
            self.assertEqual([Path(c.args[0]).name for c in copy.call_args_list], ["here.txt"])
            self.assertEqual(rw.changes(0), [])

    def test_the_first_copy_is_made_when_openview_starts(self):
        self.put("a.txt")
        with self.later():
            self.assertTrue(first_copy([str(self.root), str(self.dir / "nothing here")], self.store))
            self.assertFalse(first_copy([str(self.root)], self.store))                     # there is one already
            r = self.rw("task").snapshot("s")["roots"][0]
        self.assertEqual((r["bytes"], r["linked"]), (0, 1))

    def test_a_task_that_starts_meanwhile_uses_what_is_there(self):
        for i in range(6):
            self.put(f"f{i}", "text")
        real, seen = rewind.shutil.copy2, []

        def copy2(src, dst, **kw):
            real(src, dst, **kw)
            if len(seen) == 0 and "start-" in str(dst) and len(list(Path(dst).parent.iterdir())) == 4:
                seen.append(self.rw("task").snapshot("s")["roots"][0])
        with mock.patch.object(rewind.shutil, "copy2", copy2), self.later():
            first_copy([str(self.root)], self.store)
        self.assertEqual((seen[0]["linked"], seen[0]["bytes"]), (4, 8))

    def test_cleaning_up_counts_a_shared_file_once(self):
        self.put("big", "b" * 1000)
        with self.later():
            for i in range(6):
                self.ran(f"s{i}")
        self.assertEqual(prune(self.store, keep=20, room=1500), 0)                          # six copies, but the bytes are there once
        self.put("big", "c" * 1000, old=False)
        with self.later():
            self.ran("s6")
        self.assertEqual(prune(self.store, keep=20, room=1500), 6)
        self.assertEqual([p.name for p in self.store.iterdir()], ["s6"])


class WhileTheModelThinksTest(unittest.TestCase):
    """The restore point is made at the same time as the first question, but nothing is done before it is there."""

    def run_with(self, snapshot, steps=None):
        from test_offline import FakeBackend, FakeBrain, el
        from tandem.agent import Agent, Options
        done = []

        class RW:
            session, snaps, binned = "s", [{"n": 0}], {}
            def snapshot(self, label): return snapshot(done)
            def skipped(self): return []
            def changes(self, n=0): return []
            def mark_end(self, ch=None): done.append(("end", ch))
        warned, b = [], FakeBackend([el(1, "button", "OK")])
        a = Agent(b, FakeBrain(steps or [{"action": "click", "id": 1}, {"action": "done", "summary": "ok"}]), home=tempfile.mkdtemp(dir=TMP), options=Options(speed="fast"),
                  rewind=RW(), on_say=warned.append)
        return a, b, a.run("do it"), done, warned

    def test_nothing_is_done_before_it_is_there(self):
        from test_offline import FakeBackend
        real, order = FakeBackend.click, []

        def slow(done):
            time.sleep(0.3)
            order.append("saved")
            return {"n": 0, "roots": []}

        def click(self, *a, **k):
            order.append("click")
            return real(self, *a, **k)
        with mock.patch.object(FakeBackend, "click", click):
            a, b, r, done, _ = self.run_with(slow)
        self.assertEqual(order[:2], ["saved", "click"])
        self.assertEqual(done[-1][0], "end")

    def test_when_it_fails_the_user_is_told(self):
        def broken(done):
            raise OSError("disk full")
        a, b, r, done, warned = self.run_with(broken)
        self.assertTrue(any("cannot be undone" in w for w in warned), warned)
        self.assertIsNone(a.rewind)
        self.assertTrue(a.no_undo)
        self.assertNotIn("changes", r)


class TooManyTest(Base):
    def test_a_huge_folder_is_skipped_and_the_others_are_saved(self):
        small = self.dir / "Desktop"
        small.mkdir()
        (small / "a.txt").write_text("before")
        for i in range(6):
            self.put(f"{i}.txt")
        rw = Rewind("t", [str(self.root), str(small)], self.store)
        with mock.patch.object(rewind, "MOST", 5):
            rw.snapshot("start")
        self.assertEqual([Path(r["root"]).name for r in rw.skipped()], ["Documents"])
        self.assertIn("too many files", rw.skipped()[0]["why"])
        self.assertFalse(rw.saved(str(self.root.resolve() / "0.txt")))
        self.assertTrue(rw.saved(str(small.resolve() / "a.txt")))

    def test_at_the_limit_it_is_saved(self):
        for i in range(5):
            self.put(f"{i}.txt")
        rw = Rewind("t", [str(self.root)], self.store)
        with mock.patch.object(rewind, "MOST", 5):
            rw.snapshot("start")
        self.assertEqual(rw.skipped(), [])


@unittest.skipUnless(sys.platform == "darwin", "macOS")
class MacCopiesTest(Base):
    def test_a_copy_of_a_folder_nobody_may_delete_can_be_deleted(self):
        import subprocess
        self.put("sub/a.txt", "mine")
        os.symlink(self.root / "sub", self.root / "link")
        subprocess.run(["chmod", "+a", "everyone deny delete", str(self.root)], check=True)
        self.addCleanup(subprocess.run, ["chmod", "-N", str(self.root)])
        rw = Rewind("t", [str(self.root)], self.store)
        rw.snapshot("start")
        subprocess.run(["chflags", "uchg", str(Path(rw.snaps[0]["roots"][0]["path"]) / "sub" / "a.txt")], check=True)
        rewind._away(rw.store)
        self.assertEqual(list(self.store.iterdir()), [])
        self.assertEqual((self.root / "sub" / "a.txt").read_text(), "mine")

    def test_what_changes_later_is_not_in_the_copy(self):
        f = self.put("sub/a.txt", "before") or self.root / "sub" / "a.txt"
        rw = Rewind("t", [str(self.root)], self.store)
        rw.snapshot("start")
        Path(f).write_text("after")
        self.assertEqual((Path(rw.snaps[0]["roots"][0]["path"]) / "sub" / "a.txt").read_text(), "before")

    def test_only_a_hand_counts_as_the_user(self):
        import Quartz as Q
        from tandem.backends.mac import by_hand
        e = Q.CGEventCreateKeyboardEvent(None, 0, True)
        Q.CGEventSetIntegerValueField(e, Q.kCGEventSourceUnixProcessID, 0)
        self.assertTrue(by_hand(e))
        Q.CGEventSetIntegerValueField(e, Q.kCGEventSourceUnixProcessID, 4242)
        self.assertFalse(by_hand(e))


if __name__ == "__main__":
    unittest.main()
