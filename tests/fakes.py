"""Fakes shared by the offline tests of the MCP server and the local tools: a desktop, a model and an island that
exist only in memory. Importing this first points OpenView's data and trash folders at a temporary folder."""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = tempfile.mkdtemp(prefix="tandem-test-", dir=os.environ.get("TANDEM_TEST_DIR"))
os.environ["TANDEM_DATA"] = os.path.join(TMP, "data")
os.environ["XDG_CONFIG_HOME"] = os.path.join(TMP, "config")  # settings and keys of these tests, never the user's own
os.environ["XDG_DATA_HOME"] = os.path.join(TMP, "share")   # the trash of these tests, never the user's own

from tandem import agent as agent_mod, files, osp  # noqa: E402
from tandem.a11y import Element  # noqa: E402
from tandem.backends.base import Backend  # noqa: E402

if osp.WINDOWS:
    files._trash_windows = files._trash_xdg
agent_mod.a11y.file_dialog = lambda pids=None, fresh=False: None  # no accessibility bus in these tests
agent_mod.a11y.read_value = lambda el: el.value if el is not None else None


def el(id, role, name, app="firefox", box=(10, 10, 100, 30), value=None, win="Page", states=(), page=False):
    return Element(id, role, name, box, app, 1, set(states), [], value, None, win, 1, page=page)


class FakeBackend(Backend):
    name = "desktop"
    frame_size = (64, 40)
    keys = {"yes": "Meta+Shift+Enter", "no": "Meta+Shift+Backspace", "move": "Meta+Shift+M"}

    def __init__(self, els=(), overlay=()):
        self.els, self.ov, self.did, self.front = list(els), list(overlay), [], "w1"
        self.n = 0

    def screen_size(self): return (640, 400)

    def frame(self):
        return np.full((40, 64, 3), self.n % 250, np.uint8), time.time()

    def windows(self): return [{"id": self.front, "title": "Page", "app": "firefox", "pid": 1, "box": (0, 0, 640, 400), "active": True}]
    def active_window(self): return {"id": self.front, "title": "Page", "pid": 1, "app": "firefox"}
    def snapshot(self, max_elems=400): return [Element(**{**e.__dict__, "states": set(e.states)}) for e in self.els]
    def overlay_boxes(self): return self.ov
    def user_moved_since(self, t0): return False
    def _do(self, *a): self.did.append(a); self.n += 40
    def click(self, x, y, button="left", count=1, steps=1, duration=0.0, add=False): self._do("click", x, y)
    def key(self, combo): self._do("key", combo)
    def type_text(self, text, delay=0, hold=None): self._do("type", text); return len(text)
    def scroll(self, x, y, dy): self._do("scroll", dy)
    def drag(self, x1, y1, x2, y2, add=False): self._do("drag", x1, y1, x2, y2)


class FakeBrain:
    model = "fake"

    def __init__(self, script=(), checks=(), asked=True):
        self.script, self.checks, self.asked, self.seen = list(script), list(checks), asked, []

    def plan_checks(self, goal, files=None): return list(self.checks), 0.0

    def decide(self, obs, img=None):
        self.seen.append(obs)
        s = self.script.pop(0) if self.script else {"action": "done", "summary": "end"}
        if callable(s):
            s = s()
        return dict(s), 0.0, ""

    def judge(self, words, action): return self.asked, "", 0.0
    def addressed(self, goal, heard): return True


class NoCalls(FakeBrain):
    """A model that must not be asked anything: local commands spend no tokens."""
    def plan_checks(self, goal, files=None): raise AssertionError("the model was asked to plan")
    def decide(self, obs, img=None): raise AssertionError("the model was asked to decide")
    def judge(self, words, action): raise AssertionError("the model was asked to judge")
    def addressed(self, goal, heard): raise AssertionError("the model was asked")


class FakeOverlay:
    """The island. `answer` is what the person presses when a question comes (True / False / None: nothing);
    the question waits until `release` is set or `seconds` pass."""

    def __init__(self, answer=None, hold=False):
        self.sent, self.asked, self.answer = [], [], answer
        self.release = threading.Event()
        if not hold:
            self.release.set()
        self.on_stop = self.on_close = self.on_typed = self.on_typing = self.on_undo = self.on_changes = None

    def send(self, **d): self.sent.append(d)

    def confirm(self, text, seconds=15, also=None, stop=None, **buttons):
        self.asked.append(text)
        self.buttons = buttons
        t0 = time.time()
        while time.time() - t0 < seconds:
            if also is not None and also() is not None:
                return also()
            if stop is not None and stop.is_set():
                return False
            if self.release.is_set():
                return self.answer
            time.sleep(0.01)
        return None

    def close(self): self.sent.append({"closed": True})


def home_with_docs():
    home = tempfile.mkdtemp(dir=TMP)
    docs = Path(home, "Documents")
    docs.mkdir()
    return home, docs


def tree(root) -> dict:
    """Every file below root with its bytes: two equal trees mean nothing changed."""
    out = {}
    for dirpath, _dirs, names in os.walk(root):
        for n in names:
            p = Path(dirpath, n)
            out[str(p.relative_to(root))] = p.read_bytes()
    return out
