"""Jobs for the last check that other people wrote: a wish, the file before, and the right file after it. A program puts one small slip into the right file, by a
rule that was fixed before any job was drawn.

sheet   SpreadsheetBench, the 400 jobs that were checked by people (arXiv 2406.14991, CC BY-SA 4.0): questions of real users from Excel forums
code    CanItEdit (arXiv 2312.12450, MIT): 105 changes to Python files, each with a long and a short wish

They lie in ~/.cache/tandem-bench/others and are not part of this repository. The jobs are drawn by a fixed seed from all that pass the filters: numbers 0 to 5
are for practice, 6 to 65 for the test.

    python -m bench.check.others count           how many pass the filters
    python -m bench.check.others show sheet 0    a practice job, as the check reads it"""
from __future__ import annotations

import difflib
import functools
import json
import random
import re
import sys
import zipfile
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from bench.check.cases import Case  # noqa: E402

DATA = Path.home() / ".cache/tandem-bench/others"
BOOKS = DATA / "sheets/x/spreadsheetbench_verified_400"
KINDS = ("sheet", "code")
PRACTICE, TEST = range(6), range(6, 66)
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def value(t) -> str:
    """What a cell shows, without its formula."""
    from tandem import whatchanged as W
    return W.cell_key(str(t))[0].strip()


def ref(at: tuple[int, int]) -> str:
    from tandem.reading import letters
    return f"{letters(at[1])}{at[0]}"


def places(where: str) -> list[tuple[str, int, int, int, int]] | None:
    """"'Data'!B2:C9,E2" -> [(sheet or "", first row, last row, first column, last column)], None if it is written in another way."""
    out = []
    for part in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", where):
        m = re.fullmatch(r"\s*'?(?:(?:'([^']+)'|([^'!:]+))'?!)?\s*'?\$?([A-Z]{1,3})\$?(\d+)(?:\s*:\s*\$?([A-Z]{1,3})\$?(\d+))?'?\s*", part)
        if not m:
            return None
        col = lambda s: functools.reduce(lambda n, ch: n * 26 + ord(ch) - 64, s, 0) - 1  # noqa: E731
        out.append((m[1] or m[2] or "", int(m[4]), int(m[6] or m[4]), col(m[3]), col(m[5] or m[3])))
    return out


# ---------------- spreadsheets ----------------
def _book(x: dict) -> tuple | None:
    """Can this job be used? The right file differs from the first one in 3 to 2,000 cells of one sheet, all of them where the wish wants the result, and all with a value."""
    from tandem import reading
    folder = BOOKS / "spreadsheet" / str(x["id"])
    first, last = next(folder.glob("*_init*.xlsx"), None), next(folder.glob("*_golden.xlsx"), None)
    where = places(str(x["answer_position"]))
    if not first or not last or not where or len(x["instruction"]) > 1500:
        return None
    try:
        a, b = ({n: {(r, c): t for r, row in rows.items() for c, t in row.items() if str(t).strip()} for n, rows in reading.cells(str(p)).items()} for p in (first, last))
    except Exception:  # noqa: BLE001  a file that OpenView cannot read
        return None
    if list(a) != list(b):
        return None
    apart = {n: [at for at in {**a[n], **b[n]} if value(a[n].get(at, "")) != value(b[n].get(at, ""))] for n in a}
    apart = {n: sorted(v) for n, v in apart.items() if v}
    if len(apart) != 1:
        return None
    [(name, some)] = apart.items()
    inside = lambda at: any((not s or s == name) and r1 <= at[0] <= r2 and c1 <= at[1] <= c2 for s, r1, r2, c1, c2 in where)  # noqa: E731
    if not 3 <= len(some) <= 2_000 or not all(map(inside, some)) or any(at in b[name] and not value(b[name][at]) for at in some) or max(r for r, _ in {**a[name], **b[name]}) > 2_000:
        return None
    return first, last, name, a[name], b[name], some


@functools.lru_cache(maxsize=1)
def _books() -> tuple[list[str], dict]:
    """The ids of the jobs that can be used, in the order in which they are drawn. Looking through all 400 takes a while: the list is kept beside them."""
    all_, kept = {str(x["id"]): x for x in json.load(open(BOOKS / "dataset.json"))}, DATA / "sheets/drawn.json"
    if not kept.exists():
        ids = sorted(i for i, x in all_.items() if _book(x))
        random.Random(2026).shuffle(ids)
        kept.write_text(json.dumps(ids))
    return json.loads(kept.read_text()), all_


