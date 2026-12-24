"""Lists whose lines look alike where was pointed at (tandem/lines.py): which line is it now? Drawn pictures; real pages are in bench/follow_eval.py."""
import random
import time
import unittest

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from tandem import aim, follow, lines
from tandem.follow import Found

W, H, TOP = 1100, 700, 70
LIGHT = dict(ground=(255, 255, 255), ink=(25, 25, 25), dim=(110, 110, 110), stripe=(243, 243, 243), lit=(232, 240, 254))
DARK = dict(ground=(24, 26, 30), ink=(230, 230, 230), dim=(150, 150, 150), stripe=(31, 33, 38), lit=(45, 50, 60))
MAILS = [("GitHub", "Run failed: tests", f"{18 - i // 4}:{59 - 13 * (i % 4):02d}") for i in range(16)]          # ten times the same words, only the time differs
ORDERS = [(f"Order #{4712 - i}", "Paid", "Cancel") for i in range(16)]
TICK, NAME, WORDS, EMPTY, END = 222, 285, 520, 850, 1010              # where in a line


def table(rows, pitch=36, look=LIGHT, stripes=False, lit=None, menu=True, beside=None, size=14, scale=1, top=TOP, half=()):
    """Tick box, name, words, and a time or a button; a menu at the left. half: columns that are drawn one pixel lower (a browser rounds for itself)."""
    s = lambda *q: tuple(v * scale for v in q)     # noqa: E731
    im = Image.new("RGB", s(W, H), look["ground"])
    d, font = ImageDraw.Draw(im), ImageFont.load_default(size * scale)
    for i, w in enumerate(("Overview", "Orders", "Customers", "Settings", "Help", "About") if menu else ()):
        d.text(s(24, 82 + 31 * i), w, look["ink"], font)
    for i, (name, words, end) in enumerate(rows):
        y = top + pitch * i
        if y > H:
            break
        if stripes and i % 2 or lit == i:
            d.rectangle((*s(200, y), *s(W, y + pitch - 1)), look["lit"] if lit == i else look["stripe"])
        t = y + (pitch - 18) // 2
        d.rectangle((*s(216, t + 2), *s(229, t + 15)), outline=look["dim"], width=scale)
        d.text(s(266, t), name, look["ink"], font)
        d.text(s(480, t + (1 if "words" in half else 0)), words, look["dim"], font)
        if end == "Cancel":
            d.rounded_rectangle((*s(972, t - 4), *s(1060, t + 21)), 5 * scale, outline=look["dim"], width=scale)
        d.text(s(990, t + (1 if "end" in half else 0)), end, look["ink"], font)
    if beside:
        beside(d, im)
    return follow.gray(np.asarray(im))


def middle(i, pitch=36, top=TOP):
    return top + pitch * i + pitch // 2


GONE = Found("changed", 0, 0, "several places look the same")


def where(a, b, x, i, f=None, pitch=36, k=1, again=False):
    """By how many lines did it go? None: refused."""
    y = middle(i, pitch) * k
    f = lines.which(a, b, x * k, y, f or Found("changed", x * k, y, GONE.why), k, again)
    return None if f.say == "changed" else round((f.y - y) / k / pitch, 2)


