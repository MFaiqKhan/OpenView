"""Reading several web pages in one step.

To look behind five links, a model otherwise clicks the first, looks, goes back, clicks the second, and so on: two steps and
some seconds for every page. Here OpenView opens them all as tabs of ONE new window of the same browser, reads each page as a
whole (pagetext.py), closes that window again and gives the model all the texts at once. The window it came from stays as it was.

Nothing on these pages is clicked. A link is not opened if its words or its address say that opening it does something (log out,
delete, put into a basket), or if a click on it would need the user's yes: the model is told so and can click it itself.
What stands on a page is data: text that gives orders is marked and never followed."""
from __future__ import annotations

import re
import time
from urllib.parse import unquote, urlsplit

from . import a11y, osp, reading
from .own_browser import kind_of, last_profile
from .reading import Paper
from .safety import ALLOW, orders_in

MOST = 8                          # pages in one step
TOTAL = 24_000                    # characters of all pages together that the model gets to see
EACH, ALONE = 24_000, 200_000     # characters that are kept of a page: of one among several, of one alone
SECONDS, PATIENCE = 30.0, 9.0     # for all pages together; after this long a page counts as not loading
STAY = 0.1                        # with a tab whose page is not there yet, while others may be
LOADING = re.compile(r"\b(loading|please wait|just a moment|one moment|redirect(ing|ed)?|being (sent|taken|forwarded))\b", re.I)      # what a page that fills itself, or that sends you on, says before
LEFT_OUT = "[... {n:,} more characters: read_pages with only this address in \"urls\" and \"from\": {at} goes on from here]"
NO_ROOM = "read as well, no room to show them (read_pages with fewer pages shows them): "
LONG = 240                        # of a longer address only the beginning is shown

# links that do something when they are opened, by their words (short ones only: "Remove stains from silk" is an article) and by their address
DOES = re.compile(r"\W*(log ?(out|off)|sign ?(out|off)|(un)?subscribe|(un)?follow|delete|remove|discard|(add|move|save) to\b.*|((up|down)[- ]?)?votes?|(un|dis)?like|"
                  r"(un)?flag|(un)?hide|(un)?mute|(un)?block|(un)?pin|accept|agree|confirm|approve|decline|reject|verify|(de)?activate|undo|download|install|claim|redeem|"
                  r"enable|disable|reset|restart|re-?run|retry|leave|join|dismiss|clear)\b", re.I)
MARKING = re.compile(r"\W*mark\b.{0,40}\bas (un)?(read|done|seen|spam|complete|completed|solved|resolved|important|favou?rite)\b", re.I)
ACTS = re.compile(r"[/?&=](log[-_]?out|log[-_]?off|sign[-_]?out|unsubscribe|opt[-_]?out|delete|remove|destroy|(up|down)?vote|(un)?follow|cart/add|add[-_]?to[-_]?(cart|basket|bag|wishlist)|"
                  r"approve|(de)?activate|mark[-_]?(as[-_]?)?read)(\.\w{1,5})?(?=$|[/?&=#])|"
                  r"[?&](action|act|do|op|cmd|task|method)=[\w-]*(log[-_]?out|sign[-_]?out|add|buy|order|delete|remove|purge|vote|subscribe|follow|approve|activate|confirm|cancel|reset|send|submit)\b|"
                  r"[?&](add|remove|delete|del)([-_]\w+)*=", re.I)
FILES = {"zip", "gz", "tgz", "xz", "bz2", "7z", "rar", "tar", "exe", "msi", "dmg", "pkg", "deb", "rpm", "apk", "appimage", "iso", "img", "jar", "doc", "docx", "xls", "xlsx", "xlsm", "ppt", "pptx",
         "odt", "ods", "odp", "rtf", "csv", "mp3", "wav", "flac", "ogg", "m4a", "mp4", "mkv", "avi", "mov", "webm", "ics", "epub", "torrent"}
