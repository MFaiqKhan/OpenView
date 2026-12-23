"""tandem/pagetext.py: the text of a whole page. The lines from hand-made pages, and the questions against a stand-in program.
Real pages in real browsers: tests/read_pages.py."""
import os
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if sys.platform == "win32":
    pytest.skip("only Linux has this bus", allow_module_level=True)
pytest.importorskip("gi")
from tandem import bulk, pagetext  # noqa: E402
from tandem.pagetext import HERE, UNNAMED, Knot, Writer  # noqa: E402
from tests.test_bulk import ROLE, SHOWS, Lib, Program, Thing, text  # noqa: E402

ROLE.update({"internal frame": 28, "embedded": 78, "document frame": 82, "status bar": 54, "section": 85, "link": 88, "heading": 83, "landmark": 110, "static": 116, "image": 27, "check box": 7, "list item": 32, "superscript": 121})


# ---------------- lines ----------------
def k(role, name="", *kids, box=None, words=None, tags=None, link="", bits=0, gone=False):
    d = Knot("", "", ())
    d.role, d.name, d.kids, d.box, d.text, d.tags, d.link, d.bits, d.left, d.gone = role, name, list(kids), box, words, tags or {}, link, bits, 0, gone
    return d


def read(*kids, box=(0, 0, 1000, 700)):
    w = Writer(type("P", (), {"top": k("document web", "Page", *kids, box=box)})())
    return w.text(), w.names


def para(*parts, role="paragraph", **how):
    """As Firefox tells it: the words with a sign for each thing between them."""
    return k(role, "", *[p for p in parts if not isinstance(p, str)], words="".join(p if isinstance(p, str) else HERE for p in parts), **how)


def a(words, url="https://x.example/1", box=None):
    return k("link", words, words=words, link=url, box=box)


def s(words, x, y, w=None, h=16):
    return k("static", words, box=(x, y, len(words) * 7 if w is None else w, h))


def test_a_sentence_with_a_link_in_firefox():
    got, links = read(para("See ", a("the guide", "https://x.example/guide"), " for more."))
    assert got == "See the guide for more."
    assert links == {"the guide": "https://x.example/guide"}


def test_the_same_sentence_in_chrome():
    got, links = read(k("paragraph", "", s("See ", 10, 10), k("link", "the guide", s("the guide", 38, 10), link="https://x.example/guide"), s(" for more.", 101, 10)))
    assert got == "See the guide for more."
    assert links == {"the guide": "https://x.example/guide"}


def test_chrome_leaves_out_boxes_so_the_place_of_the_words_tells_the_lines():
    got, _ = read(k("section", "", s("Price", 10, 10), s("$5", 10, 30), s("3 hrs ago", 10, 60), s("US & Canada", 90, 60)))
    assert got == "Price\n$5\n3 hrs ago US & Canada"
    got, _ = read(k("section", "", s("un", 10, 10), s("believable", 24, 10)))      # one word in two boxes, as with a mark in it
    assert got == "unbelievable"


def test_a_sentence_over_two_lines_stays_one():
    got, _ = read(k("section", "", s("The first part of it, ", 10, 10, 300, 36), s("and the rest", 40, 30)))
    assert got == "The first part of it, and the rest"


def test_headings():
    got, _ = read(k("heading", "Towers", words="Towers", tags={"level": "1"}), para("High ones."), k("heading", "Bells [edit]", words="Bells [edit]", tags={"level": "3"}), k("heading", "", s("Ropes", 1, 90)))
    assert got == "# Towers\nHigh ones.\n### Bells\n## Ropes"


def test_lists_and_menus():
    item = lambda *p: para(*p, role="list item")      # noqa: E731
    got, _ = read(k("list", "", item("• One"), item("Two and ", a("three")), item("3. Third")))
    assert got == "- One\n- Two and three\n3. Third"
    got, _ = read(k("list", "", *[k("list item", "", a(w)) for w in ("Home", "News", "Sport", "Culture")]))
    assert got == "Home · News · Sport · Culture"
    got, _ = read(k("list", "", k("list item", "", s("Fruit", 10, 10), k("list", "", k("list item", "", s("Pear", 30, 30)), k("list item", "", s("Plum", 30, 50))))))
    assert got == "- Fruit\n  - Pear\n  - Plum"


