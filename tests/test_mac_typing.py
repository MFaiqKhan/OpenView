"""No letter gets lost on a slow Mac: tandem/mac_typing.py against a field that behaves as one there does."""
import time as real

import pytest

from tandem import mac_typing
from tandem.mac_typing import Field, part_of, put


class Clock:
    """Time that only passes when somebody waits, so the speed of the computer changes nothing. stalls: {which wait: how much longer it takes}"""
    def __init__(self, stalls=()):
        self.t, self.waits, self.stalls = 100.0, 0, dict(stalls)

    def monotonic(self):
        self.t += 1e-6
        return self.t

    def sleep(self, s):
        self.waits += 1
        self.t += s + self.stalls.get(self.waits, 0)


time = Clock()


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    def use(c):
        monkeypatch.setitem(globals(), "time", c)
        monkeypatch.setattr(mac_typing, "time", c)
    use(Clock())
    return use


class Slow:
    """A field that swallows some of the keys it gets (by their number), or takes them in late."""
    def __init__(self, value="", swallow=(), late=0.0, secret=False, selected=False, kind=True, deaf=()):
        self.v, self.swallow, self.late, self.secret, self.sel, self.kind, self.deaf = value, set(swallow), late, secret, selected, kind, deaf
        self.keys, self.queue, self.backs = 0, [], 0

    def catch_up(self):
        while self.queue and self.queue[0][0] <= time.monotonic():
            _, c = self.queue.pop(0)
            if c == "all":
                self.sel = True
            elif c == "back":
                self.v, self.sel = "" if self.sel else self.v[:-1], False
            else:
                self.v, self.sel = c if self.sel else self.v + c, False

    def send(self, c):
        self.queue.append((time.monotonic() + self.late, c))

    def one(self, c):
        self.keys += 1
        if self.keys not in self.swallow and c not in self.deaf:
            self.send(c)

    def look(self):
        self.catch_up()
        return Field("f", "•" * len(self.v) if self.secret else self.v, (0, len(self.v)) if self.sel else (len(self.v), 0), self.secret) if self.kind else None

    def back(self):
        self.backs += 1
        self.send("back")

    def type(self, text, **k):
        n = put(text, self.look, self.one, lambda: self.send("all"), self.back, delay=0.001, most=0.2, **k)
        time.sleep(self.late + 0.02)
        self.catch_up()
        return n


@pytest.mark.parametrize("secret", [False, True])
@pytest.mark.parametrize("swallow", [(), (1,), (1, 2), (3,), (6,), (1, 5), (2, 3, 4), (1, 2, 3)])
def test_every_letter_gets_there(secret, swallow):
    f = Slow(swallow=swallow, secret=secret)
    assert (f.type("k-test"), f.v) == (6, "k-test")


@pytest.mark.parametrize("late", [0.05, 0.15, 0.25])
@pytest.mark.parametrize("secret", [False, True])
def test_a_late_letter_is_not_there_twice(late, secret):
    f = Slow(late=late, secret=secret)
    f.type("k-test")
    assert f.v == "k-test"


def test_a_doubled_letter_is_wrong_before_the_others_are_here():
    """The field had been slower than all the waiting. "kk" was taken for something the field does with a text, and it stayed."""
    from tandem.mac_typing import wrong
    for v in "kk", "kk-", "kk-test", "k-te":
        assert wrong(Field("f", v), "k-test"), v
    for v, text in ("k-test", "k-test"), ("aab", "aab"), ("openai.com", "o"):
        assert not wrong(Field("f", v), text), v


@pytest.mark.parametrize("secret", [False, True])
def test_the_second_first_letter_comes_after_the_waiting(secret):
    f = Slow(late=0.27, secret=secret)
    f.type("k-test")
    assert f.v == "k-test" and f.backs == 1


@pytest.mark.parametrize("secret", [False, True])
def test_the_computer_stands_still_at_any_moment(clock, secret):
    """If it does so while the first letter is waited for, that letter is there at the next look, and no second one is typed."""
    corrected = set()
    for n in range(1, 40):
        clock(Clock({n: 0.1}))
        f = Slow(late=0.27, secret=secret)
        f.type("k-test")
        assert f.v == "k-test", n
        corrected.add(f.backs)
    assert corrected == {0, 1}


def test_what_was_selected_is_replaced_and_what_stands_there_stays():
    f = Slow("old", swallow=(1,), selected=True)
    f.type("new")
    assert f.v == "new"
    f = Slow("one ", swallow=(1,))
    f.type("two")
    assert f.v == "one two"


def test_where_nothing_can_be_seen_nothing_is_typed_twice():
    """A terminal, a page: no field to look at. A password asked for in a terminal shows nothing at all."""
    f = Slow(swallow=(1,), kind=False)
    f.type("secret")
    assert (f.v, f.keys) == ("ecret", 6)


def test_a_field_that_refuses_a_sign_does_not_go_on_for_ever():
    f = Slow(deaf="-")
    assert f.type("12-34") == 5 and f.v == "1234" and f.keys <= 15


def test_a_field_that_adds_something_is_left_alone():
    f = Slow()
    f.one = lambda c: f.send(c + ("penai.com" if c == "o" else ""))
    f.type("o")
    assert f.v == "openai.com"


def test_the_user_can_stop_it():
    f = Slow()
    assert f.type("hello", hold=lambda: f.keys >= 2) == 2 and f.v == "he"
    assert Slow().type("hello", hold=lambda: True) == 0


def test_a_long_text_costs_no_time(clock):
    clock(real)                               # this one is about the computer
    t = time.monotonic()
    for _ in range(150):
        time.sleep(0.001)
    pauses = time.monotonic() - t             # between the letters: on a slow computer they alone take a second
    f, t = Slow(), time.monotonic()
    f.type("a" * 150)
    assert f.keys == 150 and time.monotonic() - t < 1.5 * pauses + 0.7


def test_part_of():
    assert part_of("ist copy", "list copy") and part_of("", "a") and not part_of("list", "list") and not part_of("tsil", "a list")
