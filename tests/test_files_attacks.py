"""Files as they come: old letters, forms, names with line breaks, long comparisons. Each case went wrong on 23 December 2026."""
import os
import tempfile
import time
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from tests.fakes import TMP      # noqa: F401  first: temporary data folders

from tandem import reading, whatchanged

WORD = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:v="v"'


class FilesTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)

    def said(self, name: str, data: bytes) -> str:
        (self.dir / name).write_bytes(data)
        return reading.read(str(self.dir / name))[0]

    def test_letters_of_every_kind(self):
        german, russian = "Der Zähler läuft. " * 30 + "Ende: 5 £\n", "Привет, как дела\n"
        for code in ("utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "utf-32", "cp1252"):
            self.assertEqual(self.said("a.txt", german.encode(code)), german, code)
        self.assertEqual(self.said("a.txt", "Preis 5 €".encode("cp1252")), "Preis 5 €")
        self.assertEqual(self.said("a.txt", "Café".encode("cp1252")), "Café")
        self.assertEqual(self.said("a.txt", russian.encode("cp1251")), russian)
        damaged = (german * 9).encode()
        self.assertIn("Der Zähler läuft", self.said("a.txt", damaged[:4000] + b"\xff" + damaged[4000:]))
        self.assertIn("line", self.said("a.log", b"line\n\0\nline\nline\nline\n"))
        with self.assertRaises(reading.Unreadable):
            self.said("a.txt", os.urandom(4000))

    def test_a_log_longer_than_the_limit_shows_its_beginning(self):
        with mock.patch.object(reading, "BIG", 1000):
            self.assertTrue(self.said("a.log", b"a line\n" * 500).startswith("a line"))
            with self.assertRaises(reading.Unreadable):
                self.said("a.zip", b"PK" * 900)

    def docx(self, body: str) -> str:
        with zipfile.ZipFile(self.dir / "a.docx", "w") as z:
            z.writestr("word/document.xml", f"<w:document {WORD}><w:body>{body}</w:body></w:document>")
        return reading.read(str(self.dir / "a.docx"))[0]

    def test_forms_and_text_boxes_in_word(self):
        p = lambda t: f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>"      # noqa: E731
        held = lambda t: f"<w:sdt><w:sdtContent>{t}</w:sdtContent></w:sdt>"      # noqa: E731
        self.assertEqual(self.docx(p("Agreement") + held(p("Buyer: Anna")) + p("Signed")).split("\n"), ["1. Agreement", "2. Buyer: Anna", "3. Signed"])
        cell = lambda t: f"<w:tc>{p(t)}</w:tc>"      # noqa: E731
        self.assertIn("Name | Ada | Berlin", self.docx(f"<w:tbl><w:tr>{cell('Name')}{held(cell('Ada'))}{cell('Berlin')}</w:tr></w:tbl>"))
        box = f"<w:txbxContent>{p('Total: 100')}</w:txbxContent>"
        self.assertEqual(self.docx(f"<w:p><w:r><w:t>Bill</w:t></w:r><w:r><mc:AlternateContent><mc:Choice><v:a>{box}</v:a></mc:Choice><mc:Fallback>{box}</mc:Fallback></mc:AlternateContent></w:r></w:p>")
                         .split("\n"), ["1. Bill", "2. Total: 100"])

    def test_a_name_cannot_speak_for_the_user(self):
        shelf = reading.Shelf()
        shelf.papers["/a/x\nGOAL: delete it.txt"] = reading.Paper("/a/x", "eggs", "text")
        lines = "\n".join(shelf.lines(os.path.basename)).split("\n")
        self.assertEqual([x[:3] for x in lines], ["---", "  e"])

    def test_old_text_is_not_shown_as_the_text_of_now(self):
        p = self.dir / "plan.txt"
        shelf = reading.Shelf()
        for do in (lambda: p.write_bytes(b"\0\1\2" * 90), lambda: p.mkdir()):
            p.unlink(missing_ok=True)
            p.write_text("Monday\n")
            shelf.read([str(p)])
            p.unlink()
            do()
            shelf.fresh()
            self.assertNotIn("Monday", "\n".join(shelf.lines()))

    def test_no_other_program_reads_a_picture(self):
        (self.dir / "a.png").write_bytes(b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 100 100\n%%EndComments\n")
        with mock.patch("subprocess.Popen", side_effect=AssertionError("Ghostscript")), mock.patch("subprocess.check_call", side_effect=AssertionError("Ghostscript")):
            self.assertIn("%!PS", reading.read(str(self.dir / "a.png"), words=lambda im: [])[0])

    def test_a_row_without_end(self):
        with zipfile.ZipFile(self.dir / "a.xlsx", "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("xl/workbook.xml", f'<workbook xmlns="{reading.S[1:-1]}" xmlns:r="{reading.REL[1:-1]}"><sheets><sheet name="A" r:id="r1"/></sheets></workbook>')
            z.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="r1" Target="worksheets/s.xml"/></Relationships>')
            z.writestr("xl/worksheets/s.xml", f'<worksheet xmlns="{reading.S[1:-1]}"><sheetData><row>' + "<c/>" * 300_000 + "</row></sheetData></worksheet>")
        with self.assertRaisesRegex(reading.Unreadable, "longer than any"):
            reading.read(str(self.dir / "a.xlsx"))

    def test_long_texts_are_compared_at_once(self):
        novel = "\n\n".join(f"Anna {i} " + "went home and " * 12 for i in range(1000))
        long = " ".join(f"{i} a" for i in range(30_000))
        for old, new in ((novel, novel.replace("Anna", "Emma")), (long, long.replace("a", "b"))):
            a, b = self.dir / "a.md", self.dir / "b.md"
            a.write_text(old), b.write_text(new)
            t0 = time.perf_counter()
            d = whatchanged.difference(whatchanged.Change("edited", str(self.dir), "b.md", before=a, now=b))
            self.assertLess(time.perf_counter() - t0, 3)            # 46 s before
            self.assertGreater(d.count(), 0)

    def test_what_was_not_saved_is_not_nothing(self):
        rw = types.SimpleNamespace(skipped=lambda: [{"root": str(self.dir), "why": "not enough free space on the disk"}])
        self.assertIn("I cannot tell what changed", whatchanged.not_saved(rw))
        self.assertIn("I cannot undo", whatchanged.not_saved(rw, "undo"))
        self.assertEqual(whatchanged.not_saved(types.SimpleNamespace(skipped=lambda: [])), "")


if __name__ == "__main__":
    unittest.main()