def test_tables():
    row = lambda *c: k("table row", "", *[para(x, role="table cell") if isinstance(x, str) else x for x in c])      # noqa: E731
    got, _ = read(k("table", "", row("Floor", "Use"), row("1", "Bells"), row("2", ""), row("", "")))
    assert got == "Floor | Use\n1 | Bells\n2"
    long = k("table cell", "", *[para(f"Paragraph {i} of a page that is laid out with a table.") for i in range(14)])
    got, _ = read(k("table", "", row(long)))
    assert got.split("\n")[13] == "Paragraph 13 of a page that is laid out with a table."
    got, _ = read(k("table", "", k("caption", "", words="All towers"), k("section", "", row("a", "b"))))
    assert got == "All towers\na | b"


def test_menus_and_side_parts_are_left_out_and_said_to_be():
    nav = k("landmark", "", *[para(a(f"Topic number {i}")) for i in range(9)], tags={"xml-roles": "navigation"})
    body = [para(f"Sentence number {i} of the article itself.") for i in range(12)]
    got, links = read(nav, *body)
    assert "Topic" not in got and got.endswith("side parts, 134 characters]"), got[-80:]
    assert links["Topic number 3"]                      # but its links can be opened by their words
    got, _ = read(nav)                                  # a page of menus only
    assert "Topic number 8" in got
    got, _ = read(k("landmark", "", para("Short"), tags={"xml-roles": "navigation"}), *body)
    assert "left out" not in got


def test_what_nobody_can_see():
    got, _ = read(k("section", "", k("section", "$19.99", box=(10, 10, 1, 1)), s("$1999", 20, 10)), k("section", "Skip to the main content of this page", box=(10, 10, 1, 1)), k("section", "Menu", box=(-9000, 10, 80, 20)))
    assert got == "$19.99 $1999" or got == "$19.99$1999", got
    got, _ = read(k("section", "", para("Inside a box without a size of its own"), box=(0, 0, 0, 0)), k("paragraph", "gone", gone=True))
    assert got == "Inside a box without a size of its own"


def test_a_page_that_is_scrolled_down_is_read_from_its_beginning():
    """What is above the part in view belongs to the page. Only what lies far from everything else is hidden text."""
    lines = [k("paragraph", "", s(f"Sentence {i}", 10, 30 * i - 4000)) for i in range(200)]
    for d in lines:
        d.box = d.kids[0].box
    far = k("section", "Hidden words", s("Hidden words", 10, -14_000), box=(10, -14_000, 300, 20))
    aside = k("section", "Also hidden", s("Also hidden", -9_990, 300), box=(-9_990, 300, 300, 20))
    got, _ = read(far, *lines, aside)
    assert got.split("\n") == [f"Sentence {i}" for i in range(200)]
    slides = [k("section", "", s(f"Slide {i}", 1000 * i - 2000, 40), box=(1000 * i - 2000, 40, 1000, 300)) for i in range(5)]          # the ones before the slide in view
    assert read(*slides)[0].split("\n") == [f"Slide {i}" for i in range(5)]


def test_the_pages_of_a_pdf():
    frame = k("internal frame", "", k("document web", "", k("push button", "Zoom in")))
    pages = [(i, k("landmark", f"Page {i}", k("heading", "", s(f"Chapter {i}\r\n", 60, -2000 + 900 * i)), k("paragraph", "", s(f"First of {i}\r\nlast of {i}\r\n", 60, -1970 + 900 * i, 200, 40)))) for i in (1, 2, 5)]
    pages[1] = (2, k("landmark", "Page 2", k("paragraph", "", k("image", "Unlabeled image", box=(1, 1, 400, 500)))))
    frame.pdf = (pages, 7)
    w = Writer(type("P", (), {"top": k("document web", "", k("section", "", frame), box=(0, 0, 1000, 700)), "gecko": False})())
    assert w.text().split("\n") == ["[page 1]", "## Chapter 1", "First of 1", "last of 1", "[page 2 has no text: a picture, or an empty page]", "[pages 3 to 4 are not in this text]",
                                    "[page 5]", "## Chapter 5", "First of 5", "last of 5", "[pages 6 to 7 are not in this text]"]
    assert (w.sheets, w.had) == (7, 3)


