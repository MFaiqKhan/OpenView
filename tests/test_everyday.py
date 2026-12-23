"""Everyday commands that need no model: opening programs, the window in front, the sound, music, the time, screenshots."""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fakes import TMP, FakeBackend, FakeBrain, FakeOverlay, NoCalls, el, home_with_docs  # noqa: E402

from tandem import apps, everyday, headstart, osp, quick, voice  # noqa: E402
from tandem.agent import Agent, Options  # noqa: E402
from tandem.aim import Still  # noqa: E402
from tandem.apps import App  # noqa: E402
from tandem.session import Session  # noqa: E402
from tandem.voice import Speech  # noqa: E402

HERE = [App("kitty", ["kitty"], {"kitty", "terminal emulator"}, {"TerminalEmulator"}, "", True),
        App("Alacritty", ["alacritty"], {"alacritty", "terminal"}, {"TerminalEmulator"}, "", True),
        App("Discord", ["discord"], {"discord", "com.discordapp.discord", "internet messenger"}, {"Network"}),
        App("Discover", ["plasma-discover"], {"discover", "org.kde.discover", "software center"}, {"System"}),
        App("Visual Studio Code", ["code"], {"visual studio code", "code", "text editor"}, {"IDE"}, "code"),
        App("LibreOffice Calc", ["libreoffice", "--calc"], {"libreoffice calc", "spreadsheet"}, {"Spreadsheet"}, "libreoffice-calc"),
        App("KCalc", ["kcalc"], {"kcalc", "org.kde.kcalc", "scientific calculator"}, {"Calculator"})]


def win(i, title, app, **kw):
    return {"id": i, "title": title, "app": app, "pid": 100 + i, "box": (10, 20, 300, 200), "active": False, "min": False, **kw}


class Programs(unittest.TestCase):
    """Every test here sees the same installed programs, whatever this computer has."""
    def setUp(self):
        self.enterContext(mock.patch.object(apps, "_found", (time.time() + 1e6, HERE)))
        self.enterContext(mock.patch.object(apps, "_usual", lambda kind, hit: next((a for a in hit if a.name == "kitty"), None) if kind == "TerminalEmulator" else None))


