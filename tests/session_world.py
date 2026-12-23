"""A real Session and a real Agent with a stand-in screen, model, island and voice. Nothing reaches the real desktop:
Quiet replaces the sound, the clipboard, the changes window and the notifications while a test runs. For test_said.py."""
import threading
import time
import types
import unittest
from unittest import mock

from tests.fakes import FakeBackend, FakeOverlay, el, home_with_docs      # first: it points the data and trash folders at a temporary place

from tandem import app as app_mod, everyday, router
from tandem.agent import Options
from tandem.session import Session
from tandem.voice import Speech

SIDS, LOCK = set(), threading.Lock()


class Quiet(unittest.TestCase):
    """A test with worlds: closed again at its end."""

    def setUp(self):
        for where, name, new in ((app_mod, "launch", lambda *a, **k: None), (app_mod, "notify", lambda *a, **k: None), (router, "clipboard_tools", lambda: None),
                                 (everyday, "do", lambda q, b, home: "It is ten past four." if q["op"] == "time" else f"({q['op']})")):
            p = mock.patch.object(where, name, new)
            p.start()
            self.addCleanup(p.stop)

    def world(self, *a, **k):
        w = World(*a, **k)
        self.addCleanup(w.close)
        return w


class Screen(FakeBackend):
    """hand: when the user's hand was on the mouse last."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.hand, self.at, self.lock = 0.0, [], False

    def user_moved_since(self, t0): return self.hand > t0
    def locked(self): return self.lock

    def _do(self, *a):
        self.at.append((time.time(), a))
        super()._do(*a)


class Brain:
    """steps: a list of actions (or functions that give one); then `rest` again and again."""
    model, none = "fake", False

    def __init__(self, steps=(), rest=None, addressed=True, slow=0.0):
        self.steps, self.rest, self.meant, self.slow = list(steps), rest or {"action": "click", "id": 1}, addressed, slow
        self.seen, self.asked_whom, self.took = [], [], 0.02

    def plan_checks(self, goal, files=None): return [], 0.0
    def judge(self, words, action): return True, "", 0.0

    def addressed(self, goal, heard):
        self.asked_whom.append(heard)
        time.sleep(self.slow)
        return self.meant(heard) if callable(self.meant) else self.meant

    def decide(self, obs, img=None):
        self.seen.append(obs)
        s = self.steps.pop(0) if self.steps else self.rest
        s = s() if callable(s) else s
        time.sleep(self.took)
        return dict(s), 0.0, ""


class World:
    def __init__(self, brain=None, els=None, loop=False, island=None, options=None, **kw):
        self.home, self.docs = home_with_docs()
        self.brain, self.ov = brain or Brain(), island or FakeOverlay()
        self.screen = Screen(els or [el(1, "button", "Next")])
        self.said, self.lines = [], []
        self.s = Session(self.screen, self.brain, self.home, lambda *a, **k: "started", [str(self.docs)],
                         options or Options(speed="fast", done_check=False), overlay=self.ov, log=self.lines.append, **kw)
        self.s.awake = types.SimpleNamespace(hold=lambda *a: None, release=lambda: None)
        self.s.speaker = types.SimpleNamespace(say=lambda *t: self.said.append((time.time(), " ".join(x for x in t if x))), busy=lambda: False, stop=lambda: None, shutup=lambda: None)
        self.started, self.s._sids = [], SIDS          # worlds side by side must not share a restore point
        was = self.s.start_task

        def start_task(goal, goes_back=False):
            with LOCK:
                self.started.append((time.time(), goal, goes_back))
                return was(goal, goes_back)
        self.s.start_task = start_task
        self.loop = None
        if loop:
            self.loop = threading.Thread(target=self.s.run, daemon=True)
            self.loop.start()

    def put(self, kind, text="", **kw):
        now = time.time()
        ev = Speech(kind, text, now, now, **kw)
        if self.loop is not None:
            self.s.events.put(ev)
        else:
            self.pump()
            self.s.handle(ev)

    def pump(self):
        """What run() does between two events."""
        while not self.s.events.empty():
            self.s.handle(self.s.events.get())
        if self.s.result is not None and not self.s.running():
            self.s._finish()

    def hear(self, text, **kw):
        """A whole sentence: its beginning, then all of it."""
        self.put("start")
        self.put("final", text, **kw)

    def working(self, n=1, t=4.0):
        t0, have = time.time(), len(self.brain.seen)
        while len(self.brain.seen) < have + n and time.time() - t0 < t:
            time.sleep(0.005)

    def wait(self, until, t=8.0):
        t0 = time.time()
        while not until() and time.time() - t0 < t:
            if self.loop is None:
                self.pump()
                self.s._go_on_meanwhile()
            time.sleep(0.01)
        return until()

    def ends(self, t=10.0):
        return self.wait(lambda: not self.s.running() and self.s.result is None and self.s.events.empty(), t)

    def shown(self, n=0):
        return [f"{d.get('state')}: {d.get('text') or ''}" for d in self.ov.sent[n:] if d.get("state")]

    def close(self):
        self.s.quit.set()
        if self.s.agent is not None:
            self.s.agent.stop_event.set()
            self.s.agent.pause_event.clear()
        if self.s.worker is not None and self.s.worker.ident is not None:
            self.s.worker.join(5)

