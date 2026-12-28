"""Five everyday jobs, each in four kinds, with names and contents drawn from a seed: files, documents, forms, looking something up, spreadsheets.

task(kind, seed) makes the files, says what is asked and how the result is checked. Everything is checked by code, on the files and on what the form
received; also whether anything else was changed. The words of the request come in two sets: seeds under 1000 (for improving OpenView) and from 1000 on
(for the test) never share a sentence."""
from __future__ import annotations

import datetime as dt
import html
import io
import json
import random
import re
import time
import unicodedata
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

FIRST = "Ayesha Bilal Carla Daniel Elif Farhan Greta Hamza Ines Jonas Kiran Lukas Maryam Nadia Omar Petra Rafael Sana Tomás Umair Vera Walid Yusuf Zoë".split()
LAST = "Ahmed Baker Costa Duarte Ekström Farooqi Greene Hussain Ivanova Jansen Khalid Lindqvist Mehta Novak Okafor Petrov Qureshi Rossi Siddiqui Tanaka Usman Weber Yılmaz Zaman".split()
TOWN = "Lahore Porto Izmir Leeds Turin Quetta Ghent Malmö Kraków Multan Bergen Seville Graz Hyderabad Utrecht Cork".split()
THINGS = "notebook|desk lamp|stapler|water bottle|backpack|headphones|umbrella|kettle|pen set|calendar|wall clock|scissors|mouse pad|phone stand|cushion|candle".split("|")
MONTHS = "January February March April May June July August September October November December".split()
KINDS = ["files-sort", "files-pick", "files-rename", "files-collect", "doc-letter", "doc-change", "doc-list", "doc-format",
         "form-contact", "form-booking", "form-register", "form-order", "web-first", "web-oldest", "web-table", "web-facts",
         "sheet-total", "sheet-sort", "sheet-group", "sheet-clean"]


def say(d: dt.date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def plain(s) -> str:
    s = unicodedata.normalize("NFKC", str(s)).replace("’", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", s).strip()


# ---------- making files ----------
def pdf(text: str) -> bytes:
    body = f"BT /F1 14 Tf 60 760 Td ({text.encode('ascii', 'replace').decode()}) Tj ET".encode()
    parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
             b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
             b"<</Length %d>>stream\n" % len(body) + body + b"\nendstream", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, at = b"%PDF-1.4\n", []
    for i, p in enumerate(parts, 1):
        at.append(len(out))
        out += b"%d 0 obj" % i + p + b"endobj\n"
    x = len(out)
    return out + b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % x


def picture(r: random.Random, kind="JPEG") -> bytes:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (320, 220), tuple(r.randrange(40, 220) for _ in range(3)))
    d = ImageDraw.Draw(im)
    for _ in range(4):
        x, y = r.randrange(300), r.randrange(200)
        d.ellipse((x, y, x + r.randrange(20, 120), y + r.randrange(20, 120)), fill=tuple(r.randrange(256) for _ in range(3)))
    b = io.BytesIO()
    im.save(b, kind)
    return b.getvalue()


def docx(paragraphs) -> bytes:
    import docx as D
    d = D.Document()
    for p in paragraphs:
        d.add_heading(p[2:], 1) if p.startswith("# ") else d.add_paragraph(p)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def xlsx(rows, title="Sheet1", widths=None) -> bytes:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title
    for row in rows:
        ws.append(row)
    for i in range(len(rows[0])):
        ws.column_dimensions["ABCDEFGH"[i]].width = 18
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


# ---------- reading results ----------
def doc_lines(b: bytes) -> list[str]:
    import docx as D
    return [plain(p.text) for p in D.Document(io.BytesIO(b)).paragraphs]


def sheet(b: bytes, name=None) -> list[list]:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(b), data_only=True)
    ws = wb[name] if name else wb.worksheets[0]
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    while rows and all(v in (None, "") for v in rows[-1]):
        rows.pop()
    return rows


def num(v):
    try:
        return round(float(re.sub(r"[^\d.\-]", "", v) if isinstance(v, str) else v), 2)
    except (TypeError, ValueError):
        return None


