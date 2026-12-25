"""speech.py without the real model: a stand-in says at which moment which piece of a word is heard."""
import hashlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fakes  # noqa: E402,F401  OpenView's own folders point to a temporary one
from tandem import speech  # noqa: E402
from tandem.speech import CALLED, FRAME, SR, Heard, Parakeet, Word, cuts, features, kind_of, tidy  # noqa: E402

U = "\u2581"
VOCAB = ["<unk>", *(U + w for w in "O open v V st St p P c C can contin the mail window down s sc is a".split()),
         "O", "p", "en", "V", "v", "iew", "op", "a", "use", "ont", "in", "ue", "ce", "l", "ance", "roll", "s", ",", ".", "h", "e", "m", "i", "n", "d", "o", "w", "<blk>"]
VOCAB = list(dict.fromkeys(VOCAB))


class StandIn(Parakeet):
    """steps[t] is a list of (piece, how likely). What was said before does not matter to it."""

    def __init__(self, *steps):
        self.words, self.blank, self.steps = VOCAB, len(VOCAB) - 1, steps
        self._no = {w: i for i, w in enumerate(VOCAB)}
        self._begins = np.array([w.startswith(U) or not any(c.isalnum() for c in w) or i == self.blank for i, w in enumerate(VOCAB)])
        self._nothing, self._fresh = np.full((1, 1, 1), -1, np.float32), (self.blank, 0, 0)
        self._after = {(): self._fresh}
        self._ways = {w: [self._pieces(w), self._pieces(w.capitalize())] for w in speech.COMMANDS}
        self.lock = threading.Lock()

    def listen(self, x):
        return np.arange(len(self.steps), dtype=np.float32)[None, None]

    def _step(self, steps, state, words_only=False):
        out = np.full((steps.shape[2], len(VOCAB) + 5), -12.0, np.float32)
        for row, t in zip(out, steps[0, 0].astype(int)):
            here = dict(self.steps[t]) if t >= 0 else {}
            row[self.blank] = np.log(max(1e-6, 1 - sum(here.values())))
            for w, p in here.items():
                row[self._no[w]] = np.log(p)
            row[len(VOCAB) + 1] = 5.0             # every piece takes one step
        return [out] if words_only else [out, state[1], state[2]]


def said(*pieces, sure=0.9):
    """One piece at each step; a number: so many steps of silence; ("▁st", 0.4): how sure."""
    out = []
    for p in pieces:
        out += [[] for _ in range(p)] if isinstance(p, int) else [[p if isinstance(p, tuple) else (p, sure)]]
    return out


NAME = (U + "O", "p", "en", U + "v", "iew")
SOUND = np.zeros(SR, np.float32)


class NameTest(unittest.TestCase):
    def hear(self, *pieces, **kw):
        return StandIn(*said(*pieces, **kw)).hear(SOUND)

    def test_the_name_and_the_words_behind_it(self):
        h = self.hear(2, *NAME, 1, U + "the", U + "mail", ".")
        self.assertEqual(h.text, "OpenView, the mail.")
        self.assertAlmostEqual(h.name, 0.9, places=2)
        self.assertAlmostEqual(h.start, 2 * FRAME / SR)
        self.assertAlmostEqual(h.end, 7 * FRAME / SR)

    def test_what_was_said_before_it_stays_and_its_own_letters_do_not(self):
        h = self.hear(U + "the", U + "mail", ".", 9, *NAME, 1, U + "down")
        self.assertEqual(h.text, "the mail. OpenView, down")
        h = self.hear(U + "the", 9, (U + "O", 0.6), *NAME, 1, U + "down")          # the first letter heard twice
        self.assertEqual(h.text, "the OpenView, down")

    def test_scroll_is_not_read_as_the_end_of_the_name(self):
        steps = said(*NAME) + [[("s", 0.6), (U + "sc", 0.3)]] + said("roll", U + "down")
        self.assertEqual(StandIn(*steps).hear(SOUND).text, "OpenView, scroll down")

    def test_without_the_name(self):
        h = self.hear(U + "open", U + "the", U + "mail")
        self.assertEqual((h.text, h.end), ("open the mail", 0.0))
        self.assertLess(h.name, CALLED)
        self.assertEqual(StandIn(*said(*NAME)).hear(SOUND, name=False).text, "Open view")      # a video: nobody calls

    def test_pieces_too_far_apart_are_no_name(self):
        self.assertEqual(self.hear(U + "O", "p", "en", speech.GAP + 2, U + "v", "iew").end, 0.0)
        self.assertGreater(self.hear(U + "O", "p", "en", speech.GAP - 1, U + "v", "iew").end, 0.0)

    def test_a_faint_name_counts_with_a_control_word_behind_it(self):
        faint = [(w, 0.06) for w in NAME]
        self.assertEqual(self.hear(*faint, U + "the", U + "mail").end, 0.0)
        self.assertEqual(self.hear(*faint, U + "st", "op").text, "OpenView, stop")
        self.assertEqual(self.hear(*[(w, 0.03) for w in NAME], U + "st", "op").end, 0.0)

    def test_a_control_word_that_is_written_as_something_else(self):
        steps = said(*NAME) + [[(U + "p", 0.5), (U + "is", 0.45)], [("a", 0.3), ("in", 0.35)], [("use", 0.45), ("l", 0.5)]]
        self.assertEqual(StandIn(*steps).hear(SOUND).text, "OpenView, pause")
        steps = said(*NAME) + [[(U + "p", 0.5), (U + "is", 0.45)], [("a", 0.3), ("in", 0.65)], [("use", 0.45), ("l", 0.5)]]
        self.assertEqual(StandIn(*steps).hear(SOUND).text, "OpenView, pinl")                   # the written word is surer
        steps = said(*NAME, U + "the", U + "mail") + said(U + "st", "op")                      # further on it is part of the sentence
        self.assertEqual(StandIn(*steps).hear(SOUND).text, "OpenView, the mail stop")
        self.assertEqual(StandIn(*said(*NAME, U + "st", "op", ".")).hear(SOUND).text, "OpenView, stop.")

    def test_what_stands_behind_a_corrected_control_word_stays(self):
        wrong = [[(U + "p", 0.5), (U + "is", 0.45)], [("a", 0.3), ("in", 0.35)], [("use", 0.45), ("l", 0.5)]]
        self.assertEqual(StandIn(*said(*NAME), *wrong, *said(U + "the", U + "mail")).hear(SOUND).text, "OpenView, pause the mail")

    def test_how_sure(self):
        h = StandIn(*said(U + "st", "op", 9, *NAME, (U + "st", 0.8), ("op", 0.7), U + "the")).hear(SOUND)
        self.assertAlmostEqual(h.sure("stop"), 0.7, places=2)                                 # the one behind the name, its least sure piece
        self.assertIsNone(h.sure("mail"))
        self.assertAlmostEqual(self.hear(U + "st", ("op", 0.5)).sure("stop"), 0.5, places=2)

    def test_hardly_any_sound(self):
        self.assertEqual(StandIn().hear(np.zeros(10, np.float32)), Heard())
        self.assertEqual(StandIn().hear(SOUND).text, "")


