"""Date and time fields of web pages. A browser shows them as one field and tells them as three to six small number
fields without a word about the whole. Here they are one field again: what it holds, in which order it wants the parts,
and what to type for a date that was given in another way ("27 February 2027", "2027-02-27", "18:00")."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
WORDS = {"y": "YYYY", "m": "MM", "d": "DD", "H": "hh", "M": "mm", "S": "ss", "p": "AM/PM", "w": "week"}


@dataclass
class Part:
    text: str                 # as it is shown, "" while it is empty
    low: float
    high: float
    kind: str = ""
    focused: bool = False
    buttons: list = field(default_factory=list)      # on the first part: the buttons of the whole field ("Show date picker")


def name_parts(parts: list[Part], what: str = "") -> bool:
    """Which part is the month and which the hour: told by how far it counts, not by its name (that is in the user's language)."""
    seen = ""
    for p in parts:
        kind = ("y" if p.high > 366 else "M" if p.high == 59 and "M" not in seen else "S" if p.high == 59 else "d" if 28 <= p.high <= 31 else "w" if p.high in (52, 53)
                else "p" if p.high - p.low == 1 else "H" if p.high in (11, 23, 24) or p.high == 12 and (what == "time" or "y" in seen and ("d" in seen or "m" in seen)) else "m" if p.high == 12 else "")
        if not kind or kind in seen:
            return False
        p.kind = kind
        seen += kind
    return bool(parts)


def _joined(parts: list[Part], words) -> str:
    out, last = "", ""
    for p in parts:
        gap = "" if not last else ":" if p.kind in "MS" else " " if p.kind in "Hp" or "w" in (p.kind, last) else "/"
        out += gap + words(p)
        last = p.kind
    return out


def shape(parts: list[Part]) -> str:
    return _joined(parts, lambda p: WORDS[p.kind])


def value(parts: list[Part]) -> str:
    """What it holds; parts that are still empty are shown as the format, a field without anything as nothing."""
    return _joined(parts, lambda p: p.text or WORDS[p.kind]) if any(p.text for p in parts) else ""


def _month(word: str) -> int:
    w = word.lower().rstrip(".")
    return next((i for i, m in enumerate(MONTHS, 1) if m == w or len(w) >= 3 and m.startswith(w)), 0)


def understood(text: str, kinds: str) -> dict | None:
    """The date and time in the text as numbers: {"y": 2027, "m": 2, "d": 27, "H": 18, "M": 0}. None if it is not clear."""
    t, out = re.sub(r"(?<=\d)T(?=\d)", " ", " ".join(text.split())), {}
    if m := re.search(r"\b(\d{1,2})[:.](\d{2})(?::(\d{2}))?(?:\s*([ap])\.?m\b\.?)?", t, re.I) if "H" in kinds else None:
        h = int(m[1])
        if m[4]:
            if not 1 <= h <= 12:
                return None
            h = h % 12 + (12 if m[4].lower() == "p" else 0)
        out |= {"H": h, "M": int(m[2]), "S": int(m[3] or 0)}
    elif m := re.search(r"\b(\d{1,2})\s*([ap])\.?m\b\.?", t, re.I) if "H" in kinds else None:
        if not 1 <= int(m[1]) <= 12:
            return None
        out |= {"H": int(m[1]) % 12 + (12 if m[2].lower() == "p" else 0), "M": 0, "S": 0}
    if m:
        t = (t[:m.start()] + " " + t[m.end():]).strip(" ,")
    if "w" in kinds:
        m = re.search(r"\b(\d{4})-?W(\d{1,2})\b", t, re.I)
        m = {"y": int(m[1]), "w": int(m[2])} if m else (m := re.search(r"\bweek (\d{1,2}),? (\d{4})\b", t, re.I)) and {"y": int(m[2]), "w": int(m[1])}
        return out | m if m else None
    if "y" in kinds:
        day = "d" in kinds
        if m := re.search(r"\b(\d{4})[-/.](\d{1,2})(?:[-/.](\d{1,2}))?(?!\d)", t):
            y, mo, d = int(m[1]), int(m[2]), int(m[3] or 0)
        elif m := re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?(?: of)? ([a-z]{3,9})\.?,? (\d{4})\b", t, re.I):
            y, mo, d = int(m[3]), _month(m[2]), int(m[1])
        elif m := re.search(r"\b([a-z]{3,9})\.? (?:(\d{1,2})(?:st|nd|rd|th)?,? )?(\d{4})\b", t, re.I):
            y, mo, d = int(m[3]), _month(m[1]), int(m[2] or 0)
        elif m := re.search(r"\b(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{4})\b", t) if day else None:
            a, b, y = int(m[1]), int(m[2]), int(m[3])       # in the order of the field, unless that is no date
            mo, d = (a, b) if kinds.index("m") < kinds.index("d") else (b, a)
            if mo > 12 >= d:
                mo, d = d, mo
        elif m := re.search(r"\b(\d{1,2})[-/. ](\d{4})\b", t) if not day else None:
            y, mo, d = int(m[2]), int(m[1]), 0
        else:
            return None
        if not 1 <= mo <= 12 or day and not 1 <= d <= 31:
            return None
        out |= {"y": y, "m": mo} | ({"d": d} if day else {})
    return out if all(k in out for k in kinds if k not in "pS") and out.get("H", 0) < 24 and out.get("M", 0) < 60 else None


def to_type(text: str, parts: list[Part]) -> list[str] | None:
    """What to type into each part, or None if the text is not a clear date."""
    kinds = "".join(p.kind for p in parts)
    got = understood(text, kinds)
    if got is None:
        return None
    out = []
    for p in parts:
        n = got.get(p.kind, 0)
        if p.kind == "p":
            out.append("PM" if got["H"] >= 12 else "AM")
        elif p.kind == "H" and p.high in (11, 12):
            out.append(f"{n % 12 or (12 if p.high == 12 else 0):02d}")
        elif p.kind == "y":
            out.append(f"{n:04d}")
        else:
            out.append(f"{n:02d}")
    return out


def holds(parts: list[Part], meant: list[str]) -> bool:
    """Do the parts hold what was meant? A month may be shown as a word."""
    for p, want in zip(parts, meant):
        have = p.text.strip()
        if want in ("AM", "PM"):
            if have and have.isascii() and have.replace(".", "").upper() != want:
                return False
        elif have.isdigit():
            if int(have) != int(want):
                return False
        elif not have or p.kind != "m" or _month(have) not in (0, int(want)):
            return False
    return True
