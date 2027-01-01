"""The receipt: what changed is found without a model, an unproved "yes" is not believed, and one change is taken back without touching another."""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tandem import reading  # noqa: E402
from tandem import receipt as R  # noqa: E402

NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def book(path: Path, rows: str, extra: str = "") -> Path:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>')
        z.writestr("xl/workbook.xml", f'<workbook {NS}><sheets><sheet name="A &amp; B" sheetId="1" r:id="rId1"/></sheets><calcPr calcId="1"/></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="t" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {NS}><sheetData>{rows}</sheetData>{extra}</worksheet>')
    return path


class Lines(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.a, self.b = self.d / "a.txt", self.d / "b.txt"

    def write(self, a, b):
        self.a.write_text(a), self.b.write_text(b)
        return R.changes(self.a, self.b)

    def test_a_lost_line_beside_a_wanted_change_stands_alone(self):
        some = self.write("total = 1\nkeep me here\nprint(total)\nend\n", "total = 100\nprint(total)\nend\n")
        self.assertEqual([c.kind for c in some], ["changed", "gone"])
        R.undo(self.a, self.b, some[1])
        self.assertEqual(self.b.read_text(), "total = 100\nkeep me here\nprint(total)\nend\n")

    def test_nothing_changed(self):
        self.assertEqual(self.write("x\n", "x\n"), [])

    def test_no_newline_at_the_end(self):
        some = self.write("a\nb", "a\nc")
        R.undo(self.a, self.b, some[0])
        self.assertEqual(self.b.read_text(), "a\nb")

    def test_a_file_that_changed_since_is_left_alone(self):
        some = self.write("a\nb\nc\n", "a\nB!\nc\n")
        self.b.write_text("new\nnew\nnew\nnew\n")
        with self.assertRaises(R.CannotUndo):
            R.undo(self.a, self.b, some[0])
        self.assertEqual(self.b.read_text(), "new\nnew\nnew\nnew\n")


class Cells(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def test_one_cell_goes_back_and_the_rest_stays(self):
        a = book(self.d / "a.xlsx", '<row r="1"><c r="A1"><v>1</v></c><c r="B1"><v>25</v></c></row><row r="2"><c r="B2"><v>7</v></c></row>')
        b = book(self.d / "b.xlsx", '<row r="1"><c r="A1"><v>4310</v></c><c r="B1"><v>52</v></c></row>', "<!-- kept -->")
        some = R.changes(a, b)
        self.assertEqual([(c.where, c.kind) for c in some], [("A1", "overwritten"), ("B1", "overwritten"), ("B2", "emptied")])
        R.undo(a, b, some[1])
        R.undo(a, b, some[2])
        self.assertEqual(reading.cells(str(b))["A & B"], {1: {0: "4310", 1: "25"}, 2: {1: "7"}})
        with zipfile.ZipFile(b) as z:
            self.assertIn(b"<!-- kept -->", z.read("xl/worksheets/sheet1.xml"))
            self.assertIn(b'fullCalcOnLoad="1"', z.read("xl/workbook.xml"))

    def test_a_new_chart_is_not_passed_over(self):
        row = '<row r="1"><c r="A1"><v>%d</v></c></row>'
        a, b = book(self.d / "a.xlsx", row % 1), book(self.d / "b.xlsx", row % 2)
        with zipfile.ZipFile(b, "a") as z:
            z.writestr("xl/charts/chart1.xml", "<c/>")
        some = R.changes(a, b)
        self.assertEqual([c.where for c in some], ["A1", "charts"])
        with self.assertRaises(R.CannotUndo):
            R.undo(a, b, some[1])

    def test_a_cell_that_others_take_their_formula_from_is_refused(self):
        a = book(self.d / "a.xlsx", '<row r="1"><c r="A1"><v>1</v></c></row><row r="2"><c r="A2"><v>2</v></c></row>')
        b = book(self.d / "b.xlsx", '<row r="1"><c r="A1"><f t="shared" ref="A1:A2" si="0">B1*2</f><v>8</v></c></row><row r="2"><c r="A2"><f t="shared" si="0"/><v>9</v></c></row>')
        was = b.read_bytes()
        only = R.Change("overwritten", "A1", "1", "8", [("A & B", 1, 0)])
        with self.assertRaises(R.CannotUndo):
            R.undo(a, b, only)
        self.assertEqual(b.read_bytes(), was)


class WhoAsked(unittest.TestCase):
    def some(self):
        return [R.Change("overwritten", "B12", "'0'", "'4310'"), R.Change("overwritten", "B7", "'25'", "'52'"), R.Change("gone", "line 3", "'x'", "''")]

    def test_a_yes_needs_words_that_stand_in_the_wish(self):
        said = {"changes": [{"id": 1, "words": "Fix the total", "asked": "yes"}, {"id": 2, "words": "change B7", "asked": "yes"}, {"id": 3, "words": "", "asked": "no"}]}
        got = R.attribute("Please fix the TOTAL in B12.", self.some(), lambda p, s: said)
        self.assertEqual([c.asked for c in got], [R.ASKED, R.UNCLEAR, R.NOT_ASKED])

    def test_what_the_model_forgets_is_not_called_asked_for(self):
        self.assertEqual({c.asked for c in R.attribute("x", self.some(), lambda p, s: {"changes": []})}, {R.UNCLEAR})

    def test_what_nobody_asked_for_comes_first(self):
        some = self.some()
        some[0].asked, some[0].words, some[1].asked = R.ASKED, "total", R.NOT_ASKED
        text = R.shown("fix the total", "s.xlsx", some)
        self.assertLess(text.index("B7"), text.index("B12"))


if __name__ == "__main__":
    unittest.main()
