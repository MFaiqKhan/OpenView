"""The one change that does not fit (odd.py): what is said must be true, and by chance nothing may be found."""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tandem.odd import amount, common, edge, reckoned, words  # noqa: E402

W = lambda some: [words(x) for x in some]  # noqa: E731


class CommonTest(unittest.TestCase):
    GONE, LEFT = ["9:00 Ann: tea (done)", "9:30 Bob: map (done)", "10:00 Ann: keys (done)", "11:00 Cid: hall (done)", "12:00 Dan: cups (done)"], ["9:15 Ann: lamp", "9:45 Eva: tea", "13:00 Bob: chairs"]

    def test_what_they_have_in_common(self):
        self.assertEqual(common(W(self.GONE), W(self.LEFT)), (("word", "(done)"), [], []))
        self.assertEqual(common(W([*self.GONE, "13:15 Eva: poster"]), W(self.LEFT)), (("word", "(done)"), [5], []))
        self.assertEqual(common(W(self.GONE), W([*self.LEFT, "14:00 Fay: salad (done)"])), (("word", "(done)"), [], [3]))
        self.assertEqual(common(W(["# a", "#b", "# c d", "#e"]), W(["f", "g # h"])), (("begin", "#"), [], []))
        self.assertEqual(common(W(["", " ", "", ""]), W(["a", "b"])), (("empty", ""), [], []))

    def test_nothing_in_common(self):
        self.assertIsNone(common(W(["a b", "c d", "e f", "g h"]), W(["i", "j"])))
        self.assertIsNone(common(W(["a b", "a c"]), W(["i", "j"])), "two lines have a word in common by chance")
        self.assertIsNone(common(W(["a b", "a c", "a d", "d e"]), W(["i", "j"])), "four with an exception, too")
        self.assertIsNone(common(W(["the b", "the c", "the d", "the e"]), W(["the i", "the j", "k"])))
        self.assertIsNone(common([], W(["a"])))

    def test_by_chance_it_finds_little(self):
        """Lines picked at random, as if GOAL had named them by their numbers: a description with an exception would send somebody after a mistake that is none."""
        r, false = random.Random(4), 0
        who, job = "Ann Bob Cid Dan Eva Fay Gus Hal".split(), "tea map keys hall cups lamp chairs poster salad bread doors plants".split()
        for _ in range(600):
            some = [f"{r.randint(8, 18)}:{r.choice(('00', '30'))} {r.choice(who)}: {r.choice(job)}" for _ in range(r.randint(12, 40))]
            pick = set(r.sample(range(len(some)), r.randint(3, 8)))
            got = common([words(x) for i, x in enumerate(some) if i in pick], [words(x) for i, x in enumerate(some) if i not in pick])
            false += bool(got and (got[1] or got[2]))
        self.assertLess(false, 3)                      # under 1 in 200


class NumbersTest(unittest.TestCase):
    def test_a_limit(self):
        self.assertEqual(edge([60, 75, 99, 61], [59, 12, 40, 3]), ("at least", 60, [], []))
        self.assertEqual(edge([5, 9, 2, 1], [59, 12, 40, 30]), ("at most", 9, [], []))
        self.assertEqual(edge([60, 75, 99, 61, 40], [59, 12, 41, 3]), ("at least", 60, [4], []))
        self.assertEqual(edge([60, 75, 99, 61, 62], [59, 12, 80, 3]), ("at least", 60, [], [2]))
        self.assertIsNone(edge([60, 75, 99, 61], [59, 12, 80, 3]), "four with an exception")
        self.assertEqual(edge([60, 75, None, 99, 61], [59, 12, None, 3, 7]), ("at least", 60, [2], []))
        for a, b in (([60, 3, 99, 61], [59, 12, 80, 70]), ([1, 2], [5, 6, 7]), ([1, 2, 3], [None, None, 9]), ([], [])):
            self.assertIsNone(edge(a, b))

    def test_the_same_sum_for_all(self):
        r = random.Random(8)
        for _ in range(300):
            old = [r.randint(150, 9900) / 100 for _ in range(r.randint(6, 40))]
            f, k = r.choice((1.05, 1.1, 1.2, 0.9, 1.19, 2)), r.randrange(len(old))
            new = [round(x * f, 2) for x in old]
            self.assertEqual(reckoned(list(zip(old, new))), ("times", f, []))
            odd = list(new)
            odd[k] = round(new[k] * f, 2)
            if abs(odd[k] - new[k]) > 0.05:
                self.assertEqual(reckoned(list(zip(old, odd))), ("times", f, [k]), "one was raised twice")
            self.assertEqual(reckoned([(x, x + 5) for x in old])[:1] + reckoned([(x, x + 5) for x in old])[2:], ("plus", []))
        self.assertIsNone(reckoned([(1, 5), (2, 3), (3, 9), (4, 4.5), (5, 1)]))
        self.assertIsNone(reckoned([(1, 2), (2, 4), (3, 6)]))

    def test_what_is_a_number(self):
        for t, want in (("12", 12), ("-3.5", -3.5), ("15%", 15), ("2026-03-05", 20260305), ("1e+06", 1e6), ("12 kg", None), ("", None), ("1,200", None), ("A4", None)):
            self.assertEqual(amount(t), want, t)


if __name__ == "__main__":
    unittest.main()
