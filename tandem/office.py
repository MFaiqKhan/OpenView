"""Documents and slides: what is in the whole document, selecting words in it, and filling shapes on a slide.

Words and shapes are selected through the accessibility interface, not by aiming at them; what was typed is read back,
because an office program likes to change it (' becomes ’)."""
from __future__ import annotations

import contextlib
import os
import re
import time
import zipfile
from xml.etree import ElementTree as ET

from . import a11y
from .looks import Open, Pages, Slides
from .elements import Element

OFFICE = ("libreoffice", "soffice")
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
PP = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
OT = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
OD = "{urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}"
OO = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"
OTB = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
OPR = "{urn:oasis:names:tc:opendocument:xmlns:presentation:1.0}"
OS = "{urn:oasis:names:tc:opendocument:xmlns:style:1.0}"
FO = "{urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0}"
TYPED = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", " ": " "})


def _xml(z: zipfile.ZipFile, name: str):
    if z.getinfo(name).file_size > 30_000_000:
        raise ValueError("too large")
    data = z.read(name)
    if b"<!DOCTYPE" in data[:2000] or b"<!ENTITY" in data[:2000]:
        raise ValueError("not a plain document")
    return ET.fromstring(data)


def _words(el, text: str, tab: str = "", br: str = "") -> str:
    return "".join((x.text or "") if x.tag == text else "\t" if x.tag == tab else "\n" if x.tag == br else "" for x in el.iter())


FALLBACK, TEXTBOX, SDT, INSIDE = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback", W + "txbxContent", W + "sdt", W + "sdtContent"


def _open_controls(el, tag: str):
    """The children of this kind, also those that stand in a field to fill in (a content control), or a control in a control."""
    for c in el:
        if c.tag == tag:
            yield c
        elif c.tag in (SDT, INSIDE):
            yield from _open_controls(c, tag)


def _boxes_out(root) -> None:
    """A text box stands in the file twice, new and for old programs, and in the middle of the paragraph it is fastened to. Once is enough, as a paragraph of
    its own behind that one."""
    for el in list(root.iter()):
        for c in [c for c in el if c.tag == FALLBACK]:
            el.remove(c)
    body = root.find(W + "body")
    if body is None or root.find(f".//{TEXTBOX}") is None:
        return
    for i in range(len(body) - 1, -1, -1):
        found = [(up, box) for up in body[i].iter() for box in up if box.tag == TEXTBOX]
        for up, box in found:
            up.remove(box)
        if body[i].tag == W + "p":
            for n, p in enumerate((p for _, box in found for p in _open_controls(box, W + "p")), 1):
                body.insert(i + n, p)
        elif found:                      # in a table: at the end of its cell
            for up, box in found:
                body[i].append(box)


def _odt_text(el) -> str:
    out = [el.text or ""]
    for c in el:
        out.append(" " * int(c.get(OT + "c", 1)) if c.tag == OT + "s" else "\t" if c.tag == OT + "tab" else "" if c.tag == OO + "annotation" else _odt_text(c))
        out.append(c.tail or "")
    return "".join(out)


def _in_cell(cell, paragraph: str, said) -> str:
    """The words in a cell of a table; its paragraphs do not run into each other ("9:00Room 5")."""
    return " ".join(" ".join(said(p) for p in cell.iter(paragraph)).split())


def _note(look: str) -> str:
    return f"  [{look}]" if look else ""


def _docx_pieces(root):
    """What has words in a Word file, from its first to its last piece: (what it is, its words, itself)."""
    _boxes_out(root)

    def parts(el):
        for c in el:
            if c.tag in (SDT, INSIDE):
                yield from parts(c)
            else:
                yield c
    for el in parts(root.find(W + "body")):
        if el.tag == W + "tbl":
            for row in el.iter(W + "tr"):
                yield "table row", " | ".join(_in_cell(c, W + "p", lambda p: _words(p, W + "t", W + "tab", W + "br")) for c in _open_controls(row, W + "tc")), row
            if words := " ".join(" ".join(_words(b, W + "t").split()) for b in el.findall(TEXTBOX)):
                yield "in a box in the table", words, el
        elif el.tag == W + "p" and (t := _words(el, W + "t", W + "tab", W + "br").strip()):
            yield "paragraph", t, el


