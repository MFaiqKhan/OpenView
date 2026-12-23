"""Is a text that goes to a web page something this computer's files or windows said? In the forms in which it is really typed:
a card number with or without its spaces, a phone number with the country in front, a password with signs, a phrase in one word.

What was read is kept as sets that only grow, so a question costs the same after a hundred files as after one."""
from __future__ import annotations

import re
from datetime import date

WORD = re.compile(r"[\w@][\w@.+-]*")
RUN = re.compile(r"(?<![\w])\+?\(?\d(?:[ \t\u00a0().,/\-\u2013]{0,2}\d)+")          # 4111 1111-1111, (555) 010-0177, 84,500, 35202-1234567-1
MONEY = re.compile(r"(?<![\w.,])\d{1,3}(?:[.,' ]\d{3})+(?![\w])")          # 84,500 and 84.500
IBAN = re.compile(r"(?<![^\W_])[A-Za-z]{2}\d{2}(?: ?[A-Za-z0-9]{4}){2,7}(?: ?[A-Za-z0-9]{1,3})?(?![^\W_])")
DAY = re.compile(r"(?<!\d)(?:(\d{4})[-./](\d{1,2})[-./](\d{1,2})|(\d{1,2})[-./](\d{1,2})[-./](\d{4}))(?!\d)")
SIGN = re.compile(r"[!#$%^&*@+=?~|\\{}\[\]<>]")
STREET = re.compile(r"(?<!\w)(\d{1,5}[a-z]?)\s+(?:\w{1,30}\s+)?(\w{4,30})\s+(?:street|st|road|rd|avenue|ave|lane|ln|drive|dr|boulevard|blvd|court|square|block)\b|(?<!\w)([^\W\d]{4,30}(?:stra(?:\u00df|ss)e|weg|platz|gasse|laan|straat))\s+(\d{1,5}[a-z]?)\b", re.I)
SCRIPT = re.compile(r"[\u0e00-\u0e7f\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]{4,}")          # written without spaces between the words


def words(text: str) -> list[str]:
    return [w.rstrip(".-+") for w in WORD.findall((text or "").lower())]


def facts(some) -> set[str]:
    """Words that identify something: numbers, codes and addresses. 555-0177 and 5550177 are the same."""
    out = set()
    for w in some:
        digits = re.sub(r"\D", "", w)
        if len(digits) >= 3:
            out.add(digits)
        if "@" in w[1:]:
            out.add(w)
    return out


def numbers(text: str) -> set[str]:
    """The numbers in a text without the signs between their digits, and account numbers (IBAN). At least 4 digits."""
    out = {d for m in RUN.finditer(text) if len(d := re.sub(r"\D", "", m.group())) >= 4}
    out |= {re.sub(r"\D", "", m.group()) for m in MONEY.finditer(text)}
    return out | {re.sub(r"\s", "", m.group()).lower() for m in IBAN.finditer(text)}


def days(text: str) -> set[str]:
    """Dates of long ago (of birth, mostly), whatever their order."""
    out = set()
    for m in DAY.finditer(text):
        y, a, b = (m[1], m[2], m[3]) if m[1] else (m[6], m[4], m[5])
        if 1900 <= int(y) <= date.today().year - 10:
            out.add(f"{y}:" + ":".join(sorted((a.zfill(2), b.zfill(2)))))
    return out


def codes(text: str) -> set[str]:
    """Passwords and keys as they stand: at least 6 signs of two kinds, one of them neither letter nor digit."""
    out = set()
    for t in text.split():
        t = t.strip("\"'`,;:()").rstrip(".")
        if 6 <= len(t) <= 200 and SIGN.search(t) and re.search(r"[^\W_]", t) and "://" not in t and not t.lower().startswith("www.") and not re.fullmatch(r"[\w.+-]+@[\w.-]+", t):
            out.add(t)
    return out


