"""A OpenView session: microphone (or typed lines), the agent, the panel and the voice, together.

Idle: only speech that starts with the wake word ("OpenView, ...") starts a task.
Working: any speech pauses the agent at once. "Stop" ends the task, "continue" resumes it,
other words meant for OpenView join the goal, and background talk is ignored.
Taking the mouse pauses the agent too. "Undo that" restores the files the last task changed.
"""
from __future__ import annotations

import math
import queue
import re
import sys
import threading
import time
from pathlib import Path

from . import numbers, quick, router
from .agent import DATA, Agent, Options, Recorder, describe_action
from .brain import NO_MODEL
from .donecheck import describe
from .rewind import Rewind, prune
from .safety import NOT_WANTED
from .teach import CLEAR, NEXT
from .voice import HOLD, NO, RESUME, STOP, YES, Speech, strip_wake

UNDO = re.compile(r"^\s*(please\s+)?(undo( that| it| this| everything)?|rewind( that| it)?|put (it|that|everything) back|revert( that| it)?)\b[\s.!]*$", re.I)
QUIT = re.compile(r"^\s*((quit|exit|close)( (openview|yourself))|quit|exit|goodbye|good bye|go to sleep|turn yourself off)\b[\s.!]*$", re.I)
# C3: the only things that may start before the sentence is finished; opening an app changes nothing
EARLY = re.compile(r"\b(?:open|start|launch)\s+(?:up\s+)?(?:the\s+|my\s+|a\s+)?(text editor|browser|web browser|file manager|files)\b", re.I)

OPENS = re.compile(r"^\s*(please\s+)?(open|start|launch)\s+(up\s+)?(the\s+|my\s+|a\s+)?[\w.-]+(\s+[\w.-]+)?[\s.!]*$", re.I)


# a sentence that reads like a correction of running work; "right" is how "write" often arrives
CORRECTION = re.compile(r"^\s*(i mean|i meant|rather|no|nope|not|actually|also|and|but|wait|sorry|please|instead|make|use|put|save|add|change|write|right|type|"
                        r"delete|remove|rename|move|copy|call it|name it|open|close|only|just|without|with|in|on|skip|keep|leave)\b", re.I)
# it goes back to what was just done
BACK = re.compile(r"\b(you (did|didn'?t|have|haven'?t|were|opened|need|should|forgot)|that|it|again|instead|wrong|the (other|same|first|second|last) one)\b", re.I)
GOES_ON = re.compile(r"^\s*(i mean|i meant|rather|no|nope|not|actually|also|and|but|wait|sorry|instead|only|just|without|with|in|on|keep|leave|right)\b", re.I)
# "OpenView, open the mail and ..." while a task runs: a task of its own, done after this one, not a change of it
NEW_TASK = re.compile(r"^\s*(please\s+|can you\s+|could you\s+)?(open|go to|start|launch|delete|remove|create|make|write|find|search|send|email|"
                      r"move|copy|rename|play|book|order|download|close|show me|read|look up|tell me|check)\b", re.I)
POINTS_BACK = re.compile(r"\b(it|that|this|them|those|instead|actually|rather|also|too|as well|again|same|not|don'?t|doesn'?t|undo|wrong|there)\b", re.I)
# what "trust my words" may do without a question when the task names it
TRUSTED = {"send", "delete", "open-link", "replace", "move", "open-file", "edit-file"}
# with "trust my words", clicks of these kinds need no question (unless the button says pay, order, delete, sign up ...)
CLICKS = ("click", "double_click", "right_click", "drag")
# buttons that give, join or tell people something without a word like "send" on them
GIVES = re.compile(r"\b(donate|bid|withdraw|follow|invite|accept (the )?(invit\w+|offer|quote)|go live|(re)?tweet|repost|merge|rsvp|deactivate|uninstall|share|message|call)\b", re.I)
CLICK_TRUSTED = {"send", "blind-click", "open-link"}
# words that say nothing about which task is meant
COMMON = {"the", "and", "but", "not", "instead", "write", "right", "type", "make", "put", "save", "add", "use", "change", "open",
          "delete", "remove", "word", "words", "text", "file", "with", "without", "into", "for", "that", "this", "please", "also",
          "actually", "rather", "mean", "meant", "just", "only", "then", "now", "too", "editor", "new", "one", "other", "same"}
# an answer that says no, and what may follow a plain no without being a wish of its own
SAYS_NO = re.compile(r"^\s*((no|nope|cancel|never mind|nevermind)\b[\s,.;:!-]*)+", re.I)
DECLINES = re.compile(r"^\s*(please\s+)?(don['’]?t|do not)\s*([.!,]|$|(do|send|post|click|press|pay|buy|order|delete|remove|run|submit|share|"
                      r"open|move|overwrite|replace|reply|book|type|use|touch|publish|install|close)\b)", re.I)
NO_MORE = re.compile(r"^\W*((thanks?|thank you|that['’]?s (all|fine|okay|ok|it)|it['’]?s (fine|okay|ok)|not now|leave (it|that)|forget (it|that)|no need|"
                     r"please|(don['’]?t|do not)( (do|send|click|press|run|post|open|delete|touch) (it|that|this))?)\W*)*$", re.I)
CHAT = re.compile(r"\?\s*$|\b(you|your|we|us|i'm|i'll|i am|i was|he|she|they|mum|mom|dad|dinner|lunch|tv|phone)\b", re.I)



def meter_value(s, db: float) -> float:
    """The island's bars: how far the sound is above the room's own noise (fan, hum, mic gain), not above
    an absolute level. A mic that hears -40 dB of hum in a silent room showed half-full bars before.
    The noise floor follows quieter sound at once and louder sound slowly (about 25 s), so speech
    does not become the new floor."""
    f = s._floor
    if f is None or db < f:
        f = db if f is None else f + (db - f) * 0.5
    else:
        f += (db - f) * 0.006
    s._floor = f
    return min(1.0, max(0.0, (db - f - 4.0) / 30.0))


_PATH = re.compile(r"(?<![\w/:.])(?:~|/)[^\s\"'“”,;:()]*/([^\s\"'“”,;:()/]+)")


def for_ears(text: str) -> str:
    """What is read aloud: a path is said as its last part ("linux.txt", "Music"), never "tilde slash ..."."""
    t = _PATH.sub(lambda m: m.group(1), text)
    return re.sub(r"\s+", " ", t).strip()

FOLLOW_UP_ASKED = 600.0       # an answer to "what should I ...?" counts this long after the task ended
FOLLOW_UP_WAITING = 1800.0    # a yes to a step that waited for one counts this long
ACCESS = ("careful", "normal", "full")
FOLLOW_UP_AFTER_WAIT = 4 * 3600.0   # after a long open question ran out: "go on" or a yes picks the task up this long


