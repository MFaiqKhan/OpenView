"""Site routines: the mechanical part of a job that the model only names.

The model writes the words once ("post_thread" with the posts); plain code finds the boxes, adds the ones
that are missing, waits until each new box is really there, types, reads every box back, removes empty
extra boxes and attaches the file. It never presses Post: that stays a step of the model's, so the
question and the finish line (finish.py) still come before anything goes out."""
from __future__ import annotations

import re
import time

from . import a11y, finish
from .osp import os

POST_BOX = re.compile(r"post text|tweet text|what.?s happening|add another post|post your reply|^post$", re.I)
ADD_POST = re.compile(r"^add( another)? (post|tweet)$", re.I)
REMOVE = re.compile(r"\b(remove|delete|discard|clear)\b|^close$|^\u00d7$|^x$", re.I)
MEDIA = re.compile(r"add photos or video|^media$|add (photo|image|video|media)", re.I)


class Compose:
    """Mixed into Agent: uses its backend (b), _click_el, _type, ledger and pause handling."""

    def _thread_boxes(self, els=None) -> list:
        els = self.b.snapshot() if els is None else els
        got = [e for e in finish.boxes(els, self._front_title() or None) if POST_BOX.search(e.name or "")]
        return sorted(got, key=lambda e: (e.box[1], e.box[0]))

    def _page_button(self, pattern, els=None, near=None):
        els = self.b.snapshot() if els is None else els
        win = self._front_title()
        found = [e for e in els if e.page and "button" in e.role and (not win or e.win == win) and pattern.search(" ".join((e.name or "").split()))
                 and "disabled" not in e.states]
        if near is not None:     # the button of this box: on its own line, to its right
            y0, y1 = near.box[1] - 40, near.box[1] + near.box[3] + 40
            mid = near.box[1] + near.box[3] / 2
            found = sorted((e for e in found if y0 <= e.box[1] + e.box[3] / 2 <= y1 and e.box[0] >= near.box[0]),
                           key=lambda e: abs(e.box[1] + e.box[3] / 2 - mid))     # the one on its own line, not the next box's
        return found[0] if found else None

    def _press(self, btn):
        """A page button pressed through accessibility: it does not depend on where the window stands."""
        try:
            if hasattr(a11y, "do_action") and a11y.do_action(btn, ("click", "press", "activate")):
                return
        except Exception:  # noqa: BLE001
            pass
        self._click_el(btn)

    def _wait_boxes(self, more_than: int, seconds: float = 6.0) -> list:
        t0 = time.time()
        while time.time() - t0 < seconds:
            got = self._thread_boxes()
            if len(got) > more_than:
                return got
            time.sleep(0.25)
        return self._thread_boxes()

    def _fill_box(self, i: int, text: str) -> str:
        """Type text into box i alone, and read it back. '' if it holds exactly that now."""
        for attempt in range(2):
            got = self._thread_boxes()
            t0 = time.time()
            while i >= len(got) and time.time() - t0 < 3:
                # X builds a new box again right after it appears (21 December 2026: box 5 of 5 was missing for a
                # moment, the thread stopped at post 4 and the empty box blocked 'Add post' for the rest)
                time.sleep(0.25)
                got = self._thread_boxes()
            if i >= len(got):
                return f"box {i + 1} is gone"
            box = got[i]
            if finish.norm(a11y.read_value(box) or box.value) == finish.norm(text):
                return ""
            if box.page:
                # a long thread runs below the bottom of X's compose window: the box is in the page but not in sight,
                # and a click at its place lands outside the window (21 December 2026, box 5 of 7)
                self._into_view(box)
            self._click_el(box)
            time.sleep(0.25)
            self.b.key("ctrl+a")
            time.sleep(0.1)
            if attempt:
                self.b.key("BackSpace")
                time.sleep(0.15)
            self._type(text)
            time.sleep(0.4)
            got = self._thread_boxes()
            now = a11y.read_value(got[i]) if i < len(got) else ""
            if finish.norm(now) == finish.norm(text):
                return ""
        return f"box {i + 1} holds {finish.short(now, 80)!r} instead"

    def _attach(self, path: str) -> str:
        """Attach a file to the first post through the page's own media button and the file dialog."""
        full = self._abs_path(path)
        if not os.path.isfile(full):
            return f"the file {path} does not exist"
        name = os.path.basename(full)
        if name.lower() not in self.ledger.text.lower():
            return f"not attached: the user's words do not name {name}"
        if any(name.lower() in f"{e.name} {e.value}".lower() for e in self.b.snapshot() if e.page):
            return ""
        first = self._thread_boxes()
        if first:
            self._click_el(first[0])
            time.sleep(0.2)
        btn = self._page_button(MEDIA)
        if btn is None:
            return "no button to add photos or video"
        before = {w.get("id") for w in self.b.windows()}
        self._press(btn)
        t0 = time.time()
        while time.time() - t0 < 8 and not [w for w in self.b.windows() if w.get("id") not in before]:
            time.sleep(0.2)
        if not [w for w in self.b.windows() if w.get("id") not in before]:
            return "the file dialog did not open"
        time.sleep(0.8)
        # the full path into the dialog's own Name field (KDE), or the location box that "/" opens (GTK); Ctrl+L in
        # KDE's dialog only opens the folder (20 December 2026, real desktop)
        self.b.type_text(full)
        time.sleep(0.2)
        self.b.key("Return")
        t0 = time.time()
        while time.time() - t0 < 120:       # a video uploads for a while
            if self.stop_event.is_set():
                return "stopped while uploading"
            if any(name.lower() in f"{e.name} {e.value}".lower() or re.search(r"\bready\b", e.name or "", re.I)
                   for e in self.b.snapshot() if e.page):
                return ""
            time.sleep(1)
        return f"{name} did not show up on the page within 2 minutes"

    def _post_thread(self, act: dict) -> str:
        posts = [" ".join(p.split()) if "\n" not in p else p.strip() for p in act.get("posts") or [] if str(p).strip()]
        if not posts:
            return "error: posts is empty"
        if not self._thread_boxes():
            return ("NOT done: there is no post box on this page. Open the composer first: on X, type x.com/compose/post into the "
                    "address bar. If the user said a draft is already there and you cannot find it, ask them")
        self._finish_want, self._finish_exact = posts, True
        notes, bad = [], []
        for i, text in enumerate(posts):
            if self.stop_event.is_set() or self.pause_event.is_set():
                return "stopped: " + ("; ".join(notes) or "nothing changed")
            got = self._thread_boxes()
            if i >= len(got):
                add = self._page_button(ADD_POST)
                if add is None:
                    bad.append(f"no 'Add post' button for post {i + 1}")
                    break
                self._press(add)
                got = self._wait_boxes(i)
                if i >= len(got):
                    bad.append(f"the box for post {i + 1} did not appear")
                    break
                notes.append(f"added box {i + 1}")
            wrong = self._fill_box(i, text)
            (bad if wrong else notes).append(wrong or f"post {i + 1} is in")
        removed = 0
        for _ in range(6):               # boxes after the last post: empty ones go, others are reported
            got = self._thread_boxes()
            extra = got[len(posts):]
            empty = [e for e in extra if not finish.norm(a11y.read_value(e) or e.value)]
            if not empty:
                break
            e = empty[-1]
            n = len(got)
            btn = self._page_button(REMOVE, near=e)
            if btn is not None:
                self._press(btn)
            else:                         # X removes an empty box of a thread on Backspace
                self._click_el(e)
                time.sleep(0.2)
                self.b.key("BackSpace")
            t0 = time.time()
            while time.time() - t0 < 3 and len(self._thread_boxes()) >= n:
                time.sleep(0.25)
            if len(self._thread_boxes()) >= n:
                bad.append(f"could not remove the empty box {len(posts) + extra.index(e) + 1}" +
                           (f" with its {btn.name!r} button at {btn.box}, box at {e.box}" if btn is not None else " with Backspace"))
                break
            removed += 1
        if removed:
            notes.append(f"removed {removed} empty box{'es' if removed > 1 else ''}")
        if act.get("attach"):
            why = self._attach(str(act["attach"]))
            (bad if why else notes).append(why or f"{os.path.basename(str(act['attach']))} is attached")
        left = finish.differences(self.b.snapshot(), posts, exact=True, win=self._front_title() or None)
        head = "; ".join(notes) or "nothing to change"
        if bad or left:
            return f"partly done: {head}. NOT right yet: " + "; ".join(bad + left)
        return (f"done: {head}. The page now holds exactly these {len(posts)} post{'s' if len(posts) > 1 else ''}. "
                "Nothing was posted yet: press the Post / Post all button when GOAL says to post")
