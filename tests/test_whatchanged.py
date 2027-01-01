"""What a task changed, told and shown (tandem/whatchanged.py), and one change put back alone."""
import csv
import json
import os
import shutil
import time
import zipfile
from pathlib import Path

import pytest

import tests.fakes as fakes  # noqa: F401  trash and data in a folder of their own
from tandem import whatchanged as W
from tandem.rewind import Rewind


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    for d in ("Documents/Work", "Downloads"):
        (h / d).mkdir(parents=True)
    (h / "Documents/plan.txt").write_text("Monday: call Sara\nThe meeting is on Tuesday at 10 in room 4.\nBring the report.\nEnd\n")
    (h / "Documents/Work/a.md").write_text("alpha\n")
    for i in (1, 2, 10):
        (h / f"Downloads/scan {i}.pdf").write_bytes(b"%PDF scan " + bytes([i]) * 50)
    with open(h / "Documents/costs.csv", "w", newline="") as f:
        csv.writer(f).writerows([["Item", "Price", "Paid"], ["Rent", "900", "yes"], ["Food", "240", "no"], ["Bus", "60", "no"]])
    time.sleep(0.01)
    return h


def task(home, do, tmp_path, binned=None):
    """A task that does this. Returns its restore point as a new process would load it."""
    rw = Rewind("s1", [str(home / "Documents"), str(home / "Downloads")], store=tmp_path / "rw")
    rw.snapshot("tidy up")
    do()
    rw.binned = binned or {}
    rw.mark_end()
    return Rewind.load("s1", store=tmp_path / "rw")


def told(rw):
    return [c.words() for c in W.gather(rw)]


def test_a_changed_text_is_shown_word_by_word(home, tmp_path):
    p = home / "Documents/plan.txt"
    rw = task(home, lambda: p.write_text("Monday: call Sara\nThe meeting is on Thursday at 11 in room 4.\nBring the report.\nBring cake\nEnd\n"), tmp_path)
    [c] = W.gather(rw)
    assert c.words() == "changed plan.txt" and c.where == "Documents" and not c.later
    d = W.difference(c)
    assert [(x.at, x.text()) for x in d.lines if x.changed] == [
        ("line 2", "The meeting is on [-Tuesday-]{+Thursday+} at [-10-]{+11+} in room 4."), ("line 4", "{+Bring cake+}")]
    assert [x.at for x in d.lines] == ["line 1", "line 2", "line 3", "line 4", "line 5"] and d.count() == 2


def test_moves_are_one_change_each_also_between_folders(home, tmp_path):
    def do():
        (home / "Documents/Scans").mkdir()
        for i in (1, 2, 10):
            shutil.move(home / f"Downloads/scan {i}.pdf", home / f"Documents/Scans/scan {i}.pdf")
        (home / "Documents/plan.txt").rename(home / "Documents/old plan.txt")
    rw = task(home, do, tmp_path)
    assert told(rw) == ["made the folder Scans", "moved scan 1.pdf to Documents/Scans", "moved scan 2.pdf to Documents/Scans",
                        "moved scan 10.pdf to Documents/Scans", "renamed plan.txt to old plan.txt"]
    assert W.tell(W.gather(rw)) == "I made the folder Scans, moved 3 files to Documents/Scans and renamed plan.txt to old plan.txt."


def test_one_of_them_goes_back_alone(home, tmp_path):
    def do():
        for i in (1, 2, 10):
            shutil.move(home / f"Downloads/scan {i}.pdf", home / f"Documents/Work/scan {i}.pdf")
        (home / "Documents/plan.txt").write_text("gone\n")
    rw = task(home, do, tmp_path)
    c = next(c for c in W.gather(rw) if c.name == "scan 2.pdf")
    was = os.stat(home / "Documents/Work/scan 2.pdf").st_ino
    assert W.put_back(rw, c) == ["moved Work/scan 2.pdf back to scan 2.pdf"]
    assert os.stat(home / "Downloads/scan 2.pdf").st_ino == was                 # the same file, not a copy of it
    assert not (home / "Documents/Work/scan 2.pdf").exists()
    assert (home / "Documents/Work/scan 1.pdf").exists() and (home / "Documents/plan.txt").read_text() == "gone\n"
    assert told(rw) == ["changed plan.txt", "moved scan 1.pdf to Documents/Work", "moved scan 10.pdf to Documents/Work"]


