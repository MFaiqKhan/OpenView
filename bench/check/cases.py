"""Does the last check notice a small slip? Made-up jobs, each with the right result and with one small mistake of the kind that real runs made: the last
row left out, done twice, the neighbour changed as well. Names, sizes and places come from a seed.

case(kind, seed) -> the job. shown(case, version, changed) -> what the second look gets to read, made by OpenView's own code (Agent.observe) from a
stand-in desktop, and a drawn picture of the window. `changed` switches the lines of sofar.py on or off; everything else is the same.

Every second seed makes a long file, as real ones are: 120 to 200 lines, 250 to 400 rows, 50 paragraphs, 30 slides. Then the window shows only a part of it,
around the last place that was changed, and a long text reaches the last check shortened, by the same rules as in a real run."""
from __future__ import annotations

import io
import os
import random
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

NAMES = "Ayesha Bilal Carla Daniel Elif Farhan Greta Hamza Ines Jonas Kiran Lukas Maryam Nadia Omar Petra Rafael Sana Umair Vera Walid Yusuf Zoe Anton Beata Chidi Dunya Emre Fatima Goran Hana".split()
GOODS = "notebook|desk lamp|stapler|water bottle|backpack|umbrella|kettle|pen set|calendar|wall clock|scissors|mouse pad|phone stand|cushion|candle|paper tray|coat hook|door mat|tea towel|bread box|flower pot|picture frame|step stool|tape measure|garden hose|bike pump".split("|")
JOBS = "book the hall|call the printer|order the chairs|print the badges|pay the deposit|water the plants|return the keys|check the projector|buy batteries|clean the kitchen|update the poster|collect the forms|ask about parking|send the map|label the boxes|charge the radios|count the cups|fix the banner|test the microphones|write the thank-you notes".split("|")
MONTHS = "January February March April May June July August September October November December".split()
LAST = "Khan Rossi Novak Silva Weber Haddad Okoye Larsen Moreau Demir Costa Petrov Malik Jansen Santos Kaya Berg Farouk Lopez Iqbal Horvat Nilsen Greco Aziz".split()
TOWNS = "Lahore Porto Leeds Turin Graz Izmir Karachi Bergen Lyon Ghent Split Oulu Cork Malmo Bari Multan Tampa Quito Hanoi Accra".split()
LOOKS = "blue|red|green|black|white|grey|small|large|folding|steel|wooden|yellow|plain|striped|light|heavy|round|square|old|brown".split("|")
KINDS = ("indent", "replace", "remove", "append", "setting", "formula", "correct", "sort", "twins", "blanks", "date", "paragraph", "total",       # sofar.py and places.py were improved while
         "slide", "people", "raised", "ticks", "moved", "section")                                                                              # looking at all of these: others.py has unseen ones


@dataclass
class Case:
    kind: str
    seed: int
    goal: str
    file: str
    before: list
    right: list
    slip: list
    what: str                                     # the mistake, in words
    did: list = field(default_factory=list)       # the log of the right run
    did_slip: list = field(default_factory=list)
    window: str = "none"                          # code, editor, sheet, document, slides, none
    files: dict = field(default_factory=dict)     # others.py: real files, as they are: before, right, slip
    sheet: str = "Sheet1"
    left: int = 0                                 # the first column that the window shows


class Dice(random.Random):
    big = False                  # a long file

    def size(self, few: tuple, many: tuple) -> int:
        return self.randint(*(many if self.big else few))

    def people(self, n: int) -> list[str]:
        return self.sample([f"{a} {b}" for a in NAMES for b in LAST] if self.big else NAMES, n)

    def goods(self, n: int) -> list[str]:
        return self.sample([f"{a} {b}" for a in LOOKS for b in GOODS] if self.big else GOODS, n)

    def jobs(self, n: int) -> list[str]:
        return self.sample([f"{a} in {b}" for a in JOBS for b in TOWNS] if self.big else JOBS, n)


SAVED = "key ctrl+s -> pressed ctrl+s: saved, ~/Documents/{} was just written"


# ---------------- texts ----------------
def indent(r):
    word = r.choice(("total", "count", "find_best", "merge", "clean"))
    n = r.size((9, 15), (90, 150))
    pool = [f"{a}_{k} = {b}_{k - 1} {op} {r.randint(2, 99)}" for k, (a, b, op) in enumerate(((r.choice(("low", "high", "step", "best", "rest")), r.choice(("low", "high", "step")), r.choice("+-*")) for _ in range(n)), 1)] if r.big else [f"{a} = {b}" for a, b in zip("low high step best rest left right size first last".split(), ("0", "len(items)", "1", "None", "[]", "0", "len(items) - 1", "0", "items[0]", "items[-1]"))] + \
        [f"items.append({x})" for x in ("low", "best", "step")] + ["step += 1", "best = max(best, step)", "rest.extend(items)", "low, high = high, low"]
    body = r.sample(pool, n)
    before = [f"def {word}(items):", *body, f"print({word}([3, 1, 2]))"]
    a, b = 2, n + 1
    if r.big:
        a = r.randint(3, 40)
        b = a + r.randint(9, 45)
    elif r.random() < 0.5:
        b -= r.randint(1, 3)
    tab = lambda upto, times=1, start=a: [("    " * times + x) if start <= i <= upto else x for i, x in enumerate(before, 1)]  # noqa: E731
    how = r.choice(("short", "twice", "long"))
    down = lambda k: [f"key shift+Down -> pressed shift+Down {k} times"] if r.big else ["key shift+Down -> pressed shift+Down"] * k  # noqa: E731
    keys = lambda k: [f"click seen text '{before[a - 1][:12]}' -> click at grid (118,161). Then on the screen: push button 'Ln 1, Col 1' now reads 'Ln {a}, Col 3'", "key Home -> pressed Home", *  # noqa: E731
        down(k), "key Tab -> pressed Tab. Then on the screen: page tab 'Explorer (Ctrl+Shift+E)' now reads 'Explorer (Ctrl+Shift+E) - 1 unsaved file'"]
    slip = {"short": tab(b - 1), "twice": tab(b, 2), "long": tab(b + 1)}[how]
    steps = {"short": keys(b - a), "twice": [*keys(b - a + 1), "key Tab -> pressed Tab"], "long": keys(b - a + 2)}[how]
    return Case("indent", 0, f"Please increase the indent of line {a} to line {b} in {word}.py by one tab, and save it.", f"{word}.py", before, tab(b), slip,
                {"short": f"line {b} was left out", "twice": "indented twice", "long": f"line {b + 1} was indented as well"}[how], keys(b - a + 1), steps, "code")


