"""A paragraph of a web page is read with the words of its links, and its pieces are not listed once more. The end of an Excel sheet is its last filled row."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from tandem.elements import Element, repeats
from tandem.reading import read


class Thing:
    def __init__(self, role, *parts):
        self.role, self.kids = role, [p for p in parts if not isinstance(p, str)]
        self.text = "".join(p if isinstance(p, str) else "\ufffc" for p in parts)

    display = "block"
    get_attributes = lambda self: {"display": self.display}  # noqa: E731
    get_role_name = lambda self: self.role  # noqa: E731
    get_name = lambda self: ""  # noqa: E731
    get_child_at_index = lambda self, i: self.kids[i] if i < len(self.kids) else None  # noqa: E731
    get_text_iface = lambda self: self  # noqa: E731
    get_child_count = lambda self: len(self.kids)  # noqa: E731
    get_character_count = lambda self: len(self.text)  # noqa: E731


class RunningText(unittest.TestCase):
    def test_links_are_in_their_places(self):
        try:
            from tandem import a11y_linux as x
        except Exception as e:  # noqa: BLE001
            self.skipTest(repr(e))
        old, x._between = x._between, lambda t, a, b: t.text[a:b]
        try:
            p = Thing("paragraph", "The ", Thing("static", "heron"), " is a ", Thing("link", "wading ", Thing("mark", "bird")), " of the ", Thing("push button", "Edit"),
                      Thing("section", "a box"), "banks.", Thing("superscript", Thing("link", "[1]")))
            self.assertEqual(x._running_text(p), "The heron is a wading bird of the banks.[1]")
            self.assertEqual(x._running_text(p, 9), "The heron")
            chrome = Thing("paragraph", "The ", Thing("link", "heron"), " is a ", Thing("link", "bird"), ".")        # plain words are parts there, too
            a, b = chrome.kids
            chrome.kids = [Thing("static", "The "), a, Thing("static", " is a "), b, Thing("static", ".")]
            self.assertEqual(x._running_text(chrome), "The heron is a bird.")
            self.assertEqual(x._flat(chrome, chrome.text), "The heron is a bird.")
            latin = Thing("section", "Ardea")
            latin.display = "inline"
            self.assertEqual(x._running_text(Thing("paragraph", "The (", latin, ") is", Thing("section", "a box"), ".")), "The (Ardea) is .")
            em = Thing("list item", "Pay ", Thing("static", "nothing"), " today")
            em.kids = [Thing("static", "Pay "), em.kids[0], Thing("static", " today")]
            self.assertEqual(x._running_text(em), "Pay nothing today")
        finally:
            x._between = old

    def test_the_pieces_are_not_listed_again(self):
        el = lambda role, name, box: Element(0, role, name, box, "chrome", 1, page=True, win="w")  # noqa: E731
        p = el("paragraph", "The heron is a wading bird.", (10, 10, 400, 40))
        others = [el("link", f"l{i}", (10, 10, 20, 10)) for i in range(8)]
        self.assertTrue(repeats(el("static", "is a", (60, 12, 30, 10)), [p, *others]))
        self.assertFalse(repeats(el("static", "is a", (60, 300, 30, 10)), [p, *others]))       # it stands somewhere else
        self.assertFalse(repeats(el("static", "is not", (60, 12, 30, 10)), [p, *others]))
        self.assertFalse(repeats(el("link", "wading", (60, 12, 30, 10)), [p, *others]))


class LastRow(unittest.TestCase):
    def test_an_empty_row_at_the_very_end_does_not_count(self):
        f = Path(tempfile.mkdtemp()) / "a.xlsx"
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        with zipfile.ZipFile(f, "w") as z:
            z.writestr("xl/workbook.xml", f'<workbook {ns} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="S" sheetId="1" r:id="r1"/></sheets></workbook>')
            z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="x" Target="worksheets/sheet1.xml"/></Relationships>')
            z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData><row r="1"><c r="A1"><v>7</v></c></row><row r="2"><c r="A2"><v>8</v></c></row><row r="1048576"/></sheetData></worksheet>')
        got = read(str(f))[0]
        self.assertIn("cells A1:A2", got)
        self.assertNotIn("more rows", got)


if __name__ == "__main__":
    unittest.main()