class LongTest(unittest.TestCase):
    def test_it_is_cut_where_it_is_quiet(self):
        x = np.full(60 * SR, 0.2, np.float32)
        x[int(21.5 * SR):int(21.8 * SR)] = 0.0
        parts = cuts(x)
        self.assertEqual((parts[0][0], parts[-1][1]), (0, len(x)))
        self.assertTrue(all(b == c for (_, b), (c, _) in zip(parts, parts[1:])))
        self.assertTrue(21.5 < parts[0][1] / SR < 21.8)
        self.assertLessEqual(max(b - a for a, b in parts), speech.MOST * SR)
        self.assertEqual(cuts(np.zeros(5 * SR, np.float32)), [(0, 5 * SR)])

    def test_the_words_of_all_parts_with_their_times(self):
        class Two(StandIn):
            def listen(self, x):
                self.steps = said(U + "the", U + "mail") if not getattr(self, "asked", 0) else said(2, *NAME, 1, U + "down")
                self.asked = 1
                return super().listen(x)
        x = np.full(30 * SR, 0.2, np.float32)
        x[20 * SR:int(20.3 * SR)] = 0.0
        h = Two().hear(x)
        self.assertEqual(h.text, "the mail OpenView, down")
        self.assertAlmostEqual(h.start, 20.1, delta=0.4)
        self.assertGreater(h.words[-1].at, 20)
        self.assertLess(h.words[1].at, 1)


