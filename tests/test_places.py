"""The places a task names, held against the places that changed (places.py, sofar.against). What is said must be true, and in doubt nothing is said."""
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tandem import sofar  # noqa: E402
from tandem.places import against_cells, against_numbers, numbered, region, spans  # noqa: E402

LINES = "lines?|rows?|slides?"


def read(goal: str, total: int = 30):
    got = numbered(goal, f"(?:{LINES})", total)
    return got if got is None else [spans(g) for g in got]


def cells(goal: str, sheet: str = ""):
    got = region(goal, sheet)
    return got if got is None else [w[4] for w in got]


class WordingTest(unittest.TestCase):
    def test_what_is_understood(self):
        for goal, want in {
            "Please increase the indent of line 2 to line 10 by one tab": ["2-10"], "indent lines 2-10": ["2-10"], "lines 2–5": ["2-5"], "lines 2 through 10 and line 14": ["2-10", "14"],
            "from line 2 until line 6": ["2-6"], "lines 3, 5 and 9": ["3, 5, 9"], "Lines 4, 5, and 6": ["4-6"], "titles in slides 2,3,5 as black": ["2-3, 5"], "lines 3,4 and 9-12": ["9-12", "3-4"],
            "on slide 4": ["4"], "slide 2's title": ["2"], "row 12.": ["12"], "line no. 7": ["7"], "the second line": ["2"], "on the last slide": ["30"], "the first and last line": ["1, 30"],
            "the first three lines": ["1-3"], "the last 2 rows": ["29-30"], "lines 5 to 200": ["5-30"], "the text on slide 3 to the right, on slide 4 to the center": ["3", "4"],
        }.items():
            self.assertEqual(read(goal), want, goal)

    def test_a_place_that_is_only_a_landmark_says_nothing(self):
        for goal in ("insert it after line 3", "put a star in front of line 3", "put four spaces before lines 2 to 5", "everything below row 5", "from line 10 on", "from line 10 to the end", "from row 2 down", "line 4 and below", "all lines except line 3", "every line but line 2", "the slide after slide 3",
                     "not in line 4", "between line 3 and line 9", "like in line 7", "the first line of each paragraph", "a second slide", "every second line, from line 4", "lines 10 to 2", "slides 2;3;5", "slides 2/3", "line 3 or 4",
                     "lines 1,200 to 1,300", "the first lines", "the first 2 and last 2 lines", "put a line break after the first line", "the second line of the address", "until line 5"):
            self.assertIsNone(read(goal), goal)

    def test_words_that_are_no_place(self):
        for goal in ("line 2.5", "write \"line 5\" at the end", "write 'slide 3' into it", "a row of houses", "online 24 hours", "deadline 5", "starting in row 2", "the 3 lines", "line up 4 chairs", ""):
            self.assertEqual(read(goal), [], goal)

    def test_cells(self):
        for goal, want in {
            "Fill all the blank cells in B1:E30 with the value in the cell above it": ["B1:E30"], "fill D2:D25 and put the sum in D26": ["D2:D25", "D26"], "copy B2 to B10": ["B2", "B10"], "fill from B2 to B10": ["B2:B10"],
            "in cells B2 and C5": ["B2", "C5"], "in cell $D$4 of the sheet": ["D4"], "$B$2:$B$9": ["B2:B9"], "fill column E with it": ["column E"], "columns B to E": ["columns B-E"], "in column B and I want": ["column B"],
            "columns B, C and E": ["column B", "column C", "column E"], "rows 5 to 12": ["rows 5-12"], "sort A2:C30 by column B": ["A2:C30"], "Sort the data according to column A": [], "the values from columns A to D": [],
            "write it to column E, starting in row 2": ["column E"], "the sales of Q1 and Q2": [], "a sheet of A4": [], "column Total": [], 'write "B2:B5" into it': [], "below D25": [],
        }.items():
            self.assertEqual(cells(goal), want, goal)
        for goal in ("write the total under D2:D25", "except column D", "all but B2:B4", "after cell B4", "categories in column E, from row 2 down"):
            self.assertIsNone(cells(goal), goal)
        self.assertEqual((cells("fill Costs!A1:B3", "Costs"), cells("fill 'My Costs'!A1:B3", "My Costs"), cells("fill Costs!A1:B3", "Sales")), (["A1:B3"], ["A1:B3"], []))

    def test_nonsense_never_breaks_it(self):
        r = random.Random(5)
        bits = "line lines slide row column cells 2 10 B2 B2:C9 to and , - – first last second : ! $ ' \" the after except . 0 999999 ( ) % é 行 \n of each A".split(" ")
        for _ in range(6000):
            goal = r.choice((" ", "")).join(r.choice(bits) for _ in range(r.randint(0, 14)))
            for unit in ("line", "slide", "row"):
                against_numbers(goal, unit, ["a", "b", "c", "d"], r.choice((["a", "x", "c", "d"], ["a", "c", "d"], ["a", "b", "c", "d", "e"], [])))
            against_cells(goal, "S", {(2, 2), (3, 9)}, {(2, 2)}, {2: {1: "x"}}, str)