def _docx(z, looks: bool = False) -> list[str]:
    pages = Pages(z, _xml) if looks else None
    out, n = [f"usual text: {u}"] if pages and (u := pages.usual()) else [], 0
    for what, t, el in _docx_pieces(_xml(z, "word/document.xml")):
        if what != "paragraph":
            out.append(f"   {what}: {t}")
            continue
        n += 1
        style = el.find(f"{W}pPr/{W}pStyle")
        out.append(f"{n}. " + (f"[{style.get(W + 'val')}] " if style is not None else "") + t + (_note(pages.text(el)) if pages else ""))
    return out


def _odt_pieces(el):
    for c in el:
        if c.tag in (OT + "p", OT + "h"):
            if t := _odt_text(c).strip():
                yield "paragraph", t, c
        elif c.tag == OTB + "table":
            for row in c.iter(OTB + "table-row"):
                yield "table row", " | ".join(_in_cell(x, OT + "p", _odt_text) for x in row.findall(OTB + "table-cell")), row
        elif c.tag in (OT + "list", OT + "list-item", OT + "section"):
            yield from _odt_pieces(c)


def _odt(z, looks: bool = False) -> list[str]:
    root = _xml(z, "content.xml")
    see = Open(z, _xml, root) if looks else None
    out, n = [f"usual text: {u}"] if see and (u := see.usual()) else [], 0
    for what, t, c in _odt_pieces(root.find(f"{OO}body/{OO}text")):
        if what != "paragraph":
            out.append(f"   {what}: {t}")
            continue
        n += 1
        out.append(f"{n}. " + ("[Heading] " if c.tag == OT + "h" else "") + t + (_note(see.text(c)) if see else ""))
    return out


def _slide_size(w: float, h: float) -> list[str]:
    """In cm, from the file: neither the window nor its accessibility tree tells it."""
    if not (w > 0 and h > 0):
        return []
    return [f"size of every slide: {w:.2f} x {h:.2f} cm ({w / 2.54:.2f} x {h / 2.54:.2f} inches), " + ("landscape" if w > h else "portrait" if h > w else "square")]


def _pptx(z, looks: bool = False) -> list[str]:
    see = Slides(z, _xml) if looks else None
    show = _xml(z, "ppt/presentation.xml")
    size = show.find(PP + "sldSz")
    out = _slide_size(int(size.get("cx", 0)) / 360000, int(size.get("cy", 0)) / 360000) if size is not None else []
    for i, name in enumerate(_show(z, show), 1):
        parts, bare, slide = [], 0, _xml(z, name)
        tree = slide.find(f"{PP}cSld/{PP}spTree")
        top = set(tree) if tree is not None else set()
        if see:
            see.open(name)
            if bg := see.background():
                parts.append(f"background {bg}")
        for el in slide.iter():
            look = _note(see.shape(el, el in top)) if see and el.tag in (PP + "sp", PP + "pic") else _note(see.place(el)) if see and el.tag == PP + "graphicFrame" and el in top else ""
            if el.tag == PP + "sp":
                kind = el.find(f".//{PP}ph")
                t = " / ".join(x for p in el.iter(A + "p") if (x := _words(p, A + "t").strip()))
                if t or kind is not None:
                    parts.append((f"{kind.get('type', 'text')}: " if kind is not None else "text: ") + (repr(t) if t else "(empty)") + look)
                elif look:
                    bare += 1
                    if bare < 4:
                        parts.append("shape" + look)
            elif el.tag == PP + "pic":
                parts.append("picture" + look)
            elif look:
                parts.append("table or chart" + look)
            elif el.tag == A + "tbl":
                parts.append("table: " + " / ".join(" | ".join(_in_cell(c, A + "p", lambda p: _words(p, A + "t", "", A + "br")) for c in r.iter(A + "tc")) for r in el.iter(A + "tr"))[:400])
        if bare > 3:
            parts.append(f"{bare - 3} more shapes without words")
        parts += [f"speaker notes: {t!r}"] if (t := _spoken(z, name)) else []
        out.append(f"slide {i}: " + ("; ".join(parts) or "(empty)"))
    return out