class FeaturesTest(unittest.TestCase):
    def test_as_nemo_makes_them(self):
        """Compared with NVIDIA's own on 22 December 2026 (largest difference 1e-4); these are the values of that day."""
        t = np.arange(SR // 2) / SR
        x = (0.3 * np.sin(2 * np.pi * (200 + 1500 * t) * t) * (1 + np.sin(9 * t))).astype(np.float32)
        f, n = features(x, speech.bank(80))
        self.assertEqual((f.shape, int(n[0])), ((1, 80, 51), 50))
        np.testing.assert_allclose(f[0, [0, 10, 40, 79], 25], KNOWN, atol=2e-3)
        self.assertTrue(np.all(f[0, :, 50] == 0))
        self.assertAlmostEqual(float(f[0, 7, :50].mean()), 0, places=4)


KNOWN = [-0.4166, -0.494, -0.5299, -0.1586]


class FilesTest(unittest.TestCase):
    def fetch(self, content, sha):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"TANDEM_MODELS": d}), \
                mock.patch.dict(speech.KINDS, {"quick": speech.Kind("a/b", "1", 1, {"vocab.txt": sha})}), \
                mock.patch.object(speech.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(content)):
            try:
                speech.fetch("quick", log=lambda t: None, waits=(0, 0))
                return speech.ready("quick"), os.listdir(speech.folder("quick"))
            except RuntimeError as e:
                return str(e), os.listdir(speech.folder("quick"))

    def test_only_the_tested_file_is_kept(self):
        good = hashlib.sha256(b"words").hexdigest()
        self.assertEqual(self.fetch(b"words", good), (True, ["vocab.txt"]))
        what, left = self.fetch(b"something else", good)
        self.assertIn("not the file that was expected", what)
        self.assertEqual(left, [])

    def tries(self, *answers):
        """Each answer is what one try gets: bytes, or the error it ends with. Returns (tries used, how it ended, files left)."""
        used, answers = [], list(answers)

        class Breaks(io.BytesIO):
            def read(self, n=-1):
                raise ConnectionResetError("reset")

        def urlopen(url, timeout):
            used.append(url)
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return Breaks() if a is None else io.BytesIO(a)
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"TANDEM_MODELS": d}), \
                mock.patch.dict(speech.KINDS, {"quick": speech.Kind("a/b", "1", 1, {"vocab.txt": hashlib.sha256(b"words").hexdigest()})}), \
                mock.patch.object(speech.urllib.request, "urlopen", urlopen):
            try:
                speech.fetch("quick", log=lambda t: None, waits=(0, 0))
                end = "ready"
            except Exception as e:  # noqa: BLE001
                end = type(e).__name__
            return len(used), end, os.listdir(speech.folder("quick"))

    def test_a_connection_that_breaks_off_is_tried_again(self):
        gone = lambda code: speech.urllib.error.HTTPError("u", code, "", {}, None)
        self.assertEqual(self.tries(TimeoutError(), b"words"), (2, "ready", ["vocab.txt"]))
        self.assertEqual(self.tries(None, b"wor", b"words"), (3, "ready", ["vocab.txt"]))        # in the middle; a part of the file
        self.assertEqual(self.tries(gone(503), b"words"), (2, "ready", ["vocab.txt"]))
        self.assertEqual(self.tries(TimeoutError(), TimeoutError(), TimeoutError()), (3, "TimeoutError", []))
        self.assertEqual(self.tries(gone(404)), (1, "HTTPError", []))        # trying again does not help

    def test_old_settings_name_a_whisper_model(self):
        self.assertEqual([kind_of(n) for n in ("quick", "exact", "base.en", "small.en", "tiny.en", "", None)],
                         ["quick", "exact", "quick", "exact", "quick", "quick", "quick"])


class TidyTest(unittest.TestCase):
    SAME = ["Set the price to twelve fifty dollars.", "Scroll down three times.", "The other one, please.", "a twenty second timer", "a hundred files",
            "twenty four seven", "one by one", "Stop. It is done.", "He said hello. Come in.", "two and three", "seven thirty", "oh no", "twenty and thirty",
            "one two", "room twelve oh five", "one point", "someone", "Type often.", ""]
    WRITTEN = {"Write forty two in cell B three.": "Write 42 in cell B3.", "Set a timer for twenty five minutes.": "Set a timer for 25 minutes.",
               "Twenty-five minutes": "25 minutes", "Open the old report. txt": "Open the old report.txt", "go to example. com": "go to example.com",
               "go to github dot com slash OpenView": "go to github.com/OpenView", "nineteen eighty four": "1984", "in twenty twenty seven": "in 2027",
               "one hundred and five files": "105 files", "two thousand twenty six": "2026", "twenty five thousand rupees": "25000 rupees", "page three": "page 3",
               "Version two point five": "Version 2.5", "three point one four": "3.14", "call five five five one two three four": "call 5551234",
               "the twenty first of March": "the 21st of March", "raise it to eighty percent": "raise it to 80 percent", "ten files and twelve folders": "10 files and 12 folders",
               "select cells A one to C five": "select cells A1 to C5", "one hundred": "100", "zero point five": "0.5", "save it as notes dot docx.": "save it as notes.docx.",
               "nine hundred ninety nine thousand nine hundred ninety nine": "999999", "thirty seconds": "30 seconds"}

    def test_numbers_and_names_of_files(self):
        for t in self.SAME:
            self.assertEqual(tidy(t), t)
        for t, want in self.WRITTEN.items():
            self.assertEqual(tidy(t), want)

    def test_it_changes_nothing_the_second_time(self):
        for t in [*self.SAME, *self.WRITTEN]:
            self.assertEqual(tidy(tidy(t)), tidy(t))


class PrivacyTest(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("onnxruntime"), "onnxruntime is not installed")
    def test_the_speech_library_reports_nothing_about_this_computer(self):
        """Left alone, onnxruntime sends the kind of computer, the program's path and a device number to Microsoft (found on 22 December 2026)."""
        with tempfile.TemporaryDirectory() as home:
            env = {k: v for k, v in os.environ.items() if k != "ORT_DISABLE_TELEMETRY"}
            env.update(HOME=home, USERPROFILE=home, LOCALAPPDATA=home, XDG_CACHE_HOME=home + "/.cache")
            subprocess.run([sys.executable, "-W", "ignore", "-c", "import tandem, onnxruntime"], cwd=Path(__file__).resolve().parent.parent, env=env, check=True, timeout=60)
            self.assertEqual([str(f) for f in Path(home).rglob("*") if f.is_file()], [])


if __name__ == "__main__":
    unittest.main()