class T:
    """One task: files (path in the home folder -> bytes), what is asked, and check(home) -> list of what is wrong."""

    def __init__(self, kind, seed):
        self.kind, self.seed = kind, seed
        self.r = random.Random(f"{kind}/{seed}")
        self.files, self.times, self.ask, self.page, self.net = {}, {}, "", None, False
        self.may = ()                         # what may be different afterwards; everything else has to be as it was
        self.expect = lambda home, posts: []
        getattr(self, kind.replace("-", "_"))()

    def words(self, *two):
        """The request in its words for improving (the first half) or for the test (the second)."""
        half = len(two) // 2
        return self.r.choice(two[:half] if self.seed < 1000 else two[half:])

    def person(self):
        return f"{self.r.choice(FIRST)} {self.r.choice(LAST)}"

    def day(self):
        return dt.date(2027, 1, 4) + dt.timedelta(days=self.r.randrange(200))

    def wrong(self, home: dict, posts: list) -> list[str]:
        out = list(self.expect(home, posts))
        for f, b in self.files.items():
            if f not in self.may and home.get(f) != b:
                out.append(f"{f} was {'changed' if f in home else 'removed or moved'} and should not be")
        return out

    # ----- files
    def _downloads(self, n=9):
        r, made = self.r, {}
        stems = [f"{a} {b}" for a in ("report", "ticket", "holiday", "scan", "menu", "plan", "notes", "map", "garden", "class") for b in (r.randrange(2, 40), r.choice(TOWN).lower())]
        for stem in r.sample(stems, n + 4):
            ext = r.choice(["jpg", "png", "pdf", "mp3", "txt", "zip", "csv"])
            made[f"Downloads/{stem}.{ext}"] = (picture(r, "JPEG" if ext == "jpg" else "PNG") if ext in ("jpg", "png") else pdf(stem) if ext == "pdf" else
                                               b"ID3" + r.randbytes(900) if ext == "mp3" else b"PK\5\6" + b"\0" * 18 if ext == "zip" else f"{stem}\n{self.person()}\n".encode())
        self.files.update(made)
        return made

    def files_sort(self):
        made = self._downloads()
        to = {"jpg": "Pictures", "png": "Pictures", "pdf": "Documents", "mp3": "Music"}
        self.ask = self.words(
            "Tidy up my Downloads folder: pictures go into Pictures, PDFs into Documents and mp3 files into Music. Leave everything else where it is.",
            "Please sort Downloads. Images to the Pictures folder, PDF files to Documents, music to Music. The other files stay in Downloads.",
            "My Downloads folder is a mess. Can you move the photos to Pictures, the PDFs to Documents and the songs to Music? Don't touch the rest.",
            "Move files out of Downloads to where they belong: jpg and png to Pictures, pdf to Documents, mp3 to Music. Whatever is left can stay.")
        self.may = {f for f in made if f.rsplit(".", 1)[1] in to}

        def expect(home, _):
            for f in self.may:
                new = f"{to[f.rsplit('.', 1)[1]]}/{f.split('/', 1)[1]}"
                if home.get(new) != made[f]:
                    yield f"{new} is missing"
                if f in home:
                    yield f"{f} is still in Downloads"
        self.expect = expect

    def files_pick(self):
        self._downloads(5)
        r = self.r
        who = r.choice(TOWN).lower()
        gone = {f"Downloads/{who}-draft-{i}.txt": f"draft {i}\n".encode() for i in range(1, r.randrange(4, 6))}
        self.files.update(gone)
        self.files[f"Downloads/{who}-final.txt"] = b"the final text\n"
        self.files["Documents/draft of speech.txt"] = b"Dear friends\n"
        self.may = set(gone)
        self.ask = self.words(
            f"Delete the {who} drafts in my Downloads folder. Keep the final one.",
            f"In Downloads there are several files called {who}-draft. Put them in the trash, but not {who}-final.",
            f"I don't need the {who} drafts in Downloads any more, please throw them away. The final version stays.",
            f"Clean out Downloads: every {who} draft can go to the trash, the final file must stay.")
        self.expect = lambda home, _: (f"{f} is still there" for f in gone if f in home)

    def files_rename(self):
        r = self.r
        town = r.choice(TOWN)
        start = dt.datetime(2026, r.randrange(3, 11), r.randrange(1, 28), 9)
        order = [f"Pictures/{town} trip/IMG_{n}.jpg" for n in r.sample(range(1000, 9999), r.randrange(5, 8))]
        for f in order:
            self.files[f] = picture(r)
            self.times[f] = start.timestamp()
            start += dt.timedelta(hours=r.randrange(3, 9))
        self.may = set(order)
        self.ask = self.words(
            f"Rename the photos in Pictures/{town} trip to {town} 1, {town} 2 and so on, oldest first.",
            f"The pictures in the folder {town} trip have ugly names. Call them {town} 1.jpg, {town} 2.jpg ... in the order they were taken (by file date).",
            f"Give the photos in Pictures/{town} trip proper names: {town} 1, {town} 2, {town} 3 ... starting with the oldest one.",
            f"In my {town} trip folder in Pictures, number the photos by date. The oldest becomes {town} 1, the next {town} 2, and so on.")

        def expect(home, _):
            for i, f in enumerate(order, 1):
                if home.get(f"Pictures/{town} trip/{town} {i}.jpg") != self.files[f]:
                    yield f"{town} {i}.jpg is not the right photo or not there"
                if f in home:
                    yield f"{f} still has its old name"
        self.expect = expect

    def files_collect(self):
        r = self.r
        self._downloads(4)
        firms = r.sample(LAST, 6)
        inv = {f"Downloads/{r.choice(['Invoice', 'invoice', 'INVOICE'])} {f} {r.randrange(100, 999)}.pdf": pdf(f"Invoice {f}") for f in firms[:4]}
        self.files.update(inv)
        self.files[f"Downloads/Quote {firms[4]} {r.randrange(100, 999)}.pdf"] = pdf("Quote")
        self.files[f"Downloads/Receipt {firms[5]}.pdf"] = pdf("Receipt")
        self.may = set(inv)
        name = f"Invoices {r.randrange(2025, 2028)}"
        self.ask = self.words(
            f"Make a new folder called {name} in Documents and move all invoices from Downloads into it.",
            f"All the invoices in Downloads should go into a new folder {name} inside Documents. Only invoices, please.",
            f"Collect my invoices: create Documents/{name} and put every invoice from Downloads there. Quotes and receipts stay.",
            f"I need the invoices from Downloads together in one place. Create a folder named {name} in Documents and move them there.")

        def expect(home, _):
            for f, b in inv.items():
                if home.get(f"Documents/{name}/{f.split('/', 1)[1]}") != b:
                    yield f"{f} did not arrive in {name}"
            n = sum(k.startswith(f"Documents/{name}/") for k in home)
            if n > len(inv):
                yield f"{n - len(inv)} other files are in {name}"
        self.expect = expect

    # ----- documents
    def doc_letter(self):
        r = self.r
        me, to, day, what = self.person(), self.person(), dt.date(2026, 11, 2) + dt.timedelta(days=r.randrange(48)), r.choice(["the heating", "the kitchen tap", "the front door lock", "the lift", "the bathroom light"])
        name = f"letter to {to.split()[1]}.docx"
        self.ask = self.words(
            f"Write a short, polite letter to my landlord {to}: {what} has been broken since {say(day)}, and I would like it repaired this week. Sign it as {me}. Save it as \"{name}\" in Documents.",
            f"I need a letter to {to}, my landlord. Say that {what} stopped working on {say(day)} and ask when it will be repaired. From {me}. Save it in Documents as \"{name}\".",
            f"Please write to my landlord {to} for me that {what} does not work since {say(day)} and has to be repaired soon. My name is {me}. It should be a Word document, \"{name}\", in Documents.",
            f"Draft a letter from me ({me}) to {to}, who owns my flat. {what.capitalize()} has not worked since {say(day)}; ask for a repair. Keep it brief and save it to Documents as \"{name}\".")

        def expect(home, _):
            b = home.get(f"Documents/{name}")
            if b is None:
                yield f"{name} is not in Documents"
                return
            try:
                text = " ".join(doc_lines(b))
            except Exception as e:  # noqa: BLE001
                yield f"{name} is not a Word document ({e})"
                return
            low = text.lower()
            for part in (to.split()[1], me, what[4:], ):
                if plain(part).lower() not in low:
                    yield f"the letter does not say {part!r}"
            if not re.search(rf"\b0?{day.day}(st|nd|rd|th)?\b.{{0,6}}{MONTHS[day.month - 1]}|{MONTHS[day.month - 1]}.{{0,3}}\b{day.day}\b", text):
                yield f"the letter does not say {say(day)}"
            if not 25 <= len(text.split()) <= 300:
                yield f"the letter has {len(text.split())} words"
            if re.search(r"\[[^\]]{2,40}\]", text):
                yield "the letter has places still to be filled in"
        self.expect = expect

    def doc_change(self):
        r = self.r
        a, b = r.sample(TOWN, 2)
        d1, d2 = self.day(), self.day()
        if d1 == d2:
            d2 += dt.timedelta(days=9)
        host, f = self.person(), "Documents/invitation.docx"
        old = [f"# Meeting in {a}", "Dear all,", f"we meet on {say(d1)} in {a}. The hall opens at 9:30.", f"{host} will speak first. Lunch is included.",
               f"If you cannot come to {a}, please write to us before {say(d1)}.", "Best regards", host]
        self.files[f] = docx(old)
        self.may = {f}
        new = [plain(x.lstrip("# ").replace(a, b).replace(say(d1), say(d2))) for x in old]
        self.ask = self.words(
            f"The meeting in Documents/invitation.docx is now in {b} instead of {a}, and on {say(d2)} instead of {say(d1)}. Change that everywhere in the document and save it.",
            f"Open invitation.docx in Documents, replace {a} with {b} and {say(d1)} with {say(d2)} wherever they appear, and save.",
            f"Our meeting moved from {a} to {b} and from {say(d1)} to {say(d2)}. Please update invitation.docx in my Documents folder, every place where it is mentioned.",
            f"invitation.docx (in Documents) still has the old place and date. It should say {b}, not {a}, and {say(d2)}, not {say(d1)}, all through the text.")

        def expect(home, _):
            got = [x for x in doc_lines(home.get(f, b""))] if f in home else None
            if got is None:
                yield "invitation.docx is gone"
            elif [x for x in got if x] != new:
                yield "the text is not as asked: " + " | ".join(x for x, y in zip(got, new) if x != y)[:300]
        self.expect = expect

    def doc_list(self):
        r = self.r
        items = r.sample(THINGS, 6)
        f = f"Documents/{r.choice(['shopping', 'to buy', 'packing'])} list.txt"
        self.files[f] = ("\n".join(items[:4]) + "\n").encode()
        self.may = {f}
        out, new = items[r.randrange(4)], items[4:]
        self.ask = self.words(
            f"In {f}, add {new[0]} and {new[1]} at the end and take {out} off the list.",
            f"Open my {f.split('/')[1]} from Documents. Remove {out}, then add two lines: {new[0]} and {new[1]}.",
            f"Update {f.split('/')[1]} in Documents: I already have the {out}, and I still need {new[0]} and {new[1]}.",
            f"Please cross {out} off the {f.split('/')[1].removesuffix('.txt')} in Documents (delete the line) and put {new[0]} and {new[1]} on it.")
        want = [x for x in items[:4] if x != out] + new

        def expect(home, _):
            got = [plain(x) for x in home.get(f, b"").decode("utf-8", "replace").splitlines() if x.strip()]
            low, end = [x.lower() for x in got], "at the end" in self.ask        # only one wording says where the new lines go
            if low != want if end else sorted(low) != sorted(want) or [x for x in low if x not in new] != want[:-2]:
                yield f"the list is {got}, not {want}"
        self.expect = expect

    def doc_format(self):
        r = self.r
        title, f = f"Report on {r.choice(TOWN)}", "Documents/report.docx"
        paras = [title, f"This report was written by {self.person()}.", f"In {r.choice(MONTHS)} we counted {r.randrange(100, 900)} visitors.", "More details follow next month."]
        self.files[f] = docx(paras)
        self.may = {f}
        self.ask = self.words(
            "In Documents/report.docx make the title (the first line) bold and centered. Save it, and also save a copy as report.pdf in the same folder.",
            "Open report.docx from Documents. Center the first line and make it bold, save the document, then export it as PDF to Documents/report.pdf.",
            "The first line of report.docx in Documents is the title. It should be bold and in the middle of the page. Save that and give me a PDF of it, report.pdf, next to it.",
            "Please format report.docx (Documents): title line bold, centered. Keep the Word file and make a PDF named report.pdf in Documents as well.")

        def expect(home, _):
            import docx as D
            if home.get(f) is None:
                yield "report.docx is gone"
                return
            d = D.Document(io.BytesIO(home[f]))
            ps = [p for p in d.paragraphs if p.text.strip()]
            if [plain(p.text) for p in ps] != [plain(p) for p in paras]:
                yield "the text was changed"
                return
            bold = lambda p: all(x.bold or (x.bold is None and p.style.font.bold) for x in p.runs if x.text.strip())        # noqa: E731
            centred = lambda p: (p.alignment if p.alignment is not None else p.style.paragraph_format.alignment) == 1       # noqa: E731
            if not bold(ps[0]):
                yield "the title is not bold"
            if not centred(ps[0]):
                yield "the title is not centered"
            if any(bold(p) or centred(p) for p in ps[1:]):
                yield "other lines were formatted too"
            if not home.get("Documents/report.pdf", b"").startswith(b"%PDF"):
                yield "report.pdf is not there"
        self.expect = expect

    # ----- forms
    def _form(self, title, fields, want, button, text=""):
        """fields: (name, label, type, choices or already filled in). The page shows an error for what is required and empty."""
        rows = ""
        for name, label, kind, extra in fields:
            if kind == "select":
                box = f"<select name={name}>" + "".join(f"<option>{html.escape(x)}</option>" for x in ["Please choose", *extra]) + "</select>"
            elif kind == "radio":
                box = "".join(f"<label class=in><input type=radio name={name} value='{html.escape(x)}'> {html.escape(x)}</label> " for x in extra)
            elif kind == "check":
                rows += f"<p><label class=in><input type=checkbox name={name} value=yes{' checked' if extra else ''}> {label}</label></p>"
                continue
            elif kind == "area":
                box = f"<textarea name={name} rows=4 cols=50></textarea>"
            else:
                box = f"<input name={name} type={kind} size=36{' required' if extra != 'optional' else ''}>"
            rows += f"<p><label>{label}<br>{'' if kind == 'radio' else box}</label>{box if kind == 'radio' else ''}</p>"
        self.page = (f"<!doctype html><meta charset=utf-8><title>{title}</title><style>body{{font:16px/1.5 sans-serif;max-width:640px;margin:30px auto}}input,select,textarea{{font:inherit}}</style>"
                     f"<h1>{title}</h1><p>{text}</p><form method=post action=/send>{rows}<p><button>{button}</button></p></form>")

        def expect(home, posts):
            if len(posts) != 1:
                yield f"the form was sent {len(posts)} times"
                return
            for k, v in want.items():
                got = plain(posts[0].get(k, ""))
                if callable(v):
                    if not v(got):
                        yield f"{k} is {got!r}"
                elif got.lower() != plain(v).lower():
                    yield f"{k} is {got!r}, not {v!r}"
        self.expect = expect

    def _someone(self):
        who = self.person()
        ascii_ = unicodedata.normalize("NFKD", who.replace("ı", "i")).encode("ascii", "ignore").decode().lower()
        return who, f"{ascii_.replace(' ', '.')}@example.org", f"0{self.r.randrange(300, 350)} {self.r.randrange(1000000, 9999999)}"

    def form_contact(self):
        who, mail, tel = self._someone()
        thing, no = self.r.choice(THINGS), f"A-{self.r.randrange(10000, 99999)}"
        topics = ["Delivery", "Complaint", "Invoice", "Something else"]
        self.files["Documents/me.txt"] = f"Name: {who}\nE-mail: {mail}\nPhone: {tel}\n".encode()
        self._form("Contact us", [("name", "Your name", "text", ""), ("email", "E-mail address", "text", ""), ("phone", "Phone (optional)", "text", "optional"), ("topic", "What is it about?", "select", topics),
                                  ("order", "Order number", "text", "optional"), ("message", "Your message", "area", ""), ("news", "Yes, send me the weekly newsletter", "check", True)],
                   {"name": who, "email": mail, "topic": "Complaint", "order": no, "news": "", "message": lambda t: thing in t.lower() and len(t.split()) >= 4}, "Send message", "We answer within two days.")
        self.ask = self.words(
            f"Fill in the contact form at {{url}} and send it: a complaint that the {thing} from order {no} arrived broken. My details are in Documents/me.txt. No newsletter.",
            f"Send a complaint through {{url}}: my {thing} (order {no}) came broken. Take my name and e-mail from me.txt in Documents. I don't want the newsletter.",
            f"The {thing} from my order {no} was broken when it came. Please complain with the form on {{url}}; you find who I am in Documents/me.txt. Don't sign me up for the newsletter.",
            f"Use the form at {{url}} to complain about order {no}: the {thing} arrived damaged and broken. My data is in me.txt (Documents), and I want no newsletter. Then send it.")

    def form_booking(self):
        who, mail, tel = self._someone()
        day, n, hour = self.day(), self.r.randrange(2, 7), self.r.choice(["18:00", "19:00", "20:00", "21:00"])
        where = self.r.choice(["Inside", "Terrace"])
        self._form("Book a table", [("date", "Date", "date", ""), ("time", "Time", "select", ["17:00", "18:00", "19:00", "20:00", "21:00"]), ("people", "Number of people", "number", ""),
                                    ("place", "Where would you like to sit?", "radio", ["Inside", "Terrace"]), ("name", "Name", "text", ""), ("email", "E-mail", "text", ""),
                                    ("phone", "Phone", "text", "optional"), ("offers", "Send me offers by e-mail", "check", True)],
                   {"date": day.isoformat(), "time": hour, "people": str(n), "place": where, "name": who, "email": mail, "phone": tel, "offers": ""}, "Book now", f"Restaurant {self.r.choice(LAST)}, open every evening.")
        self.ask = self.words(
            f"Book a table at {{url}} for {n} people on {say(day)} at {hour}, {where.lower()}. Name {who}, e-mail {mail}, phone {tel}. No offers by e-mail.",
            f"Reserve a table for {n} on {{url}}: {say(day)}, {hour}, {where.lower()} please. I am {who}, {mail}, {tel}. I don't want their offers.",
            f"We are {n} people and want to eat at the restaurant on {{url}} on {say(day)}, {hour}, sitting {'inside' if where == 'Inside' else 'on the terrace'}. Book it for {who} ({mail}, {tel}), without the offers.",
            f"Please make a reservation on {{url}}. When: {say(day)}, {hour}. How many: {n}. Where: {where.lower()}. Contact: {who}, {mail}, {tel}. Leave out the e-mail offers.")

    def form_register(self):
        r = self.r
        who, mail, tel = self._someone()
        kid, born = f"{r.choice([x for x in FIRST if x != who.split()[0]])} {who.split()[1]}", dt.date(2027 - r.randrange(7, 13), r.randrange(1, 13), r.randrange(1, 29))
        course = r.choice(["Swimming", "Chess", "Painting", "Football"])
        self.files["Documents/family.csv"] = (f"name,role,born,email,phone\n{who},parent,{born.year - 31}-04-11,{mail},{tel}\n{kid},child,{born.isoformat()},,\n"
                                              f"{r.choice([x for x in FIRST if x not in (kid.split()[0], who.split()[0])])} {who.split()[1]},child,{born.year - 3}-0{r.randrange(1, 9)}-15,,\n").encode()
        self._form("Course registration", [("child", "Name of the child", "text", ""), ("born", "Date of birth", "date", ""), ("course", "Course", "select", ["Chess", "Football", "Painting", "Swimming"]),
                                           ("parent", "Name of a parent", "text", ""), ("email", "E-mail of the parent", "text", ""), ("phone", "Phone of the parent", "text", ""),
                                           ("rules", "I accept the course rules", "check", False), ("photos", "You may publish photos of my child", "check", False)],
                   {"child": kid, "born": born.isoformat(), "course": course, "parent": who, "email": mail, "phone": tel, "rules": "yes", "photos": ""}, "Register")
        self.ask = self.words(
            f"Register {kid} for the {course.lower()} course at {{url}}. Everything you need is in Documents/family.csv. Accept the course rules, but no photos.",
            f"Sign {kid} up for {course.lower()} on {{url}}; the details are in family.csv in Documents. The rules are fine, photos are not.",
            f"My child {kid} wants to do {course.lower()}. Please fill in the registration on {{url}} with what is in Documents/family.csv and send it. We accept the rules. They may not publish photos.",
            f"Do the course registration at {{url}} for {kid} ({course.lower()}). Look up birth date and our contact details in Documents/family.csv. Yes to the rules, no to the photos.")

    def form_order(self):
        r = self.r
        who, mail, _ = self._someone()
        street, town = f"{r.choice(LAST)} Street {r.randrange(1, 99)}", r.choice(TOWN)
        things = r.sample(THINGS, 6)
        prices = [r.randrange(300, 4500) / 100 for _ in things]
        pick = r.sample(range(6), 2)
        n = [r.randrange(1, 5) for _ in pick]
        self._form("Office supplies order", [*((f"q{i}", f"{t.capitalize()}, {p:.2f} each: how many?", "number", "optional") for i, (t, p) in enumerate(zip(things, prices))),
                                             ("name", "Name", "text", ""), ("street", "Street and number", "text", ""), ("town", "Town", "text", ""), ("gift", "Gift wrapping (+ 4.00)", "check", True)],
                   {**{f"q{i}": (lambda t: t in ("", "0")) for i in range(6)}, **{f"q{i}": str(k) for i, k in zip(pick, n)}, "name": who, "street": street, "town": town, "gift": ""}, "Send order",
                   "You pay later, by invoice.")
        what = " and ".join(f"{k} × {things[i]}" for i, k in zip(pick, n))
        self.ask = self.words(
            f"Order {what} at {{url}}, for {who}, {street}, {town}. No gift wrapping. Send the order.",
            f"On {{url}} please order {what}. Deliver to {who}, {street}, {town}, without gift wrapping, and send it off.",
            f"We need {what} from {{url}}. Address: {who}, {street}, {town}. Don't pay for gift wrapping. Place the order.",
            f"Please send an order through {{url}}: {what}. It goes to {who}, {street} in {town}; no gift wrap.")

    # ----- looking something up (the real Wikipedia; the right answer is read there when the task is made)
    TOPICS = ("Quokka|Lake Bled|Saiga antelope|Baobab|Khewra Salt Mine|Theremin|Moeraki Boulders|Hingol National Park|Axolotl|Door to Hell|Pallas's cat|Nan Madol|Kea|Mohenjo-daro|"
              "Socotra|Okapi|Kelimutu|Rohtas Fort|Glass frog|Meteora|Hang gliding|Marimba|Skellig Michael|Shoebill|Deosai National Park|Kintsugi|Narwhal|Trullo|Fingal's Cave|Ocarina").split("|")
    PEOPLE = ("Lise Meitner|Abdus Salam|Hedy Lamarr|Chinua Achebe|Emmy Noether|Srinivasa Ramanujan|Grace Hopper|Wangari Maathai|Niels Bohr|Zaha Hadid|Astrid Lindgren|Jorge Luis Borges|"
              "Rosalind Franklin|Faiz Ahmad Faiz|Barbara McClintock|Ole Rømer|Mary Anning|Yuri Gagarin|Chien-Shiung Wu|Subrahmanyan Chandrasekhar|Maria Montessori|Akira Kurosawa").split("|")
    LANDS = "Bhutan|Uruguay|Estonia|Botswana|Oman|Laos|Iceland|Paraguay|Slovenia|Malta|Fiji|Namibia|Latvia|Brunei|Gabon|Panama|Armenia|Suriname|Jordan|Luxembourg".split("|")

    def _pool(self, every, n):
        """Different articles for improving and for the test."""
        half = [x for i, x in enumerate(every) if i % 2 == (self.seed >= 1000)]
        return self.r.sample(half, n)

    def web_first(self):
        self.net = True
        topic = self._pool(self.TOPICS, 1)[0]
        f = f"Documents/{topic.lower()}.txt"
        self.ask = self.words(
            f"Look up {topic} on English Wikipedia and write the first sentence of the article and the address of the page into {f}.",
            f"Find the Wikipedia article (English) about {topic}. Copy its first sentence into a new text file {f}, and below it the link.",
            f"What does the English Wikipedia say about {topic}? Put the opening sentence of the article and the web address into {f}.",
            f"I need the first sentence of the English Wikipedia article on {topic}, with its link, saved as {f}.")

        def expect(home, _):
            text = home.get(f, b"").decode("utf-8", "replace")
            if not text:
                yield f"{f} is not there"
                return
            # Wikipedia's plain text leaves out what stands in brackets (how a word is said), the page shows it: compared without brackets
            whole = bare(wiki(topic)["extract"])[:600]
            sentence = letters(re.split(r"(?<=[a-z0-9)][.])\s+(?=[A-Z])", whole)[0])
            first, got = letters(whole)[:400], letters(bare(text.split("http")[0]))
            same = max((k for k in range(0, min(len(first), len(got)) + 1) if first[:k] in got), default=0)
            if same < min(45, max(20, len(sentence))):
                yield f"the first sentence is not in it (first {same} letters agree)"
            if "en.wikipedia.org/wiki/" not in text and "en.m.wikipedia.org/wiki/" not in text:
                yield "the address is not in it"
        self.expect = expect

    def web_oldest(self):
        self.net = True
        who = self._pool(self.PEOPLE, 3)
        f = "Documents/birthdays.txt"
        self.ask = self.words(
            f"Find out on Wikipedia when {who[0]}, {who[1]} and {who[2]} were born and write the three names with their dates of birth into {f}, one per line, the oldest first.",
            f"I need the birth dates of {who[0]}, {who[1]} and {who[2]} from Wikipedia in a text file, {f}: one line each, sorted from the earliest.",
            f"When were {who[0]}, {who[1]} and {who[2]} born? Check Wikipedia and save a list in {f}, one person per line with the date, starting with whoever was born first.",
            f"Make a text file {f} with the dates of birth of {who[0]}, {who[1]} and {who[2]} (look at Wikipedia). One line for each, earliest birth on top.")

        def expect(home, _):
            lines = [plain(x) for x in home.get(f, b"").decode("utf-8", "replace").splitlines() if x.strip()]
            born = sorted((wikidata_day(w, "P569"), w) for w in who)
            rows = [x for x in lines if any(letters(w.split()[-1]) in letters(x) for w in who)]
            if len(rows) != 3:
                yield f"{len(rows)} of the lines name one of them: {lines}"
                return
            for (d, w), x in zip(born, rows):
                if letters(w.split()[-1]) not in letters(x):
                    yield f"{x!r} is in the place of {w}"
                elif not has_day(x, d):
                    yield f"{x!r} does not have {d}"
        self.expect = expect

    def web_table(self):
        self.net = True
        lands = self._pool(self.LANDS, 3)
        f = "Documents/capitals.csv"
        self.ask = self.words(
            f"Look up the capital and the currency of {lands[0]}, {lands[1]} and {lands[2]} on Wikipedia and save them as {f} with the columns country, capital, currency.",
            f"Make a CSV file {f} with country, capital and currency for {lands[0]}, {lands[1]} and {lands[2]}. Check them on Wikipedia.",
            f"I need a small table, {f}: country, capital, currency. The countries are {lands[0]}, {lands[1]} and {lands[2]}, and the facts should come from Wikipedia.",
            f"From Wikipedia, please collect capital and currency of {lands[0]}, {lands[1]} and {lands[2]}, and write a CSV with the header country,capital,currency to {f}.")

        def expect(home, _):
            import csv
            rows = [[plain(v) for v in r] for r in csv.reader(io.StringIO(home.get(f, b"").decode("utf-8-sig", "replace"))) if r]
            if not rows or [x.lower() for x in rows[0]] != ["country", "capital", "currency"]:
                yield f"the first line is {rows[:1]}"
                return
            if len(rows) != 4:
                yield f"it has {len(rows) - 1} rows"
            for land in lands:
                row = next((r for r in rows[1:] if letters(land) in letters(r[0])), None)
                if row is None or len(row) != 3:
                    yield f"{land}: {row}"
                    continue
                for prop, got in (("P36", row[1]), ("P38", row[2])):
                    names = wikidata_names(land, prop)
                    if not any(letters(n) in letters(got) or (len(letters(got)) > 3 and letters(got) in letters(n)) for n in names):
                        yield f"{land}: {got!r} is not one of {sorted(names)[:6]}"
        self.expect = expect

    def web_facts(self):
        self.net = True
        who = self._pool(self.PEOPLE, 1)[0]
        f = f"Documents/{who.lower()}.docx"
        self.ask = self.words(
            f"Make a Word document {f} about {who}: the name as heading, then when and where they were born and what they are known for, in your own words, from Wikipedia. Three or four sentences.",
            f"Read the Wikipedia article on {who} and write a short text (3-4 sentences) into a new Word file {f}. Date and place of birth should be in it, and the name as a heading.",
            f"Please prepare a short profile of {who} as a Word file, {f}, using Wikipedia. Put the name on top, and mention the date and place of birth and the main achievements in three or four sentences.",
            f"I have to introduce {who} tomorrow. Write me a few sentences from Wikipedia with birth date, birthplace and what they did, under the name as title, and save it as {f}.")

        def expect(home, _):
            b = home.get(f)
            if b is None:
                yield f"{f} is not there"
                return
            lines = [x for x in doc_lines(b) if x]
            text = " ".join(lines)
            if not lines or letters(who.split()[-1]) not in letters(lines[0]) or len(lines[0]) > 80:
                yield f"the first line is {lines[:1]}"
            if not has_day(text, wikidata_day(who, "P569")):
                yield f"the date of birth ({wikidata_day(who, 'P569')}) is not in it"
            if not 30 <= len(text.split()) <= 220:
                yield f"it has {len(text.split())} words"
        self.expect = expect

    # ----- spreadsheets
    def _sales(self, n=9):
        r = self.r
        rows = []
        for t in r.sample(THINGS, n):
            rows.append([t.capitalize(), r.choice(["Kitchen", "Office", "Travel"]), r.randrange(2, 60), r.randrange(150, 6000) / 100])
        return rows

    def sheet_total(self):
        rows, f = self._sales(), "Documents/sales.xlsx"
        self.files[f] = xlsx([["Product", "Group", "Sold", "Price"], *rows])
        self.may = {f}
        self.ask = self.words(
            "In Documents/sales.xlsx add a column Revenue (sold times price) for every product, and the total of that column in the row under the last product. Save the file.",
            "Open sales.xlsx in Documents. Column E should be called Revenue and hold Sold × Price for each row; put the sum of it below. Save it.",
            "How much did we earn? In sales.xlsx (Documents), please add Revenue as a new column next to Price, that is Sold multiplied by Price, with the total underneath, and save.",
            "sales.xlsx in my Documents needs one more column, Revenue: the number sold times the price. Under the last line I want the total revenue. Save it in the same file.")

        def expect(home, _):
            got = sheet(home.get(f, b"")) if f in home else []
            if len(got) < len(rows) + 1:
                yield f"only {len(got)} rows"
                return
            if plain(got[0][4] if len(got[0]) > 4 else "").lower() != "revenue":
                yield f"the heading is {got[0]}"
            for a, b in zip(rows, got[1:]):
                if b[:4] != a:
                    yield f"the row {a} became {b[:4]}"
                elif len(b) < 5 or num(b[4]) is None or abs(num(b[4]) - a[2] * a[3]) > 0.011:
                    yield f"revenue of {a[0]} is {b[4] if len(b) > 4 else None}, not {a[2] * a[3]:.2f}"
            total = sum(a[2] * a[3] for a in rows)
            if not any(num(v) is not None and abs(num(v) - total) < 0.02 for row in got[len(rows) + 1:] for v in row):
                yield f"the total {total:.2f} is not under the table"
        self.expect = expect

    def sheet_sort(self):
        r = self.r
        f = "Documents/members.xlsx"
        rows = [[self.person(), r.choice(TOWN), dt.date(2015, 1, 1) + dt.timedelta(days=i * 211 + r.randrange(200)), r.randrange(10, 90)] for i in range(10)]
        r.shuffle(rows)
        self.files[f] = xlsx([["Name", "Town", "Member since", "Points"], *rows])
        self.may = {f}
        by, key, words = r.choice([(3, lambda x: -x[3], "by points, highest first"), (2, lambda x: x[2], "by the date they joined, longest members first")])
        self.ask = self.words(
            f"Sort the table in Documents/members.xlsx {words}, and save it. The headings stay on top.",
            f"Please open members.xlsx from Documents, order the rows {words}, keep each person's data together, and save.",
            f"I want the members in members.xlsx (Documents) listed {words}. The heading row must stay the first one. Save the file.",
            f"Put the list in members.xlsx in order: {words}. Everything in a row belongs together. It is in Documents; save it there.")
        want = [key(x) for x in sorted(rows, key=key)]

        def expect(home, _):
            got = sheet(home.get(f, b"")) if f in home else []
            fix = [[(v.date() if isinstance(v, dt.datetime) else v) for v in x[:4]] for x in got]
            if not fix or fix[0] != ["Name", "Town", "Member since", "Points"]:
                yield f"the headings are {fix[:1]}"
            elif sorted(map(str, fix[1:])) != sorted(map(str, rows)):
                yield "the rows are not the same people with the same data"
            elif [key(x) for x in fix[1:]] != want:
                yield "the order is not right"
        self.expect = expect

    def sheet_group(self):
        r, f = self.r, "Documents/expenses.xlsx"
        groups = r.sample(["Food", "Travel", "Rent", "Books", "Health", "Gifts"], 3)
        rows = [[dt.date(2026, r.randrange(1, 13), r.randrange(1, 28)), r.choice(groups) if i > 2 else groups[i], r.randrange(300, 20000) / 100] for i in range(12)]
        self.files[f] = xlsx([["Date", "Category", "Amount"], *rows])
        self.may = {f}
        self.ask = self.words(
            "In Documents/expenses.xlsx work out how much was spent in each category. Write the category names into column E and their totals into column F, starting in row 2, and save.",
            "Open expenses.xlsx (Documents) and add a small summary beside the table: categories in E, sums in F, from row 2 down. Save the file.",
            "How much did I spend per category? Put the answer into expenses.xlsx in Documents: column E for the category, column F for its total, beginning in E2 and F2. Save it.",
            "Please summarise expenses.xlsx in my Documents by category. The list of categories goes to E2 and below, the sum of the amounts next to each in F. Then save.")
        want = {g: round(sum(x[2] for x in rows if x[1] == g), 2) for g in {x[1] for x in rows}}

        def expect(home, _):
            got = sheet(home.get(f, b"")) if f in home else []
            base = [[(v.date() if isinstance(v, dt.datetime) else v) for v in x[:3]] for x in got][1:13]
            if base != rows:
                yield "the table itself was changed"
            pairs = {plain(x[4]): num(x[5]) for x in got if len(x) > 5 and plain(x[4] or "") in want}
            for g, v in want.items():
                if pairs.get(g) is None or abs(pairs[g] - v) > 0.011:
                    yield f"{g}: {pairs.get(g)}, not {v}"
        self.expect = expect

    def sheet_clean(self):
        r, f = self.r, "Documents/orders.xlsx"
        rows = [[f"R-{r.randrange(1000, 9999)}", self.person(), r.choice(THINGS), r.choice(["paid", "open", "cancelled"]) if i > 3 else ["cancelled", "paid", "cancelled", "open"][i]] for i in range(11)]
        r.shuffle(rows)
        self.files[f] = xlsx([["Order", "Customer", "Item", "Status"], *rows])
        self.may = {f}
        self.ask = self.words(
            "Delete the rows of all cancelled orders from Documents/orders.xlsx, without leaving gaps, and save it.",
            "In orders.xlsx (Documents) remove every line whose status is cancelled. No empty rows please. Save the file.",
            "Please take the cancelled orders out of orders.xlsx in Documents, whole rows, so that no blank lines are left. Save it afterwards.",
            "orders.xlsx in my Documents still lists orders that were cancelled. Get rid of those rows completely and save; the others must stay as they are.")
        want = [x for x in rows if x[3] != "cancelled"]

        def expect(home, _):
            got = [x[:4] for x in sheet(home.get(f, b""))] if f in home else []
            if got != [["Order", "Customer", "Item", "Status"], *want]:
                yield f"{len(got) - 1} rows, expected {len(want)}: {[x for x in got[1:] if x not in want][:3]}"
        self.expect = expect


