"""The installers' parts that can be tested on any system: how the running copy is asked, where a packaged OpenView finds its things, the package's
first start, the release text. (Whole installs: packaging/windows/try_it.py, packaging/linux/try_it.sh.)"""
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tandem import app, input_watch  # noqa: E402

VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


class AskTheRunningCopy(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        for n, v in (("LOG", self.d / "app.log"), ("PID", self.d / "app.pid")):
            p = mock.patch.object(app, n, v)
            p.start()
            self.addCleanup(p.stop)

    def test_a_message_is_read_once(self):
        self.assertEqual(app.asked(), "")
        app.ask_running("show")
        self.assertEqual([app.asked(), app.asked()], ["show", ""])

    def test_an_old_message_does_not_close_a_new_copy(self):
        app.ask_running("quit")                     # nobody took it: that copy crashed
        app._named()
        self.assertEqual(app.asked(), "")

    def test_on_windows_the_running_copy_is_asked_and_not_cut_off(self):
        import signal
        with mock.patch.object(app, "WINDOWS", True), mock.patch.object(app.os, "kill") as kill:
            app._tell_to_end(4711, signal.SIGINT)
            self.assertEqual((app.asked(), kill.called), ("quit", False))
            app._tell_to_end(4711, signal.SIGTERM)          # it did not answer in time
            kill.assert_called_once_with(4711, signal.SIGTERM)

    def test_quit_is_like_the_x_on_the_island(self):
        from tandem import cli
        from tandem.overlay import Overlay
        o, done = Overlay.__new__(Overlay), []
        o.close_asked, o._on_close, o.send = False, lambda: done.append("closed"), lambda **d: done.append(d)
        app.ask_running("show")
        looks = iter([None, lambda: app.ask_running("quit"), None])

        def sleep(_s):
            what = next(looks, StopIteration)
            if what is StopIteration:
                raise SystemExit
            if what:
                what()
        with mock.patch.object(cli.time, "sleep", sleep), self.assertRaises(SystemExit):
            cli.answer_asks(o)
        self.assertEqual(done, [{"show": True}, "closed"])
        self.assertTrue(o.close_asked)


class Packaged(unittest.TestCase):
    def test_the_menu_entry_of_a_package_does_not_name_a_python_that_goes_away(self):
        with mock.patch.object(app, "ROOT", Path("/usr/lib/openview")):
            self.assertIn("Exec=/usr/bin/openview app\n", app.desktop_entry())

    @unittest.skipIf(os.name == "nt", "a Linux helper")
    def test_a_ready_made_keyboard_helper_is_used_instead_of_a_compiler(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        shutil.copytree(input_watch.NATIVE, d / "native")
        made = d / "native/idle_watch"
        made.write_text("#!/bin/sh\n")
        made.chmod(0o755)
        with mock.patch.object(input_watch, "NATIVE", d / "native"):
            self.assertEqual(input_watch.build(), made)


@unittest.skipIf(os.name == "nt", "the Linux package")
class FirstStart(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        self.lib = self.d / "lib"
        (self.lib / "node").mkdir(parents=True)
        shutil.copy(ROOT / "packaging/linux/start.py", self.lib)
        (self.lib / "requirements.txt").write_text("")
        (self.lib / "tandem").mkdir()
        (self.lib / "tandem/__init__.py").write_text("")
        (self.lib / "tandem/cli.py").write_text("import sys; print('OPENVIEW', sys.argv[1:], sys.executable)")
        (self.d / "bin").mkdir()                       # a python3 -m venv that works without the internet, and no npm
        for tool in ("sh", "uname"):
            os.symlink(shutil.which(tool), self.d / "bin" / tool)

    def start(self, *args):
        env = {"HOME": str(self.d), "XDG_DATA_HOME": str(self.d / "data"), "PATH": str(self.d / "bin"), "LANG": "C.UTF-8"}
        return subprocess.run([sys._base_executable, str(self.lib / "start.py"), *args], env=env, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)

    def test_it_prepares_itself_once_and_again_after_an_update(self):
        r = self.start("quit")
        self.assertIn("OPENVIEW ['quit']", r.stdout, r.stderr)
        self.assertIn("Making a place", r.stderr)
        runtime = self.d / "data/tandem/runtime"
        first = [p.name for p in runtime.iterdir()]
        self.assertEqual(len(first), 1)
        r = self.start("settings")
        self.assertEqual((r.stderr, "OPENVIEW ['settings']" in r.stdout), ("", True))
        self.assertIn("OPENVIEW ['app']", self.start().stdout)
        (self.lib / "requirements.txt").write_text("# a new version needs something else\n")
        self.assertIn("Making a place", self.start("quit").stderr)
        now = [p.name for p in runtime.iterdir()]
        self.assertEqual((len(now), now != first), (1, True))              # the old one is gone

    def test_what_was_only_half_made_is_made_anew(self):
        key = f"py{sys.version_info[0]}.{sys.version_info[1]}-" + hashlib.sha256(b"").hexdigest()[:10]
        half = self.d / "data/tandem/runtime" / key
        half.mkdir(parents=True)
        (half / "rest").write_text("x")
        self.assertIn("OPENVIEW", self.start("quit").stdout)
        self.assertFalse((half / "rest").exists())

    def test_a_failure_is_said_and_the_next_start_tries_again(self):
        (self.lib / "requirements.txt").write_text("/nowhere/at-all.whl\n")
        r = self.start("quit")
        self.assertEqual(r.returncode, 1)
        self.assertIn("could not be set up", r.stderr)
        self.assertIn("could not be set up", self.start("quit").stderr)


class ListensLater(unittest.TestCase):
    """The first start over a thin line: 131 MB of listening model must not keep somebody from typing a task."""

    def setUp(self):
        from tandem import cli
        self.cli, self.there, self.fail = cli, threading.Event(), None
        self.listener = mock.Mock()
        self.listener.mic.stopped, self.listener.mic.problem = threading.Event(), ""

        def work():
            self.there.wait(5)
            if self.fail:
                raise self.fail
            return mock.Mock(hear=lambda audio: "heard " + audio)
        self.later = cli.HearsLater(cli.Early(work))

    def wait(self, what):
        t0 = time.time()
        while time.time() - t0 < 5 and not what():
            time.sleep(0.01)
        self.assertTrue(what())

    def test_it_is_ready_before_the_model_is_there(self):
        self.later.begin(self.listener)
        self.later.news("Listening model: 40 of 131 MB")
        self.assertIn("you can type. Listening model: 40", self.listener.mic.problem)
        self.listener.start.assert_not_called()
        self.there.set()
        self.wait(lambda: self.listener.start.called)
        self.assertEqual(self.listener.mic.problem, "")
        self.later.news("late news")
        self.assertEqual(self.listener.mic.problem, "")
        self.assertEqual(self.later.hear("x"), "heard x")

    def test_a_failed_download_is_said(self):
        self.fail = OSError("no network")
        self.later.begin(self.listener)
        self.there.set()
        self.wait(lambda: "did not load" in self.listener.mic.problem)
        self.listener.start.assert_not_called()

    def test_closed_meanwhile_it_does_not_begin_to_listen(self):
        self.later.begin(self.listener)
        self.listener.mic.stopped.set()
        self.there.set()
        self.later.early.t.join(5)
        time.sleep(0.1)
        self.listener.start.assert_not_called()


class Release(unittest.TestCase):
    def test_the_release_text_has_the_changes_and_names_files_that_are_built(self):
        text = subprocess.run([sys.executable, str(ROOT / "packaging/notes.py"), VERSION], capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout
        self.assertIn("## Which file?", text)
        self.assertGreater(len(text.split("## Which file?")[0]), 200)
        built = "".join(p.read_text(encoding="utf-8") for p in (ROOT / ".github/workflows/installers.yml", ROOT / "packaging/linux/build.sh"))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for name in re.findall(r"`(OpenView-[\w.-]+)`", text):
            made = name.replace("apple", "${{ matrix.chip }}").replace("intel", "${{ matrix.chip }}")
            self.assertTrue(name in built or made in built, name)
            self.assertIn(f"/releases/latest/download/{name}", readme)

    def test_the_packages_need_what_the_installer_script_checks_for(self):
        """scripts/install.sh knows the names of the system parts; the packages must not forget one."""
        script = (ROOT / "scripts/install.sh").read_text(encoding="utf-8")
        nfpm = (ROOT / "packaging/linux/nfpm.yaml").read_text(encoding="utf-8")
        for what, part in (("DEB", nfpm.split("  deb:")[1].split("  rpm:")[0]), ("RPM", nfpm.split("  rpm:")[1].split("  archlinux:")[0]), ("ARCH", nfpm.split("  archlinux:")[1])):
            table = re.search(rf"declare -A {what}=\((.*?)\)\n", script, re.S)[1]
            for names in re.findall(r'\[\w+\]=(?:"([^"]+)"|(\S+))', table):
                for name in (names[0] or names[1]).split():
                    if name in ("npm", "xdg-desktop-portal-kde"):
                        continue
                    self.assertIn(name, part, what)


if __name__ == "__main__":
    unittest.main()