class NumbersTest(unittest.TestCase):
    def test_random_slips_in_a_text(self):
        r = random.Random(29)
        for k in range(1500):
            n = r.randint(8, 60)
            a, b = sorted(r.sample(range(2, n - 1), 2)) if r.random() < 0.9 else (4, 5)
            old = [f"{r.choice('abcdef')}{i} = {r.randint(1, 99)}" for i in range(1, n + 1)]
            goal = r.choice(("Indent line {} to line {} by one tab.", "Please indent lines {}-{}", "give lines {} to {} four more spaces and save it")).format(a, b)
            tab = lambda some: ["    " + t if i in some else t for i, t in enumerate(old, 1)]  # noqa: E731, B023
            asked = set(range(a, b + 1))
            head = f"GOAL names lines {a}-{b}."
            say = lambda new: against_numbers(goal, "line", old, new)  # noqa: E731, B023
            self.assertEqual(say(tab(asked)), "", goal)
            self.assertEqual(say(old), "", goal)
            self.assertEqual(say(tab(asked | {b + 1})), f"{head} Changed as well: line {b + 1}.")
            self.assertEqual(say(tab(asked | {a - 1})), f"{head} Changed as well: line {a - 1}.")
            self.assertEqual(say(tab(asked - {b})), f"{head} Not changed: line {b}.")
            if len(asked) > 1:
                self.assertEqual(say(tab(asked - {a} | {b + 1})), f"{head} Changed as well: line {b + 1}. Not changed: line {a}.")
            self.assertEqual(say([*tab(asked), "one more"]), "", "a line came: the numbers may mean something else now")

    def test_random_lines_taken_out(self):
        r = random.Random(30)
        for k in range(1500):
            n = r.randint(8, 40)
            old = [f"{r.choice('abc')} {i}" for i in range(1, n + 1)]
            some = set(r.sample(range(1, n), r.randint(2, 4)))
            goal = f"Delete lines {', '.join(map(str, sorted(some)[:-1]))} and {max(some)} of it"
            left = lambda out: [t for i, t in enumerate(old, 1) if i not in out]  # noqa: E731, B023
            self.assertEqual(against_numbers(goal, "line", old, left(some)), "")
            extra = r.choice([i for i in range(1, n + 1) if i not in some])
            self.assertEqual(against_numbers(goal, "line", old, left(some | {extra})), f"GOAL names lines {spans(some)}. Taken out as well: line {extra}.")
            miss = r.choice(sorted(some))
            if len(some) > 2:
                self.assertEqual(against_numbers(goal, "line", old, left(some - {miss})), f"GOAL names lines {spans(some)}. Still there: line {miss}.")

    def test_the_wrong_slide(self):
        old = ["Plan", "Goals | save water", "Costs | paper", "Team | Ayesha", "End"]
        new = [*old[:3], old[3] + " | Bilal", old[4]]
        self.assertEqual(against_numbers("Add Bilal on slide 4", "slide", old, new), "")
        self.assertEqual(against_numbers("Add Bilal on slide 3", "slide", old, new), "GOAL names slide 3. Nothing changed there; changed: slide 4.")
        self.assertEqual(against_numbers("Make the title of slides 2 and 3 bold", "slide", old, old, {2, 3}), "")
        self.assertEqual(against_numbers("Make the title of slides 2 and 3 bold", "slide", old, old, {2, 3, 5}), "GOAL names slides 2-3. Changed as well: slide 5.")
        self.assertEqual(against_numbers("Make the title of slides 2 and 3 bold", "slide", old, old, {1, 4, 5}), "", "somewhere else altogether: then the numbers mean something else")

    def test_moved_and_sorted(self):
        old = [f"{x} {i}" for i, x in enumerate("title d c b a end".split())]
        self.assertEqual(against_numbers("Sort lines 2 to 5", "line", old, [old[0], *sorted(old[1:5]), old[5]]), "")
        self.assertEqual(against_numbers("Sort lines 2 to 5", "line", old, sorted(old)), "GOAL names lines 2-5. Changed as well: lines 1, 6.")
        self.assertEqual(against_numbers("Move line 5 to the top", "line", old, [old[4], *old[:4], old[5]]), "", "the others moved down because of it")
        self.assertEqual(against_numbers("Put line 2 before line 5", "line", old, old[::-1]), "")


