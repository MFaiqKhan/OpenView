"""A screen that does not say when it changes (Windows, X11) is asked again and again, but only while it matters
(backends/polled.py). Drawn pictures here; tests/windows_desktop.py and bench/moving_targets.py --screen x11 use real windows."""
import ctypes
import math
import sys
import time
import unittest
from unittest import mock

import numpy as np

from tandem import aim, lead
from tandem.backends import polled
from tandem.backends.base import Late
from test_lead import H, W, alone, lit, strip

if sys.platform == "win32":
    from tandem.backends.windows import WindowsDesktop
else:                                   # everything of it but Windows itself
    with mock.patch.dict(sys.modules, {"tandem.win32": mock.MagicMock(**{"user32.GetSystemMetrics.return_value": 0})}):
        from tandem.backends.windows import WindowsDesktop


class Asked(polled.Polled):
    """A drawn screen that is looked at as Windows is."""
    overlay_hidden = True
    pointer_box = cursor = lambda self: None  # noqa: E731

    def __init__(self, scene, v):
        super().__init__()
        self.scene, self.v, self.t0, self.asked, self.shut = scene, v, time.monotonic(), 0, False

    def screen_size(self): return W, H
    def active_window(self): return {"id": "w1", "cls": "shop"}
    def windows(self): return [{"id": "w1", "box": (0, 0, W, H)}]
    def focus_boxes(self): return [(0, 0, W, H)]

    def snap(self, box=None):
        if self.shut:
            raise OSError("the password screen")
        self.asked += 1
        g = self.scene(self.v, time.monotonic() - self.t0)[0]
        l, t, w, h = box or (0, 0, W, H)
        return np.repeat(g[t:t + h, l:l + w, None], 3, 2)


class OnWindows(Asked, WindowsDesktop):
    """The mouse of backends/windows.py, and pictures as Pillow takes them there: always of the whole screen, and until one is done nothing else in Python runs."""
    cursor = lambda self: (5, 5)  # noqa: E731

    def __init__(self, scene, v):
        super().__init__(scene, v)
        self.sent = []

    def snap(self, box=None):
        p = super().snap(box)
        if sys.platform == "win32":
            ctypes.PyDLL("kernel32").Sleep(40)
        else:
            ctypes.PyDLL(None).usleep(40_000)
        return p

    def _send(self, inputs):
        for m in (i.mi for i in inputs):
            self.sent.append((time.monotonic(), m.dwFlags & 0xF, m.dx * W / 65536, m.dy * H / 65536))
        if m.dwFlags & 1 and self.memory is not None:
            self.scene = lit(self.scene, 2, time.monotonic() - self.t0 + 0.07)        # 70 ms after the mouse came the button gets darker