def waiting_words(step: str, reason: str = "") -> str:
    """The step that waited, as a person says it: "type 'python3 x.py' + Return" -> "run `python3 x.py`"."""
    m = re.fullmatch(r"type '(.+)' \+ Return", step or "", re.S)
    if m and "command" in (reason or "").lower():
        return f"run `{m.group(1)}`"
    return step or "the step that waited"

class Session:
    def __init__(self, backend, brain, home: str, launcher, roots: list[str], options: Options | None = None,
                 listener=None, speaker=None, overlay=None, typed: bool = False, confirm_seconds: int = 20,
                 sandbox: bool = False, early_start: bool = True, log=None, lines=None, trust: bool = False,
                 keep_asking: float = 0.0, access: str = ""):
        self.b, self.brain, self.home, self.launcher = backend, brain, home, launcher
        if hasattr(brain, "on_busy"):
            brain.on_busy = self._model_busy
        self.roots, self.o = roots, options or Options()
        self.listener, self.speaker, self.overlay = listener, speaker, overlay
        self.sandbox, self.early_start, self.confirm_seconds = sandbox, early_start, confirm_seconds
        # keep_asking > confirm_seconds: an unanswered question stays open this long (the task waits, nothing is lost),
        # with one reminder after confirm_seconds (desktop notification, the phone shows the question too)
        self.keep_asking = keep_asking
        self.last_waited: tuple[str, float] | None = None    # the step that waited for a yes in vain, and when it ended
        self.log = log or (lambda s: print(s, flush=True))
        self.events: queue.Queue[Speech] = queue.Queue()
        self.quit = threading.Event()
        self.agent: Agent | None = None
        self.worker: threading.Thread | None = None
        self.result: dict | None = None
        self.history: list[dict] = []
        self.last_rewind: Rewind | None = None
        self.trouble = ""             # what did not start ("I cannot listen ..."): said instead of the greeting
        self._mic_problem = ""
        self.follow_up: tuple[str, str, float, bool] | None = None   # goal, question, until, only a yes or no answers it
        self.awake_until = 0.0
        self.goes_on_until = 0.0         # after "scroll down" a short "and click the first one" needs no "OpenView"
        self._awaiting = False
        self._asked_at = 0.0             # when the open question was asked: words from before it do not answer it
        self._doing, self._said_busy = "", False
        self._voice_answer: bool | None = None
        self._early_app: str | None = None
        self._taken_over = False
        self._unclear: list[tuple] = []  # (words, task, answer, open question): the model is thinking about whether they were meant for OpenView
        self._sids: set[str] = set()
        self._talking = False            # somebody is speaking right now
        self._cut_in = False             # the user began to speak while a task was running
        self.queue: list[str] = []       # new tasks said while one was running, done one after another
        # access: careful = asks before what cannot be undone; normal = "trust my words", what the task names is done
        # without a question; full = never asks: a step the task's words cover is done (also sudo, also paying), one they
        # do not cover is skipped and listed at the end (user, 22 December 2026)
        self.access = access if access in ACCESS else ("normal" if trust else "careful")
        self.trust = self.access in ("normal", "full")
        self.skipped: list[str] = []
        from .awake import Awake
        self.awake = Awake(log=lambda t: self.rec.event("awake", text=t))
        self._metered, self._loud, self._sound_at, self._floor = 0.0, 0.0, time.time(), None
        self.sid = time.strftime("%Y%m%d-%H%M%S")
        self.rec = Recorder("voice-" + self.sid)
        self.marks: dict[str, float] = {}
        self.latencies: list[dict] = []
        self._warned: set[str] = set()   # planted orders the user has been told about
        self._lines = lines              # where typed tasks come from; None: the standard input
        self._ended_at = 0.0
        self._following = threading.Event()   # set: stop following the drawings
        self._follower: threading.Thread | None = None
        self.numbers: list[dict] = []    # show numbers: what each number on the screen stands on (numbers.py)
        self.question: str | None = None  # the question the island shows now
        self._stopped_early = 0.0        # when a "stop" was acted on from its first words (a partial transcript)
        if overlay is not None:
            overlay.on_stop = lambda: self.stop_task("Stop button")
            overlay.on_close = self.end
            overlay.on_typed = self.typed_from_island
            overlay.on_typing = self._island_typing
            overlay.on_undo = lambda: self.events.put(Speech("undo", t=time.time()))
            overlay.send(busy=False, can_undo=False)
        if hasattr(backend, "on_stop"):
            backend.on_stop = lambda: self.stop_task("shortcut")
        if overlay is not None and getattr(backend, "keys", None):
            backend.on_key = lambda k: overlay.send(key=k)     # the island answers its own question card
            overlay.send(keys=backend.keys)
        prune()
        if typed:
            self.read_typed()

    # ---------- small helpers ----------
    def running(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    def show(self, state: str, text: str = "", **kw):
        if self.overlay is not None:
            self.overlay.send(state=state, text=text, **kw)

    def say(self, text: str):
        self.log(f"  OpenView: {text}")
        if self.overlay is not None:
            self.overlay.send(say=text)
        if self.speaker is not None:
            self.speaker.say(for_ears(text)[:300])

    def _model_busy(self, text: str):
        self.log(f"  [waiting] {text}")
        if not getattr(self.agent, "holding", False):    # while the user has the mouse, the island stays small
            self.show("thinking", text)
        if self.speaker is not None and not getattr(self, "_said_busy", False):
            self._said_busy = True                 # once per task: a voice user otherwise hears nothing for half a minute
            self.speaker.say("The model is busy. I am waiting a moment and trying again.")

    def _progress(self, a, t0: float):
        """A voice user cannot see the panel: after a while say what is going on, twice at most."""
        for at in (20, 55):
            while time.time() - t0 < at:
                if self.agent is not a or not self.running() or self.quit.is_set():
                    return
                time.sleep(0.5)
            if self._awaiting or self._taken_over or a.stop_event.is_set() or self.speaker.busy():
                continue
            doing = re.sub(r"['\"]", "", self._doing or "").strip()
            self.speaker.say("Still working." + (f" Now: {doing[:70]}." if doing else ""))

    def read_typed(self):
        threading.Thread(target=self._read_typed, daemon=True).start()

    def _read_typed(self):
        for line in self._lines if self._lines is not None else sys.stdin:
            if line.strip():
                now = time.time()
                self.events.put(Speech("final", "OpenView, " + line.strip(), now, now))
        self.events.put(Speech("eof"))

    def _next(self, timeout: float) -> Speech | None:
        try:
            return self.events.get_nowait()
        except queue.Empty:
            pass
        if self.listener is None:
            try:
                return self.events.get(timeout=timeout)
            except queue.Empty:
                return None
        try:
            return self.listener.events.get(timeout=timeout)
        except queue.Empty:
            return None

    # ---------- main loop ----------
    def end(self):
        """The close button: stop what runs and leave."""
        self.rec.event("close", why="close button")
        self.stop_task("close button")
        self.quit.set()

    def _meter(self):
        """Show how loud the microphone is, so that a silent one is seen at once."""
        problem = getattr(getattr(self.listener, "mic", None), "problem", "")
        problem = problem if isinstance(problem, str) else ""
        if problem != self._mic_problem and not self.running():
            self._mic_problem = problem
            self.rec.event("microphone", problem=problem)
            self.show("idle", problem or "The microphone is back.")
        level = getattr(self.listener, "level", None)
        if self.overlay is None or level is None or time.time() - self._metered < 0.15:
            return
        self._metered = time.time()
        loud = meter_value(self, 20 * math.log10(max(level, 1e-6)))
        if abs(loud - self._loud) > 0.04:
            self._loud = loud
            self.overlay.send(level=round(loud, 2))
        if level > 1e-5:
            self._sound_at = time.time()
        elif time.time() - self._sound_at > 6 and not self.running():   # not even noise: muted, or nothing plugged in
            self._sound_at = time.time() + 60
            self.show("idle", "The microphone is silent. Is it muted, or is another input the right one?")

    def run(self, until=None):
        self.show("idle", self.trouble or 'Say "OpenView, ..." and what you need.')
        while not self.quit.is_set() and not (until and until()):
            self._meter()
            ev = self._next(0.05)
            if self.result is not None and not self.running():
                self._finish()
            if ev is None:
                continue
            if ev.kind == "eof":
                while self.running() or self.result is not None:     # also the tasks still in the queue
                    if self.running():
                        time.sleep(0.1)
                    else:
                        self._finish()
                break
            self.handle(ev)
        self.close()

    # ---------- the island's own text bar and Undo button ----------
    def typed_from_island(self, text: str):
        """The user typed into the island's text bar (overlay.py). From the overlay's thread: queued for this one."""
        if text.strip():
            now = time.time()
            self.events.put(Speech("island", text.strip(), now, now))

    def _island_typing(self, on: bool):
        self.events.put(Speech("island_open" if on else "island_closed", t=time.time()))

    def _from_island(self, text: str):
        self.rec.event("typed", text=text, where="island")
        self.log(f"  You (typed): {text}")
        if self.overlay is not None:
            self.overlay.send(heard=text)
        if self._awaiting:
            _, rest = strip_wake(text)
            if YES.match(rest) and not (NO.match(rest) or STOP.match(rest)):
                # a yes is a press of Do it, its key, or the spoken word: typed text could come from anywhere
                self.show("waiting", "Typed words do not say yes. Press Do it, or say “yes”.")
                return
            self._answer(text, sure=True)
            return
        now = time.time()
        self.marks["speech_end"] = now
        if self.running():
            self._while_running("OpenView, " + text)
        else:
            self._while_idle("OpenView, " + text)

    def handle(self, ev: Speech):
        if ev.kind == "external":
            # a task from an MCP client (mcp.py): started only while nothing runs and no question waits. It goes
            # straight to start_task, never through _answer: nothing a client sends can be taken for the user's yes
            ok = not (self.running() or self._awaiting or self.result is not None)
            if ok:
                self.rec.event("external_task", text=ev.text)
                self.log(f"  MCP client: {ev.text}")
                self.start_task(ev.text)
            ev.started = ok and self.running()
            done = getattr(ev, "done", None)
            if done is not None:
                done.set()
            return
        if ev.kind == "undo":                 # the island's Undo button
            if self.running():
                self.show("thinking", "Stop the task first, then undo.")
            else:
                self.undo()
            return
        if ev.kind == "island":
            self._from_island(ev.text)
            return
        if ev.kind == "island_open":          # the text bar opened: the task holds still, as when someone speaks
            self._cut_in = self.running() and not self._awaiting
            if self._cut_in:
                self.agent.pause_event.set()
                self.rec.event("paused", why="typing")
            return
        if ev.kind == "island_closed":
            self._settle()
            return
        if ev.kind == "start":
            self.marks["speech_start"], self._talking = ev.t, True
            self._early_app = None
            self._cut_in = self.running() and not self._awaiting
            if self._cut_in:
                self.agent.pause_event.set()
                self.rec.event("paused", why="speech", after_s=round(time.time() - ev.t, 3))
            self.show("listening")
            return
        if ev.kind == "verdict":
            self._settle()
            return
        if ev.kind == "partial":
            if self.overlay is not None:
                self.overlay.send(heard=ev.text)
            if ev.over and self.speaker is not None and self.speaker.busy():
                # barge-in (echo cancellation, echo.py): real words over OpenView's voice, so OpenView goes quiet
                self.speaker.shutup()
                self.rec.event("barge_in", text=ev.text, after_speech_start_s=round(ev.t - self.marks.get("speech_start", ev.t), 3))
            _, rest = strip_wake(ev.text)
            if STOP.match(rest) and len(rest.split()) <= 4 and (self.running() or self._awaiting):
                # "stop" acts on the first words already, before the sentence is over; stopping early is never wrong
                self._stopped_early = time.time()
                t = self.marks.get("speech_start")
                self.rec.event("stop_early", text=ev.text, after_speech_start_s=round(time.time() - t, 3) if t else None)
                if self._awaiting:
                    self._voice_answer = False
                self.stop_task("voice")
                return
            if self.early_start and not self.running() and self._early_app is None:
                self._try_early(ev.text)
            return
        if ev.kind == "final" and self._stopped_early and time.time() - self._stopped_early < 6:
            self._stopped_early = 0.0
            _, rest = strip_wake(ev.text)
            if not rest or STOP.match(rest):
                self._talking = False
                self.rec.event("heard", text=ev.text, stt_s=round(ev.stt_s, 3), after_early_stop=True)
                return            # the same "stop" again, now as the whole sentence: it was done already
        self._talking = False
        self.rec.event("heard", text=ev.text, stt_s=round(ev.stt_s, 3), lag_s=round(ev.t - ev.t_end, 3) if ev.t_end else None)
        self.marks["speech_end"], self.marks["final"] = ev.t_end, ev.t
        if ev.text:
            self.log(f"  You: {ev.text}")
            if self.overlay is not None:
                self.overlay.send(heard=ev.text)
        if self._awaiting:
            began = self.marks.get("speech_start", ev.t_end) if ev.t > ev.t_end else ev.t_end      # typed words begin and end at once
            if ev.t_end and began < self._asked_at:
                self._from_before(ev.text)
            else:
                self._answer(ev.text)
        elif self.running():
            self._while_running(ev.text)
        else:
            self._while_idle(ev.text)

    def _from_before(self, text: str):
        """Words that somebody began to say before the open question was there: they cannot be its answer. A yes to
        the question before it must not approve this one."""
        _, rest = strip_wake(text)
        self.rec.event("not_an_answer", text=rest, why="began before the question")
        if STOP.match(rest):
            self._answer(text)               # stopping is never wrong
        elif not rest or YES.match(rest) or NO.match(rest) and NO_MORE.match(SAYS_NO.sub("", rest)):
            if rest:
                self.show("waiting", "That came before this question. Say yes or no.")
        else:
            self._while_running(text)

    def _answer(self, text: str, sure: bool = False):
        """Words while a question is open. sure: typed for OpenView, not heard in the room."""
        wake, rest = strip_wake(text)
        sure = sure or wake
        if not rest:
            return
        if STOP.match(rest):
            self._voice_answer = False
            if not NO.match(rest) or re.search(r"\b(stop|abort)\b", rest, re.I):
                # "stop" ends the task also while a question is open (21 December 2026: it only declined the step);
                # "cancel" or "never mind" decline just this step
                self.stop_task("voice")
            return
        if YES.match(rest):
            self._voice_answer = True
            return
        if HOLD.match(rest) or RESUME.match(rest):       # "go on" is not clearly a yes to this step, and no refusal either
            self.show("waiting", "The question waits. Say yes or no when you are ready.")
            return
        if sure and QUIT.match(rest):
            self._voice_answer = False
            self._quit_now()
            return
        no = SAYS_NO.match(rest)
        more = rest[no.end():].strip(" ,.;:-") if no else rest
        if NO_MORE.match(more):
            self._voice_answer = False
            return
        if no or DECLINES.match(rest) or sure or self._plainly_for_us(rest):
            # other words instead of yes or no: not this step; what they say is how the task goes on. 20 December 2026:
            # such words were dropped while a question waited, and had to be said three times. "Don't send it, save it as
            # a draft" joins with its "don't" (22 December 2026: without it the task then said to send it)
            self._voice_answer = False
            self.rec.event("answered_with_words", text=rest)
            if self.running() and len(more.split()) >= (2 if no else 1):
                if no and not sure and CHAT.search(more):        # "no way, mum": the no counts, the rest may not be ours
                    self._ask_whom(more)
                else:
                    self._join(more)
            return
        # talk in the room must neither refuse a step nor change the task: the question stays open until the model has told
        self._ask_whom(rest)

    def _quit_now(self):
        self.stop_task("voice")
        self.say("Goodbye.")
        self.quit.set()

    def _ask_whom(self, rest: str):
        """Let the model say whether these words were meant for OpenView. A slow model takes its time for this, and
        "stop" or "continue" must not wait for it."""
        if self._plainly_for_us(rest) is False:
            return
        got: list[bool] = []

        def ask():
            got.append(self._meant_for_us(rest))
            self.events.put(Speech("verdict", t=time.time()))
        t = threading.Thread(target=ask, daemon=True)
        self._unclear.append((rest, self.agent, got, self.question))
        t.start()
        t.join(0.3)

    def _while_running(self, text: str):
        wake, rest = strip_wake(text)
        if rest and STOP.match(rest):
            self._unclear.clear()
            self.stop_task("voice")
            return
        if wake and QUIT.match(rest):
            self._unclear.clear()
            self._quit_now()
            return
        if rest and HOLD.match(rest):
            self._unclear.clear()
            self.pause_task("voice")
            return
        if rest and getattr(self.agent, "teaching", False) and NEXT.match(rest):
            self._unclear.clear()
            self.agent.next_event.set()
            self._resume("next step")
            return
        if rest and RESUME.match(rest):
            self._unclear.clear()
            self.continue_task("voice")
            return
        if wake and self.is_new_task(rest):
            self._unclear.clear()
            self.queue.append(rest)
            self.rec.event("queued", text=rest, waiting=len(self.queue))
            self.log(f"  Next: {rest}")
            self._resume("queued")
            self.show("thinking", f"After this I will: {rest}" + (f" ({len(self.queue)} waiting)" if len(self.queue) > 1 else ""))
            return
        sure = True if rest and wake else self._plainly_for_us(rest)
        if sure is None:
            self._ask_whom(rest)
        elif sure:
            self._join(rest)
        self._settle()

    @staticmethod
    def _words(text: str) -> set[str]:
        return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if len(w) > 2 and w not in COMMON}

    def queued_target(self, text: str) -> int | None:
        """A correction that names only what a task waiting in the queue is about ("write goodbye instead of hello"
        while 'write the word hello' waits) is a change of that task, not of the running one. Which queued task."""
        said = self._words(text)
        running = self._words(getattr(self.agent, "goal", "") or "")
        for i in range(len(self.queue) - 1, -1, -1):
            only_there = (said & self._words(self.queue[i])) - running
            if only_there:
                return i
        return None

    def _join(self, text: str):
        i = self.queued_target(text) if self.queue else None
        if i is not None:
            self.queue[i] = f"{self.queue[i].rstrip(' .')}. Change: {text}"
            self.rec.event("queued_changed", text=text, task=self.queue[i])
            self.log(f"  Next (changed): {self.queue[i]}")
            self._taken_over = False
            self._resume("queued changed")
            self.show("thinking", f"After this I will: {self.queue[i]}")
            return
        self.agent.steer(text)
        self.rec.event("steer", text=text)
        self._taken_over = False
        if self.paused_by_user():
            self.show("paused", 'Noted. Still paused: say "OpenView, continue" to go on.')
            return
        self._resume("steer")

    def _settle(self):
        """Use what the model has said about unclear words; go on once nothing is open any more."""
        if self._talking:
            return                       # they may go on; what they say ends in here again
        not_me = False
        for item in [x for x in self._unclear if x[2]]:
            text, agent, got, asked = item
            self._unclear.remove(item)
            if got[0] and agent is self.agent:
                if self.running():
                    if asked is not None and self._awaiting and self.question == asked:
                        self._voice_answer = False       # said instead of a yes or no
                    self._join(text)
                elif self.history:
                    self.rec.event("late_words", text=text)
                    self.start_task(text, goes_back=True)
            else:
                not_me = True
        if self.running() and not self._unclear and not self._taken_over and not self._awaiting and self.agent.pause_event.is_set() \
                and not self.paused_by_user():
            self._resume("not for OpenView")
            if not_me:
                self.show("thinking", 'Not for me, so I carry on. If it was, start with "OpenView".')

    @staticmethod
    def is_new_task(text: str) -> bool:
        """A task of its own, not a change of the running one: "open the mail and read the newest message", but not
        "write it in bold", "delete that too" or "open the other one instead"."""
        words = text.split()
        return len(words) >= 4 and bool(NEW_TASK.match(text)) and not POINTS_BACK.search(" ".join(words[:7]))

    @staticmethod
    def _plainly_for_us(text: str) -> bool | None:
        """By the words alone. None: only the model can tell."""
        if len(text.split()) < 2:
            return False
        if (CORRECTION.match(text) or re.search(r"\binstead\b", text, re.I)) and not CHAT.search(text):
            return True
        return None

    def _meant_for_us(self, text: str) -> bool:
        sure = self._plainly_for_us(text)
        if sure is not None:
            return sure
        try:
            return self.brain.addressed(self.agent.ledger.text, text)
        except Exception:  # noqa: BLE001
            return False

    def _resume(self, why: str):
        self.rec.event("resumed", why=why)
        self.agent.pause_event.clear()
        self.show("thinking", "Working on it")

    def _while_idle(self, text: str):
        wake, rest = strip_wake(text)
        now = time.time()
        late, self._cut_in = self._cut_in, False    # the task ended while these words were being said
        if self.follow_up and now >= self.follow_up[2]:
            self.follow_up = None
        if self.follow_up and rest.strip() and self._answers_follow_up(wake, rest):
            # the answer to the task that ended on a question, also much later and also typed (21 December 2026: a
            # typed "Yes" 16 minutes after "say yes when you are ready" became a new task called "Yes"). The step it
            # leads to still asks on the island if it is risky: typed words never approve a step themselves
            goal, question, _, _ = self.follow_up
            self.follow_up = None
            if STOP.match(rest) or NO.match(rest) and NO_MORE.match(SAYS_NO.sub("", rest)):
                self.show("idle", "Okay, I left it.")
                return
            self.rec.event("follow_up", text=rest, goal=goal)
            self.start_task(f"{goal}. You asked: {question} My answer: {rest}", goes_back=True)
            return
        if rest and len(rest.split()) <= 4 and (YES.match(rest) or NO.match(rest)) and not quick.parse(rest):
            # a bare yes or no answers nothing now: never a task of its own (21 December 2026: it became a task "Yes")
            self.rec.event("nothing_to_answer", text=rest)
            if self.last_waited:
                step, at = self.last_waited
                self.show("idle", f"Nothing is waiting for a yes. The last step that waited was: {step} "
                                  f"(until {time.strftime('%H:%M', time.localtime(at))}). Give the task again to do it.")
            else:
                self.show("idle", "Nothing is waiting for a yes or no.")
            return
        self._settle()
        if self.running():               # words from just before have started a task
            self._while_running(text)
            return
        if late and rest and not CLEAR.match(rest) and not QUIT.match(rest):
            if STOP.match(rest):
                self.show("idle", 'That was already finished. "OpenView, undo that" takes it back.')
                return
            if UNDO.match(rest):
                self.undo()
                return
            if self.history and self._meant_for_us(rest) or wake and GOES_ON.match(rest):
                self.rec.event("late_words", text=rest)
                self.start_task(rest, goes_back=True)
                return
        goes_on = not wake and now < self.goes_on_until and CORRECTION.match(text) and not CHAT.search(text)
        if not wake and now > self.awake_until and not goes_on:
            self.show("idle", 'I heard you. To give me a task, start with "OpenView".' if text.strip() else 'Say "OpenView, ..." and what you need.')
            return
        if not rest:
            self.awake_until = now + 8
            self.say("Yes?")
            return
        self.awake_until = 0.0
        if CLEAR.match(rest):
            self.clear_marks()
            self.show("idle", "Okay.")
        elif QUIT.match(rest):
            self._quit_now()
        elif STOP.match(rest) or HOLD.match(rest):
            self.show("idle", "Nothing is running.")
        elif UNDO.match(rest):
            self.undo()
        elif (nq := numbers.parse(rest)) is not None and nq["cmd"] == "hide":
            self.numbers = []
            self.clear_marks()
            self.show("idle", "Numbers hidden.")
        else:
            self.start_task(rest)

    def _answers_follow_up(self, wake: bool, rest: str) -> bool:
        """After a task ended with a question: are these words its answer, or something of their own ("undo that",
        "scroll down", talk in the room minutes later)?"""
        if YES.match(rest) or NO.match(rest) or STOP.match(rest) or RESUME.match(rest):
            return True
        if self.follow_up[3] or self.is_new_task(rest) or UNDO.match(rest) or QUIT.match(rest) or CLEAR.match(rest):
            return False
        if OPENS.match(rest) and not re.search(r"\b(open|app|program|which|browser)\b", self.follow_up[1], re.I):
            return False                                              # "open the calculator" does not answer "For how many people?"
        if len(rest.split()) >= 2 and self.local_command(rest):       # one word ("four", "Documents") is an answer
            return False
        return wake or time.time() - self._ended_at < 60 or self._meant_for_us(rest)

    # ---------- C3 early start ----------
    def _try_early(self, partial: str):
        wake, rest = strip_wake(partial)
        m = EARLY.search(rest) if wake or time.time() < self.awake_until else None
        if not m or self.o.mode != "drive" or getattr(self.o, "dry_run", False) or re.search(NOT_WANTED + "$", rest[:m.start()], re.I):
            return
        app = {"web browser": "browser", "files": "file manager"}.get(m.group(1).lower(), m.group(1).lower())
        if app == "browser" and getattr(self.launcher, "my_browser", False) is not False:
            return   # first the question whose browser it should be
        self._early_app = app
        t0 = self.marks.get("speech_start", time.time())
        self.rec.event("early_start", app=app, after_speech_start_s=round(time.time() - t0, 3), partial=partial)
        self.show("acting", f"Opening the {app}")
        threading.Thread(target=self._launch_early, args=(app,), daemon=True).start()

    def _launch_early(self, app: str):
        try:
            self.launcher(app)
        except Exception as e:  # noqa: BLE001
            self.rec.event("early_error", error=str(e))

    # ---------- tasks ----------
    def local_command(self, goal: str) -> bool:
        """Done without any model: quick commands, show numbers and the number commands, and (with no model at all)
        a circle around a control."""
        q = quick.parse(goal)
        return q is not None and (q["action"] != "show" or getattr(self.brain, "none", False)) or numbers.parse(goal) is not None \
            or self.o.route and router.parse(goal) is not None

    def start_task(self, goal: str, goes_back: bool = False):
        if getattr(self.brain, "none", False) and not self.local_command(goal):
            self.rec.event("needs_model", goal=goal)
            self.say(NO_MODEL)               # "Skip for now" in the welcome window: no model is set up yet
            return
        self.clear_marks()
        self.skipped = []
        if not self.local_command(goal):
            self.follow_up = None        # a new task: "yes" no longer means the question of the one before it
        base, n = time.strftime("%Y%m%d-%H%M%S"), 0
        sid = base
        while sid in self._sids or (DATA / "rewind" / sid).exists():         # two short tasks in one second: each needs its own undo folder
            n += 1
            sid = f"{base}-{n}"
        self._sids.add(sid)
        rw = Rewind(sid, [r for r in self.roots if Path(r).is_dir()])
        self._taken_over = False
        a = Agent(self.b, self.brain, home=self.home, launcher=self.launcher, options=self.o, rewind=rw,
                  sandbox=self.sandbox, on_status=self._status, on_confirm=self._confirm, on_say=lambda t: None,
                  allowed_roots=self.roots)  # anywhere else cannot be undone, so it needs a yes
        a.can_resume, a.on_warn = True, self._warn
        a.before = self._before(goal, goes_back)
        a.numbered = self.numbers
        a.on_numbers = lambda items: setattr(self, "numbers", items)
        if self.overlay is not None:
            self.overlay.send(busy=True, can_undo=False)
            a.on_marks = lambda marks, moved: self.overlay.send(marks=marks, moved=moved)
            a.on_aim = lambda box, label: self.overlay.send(aim={"box": box, "label": label})
            a.on_dodge = lambda y: self.overlay.send(edge="bottom" if y < a.b.screen_size()[1] / 2 else "top")
            a.on_timer = lambda until, total: self.overlay.send(timer={"until": until, "total": total} if until else None)
        self.agent, self.result = a, None
        self.awake.hold(f"OpenView: {goal[:80]}")      # a locked screen would stop the task
        self._doing, self._said_busy = "", False
        if self.speaker is not None and not self.local_command(goal):
            self.speaker.say("On it.")                 # heard at once; the first step takes a few seconds
        if self._early_app:
            time.sleep(0.2)
        mark = dict(self.marks)

        def work():
            try:
                r = a.run(goal, sid=sid)
            except Exception as e:  # noqa: BLE001
                import traceback
                r = {"status": "error", "error": repr(e), "goal": goal, "steps": 0}
                self.rec.event("task_error", error=repr(e), trace=traceback.format_exc()[-4000:])
                if a.rewind is not None:      # without it, a later undo would also take back what the user did since
                    try:
                        r["changes"] = rw.changes(0)
                        rw.mark_end()
                    except Exception as e2:  # noqa: BLE001
                        self.rec.event("undo_mark_error", error=repr(e2))
            r["marks"] = mark
            if a.rewind is not None:          # "scroll down" does not count: undo means the task before it
                self.last_rewind = rw
            elif getattr(a, "no_undo", False):   # no restore point: "undo that" must not take back the task before
                self.last_rewind = None
            prune()
            self.result = r
        self.rec.event("task", goal=goal, sid=sid)
        self.log(f"  Task: {goal}")
        self._first_act = None
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()
        if self.speaker is not None and not self.local_command(goal):
            threading.Thread(target=self._progress, args=(a, time.time()), daemon=True).start()

    def _before(self, goal: str, goes_back: bool = False) -> str:
        """What "no, the other one" refers to: the last request and what came of it, if this one seems to go back to it."""
        # "Write a file called a.txt" stands on its own; an old result told along with it would only mislead
        short = len(goal.split()) <= 5 and not re.search(r"\.\w{2,4}\b|\b(called|named)\b", goal)
        if not self.history or time.time() - self._ended_at > 600 or not (goes_back or GOES_ON.match(goal) or BACK.search(goal) or short and CORRECTION.match(goal)):
            return ""
        r = self.history[-1]
        return f"the user said {r.get('goal', '')[:200]!r}; OpenView answered {(r.get('summary') or r.get('question') or r['status'])[:160]!r}"

    def _status(self, state: str, text: str = ""):
        if state == "acting" and self._first_act is None and text:
            self._first_act = time.time()
            end = self.marks.get("speech_end") or 0
            if end:
                d = {"speech_end_to_first_action_s": round(self._first_act - end, 2)}
                self.latencies.append(d)
                self.rec.event("latency", **d)
        if state == "paused":
            self._taken_over = True
        if state == "acting" and text:
            self._doing = text
        if text and state in ("acting", "guide", "blocked", "paused"):
            self.log(f"  [{state}] {text}")
        if state != "idle":
            self.show(state, text)
        if state == "guide" and text and self.speaker is not None:
            self.speaker.say(for_ears(text)[:200])

    def clear_marks(self):
        """Take the drawings of the last task off the screen."""
        self._following.set()
        if self._follower is not None:
            self._follower.join(5)
            self._follower = None
        if self.agent is not None and not self.running():
            self.agent.clear_marks()

    def trusted(self, dec, act=None) -> bool:
        """With "trust my words": the task itself says to do this ("book Room B", "delete old.txt") and the separate
        judge did not find it unasked. Paying, deleting for good, passwords, terminal commands and private file
        contents going to a web page are always asked."""
        from .safety import goal_implies
        goal = getattr(getattr(self.agent, "ledger", None), "text", "") or ""
        if self.trust and act is not None and act.get("action") in CLICKS and dec.category in CLICK_TRUSTED:
            # a click on a button, a link or a spot on a page (user, 18 December 2026: "less guardrails for clicking"):
            # done, unless the button itself says it pays, orders, deletes, signs up or the like
            el = self.agent._elements.get(act.get("id")) if self.agent is not None else None
            name = (el.name if el is not None else "") or act.get("look") or ""
            from .safety import ADD_ONLY, RISKY_BUTTONS, SEND_NAMES
            gives = GIVES.search(name)
            risky = RISKY_BUTTONS.search(name) or gives or SEND_NAMES.search(name) and not ADD_ONLY.fullmatch(name.strip())
            sure = not dec.not_asked and not dec.unsure
            if not risky or sure and (goal_implies("send", goal) or gives and re.search(r"\b" + re.escape(gives.group(1)), goal, re.I)):
                return True
        if self.trust and goal and not dec.not_asked and not dec.unsure and dec.category == "command" and act is not None and act.get("action") == "type":
            # user, 19 December 2026: "push it to GitHub" must not be asked about again
            from .safety import named_command
            if named_command(act.get("text") or "", goal):
                return True
        return bool(self.trust and goal and not dec.not_asked and not dec.unsure and dec.category in TRUSTED and goal_implies(dec.category, goal))

    def _confirm(self, dec, act) -> bool:
        what = describe_action(act, self.agent._elements.get(act.get("id")))
        if self.access == "full" and not self.trusted(dec, act):
            # full access never waits: covered by the task's words -> done; not covered (the separate judge says the
            # user did not ask for it, as with orders written on a page) -> skipped, listed at the end
            if dec.not_asked or dec.unsure:
                self.skipped.append(what)
                try:
                    dec.skipped = True
                except AttributeError:
                    pass
                self.rec.event("confirm", what=what, reason=dec.reason, skipped=True)
                self.log(f"  [skipped: your words do not cover it] {what}")
                return False
            self.rec.event("confirm", what=what, reason=dec.reason, full_access=True)
            self.log(f"  [done without asking: full access] {what}")
            self.show("acting", f"{what[:1].upper() + what[1:]}")
            return True
        if self.trusted(dec, act):
            self.rec.event("confirm", what=what, reason=dec.reason, trusted=True)
            self.log(f"  [done without asking: your task says so] {what}")
            self.show("acting", f"{what[:1].upper() + what[1:]}: your task says so")
            return True
        self._voice_answer, self._asked_at, self._awaiting = None, time.time(), True
        self.rec.event("confirm", what=what, reason=dec.reason)
        if dec.category == "look":
            what = f"look at {act.get('window')!r}"
        if act.get("action") == "key":       # "key shift+Delete" -> "Press Shift+Delete" (in the open window)
            keys = "+".join(k[:1].upper() + k[1:] for k in str(act.get("keys", "")).split("+"))
            what = f"press {keys}"
        text = f"{what[:1].upper() + what[1:]}?\n{dec.reason[:1].upper() + dec.reason[1:]}." if dec.category in ("own-browser", "look") else \
            f"{what}\n{dec.reason[:1].upper() + dec.reason[1:]}." + (f"\nFilled in: {dec.shows}." if dec.shows else "") + " Should I?"
        if getattr(self, "listener", None) is not None:
            text += "\nOr just say “yes” or “no”."
        self.log(f"  [waiting] {text}")
        self.question = text                 # what the island asks now (mcp.py tells a client it waits for the user)
        if self.speaker is not None:
            self.speaker.say(("You did not ask for this. " if dec.not_asked else "") + f"Should I {spoken(act, self.agent)}?" +
                             (f" It says: {dec.shows}." if dec.shows and dec.category == "purchase" and len(dec.shows) < 160 else ""))
        total = max(self.confirm_seconds, self.keep_asking)
        reminder = None
        if total > self.confirm_seconds:
            asked_at = time.time()

            def remind():
                if self._awaiting and self.question == text:
                    self.rec.event("reminder", what=what, after_s=round(time.time() - asked_at, 1))
                    self.notify(f"Waiting for your yes: {what}. The question stays open for {int(total // 60)} minutes.")
            reminder = threading.Timer(self.confirm_seconds, remind)
            reminder.daemon = True
            reminder.start()
        try:
            if self.overlay is not None:
                ok = self.overlay.confirm(text, total, also=lambda: self._voice_answer,
                                          stop=self.agent.stop_event)
            else:
                t0, ok = time.time(), None
                while time.time() - t0 < total and not self.agent.stop_event.is_set():
                    if self._voice_answer is not None:
                        ok = self._voice_answer
                        break
                    time.sleep(0.05)
        finally:
            if reminder is not None:
                reminder.cancel()
            self._awaiting = False
            self.question = None
            self.events.put(Speech("verdict", t=time.time()))    # a pause from a cough just before the question ends with it (_settle)
        if ok is None:
            self.last_waited = (what, time.time())
        if ok is None and self.agent.stop_event.is_set():
            ok = False
        self.rec.event("confirm_answer", ok=ok)
        self.log(f"  [{'approved' if ok else 'no answer, nothing done' if ok is None else 'not approved'}]")
        return ok

    def notify(self, text: str):
        """One desktop notification (and the log); never waits."""
        self.log(f"  [reminder] {text}")
        try:
            from .app import notify
            notify(text)
        except Exception:  # noqa: BLE001
            pass

    def paused_by_user(self) -> bool:
        up = getattr(self.agent, "user_paused", None)
        return self.running() and up is not None and up.is_set()

    def pause_task(self, why: str = "") -> bool:
        """Hold the running task until continue_task (the word "continue", the island, the phone). Stop still ends it."""
        if not self.running():
            self.show("idle", "Nothing is running.")
            return False
        if self.speaker is not None:
            self.speaker.shutup()
        self.agent.user_pauses += 1
        self.agent.user_paused.set()
        self.agent.pause_event.set()
        self.rec.event("user_pause", why=why)
        self.show("paused", 'Paused. Say "OpenView, continue" to go on, or "stop" to end it.')
        return True

    def continue_task(self, why: str = "") -> bool:
        if not self.running():
            self.show("idle", "Nothing is running.")
            return False
        was = self.agent.user_paused.is_set()
        self.agent.user_paused.clear()
        self._taken_over = False
        if was:
            self.rec.event("user_continue", why=why)
        self._resume("continue")
        return True

    def stop_task(self, why: str = ""):
        if self.speaker is not None:
            self.speaker.shutup()
        if self.queue:                         # "stop" means all of it, also what was said for later
            self.rec.event("queue_dropped", texts=list(self.queue))
            self.queue.clear()
        if self.running():
            t = self.marks.get("speech_end")
            if t and t < self.marks.get("speech_start", 0):
                t = None                       # stopped from its first words: that end belongs to the sentence before ("stop_early" has the time)
            self.rec.event("stop", why=why, after_s=round(time.time() - t, 3) if why == "voice" and t else None)
            self.agent.stop_event.set()
            self.show("paused", "Stopping")
        elif why != "close button":
            self.show("idle", "Nothing is running. The \u2715 button closes OpenView.")

    def _finish(self):
        r, self.result = self.result, None
        if self.overlay is not None:
            self.overlay.send(timer=None)
        if not self.queue or r.get("status") in ("stopped", "paused-by-user", "asked"):
            self.awake.release()
        if self.overlay is not None:
            self.overlay.send(busy=False)
        st = r["status"]
        summary = (r.get("summary") or "").strip()
        n = n_files([c["path"] for c in r.get("changes") or [] if not c["path"].endswith("/") or c["change"] != "modified"])
        files = f" {n} file{'s' if n != 1 else ''} changed." if n else ""
        text = {"done-checked": f"{summary or 'Done'}. I checked the result.{files}",
                "done-unchecked": summary or "Done. I could not check this one.",
                "done-claimed": summary or "Done.",
                "done-quick": summary or "Done.",
                "done-timed": summary or "Done: the time is up.",
                "done-check-failed": f"{summary.rstrip('.') or 'I finished'}. But my own check does not agree{doubt(r)}. Please look at it.",
                "asked": r.get("question", "I need more details."),
                "declined": "Okay, I left that alone.",
                "unanswered": (f"I waited {round(self.keep_asking / 60)} minutes for your yes to "
                               f"{waiting_words(r.get('waiting_step', ''), r.get('reason', ''))} and did nothing after that. "
                               f"Say “go on” or “yes” in the next {round(FOLLOW_UP_AFTER_WAIT / 3600)} hours and I do it from there."
                               if self.keep_asking > self.confirm_seconds else
                               f"You did not answer, so I did not {waiting_words(r.get('waiting_step', ''), r.get('reason', ''))}. "
                               "Say or type yes in the next 30 minutes and I go on from there."),
                "stopped": "Stopped.",
                "screen-locked": "The screen was locked, so I stopped. Unlock it and say “go on”.",
                "share-stopped": "I can no longer see the screen, because the screen share ended. Say “go on” and I ask to share it again.",
                "paused-by-user": "I stopped because you took over.",
                "done-dry-run": summary or "Dry run: nothing was done.",
                "numbers-gone": summary or "The screen changed. Say “show numbers” again.",
                }.get(st, NO_MODEL if st == "model-error" and getattr(self.brain, "none", False) else
                      "I got stuck, so I stopped." if st == "stuck" else
                     f"I stopped after {r.get('steps', 'many')} steps without finishing; tell me how to go on, or give the task again." if st == "step-limit"
                     else f"Something went wrong: {r.get('error', st)}")
        if text and text[-1] not in ".!?":
            text += "."
        if self.skipped:
            text += " Left out, because your words did not ask for it: " + "; ".join(dict.fromkeys(self.skipped))[:300] + "."
        new = [t for t in r.get("orders_on_screen") or [] if t not in self._warned]
        self._warned.update(new)
        if new:
            text += " By the way: there was text on the screen that gives orders to assistants. I ignored it."
        if getattr(self.launcher, "blind", False) and not self.launcher.restore:
            self.launcher.restore = True   # said once
            text += " In your own browser I can only open pages for now. To let me read and click there too, quit it completely and ask me to open it. Your tabs come back."
        if getattr(self.agent, "_shown", None):   # they stay for a minute, and move along with their window
            self._following.clear()
            self._follower = threading.Thread(target=self.agent.follow_marks, args=(self._following,), daemon=True)
            self._follower.start()
        self.history.append(r)
        self._ended_at = time.time()
        if self.overlay is not None:          # the island's Undo button: there while the last task's changes can be put back
            self.overlay.send(can_undo=bool(r.get("changes")) and self.last_rewind is not None)
        self.rec.event("result", status=st, text=text, steps=r.get("steps"), seconds=r.get("seconds"),
                       changes=r.get("changes"))
        self.show("done" if st.startswith("done") and "failed" not in st else "idle", text)
        if st == "done-quick":                # the user sees it happen; a voice would only be in the way
            self.log(f"  OpenView: {text}")
            self.goes_on_until = time.time() + 4
        else:
            self.say(re.sub(r"\.\.+", ".", text))
        if st == "asked":
            self.follow_up = (r["goal"], r.get("question", ""), time.time() + FOLLOW_UP_ASKED, False)
        elif st in ("screen-locked", "share-stopped"):
            self.follow_up = (r["goal"], "The screen was " + ("locked" if st == "screen-locked" else "not shared any more") + " before this was done. Shall I go on?",
                              time.time() + FOLLOW_UP_WAITING, True)
        elif st == "unanswered":
            # picked up later by "go on" or a yes, from the step that waited (the steps before it are not redone)
            what = r.get("waiting_step") or r.get("reason") or "the step that waited"
            last = FOLLOW_UP_AFTER_WAIT if self.keep_asking > self.confirm_seconds else FOLLOW_UP_WAITING
            self.follow_up = (r["goal"], f"May I do this: {what}? Everything before it is done; only this step is left.",
                              time.time() + last, True)
        unseen = [t for t in r.get("unseen_words") or [] if t.strip()]
        if unseen and st not in ("stopped",):
            # said while the task ended, so the model never read them: they are not lost, they go on from here
            self.rec.event("unseen_words", texts=unseen)
            self.queue.insert(0, f"{r['goal'].rstrip(' .')}. Then the user said: " + " | ".join(unseen))
        if self.queue and (st not in ("stopped", "paused-by-user", "asked") or unseen and st != "stopped"):
            nxt = self.queue.pop(0)
            self.rec.event("from_queue", text=nxt, left=len(self.queue))
            self.start_task(nxt)
        elif self.queue:
            self.rec.event("queue_dropped", texts=list(self.queue), why=st)
            self.say(f"I did not start what you asked for next, because this one ended as {st}. Say it again when you are ready.")
            self.queue.clear()

    def _warn(self, text: str):
        """Something the user has to know about the task that is running, such as "this cannot be undone"."""
        self.rec.event("warned", text=text)
        self.log(f"  OpenView: {text}")
        if self.speaker is not None:
            self.speaker.say(for_ears(text))

    def undo(self):
        rw = self.last_rewind
        ch = rw.changes(0) if rw is not None else []
        if not ch:
            self.say("There is nothing to undo.")
            return
        for c in ch[:12]:
            self.log(f"    {c['change']:9s} {c['path']}")
        done = rw.restore(0)
        self.rec.event("undo", items=done)
        left = rw.changes(0)
        if self.overlay is not None:
            self.overlay.send(can_undo=bool(left))
        n = n_files([c["path"] for c in ch])
        self.say(f"Undone. {n} file{'s' if n != 1 else ''} put back." if not left
                 else f"I put {n} files back, but {n_files([c['path'] for c in left])} are still different.")

    def close(self):
        if self.running():
            self.agent.stop_event.set()
            self.worker.join(10)
        self.awake.release()
        if self.speaker is not None:
            t0 = time.time()
            while self.speaker.busy() and time.time() - t0 < 8:
                time.sleep(0.05)
            self.speaker.stop()
        self._following.set()
        if self.listener is not None:
            self.listener.mic.stop()
        if self.overlay is not None:
            self.overlay.close()