class CellsTest(unittest.TestCase):
    @staticmethod
    def say(goal, changed, filled=(), now=None):
        return against_cells(goal, "S", {*changed, *filled}, set(filled), now or {}, sofar._named_cells)

    def test_cells_beside_and_cells_left_out(self):
        goal = "Fill all the blank cells in B2:C9 with the value in the cell above it"
        now = {r: {1: "x", 2: "y"} for r in range(2, 10)}
        some = {(2, 4), (3, 5), (3, 6)}
        self.assertEqual(self.say(goal, (), some, now), "")
        self.assertEqual(self.say(goal, {(4, 5)}, some, now), "GOAL names B2:C9. Changed as well: D5.")
        now[7][2] = ""
        self.assertEqual(self.say(goal, (), some, now), "GOAL names B2:C9. Still empty in B2:C9: C7.")
        self.assertEqual(self.say("Merge A2:B2 and write Total into it", (), {(1, 2)}, {2: {0: "Total"}}), "")
        self.assertEqual(self.say(goal, {(3, 5)}, (), now), "", "nothing was filled: then empty cells are no matter")

    def test_the_few_cells_that_were_left_as_they_were(self):
        """A range that was gone over, and one cell of it holds what it held before. It may have been right: its words are told, and nothing more is claimed."""
        goal, now = "Write the dates in I2:I10 as DD/MM/YYYY", {r: {8: f"0{r % 10}/12/2026"} for r in range(2, 11)}
        now[7][8] = "2022-12-31"
        every = {(9, r) for r in range(2, 11)}
        self.assertEqual(self.say(goal, every, (), now), "")
        self.assertEqual(self.say(goal, every - {(9, 7)}, (), now), "GOAL names I2:I10. Not changed in I2:I10: I7 ('2022-12-31').")
        self.assertEqual(self.say(goal, {(9, 2), (9, 3), (9, 4)}, (), now), "", "most of them were not touched: that is not one that was forgotten")
        self.assertEqual(self.say("Sort I2:I10 from old to new", every - {(9, 7)}, (), now), "", "in another order one of them may well stay where it was")
        now[7][8] = ""
        self.assertEqual(self.say(goal, every - {(9, 7)}, (), now), "", "an empty cell that nobody filled")

    def test_a_range_that_only_gives_the_numbers(self):
        for goal, changed in (("Put the sum of B2:B11 into the cell below it", {(2, 12)}), ("Work out B2:B11 times C2:C11 in a new column", {(4, r) for r in range(2, 12)}), ("Sort the table by B1:B9", set()),
                              ("Sort column B from A to Z", {(c, r) for c in (1, 2, 3) for r in range(2, 9)}), ("Look at cell B2 and write the word into the list", {(5, r) for r in range(1, 9)})):
            self.assertEqual(self.say(goal, changed), "", goal)


