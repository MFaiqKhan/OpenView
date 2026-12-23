"""The phone, the icon and the settings file under bad luck. Each case went wrong on 23 December 2026."""
import json
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from tests.fakes import TMP      # noqa: F401  first: temporary data folders

from tandem import app, launcher, phone
from tandem.overlay import Overlay


def pair():
    """An island without its process, and the phone's mirror of it."""
    ov = object.__new__(Overlay)
    ov.n, ov.answers, ov.watchers = 0, {}, []
    ov.send = lambda **m: None
    return ov, phone.Mirror(ov, phone.Hub())


class QuestionTest(unittest.TestCase):
    def ask(self, ov, m):
        got = []
        t = threading.Thread(target=lambda: got.append(m.confirm("Place order?", 5, yes="Buy it", no="Don't buy")), daemon=True)
        t.start()
        while m.hub.s["question"] is None or ov.n == 0:
            time.sleep(0.002)
        time.sleep(0.01)
        return m.hub.s["question"]["id"], t, got

    def test_the_first_answer_counts(self):
        for first in ("phone", "PC"):
            ov, m = pair()
            qid, t, got = self.ask(ov, m)
            if first == "phone":
                self.assertTrue(m.answer(qid, True))
                ov.answers.setdefault(ov.n, {"id": ov.n, "ok": False, "why": "button"})     # what the reader of the island does
                self.assertFalse(m.answer(qid, False))      # a second phone
            else:
                ov.answers.setdefault(ov.n, {"id": ov.n, "ok": True, "why": "button"})
                self.assertFalse(m.answer(qid, False))
            t.join(3)
            self.assertEqual(got, [True])

    def test_no_session_reuses_the_number_of_a_question(self):
        a = phone.Hub()
        n = a.ask("Delete the draft?", 5)
        time.sleep(0.01)
        b = phone.Hub()
        self.assertGreater(b.ask("Place order?", 5), n)
        self.assertGreater(b.v, a.v)            # so a phone that waits for news after a restart gets them at once


class PageTest(unittest.TestCase):
    page = Path(phone.__file__).with_name("phone_page.html").read_text(encoding="utf-8")

    def test_the_talk_button_stays_while_it_records(self):
        self.assertNotRegex(self.page, r"(?m)^\.rec\{[^}]*display:none")

    def test_a_lost_connection_asks_for_everything_again(self):
        self.assertIn("catch(e){ v = -1;", self.page)


class SettingsTest(unittest.TestCase):
    def test_nonsense_counts_as_the_default(self):
        for text in ("null", "[]", '"a"', "5", "{", json.dumps({"voice_speed": None, "listening": 5, "mode": [], "speak": "yes", "voice": "bf_emma"})):
            app.SETTINGS.parent.mkdir(parents=True, exist_ok=True)
            app.SETTINGS.write_text(text)
            s = app.load()
            self.assertEqual((s["voice_speed"], s["listening"], s["mode"], s["speak"]), (1.05, "quick", "drive", True), text)
            app.start_args(s)
        self.assertEqual(s["voice"], "bf_emma")

    def test_a_save_that_fails_leaves_the_old_ones(self):
        app.save({**app.DEFAULTS, "voice": "bf_emma"})
        with mock.patch.object(Path, "write_text", side_effect=OSError(28, "No space left on device")), self.assertRaises(OSError):
            app.save({**app.DEFAULTS, "voice": "am_adam"})
        self.assertEqual(app.load()["voice"], "bf_emma")

    def test_a_full_disk_does_not_end_the_log(self):
        def full(*_):
            raise OSError(28, "No space left on device")
        log = app._Log(types.SimpleNamespace(write=full, flush=full))
        self.assertEqual(log.write("abc"), 3)
        log.flush()


class NamesTest(unittest.TestCase):
    @unittest.skipIf(launcher.osp.WINDOWS, "systemd only")
    def test_a_dollar_in_a_file_name(self):
        with mock.patch("shutil.which", return_value="/usr/bin/systemd-run"), mock.patch("os.path.exists", return_value=True), \
                mock.patch.dict("os.environ", {"XDG_RUNTIME_DIR": "/run/user/1"}):
            launcher.os.environ.pop("TANDEM_NO_SCOPE", None)
            self.assertEqual(launcher.own_scope(["editor", "costs $5.txt"])[-1], "costs $$5.txt")


if __name__ == "__main__":
    unittest.main()
