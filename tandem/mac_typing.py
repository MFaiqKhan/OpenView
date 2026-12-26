"""Typing into a field of a Mac program so that every letter gets there.

A slow Mac loses letters, mostly the first one, while the field is still getting ready. So the first letter has to show in the field
before the others follow, and at the end the field is looked at once more. A password field shows only dots, but it shows how many.
Only fields of one line that belong to the program itself: a terminal may hide what is typed, and a page tells late what it holds.

No part of macOS is used here, so it is tested without a Mac."""
from __future__ import annotations

import time
from typing import Any, NamedTuple

LONG = 200           # longer texts are looked at by the one who types them


class Field(NamedTuple):
    el: Any          # which field it is
    value: str
    at: tuple | None = None          # (where the cursor is, how much is selected)
    secret: bool = False

    @property
    def fresh(self) -> bool:
        """What is typed now is all it will hold: it is empty, or everything in it is selected."""
        return not self.value or self.at == (0, len(self.value.encode("utf-16-le", "surrogatepass")) // 2)


def _until(true, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while not true():
        if time.monotonic() >= end:
            return False
        time.sleep(0.015)
    return True


def part_of(some: str, text: str) -> bool:
    """These are the letters of the text in their order, and some are missing."""
    rest = iter(text)
    return len(some) < len(text) and all(c in rest for c in some)


def wrong(now: Field | None, text: str) -> bool:
    """Letters are missing, or the first one is there twice. Anything else a field does with a text is its own business."""
    if now is None:
        return False
    if now.secret:
        n = len(now.value)
        return n < len(text) or n == len(text) + 1
    v = now.value
    return v != text and (part_of(v, text) or v[:2] == 2 * text[0] and (v[1:] == text or part_of(v[1:], text)))      # (or twice, and the others are not here yet)


def put(text: str, look, one, select_all, back, hold=None, delay: float = 0.004, most: float = 1.2) -> int:
    """look() is the Field that gets the keys now, or None if it is none of these; one(c) types a character, back() takes one away.
    hold() True ends the typing. How many characters were typed."""
    if not text:
        return 0
    stop = hold or (lambda: False)
    if stop():
        return 0
    was = look()
    if was is not None or text[0] not in "\n\t":          # a click or a shortcut may still be on its way to it
        time.sleep(0.03)
        was = look()

    def first(c: str, was: Field, before: int):
        t0 = time.monotonic()

        def there():
            now = look()
            if now is None:
                return True
            if now.el != was.el:                          # the keyboard has only just got to its field
                return bool(now.value)
            return (now.value, now.at) != (was.value, was.at)
        if _until(there, most) or stop():
            return
        one(c)
        t1 = time.monotonic()
        end, came = t1 + most / 2, None
        while True:
            t, now = time.monotonic(), look()             # (once more after the end, too: this computer may have stood still until then)
            n = len(now.value) - before if now is not None else 0
            if n == 2:
                return back()                             # the first one was only late
            if n == 1 and came is None:                   # is this the first one, late, or the second? If the first one took so long, the second one will, too
                came = t - t0
                end = max(end, t1 + 1.3 * came + 0.05)
            if t >= end:
                return
            time.sleep(0.015)

    def settled() -> bool:
        """Is it all there? The field is given time until it holds the text, or has not changed for a while."""
        end, last, since = time.monotonic() + 2 * most, None, 0.0
        while (t := time.monotonic()) < end:
            now = look()
            if now is None or not now.secret and now.value == text or now.secret and len(now.value) == len(text):
                return True
            if last is None or now.value != last:
                last, since = now.value, t
            elif t - since > most / 2:
                break
            time.sleep(0.015)
        return not wrong(look(), text)

    def run(was: Field | None, anew: bool = False) -> int:
        for n, c in enumerate(text):
            if stop():
                return n
            one(c)
            if n == 0 and was is not None and c not in "\n\t":
                first(c, was, 0 if anew or was.fresh else len(was.value))       # anew: all of it is selected, even if that does not show yet
            time.sleep(delay or 0.001)
        return len(text)
    n = run(was)
    if n < len(text) or was is None or not was.fresh or len(text) > LONG or "\n" in text or "\t" in text:
        return n
    for _ in range(2):
        if settled() or stop():
            break
        select_all()
        time.sleep(0.05)
        if (n := run(look(), True)) < len(text):
            break
    return n