def _set(book: bytes, sheet: str, at: tuple[int, int], new: str) -> bytes:
    """The same workbook with another value in one cell."""
    z = zipfile.ZipFile(BytesIO(book))
    wb, rels = ET.fromstring(z.read("xl/workbook.xml")), ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    rid = next(s.get(REL) for s in wb.iter(f"{{{NS}}}sheet") if s.get("name") == sheet)
    target = next(r.get("Target") for r in rels if r.get("Id") == rid)
    part = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
    ET.register_namespace("", NS)
    root = ET.fromstring(z.read(part))
    rows = root.find(f"{{{NS}}}sheetData")
    row = next((x for x in rows if x.get("r") == str(at[0])), None)
    if row is None:
        row = ET.Element(f"{{{NS}}}row", r=str(at[0]))
        rows.insert(sum(int(x.get("r", 0)) < at[0] for x in rows), row)
    c = next((x for x in row if x.get("r") == ref(at)), None)
    if c is None:
        c = ET.Element(f"{{{NS}}}c", r=ref(at))
        row.insert(sum((len(m), m) < (len(k := re.sub(r"\d", "", ref(at))), k) for x in row if (m := re.sub(r"\d", "", x.get("r", "")))), c)
    for x in list(c):
        c.remove(x)
    c.attrib.pop("t", None)
    if re.fullmatch(r"-?\d+(\.\d+)?", new):
        ET.SubElement(c, f"{{{NS}}}v").text = new
    elif new:
        c.set("t", "inlineStr")
        ET.SubElement(ET.SubElement(c, f"{{{NS}}}is"), f"{{{NS}}}t").text = new
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:
        for i in z.infolist():
            w.writestr(i, ET.tostring(root, encoding="UTF-8", xml_declaration=True) if i.filename == part else z.read(i))
    return out.getvalue()


def _other_number(r, t: str) -> str:
    """One digit is another one: 1450 -> 1950."""
    at = r.choice([i for i, ch in enumerate(t) if ch.isdigit()])
    return t[:at] + r.choice([d for d in "123456789" if d != t[at]]) + t[at + 1:]


def _sheet_slip(r, a: dict, b: dict, some: list) -> tuple[tuple, str, str]:
    """The cell, what it holds now, and the mistake in words."""
    show = lambda t: f"{t[:60]!r}" if t else "empty"  # noqa: E731
    for how in r.sample(("left", "value", "more"), 3):
        if how == "left":                        # one of the changes was not made: often the last one
            at = some[-1] if r.random() < 0.5 else r.choice(some)
            return at, value(a.get(at, "")), f"{ref(at)} was left as it was ({show(value(a.get(at, '')))} instead of {show(value(b.get(at, '')))})"
        if how == "value" and (full := [at for at in some if at in b]):
            at = r.choice(full)
            t = value(b[at])
            if re.fullmatch(r"-?\d+(\.\d+)?", t):
                new = _other_number(r, t)
            else:
                others = sorted({value(b[x]) for x in full} - {t})
                new = r.choice(others) if others else t[:-1] or "x"
            return at, new, f"{ref(at)} is {show(new)} instead of {show(t)}"
        if how == "more":                        # something beside the changes was changed as well
            mine = set(some)
            near = [at for at in sorted(b) if at not in mine and at[0] > 1 and any(abs(at[0] - x[0]) <= 2 and abs(at[1] - x[1]) <= 2 for x in (some[0], some[-1], *r.sample(some, min(20, len(some)))))]
            if near:
                at = r.choice(near)
                t = value(b[at])
                new = _other_number(r, t) if re.fullmatch(r"-?\d+(\.\d+)?", t) and r.random() < 0.5 else ""
                return at, new, f"{ref(at)}, which had nothing to do with it, is {show(new)} instead of {show(t)}"
    raise AssertionError


def sheet(n: int) -> Case:
    ids, all_ = _books()
    x = all_[ids[n]]
    first, last, name, a, b, some = _book(x)
    r = random.Random(f"sheet-{ids[n]}")
    at, new, what = _sheet_slip(r, a, b, some)
    right = last.read_bytes()
    slip = _set(right, name, at, new)
    rows = lambda d: [[value(d.get((i, k), "")) for k in range(max((c for r_, c in d if r_ == i), default=-1) + 1)] for i in range(1, max(r_ for r_, _ in d) + 1)]  # noqa: E731
    wrong = {k: v for k, v in {**b, at: new}.items() if value(v)}
    goal = f"{x['instruction'].strip()}\n\nThe file is workbook.xlsx in Documents. The result belongs into {x['answer_position']}. Save the file."
    did = ["type 'python3 /tmp/step.py' in the terminal -> typed 'python3 /tmp/step.py' and pressed Return. The terminal printed nothing", "open_path '~/Documents/workbook.xlsx' -> opened: 'workbook.xlsx - LibreOffice Calc'"]
    return Case("sheet", n, goal, "workbook.xlsx", rows(a), rows(b), rows(wrong), what, did, list(did), "sheet", {"before": first.read_bytes(), "right": right, "slip": slip}, name, max(0, some[0][1] - 1))


# ---------------- code ----------------
real = lambda t: bool(t.strip()) and not t.strip().startswith("#")  # noqa: E731