def test_a_pdf_page_in_firefox_is_put_together_from_its_pieces():
    bit = lambda words, x, y, n=None: k("section", "", words=words, box=(x, y, n or 7 * len(words), 16))      # noqa: E731
    layer = k("section", "", bit("Ten times", 60, 100, 60), bit("8.5–13", 125, 100, 40), bit("×", 165, 99, 8), bit(" ", 173, 99, 5), bit("faster,", 178, 100, 40), bit("than before.", 60, 121), bit("Right column", 400, 60),
              k("link", "https://x.example/paper", link="https://x.example/paper"), k("link", "12", link="resource://pdf.js/#cite"))
    top = k("document web", "Paper", box=(0, 0, 1000, 700))
    top.pdf = ([(1, k("landmark", "Page 1", k("section", ""), layer))], 1)
    w = Writer(type("P", (), {"top": top, "gecko": True})())
    assert w.text() == "[page 1]\nTen times 8.5–13× faster,\nthan before.\nRight column"
    assert w.names == {"https://x.example/paper": "https://x.example/paper"}


def test_a_part_that_loads_only_when_it_is_in_view_is_named():
    got, _ = read(para("Our report:"), k("internal frame", "", box=(10, 2200, 900, 600)), k("internal frame", "", box=(10, 100, 300, 250)))
    assert got.startswith("Our report:\n[here stands a part, perhaps a PDF") and got.count("[here") == 1


def test_fields_buttons_and_ticks():
    got, _ = read(k("section", "", k("check box", "Remember me", bits=1 << pagetext.CHECKED, box=(10, 10, 12, 12)), s("Remember me", 26, 10)))
    assert got == "(x) Remember me"
    got, _ = read(k("section", "", k("check box", "Newsletter", box=(10, 10, 12, 12))), k("entry", "City", words="Lahore"), k("entry", "Note", words=""), k("push button", "Send"))
    assert got == "( ) Newsletter\n[City: Lahore] · [Note: ...] · [Send]", got
    got, _ = read(k("password text", "Password", words="hunter2"))
    assert "hunter2" not in got and got == "[Password: ...]"


def test_footnotes_pictures_and_unnamed_ones():
    got, _ = read(para("Karachi", k("superscript", "", a("[12]")), " is large", k("superscript", "", a("[note 3]")), ". 5 m", k("superscript", "2", words="2"), "."))
    assert got == "Karachi is large. 5 m2."
    got, _ = read(k("section", "", k("image", "A tower at night", box=(10, 10, 200, 90)), k("image", "logo", box=(10, 10, 20, 20)), k("image", "", box=(10, 10, 20, 20))))
    assert got == "[picture: A tower at night]"


def test_code_keeps_its_steps():
    got, _ = read(k("section", "", words="def f(x):\n    if x:\n        return 1\n\n    return  2"))
    assert got == "def f(x):\n    if x:\n        return 1\n    return 2"


def test_a_card_that_is_one_link_keeps_its_lines():
    card = k("link", "Tower burns Firemen were there within minutes, nobody was hurt 3 hrs ago", k("heading", "Tower burns", words="Tower burns", tags={"level": "2"}), para("Firemen were there within minutes, nobody was hurt"), para("3 hrs ago"),
             link="https://x.example/fire")
    got, links = read(card)
    assert got == "## Tower burns\nFiremen were there within minutes, nobody was hurt\n3 hrs ago"
    assert "https://x.example/fire" in links.values()


def test_quotes_and_two_links_side_by_side():
    got, _ = read(k("block quote", "", para("One"), para("Two")), para(a("Next", box=(1, 1, 30, 10)), a("Last", box=(40, 1, 30, 10))))
    assert got == "> One\n> Two\nNext · Last"


