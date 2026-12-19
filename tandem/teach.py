"""Showing instead of doing: drawings that point things out, and a tutor that waits for the user after every step."""
from __future__ import annotations

import re
import threading
import time

from . import a11y
from .draw import COLORS, MAX_MARKS, SHAPES
from .safety import CONFIRM, Decision

# the user wants to do it themselves
TEACH = re.compile(r"\b(show|teach|guide|walk|coach)\s+me\s+(how|through|step|to)\b|\bteach\s+me\b|\bstep by step\b.{0,30}\b(show|guide|myself)\b"
                   r"|\bhelp me (learn|do it myself)\b|\bshow me what to (click|press|do)\b", re.I)
# the request is about what is on the screen now
HERE = re.compile(r"\b(this|the current|the open|my current)\s+(\w+\s+)?(page|window|screen|app|program|application|document|file|form|menu|dialog|site|website|email|message|thing|button)\b"
                  r"|\bon (my|the|this) screen\b|\b(right )?here\b|\b(highlight|point (to|at|out)|circle|underline|annotate)\b|\bwhere('s| is| are| do| can)\b|\bwhat am i (looking at|seeing)\b", re.I)
NEXT = re.compile(r"^\s*(tandem[\s,]*)?((ok|okay|yes|alright|all right|i)[\s,]+)*(next( step| one)?|done|did( it| that)?|got it|ready|finished|go on|continue|what('s| is)? (now|next))\b[\s.!?]*$", re.I)
CLEAR = re.compile(r"^\s*(please\s+)?((clear|remove|hide|delete|erase|take away|clean)\s+(up\s+)?((all|the|those|your|these)\s+)*(marks?|drawings?|notes?|circles?|arrows?|lines?|screen|highlights?)"
                   r"|thanks?( you)?( tandem)?)\b[\s.!]*$", re.I)
LEARN_LINE = ("MODE: the user wants to learn this and does every step on their own. You never act: each action you choose is drawn on the screen "
              "for them. Choose the next thing a person would do with mouse and keyboard (click, double_click, right_click, choose, type, key, scroll, "
              "open_app, focus_window), never a file action like move_files or write_file, and put in \"note\" what to do and why, in at most 12 words. "
              "HISTORY tells what they have done so far. When they have reached GOAL, reply done.")
KEY_NAMES = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "super": "Meta", "return": "Return", "escape": "Esc"}


def short(text: str, words: int = 14) -> str:
    w = " ".join(str(text or "").split()).split(" ")
    return " ".join(w[:words]) + ("…" if len(w) > words else "")


SECRET = re.compile(r"\b(pass ?(word|code|phrase)s?|pin( code| number)?|(one[- ]time|security|verification|sms|2fa) codes?|cvv|cvc|card numbers?|seed phrase|recovery (key|phrase|code))\b", re.I)
LINK = re.compile(r"\b(https?://|www\.)\S+", re.I)


def safe_note(text, words: int = 18) -> str:
    """What OpenView writes on the screen looks trustworthy, and the page may have suggested it: no addresses,
    and a warning where somebody is asked for a secret."""
    note = " ".join(LINK.sub("", str(text or "")).split())
    return short(note, words) + (" (only if you trust this site)" if SECRET.search(note) else "")


def in_words(act: dict, target=None) -> str:
    """The step as one would say it to somebody sitting at the computer."""
    a, name = act.get("action"), (target.name if target is not None else "") or ""
    on = f"“{short(name, 6)}”" if name else "here"
    if a in ("click", "double_click", "right_click"):
        return {"click": "Click ", "double_click": "Double-click ", "right_click": "Right-click "}[a] + on
    if a == "type":
        return f"Type: {short(act.get('text', ''), 10)}" + (", then press Return" if act.get("enter") else "")
    if a == "key":
        return "Press " + " + ".join(KEY_NAMES.get(k.lower(), k.upper() if len(k) == 1 else k.capitalize()) for k in (act.get("keys") or "").split("+"))
    if a == "scroll":
        return f"Scroll {act.get('direction', 'down')}"
    if a == "open_app":
        return f"Open {act.get('app', '')}" + (f" and go to {short(act['text'], 6)}" if act.get("text") else "")
    if a == "focus_window":
        return f"Go to the window {short(act.get('window', ''), 6)}"
    if a == "choose":
        return f"Choose “{short(act.get('option', ''), 6)}” here"
    return str(a or "").replace("_", " ")


