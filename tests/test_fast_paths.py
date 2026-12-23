"""Phase 2: talking over OpenView (echo cancellation, early stop), the change gate, the direct-way router,
local pointing, and the background desktop's own parts. No desktop and no model needed."""
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fakes import TMP, FakeBackend, FakeBrain, FakeOverlay, NoCalls, el, home_with_docs  # noqa: E402

from tandem import background, echo, router, voice  # noqa: E402
from tandem.agent import Agent, Options  # noqa: E402
from tandem.session import Session  # noqa: E402
from tandem.speech import Heard, Word  # noqa: E402
from tandem.voice import CHUNK, Listener, Mic, Speech  # noqa: E402


# ---------- echo cancellation and the listener ----------
DUMP = [{"type": "PipeWire:Interface:Node", "info": {"props": {"node.name": "alsa_input.usb-mic", "media.class": "Audio/Source"}}},
        {"type": "PipeWire:Interface:Node", "info": {"props": {"node.name": "echo-cancel-source", "media.class": "Audio/Source", "node.description": "Echo-Cancel Source"}}},
        {"type": "PipeWire:Interface:Node", "info": {"props": {"node.name": "echo-cancel-sink", "media.class": "Audio/Sink"}}},
        {"type": "PipeWire:Interface:Node", "info": {"props": {"node.name": "echo-cancel-capture", "media.class": "Stream/Input/Audio"}}}]


class EchoTest(unittest.TestCase):
    def test_a_pair_is_found_only_when_both_halves_are_there(self):
        self.assertEqual(echo.find(echo.nodes(DUMP)), {"source": "echo-cancel-source", "sink": "echo-cancel-sink"})
        self.assertIsNone(echo.find(echo.nodes(DUMP[:2])))           # a cleaned microphone without its speaker is no use
        self.assertIsNone(echo.find(echo.nodes(DUMP[:1])))

    def test_modes(self):
        with mock.patch.object(echo, "find", lambda props=None: {"source": "s", "sink": "k"}), mock.patch.object(sys, "platform", "linux"):
            self.assertEqual(echo.Setup("auto").resolve(), {"source": "s", "sink": "k"})
            self.assertIsNone(echo.Setup("off").resolve())
            self.assertIsNone(echo.Setup("auto", mic="other-mic").resolve())     # that pair listens to the default microphone
        loaded = []
        with mock.patch.object(echo, "find", lambda props=None: {"source": echo.SOURCE, "sink": echo.SINK} if loaded else None), \
                mock.patch.object(echo, "load", lambda mic=None: loaded.append(mic) or 42), \
                mock.patch.object(echo, "unload", lambda i: loaded.append(("unloaded", i))), mock.patch.object(sys, "platform", "linux"):
            s = echo.Setup("load", mic="usb")
            self.assertEqual(s.resolve(), {"source": echo.SOURCE, "sink": echo.SINK})
            s.close()
            self.assertEqual(loaded, ["usb", ("unloaded", 42)])        # loaded for the session, and gone again
        with mock.patch.object(echo, "find", lambda props=None: None), mock.patch.object(sys, "platform", "linux"), \
                mock.patch.object(echo, "load", lambda mic=None: self.fail("auto loaded a module")):
            self.assertIsNone(echo.Setup("auto").resolve())             # auto never loads anything

    def test_own_words_coming_back(self):
        said = "I found three flights to Lisbon. Should I book the cheapest one?"
        self.assertTrue(echo.echoes("three flights to Lisbon", said))
        self.assertTrue(echo.echoes("", said))
        self.assertFalse(echo.echoes("no, the other one", said))
        self.assertFalse(echo.echoes("stop", said))


class FakeVAD:
    def __init__(self): pass
    def reset(self): pass
    def prob(self, chunk): return 1.0 if float(np.abs(chunk).mean()) > 0.05 else 0.0