# ---------------- questions ----------------
class Site(Program):
    """A browser. shy: Firefox, which tells addresses and what a part is only when it is asked for the second time; page: the page's own address."""
    shy, address, key = 0, "https://x.example/towers", "URI"

    def answer(self, serial, path, what, words):
        t = self.at.get(path)
        if what in ("GetURI", "GetAttributes"):
            self.shy -= 1
            told = self.shy < 0
            if what == "GetURI":
                return self.message(2, serial, "s", text(getattr(t, "url", "") if told else ""))
            rows = b""
            for key, v in (getattr(t, "tags", {}) if told else {}).items():
                rows += b"\0" * (-len(rows) % 8) + text(key)
                rows += b"\0" * (-len(rows) % 4) + text(v)
            return self.message(2, serial, "a{ss}", struct.pack("<II", len(rows), 0) + rows)
        if what == "GetAttributeValue":
            return self.message(2, serial, "s", text(self.address if words == [self.key] else ""))
        return super().answer(serial, path, what, words)

    @staticmethod
    def parse(head, body):
        path, what, words = Program.parse(head, body)
        if what == "GetAttributeValue":
            words = [body[4:4 + struct.unpack_from("<I", body)[0]].decode()]
        return path, what, words


class Doc(Lib):
    toolkit = "Chromium"

    def get_application(self):
        return type("App", (), {"get_toolkit_name": lambda _: self.toolkit})()


def thing(role, name="", *kids, url="", tags=None, **how):
    t = Thing(role, name, kids=kids, **how)
    t.url, t.tags = url, tags or {}
    return t


def article(n=40):
    return thing("document web", "  Towers \n of the land ", thing("heading", "Towers", thing("static", "Towers"), tags={"level": "1"}),
                 *[thing("paragraph", "", thing("static", f"Sentence {i} about a tower.", box=(10, 30 * i, 200, 16))) for i in range(n)],
                 thing("paragraph", "", thing("link", "The guide", thing("static", "The guide"), url="https://x.example/guide")), box=(0, 0, 900, 700))


@pytest.fixture
def site(tmp_path, monkeypatch):
    def make(top, toolkit="Chromium", **kw):
        prog = Site(tempfile.mkdtemp(dir=tmp_path), top, **{a: b for a, b in kw.items() if a not in ("shy", "key")})
        prog.shy, prog.key = kw.get("shy", 0), kw.get("key", "URI")
        monkeypatch.setitem(os.environ, "AT_SPI_BUS_ADDRESS", f"unix:path={prog.path},guid=1")
        bulk.drop()
        doc = Doc(prog, "/root")
        doc.toolkit = toolkit
        return prog, doc
    yield make
    bulk.drop()


@pytest.mark.parametrize("kw", [{}, {"mixed": True}, {"chop": 11}])
def test_a_page_is_read_as_a_whole(site, kw):
    prog, doc = site(article(), **kw)
    f = pagetext.read(doc)
    assert f.text.split("\n") == ["# Towers"] + [f"Sentence {i} about a tower." for i in range(40)] + ["The guide"]
    assert (f.whole, f.title, f.address, f.links) == (True, "Towers of the land", "https://x.example/towers", {"The guide": "https://x.example/guide"})


def test_a_long_page_is_cut_at_its_end_not_somewhere(site):
    prog, doc = site(article(900))
    f = pagetext.read(doc, room=3000)
    assert not f.whole and 2500 < len(f.text) <= 3000
    assert f.text.startswith("# Towers\nSentence 0 about") and "Sentence 90 " in f.text
    assert len(prog.asked) < 3500             # it did not ask about all 900 of them


def test_firefox_tells_where_links_go_only_when_asked_again(site):
    para = thing("paragraph", "", thing("link", "The guide", url="https://x.example/guide", text="The guide"), text=HERE)
    top = thing("document web", "Towers", thing("landmark", "", thing("paragraph", "", text="Home"), tags={"xml-roles": "navigation"}, text=HERE), para, text=HERE * 2, box=(0, 0, 900, 700))
    prog, doc = site(top, "Gecko", shy=2, key="DocURL")
    f = pagetext.read(doc)
    assert f.links == {"The guide": "https://x.example/guide"} and f.address == "https://x.example/towers"
    prog, doc = site(top, "Gecko", shy=6, key="DocURL")
    t = time.time()
    f = pagetext.read(doc)
    assert f.links == {"The guide": "https://x.example/guide"} and time.time() - t < 1.5


