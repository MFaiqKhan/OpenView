"""Date and time fields of web pages as one field (tandem/datefield.py). The numbers are what Chrome told about such fields on 28 December 2026."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fakes  # noqa: E402, F401

from tandem import datefield as D  # noqa: E402

M, DAY, Y, H, MIN, P, W = (1, 12), (1, 31), (1, 275760), (1, 12), (0, 59), (1, 2), (1, 53)


def parts(*ranges, texts=None, what="date"):
    ps = [D.Part(t, *r) for r, t in zip(ranges, texts or [""] * len(ranges))]
    assert D.name_parts(ps, what)
    return ps


class Dates(unittest.TestCase):
    def test_the_order_and_what_it_holds(self):
        self.assertEqual(D.shape(parts(M, DAY, Y)), "MM/DD/YYYY")
        self.assertEqual(D.shape(parts(DAY, M, Y)), "DD/MM/YYYY")
        self.assertEqual(D.shape(parts(H, MIN, P, what="time")), "hh:mm AM/PM")
        self.assertEqual(D.shape(parts((0, 23), MIN, what="time")), "hh:mm")
        self.assertEqual(D.shape(parts(M, DAY, Y, H, MIN, P, what="datetime-local")), "MM/DD/YYYY hh:mm AM/PM")
        self.assertEqual(D.shape(parts(W, Y, what="week")), "week YYYY")
        self.assertEqual(D.value(parts(M, DAY, Y)), "")
        self.assertEqual(D.value(parts(M, DAY, Y, texts=["04", "23", "2019"])), "04/23/2019")
        self.assertEqual(D.value(parts(M, DAY, Y, texts=["04", "", ""])), "04/DD/YYYY")

    def test_a_date_said_in_any_clear_way(self):
        for text in ("27 February 2027", "2027-02-27", "02/27/2027", "27/02/2027", "Feb 27, 2027", "February 27th 2027", "27.2.2027", "Saturday, 27 Feb 2027"):
            self.assertEqual(D.to_type(text, parts(M, DAY, Y)), ["02", "27", "2027"], text)
            self.assertEqual(D.to_type(text, parts(DAY, M, Y)), ["27", "02", "2027"], text)
        self.assertEqual(D.to_type("03/04/2027", parts(M, DAY, Y)), ["03", "04", "2027"])
        self.assertEqual(D.to_type("03/04/2027", parts(DAY, M, Y)), ["03", "04", "2027"])
        for text in ("", "02", "tomorrow", "27/27/2027", "2027", "0311 9406202", "27 Foo 2027"):
            self.assertIsNone(D.to_type(text, parts(M, DAY, Y)), text)

    def test_times_months_and_weeks(self):
        clock = parts(H, MIN, P, what="time")
        self.assertEqual(D.to_type("18:00", clock), ["06", "00", "PM"])
        self.assertEqual(D.to_type("6 pm", clock), ["06", "00", "PM"])
        self.assertEqual(D.to_type("12:30 am", clock), ["12", "30", "AM"])
        self.assertEqual(D.to_type("00:15", clock), ["12", "15", "AM"])
        self.assertEqual(D.to_type("6:05 PM", parts((0, 23), MIN, what="time")), ["18", "05"])
        self.assertIsNone(D.to_type("25:00", clock))
        both = parts(M, DAY, Y, H, MIN, P, what="datetime-local")
        self.assertEqual(D.to_type("2027-02-27T18:30", both), ["02", "27", "2027", "06", "30", "PM"])
        self.assertEqual(D.to_type("27 February 2027, 9:00", both), ["02", "27", "2027", "09", "00", "AM"])
        self.assertIsNone(D.to_type("27 February 2027", both))
        month = parts(M, Y, what="month")
        for text in ("March 2027", "2027-03", "03/2027"):
            self.assertEqual(D.to_type(text, month), ["03", "2027"], text)
        self.assertEqual(D.to_type("2027-W07", parts(W, Y, what="week")), ["07", "2027"])

    def test_whether_it_arrived(self):
        meant = ["02", "27", "2027"]
        self.assertTrue(D.holds(parts(M, DAY, Y, texts=["02", "27", "2027"]), meant))
        self.assertTrue(D.holds(parts(M, Y, texts=["February", "2027"], what="month"), ["02", "2027"]))
        for texts in (["02", "27", ""], ["27", "02", "2027"], ["02", "27", "0202"], ["March", "27", "2027"]):
            self.assertFalse(D.holds(parts(M, DAY, Y, texts=texts), meant), texts)

    def test_number_fields_that_are_no_date(self):
        self.assertFalse(D.name_parts([D.Part("1", 0, 10)], ""))
        self.assertFalse(D.name_parts([D.Part("", *M), D.Part("", *M)], "date"))
        self.assertFalse(D.name_parts([], "date"))


if __name__ == "__main__":
    unittest.main()