class WordsTest(Programs):
    def test_programs(self):
        for said, app, name in (("open the terminal", "terminal", "The terminal is open."), ("Open Discord.", "Discord", "Discord is open."), ("launch VS Code", "Visual Studio Code", "Visual Studio Code is open."),
                                ("please open the calculator", "calculator", "The calculator is open."), ("start the text editor", "text editor", "The text editor is open."),
                                ("open the spreadsheet app", "spreadsheet", "The spreadsheet is open."), ("open discover app", "Discover", "Discover is open."), ("open firefox", "firefox", "Firefox is open.")):
            q = quick.parse(said) or {}
            self.assertEqual((q.get("action"), q.get("app"), q.get("said")), ("open_app", app, name), said)
        self.assertEqual(apps.exact("terminal").name, "kitty")                     # the one the user's desktop is set to

    def test_what_is_left_to_the_model(self):
        for said in ("open the spreadsheet", "open discover", "open the settings", "open my email", "open the presentation", "open downloads", "open the menu", "open budget.xlsx",
                     "open the file", "open code", "open the link", "open the terminal and type ls", "open a new terminal", "open photoshop", "run the tests", "start the timer",
                     "close the dialog", "close this file", "close the menu", "close all tabs", "close it", "switch to dark mode", "switch to the second tab", "what time is the meeting",
                     "what is the date of the invoice", "set the volume to 140", "volume of the box", "play tetris", "play the next level", "take a screenshot and send it to Ali",
                     "make the window title red", "lock the file", "turn it off", "the terminal", "mute the tab", "set the alarm to 40", "stop", "pause", "continue", "next", "play"):
            self.assertIsNone(quick.parse(said), said)

    def test_sound_music_windows_and_the_time(self):
        for said, op, more in (("volume up", "volume", {"by": 10}), ("turn it down a bit", "volume", {"by": -5}), ("make it louder", "volume", {"by": 10}), ("a little quieter", "volume", {"by": -5}),
                               ("set the volume to 40 percent", "volume", {"to": 40}), ("volume forty five", "volume", {"to": 45}), ("volume 30%", "volume", {"to": 30}), ("full volume", "volume", {"to": 100}),
                               ("mute", "mute", {}), ("turn the sound back on", "unmute", {}), ("pause the music", "pause", {}), ("stop the video", "pause", {}), ("resume the song", "play", {}),
                               ("next song please", "next", {}), ("close this window", "close", {}), ("close the window", "close", {}), ("minimise the window", "minimize", {}), ("maximize this window", "maximize", {}),
                               ("go full screen", "fullscreen", {}), ("show me the desktop", "desktop", {}), ("minimize everything", "desktop", {}), ("what time is it", "time", {}), ("What's the time?", "time", {}),
                               ("what day is it today", "date", {}), ("how much battery is left", "battery", {}), ("lock the screen", "lock", {}), ("take a screenshot", "screenshot", {"of": "screen"}),
                               ("take a screenshot of this window", "screenshot", {"of": "window"}), ("close the terminal", "close", {"name": "terminal"}), ("close the file manager", "close", {"name": "file manager"}), ("switch back to the budget window", "switch", {"name": "budget"})):
            q = quick.parse(said) or {}
            self.assertEqual((q.get("action"), q.get("op")), ("everyday", op), said)
            self.assertEqual({k: q.get(k) for k in more}, more, said)

    def test_numbers_as_people_say_them(self):
        self.assertEqual([everyday.number(x) for x in ("40", "forty", "forty five", "forty-five", "a hundred", "half", "seven", "forty eleven", "five forty", "many")],
                         [40, 40, 45, 45, 100, 50, 7, None, None, None])

    def test_how_long_openview_waits_after_them(self):
        for said, want in (("OpenView, volume up", voice.QUICK_PAUSE), ("OpenView, what time is it", voice.QUICK_PAUSE), ("OpenView, open the terminal", voice.PAUSE),      # "... and type ls" may follow
                           ("OpenView, close the terminal", voice.PAUSE), ("volume up", voice.PAUSE)):
            self.assertEqual(voice.pause_needed(said), want, said)
        self.assertEqual(voice.called_for("volume up and the next guest"), None)          # more may come
        self.assertEqual(voice.called_for("volume up. And the next guest"), "volume up.")
        self.assertEqual(voice.called_for("volume up", same=voice.QUICK_PAUSE), "volume up")
        self.assertIsNone(voice.called_for("close the"))

    def test_only_a_picture_of_the_screen_can_be_undone(self):
        self.assertFalse(quick.changes_nothing(quick.parse("take a screenshot")))
        self.assertTrue(quick.changes_nothing(quick.parse("volume up")))

    def test_the_program_a_task_begins_in(self):
        for goal, want in (("Open the terminal and show me the disk space", "terminal"), ("please open the text editor, write a poem about the sea", "text editor"), ("start kcalc and work out 17 times 23", "KCalc"),
                           ("open the calculator then add the numbers", "calculator"), ("open Discover and look for a video player", ""), ("open the browser and go to bbc.com", ""),
                           ("open the report and read it", ""), ("write a poem in the text editor", ""), ("open the terminal", "")):
            self.assertEqual(headstart.program_to_open(goal), want, goal)