def test_chromes_words_about_a_picture_without_a_name_are_not_the_pages_words(site):
    prog, doc = site(thing("document web", "P", thing("paragraph", "", thing("static", "A"), thing("image", UNNAMED)), thing("paragraph", "", thing("static", f"B {UNNAMED}")), box=(0, 0, 900, 700)))
    assert pagetext.read(doc).text == "A\nB"


def test_stop_ends_the_reading_and_a_silent_part_does_not_hold_it_up(site):
    prog, doc = site(article())
    stop = threading.Event()
    stop.set()
    assert not pagetext.read(doc, stop=stop).whole
    prog, doc = site(article(), silent=["/root/3/0"])
    t = time.time()
    f = pagetext.read(doc)
    assert "Sentence 1 about" in f.text and "Sentence 2 about" not in f.text and "Sentence 39 " in f.text and time.time() - t < 2.5


def test_a_browser_that_hangs_up_or_that_cannot_be_reached(site, monkeypatch):
    prog, doc = site(article(), cut_after=30)
    with pytest.raises(pagetext.Broken):
        pagetext.read(doc)
    assert bulk._bus[0] is None               # the next reading begins with a new line
    prog, doc = site(article())
    doc.app = type("App", (), {})()
    with pytest.raises(pagetext.Broken):
        pagetext.read(doc)


# ---------------- PDFs ----------------
class Viewer(Site):
    """Firefox with a PDF: the words of a page are there only after it was brought into view. behind: its tab is not the one in front; bad: pages that never come."""
    kind, bad, scrolled, back = "application/pdf", (), None, None

    def answer(self, serial, path, what, words):
        t = self.at.get(path)
        if what == "ScrollTo":
            self.scrolled.append(path)
            if path not in self.bad and not t.kids:
                n = path.rsplit("/", 1)[1]
                for i, x in enumerate((thing("section"), thing("section", "", *[thing("section", text=f"Line {j} of {n}", box=(60, 100 + 20 * j, 200, 16)) for j in range(3)], text=HERE * 3))):
                    t.kids = (*t.kids, x)
                    self.put(x, f"{path}/{i}")
            return self.message(2, serial, "b", struct.pack("<I", 1))
        if what == "ScrollToPoint":
            self.back = path
            return self.message(2, serial, "b", struct.pack("<I", 1))
        if what == "GetAttributeValue":
            return self.message(2, serial, "s", text({"MimeType": self.kind, "DocURL": self.address}.get(words[0], "")))
        return super().answer(serial, path, what, words)


@pytest.fixture
def viewer(site, monkeypatch):
    def make(n, bad=(), kind="application/pdf", **kw):
        monkeypatch.setattr(sys.modules[__name__], "Site", type("V", (Viewer,), {"scrolled": [], "bad": tuple(f"/root/{i}" for i in bad), "kind": kind}))
        pages = [thing("landmark", f"Page {i}", tags={"class": "page", "xml-roles": "region"}, box=(100, 80 + 1000 * (i - 3), 800, 990)) for i in range(1, n + 1)]        # the third one is in view
        return site(thing("document web", "Report", *pages, box=(0, 80, 1000, 700), **kw), "Gecko", key="DocURL")
    return make


def test_a_pdf_in_firefox_is_brought_into_view_page_by_page_and_left_where_it_was(viewer):
    prog, doc = viewer(12)
    f = pagetext.read(doc)
    assert (f.pdf, f.sheets, f.had, f.whole, f.waits) == (True, 12, 12, True, False)
    assert f.text.split("\n")[:5] == ["[page 1]", "Line 0 of 0", "Line 1 of 0", "Line 2 of 0", "[page 2]"] and "Line 2 of 11" in f.text
    assert prog.scrolled == [f"/root/{i}" for i in range(12)] and prog.back == "/root/2"


def test_a_page_of_the_pdf_that_does_not_come_is_named(viewer):
    prog, doc = viewer(6, bad=(3,))
    f = pagetext.read(doc)
    assert (f.sheets, f.had, f.whole) == (6, 5, False)
    assert "[page 4 is not in this text]\n[page 5]\nLine 0 of 4" in f.text


