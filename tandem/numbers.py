"""Show numbers: every control of the window in front gets a numbered badge, and "click 4" or "type into 2 hello" uses it.

No model is asked and no token is spent: the controls come from the accessibility tree, and from the words read in
the window's picture where a program tells nothing (agent._by_sight). A numbered step is an ordinary action, so the
safety gate judges it like any other and asks first where it must.
"""
from __future__ import annotations

import re

from .quick import NUMBERS as _SAID, strip_polite

NUMBERS = {k: v for k, v in _SAID.items() if k not in ("once", "twice")}   # "click twice" is not "click 2"
MAX = 99
ROLES = {"push button", "button", "toggle button", "link", "page tab", "check box", "radio button", "combo box", "entry",
         "password text", "spin button", "slider", "menu item", "check menu item", "radio menu item", "list item",
         "tree item", "icon", "seen text", "seen thing", "switch"}
_N = r"(\d{1,2}|" + "|".join(NUMBERS) + r")"
SHOW = re.compile(r"(?:show|display|give me)(?: me)?(?: the)? (?:numbers|number labels|labels)(?: (?:on|for) (?:the )?(?:screen|controls|buttons|window))?"
                  r"|(?:number|label) (?:the |all |every )?(?:controls|buttons|things|items)", re.I)
HIDE = re.compile(r"(?:hide|clear|remove|stop showing|take away|no more)(?: the)? (?:numbers|number labels|labels)|no numbers", re.I)
# "press 3" stays the key 3 (quick.PRESS), so pressing is not one of the verbs here
PICK = re.compile(r"(?P<verb>click|double[ -]?click|right[ -]?click|tap|choose|select)(?: on)?(?: (?:number|item|no\.?))? ?#?" + _N, re.I)
TYPE_INTO = re.compile(r"(?:type|write|enter) (?:into|in|on) (?:number |item |#)?" + _N + r"[:,]? (?P<text>.+)", re.I | re.S)
TYPE_THEN = re.compile(r"(?:type|write|enter) (?P<text>.+?) (?:into|in) (?:number |item |#)?" + _N, re.I | re.S)


def _n(word: str) -> int:
    return int(word) if word.isdigit() else NUMBERS[word.lower()]


def parse(text: str) -> dict | None:
    """{"cmd": "show" | "hide"}, {"cmd": "pick", "n": 3, "action": "click"}, {"cmd": "type", "n": 3, "text": "..."}, or None."""
    raw = " ".join((text or "").split()).strip(" .!?")
    t = strip_polite(raw).strip(" .!?")
    if not t:
        return None
    if SHOW.fullmatch(t):
        return {"cmd": "show"}
    if HIDE.fullmatch(t):
        return {"cmd": "hide"}
    m = PICK.fullmatch(t)
    if m:
        verb = m.group("verb").lower().replace(" ", "").replace("-", "")
        return {"cmd": "pick", "n": _n(m.group(2)), "action": {"doubleclick": "double_click", "rightclick": "right_click"}.get(verb, "click")}
    # typed text keeps its own capitals, so these look at the words as they were said
    for pat in (TYPE_INTO, TYPE_THEN):
        m = pat.fullmatch(strip_polite(raw) if pat is TYPE_INTO else raw)
        if m:
            words = m.group("text").strip()
            if len(words) >= 2 and words[0] == words[-1] and words[0] in "\"'“”‘’":
                words = words[1:-1]
            elif words[:1] in "“‘" and words[-1:] in "”’":
                words = words[1:-1]
            return {"cmd": "type", "n": _n(m.group(1) if pat is TYPE_INTO else m.group(2)), "text": words}
    return None


def wanted(e, front_title: str, front_box) -> bool:
    """A control a person can point at, in the window in front (or an open menu or dialog on top)."""
    role = e.role
    if role not in ROLES and not (role == "text" and "editable" in e.states):
        return False
    if "offscreen" in e.states or "invisible" in e.states:
        return False
    x, y, w, h = e.box
    if w < 4 or h < 4:
        return False
    if front_box is not None:
        fx, fy, fw, fh = front_box
        cx, cy = x + w / 2, y + h / 2
        if not (fx <= cx <= fx + fw and fy <= cy <= fy + fh) and e.layer != 0:
            return False
    return e.layer == 0 or not front_title or e.win in ("", front_title)


def number(els, front: dict | None, screen: tuple[int, int]) -> list[dict]:
    """The controls of the window in front in reading order (rows from the top, then from the left), numbered from 1."""
    W, H = screen
    title = (front or {}).get("title") or ""
    box = tuple((front or {}).get("box") or ()) or None
    seen, out = set(), []
    for e in els:
        if not wanted(e, title, box):
            continue
        x, y, w, h = e.box
        if x + w <= 0 or y + h <= 0 or x >= W or y >= H:
            continue
        key = (round(x / 4), round(y / 4), round(w / 4), round(h / 4))
        if key in seen:                       # one control told twice (a button and its label)
            continue
        seen.add(key)
        out.append(e)
    out.sort(key=lambda e: (int((e.box[1] + e.box[3] / 2) // 16), e.box[0]))
    return [{"n": i, "role": e.role, "name": e.name, "box": list(e.box), "app": e.app, "win": e.win}
            for i, e in enumerate(out[:MAX], 1)]


def marks(items: list[dict]) -> list[dict]:
    """What the overlay draws: one small numbered tag at the top left of each control (draw.py, shape "number")."""
    return [{"shape": "number", "box": it["box"], "number": it["n"]} for it in items]


def find(items: list[dict], n: int, els):
    """The element now on the screen that had number n: the same role and name, at (nearly) the same place.
    None if the screen changed so much that it cannot be told (then the numbers must be shown again)."""
    it = next((i for i in items if i["n"] == n), None)
    if it is None:
        return None
    same = [e for e in els if e.role == it["role"] and e.name == it["name"]]
    if not same:
        return None
    x, y, w, h = it["box"]
    cx, cy = x + w / 2, y + h / 2

    def far(e):
        ex, ey, ew, eh = e.box
        return abs(ex + ew / 2 - cx) + abs(ey + eh / 2 - cy)
    best = min(same, key=far)
    return best if far(best) <= 24 else None
