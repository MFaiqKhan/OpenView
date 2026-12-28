"""The checks of the everyday jobs (bench/everyday): the plain right result passes, and doing nothing does not."""
import io
import re
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench/everyday"))
sys.path.append(str(Path.home() / ".cache/tandem-bench/jobs-site"))
try:
    import docx
    import jobs
    import openpyxl
except ImportError as e:
    raise unittest.SkipTest(f"needs python-docx and openpyxl: {e}") from e

SEEDS = [*range(1, 25), *range(5000, 5024)]        # none of the registered test (1001, 1002)


def saved(x):
    b = io.BytesIO()
    x.save(b)
    return b.getvalue()


def solve(t):
    """What somebody would do by hand, worked out from the files and the request only."""
    home, posts = dict(t.files), []
    if t.kind == "files-sort":
        for f in list(home):
            to = {"jpg": "Pictures", "png": "Pictures", "pdf": "Documents", "mp3": "Music"}.get(f.rsplit(".")[-1])
            if to:
                home[f.replace("Downloads", to)] = home.pop(f)
    elif t.kind == "files-pick":
        home = {f: b for f, b in home.items() if not re.search(r"-draft-\d", f)}
    elif t.kind == "files-rename":
        for i, f in enumerate(sorted(home, key=t.times.get), 1):
            folder = f.rsplit("/", 1)[0]
            home[f"{folder}/{folder.split('/')[1].removesuffix(' trip')} {i}.jpg"] = home.pop(f)
    elif t.kind == "files-collect":
        name = re.search(r"Invoices \d+", t.ask)[0]
        for f in [f for f in home if "/invoice " in f.lower()]:
            home[f"Documents/{name}/{f.split('/')[1]}"] = home.pop(f)
    elif t.kind == "doc-list":
        (f, b), = home.items()
        lines = b.decode().split("\n")[:-1]
        on = [x for x in lines if re.search(rf"\b{x}\b", t.ask)]
        new = sorted((x for x in jobs.THINGS if x not in lines and re.search(rf"\b{x}\b", t.ask)), key=t.ask.index)
        home[f] = "\n".join([x for x in lines if x not in on] + new).encode()
    elif t.kind == "doc-format":
        d = docx.Document(io.BytesIO(home["Documents/report.docx"]))
        d.paragraphs[0].alignment = 1
        for x in d.paragraphs[0].runs:
            x.bold = True
        home.update({"Documents/report.docx": saved(d), "Documents/report.pdf": jobs.pdf("x")})
    elif t.kind.startswith("sheet"):
        (f, b), = home.items()
        w = openpyxl.load_workbook(io.BytesIO(b))
        s = w.active
        rows = [[c.value for c in r] for r in s.iter_rows(min_row=2)]
        if t.kind == "sheet-total":
            s["E1"] = "Revenue"
            for i, r in enumerate(rows, 2):
                s.cell(i, 5, round(r[2] * r[3], 2))
            s.cell(len(rows) + 2, 5, round(sum(r[2] * r[3] for r in rows), 2))
        elif t.kind == "sheet-group":
            for i, g in enumerate(dict.fromkeys(r[1] for r in rows), 2):
                s.cell(i, 5, g)
                s.cell(i, 6, round(sum(r[2] for r in rows if r[1] == g), 2))
        else:
            s.delete_rows(2, 99)
            rows = [r for r in rows if r[3] != "cancelled"] if t.kind == "sheet-clean" else sorted(rows, key=(lambda r: -r[3]) if "points" in t.ask else lambda r: r[2])
            for r in rows:
                s.append(r)
        home[f] = saved(w)
    else:
        return None
    return home, posts


def no_web(url):
    raise jobs.NoAnswer(url)


@unittest.mock.patch.object(jobs, "ask_web", no_web)
class Checks(unittest.TestCase):
    def test_the_right_result_passes_and_nothing_done_does_not(self):
        solved = set()
        for kind in jobs.KINDS:
            for seed in SEEDS:
                with self.subTest(kind=kind, seed=seed):
                    t = jobs.T(kind, seed)
                    try:
                        self.assertTrue(t.wrong(dict(t.files), []), "doing nothing passes")
                    except jobs.NoAnswer:
                        self.assertEqual(kind, "web-oldest")            # asks for the dates before it looks
                    done = solve(t)
                    if done:
                        solved.add(kind)
                        self.assertEqual(t.wrong(*done), [])
        self.assertEqual(len(solved), 10)

    def test_photos_are_dated_in_order(self):
        for seed in range(200):
            days = list(jobs.T("files-rename", seed).times.values())
            self.assertEqual(days, sorted(set(days)))

    def test_a_family_has_no_two_people_of_one_name(self):
        for seed in range(300):
            names = [x.split(",")[0] for x in jobs.T("form-register", seed).files["Documents/family.csv"].decode().splitlines()[1:]]
            self.assertEqual(len(set(names)), 3, names)

    def test_what_stands_in_brackets_is_left_out(self):
        self.assertEqual(jobs.bare("The quokka (/ˈk(w)ɒkə/; Setonix) is small."), "The quokka is small.")
        t = jobs.T("web-first", 1)
        page = {"extract": "The thing (; Latin name) is a small animal native to Australia. It is about as big as a cat and it is not shy at all."}
        with unittest.mock.patch.object(jobs, "wiki", lambda _t: page):
            f = re.search(r"Documents/.*?\.txt", t.ask)[0]
            ok = "The thing (/say/; Latin name) is a small animal native to Australia.\nhttps://en.wikipedia.org/wiki/Thing\n"
            self.assertEqual(t.wrong({f: ok.encode()}, []), [])
            self.assertTrue(t.wrong({f: ok.replace("small", "large").encode()}, []))


if __name__ == "__main__":
    unittest.main()
