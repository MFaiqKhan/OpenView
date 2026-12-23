"""Several monitors, without a desktop: which one the model sees, and what its places mean on the whole screen."""
from __future__ import annotations

import base64
import io
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.fakes import TMP, FakeBackend, FakeBrain, el  # noqa: E402  (first: sets the test folders)
from tandem import vision  # noqa: E402
from tandem.agent import Agent, Options  # noqa: E402

LEFT, RIGHT = (0, 0, 1280, 800), (1280, 0, 1920, 1080)


class Desk(FakeBackend):
    """Two monitors side by side, one picture of both at half size."""
    frame_size, frame_width = (1600, 540), 640

    def __init__(self, els=(), window=(1400, 100, 900, 600), overlay=(), monitors=(LEFT, RIGHT)):
        super().__init__(els, overlay)
        self.window, self.ms = window, list(monitors)

    def screen_size(self): return max(m[0] + m[2] for m in self.ms), max(m[1] + m[3] for m in self.ms)
    def monitors(self): return self.ms
    def focus_boxes(self): return [self.window] if self.window else []
    def windows(self): return [{"id": "w1", "title": "Page", "app": "firefox", "pid": 1, "box": self.window, "active": True}]
    def pointer(self): return None
    def cursor(self): return 2000, 500

    def frame(self):
        f = np.zeros((540, 1600, 3), np.uint8)
        f[:, :640], f[:, 640:] = (200, 0, 0), (0, 0, 200)          # the left monitor is red, the right one is blue
        return f, time.time()


def agent_on(b, sees=True):
    brain = FakeBrain([])
    brain.sees, brain.picture = sees, (95, 0)
    a = Agent(b, brain, home=TMP, options=Options(), sandbox=True)
    a._fresh("look")
    return a


class ViewTest(unittest.TestCase):
    def test_the_monitor_of_the_window_in_front(self):
        self.assertEqual(Desk(window=(1400, 100, 900, 600)).view(), RIGHT)
        self.assertEqual(Desk(window=(100, 100, 900, 600)).view(), LEFT)

    def test_a_window_a_little_over_the_edge_does_not_bring_the_other_monitor_in(self):
        self.assertEqual(Desk(window=(1240, 100, 900, 600)).view(), RIGHT)

    def test_a_window_across_both(self):
        self.assertEqual(Desk(window=(900, 100, 900, 600)).view(), (0, 0, 3200, 1080))

    def test_no_window_the_monitor_with_the_mouse(self):
        self.assertEqual(Desk(window=None).view(), RIGHT)

    def test_one_monitor_is_the_whole_screen(self):
        self.assertEqual(Desk(monitors=[LEFT]).view(), LEFT)
        self.assertEqual(FakeBackend().view(), (0, 0, 640, 400))


class PlacesTest(unittest.TestCase):
    def test_the_grid_is_the_one_of_the_picture(self):
        a = agent_on(Desk([el(1, "push button", "Save", box=(2000, 500, 100, 40))]))
        obs, img, *_ = a.observe([], "look", [], True)
        im = Image.open(io.BytesIO(base64.b64decode(img)))
        self.assertEqual(im.size, (640, 360))                      # the right monitor alone, made as wide as a single one would be
        self.assertEqual(a._part, RIGHT)
        self.assertEqual(a._grid(1280, 0), (0, 0))
        self.assertEqual(a._grid(3200, 1080), (1000, 1000))
        x, y = a._xy({"x": 500, "y": 500})
        self.assertEqual((x, y), (2240, 540))
        self.assertEqual(a._element_at({"x": 400, "y": 480}).name, "Save")          # 1280 + 768 = 2048, 518

    def test_only_the_window_is_in_the_picture_and_nothing_of_the_other_monitor(self):
        a = agent_on(Desk(window=(1280, 0, 1920, 1080)))
        im = np.asarray(Image.open(io.BytesIO(base64.b64decode(a.observe([], "look", [], True)[1])))).astype(int)
        self.assertGreater(im[..., 2].min(), 150)
        self.assertLess(im[..., 0].max(), 60)

    def test_the_middle_stays_on_the_monitor(self):
        a = agent_on(Desk())
        self.assertEqual(a._middle((100, 700, 200, 400)), (200, 750))               # the left monitor ends at 800, the whole picture at 1080
        self.assertEqual(a._middle((1300, 700, 200, 800)), (1400, 890))

    def test_the_panel_dodges_by_its_own_monitor(self):
        a = agent_on(Desk(overlay=[(1900, 1080 + 10, 300, 60)], monitors=[(0, 0, 1920, 1080), (0, 1080, 1920, 1080)], window=(0, 1080, 1920, 1080)))
        seen = []
        def dodge(y):
            seen.append(y)
            a.b.ov = []
        a.on_dodge = dodge
        a._safe_point(1950 - 40, 1100)
        self.assertLess(seen[0], a.b.screen_size()[1] / 2)         # at the top of the lower monitor: the panel has to go down, not up