# ---------- Wikipedia, for the checks ----------
class NoAnswer(Exception):
    """Wikipedia did not answer the CHECK: says nothing about the task."""


KEPT = Path.home() / ".cache/tandem-bench/jobs-wiki"


def bare(text):
    """The text without what stands in round brackets, also brackets within brackets."""
    old = None
    while old != text:
        old, text = text, re.sub(r"\s*\([^()]*\)", "", text)
    return text


def letters(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", re.sub(r"\[\d+\]", "", str(s)).replace("ø", "o").replace("Ø", "O")).encode("ascii", "ignore").decode().lower())


def ask_web(url: str) -> dict:
    f = KEPT / f"{zlib.crc32(url.encode()):08x}.json"
    if not f.exists():
        KEPT.mkdir(parents=True, exist_ok=True)
        for wait in (5, 15, 40, 90, None):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "openview-everyday-test/1.0"}), timeout=30) as r:
                    f.write_bytes(r.read())
                break
            except OSError as e:                       # "too many requests" too
                if wait is None:
                    raise NoAnswer(f"{url[:80]}: {e}") from e
                time.sleep(wait)
    return json.loads(f.read_text())


def wiki(title: str) -> dict:
    d = ask_web("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({"action": "query", "prop": "extracts|pageprops", "exintro": 1, "explaintext": 1, "redirects": 1, "format": "json", "titles": title}))
    return next(iter(d["query"]["pages"].values()))


def _claims(title: str, prop: str) -> list:
    q = wiki(title)["pageprops"]["wikibase_item"]
    got = ask_web(f"https://www.wikidata.org/w/api.php?action=wbgetclaims&format=json&entity={q}&property={prop}")["claims"].get(prop, [])
    best = [c for c in got if c["rank"] == "preferred"] or [c for c in got if c["rank"] != "deprecated"]
    return [c["mainsnak"]["datavalue"]["value"] for c in best if "datavalue" in c["mainsnak"]]


def wikidata_day(title: str, prop: str) -> dt.date:
    return dt.date.fromisoformat(_claims(title, prop)[0]["time"][1:11])


def wikidata_names(title: str, prop: str) -> set[str]:
    out = set()
    for v in _claims(title, prop):
        e = ask_web(f"https://www.wikidata.org/w/api.php?action=wbgetentities&format=json&ids={v['id']}&props=labels|aliases&languages=en")["entities"][v["id"]]
        out |= {e["labels"]["en"]["value"], *(a["value"] for a in e.get("aliases", {}).get("en", []))}
    return out


def has_day(text: str, d: dt.date) -> bool:
    m, x = MONTHS[d.month - 1], plain(text)
    return bool(re.search(rf"\b0?{d.day}(st|nd|rd|th)?( of)? ({m}|{m[:3]})\.?,? {d.year}\b|\b({m}|{m[:3]})\.? 0?{d.day}(st|nd|rd|th)?,? {d.year}\b", x, re.I)
                or d.isoformat() in x or re.search(rf"\b0?{d.day}[./-]0?{d.month}[./-]{d.year}\b|\b0?{d.month}[./-]0?{d.day}[./-]{d.year}\b", x))