def _show(z, show) -> list[str]:
    """Where the slides stand in the file, in the order they are shown."""
    rels = {r.get("Id"): r.get("Target") for r in _xml(z, "ppt/_rels/presentation.xml.rels")}
    return ["ppt/" + rels[s.get(R + "id")].lstrip("/").removeprefix("ppt/") for s in show.iter(PP + "sldId")]


def _spoken(z, name: str) -> str:
    """The speaker notes of a slide."""
    try:
        notes = next(r.get("Target") for r in _xml(z, re.sub(r"slides/(.*)$", r"slides/_rels/\1.rels", name)) if r.get("Type", "").endswith("/notesSlide"))
        return " / ".join(x for sp in _xml(z, "ppt/" + notes.replace("../", "")).iter(PP + "sp") if (ph := sp.find(f".//{PP}ph")) is not None and ph.get("type") == "body"
                          for p in sp.iter(A + "p") if (x := _words(p, A + "t").strip()))
    except (StopIteration, KeyError):
        return ""


def _cm(length: str | None) -> float:
    m = re.fullmatch(r"(-?[\d.]+)(cm|mm|in|pt)", length or "")
    return float(m[1]) * {"cm": 1, "mm": 0.1, "in": 2.54, "pt": 2.54 / 72}[m[2]] if m else 0.0


def _odp(z, looks: bool = False) -> list[str]:
    root = _xml(z, "content.xml")
    see = Open(z, _xml, root) if looks else None
    pages = list(root.iter(OD + "page"))
    out = []
    try:
        styles = _xml(z, "styles.xml")
        master = next(m for m in styles.iter(OS + "master-page") if not pages or m.get(OS + "name") == pages[0].get(OD + "master-page-name"))
        layout = next(x for x in styles.iter(OS + "page-layout") if x.get(OS + "name") == master.get(OS + "page-layout-name")).find(OS + "page-layout-properties")
        out = _slide_size(_cm(layout.get(FO + "page-width")), _cm(layout.get(FO + "page-height")))
    except (StopIteration, KeyError, AttributeError):
        pass
    for i, page in enumerate(pages, 1):
        notes = page.find(OPR + "notes")
        hidden = set(notes.iter()) if notes is not None else set()
        parts, bare = [f"background {bg}"] if see and (bg := see.background(page)) else [], 0
        for el in page.iter():
            if el in hidden:
                continue
            if el.tag in (OD + "frame", OD + "custom-shape", OD + "rect", OD + "ellipse"):
                t = " / ".join(x for p in el.iter(OT + "p") if (x := _odt_text(p).strip()))
                kind, look = el.get(OPR + "class"), _note(see.shape(el, _cm)) if see else ""
                if t or kind and el.find(OD + "image") is None:
                    parts.append(f"{kind or 'text'}: " + (repr(t) if t else "(empty)") + look)
                elif el.find(OD + "image") is not None:
                    parts.append("picture" + look)
                elif look:
                    bare += 1
                    if bare < 4:
                        parts.append("shape" + look)
        if bare > 3:
            parts.append(f"{bare - 3} more shapes without words")
        t = " / ".join(x for f in (notes.iter(OD + "frame") if notes is not None else ()) if f.get(OPR + "class") in (None, "notes") for p in f.iter(OT + "p") if (x := _odt_text(p).strip()))
        out.append(f"slide {i}: " + ("; ".join(parts + ([f"speaker notes: {t!r}"] if t else [])) or "(empty)"))
    return out


READ = {".docx": _docx, ".odt": _odt, ".pptx": _pptx, ".odp": _odp}
NUMBERS = ("sldNum", "dt", "ftr")       # what stands on every slide by itself: its number, the date, the footer