def test_a_new_folder_put_back_sends_home_what_was_moved_into_it(home, tmp_path):
    def do():
        (home / "Documents/Scans").mkdir()
        for i in (1, 2):
            shutil.move(home / f"Downloads/scan {i}.pdf", home / f"Documents/Scans/scan {i}.pdf")
        (home / "Documents/Scans/list.txt").write_text("two scans\n")
    rw = task(home, do, tmp_path)
    every = W.gather(rw)
    folder = next(c for c in every if c.folder)
    assert folder.words() == "made the folder Scans with 1 file in it"
    W.put_back(rw, folder, every)
    assert not (home / "Documents/Scans").exists()
    assert sorted(p.name for p in (home / "Downloads").iterdir()) == ["scan 1.pdf", "scan 10.pdf", "scan 2.pdf"]
    assert W.gather(rw) == []


def test_a_moved_and_a_trashed_folder(home, tmp_path):
    bin_ = tmp_path / "bin"
    bin_.mkdir()

    def do():
        shutil.move(home / "Documents/Work", home / "Downloads/Work")
        shutil.move(home / "Documents/plan.txt", bin_ / "plan.txt")
        (home / "Downloads/scan 1.pdf").unlink()
    rw = task(home, do, tmp_path, {str(home / "Documents/plan.txt"): str(bin_ / "plan.txt")})
    assert told(rw) == ["moved the folder Work to Downloads", "put plan.txt in the trash", "deleted scan 1.pdf"]
    assert W.gather(rw)[0].inside == 1


def test_a_table_is_compared_cell_by_cell(home, tmp_path):
    p = home / "Documents/costs.csv"
    rw = task(home, lambda: p.write_text("Item,Price,Paid\nRent,950,yes\nFood,240,yes\nPhone,20,no\nBus,60,no\n"), tmp_path)
    d = W.difference(W.gather(rw)[0])
    assert [(x.at, x.text()) for x in d.lines] == [("B2", "[-900-]{+950+}"), ("C3", "[-no-]{+yes+}"), ("row 4", "{+Phone | 20 | no+}")]


def sheet(path, cells):
    """A tiny Excel file. cells: {"A1": "text" | number | ("=B1*2", value)}"""
    rows = {}
    for ref, v in cells.items():
        rows.setdefault(int("".join(c for c in ref if c.isdigit())), []).append((ref, v))
    body = ""
    for r, some in sorted(rows.items()):
        body += f'<row r="{r}">'
        for ref, v in some:
            body += (f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>' if isinstance(v, str) else
                     f'<c r="{ref}"><f>{v[0][1:]}</f><v>{v[1]}</v></c>' if isinstance(v, tuple) else f'<c r="{ref}"><v>{v}</v></c>')
        body += "</row>"
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns}><sheets><sheet name="Costs" sheetId="1" r:id="r1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{body}</sheetData></worksheet>")


def test_an_excel_file_shows_cells_and_formulas(home, tmp_path):
    p = home / "Documents/budget.xlsx"
    sheet(p, {"A1": "Rent", "B1": 900, "A2": "Food", "B2": 240, "A3": "Total", "B3": 1140})
    rw = task(home, lambda: sheet(p, {"A1": "Rent", "B1": 900, "A2": "Food", "B2": 260, "A3": "Total", "B3": ("=SUM(B1:B2)", 1160)}), tmp_path)
    d = W.difference(W.gather(rw)[0])
    assert [(x.at, x.text()) for x in d.lines] == [("B2", "[-240-]{+260+}"), ("B3", "[-1140-]{+1160 (=SUM(B1:B2))+}")]


def test_a_row_put_in_above_the_total_is_one_new_row(home, tmp_path):
    p = home / "Documents/budget.xlsx"
    sheet(p, {"A1": "Rent", "B1": 900, "A2": "Bus", "B2": 60, "A3": "Total", "B3": 960})
    rw = task(home, lambda: sheet(p, {"A1": "Rent", "B1": 900, "A2": "Bus", "B2": 60, "A3": "Phone", "B3": 20, "A4": "Total", "B4": 980}), tmp_path)
    assert [(x.at, x.text()) for x in W.difference(W.gather(rw)[0]).lines] == [("row 3", "{+Phone | 20+}"), ("B4", "[-960-]{+980+}")]


