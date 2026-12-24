"""A web editor (X's post box) that takes letters in slowly and reports an empty line as two."""
import unittest

from tandem.agent import _lines, _settled

TEXT = "Speed. My part:\n\na click lands in 28 ms\nThe model is the slow part."


class WebEditorTest(unittest.TestCase):
    def test_an_empty_line_reported_twice_is_the_same_text(self):
        self.assertEqual(_lines(TEXT.replace("\n\n", "\n\n\n")), _lines(TEXT))

    def test_a_missing_or_doubled_line_is_not_the_same_text(self):
        self.assertNotEqual(_lines(TEXT + "\n" + TEXT), _lines(TEXT))
        self.assertNotEqual(_lines(TEXT.replace("28", "82")), _lines(TEXT))
        self.assertNotEqual(_lines(TEXT.replace("\n\na click", " a click")), _lines(TEXT))

    def test_it_waits_until_the_letters_have_arrived(self):
        got = iter([TEXT[:2], TEXT[:9], TEXT[:9], TEXT[:30]])
        self.assertEqual(_settled(lambda: next(got, TEXT), TEXT), TEXT)

    def test_it_gives_up_on_a_box_that_stays_wrong(self):
        self.assertEqual(_settled(lambda: "Sp", TEXT), "Sp")


if __name__ == "__main__":
    unittest.main()