def _slide_words(z, odp: bool):
    """(number of the slide, one text on it)."""
    if odp:
        for i, page in enumerate(_xml(z, "content.xml").iter(OD + "page"), 1):
            notes = page.find(OPR + "notes")
            hidden = set(notes.iter()) if notes is not None else set()
            for el in page.iter():
                if el in hidden:
                    continue
                if el.tag == OTB + "table-row":
                    yield i, " | ".join(_in_cell(x, OT + "p", _odt_text) for x in el.findall(OTB + "table-cell"))
                elif el.tag in (OD + "text-box", OD + "custom-shape", OD + "rect", OD + "ellipse"):
                    yield i, " / ".join(x for p in el.iter(OT + "p") if (x := _odt_text(p).strip()))
            yield i, " / ".join(x for p in (notes.iter(OT + "p") if notes is not None else ()) if (x := _odt_text(p).strip()))
        return
    for i, name in enumerate(_show(z, _xml(z, "ppt/presentation.xml")), 1):
        for el in _xml(z, name).iter():
            if el.tag == PP + "sp" and ((ph := el.find(f".//{PP}ph")) is None or ph.get("type") not in NUMBERS):
                yield i, " / ".join(x for p in el.iter(A + "p") if (x := "".join(_words(c, A + "t") for c in p if c.tag != A + "fld").strip()))
            elif el.tag == A + "tr":
                yield i, " | ".join(_in_cell(c, A + "p", lambda p: _words(p, A + "t", "", A + "br")) for c in el.iter(A + "tc"))
        yield i, _spoken(z, name)


def words(path: str) -> list[tuple[str, int, str]]:
    """The words alone, piece by piece: ("paragraph", 3, "Dear Ms ..."), to compare two versions of a document. Styles and looks are left out, because every
    program names them in its own way: of 52 Word files that LibreOffice had only opened and saved, 43 seemed changed by them."""
    ext, n = os.path.splitext(path)[1].lower(), {}
    with zipfile.ZipFile(path) as z:
        if ext in (".pptx", ".odp"):
            return [("slide", i, t) for i, t in _slide_words(z, ext == ".odp") if t.strip(" |")]
        some = _docx_pieces(_xml(z, "word/document.xml")) if ext == ".docx" else _odt_pieces(_xml(z, "content.xml").find(f"{OO}body/{OO}text"))
        out = []
        for what, t, _ in some:
            n[what] = n.get(what, 0) + 1
            out.append((what, n[what], t))
        return out


def program(path: str) -> str:
    """Which program wrote this office file, with its version; "" if the file does not say."""
    with contextlib.suppress(KeyError, ValueError, OSError, zipfile.BadZipFile, ET.ParseError), zipfile.ZipFile(path) as z:
        odf = "meta.xml" in z.namelist()
        said = {el.tag.rpartition("}")[2]: (el.text or "").strip() for el in _xml(z, "meta.xml" if odf else "docProps/app.xml").iter()}
        return said.get("generator", "") if odf else " ".join(x for x in (said.get("Application"), said.get("AppVersion")) if x)
    return ""


def outline(path: str, limit: int = 6000) -> tuple[list[str], int]:
    """The text of a document, one line per paragraph or slide, shortened to fit. Second value: how many lines it has."""
    read = READ.get(os.path.splitext(path)[1].lower())
    if read is None or os.path.getsize(path) > 100_000_000:
        return [], 0
    with zipfile.ZipFile(path) as z:
        lines = read(z)
        if sum(map(len, lines)) < limit:            # how it looks comes second: only if all the words fit anyway
            try:
                more = read(z, True)
                if sum(min(len(ln), 1200) + 1 for ln in more) <= limit:
                    lines = more
            except (KeyError, ValueError, AttributeError, TypeError, IndexError):
                pass
    total = len(lines)
    for cut in (1200, 500, 250, 140, 80):
        short = [ln if len(ln) <= cut else f"{ln[:cut]} [... {len(ln) - cut} more signs]" for ln in lines]
        if sum(map(len, short)) + len(short) <= limit:
            return short, total
    out, size = [], 0
    for ln in short:
        size += len(ln) + 1
        if size > limit:
            break
        out.append(ln)
    return out, total