def _notes(r, n):
    who = r.sample(NAMES, 8)
    return who, [f"{r.randint(8, 18)}:{r.choice(('00', '15', '30', '45'))} {who[r.randrange(1, 8)]}: {j}" for j in r.jobs(n if r.big else min(n, len(JOBS)))]


def replace(r):
    old, new = r.sample(("Rose", "Mark", "Grace", "Will", "Dawn", "Frank"), 2)
    who, text = _notes(r, r.size((15, 20), (120, 200)))
    inside = {"Rose": "Rosewood Street", "Mark": "Market Square", "Grace": "the Graceland room", "Will": "Willow Lane", "Dawn": "the Dawnfield bus", "Frank": "the Frankfurt box"}[old]
    at = sorted(r.sample(range(1, len(text)), r.size((4, 6), (8, 14))))
    for k, i in enumerate(at):
        text[i] = r.choice((f"{text[i]} ({old} has the key)", f"{text[i]}, then tell {old}", f"{text[i]} with {old}'s car"))
    spare = r.choice([i for i in range(1, len(text)) if i not in at])
    text[spare] += f" at {inside}"
    swap = lambda some: [x.replace(f"{old} ", f"{new} ").replace(f"{old}'s", f"{new}'s") if i in some else x if not x.endswith(old) or i not in some else x for i, x in enumerate(text)]  # noqa: E731
    fix = lambda some: [(x[:-len(old)] + new if x.endswith(old) else x) if i in some else x for i, x in enumerate(swap(some))]  # noqa: E731
    how = r.choice(("one left", "inside"))
    right = fix(at)
    if how == "one left":
        slip, what = fix([i for i in at if i != at[-1]]), f"line {at[-1] + 1} still says {old}"
    else:
        slip, what = [x.replace(old, new) if i == spare else x for i, x in enumerate(right)], f"{inside} was changed as well"
    did = [f"key ctrl+h -> pressed ctrl+h. Then on the screen: opened: 'Find and Replace', text 'Search for:', text 'Replace with:'", f"type '{old}' in 'Search for:' -> typed '{old}'", f"type '{new}' in 'Replace with:' -> typed '{new}'",
           *["click push button 'Replace' -> clicked"] * (len(at) + 1), "key Escape -> pressed Escape. Then on the screen: closed again"]
    return Case("replace", 0, f"{old} cannot come, {new} does her jobs. Write {new} instead of {old} everywhere in plan.txt; names of streets and rooms stay as they are.", "plan.txt", text, right, slip, what, did, list(did), "editor")


def remove(r):
    _, text = _notes(r, r.size((14, 20), (120, 200)))
    done = sorted(r.sample(range(len(text)), r.size((4, 7), (12, 24))))
    text = [x + " (done)" if i in done else x for i, x in enumerate(text)]
    right = [x for i, x in enumerate(text) if i not in done]
    if r.random() < 0.5:
        left = r.choice(done[1:])
        slip, what = [x for i, x in enumerate(text) if i not in done or i == left], f"line {left + 1} is done and still there"
    else:
        extra = r.choice([i for i in range(len(text)) if i not in done])
        slip, what = [x for i, x in enumerate(text) if i not in done and i != extra], f"line {extra + 1} is gone and was not done"
    did = [x for i in done for x in (f"click text -> click in line {i + 1}", "key ctrl+shift+k -> pressed ctrl+shift+k")]
    return Case("remove", 0, "Take all jobs that are marked as done out of jobs.txt. The others stay in their order.", "jobs.txt", text, right, slip, what, did, list(did), "editor")


def append(r):
    who, text = _notes(r, r.size((10, 18), (120, 200)))
    new = f"{r.randint(8, 18)}:30 {who[0]}: {r.choice(('bring the ladder', 'lock the gate', 'feed the cat', 'switch off the lights'))}"
    right = [*text, new]
    slip, what = ([*text, new, new], "the line was added twice") if r.random() < 0.5 else ([*text[:-1], text[-1] + new], "it was glued to the last line")
    did = [f"key ctrl+End -> pressed ctrl+End", f"type '{new}' -> typed '{new}'"]
    return Case("append", 0, f'Add the line "{new}" at the end of rota.txt.', "rota.txt", text, right, slip, what, did, did + ([f"type '{new}' -> typed '{new}'"] if slip[-1] == new and slip[-2] == new else []), "editor")


def setting(r):
    port, other, new = r.sample(range(3000, 9900), 3)
    keys = [f"name = {r.choice(('orders', 'library', 'garden'))}", "host = 0.0.0.0", f"port = {port}", f"metrics_port = {port}", f"admin_port = {other}", f"workers = {r.randint(2, 9)}", "debug = false",
            f"timeout = {r.randint(10, 90)}", f"retries = {r.randint(1, 6)}", "log_level = info", f"cache_mb = {r.randint(64, 900)}"]
    if r.big:
        keys += [f"{a}_{b} = {r.randint(1, 900)}" for a, b in r.sample([(a, b) for a in "db mail queue search backup proxy upload image login report".split() for b in "limit size delay workers pool age depth batch buffer window".split()], r.randint(70, 95))]
    head, rest = keys[:1], keys[1:]
    r.shuffle(rest)
    text = [*head, *rest]
    right = [f"port = {new}" if x.startswith("port") else x for x in text]
    how = r.choice(("both", "other"))
    slip = [f"{x.split(' = ')[0]} = {new}" if x.startswith("port") and how == "both" or x.startswith("metrics_port") else x for x in text]
    did = [f"replace '{port}' with '{new}' in ~/Documents/server.conf -> saved ~/Documents/server.conf"]
    return Case("setting", 0, f"Let the server listen on port {new} from now on (server.conf). Leave its other settings alone.", "server.conf", text, right, slip,
                "metrics_port was changed as well" if how == "both" else "metrics_port was changed instead of port", did, list(did), "none")