class FakeSTT:
    def __init__(self, text): self.text = text

    def hear(self, audio, name=True):
        return Heard(self.text, words=[Word(w, 0.9, 0.0) for w in self.text.split()])


class ListMic(Mic):
    def __init__(self, chunks):
        super().__init__()
        self.list = chunks

    def chunks(self):
        yield from self.list


def heard(text, *, barge_in, talking=True, loud=10, saying="I found three flights to Lisbon", level=0.3, echo=0.02,
          talked=10.0):
    loud_c, quiet_c = np.full(CHUNK, level, np.float32), np.zeros(CHUNK, np.float32)
    with mock.patch.object(voice, "StreamingVAD", FakeVAD):
        li = Listener(ListMic([quiet_c] * 5 + [loud_c] * loud + [quiet_c] * 40), stt=FakeSTT(text), barge_in=barge_in)
    li.saying = saying
    if talking:
        li.mute(60)                                   # OpenView is speaking all the while
        li.talk_started -= talked                     # for this long already, and what the canceller left was this loud
        li.echo_level = echo
    li.run()
    out = []
    while not li.events.empty():
        out.append(li.events.get())
    return out


class ListenerTest(unittest.TestCase):
    def test_without_echo_cancellation_the_microphone_is_deaf_while_openview_speaks(self):
        self.assertEqual(heard("stop", barge_in=False), [])
        self.assertEqual([e.kind for e in heard("stop", barge_in=False, talking=False)], ["start", "final"])

    def test_with_it_stop_is_heard_over_openviews_voice(self):
        ev = heard("stop", barge_in=True)
        self.assertEqual([(e.kind, e.over) for e in ev], [("start", True), ("final", True)])
        self.assertEqual(ev[-1].text, "stop")

    def test_its_own_voice_coming_back_is_dropped(self):
        ev = heard("three flights to Lisbon", barge_in=True)
        self.assertEqual(ev[-1].kind, "final")
        self.assertEqual(ev[-1].text, "")          # a final with no words only lets a paused task go on

    def test_its_own_words_are_taken_out_of_what_the_person_said(self):
        """21 December 2026, bench/fast_paths.py: at -20 dB of echo the microphone heard both voices at once, the
        whole sentence was dropped as an echo, and "stop" waited about 2 s for OpenView's voice to end."""
        ev = heard("I found three flights to Lisbon. Stop.", barge_in=True)
        self.assertEqual([e.text for e in ev if e.kind in ("partial", "final")][-1], "Stop.")
        self.assertTrue(all(e.text == "Stop." for e in ev if e.kind == "partial"))
        ev = heard("Three flights to Lisbon. No, the other one.", barge_in=True)
        self.assertEqual(ev[-1].text, "No, the other one.")
        ev = heard("I found three flights to Lisbon.", barge_in=False, talking=False)   # not over its voice: all kept
        self.assertEqual(ev[-1].text, "I found three flights to Lisbon.")

    def test_strip(self):
        s = echo.strip
        said = "I found three flights to Lisbon. The cheapest leaves at seven. Should I stop here?"
        self.assertEqual(s("I found three flights to Lisbon. Stop.", said), "Stop.")
        self.assertEqual(s("to Lisbon. Stop. The cheapest leaves", said), "Stop.")
        self.assertEqual(s("stop", said), "stop")                         # one word stays, even one it says
        self.assertEqual(s("the other one", said), "the other one")       # its words, not in its order
        self.assertEqual(s("Lisbon the cheapest", said), "")
        self.assertEqual(s("Wait, what?", ""), "Wait, what?")

    def test_what_the_canceller_leaves_of_its_voice_is_no_speech(self):
        """21 December 2026, bench/fast_paths.py: at -30 dB that rest cut OpenView off by itself in 3 of 3 tries."""
        self.assertEqual(heard("three flights to", barge_in=True, level=0.2, echo=0.1, loud=40), [])    # under 2.5 times its rest
        ev = heard("stop", barge_in=True, level=0.3, echo=0.1)                                        # a person, louder
        self.assertEqual([e.kind for e in ev], ["start", "final"])
        self.assertEqual(heard("stop", barge_in=True, talked=0.1, echo=0.0), [])   # its first half second only measures that rest
        self.assertEqual([e.kind for e in heard("stop", barge_in=True, level=0.2, talking=False)], ["start", "final"])


