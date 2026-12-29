"""Where a sheet ends, where typed text went, what a box is for, tab stops, and output that nobody computed."""
from __future__ import annotations

import sys
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.fakes import el  # noqa: E402  (first: it points the data folder somewhere else)
from tandem import a11y, looks, sheets  # noqa: E402
from tandem.changes import landed  # noqa: E402
from tandem.hands import OUTPUT_OF, Hands  # noqa: E402

W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
DONE = {"action": "done", "summary": "x"}


def table(filled, rows=1048576):
    asked = []

    def cell(t, r, c):
        asked.append((r, c))
        return "x" if filled(r, c) else ""
    e = mock.Mock()
    e.acc.get_table_iface.return_value.get_n_rows.return_value = rows
    return e, cell, asked


@unittest.skipUnless(sys.platform.startswith("linux"), "how Linux programs tell their cells")
class LastRowTest(unittest.TestCase):
    def last(self, filled, seen, **kw):
        from tandem import a11y_linux
        e, cell, asked = table(filled)
        with mock.patch.object(a11y_linux, "_cell", cell):
            return a11y_linux.last_row(e, {(r, c): "x" for r in range(seen) for c in range(3)}, 5, **kw), len(asked)

    def test_the_end_is_found_exactly(self):
        for n in (101, 102, 164, 165, 1000, 2001, 65537, 400000, 1048576):
            for gap in (0, 1, 2):          # up to two empty rows in between do not end it
                with self.subTest(n=n, gap=gap):
                    got, asked = self.last(lambda r, c: r < n and (gap == 0 or r % 7 >= gap or r == n - 1), 100)
                    self.assertEqual(got, n - 1)
                    self.assertLess(asked, 500)

    def test_a_first_column_with_holes(self):
        self.assertEqual(self.last(lambda r, c: r < 3000 and c == 2, 100)[0], 2999)

    def test_out_of_time_is_no_answer(self):
        from tandem import a11y_linux
        e, _, _ = table(lambda r, c: True)
        with mock.patch.object(a11y_linux, "_cell", lambda *a: time.sleep(0.02) or "x"):
            self.assertIsNone(a11y_linux.last_row(e, {(0, 0): "x"}, 0.05))
        self.assertIsNone(a11y_linux.last_row(e, {}))


class LongSheetTest(unittest.TestCase):
    GRID = {(r, c): f"v{r}" for r in list(range(100)) + list(range(1060, 1090)) for c in range(7)}

    def agent(self, script, goal="make a pivot table", whole=False, last=2000):
        got = {"read_sheet": lambda e: (dict(self.GRID), whole), "last_row": lambda e, cells: last, "name_box": lambda pids, known=None: object()}
        from tests.test_offline import run
        with mock.patch.multiple(a11y, create=True, **got):
            return run(script, els=[el(1, "sheet", "Sheet1", box=(0, 60, 640, 300))], goal=goal, confirm=lambda d, act: False)

    def test_it_is_told_where_the_sheet_ends(self):
        _, _, brain, _ = self.agent([DONE])
        self.assertIn("The sheet goes on to row 2001: all its data is A1:G2001", brain.seen[0])
        _, _, brain, _ = self.agent([DONE], whole=True)
        self.assertNotIn("goes on to row", brain.seen[0])
        _, _, brain, _ = self.agent([DONE], last=None)
        self.assertIn("there is more in this sheet", brain.seen[0])

    def test_a_range_that_stops_in_the_middle(self):
        for ref, said in (("A1:G1090", True), ("$Sheet1.$A$1:$G$1090", True), ("A2:A1090", True), ("A1:G2001", False), ("A1:G1", False), ("A1:G9", False),
                          ("A500:G1090", False), ("K1:M1090", False), ("$Other.$A$1:$G$1090", False)):
            with self.subTest(ref=ref):
                _, _, brain, _ = self.agent([{"action": "select_cells", "range": ref}, DONE])
                self.assertEqual("stops at row 1090, but the data of this sheet goes on to row 2001" in brain.seen[1], said, brain.seen[1][-900:])

    def test_the_users_own_number_is_not_questioned(self):
        _, _, brain, _ = self.agent([{"action": "select_cells", "range": "A1:G1090"}, DONE], goal="select the rows 1 to 1090")
        self.assertNotIn("stops at row", brain.seen[1])

    def test_rows_that_were_not_read_are_not_counted_as_alike(self):
        said = sheets.table_text({k: v * 30 for k, v in self.GRID.items()}, 4000)
        self.assertNotIn("more rows like these", said)
        self.assertRegex(said, r"\[\.\.\. row \d+ to row 10\d\d are left out here")
        self.assertIn("more rows like these", sheets.table_text({(r, 0): "word " * 20 for r in range(300)}, 4000))