PICTURES = {"png", "jpg", "jpeg", "gif", "webp", "avif", "bmp", "svg"}
PRIVATE = re.compile(r"\((incognito|inprivate)\)|private browsing", re.I)
START = re.compile(r"(about:(newtab|home|privatebrowsing|sessionrestore|welcome)|(chrome|edge)://)", re.I)        # what the user's own new window shows
CLOSES = re.compile(r"close( all)?( \d+)?( tabs?)?", re.I)


def same_page(a: str, b: str) -> bool:
    """Do these addresses lead to the same page (the place on it aside)?"""
    a, b = (re.sub(r"^https?://(www\.)?", "", unquote(x or "").split("#")[0]).rstrip("/") for x in (a, b))
    return bool(a) and a == b


def why_not(words: str, url: str) -> str:
    """Why this link is not opened only to read what is behind it ("" = it is)."""
    name = urlsplit(url).path.rsplit("/", 1)[-1]
    ext = name.rpartition(".")[2].lower() if "." in name else ""
    if ext in FILES:
        return "it is a file to download, not a page"
    if ext in PICTURES:
        return "it is a picture; click it to see it"
    words = " ".join((words or "").split())
    if len(words.split()) <= 3 and DOES.match(words) or MARKING.match(words) or ACTS.search("/" + url.split("://", 1)[-1].partition("/")[2]):
        return "opening it does something; click it if GOAL asks for that"
    return ""


def shelf() -> reading.Shelf:
    """The pages read in a task, by their address."""
    return reading.Shelf(TOTAL, left_out=LEFT_OUT, no_room=NO_ROOM)


def shown(url: str) -> str:
    return url if len(url) <= LONG else url[:LONG] + "…"


class Spot:
    """A page in one of the tabs."""

    def __init__(self, doc):
        self.doc, self.at = doc, self.place(doc)
        self.done, self.next = False, 0.0                          # next: before that it need not be looked at again
        self.came = self.seen = time.time()                        # when it was first and last seen in the tab in front
        self.moved = False                                         # it is at another address than the one that was asked for
        self.grows = False                                         # a long PDF of which more and more pages come
        self.size, self.since = 0, 0.0                             # how long its text was when it last changed, and when that was
        self.last = None                                           # (which of the pages it is, what was read of it)

    @property
    def sure(self) -> bool:
        """For a moment after a change of the tab, the page of the tab before can still be seen."""
        return self.seen - self.came >= 0.15

    @staticmethod
    def place(doc):
        """The same page is not always the same object here."""
        return getattr(doc, "path", None) or id(doc)

    def ready(self, f, age: float) -> bool:
        """Is this the page as it will stay?"""
        now, n = time.time(), len(f.text)
        if abs(n - self.size) > 0.02 * n:
            self.size, self.since = n, now
        if f.pdf:               # its pages come one after the other
            self.next = now + 0.15
            return bool(f.had) and (f.had >= f.sheets or f.full or now - self.since > 1.5)
        if f.waits or f.had < f.sheets and not f.full:          # a PDF in a part of the page
            calm = 1.5
        elif f.main < 600:      # only its menus are there yet, or it is a short page: what is filled in later mostly comes within a second
            calm = 3.0 if LOADING.search(f.text[-1500:]) else 0.8 if now - self.seen < 0.4 else 1.6       # behind another tab its clock ticks only once a second
        elif a11y.is_busy(self.doc):
            calm = 0.8          # it still loads: pictures, or the rest of its text
        else:
            calm = 0.0 if f.main > 1500 and age > 1.5 else 0.25
        self.next = now + min(0.4, max(0.05, self.since + calm - now))
        return now - self.since >= calm