class FakeSpeaker:
    def __init__(self): self.hushed, self.said = 0, []
    def busy(self): return True
    def shutup(self): self.hushed += 1
    def say(self, text, block=False): self.said.append(text)


class EarlyStopTest(unittest.TestCase):
    def session(self, script, els=()):
        home, docs = home_with_docs()
        ov = FakeOverlay()
        s = Session(FakeBackend(els), FakeBrain(script), home, None, [str(docs)], Options(speed="fast"), overlay=ov, log=lambda t: None)
        return s, ov

    def test_stop_acts_on_the_first_words(self):
        s, ov = self.session([lambda: time.sleep(0.2) or {"action": "click", "id": 1}] * 30, [el(1, "button", "Next")])
        s.handle(Speech("final", "OpenView, go through the pages", time.time(), time.time()))
        time.sleep(0.2)
        s.handle(Speech("start", t=time.time()))
        s.handle(Speech("partial", "stop", time.time()))               # before the sentence is over
        self.assertTrue(s.agent.stop_event.is_set())
        n = len(ov.sent)
        s.handle(Speech("final", "stop", time.time(), time.time()))   # the whole sentence: nothing more to do
        self.assertFalse(any("Nothing is running" in str(m.get("text", "")) for m in ov.sent[n:]))
        s.handle(Speech("partial", "stop the music", time.time()))     # not only stop words: no early stop
        self.assertEqual(sum(1 for m in ov.sent if m.get("text") == "Stopping"), 1)

    def test_words_over_openviews_voice_make_it_quiet(self):
        s, ov = self.session([])
        s.speaker = FakeSpeaker()
        s.handle(Speech("partial", "no, the other one", time.time(), over=True))
        self.assertEqual(s.speaker.hushed, 1)
        s.handle(Speech("partial", "no, the other one", time.time(), over=False))   # not said over it: nothing to cut
        self.assertEqual(s.speaker.hushed, 1)