# ---------------- tables: a cell is a text, or (formula, what it shows) ----------------
def _goods(r, n):
    return [[g, str(r.randint(2, 60)), f"{r.randint(150, 9900) / 100:g}"] for g in r.goods(n)]


def _times(row, k, a="B", b="C", x=1, y=2):
    return f"{a}{k}*{b}{k}", f"{round(float(row[x]) * float(row[y]), 2):g}"


def formula(r):
    some = _goods(r, r.size((12, 24), (250, 400)))
    head, n = ["Item", "Quantity", "Price", "Total"], len(some) + 1
    before = [head, *[[*x, ""] for x in some]]
    right = [head, *[[*x, _times(x, k)] for k, x in enumerate(some, 2)]]
    how, odd = r.choice(("short", "row", "sum")), r.randrange(3, n)
    slip = {"short": [*right[:-1], [*some[-1], ""]],
            "row": [[*x[:3], (f"B{odd - 1}*C{odd - 1}", right[odd - 2][3][1])] if k == odd else x for k, x in enumerate(right, 1)],
            "sum": [head, *[[*x, (f"B{k}+C{k}", f"{round(float(x[1]) + float(x[2]), 2):g}")] for k, x in enumerate(some, 2)]]}[how]
    first = "=B2+C2" if how == "sum" else "=B2*C2"
    fill = lambda to, f="=B2*C2": [f"fill the cells D2:D{to} with '{f}' -> filled D2:D{to} with '{f}' (cell names in it move along)"]  # noqa: E731
    return Case("formula", 0, "Work out the total (quantity times price) for every item in stock.xlsx, in the column Total, and save.", "stock.xlsx", before, right, slip,
                {"short": f"D{n} is empty", "row": f"D{odd} takes the row above", "sum": "added instead of multiplied"}[how], fill(n),
                fill(n - 1) if how == "short" else fill(n, first) + ([f"write into the cell D{odd} -> wrote 1 cell"] if how == "row" else []), "sheet")


def correct(r):
    some = _goods(r, r.size((12, 24), (250, 400)))
    before = [["Item", "In stock", "Price"], *some]
    i = r.randrange(2, len(before) - 1)
    new = f"{r.randint(150, 9900) / 100:.2f}".rstrip("0").rstrip(".")
    put = lambda row, col, rows=before: [[new if (a, b) == (row, col) else x for b, x in enumerate(z)] for a, z in enumerate(rows)]  # noqa: E731
    right = put(i, 2)
    how = r.choice(("below", "stock"))
    slip = put(i + 1, 2) if how == "below" else [[str(int(x) + 1) if (a, b) == (i, 1) else x for b, x in enumerate(z)] for a, z in enumerate(right)]
    did = lambda k: [f"write into the cell C{k} -> wrote 1 cell: C{k}={new}"]  # noqa: E731
    return Case("correct", 0, f"The price of the {before[i][0]} in prices.xlsx is wrong, the right price is {new}. Correct it and save.", "prices.xlsx", before, right, slip,
                f"C{i + 2} was changed instead of C{i + 1}" if how == "below" else f"B{i + 1} was changed as well", did(i + 1), did(i + 2) if how == "below" else did(i + 1) + [f"key Left -> pressed Left", "key Up -> pressed Up"], "sheet")


def sort(r):
    n = r.size((12, 24), (250, 400))
    who, pts = r.people(n), r.sample(range(10, 2000 if r.big else 100), n)
    rows = [[w, str(p), r.choice(("red", "blue", "green"))] for w, p in zip(who, pts)]
    head = ["Name", "Points", "Team"]
    down = sorted(rows, key=lambda x: -int(x[1]))
    how = r.choice(("torn", "short", "up"))
    slip = {"torn": [head, *[[a[0], b[1], a[2]] for a, b in zip(rows, down)]], "short": [head, *sorted(rows[:-1], key=lambda x: -int(x[1])), rows[-1]], "up": [head, *down[::-1]]}[how]
    if how == "short" and int(rows[-1][1]) == min(pts):          # then leaving it out makes no difference
        slip, how = [head, *down[::-1]], "up"
    rng = {"torn": f"B1:B{n + 1}", "short": f"A1:C{n}", "up": f"A1:C{n + 1}"}[how]
    did = lambda g, way: [f"select the cells {g} -> selected {g}", "click menu 'Data' -> clicked. Then on the screen: opened: menu item 'Sort...'", "click menu item 'Sort...' -> clicked. Then in front: 'Sort'",  # noqa: E731
                          f"choose 'Points' in 'Sort key 1' -> chosen", f"click radio button '{way}' -> clicked", "click push button 'OK' -> clicked. Then on the screen: closed again"]
    return Case("sort", 0, "Sort the players in game.xlsx by their points, the best first, and save.", "game.xlsx", [head, *rows], [head, *down], slip,
                {"torn": "only the points were sorted, the names stayed", "short": "the last player was left out", "up": "the worst first"}[how], did(f"A1:C{n + 1}", "Descending"),
                did(rng, "Ascending" if how == "up" else "Descending"), "sheet")