class FileTest(unittest.TestCase):
    """The same, from the files on the disk."""
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def files(self, name, before, after):
        from bench.check.cases import put
        a, b = self.dir / "a" / name, self.dir / "b" / name
        for p, content, late in ((a, before, False), (b, after, True)):
            p.parent.mkdir(exist_ok=True)
            put(p, content, late)
        return a, b

    def test_text(self):
        old = ["def f():", "a = 1", "b = 2", "c = 3", "f()"]
        a, b = self.files("f.py", old, [old[0], *("    " + x for x in old[1:])])
        self.assertEqual(sofar.against("indent lines 2 to 4", a, b), "GOAL names lines 2-4. Changed as well: line 5.")
        self.assertEqual(sofar.against("indent lines 2 to 5", a, b), "")
        self.assertEqual(sofar.against("indent the body", a, b), "")

    def test_sheet(self):
        old = [["Item", "Price", "Note"], *[[f"thing {i}", str(i), ""] for i in range(2, 12)]]
        new = lambda upto: [[*x[:2], "ok"] if 1 < i <= upto else x for i, x in enumerate(old, 1)]  # noqa: E731
        for name in ("t.xlsx", "t.csv"):
            shape = (lambda t: t) if name.endswith("xlsx") else lambda t: [",".join(x) for x in t]
            say = lambda goal, to: sofar.against(goal, *self.files(name, shape(old), shape(to)))  # noqa: E731, B023
            self.assertEqual(say("write ok into C2:C11", new(11)), "", name)
            self.assertEqual(say("write ok into C2:C11", new(10)), "GOAL names C2:C11. Still empty in C2:C11: C11.", name)
            self.assertEqual(say("write ok into C2:C9", new(10)), "GOAL names C2:C9. Changed as well: C10.", name)
            self.assertEqual(say("delete rows 3 and 4", [x for i, x in enumerate(old, 1) if i not in (3, 4)]), "", name)
            self.assertEqual(say("delete rows 3 and 4", [x for i, x in enumerate(old, 1) if i not in (3, 4, 5)]), "GOAL names rows 3-4. Taken out as well: row 5.", name)
        up = [old[0], *old[1:10][::-1], old[10]]
        self.assertEqual(sofar.against("sort A2:C11 by the price, the highest first", *self.files("t.xlsx", old, up)), "")
        self.assertEqual(sofar.against("sort A2:C9 by the price, the highest first", *self.files("t.xlsx", old, up)), "GOAL names A2:C9. Changed as well: A10:B10.")

    def test_rows_that_were_empty_or_came(self):
        """A row that was empty altogether counts as a new one for the comparison: the numbers of the others still mean the same."""
        old = [["Item", "Price", "Note"], ["pen", "1", ""], ["", "", ""], ["ink", "4", "x"], ["cap", "5", "y"]]
        say = lambda goal, new: sofar.against(goal, *self.files("t.xlsx", old, new))  # noqa: E731
        full = [old[0], ["pen", "1", "z"], ["bag", "9", "z"], *old[3:]]
        self.assertEqual(say("fill the empty cells in A1:C5", full), "")
        self.assertEqual(say("fill the empty cells in A1:C5", [*full, ["mug", "2", "z"]]), "GOAL names A1:C5. Changed as well: A6:C6.")
        self.assertEqual(say("put the bag into row 3", [*old[:2], ["bag", "9", "z"], *old[3:]]), "")
        self.assertEqual(say("write z into C2:C5", [*old[:3], ["new", "7", "z"], *old[3:]]), "", "a row was put in between")
        self.assertEqual(say("empty row 4", [*old[:3], ["", "", ""], ["", "", ""]]), "GOAL names row 4. Changed as well: A5:C5.")

    def test_a_sheet_that_was_not_read_to_its_end(self):
        old = [["Item", "Note"], *[[f"thing {i}", ""] for i in range(2, 60)]]
        new = [old[0], *[[x[0], "ok"] for x in old[1:]]]
        self.assertEqual(sofar.against("write ok into B2:B58", *self.files("t.csv", *([",".join(x) for x in t] for t in (old, new)))), "GOAL names B2:B58. Changed as well: B59.")
        with mock.patch.object(sofar, "ROWS", 40):
            self.assertEqual(sofar.against("write ok into B2:B59", *self.files("t.csv", *([",".join(x) for x in t] for t in (old, new)))), "")

    def test_slides_and_a_letter(self):
        old = [["Plan", "2027"], ["Goals", "save water"], ["Costs", "paper"], ["End", "thank you"]]
        new = [*old[:2], [*old[2], "ink"], old[3]]
        self.assertEqual(sofar.against("add ink on slide 3", *self.files("p.pptx", old, new)), "")
        self.assertEqual(sofar.against("add ink on slide 2", *self.files("p.pptx", old, new)), "GOAL names slide 2. Nothing changed there; changed: slide 3.")
        self.assertEqual(sofar.against("write ink into line 2", *self.files("p.docx", ["a", "b"], ["ink", "b"])), "", "the lines of a letter are not counted")


if __name__ == "__main__":
    unittest.main()