# ---------- the direct way ----------
class RouterTest(unittest.TestCase):
    def test_the_words(self):
        p = router.parse
        self.assertEqual(p("move report.pdf to Documents")["files"], ["report.pdf"])
        self.assertEqual(p("move report.pdf to the Documents folder")["to"], "~/Documents")
        self.assertEqual(p("copy ~/a.txt and b.txt to ~/Desktop")["files"], ["~/a.txt", "b.txt"])
        self.assertEqual(p("rename notes.txt to old-notes.txt")[("name")], "old-notes.txt")
        self.assertEqual(p("make a folder called Receipts in Documents")["path"], "~/Documents/Receipts")
        self.assertEqual(p("delete old.log")["to"], "the trash")
        self.assertEqual(p("list the files in Downloads")["what"], "list")
        self.assertEqual(p("how many files are in my Pictures folder")["what"], "count")
        self.assertEqual(p("make the clipboard upper case")["op"], "upper")
        self.assertEqual(p("remove the line breaks from the clipboard")["op"], "join")
        self.assertEqual(p("set B3 to 42")["rows"], [["42"]])
        self.assertEqual(p("put Total in cell A10")["cell"], "A10")
        self.assertEqual(p("type Sam into the Name field")["labels"], ["Name"])
        self.assertEqual(p("make a folder Receipts in Documents")["path"], "~/Documents/Receipts")
        self.assertEqual(p('type "salt and pepper" into the Notes field')["text"], "salt and pepper")
        for other in ("move the window to the left", "set A1 to bold", "delete the old photos", "open the browser",
                      "rename this file", "what is the weather in Lahore",
                      "make a folder Receipts in Documents and move the jpgs there",
                      "make a folder called Old, then move report.pdf into it", "delete old.log and empty the trash",
                      "type Sam into the Name field and send the form"):
            self.assertIsNone(p(other), other)

    def agent(self, brain=None, els=()):
        home = tempfile.mkdtemp(dir=TMP)
        for d in ("Documents", "Downloads", "Pictures"):
            Path(home, d).mkdir()
        roots = [str(Path(home, d)) for d in ("Documents", "Downloads", "Pictures")]
        from tandem.rewind import Rewind
        rw = Rewind("route-" + Path(home).name, roots)
        return Agent(FakeBackend(els), brain or NoCalls(), home=home, options=Options(speed="fast"), rewind=rw, allowed_roots=roots), home, rw

    def test_file_work_with_no_model_and_with_undo(self):
        a, home, rw = self.agent()
        Path(home, "Downloads/report.pdf").write_text("pdf")
        r = a.run("move report.pdf to Documents")
        self.assertEqual((r["status"], r.get("route")), ("done-quick", "files"), r)
        self.assertTrue(Path(home, "Documents/report.pdf").exists())
        rw.restore(0)                                                   # the task's snapshot puts it back
        self.assertTrue(Path(home, "Downloads/report.pdf").exists())
        self.assertFalse(Path(home, "Documents/report.pdf").exists())

    def test_outside_the_protected_folders_is_blocked(self):
        a, home, _ = self.agent()
        r = a.run("make a folder called Secret in ~/../etc")
        self.assertFalse(Path(home, "..", "etc", "Secret").exists())
        self.assertNotEqual(r["status"], "done-quick")

    def test_reading_a_folder_is_answered_here(self):
        a, home, _ = self.agent()
        for n in ("a.jpg", "b.jpg"):
            Path(home, "Pictures", n).write_text("x")
        Path(home, "Pictures/trip").mkdir()
        self.assertEqual(a.run("list the files in Pictures")["summary"], "~/Pictures: a.jpg, b.jpg, trip/.")
        self.assertEqual(a.run("how many files are in Pictures")["summary"], "~/Pictures holds 2 files and 1 folder.")
        self.assertIn("only look inside your home folder", router.inspect({"what": "list", "path": "/etc"}, home, __import__("tandem.osp", fromlist=["x"]).expand,
                                                                            __import__("tandem.osp", fromlist=["x"]).short))

    def test_the_clipboard(self):
        box = {"text": "Hello  World\n second line "}

        def run(argv, input=None, **kw):
            if input is None:
                return types.SimpleNamespace(stdout=box["text"])
            box["text"] = input
            return types.SimpleNamespace(stdout="")
        tools = (["read"], ["write"])
        self.assertIn("changed", router.clipboard("upper", tools, run))
        self.assertEqual(box["text"], "HELLO  WORLD\n SECOND LINE ")
        router.clipboard("join", tools, run)
        self.assertEqual(box["text"], "HELLO WORLD SECOND LINE")
        self.assertTrue(router.clipboard("upper", None if router.clipboard_tools() is None else tools, run).startswith(("NOT", "The clipboard")))

    def test_a_cell_only_with_a_sheet_in_front_and_a_field_by_its_label(self):
        a, home, _ = self.agent(brain=FakeBrain([{"action": "done", "summary": "the model did it"}]))
        self.assertIsNone(a._quick_for("set B3 to 42"))                # a web page in front: not a sheet
        page = [el(1, "entry", "Name", box=(10, 10, 200, 30)), el(2, "entry", "Email", box=(10, 60, 200, 30))]
        a2, _, _ = self.agent(els=page)
        r = a2.run("type Sam into the Name field")
        self.assertEqual(r["status"], "done-quick", r)
        self.assertIn(("type", "Sam"), a2.b.did)