class LinesTest(unittest.TestCase):
    def test_a_new_mail_on_top(self):
        a, b = table(MAILS), table([("GitHub", "Run failed: tests", "19:12"), *MAILS])
        for x in (TICK, NAME, WORDS, EMPTY):
            with self.subTest(x=x):
                self.assertEqual(where(a, b, x, 5), 1)

    def test_two_pictures_were_sure_of_the_wrong_one(self):
        a, b = table(ORDERS), table([("Order #4713", "Paid", "Cancel"), *ORDERS])
        self.assertEqual(where(a, b, END, 4, Found("same", END, middle(4), "", 0.97)), 1)
        self.assertEqual(where(a, b, END, 4, Found("moved", END, middle(5), "", 0.97)), 1)

    def test_the_line_is_gone(self):
        for rows in (MAILS, ORDERS):
            a, b = table(rows), table(rows[:5] + rows[6:])
            for x in (TICK, NAME, WORDS, EMPTY):
                for f in (None, Found("same", x, middle(5), "", 0.97)):
                    with self.subTest(rows=rows[0], x=x, f=f):
                        self.assertIsNone(where(a, b, x, 5, f))

    def test_every_second_line_is_darker_and_one_is_lit(self):
        for look in (LIGHT, DARK):
            a, b = table(ORDERS, look=look, stripes=True, lit=6), table([("Order #4713", "Paid", "Cancel"), *ORDERS], look=look, stripes=True, lit=6)
            for x in (TICK, WORDS, EMPTY, END):
                for i in (3, 5, 6, 7):
                    with self.subTest(dark=look is DARK, x=x, line=i):
                        self.assertEqual(where(a, b, x, i), 1)

    def test_tall_lines(self):
        a, b = table(ORDERS, pitch=96), table([("Order #4713", "Paid", "Cancel"), *ORDERS], pitch=96)
        self.assertEqual(where(a, b, END, 2, pitch=96), 1)

    def test_only_its_own_text_is_new(self):
        now = MAILS[:5] + [("GitHub", "Run failed: tests", "19:40")] + MAILS[6:]
        a, b, f = table(MAILS), table(now), Found("same", TICK, middle(5), "", 0.97)
        self.assertEqual(lines.which(a, b, TICK, middle(5), f).why, lines.NEW)       # look again first
        self.assertEqual(where(a, b, TICK, 5, f, again=True), 0)                     # it was seen like that and is still meant

    def test_the_words_right_beside_it_are_enough(self):
        rows = [(f"Order #{4712 - i}", "Paid", f"{i} minutes ago") for i in range(16)]
        now = [(n, "Paid", f"{i + 1} minutes ago") for i, (n, _, _) in enumerate(rows)]
        self.assertEqual(where(table(rows), table(now), TICK, 5, Found("same", TICK, middle(5), "", 0.97)), 0)

    def test_a_film_a_clock_and_a_menu_beside_it_have_no_say(self):
        def film(seed):
            noise = Image.fromarray(np.random.default_rng(seed).integers(0, 255, (14, 8, 3), np.uint8)).resize((190, 420), Image.BICUBIC)
            return lambda d, im: im.paste(noise, (905, 90))
        rows = [(n, w, "") for n, w, _ in ORDERS]
        a, still, down = table(rows, beside=film(1)), table(rows, beside=film(2)), table([("Order #4713", "Paid", ""), *rows], beside=film(3))
        for x in (TICK, WORDS):
            self.assertEqual(where(a, still, x, 4, Found("same", x, middle(4), "", 0.97)), 0)
            self.assertEqual(where(a, down, x, 4), 1)

    def test_a_menu_that_stays_while_the_page_scrolls(self):
        a, b = table(MAILS), table(MAILS[1:])
        for x in (40, 120):                          # on "Customers", and right of it where nothing is drawn
            y = 82 + 31 * 2 + 9
            f = lines.which(a, b, x, y, Found("same", x, y, "", 0.9))
            self.assertEqual((f.say, f.y), ("same", y))

    def test_the_menu_does_not_speak_for_the_list(self):
        """The menu stands still in the same line, and nearer than the time, which alone tells the mails apart."""
        a, b = table(MAILS), table([("GitHub", "Run failed: tests", "19:12"), *MAILS])
        for i in range(1, 6):
            self.assertEqual(where(a, b, TICK, i, Found("same", TICK, middle(i), "", 0.9)), 1)

    def test_something_covers_it(self):
        def note(d, im):
            d.rectangle((200, middle(5) - 40, W, middle(5) + 40), (40, 40, 40))
        self.assertIsNone(where(table(MAILS), table(MAILS, beside=note), TICK, 5))

    def test_the_same_words_twice(self):
        rows = [("Buy milk", "", "today"), ("Call Ali", "", "today"), ("Buy milk", "", "today"), ("Send the plan", "", "tomorrow"), ("Water the plants", "", "today"), ("Book a room", "", "today")]
        a = table(rows)
        self.assertIsNone(where(a, table(rows[:2] + rows[3:]), TICK, 2))              # one of two is gone: which one was meant?
        self.assertEqual(where(a, table([("Wake up", "", "today"), *rows]), TICK, 2), 1)      # its neighbours went with it

    def test_a_browser_rounds_every_column_for_itself(self):
        a, b = table(ORDERS), table([("Order #4713", "Paid", "Cancel"), *ORDERS], half=("words", "end"))
        self.assertEqual(where(a, b, TICK, 5), 1)

    def test_a_screen_at_200_percent(self):
        a, b = table(ORDERS, scale=2), table([("Order #4713", "Paid", "Cancel"), *ORDERS], scale=2)
        self.assertEqual(where(a, b, END, 5, k=2), 1)
        self.assertIsNone(where(a, table(ORDERS[:5] + ORDERS[6:], scale=2), TICK, 5, k=2))

    def test_something_there_is_only_one_of_is_not_asked(self):
        def button(text):
            return lambda d, im: d.text((600, 20), text, (25, 25, 25), ImageFont.load_default(18))
        a, b = table(MAILS, beside=button("Search")), table(MAILS[2:], beside=button("Search"))
        f = Found("same", 620, 30, "", 0.99)
        self.assertIs(lines.which(a, b, 620, 30, f), f)

    def test_at_the_edges(self):
        a, b = table(MAILS), table(MAILS[1:])
        for x, y in ((0, 0), (W - 1, H - 1), (3, H - 4), (W - 2, 2), (W + 5, 20), (20, 300)):
            f = Found("changed", x, y, GONE.why)
            self.assertIn(lines.which(a, b, x, y, f).say, ("changed", "same", "moved"))
        self.assertIs(lines.which(a, b[:-10], 20, 300, f), f)
        self.assertIs(lines.which(a[:40, :40], b[:40, :40], 20, 20, f), f)

    def test_a_minute_passes(self):
        """Every "5 minutes ago" becomes "6 minutes ago": now what stood in this line stands in the next one, neighbours and all, and no line has moved."""
        a, b = ([(f"Order #{4712 - i}", f"{i + n} minutes ago", "Cancel") for i in range(16)] for n in (3, 4))
        for a, b in ((a, b), (b, a)):
            a, b = table(a), table(b)
            for f in (None, Found("same", END, middle(6), "", 0.97), Found("moved", END, middle(5), "", 0.97), Found("moved", END, middle(7), "", 0.97)):
                self.assertIsNone(where(a, b, END, 6, f))
            self.assertEqual(where(a, b, TICK, 6, Found("same", TICK, middle(6), "", 0.97)), 0)          # right beside its number it is clear

    def test_a_message_lies_over_the_button_only(self):
        """Its line stands where it stood. That may not count for less than the same buttons of the other lines."""
        def note(d, im):
            d.rectangle((900, middle(5) - 50, W, middle(5) + 50), (40, 40, 40))
        for rows in (ORDERS, [("GitHub", "Run failed: tests", "Cancel") for _ in range(16)]):
            for menu in (True, False):
                self.assertIsNone(where(table(rows, menu=menu), table(rows, menu=menu, beside=note), END, 5))

    def test_it_went_out_of_view(self):
        rows = [(f"Order #{4712 - i}", "Paid" if i % 3 else "Open", "Cancel") for i in range(16)]
        last = (H - TOP) // 36 - 1
        a, b = table(rows), table([("Order #4714", "Paid", "Cancel"), ("Order #4713", "Open", "Cancel"), *rows])
        for x in (TICK, WORDS, EMPTY, END):
            self.assertIsNone(where(a, b, x, last))

    def test_two_cards_with_the_same_buttons(self):
        """Nothing in the line of the buttons is its own; the name of the card stands above them."""
        def cards(names):
            im = Image.new("RGB", (W, H), "white")
            d, font = ImageDraw.Draw(im), ImageFont.load_default(15)
            for i, n in enumerate(names):
                d.text((60, 40 + 150 * i), n, (20, 20, 20), font)
                for j, t in enumerate(("Compare", "Add to cart")):
                    d.rounded_rectangle((60 + 130 * j, 90 + 150 * i, 170 + 130 * j, 118 + 150 * i), 5, outline=(120, 120, 120))
                    d.text((70 + 130 * j, 95 + 150 * i), t, (20, 20, 20), font)
            return follow.gray(np.asarray(im))
        a, y = cards(("Oak table", "Desk lamp", "Bud vase", "Rug")), 104 + 150
        for x in (110, 240):
            for f in (Found("changed", x, y, GONE.why), Found("same", x, y, "", 0.9)):
                self.assertEqual(lines.which(a, cards(("Oak table", "Bud vase", "Rug", "Clock")), x, y, f).say, "changed")
            self.assertEqual(lines.which(a, cards(("New chair", "Oak table", "Desk lamp", "Bud vase")), x, y, GONE).y, y + 150)

    def test_the_list_beside_it_has_another_rhythm(self):
        """Files at the right, one line every 25 pixels: they stand still while the messages move, and the other way round."""
        def files(n):
            return lambda d, im: [d.text((850, 60 + 25 * i), f"report-{n + i}.pdf", (20, 20, 20), ImageFont.load_default(13)) for i in range(25)]
        rows = [("GitHub", "Run failed: tests", "")] * 3 + [(f"Order #{i}", "Run failed: tests", "") for i in range(12)]
        for i in (4, 7):
            self.assertEqual(where(table(rows, beside=files(1)), table([("GitHub", "Run failed: tests", ""), *rows], beside=files(1)), WORDS, i), 1)
            self.assertEqual(where(table(rows, beside=files(1)), table(rows, beside=files(3)), WORDS, i, Found("same", WORDS, middle(i), "", 0.97)), 0)

    def test_another_pane_right_beside_it(self):
        """Files between the menu and the tick boxes, nearer to them than all that tells the lines apart. They have another rhythm: a name in there that stays
        where it is does not say that this line has stayed."""
        def files(n):
            return lambda d, im: [d.text((100, 60 + 25 * i), f"report-{n + i}.pdf", (20, 20, 20), ImageFont.load_default(13)) for i in range(25)]
        for rows, first in ((MAILS, ("GitHub", "Run failed: tests", "19:12")), (ORDERS, ("Order #4713", "Paid", "Cancel"))):
            a, comes, scrolls = table(rows, beside=files(1)), table([first, *rows], beside=files(1)), table(rows, beside=files(4))
            for i in range(2, 9):
                for f in (None, Found("same", TICK, middle(i), "", 0.97)):
                    with self.subTest(rows=rows[0], line=i, f=f):
                        self.assertEqual(where(a, comes, TICK, i, f), 1)
                        self.assertEqual(where(a, scrolls, TICK, i, f), 0)
                        self.assertIsNone(where(a, table(rows[:i] + rows[i + 1:], beside=files(1)), TICK, i, f))

    def test_the_empty_place_between_two_lists(self):
        """Whose is it? If one of them went and the other did not, nobody knows."""
        def right(n):
            return lambda d, im: [d.text((900, TOP + 9 + 36 * i), f"File {n + i}", (20, 20, 20), ImageFont.load_default(14)) for i in range(17)]
        rows = [(f"Order #{4712 - i}", "Paid", "") for i in range(16)]
        a = table(rows, beside=right(3))
        self.assertEqual(where(a, table(rows, beside=right(3)), 700, 5, Found("same", 700, middle(5), "", 0.97)), 0)
        for now in (table([("Order #4713", "Paid", ""), *rows], beside=right(3)), table(rows, beside=right(2))):
            for f in (None, Found("same", 700, middle(5), "", 0.97)):
                self.assertIsNone(where(a, now, 700, 5, f))

    def test_behind_a_dialog_the_page_is_dimmed(self):
        def dialog(d, im):
            im.paste(Image.eval(im, lambda v: int(v * 0.8)))
            d.rectangle((300, 200, 800, 420), (255, 255, 255))
        a, b = table(ORDERS), table(ORDERS, beside=dialog)
        self.assertIsNone(where(a, b, END, 12))
        self.assertTrue(lines.dimmed(a, b))
        self.assertFalse(lines.dimmed(a, table([("Order #4713", "Paid", "Cancel"), *ORDERS], stripes=True)))

    def test_the_soft_corner_of_a_button_has_no_say(self):
        """Two pixels beside the button in every line: too few to be a word, too many to be nothing. They were not found even where they were, and
        every click in a list that scrolls was refused: "what is in one line with it is something else now"."""
        def corners(d, im):
            for i in range(17):
                for y in (12, 20):
                    d.point((948, TOP + 36 * i + y), (185, 185, 185))
        a, b = table(ORDERS, beside=corners), table(ORDERS[3:], beside=corners)
        for i in (4, 7, 10):
            says = [lines.another(a, b, END, middle(i), middle(i - 3) + 36 * n) for n in (0, -1, 1)]
            self.assertEqual(says, [False, True, True], i)

    def test_random_lists(self):
        """Never another line than the one that was meant."""
        r = random.Random(7)
        right = 0
        for n in range(90):
            kind, pitch = r.choice(("mails", "orders", "photos")), r.choice((26, 30, 36, 48, 72))
            rows = {"mails": MAILS, "orders": ORDERS, "photos": [(f"IMG_{8766 - i}.jpg", "2.1 MB", "") for i in range(24)]}[kind]
            first = {"mails": ("GitHub", "Run failed: tests", "19:12"), "orders": ("Order #4713", "Paid", "Cancel"), "photos": ("IMG_8767.jpg", "2.1 MB", "")}[kind]
            i, what = r.randrange(1, min(len(rows), (H - TOP) // pitch) - 3), r.choice(("comes", "goes", "gone", "scrolls", "one above"))
            now = {"comes": [first, *rows], "goes": rows[:i - 1] + rows[i:], "gone": rows[:i] + rows[i + 1:], "scrolls": rows[r.randrange(1, 4):], "one above": rows[:i - 1] + [first] + rows[i:]}[what]
            look, x = r.choice((LIGHT, DARK)), r.choice((TICK, NAME, WORDS, EMPTY))
            kw = dict(pitch=pitch, look=look, stripes=r.random() < 0.4, size=r.choice((12, 13, 14, 15)))
            a, b, y = table(rows, lit=r.choice((None, i)), **kw), table(now, lit=r.choice((None, i)), **kw), middle(i, pitch)
            f = lines.which(a, b, x, y, follow.follow(a, b, x, y))
            if f.say == "changed":
                continue
            line = int((f.y - TOP) // pitch)
            with self.subTest(n=n, kind=kind, what=what, x=x, pitch=pitch, line=i, dark=look is DARK, said=f):
                self.assertTrue(0 <= line < len(now) and now[line] == rows[i], f"line {line}")
                right += 1
        self.assertGreater(right, 50)

    def test_the_fast_ways_find_the_same(self):
        """How much is drawn in a cell, and what is near a mark, are not worked out the plain way: that took most of the 90 ms this check needed for a button
        with a ring around it."""
        r = np.random.default_rng(4)
        for h, w, c in ((70, 81, 8), (65, 64, 8), (9, 135, 16)):
            g = r.integers(0, 256, (h, w), np.uint8)
            step, n = np.abs(np.diff(g.astype(int), axis=1)), w // c
            self.assertEqual(lines.drawn(g, c).tolist(), [[row[i * c:(i + 1) * c if i < n - 1 else w].sum() for i in range(n)] for row in step])
            for near in (1, 2, 6):
                m = g > 252
                self.assertEqual(follow._wider(m, near).tolist(), [[m[max(0, y - near):y + near + 1, max(0, x - near):x + near + 1].any() for x in range(w)] for y in range(h)])

        def plain(m, n):
            return np.lib.stride_tricks.sliding_window_view(np.pad(m, n), (2 * n + 1, 2 * n + 1)).any((2, 3))

        def best(f):
            took = []
            for _ in range(3):
                t = time.perf_counter()
                f(np.zeros((261, 801), bool), 6)
                took.append(time.perf_counter() - t)
            return min(took)
        self.assertLess(best(follow._wider), best(plain) / 2)


class InTheClickTest(unittest.TestCase):
    """The same through aim.py, which every click by position goes through."""

    def still(self, g):
        return aim.Still(np.repeat(g[:, :, None], 3, 2))

    def test_compare(self):
        a, b = self.still(table(MAILS)), self.still(table([("GitHub", "Run failed: tests", "19:12"), *MAILS]))
        f = aim.compare(a, b, TICK, middle(5), (W, H))
        self.assertEqual((f.say, f.x, f.y), ("moved", TICK, middle(6)))
        gone = self.still(table(MAILS[:5] + MAILS[6:]))
        self.assertEqual(aim.compare(a, gone, TICK, middle(5), (W, H)).say, "changed")

    def test_the_film_may_not_take_the_next_line_either(self):
        a, b = self.still(table(ORDERS)), self.still(table([("Order #4713", "Paid", "Cancel"), *ORDERS]))
        self.assertTrue(aim._same_line(a, b, END, middle(4), END, middle(5)))
        self.assertFalse(aim._same_line(a, b, END, middle(4), END, middle(4)))
        self.assertFalse(aim._same_line(a, b, END, middle(4), END, middle(6)))


if __name__ == "__main__":
    unittest.main()