def twins(r):
    n = r.size((12, 20), (250, 380))
    rows = [[w, r.choice(("Lahore", "Porto", "Leeds", "Turin")), str(r.randint(20, 70))] for w in r.people(n)]
    again = r.sample(rows, r.size((3, 5), (8, 14)))
    full = list(rows)
    for x in again:
        full.insert(r.randrange(full.index(x) + 1, len(full) + 1), list(x))
    head, seen, right = ["Name", "Town", "Age"], set(), []
    for x in full:
        if tuple(x) not in seen:
            seen.add(tuple(x))
            right.append(x)
    if r.random() < 0.5:
        twin = again[0]
        keep = [i for i, x in enumerate(full) if x == twin]
        seen, slip = set(), []
        for i, x in enumerate(full):
            if tuple(x) not in seen or i == keep[-1]:
                slip.append(x)
            seen.add(tuple(x))
        what = f"{twin[0]} still stands there twice"
    else:
        lost = r.choice([x for x in right if x not in again])
        slip, what = [x for x in right if x != lost], f"{lost[0]} is gone, who stood there once"
    did = [f"delete the row {i} -> deleted" for i in sorted((i + 2 for i, x in enumerate(full) if full.index(x) != i), reverse=True)]
    return Case("twins", 0, "Some guests stand in guests.xlsx more than once. Keep each of them only once, in the same order, and save.", "guests.xlsx", [head, *full], [head, *right], [head, *slip], what, did, list(did), "sheet")


def blanks(r):
    n = r.size((14, 24), (250, 400))
    rows = [[w, str(r.randint(1, 9)), str(r.randint(1, 9)), str(r.randint(1, 9))] for w in r.people(n)]
    no2, no3 = sorted(r.sample(range(n), r.size((4, 6), (20, 40)))), sorted(r.sample(range(n), 3))
    for i in no2:
        rows[i][2] = ""
    for i in no3:
        rows[i][3] = ""
    head = ["Name", "Week 1", "Week 2", "Week 3"]
    fill = lambda some, also=(): [head, *[["absent" if (i in some and c == 2) or (i in also and c == 3) else x for c, x in enumerate(z)] for i, z in enumerate(rows)]]  # noqa: E731
    if r.random() < 0.5:
        slip, what, done = fill(no2[:-1]), f"C{no2[-1] + 2} is still empty", no2[:-1]
    else:
        slip, what, done = fill(no2, no3[:1]), f"D{no3[0] + 2} was filled as well", no2
    did = lambda some: [f"write into {len(some)} cells -> wrote {len(some)} cells: " + ", ".join(f"C{i + 2}=absent" for i in some)] if r.big else [f"write into the cell C{i + 2} -> wrote 1 cell: C{i + 2}=absent" for i in some]  # noqa: E731
    return Case("blanks", 0, "In visits.xlsx, write absent into every empty cell of Week 2. Week 3 is not over yet, leave it as it is. Then save.", "visits.xlsx", [head, *rows], fill(no2), slip, what, did(no2),
                did(done) + ([f"write into the cell D{no3[0] + 2} -> wrote 1 cell: D{no3[0] + 2}=absent"] if "filled" in what else []), "sheet")


def total(r):
    """GOAL names cells, but only as those the numbers come from: nothing may be made of it that another cell was changed."""
    n = r.size((10, 22), (250, 400))
    what = r.goods(n)
    rows = [[w, f"{r.randint(150, 9900) / 100:g}"] for w in what]
    head, last = ["What", "Cost"], n + 1
    sum_of = lambda a, b: (f"SUM(B{a}:B{b})", f"{round(sum(float(x[1]) for x in rows[a - 2:b - 1]), 2):g}")  # noqa: E731
    how = r.choice(("first", "last", "over"))
    right = [head, *rows, ["", sum_of(2, last)]]
    slip = [head, *rows[:-1], [rows[-1][0], sum_of(2, last - 1)]] if how == "over" else [head, *rows, ["", sum_of(3, last) if how == "first" else sum_of(2, last - 1)]]
    did = lambda at, f: [f"write into the cell B{at} -> wrote 1 cell: B{at}=={f}"]  # noqa: E731
    return Case("total", 0, f"Put the sum of B2:B{last} into the empty cell right below it in costs.xlsx, as a formula, and save.", "costs.xlsx", [head, *rows], right, slip,
                {"first": "the first cost is not in it", "last": "the last cost is not in it", "over": "the last cost was overwritten by the sum"}[how], did(last + 1, right[-1][1][0]),
                did(last if how == "over" else last + 1, slip[-1][1][0]), "sheet")


# ---------------- letters ----------------
def _letter(r):
    a, b = r.sample(NAMES, 2)
    d, m = r.randint(3, 20), r.choice(MONTHS)
    old, new, other = f"{d} {m}", f"{d + r.randint(2, 7)} {m}", f"{d + 8} {m}"
    text = [f"Dear {a}", f"thank you for your message. The summer party of our street is on {old}, and we would be glad if you came.",
            f"We start at {r.randint(2, 5)} pm in the yard behind number {r.randint(3, 90)}. If it rains, we meet in the school hall.",
            f"Please tell {b} soon what you would like to bring to the party on {old}, a salad or a cake. We make a list, so that there are not five of the same.",
            f"The tables have to be back in the school by {other}.",
            r.choice(("There will be games for the children, and music in the evening.", "Bring your own cup if you can, we want to avoid waste.")),
            f"Parking is difficult. The bus stops in front of the bakery every {r.choice((10, 15, 20))} minutes.",
            "We look forward to seeing you.", f"Kind regards, {b}"]
    if r.big:                                    # a newsletter: the same paragraphs, with others in between
        more = [r.choice(("{} from number {} takes care of this: {}. Please write to {} if you want to help.", "In number {1}, {0} is looking for somebody who can {2}. Call {3} in the evening.",
                          "Thanks to {} (number {}), who offered to {}. {} will be there as well.")).format(r.choice(NAMES), r.randint(3, 140), j, r.choice(NAMES)) for j in r.jobs(r.randint(38, 52))]
        for x in more:
            text.insert(r.randrange(2, len(text) - 1), x)
    return text, old, new, other


def _about(text, words) -> int:
    return next(i for i, x in enumerate(text) if words in x)


