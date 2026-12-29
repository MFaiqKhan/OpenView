"""Spreadsheets: what stands in the cells, and writing into them by their names (B2, C2:C30) instead of by clicks.

Cells are reached through the Name Box of the program, typed like a person types, and read back afterwards."""
from __future__ import annotations

import difflib
import re
import time

from . import a11y
from .elements import col_number

REF = re.compile(r"^(?:(?P<sheet>'[^']+'|[^'!.:]+)[!.])?\$?(?P<c1>[A-Za-z]{1,3})\$?(?P<r1>\d{1,7})(?::\$?(?P<c2>[A-Za-z]{1,3})\$?(?P<r2>\d{1,7}))?$")
WHOLE = re.compile(r"^(?:\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3}|\$?\d{1,7}:\$?\d{1,7})$")
BAD = re.compile(r"^(#[A-Z/0]+[!?]?|Err:\d+|#N/A|#ERROR in .*)$", re.S)


def col_name(c: int) -> str:
    s = ""
    c += 1
    while c:
        c, r = divmod(c - 1, 26)
        s = chr(65 + r) + s
    return s


def parse_ref(text: str) -> tuple[str, int, int, int, int] | None:
    """'Sheet2!B2:C9' -> (sheet, row, column, last row, last column), counted from 0."""
    m = REF.match(str(text or "").strip())
    if not m:
        return None
    r1, c1 = int(m["r1"]) - 1, col_number(m["c1"])
    r2, c2 = (int(m["r2"]) - 1, col_number(m["c2"])) if m["r2"] else (r1, c1)
    if min(r1, r2) < 0:
        return None
    return (m["sheet"] or "").strip("'"), min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)


def spans(numbers: list[int], name=str) -> str:
    """[3, 6, 7, 8] -> '3, 6-8'"""
    out: list[list[int]] = []
    for n in numbers:
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(name(a) if a == b else f"{name(a)}-{name(b)}" for a, b in out)


def ref_name(r1: int, c1: int, r2: int | None = None, c2: int | None = None) -> str:
    one = f"{col_name(c1)}{r1 + 1}"
    return one if r2 is None or (r1, c1) == (r2, c2) else f"{one}:{col_name(c2)}{r2 + 1}"


def table_text(cells: dict[tuple[int, int], str], limit: int = 12000) -> str:
    """One line per row, only cells that hold something: 'row 2: A=Ann | C=12'."""
    rows: dict[int, list[str]] = {}
    for (r, c), v in sorted(cells.items()):
        v = " ".join(str(v).split())
        if v:
            rows.setdefault(r, []).append(f"{col_name(c)}={v[:120]}")
    lines = [f"row {r + 1}: " + " | ".join(v) for r, v in rows.items()]
    if sum(map(len, lines)) + len(lines) <= limit:
        return "\n".join(lines)
    head, size = [], 0
    for ln in lines:
        if size + len(ln) > limit * 0.75:
            break
        head.append(ln)
        size += len(ln) + 1
    tail, size = [], 0
    for ln in reversed(lines[len(head):]):
        if size + len(ln) > limit * 0.25:
            break
        tail.append(ln)
        size += len(ln) + 1
    gone = lines[len(head):len(lines) - len(tail)]
    if gone:
        a, b = (int(x.split(":")[0].split()[1]) for x in (gone[0], gone[-1]))
        head.append(f"[... {len(gone)} more rows like these, row {a} to row {b} ...]" if b - a + 1 == len(gone) else f"[... row {a} to row {b} are left out here ...]")
    return "\n".join(head + tail[::-1])