class PolledTest(unittest.TestCase):
    def test_what_shows_nothing_new_is_no_new_picture(self):
        b = Asked(strip, 0)
        self.assertEqual(b.still(True).ts, b.still(True).ts)
        with b.film() as f:
            t = time.monotonic()
            self.assertIsNone(f.next(0.1))
            self.assertLess(time.monotonic() - t, 0.3)
        b.v = 300
        with b.film() as f:
            one, two = f.next(0.5), f.next(0.5)
            self.assertGreater(two.ts, one.ts)

    def test_it_looks_only_while_the_model_thinks(self):
        b = Asked(strip, 240)
        self.assertEqual(b.asked, 0)
        b.remember()
        time.sleep(0.8)
        self.assertGreater(len(b.memory.shots), 4)
        b.remember(False)
        time.sleep(0.4)
        n = b.asked
        time.sleep(0.4)
        self.assertEqual((b.memory, b.asked), (None, n))

    def test_a_question_that_stays_open(self):
        """The rest would be missing from the film, so there is none."""
        b = Asked(strip, 240)
        with mock.patch.object(polled, "LONGEST", 0.2):
            b.remember()
            time.sleep(0.8)
        self.assertIsNone(b.memory)

    def test_the_password_screen(self):
        b = Asked(strip, 240)
        b.remember()
        time.sleep(0.2)
        b.shut = True
        time.sleep(0.6)
        self.assertIsNone(b.memory)
        self.assertIsNone(b.still(True))

    @unittest.skipIf(sys.platform == "win32", "X11")
    def test_after_the_end_nobody_looks(self):
        """OpenView crashed when it quit on X11: one more picture was asked for after the connection to the screen was closed."""
        from tandem.backends.x11desktop import X11Desktop
        b = X11Desktop()
        b.size = (W, H)                 # and no connection
        b.remember()
        time.sleep(0.3)
        self.assertIsNone(b.memory)
        self.assertRaises(OSError, b.snap)
        c = Asked(strip, 240)
        c.remember()
        time.sleep(0.2)
        c.stop()
        time.sleep(0.4)
        n = c.asked
        time.sleep(0.3)
        self.assertEqual((c.memory, c.asked), (None, n))

    def test_the_click_goes_to_where_it_will_be(self):
        for scene, k, v in ((strip, 2, 200), (alone, 0, 200)):
            b = Asked(scene, v)
            b.remember()
            was = b.still(True)
            x, y = scene(v, was.ts - b.t0)[1](k)
            time.sleep(1.0)
            f = aim.check(b, was, x, y)
            at = time.monotonic() + b.lag() - b.t0
            b.remember(False)
            self.assertEqual(f.say, "moves", (scene.__name__, f))
            self.assertLess(math.dist((f.x, f.y), scene(v, at)[1](k)), 0.05 * v + 4, (scene.__name__, f))

    def test_how_long_a_click_takes_is_measured(self):
        """The button is drawn pressed 60 ms after the mouse was told to press it."""
        def pressed(v, t):
            g = strip(0, 0)[0].copy()
            if t > b.down + 0.06:
                g[300:340, 95:180] -= 40
            return g, None
        b = Asked(pressed, 0)
        b.down = 1e9
        self.assertEqual(b.lag(), lead.LEAD)
        for _ in range(3):
            b.down = 1e9
            time.sleep(0.02)
            b._echo(110, 320)
            b.down = time.monotonic() - b.t0
            time.sleep(0.25)
        self.assertEqual(len(b.echoes["shop"]), 3)
        self.assertAlmostEqual(b.lag(), 0.06, delta=0.025)

    def test_also_on_something_that_moves(self):
        """The button gets darker 60 ms after the mouse was told to go there, wherever it is by then."""
        b = Asked(strip, 240)
        for n in range(3):
            b.scene, b.t0 = strip, time.monotonic()
            b.remember()
            was = b.still(True)
            x, y = strip(240, was.ts - b.t0)[1](2)
            time.sleep(0.5)
            f = aim.check(b, was, x, y)
            b.remember(False)
            self.assertEqual(f.say, "moves")
            b.scene = lit(strip, 2, time.monotonic() - b.t0 + 0.06)
            b._echo(f.x, f.y, f.way)
            time.sleep(0.25)
        self.assertEqual(len(b.echoes["shop"]), 3)
        self.assertAlmostEqual(b.lag(), 0.06, delta=0.025)

    def test_on_windows_there_is_no_time_for_a_picture_before_the_press(self):
        """Something that moves is hit within 60 ms or not at all, and the pictures that were taken before the press took longer than that: it was never clicked."""
        b = OnWindows(strip, 200)
        b.remember()
        was = b.still(True)
        x, y = strip(200, was.ts - b.t0)[1](2)
        time.sleep(1.0)
        for last in (False, False, True):               # as the agent does
            f = aim.check(b, was, x, y)
            self.assertEqual(f.say, "moves", f)
            b.hurry, b.way, lag = f.by, f.way, b.lag()
            try:
                b.click(f.x, f.y)
                break
            except Late:
                if last:
                    raise
        (_, moved, u, v), (at, pressed, _, _) = b.sent[-3:-1]
        self.assertEqual((moved, pressed), (1, 2))
        self.assertLess(math.dist((u, v), strip(200, at + lag - b.t0)[1](2)), 14)
        time.sleep(0.3)
        b.remember(False)
        self.assertAlmostEqual(b.lag(), 0.08, delta=0.04)       # and how long it takes to show is still measured, after the press

    def test_too_late(self):
        b = Asked(strip, 0)
        b._on_time(0.0)
        b._on_time(time.monotonic() + 1)
        with self.assertRaises(Late):
            b._on_time(time.monotonic() - 0.01)
        with self.assertRaises(Late):
            b._on_time(time.monotonic() - 5)          # not even if it took that long


if __name__ == "__main__":
    unittest.main()