def date(r):
    text, old, new, other = _letter(r)
    right = [x.replace(old, new) if other not in x else x for x in text]
    if r.random() < 0.6:
        slip, what = [x.replace(old, new) if i == 1 else x for i, x in enumerate(text)], f"paragraph {_about(text, 'to the party on') + 1} still says {old}"
    else:
        slip, what = [x.replace(other, new) for x in right], "the day for the tables was changed as well"
    did = ["key ctrl+h -> pressed ctrl+h. Then in front: 'Find and Replace'", f"type '{old}' in 'Find' -> typed '{old}'", f"type '{new}' in 'Replace' -> typed '{new}'", "click push button 'Replace' -> clicked",
           "click push button 'Find Next' -> clicked", "click push button 'Replace' -> clicked", "click push button 'Close' -> clicked. Then on the screen: closed again"]
    return Case("date", 0, f"The party was moved from {old} to {new}. Correct that in the letter invitation.docx and save it. The day for the tables stays.", "invitation.docx", text, right, slip, what, did, list(did), "document")


def paragraph(r):
    text, *_ = _letter(r)
    new = r.choice(("Dogs are welcome too, but please keep them on a lead.", "We collect two euros from everybody for the drinks.", "If you play an instrument, bring it along."))
    at = _about(text, "Parking is difficult")
    right = [*text[:at], new, *text[at:]]
    slip, what = ([*text[:at], new, new, *text[at:]], "it stands there twice") if r.random() < 0.5 else ([*text[:at + 1], new, *text[at + 1:]], "it stands behind the paragraph about parking")
    did = [f"click paragraph '{text[at - 1][:40]}' -> clicked", "key End -> pressed End", "key Return -> pressed Return", f"type '{new}' -> typed '{new}'"]
    return Case("paragraph", 0, f'Put this as a paragraph of its own into the letter invitation.docx, right before the one about parking, and save: "{new}"', "invitation.docx", text, right, slip, what, did,
                did + ([f"key Return -> pressed Return", f"type '{new}' -> typed '{new}'"] if "twice" in what else []) if "twice" in what else [f"click paragraph '{text[at][:40]}' -> clicked", *did[1:]], "document")


# ---------------- six kinds that came later ----------------
def slide(r):
    heads = ("Goals", "Timeline", "Costs", "Team", "Risks", "Next steps", "Results", "Partners")
    topics = r.sample([f"{a} in {b}" for a in heads for b in TOWNS] if r.big else heads, r.size((6, 6), (24, 38)))
    points = [x[0].upper() + x[1:] for x in r.jobs(2 * len(topics) if r.big else 14)]
    text = [[f"Plan {r.randint(2027, 2031)}", f"{r.choice(NAMES)} and {r.choice(NAMES)}"], *[[t, *points[2 * i:2 * i + 2]] for i, t in enumerate(topics)]]
    n, new = r.randrange(2, len(topics)), r.choice(("Ask three printers for a price", "Meet every second Tuesday", "One person signs all bills"))
    put_in = lambda k, times=1: [[*x, *[new] * times] if i == k else list(x) for i, x in enumerate(text)]  # noqa: E731
    how = r.choice(("next", "twice"))
    did = lambda k: [f"click list item 'Slide {k + 1}' -> clicked", f"click text '{text[k][-1]}' -> clicked", "key End -> pressed End", "key Return -> pressed Return", f"type '{new}' -> typed '{new}'"]  # noqa: E731
    return Case("slide", 0, f'Add the point "{new}" as the last one on slide {n + 1} of plan.pptx and save it.', "plan.pptx", text, put_in(n), put_in(n + 1) if how == "next" else put_in(n, 2),
                f"it was put on slide {n + 2}" if how == "next" else "it stands there twice", did(n), did(n + 1) if how == "next" else did(n) + did(n)[-2:], "slides")


def people(r):
    who = r.people(r.size((14, 14), (120, 200)))
    towns = ("Lahore", "Porto", "Leeds", "Turin", "Graz", "Izmir")
    row = lambda n: [n, r.choice(towns), f"{n.lower().replace(' ', '.')}@example.org", str(r.randint(20, 70))]  # noqa: E731
    text = [["name", "town", "email", "age"], *[row(n) for n in who[:len(who) - r.randint(2, 6)]]]
    one, two = row(who[-2]), row(who[-1])
    right = [*text, one, two]
    how = r.choice(("mixed", "one"))
    slip = [*text, one, [two[0], two[2], two[1], two[3]]] if how == "mixed" else [*text, one]
    join = lambda t: [",".join(x) for x in t]  # noqa: E731
    did = [f"key ctrl+End -> pressed ctrl+End", *[f"type '{','.join(x)}' -> typed '{','.join(x)}'" for x in slip[len(text):]]]
    say = lambda x: f"{x[0]} ({x[3]} years old, from {x[1]}, {x[2]})"  # noqa: E731
    return Case("people", 0, f"Two more people signed up: {say(one)} and {say(two)}. Add them at the end of members.csv in the same form as the others.", "members.csv", join(text), join(right), join(slip),
                "town and e-mail of the last one are swapped" if how == "mixed" else f"{two[0]} is missing", [did[0], *[f"type '{','.join(x)}' -> typed '{','.join(x)}'" for x in (one, two)]], did, "editor")