def doubt(r: dict) -> str:
    """The first thing the done-check did not find, in words."""
    bad = [x for x in (r.get("check") or {}).get("results") or [] if x.get("ok") is False]
    if not bad:
        return ""
    more = f", and {len(bad) - 1} more" if len(bad) > 1 else ""
    return f" ({describe([bad[0]['check']])}: {bad[0].get('why') or 'not so'}{more})"


def n_files(paths: list[str]) -> int:
    """A moved file shows up twice (gone here, new there): count it once."""
    return len({p.rstrip("/").rsplit("/", 1)[-1] for p in paths})


def spoken(act: dict, agent) -> str:
    """The proposed action in words that sound right when read aloud."""
    el = agent._elements.get(act.get("id"))
    a = act.get("action")
    if a == "focus_window":
        return "look at the window in front"
    if el is not None and "click" in a:
        return f"click {el.name or 'that ' + el.role}"
    if a == "type":
        return "type this and press Return" if act.get("enter") else "type this"
    if a == "key":
        return f"press {act.get('keys', '').replace('+', ' ')}"
    if a == "open_app":
        app = str(act.get("app"))
        return f"open {app}" if app.startswith("your") else f"open the {app}"
    if a == "take_back":
        return "take the files back from the trash"
    if a in ("move_files", "copy_files"):
        n = len(act.get("files") or act.get("ids") or [])
        return f"{a.split('_')[0]} {n} file{'s' if n != 1 else ''}"
    return "do this"
