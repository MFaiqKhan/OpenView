"""What many changes have in common, and the one that does not fit.

Who takes forty lines out or fills three hundred cells makes one slip, and nobody finds it in a list of forty. A program does: it looks for the simplest description that
fits nearly all of them ("they hold '(done)'", "column D says cancelled", "each is 1.1 times what it was"), and names those that do not fit, and those that would fit and
were left alone. No model is asked, and only what was counted is said."""
from __future__ import annotations

import re
from collections import Counter

MOST = 0.75              # so many of them have to fit, or it is no description of them


def _allowed(n: int) -> int:
    """How many exceptions a description may have. A few changes have a word in common by chance: then it must fit exactly."""
    return -1 if n < 3 else 0 if n < 5 else max(1, n // 5)


def common(chosen: list[frozenset], others: list[frozenset]) -> tuple | None:
    """The feature that tells the chosen ones from the others best: (feature, numbers of the chosen that lack it, numbers of the others that have it as well)."""
    n, count = len(chosen), Counter(f for some in chosen for f in some)
    if _allowed(n) < 0:
        return None
    there = Counter(f for some in others for f in some if f in count)
    wrong = {f: n - k + there[f] for f, k in count.items() if k >= MOST * n}
    if not wrong or min(wrong.values()) > _allowed(n):
        return None
    f = min(wrong, key=lambda f: (wrong[f], -len(str(f)), str(f)))
    return f, [i for i, some in enumerate(chosen) if f not in some], [i for i, some in enumerate(others) if f in some]


def words(line: str) -> frozenset:
    """What can tell one line from another: its words, once with the signs around them, and the sign it begins with."""
    t = line.strip()
    if not t:
        return frozenset([("empty", "")])
    begin = [("begin", t[0])] if not t[0].isalnum() and not t[0].isspace() else []
    return frozenset([*(("word", w) for w in {*t.split(), *re.findall(r"\w+", t)}), *begin])


def amount(t: str) -> float | None:
    """A number, or a day (2026-03-05) as one."""
    t = t.strip().removesuffix("%")
    if re.fullmatch(r"\d{4}-\d\d-\d\d", t):
        return float(t.replace("-", ""))
    return float(t) if re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", t) else None


def shape(t: str) -> str:
    """How a date, a time, a code or a price is written: '31/12/2022' and '1/3/2024' are 0/0/0, 'ABC123-02' is a0-0. Every plain number is "number". "" for mere words."""
    if amount(t := t.strip()) is not None and not re.fullmatch(r"\d{4}-\d\d-\d\d", t):
        return "number"
    return re.sub(r"\d+", "0", re.sub(r"[^\W\d_]+", "a", t)) if re.search(r"\d", t) else ""


def edge(chosen: list[float | None], others: list[float | None]) -> tuple | None:
    """Do the chosen ones lie on one side of a limit? ("at least" or "at most", the limit, numbers of the chosen on the wrong side, numbers of the others on the right one)."""
    n = len(chosen)
    if _allowed(n) < 0 or sum(x is None for x in chosen) > _allowed(n) or sum(x is not None for x in others) < 3:
        return None
    best = None
    for how, sign in (("at least", 1), ("at most", -1)):
        some = sorted([(sign * x, True) for x in chosen if x is not None] + [(sign * x, False) for x in others if x is not None], reverse=True)
        inside, outside = 0, 0
        for k, (x, mine) in enumerate(some):
            inside, outside = inside + mine, outside + (not mine)
            if mine and (k + 1 == len(some) or some[k + 1][0] != x):              # the limit lies right behind this value
                wrong = n - inside + outside
                if best is None or wrong < best[0]:
                    best = wrong, how, sign * x
    if best is None or best[0] > _allowed(n):
        return None
    _, how, limit = best
    fits = lambda x: x is not None and (x >= limit if how == "at least" else x <= limit)  # noqa: E731
    return how, limit, [i for i, x in enumerate(chosen) if not fits(x)], [i for i, x in enumerate(others) if fits(x)]


def reckoned(pairs: list[tuple[float, float]]) -> tuple | None:
    """Numbers before and now: was the same done to (nearly) all of them? ("times" or "plus", how much, numbers of those where it was not)."""
    n = len(pairs)
    if n < 4 or len({x for x, _ in pairs}) < 3:
        return None
    best = None
    near = lambda x, y: abs(x - y) <= max(0.00501, 1e-4 * abs(y))  # noqa: E731      a price is rounded to cents
    ratios = sorted(y / x for x, y in pairs if x)
    if ratios:
        mid = ratios[len(ratios) // 2]
        for f in dict.fromkeys((round(mid, 2), round(mid, 3), mid)):
            odd = [i for i, (x, y) in enumerate(pairs) if not near(x * f, y)]
            if f and f != 1 and (best is None or len(odd) < len(best[2])):
                best = "times", f, odd
    d = sorted(y - x for x, y in pairs)[n // 2]
    odd = [i for i, (x, y) in enumerate(pairs) if abs(x + d - y) > 1e-6 * max(1, abs(y))]
    if d and (best is None or len(odd) < len(best[2])):
        best = "plus", d, odd
    return best if best is not None and len(best[2]) <= _allowed(n) else None


def _close(t: str, x: float, v: float) -> bool:
    """Is the number x, written down as t, the calculated value v? 75.19 is 1.1 times 68.35, rounded to cents."""
    places = len(t.partition(".")[2]) if "e" not in t.lower() else 9
    return abs(x - v) <= (0.5000001 * 10 ** -places if places < 7 else 0) + 1e-6 * abs(v)


def follows(target: list[str], cols: dict[int, list[str]]) -> tuple | None:
    """The values of one column, and the other columns of the same rows: how does (nearly) each of them come about? (how, the columns it needs, {number of a value
    that does not fit: what would}). how: "same", "join" (then a sign between them as well), "*", "+", "-", "/", "times", "plus" (a fixed number), "above" (the
    value above it and this column)."""
    n = len(target)
    if n < 5 or len(set(target)) < 3:
        return None
    best: tuple | None = None

    def better(how, need, wrong):
        nonlocal best
        if len(wrong) <= _allowed(n) and (best is None or len(wrong) < len(best[2])):
            best = how, need, wrong
    sample = range(0, n, max(1, n // 40))
    enough = lambda fits: sum(bool(fits(i)) for i in sample) >= 0.6 * len(sample)  # noqa: E731       a quick look, before all of them are counted
    for c, some in cols.items():
        if enough(lambda i: some[i] == target[i]):  # noqa: B023
            better("same", (c,), {i: some[i] for i in range(n) if some[i] != target[i]})
    if best is not None and not best[2]:
        return best
    full = [c for c, some in cols.items() if sum(1 for i in sample if some[i]) >= 0.6 * len(sample)]
    near = sorted(full, key=lambda c: (c not in full[:12], c))[:12]
    for c in near:
        for d in near:
            if c == d or not enough(lambda i: cols[c][i] and cols[d][i] and target[i].startswith(cols[c][i]) and target[i].endswith(cols[d][i]) and len(target[i]) >= len(cols[c][i]) + len(cols[d][i])):  # noqa: B023
                continue
            signs = Counter(target[i][len(cols[c][i]):len(target[i]) - len(cols[d][i])] for i in sample if target[i].startswith(cols[c][i]) and target[i].endswith(cols[d][i]))
            sign = signs.most_common(1)[0][0]
            if len(sign) <= 3:
                better("join", (c, d, sign), {i: f"{cols[c][i]}{sign}{cols[d][i]}" for i in range(n) if target[i] != f"{cols[c][i]}{sign}{cols[d][i]}"})
    show = lambda v: f"{v:.10g}"  # noqa: E731
    known: dict[int, dict[int, float | None]] = {}

    def num(c, i):                               # only the numbers that are needed: a large table has a quarter of a million cells
        some = known.setdefault(c, {})
        if i not in some:
            t = target[i] if c < 0 else cols[c][i]
            some[i] = None if t[4:5] == "-" and re.fullmatch(r"\d{4}-\d\d-\d\d", t) else amount(t)
        return some[i]
    if not enough(lambda i: num(-1, i) is not None):
        return best
    nums = [c for c in near if enough(lambda i: num(c, i) is not None)]  # noqa: B023

    def tried(how, need, calc):
        fits = lambda i: (x := num(-1, i)) is not None and (v := calc(i)) is not None and _close(target[i], x, v)  # noqa: E731
        if enough(fits):
            digits = max(len(t.partition(".")[2]) for t in target)
            better(how, need, {i: "" if (v := calc(i)) is None else show(round(v, digits)) for i in range(n) if not fits(i)})
    for c in nums:
        for d in nums:
            both = lambda f: lambda i: f(x, y) if (x := num(c, i)) is not None and (y := num(d, i)) is not None else None  # noqa: E731, B023
            if c < d:
                tried("*", (c, d), both(lambda x, y: x * y))
                tried("+", (c, d), both(lambda x, y: x + y))
            if c != d:
                tried("-", (c, d), both(lambda x, y: x - y))
                tried("/", (c, d), both(lambda x, y: x / y if y else None))
        tried("above", (c,), lambda i: num(c, i) if not i else None if num(c, i) is None or num(-1, i - 1) is None else num(-1, i - 1) + num(c, i))  # noqa: B023
        if not reckoned([x for i in sample if None not in (x := (num(c, i), num(-1, i)))]):
            continue
        pairs = [(num(c, i), num(-1, i)) for i in range(n)]
        if not any(None in x for x in pairs) and (how := reckoned(pairs)):
            better(how[0], (c, how[1]), {i: show(round(pairs[i][0] * how[1] if how[0] == "times" else pairs[i][0] + how[1], 2)) for i in how[2]})
    return best
