"""A sorted sheet is told as sorted, and a command with a text of its own (<<EOF) is run to its end."""
import unittest

from tandem.brain import tidy
from tandem.changes import rows_gone, sorted_now
from tandem.elements import Element


def text(rows, first=1):
    return "\n".join(f"row {i}: " + " | ".join(f"{c}={v}" for c, v in zip("ABCDEF", r)) for i, r in enumerate(rows, first)) + "\n[these are the values as stored]"


HEAD = ("Name", "Since", "Points")
ROWS = [("Ann", "2015-07-07", "9"), ("Bo", "2020-03-28", "10"), ("Cy", "2012-01-02", "100"), ("Di", "2018-05-05", "7")]


class SortedNow(unittest.TestCase):
    def test_the_way_it_runs_is_said(self):
        down = sorted(ROWS, key=lambda r: r[1], reverse=True)
        said = sorted_now(text([HEAD, *ROWS]), text([HEAD, *down]))
        self.assertIn("column B runs from '2020-03-28' (row 2) to '2012-01-02' (row 5)", said)
        self.assertIn("the newest date on top", said)
        self.assertIn("the oldest date on top", sorted_now(text([HEAD, *ROWS]), text([HEAD, *down[::-1]])))
        self.assertNotIn("column A", said)

    def test_numbers_are_numbers(self):
        up = sorted(ROWS, key=lambda r: int(r[2]))
        self.assertIn("column C runs from '7' (row 2) to '100' (row 5), the smallest number on top", sorted_now(text([HEAD, *ROWS]), text([HEAD, *up])))

    def test_nothing_else_is_called_sorted(self):
        self.assertEqual(sorted_now(text([HEAD, *ROWS]), text([HEAD, *ROWS])), "")
        self.assertEqual(sorted_now(text([HEAD, *ROWS]), text([HEAD, *ROWS[1:]])), "")                      # a row is gone
        self.assertEqual(sorted_now(text([HEAD, *ROWS]), text([HEAD, *ROWS[:3], ("Di", "2018-05-05", "8")])), "")
        self.assertEqual(sorted_now("", ""), "")
        self.assertEqual(sorted_now(text([HEAD, *ROWS]), text([HEAD, ROWS[1], ROWS[0], *ROWS[2:]])).split(":")[0], "the rows of the sheet are in another order now")

    def test_it_is_told_also_behind_a_dialog(self):
        from tandem.agent import Agent
        a = Agent.__new__(Agent)
        a._sheets = {}
        sheet = lambda rows, win="members.xlsx": [Element(0, "sheet", "Sheet1", (0, 0, 500, 500), "calc", 1, value=text([HEAD, *rows]), win=win)]  # noqa: E731
        history = ["click 'Sort' -> clicked"]
        a._note_order(history, sheet(ROWS))
        a._note_order(history, [])                                       # the sort dialog is in front
        self.assertEqual(history, ["click 'Sort' -> clicked"])
        history.append("click 'OK' -> clicked")
        a._note_order(history, sheet(ROWS[::-1]))
        self.assertIn("IT WORKED: the rows of the sheet are in another order now", history[-1])
        history.append("scroll -> scrolled")
        a._note_order(history, sheet(ROWS[::-1]))
        a._note_order(history, sheet(ROWS, "other.xlsx"))
        self.assertEqual(history[-1], "scroll -> scrolled")


    def test_rows_that_are_gone_are_told(self):
        said = rows_gone(text([HEAD, *ROWS]), text([HEAD, ROWS[0], ROWS[3]]))
        self.assertTrue(said.startswith("2 rows are gone from the sheet: ") and "Bo" in said and "Cy" in said and "3 rows are left" in said, said)
        self.assertEqual(rows_gone(text([HEAD, *ROWS]), text([HEAD, *ROWS])), "")
        self.assertEqual(rows_gone(text([HEAD, *ROWS]), text([HEAD, *ROWS[:3], ("Di", "2018-05-05", "8")])), "")             # a cell was changed
        self.assertEqual(rows_gone(text([HEAD, *ROWS]), text([HEAD, *ROWS[:2]]) + "\n[there is more in this sheet; go there]"), "")     # scrolled


class HereText(unittest.TestCase):
    def test_the_last_line_is_sent(self):
        cmd = "python3 - <<'EOF'\nprint(1)\nEOF"
        self.assertEqual(tidy({"action": "type", "text": cmd})["text"], cmd + "\n")
        self.assertEqual(tidy({"action": "type", "text": cmd + "\n"})["text"], cmd + "\n")

    def test_other_texts_stay_as_they_are(self):
        for t in ("cat <<EOF\nhello", "a << b", "one\ntwo", "x <<EOF\nEOF more"):
            self.assertEqual(tidy({"action": "type", "text": t})["text"], t)


if __name__ == "__main__":
    unittest.main()