class WholeSheetTest(unittest.TestCase):
    def test_typing_into_the_sheet_goes_into_the_selected_cell(self):
        els = [el(1, "sheet", "Sheet1", box=(0, 60, 640, 300)), el(2, "text", "", box=(5, 30, 60, 20), value="B3")]
        for e in els:
            e.layer = 1
        from tests.test_offline import run
        got = {"read_sheet": lambda e: ({(0, 0): "a"}, True), "name_box": lambda pids, known=None: object(), "read_value": lambda e: "B3"}
        from tandem.agent import Agent
        with mock.patch.multiple(a11y, create=True, **got), mock.patch.object(Agent, "_in_browser", lambda self: False):
            _, b, brain, _ = run([{"action": "type", "id": 1, "text": "Total", "replace": True}, DONE], els=els, goal="write Total")
            self.assertIn("into the cell B3", brain.seen[1])
            self.assertNotIn("ctrl+a", str(b.did))
            self.assertIn(("type", "Total"), b.did)
            _, _, brain, _ = run([{"action": "type", "id": 1, "text": "Total"}, DONE], els=els[:1], goal="write Total")
            self.assertIn("NOT typed: this is the whole sheet", brain.seen[1])


class LongTextTest(unittest.TestCase):
    def test_a_long_text_is_found_where_it_stands(self):
        text = "Remember to thank everybody for coming and then explain why the second experiment failed"
        for t in (text, text[:60], text[:61], "Speak slowly here and wait for the questions from the front rowsand", "x" * 90, "寒" * 80):
            with self.subTest(t=t):
                self.assertIn("speaker notes", landed([], [el(1, "shape", "PlaceHolder 3 (speaker notes)", value=t)], t))
        self.assertEqual(landed([], [el(1, "shape", "Box", value="Remember to thank nobody")], text), "")


@unittest.skipUnless(sys.platform.startswith("linux"), "LibreOffice through the desktop's accessibility bus")
class BoxKindTest(unittest.TestCase):
    def test_what_a_nameless_box_is_for(self):
        from tandem.a11y_linux import _box_kind
        acc = mock.Mock()
        for style, said in (("Notes", "speaker notes"), ("Page", "not a text box"), ("Number", "slide number"), ("Title", "title")):
            acc.get_attributes.return_value = {"style": style}
            self.assertIn(said, _box_kind(acc, "PlaceHolder 3"))
        self.assertEqual(_box_kind(acc, "Title 1"), "")
        acc.get_attributes.side_effect = RuntimeError
        self.assertEqual(_box_kind(acc, "PlaceHolder 3"), "")


class TabStopsTest(unittest.TestCase):
    def test_word(self):
        p = lambda tabs: looks.Pages._par(ET.fromstring(f"<w:pPr {W_NS}>{tabs}</w:pPr>"))  # noqa: E731
        self.assertEqual(p('<w:tabs><w:tab w:val="clear" w:pos="709"/><w:tab w:val="right" w:pos="9072"/></w:tabs>')["tabs"], "tab stop: right at 16 cm")
        self.assertEqual(p('<w:tabs><w:tab w:val="left" w:pos="567"/><w:tab w:val="end" w:pos="9072"/></w:tabs>')["tabs"], "tab stops: left at 1 cm, right at 16 cm")
        self.assertEqual(p('<w:tabs><w:tab w:val="clear" w:pos="709"/></w:tabs>')["tabs"], "")
        self.assertNotIn("tabs", p(""))

    def test_writer(self):
        s = "urn:oasis:names:tc:opendocument:xmlns:style:1.0"
        x = ET.fromstring(f'<s:p xmlns:s="{s}"><s:tab-stops><s:tab-stop s:position="6.2992in" s:type="right"/><s:tab-stop s:position="2cm"/></s:tab-stops></s:p>')
        self.assertEqual(looks.Open._par(x)["tabs"], "tab stops: right at 16 cm, left at 2 cm")


class NobodyRanItTest(unittest.TestCase):
    def test_which_goals_ask_for_output(self):
        for goal in ("Run main.py and save the output to res.txt", "Fix the script and write what it prints into log.txt, then run it", "save the results of the program in out.txt, run it first"):
            self.assertTrue(OUTPUT_OF.search(goal), goal)
        for goal in ("Write a note about the results of the match", "Create a python script that sorts a list", "Save the file as pdf", "Write a letter to the running club about the program"):
            self.assertFalse(OUTPUT_OF.search(goal), goal)

    def test_said_once_and_not_after_a_command(self):
        h = mock.Mock(_ran_one=False, _told_run=False)
        h.ledger.text = "Run main.py and save the output to res.txt"
        self.assertFalse(Hands._not_run(h, "/x/main.py"))
        self.assertTrue(Hands._not_run(h, "/x/res.txt"))
        self.assertFalse(Hands._not_run(h, "/x/res.txt"))
        h._told_run, h._ran_one = False, True
        self.assertFalse(Hands._not_run(h, "/x/res.txt"))

    def test_in_a_task(self):
        from tests.test_offline import run
        w = {"action": "write_file", "path": "~/res.txt", "text": "42"}
        _, _, brain, _ = run([w, w, DONE], goal="Run main.py and save the output to ~/res.txt")
        self.assertIn("NOT written yet: GOAL asks for what a program puts out", brain.seen[1])
        self.assertNotIn("NOT written yet", brain.seen[2].split("HISTORY")[-1].splitlines()[-1])


if __name__ == "__main__":
    unittest.main()
