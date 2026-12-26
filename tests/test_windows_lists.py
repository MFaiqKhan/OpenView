"""Drop-downs of Edge and Chrome on Windows: closed, they tell nothing about their choices (a rule of the browser). Against a stand-in."""
import sys
import time
from unittest import mock

import pytest

if sys.platform != "win32":
    pytest.skip("how Windows controls are read", allow_module_level=True)

from tandem import a11y_windows as A
from tandem.elements import Element


class Item:
    def __init__(self, name): self.name = name
    def text(self, prop): return self.name


class Box:
    """A <select>: it opens `slow` seconds after it is told to, and knows that it is open only then."""
    def __init__(self, choices, slow=0.0, was_open=False):
        self.choices, self.slow, self.opens, self.asked, self.shut = choices, slow, time.monotonic() - 1 if was_open else None, 0, 0

    @property
    def open(self): return self.opens is not None and time.monotonic() >= self.opens
    def CurrentExpandCollapseState(self): return int(self.open)

    def Expand(self):
        self.asked += 1
        if self.open:
            raise A.comtypes.COMError(-1, "", (None,) * 5)
        self.opens = time.monotonic() + self.slow

    def Collapse(self):
        if not self.open:
            raise A.comtypes.COMError(-1, "", (None,) * 5)
        self.shut, self.opens = self.shut + 1, None

    def CurrentProcessId(self): return 1


def read(box, value="Small", name="Size"):
    n = A.Node(box, False)
    e = Element(1, "combo box", name, (0, 0, 9, 9), "msedge", 1, set(), [], value, n, "Order form", 1)
    with mock.patch.multiple(A, _choices=lambda n, limit=300: [Item(c) for c in box.choices] if box.open else [], _popup_choices=lambda n, b: [],
                             _top_windows=lambda pid: {}, _value=lambda n, role, now=True: value), \
            mock.patch.object(A.Node, "pattern", lambda self, name: box):
        return A.options(e)


@pytest.fixture(autouse=True)
def fresh():
    A._told.clear()


@pytest.mark.parametrize("slow", [0, 0.2, 1.2])
def test_a_closed_one_is_opened_read_and_closed(slow):
    box = Box(["Small", "Medium", "Large"], slow)
    assert read(box) == (["Small", "Medium", "Large"], "Small")
    assert not box.open and box.shut == 1


def test_one_that_somebody_opened_is_read_and_left_as_it_was():
    box = Box(["a", "b"], was_open=True)
    assert read(box, "a")[0] == ["a", "b"] and box.open and not box.asked
    assert A._known("Order form", "Size", "a") == ["a", "b"]


def test_one_that_opens_only_after_nobody_waits_any_more():
    box = Box([], 0.1)              # it opens, but shows nothing
    t = time.monotonic()
    assert read(box) == ([], "Small") and not box.open and time.monotonic() - t < 4


def test_what_it_offered_is_known_from_then_on():
    read(Box(["Small", "Large"]))
    assert A._known("Order form", "Size", "Large") == ["Small", "Large"]
    assert A._known("Order form", "Size", "Red") == [] == A._known("Another page", "Size", "Large")     # it was filled anew; another page
    read(Box(["x"]), "x", name="")
    assert A._known("Order form", "", "x") == []           # without a name nobody knows which one it was
