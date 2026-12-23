"""Things for later: "timer for ten minutes", "remind me at five to call the bank", "every weekday at eight open my mail",
"tell me when the download is done".

The words are read by rules, so it answers at once, offline, and nothing about it goes to any service. A small list in
OpenView's data folder keeps it over a restart; what came due while OpenView was closed is told at the next start.

`parse` turns a sentence into a request, `Later` keeps the list and says what is due. The session speaks and shows it.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from .osp import os

ONES = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_ONE = "|".join(sorted(ONES, key=len, reverse=True))
_TEN = "|".join(TENS)
NUM = rf"(?:\d+(?:[.,]\d+)?|(?:{_TEN})(?:[ -](?:{_ONE}))?|{_ONE}|half an?|a half|a quarter of an|three quarters of an|a couple(?: of)?|a few|an?)"
UNIT = r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?)"
SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
PIECE = re.compile(rf"(?P<n>{NUM})(?P<h1> and a half)?[ -](?P<u>{UNIT})(?P<h2> and a (?:half|quarter))?", re.I)
DUR = rf"{NUM}(?: and a half)?[ -]{UNIT}(?: and a (?:half|quarter))?(?:(?:,? and|,)? {NUM}[ -]{UNIT})*"
DAYS = {d: n for n, d in enumerate("monday tuesday wednesday thursday friday saturday sunday".split())}
_DAY = "|".join(DAYS)
PART = {"morning": 9, "afternoon": 15, "evening": 18, "night": 21}
_HOUR = "|".join(w for w, n in ONES.items() if 1 <= n <= 12)
_MIN = rf"(?:oh |o )?(?:{_ONE})|(?:{_TEN})(?:[ -](?:{_ONE}))?|\d{{2}}"
CLOCK = re.compile(
    rf"(?:(?:at|by|around|for) )?(?:"
    rf"(?P<word>noon|midday|midnight)"
    rf"|(?:(?P<rel>half|quarter|a quarter|\d{{1,2}}|{_ONE}|twenty(?:[ -]five)?)(?: minutes?)? (?P<side>past|to|before|after) )?(?P<h>\d{{1,2}}|{_HOUR})(?:(?:[:.]|(?: |-))(?P<m>{_MIN}))?(?: ?o['’]?clock)?"
    rf")(?: ?(?P<ap>a\.?m|p\.?m)\b\.?)?(?: (?:in the (?P<part>morning|afternoon|evening)|at (?P<night>night)))?", re.I)
DAY = re.compile(rf"(?P<rel>today|tonight|tomorrow|this|in the)(?: (?P<part>morning|afternoon|evening|night))?|(?:on |this |next )?(?P<day>{_DAY})(?: (?P<part2>morning|afternoon|evening|night))?", re.I)
EVERY = re.compile(rf"(?:every|each) (?:(?P<n>other|{NUM}) )?(?P<u>weekday|working day|weekend|morning|afternoon|evening|night|{_DAY}|{UNIT})s?\b|(?P<daily>daily)|on (?P<wd>weekdays|weekends)", re.I)

# a wish that begins with a time, and what may follow it as an order ("at five, open the report"). "Tomorrow at nine I
# have a meeting" is none: it does not begin with a verb
ORDER = (r"(?:please )?(?:put|open|start|launch|close|quit|lock|shut|turn|switch|play|pause|stop|mute|unmute|go|run|do|check|look|read|write|send|tell|show|find|search|"
         r"move|copy|delete|sort|clean|empty|make|create|save|download|print|take|put|set|update|restart|log|continue|summari[sz]e|collect|back|sync|remind)\b")
# these may stand before the time as well: nothing in them could be the time of a meeting or of a table
PLAIN = r"(?:lock|shut ?down|switch off|turn off|mute|unmute|pause|stop|restart|sleep|suspend|close|quit)\b"
THING = r"(?:timer|alarm|reminder|countdown)"


def number(text: str) -> float | None:
    t = " ".join((text or "").lower().replace("-", " ").split())
    if re.fullmatch(r"\d+(?:[.,]\d+)?", t):
        return float(t.replace(",", "."))
    if t in ("a", "an"):
        return 1
    if t in ("half a", "half an", "a half"):
        return 0.5
    if t == "a quarter of an":
        return 0.25
    if t == "three quarters of an":
        return 0.75
    if t.startswith("a couple"):
        return 2
    if t == "a few":
        return 3
    if t in ONES:
        return ONES[t]
    a, _, b = t.partition(" ")
    if a in TENS and (not b or 0 < ONES.get(b, 0) < 10):
        return TENS[a] + ONES.get(b, 0)
    return None


def duration(text: str) -> float | None:
    """ "an hour and a half", "1 hour 20 minutes", "ninety seconds" in seconds; None if it is anything else as well."""
    t, at, total, last = " ".join((text or "").lower().split()), 0, 0.0, 10 ** 9
    while at < len(t):
        m = PIECE.match(t, at)
        if m is None:
            return None
        n, unit = number(m["n"]), SECONDS[m["u"][0]]
        if n is None or unit >= last:
            return None
        n += 0.5 if m["h1"] or (m["h2"] or "").endswith("half") else 0.25 if m["h2"] else 0
        total, last, at = total + n * unit, unit, m.end()
        if at < len(t):
            j = re.match(r",? and |, | ", t[at:])
            if j is None:
                return None
            at += j.end()
    return total or None


def _hour_minute(m: re.Match) -> tuple[int, int, bool] | None:
    """(hour, minute, sure): sure = morning or afternoon was said, or it is a time only a 24-hour clock has."""
    if m["word"]:
        return (0, 0, True) if m["word"].lower() == "midnight" else (12, 0, True)
    h, mi = number(m["h"]), 0
    if m["m"]:
        got = number(re.sub(r"^(?:oh|o) ", "", m["m"].lower()))
        if got is None:
            return None
        mi = got
    if m["rel"]:
        if m["m"]:
            return None
        r = m["rel"].lower()
        r = 30 if r == "half" else 15 if "quarter" in r else number(r)
        if r is None or r > 30:
            return None
        if m["side"].lower() in ("past", "after"):
            mi = r
        else:
            h, mi = h - 1, 60 - r
            h = 12 if h == 0 and number(m["h"]) == 1 else h
    if h is None or h > 24 or mi > 59 or h != int(h) or mi != int(mi):
        return None
    h, mi, ap = int(h), int(mi), (m["ap"] or "").lower().replace(".", "")
    part = (m["part"] or m["night"] or "").lower()
    ap = ap or {"morning": "am", "afternoon": "pm", "evening": "pm", "night": "am" if h in (12, 1, 2, 3, 4) else "pm"}.get(part, "")
    if ap:
        if not 1 <= h <= 12:
            return (h, mi, True) if h <= 23 else None
        return h % 12 + (12 if ap == "pm" else 0), mi, True
    return h % 24, mi, h > 12 or h == 0 or m["h"].startswith("0")


def _pick(h: int, mi: int, sure: bool, day: datetime, now: datetime, fixed: bool, early: bool, part: str) -> datetime:
    """The day and hour somebody means by "at five". fixed: the day was said."""
    if part and not sure:
        h, sure = (h % 12 + (0 if part == "morning" or part == "night" and h in (12, 1, 2, 3, 4) else 12)), True
    hours = [h] if sure else sorted({h % 12, h % 12 + 12})
    found = []
    for add in range(0, 1 if fixed else 2):
        for x in hours:
            t = (day + timedelta(days=add)).replace(hour=x, minute=mi, second=0, microsecond=0)
            if t > now:
                found.append(t)
    if not found:                                             # "at five today", said at six
        return (day + timedelta(days=0 if day.date() > now.date() else 1)).replace(hour=hours[-1], minute=mi, second=0, microsecond=0)
    usual = [t for t in found if (4 <= t.hour < 12 if early else 7 <= t.hour < 23)]      # nobody wants to be reminded at five in the morning unless they say so
    return (usual or found)[0]


def when(text: str, now: float | None = None, early: bool = False) -> dict | None:
    """{"due": epoch, "every": ...} for "in ten minutes", "tomorrow at nine", "every weekday at eight"; None if the words are not only a time.
    early: for getting up, so "at six" is the morning."""
    now_ = datetime.fromtimestamp(time.time() if now is None else now)
    t = " ".join(re.sub(r"[,;]", " ", (text or "").lower()).split()).strip(" .!?")
    if not t:
        return None
    m = re.fullmatch(rf"(?:in|after)(?: about| another)? (?P<d>{DUR})(?: from now| time)?|(?P<d2>{DUR}) from now", t, re.I)
    if m:
        s = duration(m["d"] or m["d2"])
        return {"due": now_.timestamp() + s, "every": None, "in": s} if s and s <= 366 * 86400 else None
    every = clock = day = None
    rest = t
    while rest:
        for rx, had in ((EVERY, every), (DAY, day), (CLOCK, clock)):
            m = rx.match(rest)
            if m is None or not m.group(0).strip() or had is not None or m.end() < len(rest) and not rest[m.end()].isspace():
                continue
            if rx is EVERY:
                every = m
            elif rx is DAY:
                if m["rel"] and m["rel"].lower() in ("this", "in the") and not m["part"]:
                    continue
                day = m
            else:
                clock = m
            rest = rest[m.end():].strip()
            break
        else:
            return None
    hm = _hour_minute(clock) if clock is not None else None
    if clock is not None and hm is None:
        return None
    if every is not None:
        unit = "day" if every["daily"] else (every["wd"] or every["u"]).lower()
        n = 2 if (every["n"] or "").lower() == "other" else number(every["n"]) if every["n"] else 1
        if n is None or n <= 0:
            return None
        if re.match(r"(sec|min|hour|hr)", unit):
            s = n * SECONDS[unit[0]]
            return {"due": now_.timestamp() + s, "every": {"seconds": s}} if s >= 60 and clock is None and day is None else None
        part = unit if unit in PART else (day["part"] or "").lower() if day is not None else ""
        weeks = unit.startswith("week") and unit not in ("weekday", "weekend")
        if day is not None and not part and not (weeks and day["day"]):
            return None
        if every["n"] and unit not in ("day", "days") and unit not in DAYS and not weeks:
            return None
        days = [DAYS[unit]] if unit in DAYS else [DAYS[day["day"].lower()] if day is not None and day["day"] else now_.weekday()] if weeks else [0, 1, 2, 3, 4] if unit in ("weekday", "weekdays", "working day") else [5, 6] if unit in ("weekend", "weekends") else list(range(7))
        if hm is None:
            hm = (PART.get(part, 9), 0, True)
        h, mi, sure = hm
        if not sure and not part:            # what comes again belongs to the morning, unless it is an hour of the afternoon: "every weekday at eight"
            h, sure = (h % 12 + (12 if h % 12 < 5 and not early else 0)), True
        first = _pick(h, mi, sure, now_, now_, False, early, part)
        rule = {"days": days, "at": [first.hour, mi]}
        if n > 1:
            rule["step"] = int(n) * (7 if weeks or unit in DAYS else 1)
        return {"due": following(rule, now_.timestamp()), "every": rule}
    if day is None and hm is None:
        return None
    base, fixed, part = now_, False, ""
    if day is not None:
        fixed = True
        part = (day["part"] or day["part2"] or "").lower()
        rel = (day["rel"] or "").lower()
        if rel == "tomorrow":
            base = now_ + timedelta(days=1)
        elif rel == "tonight":
            part = "night"
        elif rel == "in the":
            first = now_.replace(hour=PART[part], minute=0, second=0, microsecond=0)
            base = now_ if first > now_ else now_ + timedelta(days=1)
        elif day["day"]:
            base = now_ + timedelta(days=(DAYS[day["day"].lower()] - now_.weekday()) % 7 or (0 if hm and hm[2] and now_.replace(hour=hm[0], minute=hm[1]) > now_ and not t.startswith("next") else 7))
        if hm is None:
            if rel == "today" and not part:
                return None                                  # "today" alone is no time
            hm = (PART.get(part, 9), 0, True)
            if rel == "tonight":
                hm = (20, 0, True)
    due = _pick(*hm, base.replace(second=0, microsecond=0), now_, fixed, early, part)
    return {"due": due.timestamp(), "every": None}


def following(rule: dict, after: float) -> float:
    """The next time of something that comes again."""
    if "seconds" in rule:
        return after + rule["seconds"]
    t0 = datetime.fromtimestamp(after)
    h, mi = rule["at"]
    for add in range(0, 400):
        t = (t0 + timedelta(days=add)).replace(hour=h, minute=mi, second=0, microsecond=0)
        if t.timestamp() > after and t.weekday() in rule["days"]:
            if rule.get("step", 1) > 1 and rule.get("last") and (t.date() - datetime.fromtimestamp(rule["last"]).date()).days < rule["step"]:
                continue
            return t.timestamp()
    return after + 86400


# ---------- what is said ----------
_A = r"(?:(?:set|said|sat|start|make|create|give|put on|run|add|begin|i need|i want)(?: me)?(?: up)? )?"
TIMER = [re.compile(rx, re.I) for rx in (
    rf"{_A}(?:an? |the |another |my )?(?:(?P<name>(?!{NUM}[ -]{UNIT})[\w' -]{{2,30}}?) )?(?:timer|countdown)(?: for| of| to| with|,|:)?(?: about)? (?P<d>{DUR})(?: (?:for|called|named)(?: the| my)? (?P<name2>.{{2,40}}))?",
    rf"{_A}(?:an? |the |another )?(?P<d>{DUR})(?: (?P<name>[\w']{{2,20}}))? (?:timer|countdown)(?: (?:for|called|named)(?: the| my)? (?P<name2>.{{2,40}}))?",
    rf"count ?down(?: from)? (?P<d>{DUR})",
    rf"time (?P<d>{DUR})(?: for me)?",
)]
ALARM = re.compile(rf"(?:wake me(?: up)?|{_A}(?:an? |the |my )?alarm(?: clock)?)(?: for| to)? (?P<w>.+)", re.I)
REMIND = re.compile(r"(?:please )?(?:(?:can|could|will|would) you )?(?:remind me(?: again)?|(?:set|make|create|add)(?: me)? (?:a |another )?reminder(?: for me)?|don['’]?t let me forget|give me a reminder)\b[ ,:]*(?P<rest>.*)", re.I | re.S)
TOLD = r"(?:(?:please )?(?:(?:can|could|will) you )?(?:tell|let|notify|ping|call|warn|alert|inform) me(?: know)?|give me a shout|speak up|say (?:something|so))"
WATCH = re.compile(rf"{TOLD} (?:when|once|as soon as|if|the moment)(?P<ever>ever)? (?P<what>.+)", re.I | re.S)
BEGINS = re.compile(r"(?:when|once|as soon as|the moment)(?P<ever>ever)? (?P<rest>.+)", re.I | re.S)
DONE = r"(?:(?:is|are|has|have|gets?|was|'s)?(?: been)? ?(?:all )?(?:done|finished|completed?|ready|over|through|ended)|finish(?:es)?|completes?|ends?|stops?)"
MINE = r"(?:(?:the|my|this|that|these|those|all(?: the| my)?|current) )?"
DOWNLOAD = re.compile(rf"{MINE}(?:[\w. -]{{2,30}} )?downloads?(?: of .+)? {DONE}|(?:it|the file|the files|everything) (?:is |has |have |are )?(?:been )?(?:downloaded|finished downloading|done downloading)|{MINE}[\w. -]{{2,40}} (?:is|has|are|have)(?: been)? (?:downloaded|done downloading|finished downloading)", re.I)
COMMAND = re.compile(rf"{MINE}(?:[\w. -]{{2,20}} )?(?:command|build|script|job|compil\w+|tests?|terminal|process|run|install\w*|update|upgrade|training|backup|sync|render\w*|conversion|copy|upload|push|pull|clone) {DONE}|(?:it|this|that|everything)(?:['’]s)? ?{DONE}(?: (?:in|on) the (?:terminal|console))?", re.I)
CHANGES = re.compile(r"(?:(?:the|this|that) (?:page|window|site|website|document|app|screen)|something|anything|this|it) (?:changes|changed|updates|is updated|is different|happens|moves)(?: (?:here|(?:on|in) (?:the|this) (?:page|window|screen)))?", re.I)
WORDS = [re.compile(rx, re.I) for rx in (
    r"(?:the|this|that) (?:page|window|site|website|app|screen|terminal|tab)(?: here)? (?:says|shows|has|contains|reads|displays|mentions)(?: the words?)? (?P<w>.{2,60})",
    r"(?:it|there) says (?P<w>.{2,60})",
    r"(?:the words? )?(?P<w>.{2,60}?) (?:appears?|shows? up|comes? up|pops? up|is (?:shown|visible|there))(?: (?:here|on (?:the|this) (?:page|screen|window)|in (?:the|this) (?:window|terminal)))?",
)]
WRITES = re.compile(r"(?:i (?:get|receive|have) (?:an? |any )?(?:new )?(?P<k>message|mail|e-?mail|text|reply|answer|notification)s? from (?P<who2>.{2,40})|(?P<who>.{2,40}?) (?:writes|messages|texts|replies|answers|emails|mails|responds|calls|pings)(?: me)?(?: back)?)", re.I)
CANCEL = re.compile(rf"(?:cancel|stop|delete|remove|clear|turn off|end|forget|kill|dismiss|drop) (?P<all>all(?: of)? )?(?:(?:the|my|that|this|these|those) )?(?:(?P<name>.{{2,40}}?) )?(?P<k>{THING}s?)(?: (?P<sep>about|for|to|at|with) (?:the |my )?(?P<about>.{{2,60}}))?", re.I)
CANCEL_WATCH = re.compile(r"(?:stop|quit|cancel) (?:waiting|watching)(?: (?:for|on) (?P<about>.{2,60}))?|(?:you )?(?:don['’]?t|do not|needn['’]?t) (?:need to |have to )?(?:watch|wait|tell me)(?: .{0,40})?(?: any ?more| any longer)?", re.I)
LEFT = re.compile(r"how (?:much time|long|many minutes|much)(?: (?:is|are|do i have|does it have))? ?(?:left|remaining|to go|still)?(?: (?:is|are|do i have))?(?: left)?(?: (?:on|in|for|until|till) (?:the |my )?(?P<name>.{2,40}?)(?: (?:is|goes|rings).*)?)?|when (?:does|is|will) (?:the |my )?(?P<name2>.{0,30}?) ?(?:timer|alarm)(?: be)? ?(?:ring|end|go off|done|over|finish(?:ed)?|up)?", re.I)
LISTED = re.compile(rf"(?:what(?:['’]?s| is| are| have i| do i have| did i)?|which|show(?: me)?|list|tell me|read(?: me)?|do i have|are there)(?: (?:any|my|the|all|me|of))* (?:(?P<k>{THING}|plan|job)s?\b.*|(?:is |have i |i have |do i have )?(?:planned|scheduled|coming up|waiting for)(?: (?:today|for today|for later|later))?|you (?:are )?waiting for)", re.I)
MORE = re.compile(rf"(?:snooze(?: (?:it|that|this))?(?: for)?(?: (?P<s>{DUR}))?|(?:add |give me |give it )?(?P<a>{NUM}) (?:more|extra|another) (?P<u>{UNIT})(?: (?:to|on) (?:the |my )?(?P<name>.{{0,30}}?) ?timer)?|(?:add |give me |give it )?(?:another )?(?P<b>{DUR}) (?:more|longer|to (?:the|my|that) (?P<name2>.{{0,30}}?) ?timer))", re.I)


def _plain(s: str) -> str:
    return " ".join(re.sub(r"[^\w\s]+", " ", (s or "").lower()).split())


def _tidy(what: str) -> str:
    what = re.sub(r"^(?:(?:to|that|about|of|for|and|please)\b[\s,:]*)+", "", what.strip(" ,.;:!?"), flags=re.I)
    return what.strip(" ,.;:!?\"“”")


# "one" and "three" are hours too, but "stop using the blue one" and "close window three" name none
SAID_AS_TIME = re.compile(rf"(?:at|by|around|in|on|after|every|each|daily|today|tomorrow|tonight|this|next|half|quarter|a quarter|noon|midday|midnight|{_DAY})\b|.*(?:\d[:.]\d\d|\d ?[ap]\.?m\b|\b[ap]\.?m\b|o['’]?clock| past | to )", re.I)


def _time(text: str, now: float | None, early: bool = False) -> dict | None:
    return when(text, now, early) if SAID_AS_TIME.match(text.strip(" ,")) else None


def _split(rest: str, now: float | None, early: bool = False) -> tuple[dict | None, str]:
    """ "tomorrow at nine to call the bank" and "to call the bank tomorrow at nine": the time and the rest."""
    words = rest.replace(",", " , ").split()
    for n in range(min(len(words), 14), 0, -1):              # the longest beginning that is a time
        w = when(" ".join(words[:n]), now, early)
        if w is not None and (n == len(words) or re.match(r"(?:to|that|about|of|for|,|:|i|we)\b|,", words[n], re.I) or w.get("in") or w.get("every")):
            return w, _tidy(" ".join(words[n:]).replace(" , ", ", "))
    for n in range(max(0, len(words) - 14), len(words)):    # ... or the longest end
        w = when(" ".join(words[n:]), now, early) if early else _time(" ".join(words[n:]), now)
        if w is not None:
            return w, _tidy(" ".join(words[:n]).replace(" , ", ", "))
    return None, _tidy(rest)


def parse(text: str, now: float | None = None) -> dict | None:
    """The request in these words, or None: then it is something else. "kind" is timer, reminder, job, watch, cancel, left, list or more."""
    t = " ".join((text or "").split()).strip(" .!?")
    t = re.sub(r"^(?:(?:ok(?:ay)?|now|and|then|please|just|hey|also)[\s,]+)+", "", t, flags=re.I)
    t = re.sub(r"^(?:(?:can|could|would|will) you )?(?:please )?", "", t, flags=re.I) if not re.match(r"(?:can|could|will|would) you remind", t, re.I) else t
    t = re.sub(r"[\s,]+(?:please|thanks?(?: you)?|for me)$", "", t, flags=re.I)
    if not t or len(t) > 300:
        return None
    for rx in TIMER:
        m = rx.fullmatch(t)
        s = duration(m["d"]) if m else None
        if s and s <= 7 * 86400:
            g = m.groupdict()
            name = _tidy(g.get("name2") or g.get("name") or "")
            return {"kind": "timer", "seconds": s, "name": "" if re.fullmatch(r"(?:a|an|the|new|quick|short|me|up)?", name, re.I) else name}
    if re.fullmatch(rf"{_A}(?:an? |the |another )?(?:timer|countdown)", t, re.I):
        return {"kind": "timer", "ask": "For how long?"}
    m = CANCEL.fullmatch(t)
    if m:
        return {"kind": "cancel", "what": m["k"].lower().rstrip("s"), "all": bool(m["all"]) or m["k"].lower().endswith("s") and not (m["name"] or m["about"]), "about": _tidy(m["about"] or m["name"] or "")}
    m = CANCEL_WATCH.fullmatch(t)
    if m:
        return {"kind": "cancel", "what": "watch", "all": False, "about": _tidy(m["about"] or "")}
    m = REMIND.fullmatch(t)
    if m:
        w, what = _split(m["rest"], now)
        if w is None:
            return {"kind": "reminder", "text": what, "ask": "When?"} if what else {"kind": "reminder", "text": "", "ask": "Remind you of what, and when?"}
        return {"kind": "reminder", "text": what, **w}
    if re.fullmatch(rf"{_A}(?:an? |the |another )?alarm(?: clock)?", t, re.I):
        return {"kind": "reminder", "alarm": True, "text": "", "ask": "For what time?"}
    m = ALARM.fullmatch(t)
    if m:
        w, what = _split(m["w"], now, early=True)
        return {"kind": "reminder", "alarm": True, "text": what, **w} if w is not None else None
    m = MORE.fullmatch(t)
    if m:
        s = duration(m["s"]) if m["s"] else duration(f"{m['a']} {m['u']}") if m["a"] else duration(m["b"]) if m["b"] else 300 if t.lower().startswith("snooze") else None
        return {"kind": "more", "seconds": s, "about": _tidy(m["name"] or m["name2"] or "")} if s else None
    m = LISTED.fullmatch(t)
    if m:
        return {"kind": "list", "what": (m["k"] or "").lower()}
    m = LEFT.fullmatch(t)
    if m and re.search(r"\b(left|remaining|to go|timer|alarm)\b", t, re.I):
        about = m["name"] or m["name2"] or ""
        if about and not re.search(r"\b(timer|alarm|countdown)\b", t, re.I) and re.match(r"how much\b(?! time)", t, re.I):
            return None
        return {"kind": "left", "about": _tidy(re.sub(r"\btimer\b", "", m["name"] or m["name2"] or "", flags=re.I))}
    m = WATCH.fullmatch(t)
    if m:                                                    # "tell me when X", "tell me when X and then Y"
        x = re.search(rf"[\s,]+(?:and )?then (?P<do>{ORDER}.*)$", m["what"], re.I | re.S)
        q = _watch(m["what"][:x.start()] if x else m["what"])
        return None if q is None else {"kind": "watch", **q, "do": x["do"] if x else "", "ever": bool(m["ever"])}
    m = BEGINS.fullmatch(t)
    if m:                                                    # "when X, tell me", "when X, do Y"
        rest = m["rest"]
        for x in re.finditer(r"[\s,]+", rest):               # an order may hold a word of its own that looks like one
            y = re.fullmatch(rf"(?:and |then )*(?:(?P<told>{TOLD})|(?P<do>{ORDER}.*))", rest[x.end():], re.I | re.S)
            q = _watch(rest[:x.start()]) if y else None
            if q is not None:
                return {"kind": "watch", **q, "do": y["do"] or "", "ever": bool(m["ever"])}
        return None
    # an order for later: "at five, open the report", "every weekday at eight open my mail", "lock the screen in ten minutes"
    words = t.replace(",", " , ").split()
    for n in range(min(len(words) - 1, 14), 0, -1):
        w = _time(" ".join(words[:n]).strip(" ,"), now)
        if w is None:
            continue
        rest = " ".join(words[n:]).replace(" , ", ", ").strip(" ,")
        if re.match(ORDER, rest, re.I) and len(rest.split()) >= 1:
            inner = re.match(r"(?:please )?(?:remind me|tell me|say)\b(?! (?:the|what|how|which|who|if))(?P<w>.*)", rest, re.I)
            return {"kind": "reminder", "text": _tidy(inner["w"]), **w} if inner else {"kind": "job", "do": rest, **w}
        return None
    if re.match(PLAIN, t, re.I):
        for n in range(1, len(words)):
            w = _time(" ".join(words[n:]), now)
            if w is not None:
                return {"kind": "job", "do": " ".join(words[:n]).strip(" ,"), **w}
    return None


def _watch(what: str) -> dict | None:
    what = " ".join(what.split()).strip(" .!?,")
    if DOWNLOAD.fullmatch(what):
        return {"watch": "download"}
    if CHANGES.fullmatch(what):
        return {"watch": "change"}
    m = WORDS[0].fullmatch(what) or WORDS[1].fullmatch(what)
    if m:
        return {"watch": "words", "words": _tidy(m["w"])}
    m = WRITES.fullmatch(what)
    if m:
        who = _tidy(m["who"] or m["who2"] or "")
        if who and _plain(who) not in ("it", "this", "that", "the page", "he", "she", "they", "someone", "somebody", "anyone", "anybody", "the server", "the terminal"):
            return {"watch": "notice", "words": re.sub(r"^(?:the|my) ", "", who, flags=re.I)}
        return {"watch": "notice", "words": ""} if _plain(who) in ("someone", "somebody", "anyone", "anybody") else None
    if COMMAND.fullmatch(what):
        return {"watch": "command"}
    m = WORDS[2].fullmatch(what)
    if m and _plain(m["w"]) not in ("it", "this", "that", "something", "anything", "he", "she", "someone", "everything", "nothing"):
        return {"watch": "words", "words": _tidy(m["w"])}
    return None


# ---------- how it is said ----------
def spoken(seconds: float) -> str:
    """90 -> "1 minute 30 seconds"."""
    s = int(round(seconds))
    out = []
    for name, size in (("day", 86400), ("hour", 3600), ("minute", 60), ("second", 1)):
        n, s = divmod(s, size)
        if n and len(out) < 2:
            out.append(f"{n} {name}{'' if n == 1 else 's'}")
    return " ".join(out) or "less than a second"


def at_words(due: float, now: float | None = None) -> str:
    """ "at 17:00", "tomorrow at 09:00", "on Friday at 09:00", "on 3 January at 09:00"."""
    d, n = datetime.fromtimestamp(due), datetime.fromtimestamp(time.time() if now is None else now)
    days = (d.date() - n.date()).days
    clock = f"at {d:%H:%M}"
    return clock if days == 0 else f"tomorrow {clock}" if days == 1 else f"on {d:%A} {clock}" if 1 < days < 7 else f"on {d.day} {d:%B} {clock}"


def every_words(rule: dict) -> str:
    if "seconds" in rule:
        s = spoken(rule["seconds"])
        return "every " + re.sub(r"^1 ", "", s)
    days = rule["days"]
    names = [d.capitalize() for d in DAYS]
    step = rule.get("step", 1)
    who = f"every {step // 7} weeks on {names[days[0]]}" if step > 1 and len(days) == 1 else "every other day" if rule.get("step") == 2 else f"every {rule['step']} days" if rule.get("step", 1) > 1 else "every day" if len(days) == 7 else "every weekday" if days == [0, 1, 2, 3, 4] else \
        "every weekend day" if days == [5, 6] else "every " + " and ".join(names[d] for d in days)
    return f"{who} at {rule['at'][0]:02d}:{rule['at'][1]:02d}"


def for_you(text: str) -> str:
    """The user's own words, said back: "call my mother" -> "call your mother"."""
    swap = {"my": "your", "i": "you", "me": "you", "mine": "yours", "i'm": "you're", "i’m": "you’re", "i've": "you've", "i’ve": "you’ve", "i'll": "you'll", "i’ll": "you’ll", "am": "are", "myself": "yourself"}
    return re.sub(r"[\w'’]+", lambda m: swap.get(m.group(0).lower(), m.group(0)), text or "")