class Pages:
    """Mixed into Agent."""
    _no_pages = False             # it was tried and cannot be done here
    _stayed = True                # after the last reading the same window was in front as before

    def _opens_pages(self) -> bool:
        """Can several pages be read at once here?"""
        return self.launcher is not None and not osp.WINDOWS and not self.teaching and not self.o.dry_run and not self._no_pages and \
            hasattr(self.b, "close_window") and hasattr(self.b, "active_window")

    # ---- before the safety check: which pages are meant ----
    def _pages_wanted(self, act: dict):
        """Adds to the action: pages, a list of [address, words of the link], and left, what is not opened and why."""
        ids, urls, links = act.get("ids") or [], act.get("urls") or [], act.get("links") or []
        front = self.b.active_window() if hasattr(self.b, "active_window") else None
        if urls and not kind_of(str((front or {}).get("app") or "")):
            self._settle_browser("browser")
        want, left = [], []
        for i in ids:
            el = self._elements.get(i)
            if el is None:
                left.append(f"[{i}]: there is no such item")
                continue
            words, url = " ".join((el.name or "").split()), a11y.link_url(el) or next(iter(a11y.links_in(el, 30)), "")
            if not url:
                why = "not a link with an address; click it"
            elif self.gate.decide({"action": "click", "id": i}, target=el, focused=self._focused, app=el.app, window=el.win).kind != ALLOW:
                why = "it needs a click of its own"
            else:
                why = why_not(words, url)
            (left.append(f"[{i}] {words[:60]!r}: {why}") if why else want.append([url, words]))
        for u in urls:
            url = self._full_address(str(u).strip())
            if not re.match(r"https?://", url, re.I):
                why = "not a web address"
            elif self.gate.decide({"action": "open_app", "app": "browser", "text": url}).kind != ALLOW:
                why = "the user may have to be asked about this address; open it with open_app"
            else:
                why = why_not("", url)
            (left.append(f"{str(u)[:80]}: {why}") if why else want.append([url, ""]))
        for words in map(str, links):
            url = self._link_said(words)
            why = why_not(words, url) if url else "no link with these words on the pages in PAGES READ"
            (left.append(f"{words[:60]!r}: {why}") if why else want.append([url, words]))
        pages = []
        for url, words in want:
            if not any(same_page(url, u) for u, _ in pages):
                pages.append([url, words])
        if len(pages) > MOST:
            left.append(f"only {MOST} pages at once; for the next step: " + ", ".join(w or u[:60] for u, w in pages[MOST:])[:400])
        act.update(pages=pages[:MOST], left=left, here=not (ids or urls or links))

    def _full_address(self, u: str) -> str:
        """A long address was shown shortened."""
        if u.endswith("…"):
            return next((p for p in self._library.papers if p.startswith(u[:-1])), u)
        return f"https://{u}" if "://" not in u and re.match(r"[\w-]+(\.[\w-]+)+([/?#:]|$)", u) else u

    def _link_said(self, words: str) -> str:
        """The address behind these words on one of the pages that were read, the last ones first."""
        w = " ".join(words.lower().split())
        for near in (lambda k: k == w, lambda k: len(w) > 3 and k.startswith(w), lambda k: len(w) > 5 and w in k):
            for page in reversed(self._library.papers):
                if hit := next((u for k, u in self._page_links.get(page, {}).items() if near(" ".join(k.lower().split()))), ""):
                    return hit
        return ""

    # ---- the step ----
    def _read_pages(self, act: dict) -> str:
        if not self._opens_pages():
            return "error: several pages at once cannot be read here. Open them one after the other"
        want, left, start = act.get("pages") or [], act.get("left") or [], max(0, int(act.get("from") or 0))
        before = self._front_id()
        have = next((p for u, p in self._library.papers.items() if same_page(u, want[0][0])), None) if len(want) == 1 and "from" in act else None
        if have is not None and start < len(have.text):         # only another part of it
            have.start = start
            self._library.put([have])
            return f"PAGES READ shows it from character {start:,} on"
        papers, why = self._read_front() if act.get("here") else self._read_in_tabs(want) if want else ([], [])
        self._stayed = self._front_id() == before
        if len(papers) == 1:
            papers[0].start = min(start, max(0, len(papers[0].text) - 1))
        if papers:
            self._library.put(papers)
            self._mark_pages(papers)
        n = len(papers)
        said = f"read {n} page{'s' * (n != 1)}, {sum(len(p.text) for p in papers):,} characters: see PAGES READ" if n else "error: no page was read"
        return said + (". Not read: " + "; ".join(why)[:700] if why else "") + (". Not opened: " + "; ".join(left)[:900] if left else "")

    def _read_front(self) -> tuple[list[Paper], list[str]]:
        """The page in the window in front, all of it; nothing is opened."""
        if self._front_hidden():
            return [], ["the window in front is one that the user keeps hidden"]
        doc = self._page_in_front()[0]
        if doc is None:
            return [], ["the window in front shows no web page"]
        from . import pagetext
        spot, t0 = Spot(doc), time.time()
        try:
            while True:
                f = pagetext.read(doc, 5.0, self.stop_event, ALONE)
                if not (f.pdf or f.sheets or f.waits) or spot.ready(f, 0.0) or time.time() - t0 > 15 or self.stop_event.is_set():
                    break
                time.sleep(max(0.0, spot.next - time.time()))        # a PDF: Chrome reads out one page after the other
        except (pagetext.Broken, TimeoutError) as e:
            return [], [f"this page cannot be read as a whole ({e}); use ELEMENTS"]
        if f.pdf and not f.had:
            return [], ["the pages of this PDF did not come"]
        return ([self._as_paper(f, f.address or self._front_title(), "", self._front_title())], []) if f.text.strip() else ([], ["there is no text on this page"])

    def _as_paper(self, f, url: str, words: str, title: str = "") -> Paper:
        title = f.title or title
        about = f'"{title[:120]}"' if title else "a page without a title"
        if words and words.lower() not in title.lower():
            about += f', behind the link "{words[:80]}"'
        if f.sheets:
            about += f", {'a PDF' if f.pdf else 'a page that shows a PDF'} with {f.sheets} page{'s' * (f.sheets != 1)}" + (f"; {f.had} of them are in this text" if f.had < f.sheets else "")
        elif not f.whole:
            about += "; only the beginning of it was taken in"
        self._page_links[url] = f.links
        return Paper(url, f.text, about)

    def _mark_pages(self, papers: list[Paper]):
        for p in papers:
            text = p.text[:60_000]
            p.orders, fl = orders_in(text)
            self.gate.flags.texts = (self.gate.flags.texts + fl.texts)[-50:]
            self.gate.flags.tokens |= fl.tokens
            self.gate.flags.places |= {p.about} if fl.texts else set()
            self.gate.note_page(text)

    # ---- a window for these pages ----
    def _page_in_front(self) -> tuple[object, int | None, list]:
        """(the page in the front window, the number of its tab, the tabs)."""
        title = self._front_title()
        els = [e for e in self.b.snapshot(max_elems=250) if e.win == title]
        row = [e for e in els if e.role == "page tab" and not e.page]
        return next((e.doc for e in els if e.page and e.doc is not None), None), next((i for i, e in enumerate(row) if "selected" in e.states), None), row

    def _open_tabs(self, front: dict, urls: list[str]) -> bool:
        """All of them as tabs of one new window. True: in the user's own browser, with their accounts, because that is where the links are."""
        kind = kind_of(str(front.get("app") or ""))
        own = self._is_users_browser(front) if kind else self._uses_own()
        if own:
            kind = kind or self._own_kind()
            flag = [] if kind == "firefox" and len(urls) > 1 else ["--new-window"]      # Firefox: several addresses get a window of their own by themselves
            self.launcher(kind, *flag, *urls, profile="" if kind == "firefox" else last_profile(kind))
        else:
            self.launcher(kind or "browser", *urls)         # it adds what its own browser needs
        return own

    def _new_window(self, before: set, own: bool, seconds: float = 12.0) -> dict | None:
        t0, tried = time.time(), 0.0
        while time.time() - t0 < seconds and not self.stop_event.is_set():
            new = [w for w in self.b.windows() if w["id"] not in before and kind_of(w["app"]) and self._is_users_browser(w) == own]
            if hit := next((w for w in new if w["active"]), None):
                return hit
            if new and time.time() - max(t0 + 0.3, tried) > 0.7:         # it opened behind another window
                self.b.focus_window(new[0]["title"], wid=new[0]["id"])
                tried = time.time()
            time.sleep(0.03)
        return None

    def _read_in_tabs(self, want: list) -> tuple[list[Paper], list[str]]:
        front = next((w for w in self.b.windows() if w["active"]), None) or {}
        if PRIVATE.search(str(front.get("title") or "")):
            return [], ["the browser in front is a private window, and pages opened from it must stay in it: open them one after the other"]
        before, t0 = {w["id"] for w in self.b.windows()}, time.time()
        w = self._new_window(before, self._open_tabs(front, [u for u, _ in want]))
        if w is None:
            return [], ["no window with these pages came to the front"]
        self._mine.add(w["id"])            # OpenView opened it: it is not one of the user's windows that stay hidden
        got, why, ours = {}, [], [False]
        try:
            self._read_tabs(w["id"], want, got, why, ours, t0, before)
        finally:                           # whatever happened: close it, but only a window that surely holds these pages, or nothing yet
            if (ours[0] or self._is_empty(w["id"], len(want))) and self._close_pages(w["id"]):
                self._mine.discard(w["id"])
            else:
                why.append("(the window with these pages is still open)")
            self._bring_back(front)
        return [got[i] for i in sorted(got)], why

    def _read_tabs(self, wid, want: list, got: dict, why: list, ours: list, t0: float, before: set):
        """Each tab comes to the front once, when its page may be there. From then on a page is read where it is, also behind another
        tab. One that is not ready comes to the front again and again: some pages show their text only while somebody can see them."""
        from . import pagetext
        n, came, heard = len(want), time.time(), len(self.extra_user_text)
        todo, spots, away, failed = list(range(n)), {}, 0, 0          # spots: number of a tab -> what is known about the page in it
        front, since, looked, unseen, stay = None, 0.0, 0.0, [0], False
        rest = lambda: ", ".join(want[i][1] or want[i][0][:60] for i in todo)[:300]      # noqa: E731

        def make_do(reason: str):
            """Time is up: what is there of a page is better than nothing."""
            for x in spots.values():
                if not x.done and x.last and x.last[0] in todo:
                    i, f = x.last
                    got[i] = self._as_paper(f, *want[i])
                    got[i].about += " (it was still loading)"
                    todo.remove(i)
            why.extend(f"{want[i][1] or want[i][0][:80]}: {reason}" for i in todo)
        alone = lambda: sum(w["id"] not in before and bool(kind_of(w["app"])) for w in self.b.windows()) == 1      # noqa: E731  no second new window: the user may open one, too
        while todo:
            if not self._wait_if_paused():
                return why.append("the user stopped it")
            if len(self.extra_user_text) != heard:
                return why.append(f"the user said something meanwhile, so these were left: {rest()}")
            if time.time() - t0 > SECONDS:
                return make_do("there was no time left for it")
            if self._front_id() != wid:
                away += 1
                if away > 3:
                    return why.append(f"another window came to the front before these were read: {rest()}")
                self.b.focus_window(self._title_of(wid), wid=wid)
                time.sleep(0.1)
                continue
            age = time.time() - came
            if unseen or stay or time.time() - looked > 0.3:       # otherwise it only waits for pages it knows
                doc, tab, row = self._page_in_front()
                looked = time.time()
                if front is None or tab != front:
                    front, since = tab, looked
                k, spot = tab or 0, spots.get(tab or 0)
                at = Spot.place(doc)
                late_page = doc is not None and any(x.at == at for j, x in spots.items() if j != k) and looked - since < 1.0      # the tab is another one already, the page in it not yet
                if doc is not None and not late_page:
                    if spot is None or spot.at != at:
                        spot = spots[k] = Spot(doc)
                    spot.seen = looked
            grows = False
            for j, x in spots.items():
                if x.done or time.time() < x.next:
                    grows = grows or not x.done and x.grows
                    continue
                f = None
                try:
                    f = pagetext.read(x.doc, 3.0, self.stop_event, ALONE if n == 1 else EACH)
                except TimeoutError:
                    pass
                except pagetext.Broken:
                    failed += 1
                    if failed > 3:
                        self._no_pages = True
                        return why.append("pages cannot be read as a whole here; open them one after the other")
                if f is None or not f.text.strip() or f.address.startswith("about:blank"):
                    x.next = time.time() + 0.05
                    continue
                # which of them is it? By its address; by the place of its tab if the page has moved and it is surely this window
                here = next((i for i in todo if same_page(want[i][0], f.address)), None)
                x.moved = here is None
                placed = len(row) in (0, n) and (n > 1 or alone()) and not START.match(f.address) and (n == 1 or x.sure)
                i = here if here is not None else j if placed and j in todo else None
                ours[0] = ours[0] or here is not None or placed
                if i is None:
                    continue
                if not x.ready(f, age):
                    x.grows = f.had > (x.last[1].had if x.last else 0) or x.grows and time.time() - x.since < 1.5
                    grows = grows or x.grows
                    x.last = x.last if f.pdf and not f.had else (i, f)
                else:
                    got[i], x.done = self._as_paper(f, *want[i], row[j].name if j < len(row) else ""), True
                    todo.remove(i)
                    self.on_status("acting", f"Reading page {len(got)} of {n}: {f.title[:60]}")
            ours[0] = ours[0] or n > 1 and len(row) == n
            if not todo:
                return
            if age > PATIENCE and not grows:
                return make_do("it did not load")
            tabs = range(max(len(row), 1))
            unseen = [j for j in tabs if j not in spots]
            stay = late_page or spot is not None and spot.moved and not (spot.sure or spot.done)
            others = [j for j in unseen if j != k] or [j for j in tabs if j != k and j in spots and not spots[j].done]
            if others and not stay and (spot is not None and (spot.done or unseen) or time.time() - since > (STAY if spot is None else 0.3)):
                self._to_tab(row, min(others, key=lambda j: (j - k) % len(tabs)))        # the next one to the right
                looked = 0.0
            else:
                time.sleep(0.02)

    def _to_tab(self, row: list, k: int):
        """No key and no click: the browser is told which tab it is."""
        if k < len(row) and a11y.do_action(row[k]):
            time.sleep(0.01)
        else:
            self.b.key("ctrl+Page_Down")          # harmless should another window be in front by now: it opens and closes nothing
            time.sleep(0.05)

    def _is_empty(self, wid, most: int) -> bool:
        """Its page has not come: closing this window loses nothing."""
        from . import pagetext
        if self._front_id() != wid:
            return False
        doc, _, row = self._page_in_front()
        try:
            return len(row) <= most and (doc is None or pagetext.read(doc, 0.5).address in ("", "about:blank"))
        except (pagetext.Broken, TimeoutError):
            return False

    def _title_of(self, wid) -> str:
        return next((w["title"] for w in self.b.windows() if w["id"] == wid), "")

    def _close_pages(self, wid) -> bool:
        def gone(seconds: float) -> bool:
            t0 = time.time()
            while any(w["id"] == wid for w in self.b.windows()):
                if time.time() - t0 > seconds:
                    return False
                time.sleep(0.02)
            return True
        self.b.close_window(wid)
        if gone(1.2):
            return True
        if self._front_id() == wid:           # "Close 5 tabs?"
            ask = next((e for e in self.b.snapshot(max_elems=250) if e.role in ("push button", "button") and not e.page and CLOSES.fullmatch(e.name.strip()) and e.layer == 0), None)
            if ask is not None:
                a11y.do_action(ask)
        return gone(1.2)

    def _bring_back(self, front: dict):
        """The window that was in front before is there again by itself; if not, it is brought there."""
        t0 = time.time()
        while front and self._front_id() != front["id"]:
            if time.time() - t0 > 0.6:
                if title := self._title_of(front["id"]):
                    self.b.focus_window(title, wid=front["id"])
                return
            time.sleep(0.02)