class Teach:
    """The part of the agent that draws."""

    def _settle_look(self):
        """The window in front was open before OpenView and is hidden from the model. When the request is about it, ask."""
        a = self.b.active_window() if hasattr(self.b, "active_window") else None
        w = next((w for w in self.b.windows() if a and w.get("id") == a["id"]), None)
        if w is None or not self._is_hidden(w) or not (self.teaching or HERE.search(self.ledger.text)):
            return
        app, title = (w["app"] or "").lower(), w["title"] or ""
        if any(x.lower() in app for x in self.o.blackout_apps) or self._hidden_name(title):
            return   # the user named this one: never
        self.on_status("waiting", "")
        yes = bool(self.on_confirm(Decision(CONFIRM, "the model can then read this window, as long as OpenView runs. Your other windows stay hidden", "look"),
                                   {"action": "focus_window", "window": short(title, 8)}))
        if yes:
            self._mine.add(w["id"])
            getattr(self.launcher, "own_windows", set()).add(w["id"])
        self._rec.event("look", allowed=yes)

    def _look(self) -> dict:
        """What can change when the user does something: the window, its dialogs, and what is in it."""
        a = self.b.active_window() if hasattr(self.b, "active_window") else None
        els = self.b.snapshot(max_elems=400)
        return {"win": (a["id"], a["title"]) if a else None, "els": els,
                "open": sum(not e.layer for e in els), "names": {(e.role, e.name) for e in els},
                "marks": {(e.role, e.name, *sorted(e.states & {"checked", "selected", "expanded"})) for e in els}}

    @staticmethod
    def _same(el, els):
        """The element after the user scrolled, typed or moved the window: the nearest one with this role and name."""
        same = [e for e in els if e.role == el.role and (e.name == el.name or not el.name)]
        return min(same, key=lambda e: abs(e.box[0] - el.box[0]) + abs(e.box[1] - el.box[1]), default=None)

    def _marks_of(self, act: dict) -> tuple[list[dict], list]:
        """The model's marks as drawings, and the elements they belong to. Unknown numbers are left out."""
        out, els = [], []
        W, H = self.b.screen_size()
        for m in (act.get("marks") or [])[:MAX_MARKS]:
            if not isinstance(m, dict):
                continue
            el, to = self._elements.get(m.get("id")), self._elements.get(m.get("to"))
            if el is not None and "offscreen" in el.states:
                self._into_view(el)
            d = {"shape": m.get("shape") if m.get("shape") in SHAPES else "circle", "note": safe_note(m.get("note")),
                 "color": m.get("color") if m.get("color") in COLORS else "orange"}
            if el is not None:
                d["box"] = list(el.box)
            elif isinstance(m.get("x"), int) and isinstance(m.get("y"), int) and (d["shape"] == "text" or not self._blind_guess(m, "x", "y")):
                x, y = m["x"] * W / 1000, m["y"] * H / 1000
                d.update({"at": [x, y]} if d["shape"] == "text" else {"box": [x - 30, y - 18, 60, 36]})
            elif d["shape"] != "text":
                if m.get("id") is not None:
                    continue
                d["shape"] = "text"
            if to is not None:
                d["to"] = list(to.box)
            elif d["shape"] == "arrow":
                d["shape"] = "circle"   # an arrow with one end: its note gets one anyway
            if isinstance(m.get("number"), int):
                d["number"] = m["number"]
            if d.get("box") or d["note"]:
                out.append(d)
                els.append((el, to))
        return out, els

    def _show(self, act: dict) -> str:
        marks, els = self._marks_of(act)
        if not marks:
            return "error: nothing to draw. Every mark needs an id from ELEMENTS, or a note"
        self._shown = (marks, els, self._front_id())
        self.on_marks(marks, False)
        return f"drawn on the screen for the user: {len(marks)} mark{'s' if len(marks) != 1 else ''}. They stay there. Now reply done and say in summary what they show"

    def clear_marks(self):
        self._shown = None
        self.on_marks([], False)

    def follow_marks(self, stop: threading.Event, seconds: float = 60.0):
        """Keep the drawings at their elements while windows move and pages scroll. They go away with their window."""
        t0 = time.time()
        while self._shown and not stop.wait(0.4) and time.time() - t0 < seconds:
            marks, els, front = self._shown
            if self._front_id() != front:
                break
            try:
                now, kept = self.b.snapshot(max_elems=400), []
            except Exception:  # noqa: BLE001  (the program is busy: the drawings stay where they are until it answers)
                continue
            for m, (el, to) in zip(marks, els):
                a, b = self._same(el, now) if el is not None else None, self._same(to, now) if to is not None else None
                if el is not None and a is None or to is not None and b is None:
                    continue   # what it pointed at is gone
                kept.append(({**m, **({"box": list(a.box)} if a is not None else {}), **({"to": list(b.box)} if b is not None else {})}, (el, to)))
            new = [m for m, _ in kept]
            if new != marks and self._shown:
                self.on_marks(new, True)
                self._shown = (new, [p for _, p in kept], front)
        if self._shown and not stop.is_set():
            self.clear_marks()

    # ---------------- the tutor ----------------
    def _teach_step(self, act: dict, target, number: int, care: str = "") -> str:
        """Draw this step, wait until the user has done it, and tell what happened."""
        note = safe_note(act.get("note")) or safe_note(in_words(act, target), 40)
        if care:
            note += f". Careful: {care}"
        if target is not None and "offscreen" in target.states:
            self._into_view(target)
        before = self._look()
        mark = {"shape": "text", "note": note, "number": number}
        if target is not None:
            wide = target.box[2] > 260 or target.role in ("entry", "text", "combo box")
            mark.update(shape="box" if wide else "circle", box=list(target.box))
        self.on_marks([mark], False)
        self.on_status("guide", note)
        self.next_event.clear()
        heard, t0, moved, quiet, last = len(self.extra_user_text), time.time(), list(target.box) if target is not None else None, 0.0, None
        try:
            while time.time() - t0 < self.teach_limit:
                if self.stop_event.is_set():
                    return "stopped"
                if self.next_event.is_set():
                    return f"{in_words(act, target)} -> the user says this step is done"
                if len(self.extra_user_text) > heard:
                    return f"{in_words(act, target)} -> shown; then the user said: {self.extra_user_text[-1]!r}"
                time.sleep(0.35)
                now = self._look()
                el = self._same(target, now["els"]) if target is not None else None
                if el is not None and list(el.box) != moved:
                    moved = list(el.box)
                    self.on_marks([{**mark, "box": moved}], True)
                did = self._did_it(act, target, el, before, now)
                key = (now["win"], now["open"], len(now["names"]), el.value if el is not None else None)
                if key != last:
                    last, quiet = key, time.time()
                if did and time.time() - quiet > (1.5 if act.get("action") == "type" else 0.6):   # let them finish typing, let the page load
                    return f"{in_words(act, target)} -> the user did it: {did}"
            return f"{in_words(act, target)} -> shown, but nothing happened for {self.teach_limit:.0f} s"
        finally:
            self.on_marks([], False)

    @staticmethod
    def _did_it(act: dict, target, el, before: dict, now: dict) -> str:
        """Did the screen change the way this step changes it? Clocks and news tickers do not count."""
        if now["win"] != before["win"]:
            return f"the window in front is now {now['win'][1] if now['win'] else 'none'!r}"
        a = act.get("action")
        if a == "type":
            was, value = target.value if target is not None else None, el.value if el is not None else None
            return f"the field now holds {short(value, 12)!r}" if value and value != was else ""
        if target is not None and el is None:
            return f"{target.name or 'it'!r} is gone, the screen changed"
        if now["open"] != before["open"]:
            return "a menu or dialog opened or closed"
        if el is not None and (el.states ^ target.states) & {"checked", "selected", "expanded"}:
            return f"{el.name or 'it'!r} is now {', '.join(sorted(el.states & {'checked', 'selected', 'expanded'})) or 'off'}"
        if a == "choose" and el is not None and el.value != target.value:
            return f"it now shows {short(el.value, 6)!r}"
        new = len(now["marks"] ^ before["marks"])
        return "the screen changed" if new > max(3, 0.12 * max(1, len(before["marks"]))) else ""