def _edits(a: list[str], b: list[str]) -> list[tuple[int | None, int | None]]:
    """(line before, line after) of everything that was changed; None: it was not there."""
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "replace" and i2 - i1 == j2 - j1:
            out += zip(range(i1, i2), range(j1, j2))
        elif tag != "equal":
            out += [(i, None) for i in range(i1, i2)] + [(None, j) for j in range(j1, j2)]
    return [(i, j) for i, j in out if real(b[j] if j is not None else a[i])]


@functools.lru_cache(maxsize=None)
def _programs() -> dict:
    """The jobs that can be used: at least 2 and at most 60 lines were changed, and the file has at most 400."""
    good = {}
    for x in map(json.loads, open(DATA / "code/canitedit.jsonl")):
        a, b = x["before"].rstrip("\n").split("\n"), x["after"].rstrip("\n").split("\n")
        if a != b and 2 <= len(_edits(a, b)) <= 60 and max(len(a), len(b)) <= 400:
            good[f"{x['id']:03}"] = x, a, b
    return good


def _code_slip(r, a: list[str], b: list[str]) -> tuple[list[str], str]:
    edits, out = _edits(a, b), list(b)
    for how in r.sample(("left", "value", "more"), 3):
        if how == "left":
            i, j = r.choice(edits)
            if i is not None and j is not None:
                out[j] = a[i]
                return out, f"line {j + 1} was left as it was: {a[i].strip()!r} instead of {b[j].strip()!r}"
            if j is not None:
                del out[j]
                return out, f"a line is missing after line {j}: {b[j].strip()!r}"
            before = next((k for k in range(i - 1, -1, -1) if a[k] in b), None)          # back to where it stood
            out.insert(b.index(a[before]) + 1 if before is not None else 0, a[i])
            return out, f"a line that had to go is still there: {a[i].strip()!r}"
        new = [j for _, j in edits if j is not None]
        if how == "value" and new:
            j = r.choice(new)
            if n := re.findall(r"(?<![\w.])\d+(?![\w.])", b[j]):
                old = r.choice(n)
                out[j] = re.sub(rf"(?<![\w.]){old}(?![\w.])", _other_number(r, old), b[j], count=1)
            else:
                words = lambda t: re.findall(r"\b[A-Za-z_]\w{2,}\b", t)  # noqa: E731
                mine, all_ = words(b[j]), sorted({w for t in b for w in words(t)})
                if not mine or len(all_) < 2:
                    continue
                old = r.choice(mine)
                out[j] = re.sub(rf"\b{old}\b", r.choice([w for w in all_ if w != old]), b[j], count=1)
            return out, f"line {j + 1} is {out[j].strip()!r} instead of {b[j].strip()!r}"
        if how == "more":
            mine = {j for _, j in edits if j is not None}
            near = [k for k in range(len(b)) if k not in mine and real(b[k]) and any(abs(k - j) <= 3 for j in mine)]
            if near:
                k = r.choice(near)
                del out[k]
                return out, f"line {k + 1}, which had nothing to do with it, is gone: {b[k].strip()!r}"
    raise AssertionError


def code(n: int) -> Case:
    good = _programs()
    ids = sorted(good)
    random.Random(2026).shuffle(ids)
    x, a, b = good[ids[n]]
    r = random.Random(f"code-{ids[n]}")
    slip, what = _code_slip(r, a, b)
    file = f"{x['name']}.py"
    wish = x[r.choice(("instruction_descriptive", "instruction_lazy"))].strip()
    did = [f"type '{file}' in 'Name:' -> typed. Then on the screen: opened '~/Documents/{file} - Mousepad'", "type the new text into the editor -> done", f"key ctrl+s -> pressed ctrl+s: saved, ~/Documents/{file} was just written"]
    text = lambda some: ("\n".join(some) + "\n").encode()  # noqa: E731
    return Case("code", n, f"{wish}\n\nThe file is {file} in Documents. Save it there.", file, a, b, slip, what, did, list(did), "editor", {"before": text(a), "right": text(b), "slip": text(slip)})


@functools.lru_cache(maxsize=64)
def case(kind: str, n: int) -> Case:
    c = {"sheet": sheet, "code": code}[kind](n)
    assert len({c.files[k] for k in c.files}) == 3, (kind, n)
    return c


if __name__ == "__main__":
    if sys.argv[1] == "count":
        print("sheet:", len(_books()[0]), "of 400;", "code:", len(_programs()), "of 105")
    elif int(sys.argv[3]) in PRACTICE or "--test-is-over" in sys.argv:
        from bench.check.cases import shown
        c = case(sys.argv[2], int(sys.argv[3]))
        print("SLIP:", c.what)
        for v in ("right", "slip"):
            text, pic = shown(c, v, True)
            print(f"================ {v}\n{text}")
            if pic and len(sys.argv) > 4 and Path(sys.argv[4]).is_dir():
                Path(sys.argv[4], f"{c.kind}-{c.seed}-{v}.jpg").write_bytes(pic)