# ---------- the change gate ----------
class Loading(FakeBackend):
    """A page that loads for `slow` seconds after its Search button is pressed, with a spinner that keeps moving."""

    def __init__(self, slow=2.6):
        super().__init__([el(1, "push button", "Search", box=(10, 10, 80, 30))])
        self.slow, self.pressed = slow, None

    def click(self, x, y, button="left", count=1, steps=1, duration=0.0, add=False):
        super().click(x, y, button, count)
        if self.pressed is None:
            self.pressed = time.time()

    def loading(self): return self.pressed is not None and time.time() - self.pressed < self.slow

    def frame(self):
        self.looks = getattr(self, "looks", 0) + 1
        v = (40 if self.looks % 2 else 200) if self.loading() else 120     # a spinner that has gone on at every look
        return np.full((40, 64, 3), v, np.uint8), time.time()

    def snapshot(self, max_elems=400):
        if self.pressed is None:
            return super().snapshot()
        if self.loading():
            return [el(1, "label", "Loading results", box=(10, 10, 200, 30))]
        return [el(1, "link", "Result one", box=(10, 10, 200, 30)), el(2, "link", "Result two", box=(10, 50, 200, 30))]


class Shopper(FakeBrain):
    """Waits while the page says it loads, then opens the first result."""

    def decide(self, obs, img=None):
        self.seen.append(obs)
        screen = obs.split("ELEMENTS:")[-1].split("HISTORY:")[0]
        history = obs.split("HISTORY:")[1] if "HISTORY:" in obs else ""
        if "'Search'" in screen:
            return {"action": "click", "id": 1}, 0.0, ""
        if "Loading" in screen:
            return {"action": "wait"}, 0.0, ""
        if "Result one" in screen and "'Result one' ->" not in history:
            return {"action": "click", "id": 1}, 0.0, ""
        return {"action": "done", "summary": "opened it"}, 0.0, ""


class ChangeGateTest(unittest.TestCase):
    def run_shop(self, gate):
        b = Loading()
        brain = Shopper()
        a = Agent(b, brain, home=tempfile.mkdtemp(dir=TMP), options=Options(speed="fast", change_gate=gate, done_check=False))
        t0 = time.time()
        r = a.run("search and open the first result")
        return r, len(brain.seen), time.time() - t0, sum(len(o) for o in brain.seen)

    def test_no_model_call_for_a_screen_that_still_loads(self):
        off, calls_off, _, chars_off = self.run_shop(False)
        on, calls_on, _, chars_on = self.run_shop(True)
        self.assertTrue(off["status"].startswith("done") and on["status"].startswith("done"), (off["status"], on["status"]))
        self.assertLess(calls_on, calls_off)
        self.assertLess(chars_on, chars_off)
        self.assertGreater(on["gate"]["settle_more_s"], 0.5)

    def test_a_wait_that_saw_nothing_change_is_extended_without_the_model(self):
        b = FakeBackend([el(1, "label", "Your file is being prepared")])
        brain = FakeBrain([{"action": "wait"}, {"action": "done", "summary": "still preparing"}])
        r = Agent(b, brain, home=tempfile.mkdtemp(dir=TMP), options=Options(speed="fast", done_check=False)).run("wait for the file")
        self.assertEqual(r["gate"]["local_waits"], 1)
        self.assertIn("OpenView waited on by itself", brain.seen[-1])