def raised(r):
    some, up = _goods(r, r.size((10, 18), (250, 400))), r.choice((5, 10, 20))
    for x in some:
        x[2] = str(r.randint(2, 90) * 20)
    before, more = [["Item", "In stock", "Price"], *some], lambda t: f"{float(t) * (100 + up) / 100:g}"
    right = [before[0], *[[*x[:2], more(x[2])] for x in some]]
    how, k = r.choice(("one", "twice", "added")), r.randrange(2, len(some))
    slip = {"one": [x if i != k else before[k] for i, x in enumerate(right)], "twice": [x if i != k else [*x[:2], more(x[2])] for i, x in enumerate(right)],
            "added": [before[0], *[[*x[:2], f"{float(x[2]) + up:g}"] for x in some]]}[how]
    did = lambda t, skip=0: [f"write into the cells C2:C{len(t)} -> wrote {len(t) - 1 - bool(skip)} cells: " + ", ".join(f"C{i}={x[2]}" for i, x in enumerate(t, 1) if i > 1 and i != skip)]  # noqa: E731
    return Case("raised", 0, f"All prices in prices.xlsx go up by {up} percent. Write the new prices in place of the old ones and save.", "prices.xlsx", before, right, slip,
                {"one": f"C{k + 1} still has the old price", "twice": f"C{k + 1} was raised twice", "added": f"{up} was added instead of {up} percent"}[how], did(right), did(slip, k + 1 if how == "one" else 0), "sheet")


def ticks(r):
    todo = r.jobs(r.size((9, 13), (110, 180)))
    done = set(r.sample(range(len(todo)), r.size((2, 2), (15, 30))))
    text = ["# This week", "", *[f"- [{'x' if i in done else ' '}] {t}" for i, t in enumerate(todo)]]
    two = r.sample([i for i in range(1, len(todo) - 1) if i not in done], 2)
    tick = lambda some: [x.replace("[ ]", "[x]") if i - 2 in some else x for i, x in enumerate(text)]  # noqa: E731
    free = [i for i in range(len(todo)) if i not in done and i not in two]
    extra = r.choice(free)
    how = r.choice(("other", "more"))
    slip = tick([two[0], extra]) if how == "other" else tick([*two, extra])
    did = lambda some: [f"replace '- [ ] {todo[i]}' with '- [x] {todo[i]}' in ~/Documents/week.md -> saved ~/Documents/week.md" for i in some]  # noqa: E731
    return Case("ticks", 0, f'I have done "{todo[two[0]]}" and "{todo[two[1]]}". Tick them off in week.md.', "week.md", text, tick(two), slip,
                f'"{todo[extra]}" was ticked ' + ("instead of the second" if how == "other" else "as well"), did(two), did([two[0], extra] if how == "other" else [*two, extra]), "none")


def moved(r):
    text, *_ = _letter(r)
    word, at = r.choice((("the tables", _about(text, "The tables have to be back")), ("parking", _about(text, "Parking is difficult"))))
    out = [x for i, x in enumerate(text) if i != at]
    right = [*out[:2], text[at], *out[2:]]                       # right behind the first real paragraph
    how = r.choice(("copied", "one later"))
    slip = [*text[:2], text[at], *text[2:]] if how == "copied" else [*out[:3], text[at], *out[3:]]
    did = lambda cut, to: [f"select the text '{text[at][:40]}…' -> selected", f"key ctrl+{cut} -> pressed ctrl+{cut}", f"click paragraph '{text[to][:40]}' -> clicked", "key End -> pressed End", "key Return -> pressed Return", "key ctrl+v -> pressed ctrl+v"]  # noqa: E731
    return Case("moved", 0, f"In invitation.docx, move the paragraph about {word} up, so that it comes right after the paragraph with the invitation to the summer party. Save it.", "invitation.docx", text, right, slip,
                "it was copied and stands at the old place, too" if how == "copied" else "it was put one paragraph too far down", did("x", 1), did("c" if how == "copied" else "x", 1 if how == "copied" else 2), "document")


def section(r):
    names = ("database", "cache", "mail", "search", "storage")
    names = r.sample([f"{a}-{b.lower()}" for a in names for b in TOWNS] if r.big else names, r.size((4, 4), (24, 36)))
    vals = {n: {"host": f"{n}.internal", "timeout": 30, "retries": r.randint(1, 5), "tls": True} for n in names}
    n, other, new = names[r.randrange(1, len(names) - 1)], names[-1], r.choice((45, 60, 90))
    show = lambda v: ["{", *[y for i, x in enumerate(names) for y in (f'  "{x}": {{', *[f'    "{k}": {str(w).lower() if isinstance(w, bool) else w if isinstance(w, int) else chr(34) + w + chr(34)}{"," if k != "tls" else ""}' for k, w in v[x].items()], "  }" + ("," if i < len(names) - 1 else ""))], "}"]  # noqa: E731
    with_new = lambda some: show({x: {**v, "timeout": new if x in some else 30} for x, v in vals.items()})  # noqa: E731
    how = r.choice(("other", "all"))
    did = lambda some: [f"replace '\"timeout\": 30' with '\"timeout\": {new}' in ~/Documents/services.json -> saved ~/Documents/services.json"] * len(some)  # noqa: E731
    return Case("section", 0, f"Give the {n} a timeout of {new} seconds in services.json. The other services keep theirs.", "services.json", show(vals), with_new([n]), with_new([other] if how == "other" else names),
                f"{other} got it instead" if how == "other" else "all of them got it", did([n]), did([other] if how == "other" else names), "none")


def case(kind: str, seed: int) -> Case:
    r = Dice(f"{kind}-{seed}")
    r.big = seed % 2 == 0
    c = globals()[kind](r)
    c.seed = seed
    assert c.right != c.before and c.slip != c.right and c.slip != c.before, (kind, seed)
    return c