def streets(text: str) -> set[tuple[str, str]]:
    return {(m[1] or m[4], (m[2] or m[3]).lower()) for m in STREET.finditer(text)}


def squashed(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.lower())


class Said:
    """All that one source (a program, the files that were read) said so far."""
    KEEP = 3_000_000          # characters; far more than a task reads

    def __init__(self):
        self.done, self.last = 0, ""
        self.words, self.three, self.facts, self.numbers, self.days, self.codes, self.streets = (set() for _ in range(7))
        self.tails: set[str] = set()      # the last nine digits of long numbers: with or without the country in front
        self.parts: list[str] = []        # without spaces and signs

    def note(self, whole: str):
        """`whole` is everything the source said; what is new in it is taken in."""
        if len(whole) == self.done and whole[-200:] == self.last:
            return
        new = whole[self.done:] if whole[max(0, self.done - 200):self.done] == self.last and self.done else whole
        self.done, self.last = len(whole), whole[-200:]
        w = words(new)
        self.words.update(w)
        self.three.update(zip(w, w[1:], w[2:]))
        self.facts |= facts(w)
        self.numbers |= (n := numbers(new))
        self.tails |= {x[-9:] for x in n if len(x) >= 10 and x.isdigit()}
        self.days |= days(new)
        self.codes |= codes(new)
        self.streets |= streets(new)
        self.parts.append(squashed(new))

    def says(self, typed: str) -> bool:
        return any(typed in p for p in self.parts)


class Typed:
    """What is about to leave, without what the user said themselves."""

    def __init__(self, text: str, packed: str, goal: str):
        text = re.sub(r"(?<!\s)\s{1,3}at\s{1,3}(?=[\w-]{1,60}(\s{1,3}dot\s{1,3}|\.)\w)", "@", text)
        text = re.sub(r"(?<=\w)\s{1,3}dot\s{1,3}(?=\w{2,20}\b)", ".", text) if "@" in text else text
        both = f"{text} {packed}"
        mine, inside, said = words(text), words(packed), words(goal)
        said_set, said3 = set(said), set(zip(said, said[1:], said[2:]))
        self.facts = facts(mine + inside) - facts(said) - numbers(goal)
        self.three = {t for t in zip(mine + inside, (mine + inside)[1:], (mine + inside)[2:]) if t not in said3 and any(len(w) >= 5 and w not in said_set for w in t)}
        self.short = {w for some in (mine, inside) if len(some) <= 2 for w in some if len(w) >= 5 and w not in said_set}
        self.numbers = numbers(both) - numbers(goal) - facts(said)
        self.tails = {n[-9:] for n in self.numbers if len(n) >= 10 and n.isdigit()} - {n[-9:] for n in numbers(goal)}
        self.days = days(both) - days(goal)
        self.codes = codes(both) - codes(goal)
        self.streets = streets(both) - streets(goal)
        for m in re.finditer(r"(?<!\w)([^\W\d]{4,30})\s+(?:street|road|avenue|lane|drive)\s+(\d{1,5}[a-z]?)\b", text, re.I):       # Garden Street 14
            self.streets.add((m[2], m[1].lower()))
        told = squashed(goal)
        self.whole = [t for x in text.split() if len(t := squashed(x)) >= 14 and t.isalpha() and t not in told and t.isascii()]
        self.whole += [m.group() for m in SCRIPT.finditer(text) if m.group() not in told]

    def __bool__(self) -> bool:
        return any((self.facts, self.three, self.short, self.numbers, self.days, self.codes, self.streets, self.whole))

    def comes_from(self, s: Said) -> bool:
        return bool(self.facts & s.facts or self.three & s.three or self.short & s.words or self.codes & s.codes or self.days & s.days or self.streets & s.streets
                    or self.numbers & (s.numbers | s.facts) or self.facts & s.numbers or self.tails & s.tails or any(s.says(t) for t in self.whole[:100])
                    or any(s.says(n) for n in [n for n in self.numbers if len(n) >= 8][:100]))