# ---------- pointing on this computer ----------
class GroundingTest(unittest.TestCase):
    def agent(self, grounding, p):
        a = Agent(FakeBackend([]), FakeBrain([]), home=tempfile.mkdtemp(dir=TMP), options=Options(grounding=grounding))
        a.eyes = types.SimpleNamespace(can_find=lambda: p is not False, finder=types.SimpleNamespace(find=lambda cut, what: p, seconds=0.1))
        a._rec = types.SimpleNamespace(event=lambda *x, **k: None)
        return a

    def test_local_never_asks_a_cloud_model_to_point(self):
        a = self.agent("local", False)
        with mock.patch("tandem.agent.cloud.is_cloud", lambda b: True):
            a.brain.sees = True
            self.assertIsNone(a._finder())
            a.o.grounding = "auto"
            self.assertIsNotNone(a._finder())                            # the old way: the cloud model points

    def test_verify_checks_the_models_point_here(self):
        self.assertEqual(self.agent("verify", (32, 20))._verify_point(320, 200, "the gear icon"), "")        # frame 64x40 is 640x400
        self.assertIn("away from that point", self.agent("verify", (32, 20))._verify_point(60, 60, "the gear icon"))
        self.assertIn("did not find", self.agent("verify", None)._verify_point(320, 200, "the gear icon"))
        self.assertEqual(self.agent("verify", False)._verify_point(60, 60, "the gear icon"), "")             # nothing installed: no check


# ---------- the background desktop's own parts ----------
@unittest.skipIf(sys.platform == "win32", "the background desktop is Linux only")
class BackgroundPartsTest(unittest.TestCase):
    def test_programs_get_the_real_home_and_a_profile_of_their_own(self):
        bg = background.Background(home="/home/someone", base=Path(TMP, "bgtest"))
        bg.env = {"XDG_RUNTIME_DIR": str(bg.dir / "run"), "WAYLAND_DISPLAY": "tw-61", "HOME": str(bg.home),   # as after start()
                  "DBUS_SESSION_BUS_ADDRESS": f"unix:path={bg.dir}/bus"}
        with mock.patch.dict("os.environ", {"WAYLAND_DISPLAY": "wayland-0", "XDG_RUNTIME_DIR": "/run/user/1000", "DISPLAY": ":0"}):
            env = bg.app_env("plain")
        self.assertEqual((env["HOME"], env["XDG_CONFIG_HOME"]), ("/home/someone", "/home/someone/.config"))      # the user's files
        self.assertEqual((env["WAYLAND_DISPLAY"], env["XDG_RUNTIME_DIR"]), ("tw-61", str(bg.dir / "run")))        # never the real screen
        self.assertNotIn("DISPLAY", env)
        self.assertTrue(env["DBUS_SESSION_BUS_ADDRESS"].endswith(f"{bg.dir}/bus"))
        from tandem.launcher import DATA as LDATA, DesktopLauncher
        with mock.patch.object(DesktopLauncher, "argv", lambda self, app, args, profile="": ["chrome", f"--user-data-dir={LDATA / 'browser-profile'}-chrome"]):
            argv = background.launcher(bg).argv("browser", ())
        self.assertEqual(argv[1], f"--user-data-dir={background.DATA / 'background-browser'}-chrome")
        self.assertNotIn(str(LDATA / "browser-profile"), " ".join(argv))     # never the real desktop's OpenView browser
        self.assertFalse(background.launcher(bg).my_browser)

    def test_the_island_gets_a_live_picture_and_the_questions(self):
        t = background.thumbnail(np.zeros((800, 1280, 3), np.uint8))
        self.assertEqual((t["w"], t["h"]), (240, 150))
        ov = FakeOverlay(answer=True)
        pv = background.Preview(FakeBackend([]), ov, every=0.02)
        pv.start()
        t0 = time.time()
        while pv.sent < 2 and time.time() - t0 < 5:
            time.sleep(0.02)
        pv.stop()
        self.assertGreater(pv.sent, 1)
        self.assertEqual(ov.sent[-1], {"preview": None})
        from tandem.safety import CONFIRM, Decision
        ok = background.island_confirm(ov, 5)(Decision(CONFIRM, "this may send a message", "send"), {"action": "click", "id": 1})
        self.assertTrue(ok)
        self.assertIn("background desktop", ov.asked[-1])


if __name__ == "__main__":
    unittest.main()