def same_value(sent: str, shown: str) -> bool:
    """Does the cell show what was typed? Numbers may be shown in another format (1000 as 1,000.00 or 1.000,00; 0.5 as 50%)."""
    if sent == shown or sent.lower() == shown.lower():
        return True
    norm = lambda t: t.replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"').replace("\u00a0", " ").strip()  # noqa: E731
    if norm(sent) == norm(shown):
        return True

    def num(t):
        t = re.sub(r"[\s$€£¥%]", "", t)
        for cand in (t.replace(",", ""), t.replace(".", "").replace(",", ".")):
            try:
                return float(cand)
            except ValueError:
                continue
        return None
    a, b = num(sent), num(shown)
    if a is None or b is None:
        return False
    # the cell may round what it shows (3.14159 as 3.14), or show a share as percent
    return any(abs(a * k - b) <= 1e-6 * max(1, abs(b)) or any(abs(round(a * k, d) - b) < 1e-9 for d in range(6)) for k in (1, 100))


def as_rows(v) -> list[list[str]]:
    """Small mistakes of the model: one value, or one flat list, instead of a list of rows."""
    if not isinstance(v, list):
        v = [[v]]
    elif not any(isinstance(x, list) for x in v):
        v = [v]
    return [["" if x is None else str(x) for x in (r if isinstance(r, list) else [r])] for r in v]


RANGE = re.compile(r"(?:\$?'?([^\W\d][\w ]*?)'?[.!])?(?<![A-Za-z0-9])\$?([A-Za-z]{1,3})\$?(\d{1,7}):\$?([A-Za-z]{1,3})\$?(\d{1,7})(?!\w)")