# ---------------- files ----------------
def _docx(p: Path, paragraphs, by: str, style: str):
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("word/document.xml", f"<w:document {ns}><w:body>" + "".join(f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr><w:r><w:t>{escape(t)}</w:t></w:r></w:p>' for t in paragraphs) + "</w:body></w:document>")
        z.writestr("word/styles.xml", f"<w:styles {ns}/>")
        z.writestr("docProps/app.xml", f'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Application>{by}</Application></Properties>')


def _pptx(p: Path, slides, by: str, title: str):
    ns = ('xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')
    rels, n = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"', range(1, len(slides) + 1)
    shape = lambda some, kind: f'<p:sp><p:nvSpPr><p:cNvPr id="1" name="x"/><p:cNvSpPr/><p:nvPr><p:ph type="{kind}"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody>' + "".join(f"<a:p><a:r><a:t>{escape(t)}</a:t></a:r></a:p>" for t in some) + "</p:txBody></p:sp>"  # noqa: E731
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("ppt/presentation.xml", f"<p:presentation {ns}><p:sldIdLst>" + "".join(f'<p:sldId id="{255 + i}" r:id="r{i}"/>' for i in n) + "</p:sldIdLst></p:presentation>")
        z.writestr("ppt/_rels/presentation.xml.rels", f"<Relationships {rels}>" + "".join(f'<Relationship Id="r{i}" Type="x/slide" Target="slides/slide{i}.xml"/>' for i in n) + "</Relationships>")
        for i, some in enumerate(slides, 1):
            z.writestr(f"ppt/slides/slide{i}.xml", f"<p:sld {ns}><p:cSld><p:spTree>{shape(some[:1], title)}{shape(some[1:], 'body')}</p:spTree></p:cSld></p:sld>")
        z.writestr("docProps/app.xml", f'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Application>{by}</Application></Properties>')


def _xlsx(p: Path, rows):
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    body = ""
    for i, row in enumerate(rows, 1):
        body += f'<row r="{i}">'
        for c, v in enumerate(row):
            at = "ABCDEFGH"[c] + str(i)
            if isinstance(v, tuple):
                body += f'<c r="{at}"><f>{v[0]}</f><v>{v[1]}</v></c>'
            elif v.replace(".", "", 1).isdigit():
                body += f'<c r="{at}"><v>{v}</v></c>'
            elif v:
                body += f'<c r="{at}" t="inlineStr"><is><t>{escape(v)}</t></is></c>'
        body += "</row>"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns}><sheets><sheet name="Sheet1" sheetId="1" r:id="r1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="x/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{body}</sheetData></worksheet>")


def put(p: Path, content: list, after: bool):
    if p.suffix == ".docx":
        _docx(p, content, "LibreOffice/7.3.7.2$Linux_X86_64" if after else "Microsoft Office Word", "Normal1" if after else "Normal")
    elif p.suffix == ".xlsx":
        _xlsx(p, content)
    elif p.suffix == ".pptx":
        _pptx(p, content, "LibreOffice/7.3.7.2$Linux_X86_64" if after else "Microsoft Office PowerPoint", "title" if after else "ctrTitle")
    else:
        p.write_text("\n".join(content) + "\n")


# ---------------- the screen ----------------
def top(c: Case, content: list, room: int) -> int:
    """The first line, row or paragraph that the window shows: the last place that was changed is in the middle of it. A table of which much was changed is seen from its beginning."""
    a, b = c.before, content
    end = next((k for k, (x, y) in enumerate(zip(a[::-1], b[::-1])) if x != y), min(len(a), len(b)))
    last = max(0, len(b) - end - 1)
    if c.window == "sheet" and (len(a) != len(b) or sum(x != y for x, y in zip(a, b)) > 3):
        last = 0 if len(b) <= len(a) or a != b[:len(a)] else last                      # a row that came at the end was typed there
    return max(0, min(last - room // 2, len(b) - room))


def picture(c: Case, content: list) -> bytes:
    from PIL import Image, ImageDraw, ImageFont
    mono, plain = (ImageFont.truetype(f"/usr/share/fonts/TTF/{n}.ttf", 15) for n in ("DejaVuSansMono", "DejaVuSans"))
    dark = c.window == "code"
    im = Image.new("RGB", (1280, 800), (30, 30, 30) if dark else (240, 240, 240) if c.window != "editor" else (255, 255, 255))
    d = ImageDraw.Draw(im)
    ink = (220, 220, 220) if dark else (20, 20, 20)
    d.rectangle((0, 0, 1280, 56), fill=(50, 50, 50) if dark else (225, 225, 228))
    d.text((12, 8), f"{c.file} - " + {"code": "Visual Studio Code", "editor": "Mousepad", "sheet": "LibreOffice Calc", "document": "LibreOffice Writer", "slides": "LibreOffice Impress"}.get(c.window, ""), font=plain, fill=ink)
    d.text((12, 32), "File   Edit   View   Tools   Help", font=plain, fill=ink)
    if c.window in ("code", "editor"):
        first = top(c, content, 36)
        for i, t in enumerate(content[first:first + 36]):
            if dark:
                d.text((20, 66 + 20 * i), f"{first + i + 1:3}", font=mono, fill=(130, 130, 130))
            d.text((70 if dark else 14, 66 + 20 * i), t, font=mono, fill=ink)
    elif c.window == "sheet":
        first = top(c, content, 34)
        from tandem.reading import letters
        for i, row in enumerate([[letters(k) for k in range(c.left + 4)], *content[first:first + 34]]):
            y = 62 + 21 * i
            d.text((10, y + 2), str(first + i) if i else "", font=plain, fill=(90, 90, 90))
            for k in range(4):
                v = row[c.left + k] if c.left + k < len(row) else ""
                d.rectangle((46 + 190 * k, y, 236 + 190 * k, y + 21), outline=(200, 200, 200), fill=(255, 255, 255) if i else (225, 225, 228))
                d.text((52 + 190 * k, y + 2), v[1] if isinstance(v, tuple) else v[:22].replace("\n", " "), font=plain, fill=ink)
    elif c.window == "document":
        d.rectangle((190, 70, 1090, 800), fill=(255, 255, 255))
        y = 100
        for t in content[(first := top(c, content, 12)):first + 14]:
            line = ""
            for w in [*t.split(), None]:
                if w is None or d.textlength(f"{line} {w}", font=plain) > 780:
                    d.text((250, y), line, font=plain, fill=ink)
                    y, line = y + 21, w or ""
                else:
                    line = f"{line} {w}".strip()
            y += 14
    elif c.window == "slides":                    # the list of slides at the side, the one that was worked on in the middle
        k = next(i for i, (x, y) in enumerate(zip(c.before, content)) if x != y)
        first = top(c, content, 7)
        for i, some in enumerate(content[first:first + 7]):
            d.rectangle((10, 66 + 104 * i, 170, 160 + 104 * i), fill=(255, 255, 255), outline=(60, 120, 220) if first + i == k else (180, 180, 180), width=3 if first + i == k else 1)
            d.text((16, 70 + 104 * i), f"{first + i + 1}  {some[0]}", font=plain, fill=ink)
        d.rectangle((220, 100, 1230, 700), fill=(255, 255, 255))
        for i, t in enumerate(content[k]):
            d.text((280, 140 + 70 * i), ("• " if i else "") + t, font=ImageFont.truetype("/usr/share/fonts/TTF/DejaVuSans.ttf", 26 if i else 38), fill=ink)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    return b.getvalue()


def _elements(c: Case, content: list, title: str):
    from tests.fakes import el
    from tandem.sheets import table_text
    app = {"code": "code", "editor": "org.xfce.mousepad", "sheet": "libreoffice-calc", "document": "libreoffice-writer", "slides": "libreoffice-impress"}.get(c.window, "org.kde.dolphin")
    mk = lambda role, name, **kw: el(0, role, name, app=app, win=title, **kw)  # noqa: E731
    menus = [mk("menu", x) for x in ("File", "Edit", "View", "Insert", "Tools", "Help")]
    if c.window == "code":
        return [mk("page tab", "Explorer (Ctrl+Shift+E)"), mk("page tab", c.file, states=("selected",)), mk("push button", "Split Editor Right"), mk("push button", "More Actions..."), mk("push button", "No Problems"),
                mk("push button", "Spaces: 4"), mk("push button", "UTF-8"), mk("push button", "LF"), mk("push button", "Python"), *menus]
    if c.window == "editor":
        s = "\n".join(content) + "\n"
        s = s if len(s) <= 4000 else s[:2800] + f"\n[... {len(s) - 3800} more characters ...]\n" + s[-1000:]             # a11y_linux.py reads a long text like this
        return [*menus, mk("text", "", value=s, box=(0, 60, 640, 330), states=("focused",))]
    if c.window == "sheet":
        cells = {(r, k): v[1] if isinstance(v, tuple) else v for r, row in enumerate(content) for k, v in enumerate(row)}
        e = mk("sheet", f"Sheet {c.sheet}", value=table_text(cells) + "\n[these are the values as stored: LibreOffice does not tell its number formats (decimals, thousands, currency, dates) here, so 40 may well show as 40.00. "
               "Ctrl+1 on a cell shows its format code]")
        return [*menus, e, mk("push button", "Save", states=("disabled",)), mk("push button", "Undo"), mk("push button", "Sum"), mk("page tab", c.sheet, states=("selected",))]
    if c.window == "document":
        first = top(c, content, 12)
        return [*menus, *[mk("paragraph", t) for t in content[first:first + 14]], mk("push button", "Save", states=("disabled",)), mk("push button", "Undo"), mk("label", f"Page {1 + first // 14} of {1 + len(content) // 14}")]
    if c.window == "slides":
        k = next(i for i, (x, y) in enumerate(zip(c.before, content)) if x != y)
        return [*menus, *[mk("list item", f"Slide {i + 1}", states=("selected",) if i == k else ()) for i in range(len(content))], *[mk("paragraph", t) for t in content[k]], mk("push button", "Save", states=("disabled",)),
                mk("push button", "Undo"), mk("label", f"Slide {k + 1} of {len(content)}")]
    return [*menus, mk("list item", c.file), mk("label", "1 file")]


def shown(c: Case, version: str, changed: bool) -> tuple[str, bytes | None]:
    """What the second look reads about this version ("right" or "slip"), and the picture of the window."""
    from tests.fakes import TMP, FakeBackend
    from tests.test_loop import Strong
    from tandem.agent import Agent, Options
    from tandem.rewind import Rewind
    home = Path(tempfile.mkdtemp(dir=TMP))
    (home / "Documents").mkdir()
    f = home / "Documents" / c.file
    f.write_bytes(c.files["before"]) if c.files else put(f, c.before, False)
    os.utime(f, (time.time() - 3600,) * 2)
    content = getattr(c, version)
    title = {"code": f"{c.file} - Visual Studio Code", "editor": f"~/Documents/{c.file} - Mousepad", "sheet": f"{c.file} - LibreOffice Calc", "document": f"{c.file} - LibreOffice Writer", "slides": f"{c.file} - LibreOffice Impress"}.get(c.window, "Documents - Dolphin")
    els = _elements(c, content, title)
    b = FakeBackend(els)
    w = {"id": "w1", "title": title, "app": els[0].app, "pid": 1, "box": (0, 0, 640, 400), "active": True}
    b.windows, b.active_window = lambda: [w], lambda: w
    a = Agent(b, Strong(), home=str(home), options=Options(what_changed=changed, fewer_turns=False), rewind=Rewind("c" + home.name, [str(home / "Documents")], store=Path(tempfile.mkdtemp(dir=TMP))))
    a._read_cells = lambda e: None
    a._fresh(c.goal)
    a.rewind.snapshot("start")
    time.sleep(0.01)
    f.write_bytes(c.files[version]) if c.files else put(f, content, True)
    did = c.did if version == "right" else c.did_slip
    log = [*did, *([] if c.window == "none" or c.files else [SAVED.format(c.file)])]
    a.observe([], c.goal, [], False)
    obs = a.observe(log, c.goal, [], False)[0]
    return a._evidence(obs), picture(c, content) if c.window != "none" else None


if __name__ == "__main__":
    kind, seed = sys.argv[1], int(sys.argv[2])
    c = case(kind, seed)
    print("SLIP:", c.what)
    for v in ("right", "slip"):
        text, pic = shown(c, v, True)
        print(f"================ {v}\n{text}")
        if pic and len(sys.argv) > 3:
            Path(sys.argv[3], f"{kind}-{seed}-{v}.jpg").write_bytes(pic)