def test_a_file_without_line_breaks_shows_only_the_place(home, tmp_path):
    p = home / "Documents/data.json"
    p.write_text("[" + ", ".join(f"value{i}" for i in range(5000)) + "]")
    rw = task(home, lambda: p.write_text(p.read_text().replace("value2500", "price")), tmp_path)
    [x] = W.difference(W.gather(rw)[0]).lines
    assert "[-value2500-]{+price+}" in x.text() and len(x.text()) < 300 and x.text().startswith(" … ")


def test_many_files_that_went_the_same_way_stand_together(home, tmp_path):
    for i in range(3, 9):
        (home / f"Downloads/scan {i}.pdf").write_bytes(b"%PDF " + bytes([i]) * 70)

    def do():
        for p in list((home / "Downloads").glob("*.pdf")):
            shutil.move(p, home / "Documents/Work" / p.name)
        (home / "Documents/plan.txt").write_text("x\n")
    rw = task(home, do, tmp_path)
    groups = W.together(W.gather(rw))
    assert [len(g) for g in groups] == [1, 9]
    assert "> moved 9 files to Documents/Work (from Downloads)" in W.as_text(W.gather(rw))


def test_what_the_user_changed_after_the_task_is_not_told_and_not_put_back(home, tmp_path):
    rw = task(home, lambda: (home / "Documents/plan.txt").write_text("by the task\n"), tmp_path)
    (home / "Documents/plan.txt").write_text("by the user, later\n")
    (home / "Documents/own.txt").write_text("the user's\n")
    [c] = W.gather(rw)
    assert c.name == "plan.txt" and c.later
    W.put_back(rw, c)
    assert (home / "Documents/plan.txt").read_text() == "by the user, later\n"
    assert "(changed again since)" in W.as_text(W.gather(rw))


def test_new_files_pictures_and_what_cannot_be_compared(home, tmp_path):
    from PIL import Image
    pic = home / "Documents/map.png"
    Image.new("RGB", (40, 30), "red").save(pic)
    (home / "Documents/tool.bin").write_bytes(b"\0\1\2" * 100)

    def do():
        Image.new("RGB", (20, 15), "blue").save(pic)
        (home / "Documents/tool.bin").write_bytes(b"\0\1\3" * 200)
        (home / "Documents/list.txt").write_text("\n".join(f"thing {i}" for i in range(50)))
        (home / "Documents/empty.txt").write_text("")
    rw = task(home, do, tmp_path)
    d = {c.name: W.difference(c) for c in W.gather(rw)}
    assert d["map.png"].note.startswith("40 × 30") and " → 20 × 15" in d["map.png"].note
    assert all(p.exists() for p in d["map.png"].pictures)
    assert "300 bytes → 600 bytes" in d["tool.bin"].note and not d["tool.bin"].lines
    assert len(d["list.txt"].lines) == W.PREVIEW and d["list.txt"].more == 20 and d["list.txt"].lines[0].text() == "{+thing 0+}"
    assert d["empty.txt"].note == "It is empty."
    assert "and 38 more lines" in W.as_text(W.gather(rw))


def test_nothing_is_shown_twice_and_nothing_is_left_out(home, tmp_path):
    """Every single changed path is told by exactly one change."""
    def do():
        (home / "Documents/New/deep").mkdir(parents=True)
        (home / "Documents/New/deep/x.txt").write_text("x\n")
        shutil.move(home / "Documents/plan.txt", home / "Documents/New/plan.txt")
        shutil.rmtree(home / "Documents/Work")
    rw = task(home, do, tmp_path)
    assert told(rw) == ["made the folder New with 1 file in it", "moved plan.txt to Documents/New", "deleted the folder Work with 1 file in it"]


def test_the_last_tasks_that_changed_something(home, tmp_path):
    rw = task(home, lambda: (home / "Documents/plan.txt").write_text("x\n"), tmp_path)
    none = Rewind("s2", [str(home / "Documents")], store=tmp_path / "rw")
    none.snapshot("only looked")
    none.mark_end()
    [t] = W.tasks(tmp_path / "rw")
    assert t["session"] == "s1" and t["goal"] == "tidy up" and W.ago(t["t"]) == "just now"
    assert W.gather(rw) and json.loads((tmp_path / "rw/s2/end.json").read_text()) == {}