class WaylandTest(unittest.TestCase):
    """What KWin and the portal tell, without either of them."""

    def desk(self, screens, size, at=(0, 0)):
        try:
            from tandem.backends.wayland import WaylandDesktop
        except (ImportError, ValueError) as e:
            self.skipTest(str(e))
        b = WaylandDesktop.__new__(WaylandDesktop)
        b._screens = b._screens_then = [[f"M{i}", *s] for i, s in enumerate(screens)]
        b.stream_size, b._at, b._lost, b._pipeline, b.own_pids = size, at, "", None, {7}
        b._all_windows, b._windows = [], []
        return b

    def test_monitors_and_the_panel(self):
        b = self.desk([LEFT, RIGHT], (3200, 1080))
        self.assertEqual(b.monitors(), [LEFT, RIGHT])
        win = lambda pid, g, **k: {"c": "x", "cls": "x", "pid": pid, "g": g, "cl": g, "b": g, "act": False, "min": False, "norm": True, "pop": False, "here": True, "id": "1", **k}  # noqa: E731
        b._take_windows([win(7, [0, 0, 1280, 800]), win(7, [500, 0, 300, 80]), win(9, [100.4, 50.6, 853.33, 533.4])])
        self.assertEqual(b.overlay_boxes(), [(500, 0, 300, 80)])   # the drawings' sheet covers the smaller monitor: not the panel
        self.assertEqual(b.windows()[0]["g"], [100, 51, 853, 533])

    def test_a_share_of_the_second_monitor_only(self):
        b = self.desk([LEFT, RIGHT], (1920, 1080), at=(1280, 0))
        self.assertEqual(b.monitors(), [(0, 0, 1920, 1080)])
        w = {"c": "x", "cls": "x", "pid": 9, "g": [1400, 100, 900, 600], "cl": [1400, 130, 900, 570], "b": [1390, 90, 920, 620], "act": True, "min": False, "norm": True, "pop": False, "here": True, "id": "1"}
        b._take_windows([w])
        b._take_windows(b._all_windows)                            # told again: not moved twice
        self.assertEqual((w["g"][:2], w["cl"][:2], w["box"][:2]), ([120, 100], [120, 130], (120, 100)))

    def test_what_ends_a_share(self):
        b = self.desk([LEFT], (1280, 800))
        self.assertEqual(b.share_lost(), "")
        b._screens = [["M0", *LEFT], ["M1", *RIGHT]]               # a monitor was plugged in
        self.assertEqual(b.share_lost(), "broken")
        b = self.desk([LEFT, RIGHT], (3200, 1080))
        b._lost = "stopped"                                        # KDE ends the share when a monitor goes; that comes a moment later
        import threading
        threading.Timer(0.1, lambda: setattr(b, "_screens", [["M0", *LEFT]])).start()
        self.assertEqual(b.share_lost(), "broken")
        b = self.desk([LEFT], (1280, 800))
        b._lost = "stopped"
        self.assertEqual(b.share_lost(), "stopped")                # the user


class PartTest(unittest.TestCase):
    def test_cut(self):
        f = np.zeros((540, 1600, 3), np.uint8)
        f[:, 640:] = 255
        out = vision.part(f, RIGHT, (0.5, 0.5))
        self.assertEqual((out.shape, int(out.min())), ((540, 960, 3), 255))
        self.assertEqual(vision.part(f, RIGHT, (0.5, 0.5), 480).shape, (270, 480, 3))
        self.assertIs(vision.part(f, (9000, 0, 10, 10), (0.5, 0.5)), f)


@unittest.skipIf(sys.platform == "win32", "a Wayland desktop")
class ShareRefusedTest(unittest.TestCase):
    def test_nothing_of_openview_stays_in_kwin(self):
        """The person presses Cancel in KDE's window, or nobody answers: the script and the keys were taken before that window came."""
        from tandem.backends import wayland
        for error in (wayland.PortalError("refused"), KeyboardInterrupt()):
            log = []

            class Desktop(wayland.WaylandDesktop):
                def __init__(self):
                    self.bus = mock.Mock()
                    self._kwin_more, self._kwin_name, self.typing, self._pipeline, self.session, self._loop, self._obj, self._own, self.record_to = [], None, None, None, None, None, 1, 1, None

                def _prime_gstreamer(self): pass
                def _register_app(self): return True

                def _start_kwin(self):
                    self._kwin_name = "tandem-desk-1"
                    log.append("loaded")

                def _open_share(self, restore):
                    raise error

                def _unload_kwin_script(self, name):
                    log.append("unloaded " + name)

            with mock.patch.object(wayland, "STATE_DIR", Path(TMP)), mock.patch.object(wayland.Gio, "bus_unown_name") as name, self.assertRaises(type(error)):
                Desktop().start()
            self.assertEqual(log, ["loaded", "unloaded tandem-desk-1"])
            name.assert_called_once()


if __name__ == "__main__":
    unittest.main()