class Later:
    """The list. tick() is called by the session's own loop, many times a second, and costs nothing until something is due.

    eyes: what the session lends it to look at the computer, as {"words": f(window) -> str | None, "window": f() -> dict | None, "command": f(window) -> str | None,
    "running": f(token) -> bool, "notices": f(on_notice)}. Without one of them that kind of waiting is not offered."""

    LOOK = 2.5          # seconds between two looks at a window

    def __init__(self, path: Path, downloads: Path | None = None, eyes: dict | None = None, clock=time.time):
        self.path, self.downloads, self.eyes, self.clock = Path(path), downloads, eyes or {}, clock
        self.items: list[dict] = []
        self.missed: list[dict] = []
        self.rang: dict | None = None         # the last one that came due, for "snooze"
        self.pending: dict | None = None      # a wish without its time: the next words may say it
        self._looked = 0.0
        self._notices, self._listening = [], False
        self._lock = threading.Lock()
        self._load()

    # ---------- the list on disk ----------
    def _load(self):
        try:
            self.items = [i for i in json.loads(self.path.read_text(encoding="utf-8")) if self._sound(i)]
        except (OSError, ValueError, TypeError):
            self.items = []
        now, keep = self.clock(), []
        for i in self.items:
            if i["kind"] == "watch":
                continue                      # what it watched belongs to a session that is over
            if i.get("due", 0) <= now:
                if i.get("every"):
                    if now - i["due"] > 60 and i["kind"] == "reminder":
                        self.missed.append(dict(i))
                    i["due"] = following(i["every"], now)
                else:
                    self.missed.append(i)
                    continue
            keep.append(i)
        if len(keep) != len(self.items) or self.missed:
            self.items = keep
            self._save()
        self.items = keep

    def _sound(self, i) -> bool:
        """An entry of the file that can be used; a damaged one must not keep OpenView from starting."""
        try:
            if not (i["id"] and i["kind"] in ("timer", "reminder", "job") and isinstance(i.get("text", ""), str)):
                return False
            datetime.fromtimestamp(i["due"])
            if i["kind"] == "timer":
                spoken(i["seconds"])
            if i.get("every"):
                every_words(i["every"])
                following(i["every"], self.clock())
            return True
        except Exception:  # noqa: BLE001
            return False

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps([i for i in self.items if i["kind"] != "watch"], ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass

    def _add(self, i: dict) -> dict:
        i = {"id": f"{int(self.clock() * 1000):x}{len(self.items)}", "set": self.clock(), **i}
        self.items.append(i)
        self._save()
        return i

    def drop(self, i: dict):
        self.items = [x for x in self.items if x["id"] != i["id"]]
        self._save()

    # ---------- asking for something ----------
    def answer(self, text: str) -> str | None:
        """What to say to these words, if they are about the list; None: they are not, and somebody else must take them."""
        now = self.clock()
        q = parse(text, now)
        if self.pending is not None:
            old, self.pending = self.pending, None
            if now - old["at"] < 60 and (q is None or q["kind"] == "job"):
                q = self._completed(old, text, now) or q
        if q is None:
            return None
        return getattr(self, "_do_" + q["kind"])(q, now)

    def _completed(self, old: dict, text: str, now: float) -> dict | None:
        """ "Remind me to call the bank." - "When?" - "At five." """
        t = text.strip(" .!?")
        if old["kind"] == "timer":
            s = duration(re.sub(r"^(?:for|of) ", "", t.lower()))
            return {"kind": "timer", "seconds": s, "name": ""} if s else None
        w, what = _split(re.sub(r"^for ", "", t, flags=re.I), now, early=bool(old.get("alarm")))
        if w is None or what and old.get("text"):
            return None
        what = old.get("text") or what
        return {**old, "text": what, "ask": "", **w}

    def _wait_for(self, q: dict, now: float) -> str:
        self.pending = {**q, "at": now}
        return q["ask"]

    def _do_timer(self, q: dict, now: float) -> str:
        if q.get("ask"):
            return self._wait_for(q, now)
        self._add({"kind": "timer", "due": now + q["seconds"], "seconds": q["seconds"], "text": q["name"]})
        return f"{spoken(q['seconds'])}{', ' + for_you(q['name']) if q['name'] else ''}. Starting now."

    def _do_reminder(self, q: dict, now: float) -> str:
        if q.get("ask"):
            return self._wait_for(q, now)
        i = self._add({"kind": "reminder", "due": q["due"], "every": q.get("every"), "text": q["text"], "alarm": bool(q.get("alarm"))})
        at = every_words(i["every"]) if i["every"] else at_words(i["due"], now) if not q.get("in") or q["in"] > 3600 else f"in {spoken(q['in'])}"
        if i["alarm"]:
            return f"I will wake you {at}." + self._must_run()
        return f"I will remind you {at}{': ' + for_you(i['text']) if i['text'] else ''}." + self._must_run()

    @staticmethod
    def _must_run() -> str:
        return ""

    def _do_job(self, q: dict, now: float) -> str:
        i = self._add({"kind": "job", "due": q["due"], "every": q.get("every"), "text": q["do"]})
        at = every_words(i["every"]) if i["every"] else at_words(i["due"], now) if not q.get("in") or q["in"] > 3600 else f"in {spoken(q['in'])}"
        return f"Planned {at}: {for_you(i['text'])}."

    def _do_watch(self, q: dict, now: float) -> str | None:
        kind, i = q["watch"], {"kind": "watch", "watch": q["watch"], "words": q.get("words", ""), "do": q.get("do", ""), "ever": q.get("ever", False)}
        then = f"I will tell you when {{}}{', and then: ' + for_you(i['do']) if i['do'] else ''}."
        if kind == "download":
            going = self._downloads()
            if not going:
                return "I see no download going on in your Downloads folder."
            self._add({**i, "files": going})
            return then.format("the download is done" if len(going) == 1 else f"the {len(going)} downloads are done")
        if kind == "notice":
            if "notices" not in self.eyes or not self._listen():
                return None
            self._add(i)
            return then.format(f"a notification mentions {i['words']}" if i["words"] else "a notification comes")
        win = self.eyes["window"]() if "window" in self.eyes else None
        if win is None:
            return None
        if kind == "command":
            job = self.eyes["command"](win) if "command" in self.eyes else None
            if job is None:
                return None
            self._add({**i, "job": job})
            return then.format(f"{job['name']} is done")
        if "words" not in self.eyes:
            return None
        text = self.eyes["words"](win)
        if text is None:
            return None
        name = win.get("name") or win.get("title") or "this window"
        if kind == "words":
            if _plain(i["words"]) in _plain(text):
                return f"It already says “{i['words']}”."
            self._add({**i, "window": win.get("id"), "name": name})
            return then.format(f"{name} says “{i['words']}”") + " Keep it open."
        self._add({**i, "window": win.get("id"), "name": name, "before": text})
        return then.format(f"something changes in {name}") + " Keep it open."

    def _about(self, about: str, kinds) -> list[dict]:
        want = [w for w in _plain(about).split() if w not in ("the", "my", "a", "an", "to", "about", "for", "at", "minute", "minutes", "hour", "hours")]
        have = [i for i in self.items if i["kind"] in kinds]
        if not _plain(about):
            return have
        def told(i):
            return _plain(" ".join([i.get("text", ""), i.get("words", ""), i.get("name", ""), i.get("watch", ""), spoken(i["seconds"]) if i.get("seconds") else "",
                                    at_words(i["due"], self.clock()) if i.get("due") else "", every_words(i["every"]) if i.get("every") else ""]))
        s = duration(re.sub(r"[ -](?:timer|one)$", "", about.lower()))
        if s:
            return [i for i in have if i.get("seconds") == s]
        w = when("at " + about if re.match(r"\d|" + _HOUR, about, re.I) else about, self.clock())
        if w is not None and not w.get("in"):
            hit = [i for i in have if i.get("due") and datetime.fromtimestamp(i["due"]).strftime("%H:%M") == datetime.fromtimestamp(w["due"]).strftime("%H:%M")]
            if hit:
                return hit
        return [i for i in have if want and all(x in told(i).split() or any(y.startswith(x) for y in told(i).split()) for x in want)]

    KINDS = {"timer": ("timer",), "countdown": ("timer",), "alarm": ("reminder",), "reminder": ("reminder", "job"), "watch": ("watch",), "plan": ("job", "reminder"), "job": ("job",)}

    def _do_cancel(self, q: dict, now: float) -> str | None:
        kinds = self.KINDS[q["what"]]
        hit = self._about(q["about"], kinds)
        if q["what"] == "alarm":
            hit = [i for i in hit if i.get("alarm")]
        if self.rang is not None and self.rang.get("ringing") and self.rang["kind"] in kinds:
            self.hush()
            if not hit:
                return "Okay."
        if not hit:
            if q["what"] == "watch":
                return "I am not waiting for anything." if not q["about"] else None
            return f"There is no such {q['what']}." if q["about"] else f"No {q['what']} is set."
        if len(hit) > 1 and not q["all"]:
            return f"There are {len(hit)}: " + "; ".join(self.line(i) for i in hit[:5]) + ". Which one?"
        for i in hit:
            self.drop(i)
        return f"Cancelled: {self.line(hit[0])}." if len(hit) == 1 else f"Cancelled all {len(hit)}."

    def _do_left(self, q: dict, now: float) -> str | None:
        hit = sorted(self._about(q["about"], ("timer",)) or (self._about(q["about"], ("reminder",)) if q["about"] else []), key=lambda i: i["due"])
        if not hit:
            return None if not self.items else "No timer is running."
        return ". ".join((f"{i['text'].capitalize()}: " if i.get("text") else "") + f"{spoken(i['due'] - now)} left" for i in hit[:4]) + "."

    def _do_list(self, q: dict, now: float) -> str:
        kinds = self.KINDS.get(q["what"], ("timer", "reminder", "job", "watch"))
        have = sorted((i for i in self.items if i["kind"] in kinds and (q["what"] != "alarm" or i.get("alarm"))), key=lambda i: i.get("due", 0))
        if not have:
            return f"No {q['what'] or 'timer or reminder'} is set." if q["what"] not in ("plan", "job", "") else "Nothing is planned."
        return f"{len(have)}: " + "; ".join(self.line(i) for i in have[:8]) + ("; and more." if len(have) > 8 else ".")

    def _do_more(self, q: dict, now: float) -> str | None:
        hit = self._about(q["about"], ("timer",))
        if self.rang is not None and now - self.rang["rang"] < 600 and (self.rang.get("ringing") or not hit):
            i = self.rang
            self.hush()
            self._add({"kind": i["kind"], "due": now + q["seconds"], "seconds": q["seconds"], "text": i.get("text", ""), "alarm": i.get("alarm", False), "every": None})
            self.rang = None
            return f"Again in {spoken(q['seconds'])}."
        if len(hit) != 1:
            return None if not hit else "Which timer? " + "; ".join(self.line(i) for i in hit[:4]) + "."
        hit[0]["due"] += q["seconds"]
        hit[0]["seconds"] += q["seconds"]
        self._save()
        return f"{spoken(hit[0]['due'] - now)} now."

    def line(self, i: dict) -> str:
        """One entry in a few words."""
        now, text = self.clock(), for_you(i.get("text", ""))
        if i["kind"] == "timer":
            return f"{text + ' timer' if text else 'timer'}, {spoken(max(1, i['due'] - now))} left"
        if i["kind"] == "watch":
            return {"download": "the download", "command": i.get("job", {}).get("name", "the command"), "notice": f"a notification{' with ' + i['words'] if i['words'] else ''}",
                    "words": f"“{i['words']}” in {i.get('name', 'the window')}", "change": f"a change in {i.get('name', 'the window')}"}[i["watch"]]
        at = every_words(i["every"]) if i.get("every") else at_words(i["due"], now)
        return f"{at}{': ' + text if text else ', alarm' if i.get('alarm') else ''}"

    def missed_line(self, i: dict) -> str:
        at, text = at_words(i.get("due", 0), self.clock()), for_you(i.get("text", ""))
        if datetime.fromtimestamp(i.get("due", 0)).date() < datetime.fromtimestamp(self.clock()).date():
            d = datetime.fromtimestamp(i["due"])
            at = f"{d.day} {d:%B} at {d:%H:%M}"
        return f"{text or ('an alarm' if i.get('alarm') else 'a timer' if i['kind'] == 'timer' else 'a reminder')} ({at})"

    # ---------- the clock ----------
    def next_timer(self) -> dict | None:
        """The timer that ends first, for the clock on the island."""
        return min((i for i in self.items if i["kind"] == "timer"), key=lambda i: i["due"], default=None)

    def hush(self) -> bool:
        """The user has heard it."""
        was = self.rang is not None and bool(self.rang.get("ringing"))
        if self.rang is not None:
            self.rang["ringing"] = 0
        return was

    def tick(self, may_look: bool = True) -> list[dict]:
        """What is due now, as {"item", "say", "do", "again"}. may_look: nothing else reads the windows at this moment."""
        now, out = self.clock(), []
        for i in list(self.items):
            if i["kind"] == "watch" or i["due"] > now:
                continue
            if i.get("every"):
                i["every"]["last"] = i["due"]
                i["due"] = following(i["every"], now)
                self._save()
            else:
                self.drop(i)
            text = for_you(i.get("text", ""))
            if i["kind"] == "job":
                out.append({"item": i, "say": f"It is time: {text}.", "do": i["text"], "again": False})
                continue
            say = (f"Your {text + ' ' if text else ''}timer is done." if text else f"Your {re.sub(r'(\d+) (day|hour|minute|second)s?', r'\1-\2', spoken(i['seconds']))} timer is done.") if i["kind"] == "timer" else \
                (f"Good morning. It is {datetime.fromtimestamp(now):%H:%M}." + (f" {text[:1].upper()}{text[1:]}." if text else "")) if i.get("alarm") else f"Reminder: {text or 'you asked me to remind you now'}."
            self.rang = {**i, "rang": now, "say": say, "ringing": 5 if i.get("alarm") else 1, "next": now + (45 if i.get("alarm") else 30)}
            out.append({"item": i, "say": say, "do": "", "again": False})
        r = self.rang
        if r is not None and r.get("ringing") and now >= r["next"] and not out:         # not heard, perhaps: once more (an alarm: five times)
            r["ringing"] -= 1
            r["next"] = now + 45
            out.append({"item": r, "say": r["say"], "do": "", "again": True})
        with self._lock:
            notes, self._notices = self._notices, []
        for i in [i for i in self.items if i["kind"] == "watch" and i["watch"] == "notice"]:
            hit = next((n for n in notes if not i["words"] or i["words"].lower() in n.lower()), None)
            if hit is not None:
                out.append(self._seen(i, f"{hit}."))
        if now - self._looked >= self.LOOK and any(i["kind"] == "watch" and i["watch"] != "notice" for i in self.items):
            self._looked = now
            for i in [i for i in self.items if i["kind"] == "watch"]:
                if i["watch"] == "download":
                    say = self._download_over(i)
                elif i["watch"] == "command":
                    say = None if self.eyes["running"](i["job"]) else f"{i['job']['name']} is done."
                elif i["watch"] in ("words", "change") and may_look:
                    say = self._read(i)
                else:
                    say = None
                if say:
                    out.append(self._seen(i, say))
        return out

    def _seen(self, i: dict, say: str) -> dict:
        if not (i.get("ever") and i["watch"] == "notice"):
            self.drop(i)
        if not say:
            say = "Now."
        return {"item": i, "say": say[:1].upper() + say[1:], "do": i.get("do", ""), "again": False}

    # ---------- looking ----------
    HALF = (".part", ".crdownload", ".download", ".opdownload", ".partial")

    def _downloads(self) -> dict[str, float]:
        """Files that are still coming: name -> size."""
        out = {}
        try:
            with os.scandir(self.downloads or "") as it:
                for e in it:
                    if e.name.lower().endswith(self.HALF) and e.is_file():
                        out[e.name] = e.stat().st_size
        except OSError:
            pass
        return out

    def _download_over(self, i: dict) -> str | None:
        now_ = self._downloads()
        if any(n in now_ for n in i["files"]):
            return None
        done, new = [], None
        for n in i["files"]:
            f = Path(self.downloads) / n.rsplit(".", 1)[0]
            if f.exists():
                done.append(f.name)
        try:                                  # Chrome and Firefox give the half file a name of its own ("Unconfirmed 123.crdownload")
            new = max((e for e in os.scandir(self.downloads) if e.is_file() and e.stat().st_ctime >= i["set"] - 5 and not e.name.lower().endswith(self.HALF)), key=lambda e: e.stat().st_ctime, default=None)
        except OSError:
            pass
        if done or new is not None:
            return f"The download is done: {done[0] if len(done) == 1 or done and new is None else new.name if new is not None else ', '.join(done[:3])}."
        return "The download is gone, but I see no finished file. It may have been cancelled."

    def _read(self, i: dict) -> str | None:
        text = self.eyes["words"]({"id": i["window"]})
        if text is None:
            i["lost"] = i.get("lost", 0) + 1
            # not readable for half a minute, although nothing else is going on: the window was closed
            return f"I can no longer read {i['name']}, so I stopped waiting." if i["lost"] * self.LOOK > 30 and not self.eyes.get("open", lambda w: False)(i["window"]) else None
        i["lost"] = 0
        if i["watch"] == "words":
            return f"{i['name']} now says “{i['words']}”." if _plain(i["words"]) in _plain(text) else None
        return f"Something changed in {i['name']}: {what_is_new(i['before'], text)}." if _plain(text) != _plain(i["before"]) else None

    def _listen(self) -> bool:
        if not self._listening:
            self._listening = bool(self.eyes["notices"](self.noticed))
        return self._listening

    def noticed(self, text: str):
        with self._lock:
            self._notices.append(text)


def what_is_new(before: str, now: str) -> str:
    """The first line that was not there before, in a few words."""
    old = {_plain(x) for x in before.splitlines()}
    line = next((x.strip() for x in now.splitlines() if _plain(x) and _plain(x) not in old), "")
    return f"“{line[:80]}{'…' if len(line) > 80 else ''}”" if line else "something is gone from it"