@pytest.mark.parametrize("n, m", [(3000, 3000), (12000, 9000)])
def test_long_files_do_not_take_long(home, tmp_path, n, m):
    p = home / "Documents/long.txt"
    p.write_text("\n".join(f"line number {i} of the file" for i in range(n)))
    new = [f"line number {i} of the file" for i in range(m)]
    new[m // 2] = "something else"
    rw = task(home, lambda: p.write_text("\n".join(new)), tmp_path)
    t = time.perf_counter()
    d = W.difference(W.gather(rw)[0])
    assert time.perf_counter() - t < 3 and any("something else" in x.text() for x in d.lines)


# ---------------- one change inside a file ----------------
def two_places(home, tmp_path):
    p = home / "Documents/plan.txt"
    rw = task(home, lambda: p.write_text("Monday: call Omar\nThe meeting is on Tuesday at 10 in room 4.\nBring the report.\nBring cake\nEnd\n"), tmp_path)
    return p, rw, W.gather(rw)[0]


def test_one_line_goes_back_and_the_rest_still_can(home, tmp_path):
    p, rw, c = two_places(home, tmp_path)
    some = W.pieces(c)
    assert [W.piece_lines(x)[0].text() for x in some] == ["Monday: call [-Sara-]{+Omar+}", "{+Bring cake+}"]
    island = Rewind.load("s1", store=tmp_path / "rw")       # the island is another program and has read the notes already
    assert island.ended()
    assert W.take_back(rw, c, some[0]) == ""
    assert p.read_text() == "Monday: call Sara\nThe meeting is on Tuesday at 10 in room 4.\nBring the report.\nBring cake\nEnd\n"
    for again in (rw, island, Rewind.load("s1", store=tmp_path / "rw")):       # not taken for a change of the user's own
        [now] = W.gather(again)
        assert not now.later and W.pieces(now) == []                          # one is left: "Put back" is the same
    assert W.put_back(island, [now], [now])
    assert p.read_text().startswith("Monday: call Sara") and "cake" not in p.read_text()


def test_a_file_changed_since_is_left_alone(home, tmp_path):
    p, rw, c = two_places(home, tmp_path)
    some = W.pieces(c)
    p.write_text(p.read_text() + "my own line\n")
    assert "after the task" in W.take_back(rw, c, some[0]) and "Omar" in p.read_text() and "my own line" in p.read_text()


def test_a_piece_goes_back_only_once(home, tmp_path):
    p, rw, c = two_places(home, tmp_path)
    some = W.pieces(c)
    assert W.take_back(rw, c, some[1]) == ""
    text = p.read_text()
    assert "not as this list shows it" in W.take_back(rw, c, some[1]) and p.read_text() == text


def test_no_pieces_for_moved_new_or_pictures(home, tmp_path):
    def do():
        (home / "Documents/plan.txt").rename(home / "Documents/b.txt")
        (home / "Documents/new.txt").write_text("a\nb\n")
        (home / "Downloads/scan 1.pdf").write_bytes(b"%PDF other \xff\xfe\x00 thing")
    rw = task(home, do, tmp_path)
    assert [W.pieces(c) for c in W.gather(rw)] == [[], [], []]


def test_one_cell_goes_back_in_a_workbook(home, tmp_path):
    from tests.test_receipt import book
    p = home / "Documents/b.xlsx"
    row = lambda a, b: f'<row r="1"><c r="A1"><v>{a}</v></c></row><row r="5"><c r="C5"><v>{b}</v></c></row>'  # noqa: E731
    book(p, row(1, 2))
    rw = task(home, lambda: book(p, row(10, 20)), tmp_path)
    [c] = W.gather(rw)
    some = W.pieces(c)
    assert len(some) == 2 and all(x.parts for x in some)
    assert W.take_back(rw, c, some[0]) == ""
    xml = zipfile.ZipFile(p).read("xl/worksheets/sheet1.xml").decode()
    assert "<v>1</v>" in xml and "<v>20</v>" in xml
    assert not W.gather(rw)[0].later