def test_a_pdf_behind_another_tab_is_left_alone(viewer):
    prog, doc = viewer(6, states=1 << 30)              # VISIBLE, but not SHOWING
    t = time.time()
    f = pagetext.read(doc)
    assert not prog.scrolled and f.pdf and not f.had and time.time() - t < 0.5
    prog, doc = viewer(6)                            # the user, or the reading itself, goes to another tab meanwhile
    prog.at["/root"].states, prog.kind = 1 << 25 | 1 << 30, "application/pdf"
    old = prog.answer

    def answer(serial, path, what, words):
        if what == "ScrollTo" and path == "/root/2":
            prog.bad, prog.at["/root"].states = tuple(f"/root/{i}" for i in range(2, 6)), 1 << 30
        return old(serial, path, what, words)
    prog.answer = answer
    t = time.time()
    f = pagetext.read(doc)
    assert f.had == 2 and time.time() - t < 1.5 and len(prog.scrolled) == 3       # (waiting for the pages would take 8 s)


def test_a_long_pdf_ends_where_the_room_ends(viewer):
    prog, doc = viewer(60)
    f = pagetext.read(doc, room=400)
    assert f.full and not f.whole and 5 < f.had < 14 and f.sheets == 60 and len(prog.scrolled) < 20 and len(f.text) <= 400


def test_parts_of_an_ordinary_page_that_are_called_pages_are_not_scrolled(viewer):
    prog, doc = viewer(3, kind="text/html")
    f = pagetext.read(doc)
    assert not prog.scrolled and not f.pdf and not f.sheets


def test_a_viewer_without_pages_has_to_wait(viewer, site):
    prog, doc = viewer(0)
    f = pagetext.read(doc)
    assert f.pdf and f.waits and not f.had


def chrome(n, of, *more):
    pages = [thing("landmark", f"Page {i}", thing("paragraph", "", thing("static", f"Words of page {i}.\r\n"))) for i in range(1, n + 1)]
    frame = thing("document frame", f"PDF document containing {of} pages", thing("landmark", "", thing("status bar", "Loading", thing("static", "Loading"))), *pages)
    viewer = thing("internal frame", "", thing("document web", "", thing("push button", "Zoom in"), thing("embedded", "", *([frame] if of else []))))
    return thing("document web", "", *more, thing("section", "", viewer), box=(0, 0, 900, 700))


def test_a_pdf_in_chrome(site):
    f = pagetext.read(site(chrome(5, 5))[1])
    assert (f.pdf, f.sheets, f.had, f.whole, f.waits) == (True, 5, 5, True, False) and f.text.split("\n")[-2:] == ["[page 5]", "Words of page 5."] and "Zoom" not in f.text and "Loading" not in f.text
    f = pagetext.read(site(chrome(2, 5))[1])          # it reads out one page after the other
    assert (f.pdf, f.sheets, f.had, f.whole) == (True, 5, 2, False) and f.text.endswith("[pages 3 to 5 are not in this text]")
    f = pagetext.read(site(chrome(0, 0))[1])
    assert f.pdf and f.waits
    f = pagetext.read(site(chrome(5, 5, thing("paragraph", "", thing("static", "Our report of this year:"))))[1])
    assert not f.pdf and f.sheets == 5 and f.text.startswith("Our report of this year:\n[page 1]")


def test_a_pdf_in_chrome_for_which_there_was_no_time(site):
    prog, doc = site(chrome(60, 60))
    stop, real, n = threading.Event(), prog.answer, [0]

    def answer(*what):
        n[0] += 1
        if n[0] == 500:
            stop.set()
        return real(*what)
    prog.answer = answer
    f = pagetext.read(doc, stop=stop)
    assert not f.whole and not f.full and f.had < 60 and f.sheets == 60
    assert "a picture" not in f.text and f.text.endswith("to 60 are not in this text]")          # pages it has not got to are not taken for pictures


def test_a_pdf_in_chrome_that_is_longer_than_the_room(site):
    f = pagetext.read(site(chrome(80, 80))[1], room=600)
    assert f.full and not f.whole and 3 < f.had < 40 and f.sheets == 80
    assert "a picture" not in f.text                  # pages it has not got to are not taken for pictures