def same_but_typed(text: str, now: str) -> int:
    """Where text stands in now if quotes, dashes and capitals are not looked at; -1 if nowhere."""
    return now.translate(TYPED).lower().find(text.translate(TYPED).lower()) if text else -1


class Documents:
    """Part of the agent: the outline of an open document, select_text, and typing into shapes and paragraphs."""
    _outline_of: tuple = ()
    _turned = ""            # "portrait" or "landscape", once that was chosen in a drop-down

    def _in_office(self) -> bool:
        a = self.b.active_window() if hasattr(self.b, "active_window") else None
        c = str((a or {}).get("app") or (a or {}).get("cls") or "").lower()
        return any(x in c for x in OFFICE) and not self._front_hidden()

    def _document(self) -> str | None:
        """The path of the document in front, if its name is clear."""
        m = re.match(r"^(.+\.(?:docx|odt|pptx|odp)) [-—–] ", self._front_title(), re.I)
        if not m:
            return None
        found = [f for f in self._named(m[1]) if os.path.isfile(f)]
        return found[0] if len(found) == 1 and not self._hidden_name(found[0]) else None

    def _saved(self, since: float) -> str:
        """Did the key to save really save? The window often does not show it, so look at the file."""
        m = re.match(r"^[*●•\s]*(?:\(modified\) )?(.{1,200}?\.\w{1,6})\*?(?: \([^)]*\))? [-—–] ", self._front_title())
        if not m:
            return ""
        title, found = self._front_title(), [f for f in self._named(os.path.basename(m[1].strip())) if os.path.isfile(f)]
        if not found:
            return ""
        size = max(map(os.path.getsize, found))
        limit = min(15.0, 2.5 + size / 5e6)           # a presentation with a video in it takes several seconds
        pressed = not self._in_office()
        while time.time() - since < limit and not self.stop_event.is_set():
            if not pressed and time.time() - since > 1.2:
                # LibreOffice does not get the shortcut while the keyboard is in its side panel; its Save button always works
                pressed = True
                save = next((e for e in self.b.snapshot() if e.role == "push button" and e.name == "Save" and e.layer == 1 and e.win == title and "disabled" not in e.states), None)
                if save is not None and self._front_title() == title:
                    self.b.click(*self._safe_point(save.box[0] + min(save.box[2], save.box[3]) // 2, save.center[1]))
                    limit += 1.2
            for f in found:
                if os.path.isfile(f) and os.path.getmtime(f) >= since - 0.02:
                    return f": saved, {self._short(f)} was just written" + self._not_turned(f)
            if self._front_title() != title:
                return ": a question or window opened; answer it to save"
            time.sleep(0.1)
        ago = int(time.time() - max((os.path.getmtime(f) for f in found if os.path.isfile(f)), default=0))
        return f", but nothing was written. {self._short(found[0])} was saved {ago} s ago: if you changed nothing since then, that is fine" if ago < 900 else \
            ", but nothing was written to the file. If something was changed, look for a question or use the menu"

    def _not_turned(self, path: str) -> str:
        """LibreOffice shows "Portrait" in its side panel and still keeps slides with a size of their own as they are."""
        want = self._turned if path.lower().endswith((".pptx", ".odp")) else ""
        if not want:
            return ""
        try:
            lines, _ = outline(path)
        except Exception:  # noqa: BLE001
            return ""
        has = lines[0].rsplit(", ", 1)[-1] if lines and lines[0].startswith("size of every slide") else want
        if has == want or has == "square":
            return ""
        return (f". BUT THE SLIDES IN THE FILE ARE STILL {has.upper()}: the program did not take over the choice {want!r}. "
                f"Use the menu instead: Slide > Slide Properties, choose {want} there, then OK, and save again")

    def _document_lines(self) -> list[Element]:
        """The whole document as it was last saved; the window shows only a part of it."""
        path = self._document()
        if not path:
            return []
        try:
            key = (path, os.stat(path).st_mtime_ns)
            if self._outline_of[:2] != key:
                self._outline_of = (*key, *outline(path))
        except Exception as e:  # noqa: BLE001  (broken or protected file: the window still shows it)
            self._rec.event("outline_error", error=repr(e)[:200])
            self._outline_of = (path, None, [], 0)
        lines, total = self._outline_of[2:]
        out = [Element(0, "paragraph", ln, (0, 0, 0, 0), "", 0) for ln in lines]
        if total > len(lines):
            out.append(Element(0, "paragraph", f"[... {total - len(lines)} more]", (0, 0, 0, 0), "", 0))
        return out

    # ---------- shapes ----------
    def _pick(self, els: list, edit: bool = False) -> bool:
        """Select shapes on the slide; edit: and open the text of the last one."""
        if not a11y.pick(els):
            return False
        time.sleep(0.25)
        for _ in range(3):
            if self._keys_on_slide(els[0]):
                break
            x, y, bare = self._bare_place(els[0])      # the keyboard is in the list of slides or in the side panel
            self.b.click(x, y)
            time.sleep(0.45)
            if not bare:
                self.b.key("Escape")                   # the click may have opened the text of a shape
                time.sleep(0.1)
            if not a11y.pick(els):
                return False
            time.sleep(0.25)
        else:
            if not self._keys_on_slide(els[0]):
                return False
        if edit:
            self.b.key("F2")
            time.sleep(0.35)
        return True

    def _keys_on_slide(self, shape) -> bool:
        """A selected shape says that it has the keyboard, and the slide in the list beside it may say so too: then the list has it."""
        return a11y.keys_on_slide(shape) and not any(a11y.has_focus(e) for e in self._elements.values()
                                                     if e.acc is not None and e.role not in ("shape", "label", "document presentation"))

    def _bare_place(self, shape) -> tuple[int, int, bool]:
        """A place on or beside the slide where no shape is; else the middle of this shape."""
        paper = next((e for e in self._elements.values() if e.role == "document presentation"), None)
        boxes = [e.box for e in self._elements.values() if e is not paper and e.role != "label" and e.box[2] > 0 and e.box[3] > 0]
        if paper is not None:
            x0, y0, w, h = paper.box
            for j in range(1, 24):
                for i in range(1, 32):
                    x, y = x0 + w * i // 32, y0 + h * j // 24
                    if not any(b[0] - 8 <= x <= b[0] + b[2] + 8 and b[1] - 8 <= y <= b[1] + b[3] + 8 for b in boxes):
                        return x, y, True
        return *self._safe_point(*shape.center), False

    def _type_shape(self, el, text: str, replace: bool) -> str:
        old = a11y.parts(el)
        lines = text.split("\n")
        if replace and len(old) == len(lines) and all(old):
            for p, ln in zip(a11y.text_parts(el), lines):   # keeps the looks of each line, and no autocorrect
                a11y.put_text(p, ln)
            time.sleep(0.2)
            if a11y.parts(el) == lines:
                return f"the text of {el.name!r} is now {text[:200]!r}"
        if not self._pick([el], edit=True):
            return f"error: {el.name!r} could not be selected"
        if replace:
            self.b.key("ctrl+a")
        else:
            self.b.key("ctrl+End")
        time.sleep(0.05)
        typed = self._type(text)
        if typed < len(text):
            return f"typed only {typed} of {len(text)} characters, then held still (the user spoke, took the mouse or changed the window)"
        time.sleep(0.25)
        self._exact(a11y.text_parts(el), text)
        self.b.key("Escape")
        time.sleep(0.2)
        return f"the text of {el.name!r} is now {' / '.join(a11y.parts(el))[:300]!r}"

    def _exact(self, paragraphs: list, text: str):
        """Take back what autocorrect changed in text that was just typed."""
        for ln in text.split("\n"):
            for p in paragraphs if ln.strip() else ():
                now = a11y.text_of(p)
                if ln in now:
                    break
                at = same_but_typed(ln, now)
                if at >= 0:
                    changed = [(at + i, c) for i, c in enumerate(ln) if now[at + i] != c]
                    self._repairs.append({"autocorrect": now[at:at + len(ln)][:80], "used": ln[:80]})
                    for i, c in changed:
                        a11y.swap(p, i, c)
                    break

    def _slide_cell(self, el):
        """The cell of a table on a slide that this element is, or is a paragraph of; else None."""
        if el is None or el.page or el.acc is None or el.role not in ("table cell", "paragraph", "heading") or not hasattr(a11y, "cell_paragraphs"):
            return None
        els = [e for e in self._elements.values() if e.layer]
        if not any(e.role == "document presentation" and e.win == el.win for e in els):
            return None
        if el.role == "table cell":
            return el
        for e in reversed(els[:next((i for i, x in enumerate(els) if x is el), 0)]):       # its paragraphs follow a cell in the list
            if e.role not in ("paragraph", "heading"):
                return e if e.role == "table cell" and any(p == el.acc for p in a11y.cell_paragraphs(e)) else None
        return None

    def _type_slide_cell(self, cell, el, text: str, replace: bool) -> str:
        """Straight into the cell. Through the keyboard it went into another one: LibreOffice says yes when the cursor is to be put into a
        cell, but leaves it in the one that is being edited, and a double-click on another cell sometimes does the same (26 December 2026)."""
        parts = a11y.cell_paragraphs(cell)
        old = [a11y.text_of(p) for p in parts]
        one = next((i for i, p in enumerate(parts) if el is not cell and p == el.acc), None)
        if one is not None:
            want, i = old[:], one
            want[i] = text if replace else old[i] + text
        else:
            want = text.split("\n") if replace else old[:-1] + ((old[-1] if old else "") + text).split("\n")
        name = cell.name or "the cell"
        if not parts:
            return f"NOT typed: nothing can be written into the table cell {name!r} directly. Double-click it, look where the cursor is, then type without an id"
        lines = [x for x in "\n".join(want).split("\n") if x]
        put = want[:len(parts) - 1] + ["\n".join(want[len(parts) - 1:])]       # lines there is no paragraph for yet go into the last one
        for p, now, new in zip(parts, old, put + [""] * (len(parts) - len(put))):
            if now != new:
                a11y.put_text(p, new)
        t0, now = time.time(), []
        while time.time() - t0 < 1.0:       # a new paragraph is told a little later
            time.sleep(0.1)
            now = [a11y.text_of(p) for p in a11y.cell_paragraphs(cell)]
            if [x for x in now if x] == lines:
                return f"the table cell {name!r} now reads {' / '.join(now)[:300]!r}"
        if len(lines) > len(parts) and [x for x in now if x] == lines[:len([x for x in now if x])]:
            return f"wrote {len(lines)} lines into the table cell {name!r}. LibreOffice does not tell all of them yet: {' / '.join(now)[:200]!r}. Do not write them again"
        return f"typed, but the table cell {name!r} now reads {' / '.join(now)[:300]!r}. Look at it and put it right"

    def _type_paragraph(self, el, text: str, replace: bool) -> str | None:
        """Write into one paragraph of an open document. None: do it the usual way."""
        n = len(a11y.text_of(el.acc))
        if not (a11y.select_range(el.acc, 0, n) if replace and n else a11y.caret(el.acc, n)):
            return None
        time.sleep(0.1)
        typed = self._type(text)
        if typed < len(text):
            return f"typed only {typed} of {len(text)} characters, then held still (the user spoke, took the mouse or changed the window)"
        time.sleep(0.2)
        if "\n" not in text:
            self._exact([el.acc], text)
            return f"the paragraph now reads {a11y.text_of(el.acc)[:300]!r}"
        return f"typed {len(text)} characters " + ("in its place" if replace else "at its end")

    # ---------- words ----------
    def _select_text(self, act: dict) -> str:
        text, every = str(act.get("text") or ""), bool(act.get("all"))
        if not text.strip():
            return 'error: give the "text" to select, copied exactly'
        if not hasattr(a11y, "text_parts"):
            return "error: not possible on this system; double-click a word or use shift and the arrow keys"
        own = [self._elements[act["id"]]] if act.get("id") in self._elements else []
        if not every and "\n" not in text:
            title = self._front_title()
            for e in own or [x for x in self._elements.values() if x.acc is not None and x.win in ("", title)]:
                for p in a11y.text_parts(e):
                    now = a11y.text_of(p)
                    at = now.find(text)
                    at = at if at >= 0 else now.lower().find(text.lower()) if len(now.lower()) == len(now) else -1
                    if at < 0:
                        continue
                    if e.role == "shape" and not self._pick([e], edit=True):
                        continue
                    if a11y.select_range(p, at, at + len(text)):
                        self._last_app = e.app
                        return f"selected {text[:80]!r} in {now[max(0, at - 30):at + len(text) + 30]!r}"
        if self._in_office():
            return self._find_text(text, every)
        return f"error: {text[:60]!r} is not in the text of this window. Copy it exactly from ELEMENTS, or scroll to it first"

    def _select_paragraphs(self, els: list) -> str:
        """From the start of the first to the end of the last one. A document knows only one block, not single paragraphs."""
        every = [e for e in self._elements.values() if e.role in ("paragraph", "heading") and not e.page and e.acc is not None and e.win == els[0].win]
        at = sorted(every.index(e) for e in els)
        if at != list(range(at[0], at[-1] + 1)):
            return "error: only paragraphs that follow each other can be selected together. Change them one after the other: select_text in each, then the button or menu"
        first, last = every[at[0]], every[at[-1]]
        n = len(a11y.text_of(last.acc))
        if not a11y.caret(first.acc, 0):
            return "error: the cursor could not be put there; use select_text in each paragraph"
        time.sleep(0.15)
        whole = lambda: a11y.selected_range(last.acc) == (0, n)     # noqa: E731
        for _ in range(3 * len(els) + 12):          # empty paragraphs between them count too
            self.b.key("ctrl+shift+Down")
            time.sleep(0.08)
            if whole():
                break
        else:
            return "error: the paragraphs could not be selected together; use select_text in each"
        self.b.key("shift+Left")                    # off the start of the next paragraph, which would be changed too
        time.sleep(0.1)
        if not whole():
            self.b.key("shift+Right")
            time.sleep(0.1)
        self._last_app = first.app
        return f"selected {len(els)} paragraphs, from {a11y.text_of(first.acc)[:40]!r} to the end of {a11y.text_of(last.acc)[:40]!r}"

    def _find_text(self, text: str, every: bool) -> str:
        """Through the search bar of the office program: also what is not on the screen now, and all places at once."""
        if "\n" in text:
            return "error: select_text takes words inside one paragraph. For several paragraphs use select with their ids"
        self.b.key("Escape")
        if not every:
            self.b.key("ctrl+Home")
        self.b.key("ctrl+f")
        time.sleep(0.5)
        field = next((e for e in self.b.snapshot() if e.role in ("text", "entry") and "focused" in e.states and e.box[3] <= 48), None)
        if field is None:
            return "error: the search bar did not open; use the menu Edit, Find and Replace"
        self.b.key("ctrl+a")
        if self._type(text) < len(text):
            return "stopped while typing: the user spoke, took the mouse or changed the window"
        time.sleep(0.15)
        if every:
            button = next((e for e in self.b.snapshot() if e.role == "push button" and abs(e.center[1] - field.center[1]) < 20 and re.search(r"\ball\b|alle|tout|todo|tutt|все|全部|すべて", e.name, re.I)), None)
            if button is None:
                self.b.key("Escape")
                return "error: no 'Find All' in the search bar; use the menu Edit, Find and Replace"
            self._click_el(button)
        else:
            self.b.key("Return")
        time.sleep(0.45)
        missing = any(e.role in ("icon", "image") and e.name == "dialog-error" for e in self.b.snapshot())
        self.b.key("Escape")
        time.sleep(0.15)
        if missing:
            return f"error: {text[:60]!r} is not in this document. Copy it exactly from DOCUMENT or ELEMENTS"
        return f"selected {text[:80]!r}" + (" in every place" if every else "")
