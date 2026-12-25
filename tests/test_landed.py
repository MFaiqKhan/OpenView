"""Where did the text go? Typed without naming a field, it went into another table cell, a search box or the slide's text, and OpenView
said only "typed 2 characters into window ..." (OSWorld run of 25 December 2026: 66 of 360 tasks typed like this at least once)."""
import unittest
from unittest import mock

from tandem import a11y
from tandem.changes import landed
from tandem.elements import Element, fit, popup_place
from tandem.office import Documents


def el(i, role, name="", value="", states=(), **k):
    e = Element(id=i, role=role, name=name, value=value, box=(10, 10 * i, 50, 8), **{"app": "x", "pid": 1, "win": "W", **k})
    e.states = set(states)
    return e


class LandedTest(unittest.TestCase):
    def table(self, *texts):
        out = []
        for i, t in enumerate(texts):
            out += [el(2 * i, "table cell", "ABCD"[i] + "1"), el(2 * i + 1, "paragraph", t)]
        return out

    def test_the_cell_it_went_into_is_named(self):
        self.assertEqual(landed(self.table("Jan", "Feb"), self.table("Sum", "Feb"), "Sum"), "table cell 'A1', which now reads 'Sum'")
        self.assertEqual(landed(self.table("Jan", "Feb"), self.table("Jan", "it’s"), "it's"), "table cell 'B1', which now reads 'it’s'")

    def test_a_search_box_instead_of_the_file(self):
        old = [el(1, "entry", "Search settings"), el(2, "paragraph", "hello")]
        new = [el(1, "entry", "Search settings", '"a.b": true'), el(2, "paragraph", "hello")]
        self.assertEqual(landed(old, new, '"a.b": true'), "entry 'Search settings', which now holds '\"a.b\": true'")

    def test_the_box_not_the_result_that_was_found(self):
        old = [el(1, "entry", "Find", "")]
        new = [el(1, "entry", "Find", "tabs"), el(2, "label", "Wrap tabs"), el(3, "label", "Show tabs")]
        self.assertEqual(landed(old, new, "tabs"), "entry 'Find', which now holds 'tabs'")

    def test_nothing_is_said_when_it_cannot_be_told(self):
        there = [el(1, "paragraph", "Sum")]
        self.assertEqual(landed(there, there, "Sum"), "")                                                       # it stood there before
        self.assertEqual(landed([], [el(1, "paragraph", "Sum 1"), el(2, "paragraph", "Sum 2")], "Sum"), "")      # two places
        self.assertEqual(landed([], [el(1, "paragraph", "cart12")], "T1"), "")                                  # only part of a word
        self.assertEqual(landed([], [el(1, "push button", "Sum")], "Sum"), "")
        self.assertEqual(landed([], [el(1, "paragraph", "x")], "\n"), "")


class Para:
    def __init__(self, text):
        self.text = text


class CellTest(unittest.TestCase):
    """LibreOffice as it behaves: a caret put into another cell is answered with yes and not done; writing a cell directly works."""
    def setUp(self):
        self.cells = {"A1": [Para("Jan")], "B1": [Para("Feb"), Para("cold")]}
        els = [el(1, "document presentation", "D")]
        for name, ps in self.cells.items():
            c = el(len(els) + 1, "table cell", name)
            c.acc = ps
            els.append(c)
            for p in ps:
                e = el(len(els) + 1, "paragraph", p.text)
                e.acc = p
                els.append(e)
        self.d = Documents()
        self.d._elements = {e.id: e for e in els}

        def put(p, text):
            first, *more = text.split("\n")
            p.text = first
            ps = next(x for x in self.cells.values() if p in x)
            ps[ps.index(p) + 1:ps.index(p) + 1] = [Para(t) for t in more]
            return True
        for name, f in (("cell_paragraphs", lambda e: list(e.acc)), ("text_of", lambda p: p.text), ("put_text", put)):
            m = mock.patch.object(a11y, name, f, create=True)
            m.start()
            self.addCleanup(m.stop)

    def write(self, i, text, replace=True):
        e = self.d._elements[i]
        return self.d._type_slide_cell(self.d._slide_cell(e), e, text, replace)

    def texts(self, name):
        return [p.text for p in self.cells[name]]

    def test_whole_cell(self):
        self.assertIn("'A1' now reads 'Sum'", self.write(2, "Sum"))
        self.write(4, "one line")
        self.assertEqual((self.texts("A1"), self.texts("B1")), (["Sum"], ["one line", ""]))

    def test_more_lines_than_before(self):
        self.assertIn("'one / two'", self.write(2, "one\ntwo"))
        self.assertEqual(self.texts("A1"), ["one", "two"])
        self.write(4, "a\nb\nc")
        self.assertEqual(self.texts("B1"), ["a", "b", "c"])

    def test_added_at_the_end_and_one_paragraph_only(self):
        self.write(2, " 2027", replace=False)
        self.write(6, "warm")
        self.assertEqual((self.texts("A1"), self.texts("B1")), (["Jan 2027"], ["Feb", "warm"]))

    def test_only_on_a_slide(self):
        self.assertIs(self.d._slide_cell(self.d._elements[6]), self.d._elements[4])
        self.d._elements[1].role = "document text"
        self.assertIsNone(self.d._slide_cell(self.d._elements[6]))


class FitTest(unittest.TestCase):
    def test_nameless_buttons_go_before_the_cells_of_a_table(self):
        els = [el(i, "toggle button") for i in range(20)] + [el(30 + i, "table cell", f"A{i}") for i in range(20)] + [el(99, "push button", "OK")]
        kept = fit(els, 25)
        self.assertEqual(sum(e.role == "table cell" for e in kept), 20)
        self.assertEqual((len(kept), kept[-1].name), (25, "OK"))
        self.assertEqual(len(fit(els, 50)), 41)        # nothing goes when there is room


class PopupPlaceTest(unittest.TestCase):
    def test_a_menu_with_a_shadow_is_found(self):
        self.assertEqual(popup_place((196, 325), [(900, 10, 311, 581), (176, 357, 182, 311)]), (169, 350))     # as measured in LibreOffice 7
        self.assertEqual(popup_place((226, 296), [(1640, 362, 226, 296), (1700, 370, 216, 286)]), (1640, 362))   # the exact one first
        self.assertIsNone(popup_place((196, 325), [(176, 357, 80, 311), (0, 0, 500, 500)]))


if __name__ == "__main__":
    unittest.main()