class Sheets:
    """Part of the agent: set_cells, fill_cells, select_cells."""
    _name_box = None

    def _sheet(self):
        """The table of the spreadsheet in front (None if there is none)."""
        if self._front_hidden():
            return None
        title = self._front_title()
        found = [e for e in self.b.snapshot() if e.role == "sheet" and (not e.win or e.win == title)]
        return found[0] if found else None

    @staticmethod
    def _cell_field(els):
        """The field that names the selected cells. LibreOffice gives it no name of its own."""
        sheet = next((e for e in els if e.role == "sheet"), None)
        return sheet and next((e for e in els if e.role in ("text", "entry", "editbar", "combo box") and e.name in ("", "Name Box") and e.layer and
                               e.win in ("", sheet.win) and e.box[1] < sheet.box[1] and parse_ref(e.value)), None)

    def _typing_cell(self):
        """(the Name Box, the cell) that text typed without naming a field goes into; None if the keyboard is elsewhere."""
        els = list(self._elements.values())
        if self._front_hidden() or any(e.layer == 0 for e in els) or \
                any("focused" in e.states and e.role in ("text", "entry", "editbar", "combo box", "spin button") for e in els):
            return None
        f = self._cell_field(els)
        return f and (f, f.value.strip().split(":")[0])

    def _read_cells(self, el):
        """Fill in what the cells show, for the model."""
        try:
            cells, all_of_it = a11y.read_sheet(el)
        except Exception as e:  # noqa: BLE001
            self._rec.event("sheet_error", error=repr(e))
            return
        more = "" if all_of_it else self._how_far(el, cells)
        if all_of_it:
            self.__dict__.pop("_whole", None)
        el.value = table_text(cells) + more + self._hidden_text(el) + \
            ("\n[these are the values as stored: LibreOffice does not tell its number formats (decimals, thousands, currency, dates) here, "
             "so 40 may well show as 40.00. Ctrl+1 on a cell shows its format code]" if cells and "office" in (el.app or "").lower() else "")

    def _how_far(self, el, cells) -> str:
        """Behind the cells of a sheet that is too long to be read whole: where it really ends. Without it the last row that is listed looks like the end."""
        self._whole = None
        try:
            last = a11y.last_row(el, cells) if cells and hasattr(a11y, "last_row") else None
        except Exception:  # noqa: BLE001
            last = None
        if last is None:
            return "\n[there is more in this sheet; go there with select_cells to read it]"
        rows, cols = [k[0] for k in cells], [k[1] for k in cells]
        self._whole = el.win, el.name, min(rows), min(cols), last, max(cols)
        return f"\n[NOT all rows are listed here. The sheet goes on to row {last + 1}: all its data is {ref_name(min(rows), min(cols), last, max(cols))}. " \
            "Use that range when all rows are meant; go to a row with select_cells to read it]"

    def _stops_short(self, act: dict, outcome: str) -> str:
        """A range that begins at the top of a long sheet and ends in the middle of it: usually where the list on the screen ended."""
        whole = self.__dict__.get("_whole")
        a = act.get("action")
        if not whole or a not in ("select_cells", "type", "set_cells", "fill_cells") or outcome.startswith(("NOT", "error")):
            return ""
        sheet, top, left, last, right = whole[1:]
        for m in RANGE.finditer(" ".join(str(act.get(k) or "") for k in ("range", "text", "rows", "formula"))):
            r1, r2 = sorted((int(m[3]) - 1, int(m[5]) - 1))
            c1, c2 = sorted(map(col_number, (m[2].upper(), m[4].upper())))
            other = m[1] and sheet and not re.search(rf"(?<!\w){re.escape(m[1])}(?!\w)", sheet)
            if other or r1 > top + 1 or r2 - r1 < 20 or r2 >= last or c1 > right or c2 < left or \
                    re.search(rf"(?<!\d){r2 + 1}(?!\d)", self.ledger.text):
                continue
            return f". NOTE: {m[0].replace('$', '')} stops at row {r2 + 1}, but the data of this sheet goes on to row {last + 1}. If all rows are meant, end it there: " \
                f"{ref_name(r1, c1, last, c2)}"
        return ""

    def _hidden_text(self, el) -> str:
        """A hidden row still tells its cells, so the list above would look as if hiding it had done nothing."""
        try:
            rows, cols = a11y.hidden(el) if hasattr(a11y, "hidden") else ([], [])
        except Exception:  # noqa: BLE001
            return ""
        parts = ([f"rows {spans([r + 1 for r in rows])}"] if rows else []) + ([f"columns {spans(cols, col_name)}"] if cols else [])
        return f"\n[hidden on the screen now: {' and '.join(parts)}]" if parts else ""

    def _go_to(self, ref: str) -> str | None:
        """Select cells through the Name Box. Returns what went wrong, or None."""
        ref = ref.replace("!", ".").strip()
        self.b.key("ctrl+shift+t")
        box, t0 = None, time.time()
        while box is None and time.time() - t0 < 1.5:
            time.sleep(0.04)
            box = a11y.name_box(self.b.scope_pids(), self._name_box)
        self._name_box = box
        if box is None:
            return "the Name Box did not open"
        self.b.key("ctrl+a")
        if self._type(ref) < len(ref):
            return "stopped while typing: the user spoke, took the mouse or changed the window"
        self.b.key("Return")
        time.sleep(0.12)
        return None

    def _put(self, text: str) -> bool:
        """Type one cell. The program may finish the word from other cells: Delete takes that suggestion away."""
        text = text.replace("\n", " ")
        if self._type(text) < len(text):
            return False
        if text and not text.startswith("="):
            self.b.key("Delete")
        return True

    def _cells_back(self, r1, c1, r2, c2, said: str) -> str:
        time.sleep(0.25)
        el = self._sheet()
        if el is None:
            return said + ". Look at the screen: a question may be open"
        last, right = min(r2, r1 + 39), min(c2, c1 + 15)
        now = a11y.read_cells(el, r1, c1, last, right, errors=True)
        wrong = [f"{ref_name(*k)} shows {v}" for k, v in now.items() if BAD.match(v.strip())]
        if c1 < 12 and last - r1 < 25:     # whole rows and the row above: a total in the wrong column is seen only beside its neighbours
            now = {**a11y.read_cells(el, max(0, r1 - 1), 0, last, max(right, 7)), **now}
            return f"{said}. These rows show now, from column A on:\n{table_text(now, 2500) or '(all empty)'}" + (f"\nERRORS: {', '.join(wrong[:6])}: correct the formula" if wrong else "")
        return f"{said}. These cells show now:\n{table_text(now, 1500) or '(all empty)'}" + (f"\nERRORS: {', '.join(wrong[:6])}: correct the formula" if wrong else "")

    def _cells_held(self, r1, c1, r2, c2) -> dict:
        """What stands there before it is written over."""
        el = self._sheet()
        return a11y.read_cells(el, r1, c1, min(r2, r1 + 39), min(c2, c1 + 15)) if el is not None else {}

    @staticmethod
    def _written_over(held: dict, now) -> str:
        """Somebody's heading under a column of new formulas is lost without a word otherwise. now(r, c) = what was written there, "" for nothing."""
        lost = [f"{ref_name(*k)} had {v[:40]!r}" for k, v in sorted(held.items()) if v.strip() and (new := now(*k)) and new.strip() != v.strip()]
        if not lost:
            return ""
        return f"\nWRITTEN OVER, these were not empty: {', '.join(lost[:10])}{f' and {len(lost) - 10} more' if len(lost) > 10 else ''}. If one of them should have stayed, write it back"

    def _ready_for_cells(self, act: dict, key: str):
        ref = parse_ref(act.get(key))
        if ref is None and not (act.get("action") == "select_cells" and WHOLE.match(str(act.get(key) or "").strip())):
            return None, f'error: give "{key}" as a cell like B2 or a range like B2:C9'
        if self._sheet() is None:
            return None, "error: no spreadsheet is in front, or a dialog is open over it. Open the file or close the dialog first"
        if any(e.layer == 0 for e in self._elements.values()):
            self.b.key("Escape")
            time.sleep(0.15)
        wrong = self._go_to(str(act[key]).strip())
        return (ref, f"error: {wrong}") if wrong else (ref, None)

    def _set_cells(self, act: dict) -> str:
        rows = as_rows(act.get("rows") if act.get("rows") is not None else act.get("text"))
        ref, wrong = self._ready_for_cells({**act, "cell": str(act.get("cell") or "").split(":")[0]}, "cell")
        if wrong:
            return wrong
        if wrong := self._marks_by_eye(rows):
            return wrong
        _, r0, c0, _, _ = ref
        wide = max(len(r) for r in rows)
        held = self._cells_held(r0, c0, r0 + len(rows) - 1, c0 + wide - 1)
        for i, row in enumerate(rows):
            if i and (wrong := self._go_to(ref_name(r0 + i, c0)) if len(row) > 1 or len(rows[i - 1]) > 1 or not rows[i - 1][0] else None):
                return f"error: {wrong}; {i} of {len(rows)} rows are written"
            gaps = any(not v for v in row[:-1]) and any(row)
            for j, v in enumerate(row):
                if gaps:          # a cell to leave as it is: Tab over an empty entry does not always move on, so go to each cell by name
                    if not v:
                        continue
                    if wrong := self._go_to(ref_name(r0 + i, c0 + j)):
                        return f"error: {wrong}; stopped at {ref_name(r0 + i, c0 + j)}"
                if v and not self._put(v):
                    self.b.key("Escape")
                    return f"stopped at {ref_name(r0 + i, c0 + j)}: the user spoke, took the mouse or changed the window"
                self.b.key("Return" if gaps or j == len(row) - 1 else "Tab")
        return self._cells_back(r0, c0, r0 + len(rows) - 1, c0 + wide - 1, f"wrote {ref_name(r0, c0, r0 + len(rows) - 1, c0 + wide - 1)}") + \
            self._written_over(held, lambda r, c: rows[r - r0][c - c0] if c - c0 < len(rows[r - r0]) else "") + self._copy_slips(r0, c0, rows) + \
            self._not_as_sent(r0, c0, rows)

    def _not_as_sent(self, r0: int, c0: int, rows: list[list[str]]) -> str:
        """Read every written cell back and name those that do not hold what was sent. A value that went one cell too far
        (a Tab that did not move, a word the program finished) shifts a whole row, and nothing else would say so."""
        el = self._sheet()
        if el is None:
            return ""
        last = min(r0 + len(rows) - 1, r0 + 39)
        now = a11y.read_cells(el, r0, c0, last, min(c0 + max(len(r) for r in rows) - 1, c0 + 15))
        off = []
        for i, row in enumerate(rows[:last - r0 + 1]):
            for j, v in enumerate(row[:16]):
                if not v or v.startswith("="):
                    continue
                got = (now.get((r0 + i, c0 + j)) or "").strip()
                if not same_value(v.strip(), got):
                    off.append(f"{ref_name(r0 + i, c0 + j)} shows {got[:30]!r} (sent {v.strip()[:30]!r})")
        if not off:
            return ""
        return (f"\nNOT AS SENT: {', '.join(off[:8])}{f' and {len(off) - 8} more' if len(off) > 8 else ''}. "
                "Values may have gone into the wrong cells: check the rows above and write the wrong cells again")

    def _copy_slips(self, r0: int, c0: int, rows: list[list[str]]) -> str:
        """Text copied by hand from a cell in the same row, with a letter changed: the model "corrects" a misspelt source
        (OSWorld 66: DuMBloDoRE became Dumbledore). Case, spaces and punctuation may change; letters may not."""
        el = self._sheet()
        if el is None:
            return ""
        try:
            near = a11y.read_cells(el, r0, 0, r0 + min(len(rows), 40) - 1, max(c0 + max(len(r) for r in rows), 15))
        except Exception:  # noqa: BLE001
            return ""
        bare = lambda t: re.sub(r"[\W_]+", "", t).lower()      # noqa: E731
        slips = []
        for i, row in enumerate(rows[:40]):
            for j, v in enumerate(row):
                w = bare(v or "")
                if len(w) < 6 or str(v).startswith("="):
                    continue
                for (r, c), src in near.items():
                    if r != r0 + i or c == c0 + j:
                        continue
                    s = bare(src)
                    if s and s != w and abs(len(s) - len(w)) <= 2 and difflib.SequenceMatcher(None, s, w).ratio() >= 0.88:
                        slips.append(f"{ref_name(r0 + i, c0 + j)} {v!r} but {ref_name(r, c)} has {src.strip()[:60]!r}")
                        break
        if not slips:
            return ""
        return (f"\nLETTERS DIFFER from the cell in the same row: {'; '.join(slips[:6])}. If these are copies, the source's spelling must stay, "
                "even when it looks like a typo: put them right, or let a formula do it (for example =PROPER(TRIM(B2)) filled down)")

    def _marks_by_eye(self, rows: list[list[str]]) -> str:
        """Many cells with the same two or three values (1 and 0, yes and no): the result of comparing things. A model that compares
        them in its head gets most rows wrong (OSWorld 178: nine of nine, three times). Said once; values that were printed pass."""
        cells = [v for r in rows for v in r if v and not v.startswith("=")]
        if self._marks_said or len(cells) < 20 or not 2 <= len(set(cells)) <= 3 or len(rows) < 3:
            return ""
        bare = lambda t: re.sub(r"[\W_]+", "", t).lower()      # noqa: E731
        seen = bare(" ".join(self._seen_text.values()))
        if all(bare("".join(v for v in r if not v.startswith("="))) in seen for r in rows):
            return ""
        self._marks_said = True
        return (f"NOT written yet: {len(cells)} cells that hold only {' / '.join(sorted(set(cells)))}. If you compared these by reading, some are wrong. Let the computer compare: "
                "one command in the terminal that reads both files and prints the finished rows, then copy what it printed; or put the raw values into free cells and compare with a formula. "
                "If a command or formula already gave you exactly these values, send the same set_cells again.")

    def _fill_cells(self, act: dict) -> str:
        text = str(act.get("text") or "")
        if not text:
            return "error: give the text or formula for the first cell; to empty cells use select_cells and key Delete"
        ref, wrong = self._ready_for_cells(act, "range")
        if wrong:
            return wrong
        held = self._cells_held(*ref[1:])
        if not self._put(text):
            self.b.key("Escape")
            return "stopped while typing: the user spoke, took the mouse or changed the window"
        self.b.key("alt+Return")
        return self._cells_back(*ref[1:], f"filled {ref_name(*ref[1:])} with {text[:80]!r} (cell names in it move along)") + self._written_over(held, lambda r, c: text)

    def _select_cells(self, act: dict) -> str:
        first, *more = [x for x in re.split(r"\s*[;,~]\s*", str(act.get("range") or "").strip()) if x] or [""]
        for ref in more:
            if parse_ref(ref) is None and not WHOLE.match(ref):
                return f'error: {ref!r} is not a cell like B2 or a range like B2:C9, 3:3 or A:A; nothing was selected'
        if more and not hasattr(a11y, "cell_box"):
            return "error: select one range at a time on this system"
        _, wrong = self._ready_for_cells({**act, "range": first}, "range")
        if wrong:
            return wrong
        for i, ref in enumerate(more):
            if wrong := self._select_more(ref):
                return f"selected only {'; '.join([first, *more[:i]])}: {ref} {wrong}"
        return f"selected {'; '.join([first, *more])}" + (". They stay selected until you click or select something else: use a key, a button or a menu now" if more else "")

    def _select_more(self, ref: str) -> str | None:
        """Add cells, rows or columns to the selection, as people do it: with ctrl and the mouse. Returns what went wrong, or None."""
        ends = [x.replace("$", "") for x in ref.split(":")] if WHOLE.match(ref) else None
        if ends is None:
            _, r1, c1, r2, c2 = parse_ref(ref)
        elif ends[0].isdigit():
            r1, r2 = sorted(int(x) - 1 for x in ends)
        else:
            c1, c2 = sorted(map(col_number, ends))
        seen = None
        for _ in range(60):
            el = self._sheet()
            if el is None or self.stop_event.is_set():
                return "was not added: a dialog or another window is in front" if el is None else "was not added: stopped"
            top, left, end, _ = a11y.in_view(el)
            if ends and not ends[0].isdigit():
                r1 = r2 = top
            elif ends:
                c1 = c2 = left
            a, b = a11y.cell_box(el, r1, c1), a11y.cell_box(el, r2, c2)
            if a and b:
                break
            if r2 - r1 > end - top or (not all(any(a11y.cell_box(el, r, c) for r in range(top, end + 1)) for c in (c1, c2))):
                return "was not added: it is not on the screen together. Use smaller ranges"
            if (top, end) == seen or top <= r1 and r2 < end:
                return "was not added: it is hidden, or there is no such cell"
            seen = top, end
            x, y = self._safe_point(el.box[0] + el.box[2] // 2, el.box[1] + el.box[3] // 2)
            self.b.scroll(x, y, max(1, (r2 - end) // 3) if r2 >= end else -max(1, (top - r1) // 3))
            time.sleep(0.12)
        else:
            return "was not added: it did not come into view"
        def spot(x, y, w, h):
            if not ends:
                return x + w // 2, y + h // 2
            return (el.box[0] - 18, y + h // 2) if ends[0].isdigit() else (x + w // 2, el.box[1] - 9)      # the row numbers stand left of the cells, the letters above them
        p, q = spot(*a), spot(*b)
        p, q = self._safe_point(*p), self._safe_point(*q)
        if p == q:
            self.b.click(*p, add=True)
        else:
            self.b.drag(*p, *q, add=True)
        time.sleep(0.08)
        return None