class ListTest(unittest.TestCase):
    """The list of installed programs."""
    @unittest.skipIf(osp.WINDOWS, "Linux program files")
    def test_only_changed_entries_are_read_again_and_a_starter_is_no_name(self):
        d = Path(tempfile.mkdtemp(dir=TMP), "applications")
        d.mkdir()
        entry = "[Desktop Entry]\nType=Application\nName={}\nExec={} -m thing\n"
        (d / "org.example.gui.desktop").write_text(entry.format("Weather", "python3"))
        (d / "note.desktop").write_text(entry.format("Notes", "true"))
        with mock.patch.object(apps, "_folders", lambda: [d]), mock.patch.object(apps, "_read", {}), mock.patch.object(apps, "read_entry", side_effect=apps.read_entry) as read:
            first = apps._linux()
            self.assertEqual((sorted(a.name for a in first), read.call_count), (["Notes", "Weather"], 2))
            weather = next(a for a in first if a.name == "Weather")
            self.assertFalse(weather.names & {"python3", "gui"}, weather.names)
            apps._linux()
            self.assertEqual(read.call_count, 2)
            (d / "note.desktop").write_text(entry.format("Notebook", "true"))
            self.assertEqual((sorted(a.name for a in apps._linux()), read.call_count), (["Notebook", "Weather"], 3))

    @unittest.skipIf(osp.WINDOWS, "a KDE setting")
    def test_the_terminal_of_the_users_desktop(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        (d / "kdeglobals").write_text("[General]\nTerminalApplication=alacritty\n")
        with mock.patch.dict("os.environ", {"XDG_CONFIG_HOME": str(d)}):
            self.assertEqual(apps.exact("the terminal", HERE).name, "Alacritty")
        with mock.patch.dict("os.environ", {"XDG_CONFIG_HOME": str(d / "none"), "TERMINAL": "kitty"}):
            self.assertEqual(apps.exact("terminal", HERE).name, "kitty")

    def test_an_old_list_is_good_enough_while_a_new_one_is_made(self):
        made = threading.Event()
        with mock.patch.object(apps, "_found", (0.0, HERE)), mock.patch.object(apps, "_linux", lambda: made.set() or HERE[:1]), mock.patch.object(apps, "_windows", lambda: made.set() or HERE[:1]), \
                mock.patch.object(apps, "_mac", lambda: made.set() or HERE[:1]):
            self.assertIs(apps.installed(), HERE)
            self.assertTrue(made.wait(3))
            t0 = time.time()
            while apps._found[1] is HERE and time.time() - t0 < 3:
                time.sleep(0.01)
            self.assertEqual(apps.installed(), HERE[:1])


class Desk(FakeBackend):
    """A desktop with several windows."""
    def __init__(self, wins, **kw):
        super().__init__(**kw)
        self.wins, self.ops = list(wins), []

    def windows(self): return [dict(w) for w in self.wins]
    def active_window(self): return next((dict(w) for w in self.wins if w["active"]), None)

    def focus_window(self, title, wid=None):
        self.ops.append(("focus", wid))
        return True

    def window_op(self, op, wid=None):
        self.ops.append((op, wid))
        if op == "close" and wid != 9:             # number 9 asks something first
            self.wins = [w for w in self.wins if w["id"] != wid]


class WindowsTest(Programs):
    def setUp(self):
        super().setUp()
        self.b = Desk([win(1, "~ : fish", "kitty"), win(2, "budget.xlsx \u2014 LibreOffice Calc", "libreoffice-calc"), win(3, "Inbox - Mozilla Firefox", "firefox"),
                       win(4, "News - Mozilla Firefox", "firefox", active=True), win(5, "notes.txt - Mousepad", "org.xfce.mousepad", min=True)])

    def said(self, text):
        q = everyday.ready(quick.parse(text), self.b)
        return None if q is None else everyday.do(q, self.b, TMP) if q["action"] == "everyday" else q

    def test_which_window_is_meant(self):
        names = lambda n: [w["id"] for w in everyday.called(n, self.b.windows())]  # noqa: E731
        for name, want in (("terminal", [1]), ("the terminal", [1]), ("firefox", [3, 4]), ("my browser", [3, 4]), ("budget", [2]), ("LibreOffice Calc", [2]), ("text editor", [5]), ("notes", [5]), ("discord", []), ("chrome", [])):
            self.assertEqual(names(name), want, name)

    def test_a_page_is_not_its_browser_and_a_word_is_not_a_window(self):
        self.b.wins = [win(1, "Lo-fi beats - YouTube - Google Chrome", "google-chrome"), win(2, "Learn French - Duolingo - Google Chrome", "google-chrome"), win(3, "letter.txt - Kate", "org.kde.kate"),
                       win(4, "*plan for May - Notes", "org.kde.notes", active=True)]
        for text in ("close YouTube", "quit youtube", "close the letter from the bank", "switch to french", "change to dark", "close the plan"):
            self.assertIsNone(self.said(text), text)                         # YouTube is one tab of that window
        self.assertEqual(self.said("switch to YouTube"), "Lo-fi beats - YouTube - Google Chrome is in front.")
        self.assertEqual(self.said("switch to the french window"), "Learn French - Duolingo - Google Chrome is in front.")
        self.assertEqual(self.said("close the letter"), "Closed: letter.txt - Kate.")
        self.assertEqual(self.said("close plan for May"), "Closed: *plan for May - Notes.")

    def test_closing(self):
        self.assertEqual(self.said("close this window"), "Closed: News - Mozilla Firefox.")
        self.assertEqual(self.said("close the terminal"), "Closed: ~ : fish.")
        self.assertEqual([o for o in self.b.ops], [("close", 4), ("close", 1)])
        self.b.wins.append(win(9, "letter.odt", "libreoffice-writer"))
        with mock.patch.object(everyday.time, "sleep", lambda s: None):
            self.assertIn("still open", self.said("close the letter window"))
        self.b.wins += [win(11, "a", "kitty"), win(12, "b", "kitty")]
        self.assertIsNone(self.said("close the terminal"))                    # two of them: which one?
        self.assertIsNone(self.said("close discord"))                         # not open at all

    def test_switching(self):
        self.assertEqual(self.said("switch to the terminal"), "~ : fish is in front.")
        self.assertEqual(self.said("switch to firefox"), "Inbox - Mozilla Firefox is in front.")      # the other one of the two
        self.assertEqual(self.said("switch to the text editor"), "notes.txt - Mousepad is in front.")  # a minimized window comes back
        self.assertEqual(self.b.ops, [("focus", 1), ("focus", 3), ("focus", 5)])
        self.assertEqual(self.said("switch to discord")["app"], "Discord")    # not open yet: it is opened
        self.assertIsNone(self.said("switch to french"))
        self.b.wins.append(win(6, "budget - Files", "org.kde.dolphin"))
        self.assertIsNone(self.said("switch to budget"))                      # two programs show something with that name

    def test_the_rest_of_the_window_commands(self):
        for text, op in (("minimize this window", "minimize"), ("maximize the window", "maximize"), ("make this window smaller", "restore"), ("full screen", "fullscreen")):
            self.assertFalse(self.said(text).startswith("NOT"), text)
            self.assertEqual(self.b.ops[-1], (op, 4))
        self.said("show the desktop")
        self.assertEqual(self.b.ops[-1], ("desktop", None))
        self.assertTrue(everyday.do({"op": "minimize", "wid": 1, "title": "x"}, FakeBackend(), TMP).startswith("NOT done"))     # a desktop that cannot do it


@unittest.skipIf(osp.WINDOWS, "Windows has keys for it")
class SoundTest(unittest.TestCase):
    def speakers(self, tool, vol, muted=False):
        self.state, self.ran = [vol, muted], []

        def run(*a):
            self.ran.append(a)
            if a[1] == "get-volume":
                return f"Volume: {self.state[0] / 100:.2f}{' [MUTED]' if self.state[1] else ''}\n"
            if a[1] == "get-sink-volume":
                return f"Volume: front-left: 1 / {self.state[0]}% / -1 dB, front-right: 1 / {self.state[0]}% / -1 dB"
            if a[1] == "get-sink-mute":
                return f"Mute: {'yes' if self.state[1] else 'no'}\n"
            if a[1] in ("set-mute", "set-sink-mute"):
                self.state[1] = a[-1] == "1"
            if a[1] == "set-volume":
                self.state[0] = round(float(a[-1]) * 100)
            if a[1] == "set-sink-volume":
                self.state[0] = int(a[-1].rstrip("%"))
            return ""
        return lambda text: everyday._sound(everyday.parse(text), None, run, lambda name: name if name == tool else None)

    def test_louder_quieter_and_exact(self):
        for tool in ("wpctl", "pactl"):
            say = self.speakers(tool, 45)
            self.assertEqual([say(t) for t in ("volume up", "a bit quieter", "set the volume to 20", "volume down", "volume down", "volume down")],
                             ["Volume 55 percent.", "Volume 50 percent.", "Volume 20 percent.", "Volume 10 percent.", "Volume 0 percent.", "Volume 0 percent."], tool)
            say = self.speakers(tool, 95)
            self.assertEqual(say("volume up"), "Volume 100 percent.")
            say = self.speakers(tool, 130)
            self.assertEqual((say("volume up"), say("volume down")), ("Volume 130 percent.", "Volume 100 percent."))     # never quieter from "louder"

    def test_mute_and_back(self):
        for tool in ("wpctl", "pactl"):
            say = self.speakers(tool, 45)
            self.assertEqual((say("mute"), self.state), ("Muted.", [45, True]))
            self.assertEqual((say("mute"), self.state), ("Muted.", [45, True]))        # said twice: still muted
            say("volume up")
            self.assertEqual(self.state, [55, False])                                  # louder means audible
            say("mute"), say("volume down")
            self.assertEqual(self.state, [45, True])
            self.assertEqual((say("unmute"), self.state), ("The sound is on, volume 45 percent.", [45, False]))

    def test_no_sound_system(self):
        self.assertTrue(everyday._sound({"op": "mute"}, None, lambda *a: None, lambda n: None).startswith("NOT done"))


class Reply:
    def __init__(self, *v): self.v = v
    def unpack(self): return self.v


@unittest.skipIf(osp.WINDOWS, "Windows has keys for it")
class MusicTest(unittest.TestCase):
    def bus(self, **players):
        self.did = []

        class Bus:
            def call_sync(s, name, path, iface, method, args, *_):
                short = name.rsplit(".", 1)[-1]
                if method == "ListNames":
                    return Reply(["org.kde.x", "org.mpris.MediaPlayer2.playerctld", *("org.mpris.MediaPlayer2." + n for n in players)])
                if method == "Get":
                    return Reply(players[short])
                self.did.append((short, method))
                return Reply()
        return Bus()

    def say(self, text, bus):
        try:
            import gi  # noqa: F401
        except ImportError:
            self.skipTest("no GLib here")
        return everyday._media(everyday.parse(text), None, bus)

    def test_the_player_that_plays_is_meant(self):
        b = self.bus(spotify="Paused", firefox="Playing")
        self.assertEqual((self.say("pause the video", b), self.did), ("Paused.", [("firefox", "Pause")]))
        self.assertEqual((self.say("play the music", b), self.did[1:]), ("It is playing already.", []))
        self.assertEqual((self.say("next song", b), self.did[1:]), ("Next one.", [("firefox", "Next")]))
        b = self.bus(spotify="Paused", vlc="Stopped")
        self.assertEqual((self.say("resume the music", b), self.did), ("Playing.", [("spotify", "Play")]))
        self.assertEqual((self.say("pause the music", b), self.did[1:]), ("Nothing is playing.", []))
        self.assertEqual(self.say("play the music", self.bus()), "There is nothing paused that I could play.")


class RestTest(Programs):
    @unittest.skipIf(osp.WINDOWS, "the folder of Linux")
    def test_battery(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        self.assertEqual(everyday.battery(str(d)), "This computer has no battery.")
        for name, files in (("AC", {"type": "Mains"}), ("hidpp_battery_0", {"type": "Battery", "scope": "Device", "capacity": "5"}), ("wBAT0", {"type": "Battery", "capacity": "83", "status": "Charging"})):
            (d / name).mkdir()
            for f, text in files.items():
                (d / name / f).write_text(text + "\n")
        self.assertEqual(everyday.battery(str(d)), "The battery is at 83 percent, and it is charging.")

    def test_time_and_date(self):
        with mock.patch.object(everyday.time, "localtime", lambda *a: time.struct_time((2026, 12, 5, 9, 7, 0, 5, 339, 0))), mock.patch.object(everyday.time, "strftime", lambda f: {"%H:%M": "09:07", "%A": "Saturday", "%B %Y": "December 2026"}[f]):
            self.assertEqual((everyday.do({"op": "time"}, None, TMP), everyday.do({"op": "date"}, None, TMP)), ("It is 09:07.", "Today is Saturday, 5 December 2026."))

    def test_a_picture_of_the_screen_or_of_one_window(self):
        from PIL import Image
        home = Path(tempfile.mkdtemp(dir=TMP))
        px = np.zeros((400, 640, 4), np.uint8)
        px[20:220, 10:310] = (255, 0, 0, 255)                     # the window, blue in the order the screen gives it (BGRx)
        b = Desk([win(1, "A", "kitty", active=True)])
        b.still = lambda fresh=False: Still(px, "BGRx")
        with mock.patch.dict("os.environ", {"XDG_CONFIG_HOME": str(home / "none")}):
            said = everyday.do(quick.parse("take a screenshot"), b, str(home))
            said2 = everyday.do(quick.parse("take a screenshot of this window"), b, str(home))
        self.assertTrue(said.startswith("Saved as Screenshot ") and said.endswith(".png in ~/Pictures."), said)
        files = sorted((home / "Pictures").glob("*.png"), key=lambda p: p.stat().st_mtime_ns)
        self.assertEqual((len(files), said != said2), (2, True))
        whole, part = (Image.open(f) for f in files)
        self.assertEqual((whole.size, part.size), ((640, 400), (300, 200)))
        self.assertEqual((whole.getpixel((12, 25)), whole.getpixel((0, 0)), part.getpixel((0, 0))), ((0, 0, 255), (0, 0, 0), (0, 0, 255)))

    @unittest.skipIf(osp.WINDOWS, "the folder of Linux")
    def test_the_picture_folder_in_the_users_language(self):
        home = Path(tempfile.mkdtemp(dir=TMP))
        (home / ".config").mkdir()
        (home / ".config" / "user-dirs.dirs").write_text('XDG_PICTURES_DIR="$HOME/Bilder"\n')
        with mock.patch.dict("os.environ"):
            __import__("os").environ.pop("XDG_CONFIG_HOME", None)
            self.assertEqual(everyday.pictures(str(home)), home / "Bilder")
            (home / "Bilder" / "Screenshots").mkdir(parents=True)
            self.assertEqual(everyday.pictures(str(home)), home / "Bilder" / "Screenshots")


class Opens:
    """A launcher whose program shows its window a moment after it was started."""
    my_browser = False

    def __init__(self, b, after=0.15): self.b, self.after, self.calls = b, after, []

    def __call__(self, app, *args):
        self.calls.append((app, *args))
        threading.Timer(self.after, lambda: self.b.wins.append(win(50 + len(self.calls), f"New {app}", app.lower())) or self.front()).start()

    def front(self):
        for w in self.b.wins:
            w["active"] = w is self.b.wins[-1]


class AgentTest(Programs):
    def agent(self, goal, brain=None, els=(), mode="drive", **kw):
        b = Desk([win(1, "Page", "firefox", active=True)], els=els)
        self.go = Opens(b)
        home, docs = home_with_docs()
        a = Agent(b, brain or NoCalls(), home=home, launcher=self.go, options=Options(speed="fast", mode=mode, **kw), allowed_roots=[str(docs)])
        return a, b, a.run(goal)

    def test_a_program_opens_without_the_model(self):
        a, b, r = self.agent("open the calculator")
        self.assertEqual((r["status"], r["summary"], self.go.calls), ("done-quick", "The calculator is open.", [("calculator",)]))

    def test_the_model_decides_when_the_window_has_something_of_that_name(self):
        brain = FakeBrain([{"action": "done", "summary": "clicked it"}])
        a, b, r = self.agent("open discord", brain, [el(1, "link", "Discord")])
        self.assertEqual((len(brain.seen) > 0, self.go.calls), (True, []))
        a, b, r = self.agent("open discord", None, [el(1, "link", "Discord help"), el(2, "text", "Discord")])      # not a control of that name
        self.assertEqual((r["status"], self.go.calls), ("done-quick", [("Discord",)]))

    def test_everyday_commands_ask_nobody(self):
        a, b, r = self.agent("close this window")
        self.assertEqual((r["status"], r["summary"], b.ops, r["aloud"]), ("done-quick", "Closed: Page.", [("close", 1)], False))
        a, b, r = self.agent("what time is it?")
        self.assertEqual((r["status"], r["aloud"]), ("done-quick", True))
        a, b, r = self.agent("close this window", dry_run=True)
        self.assertEqual(b.ops, [])

    def test_guide_mode_touches_no_window(self):
        brain = FakeBrain([{"action": "done", "summary": "look here"}])
        a, b, r = self.agent("close this window", brain, mode="guide")
        self.assertEqual(b.ops, [])
        self.assertTrue(brain.seen)
        a, b, r = self.agent("what time is it", mode="guide")
        self.assertEqual(r["status"], "done-quick")

    def test_a_task_that_begins_with_a_program_opens_it_before_the_model_is_asked(self):
        brain = FakeBrain([{"action": "done", "summary": "ok"}])
        brain.series = True
        a, b, r = self.agent("open the terminal and show me the disk space", brain)
        self.assertEqual(self.go.calls, [("terminal",)])
        self.assertIn("New terminal", brain.seen[0])                  # its window stands there at the first question


class SessionTest(Programs):
    def make(self, brain=None, els=()):
        home, docs = home_with_docs()
        b = Desk([win(1, "Page", "firefox", active=True)], els=els)
        self.go, self.ov, self.spoken = Opens(b), FakeOverlay(), []
        s = Session(b, brain or NoCalls(), home, self.go, [str(docs)], Options(speed="fast"), overlay=self.ov, log=lambda t: None)
        s.speaker = mock.Mock(say=self.spoken.append, busy=lambda: False)
        self.addCleanup(lambda: s.running() and (s.stop_task("test"), s.worker.join(5)))
        return s, b

    def end(self, s, text): s.handle(Speech("final", text, time.time(), time.time()))

    def drain(self, s, t=6):
        t0 = time.time()
        while (s.running() or s.result is not None) and time.time() - t0 < t:
            if not s.running() and s.result is not None:
                s._finish()
            time.sleep(0.01)

    def test_a_program_starts_in_the_pause_after_its_name_and_only_once(self):
        s, b = self.make()
        s.handle(Speech("start", t=time.time()))
        s.handle(Speech("partial", "OpenView, open the calculator", time.time()))          # half said: "... page"?
        time.sleep(0.05)
        self.assertEqual(self.go.calls, [])
        s.handle(Speech("partial", "OpenView, open the calculator", time.time(), quiet=True))
        time.sleep(0.05)
        self.assertEqual(self.go.calls, [("calculator",)])
        self.end(s, "OpenView, open the calculator.")
        self.drain(s)
        self.assertEqual((s.history[-1]["status"], self.go.calls, self.spoken), ("done-quick", [("calculator",)], []))

    def test_the_program_of_a_longer_request_is_not_started_twice_either(self):
        brain = FakeBrain([{"action": "done", "summary": "ok"}])
        brain.series = True
        s, b = self.make(brain)
        s.handle(Speech("start", t=time.time()))
        s.handle(Speech("partial", "OpenView, open the calculator", time.time(), quiet=True))
        self.end(s, "OpenView, open the calculator and work out 3 times 14.")
        self.drain(s)
        self.assertEqual(self.go.calls, [("calculator",)])
        self.assertIn("New calculator", brain.seen[0])

    def test_nothing_starts_early_that_was_not_asked_for(self):
        s, b = self.make()
        s.handle(Speech("start", t=time.time()))
        for text in ("OpenView, don't open the text editor", "OpenView, close the terminal", "open the calculator", "OpenView, open the menu",
                     "OpenView, open the terminal"):          # a menu or a button of the window in front may have that name: the task looks first
            s.handle(Speech("partial", text, time.time(), quiet=True))
        time.sleep(0.05)
        self.assertEqual(self.go.calls, [])

    def test_a_question_is_answered_aloud_and_an_order_silently(self):
        s, b = self.make()
        self.end(s, "OpenView, what time is it?")
        self.drain(s)
        self.assertRegex(" ".join(self.spoken), r"It is \d\d:\d\d")
        self.spoken.clear()
        self.end(s, "OpenView, minimize this window")
        self.drain(s)
        self.assertEqual((b.ops, self.spoken), ([("minimize", 1)], []))
        self.end(s, "OpenView, close this window")          # also right after another task, where short words often mean that one
        self.drain(s)
        self.assertEqual(b.ops[-1], ("close", 1))

    def working(self):
        s, b = self.make(FakeBrain([lambda: time.sleep(0.05) or {"action": "click", "id": 1}] * 80 + [{"action": "done", "summary": "ok"}]), [el(1, "button", "Next")])
        self.end(s, "OpenView, go through all the pages")
        time.sleep(0.1)
        self.spoken.clear()
        return s, b

    def test_the_sound_changes_while_a_task_runs_and_the_task_does_not_notice(self):
        s, b = self.working()
        with mock.patch.object(everyday, "_sound", lambda q, b: "Volume 30 percent."):
            s.handle(Speech("start", t=time.time()))
            self.end(s, "OpenView, volume down")
        self.assertEqual((s.agent.extra_user_text, s.agent.pause_event.is_set(), s.queue), ([], False, []))
        self.end(s, "OpenView, what time is it?")
        self.assertRegex(" ".join(self.spoken), r"It is \d\d:\d\d")
        self.assertTrue(s.running())

    def test_a_paused_task_stays_paused_until_continue(self):
        s, b = self.working()
        self.end(s, "OpenView, pause")
        for text in ("OpenView, what did you change?", "OpenView, what time is it?", "OpenView, open the calculator and work out 17 times 23"):
            s.handle(Speech("start", t=time.time()))
            self.end(s, text)
            self.assertTrue(s.agent.pause_event.is_set() and s.paused_by_user(), text)
        self.assertEqual(len(s.queue), 1)
        self.end(s, "OpenView, continue")
        self.assertFalse(s.agent.pause_event.is_set())


if __name__ == "__main__":
    unittest.main()
