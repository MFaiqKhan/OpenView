"""A OpenView session: microphone (or typed lines), the agent, the panel and the voice, together.

Idle: only speech that starts with the wake word ("OpenView, ...") starts a task.
Working: any speech pauses the agent at once. "Stop" ends the task, "continue" resumes it,
other words meant for OpenView join the goal, and background talk is ignored.
Taking the mouse pauses the agent too. "Undo that" restores the files the last task changed.
"""
from __future__ import annotations

import contextlib
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import everyday, later, numbers, osp, proof, quick, router
from . import whatchanged as W
from .agent import DATA, Agent, Options, Recorder, describe_action, is_web_window
from .brain import NO_MODEL
from .donecheck import describe
from .rewind import Gone, Rewind, first_copy, prune
from .safety import NOT_WANTED, goes_out
from .teach import CLEAR, NEXT
from .voice import HOLD, NO, RESUME, STOP, YES, Speech, halts, stops, strip_wake

UNDO = re.compile(r"^\s*(please\s+)?(undo( that| it| this| everything)?|rewind( that| it)?|put (it|that|everything) back|revert( that| it)?)\b[\s.!]*$", re.I)
QUIT = re.compile(r"^\s*((quit|exit|close)( (openview|yourself))|quit|exit|goodbye|good bye|turn yourself off)\b[\s.!]*$", re.I)
# "go to sleep" is not "quit": it goes on running and hears only its own name with "wake up" (22 December 2026: it ended OpenView)
SLEEP = re.compile(r"^\s*(please\s+)?(go (back )?to sleep|sleep( now)?|(stop|quit) listening( to me)?|do(n'?t| not) listen( to me)?( now)?|take a nap)\b[\s.!]*$", re.I)
WAKE_UP = re.compile(r"^\s*(please\s+)?(wake up|(start |begin )?listen(ing)?( to me)?( again)?|are you (there|awake))\b[\s,.!?]*(and\b|then\b)?\s*", re.I)
# what stands on the two buttons of a question: what they do, not "yes" and "no"
ANSWERS = {"send": ("Send it", "Don't send"), "egress": ("Send it", "Don't send"), "purchase": ("Buy it", "Don't buy"), "delete": ("Delete it", "Keep it"),
           "delete-permanent": ("Delete for good", "Keep it"), "destructive": ("Do it", "Don't"), "command": ("Run it", "Don't run"), "open-link": ("Open it", "Don't open"),
           "open-file": ("Open it", "Don't open"), "edit-file": ("Change it", "Leave it"), "settings": ("Change it", "Leave it"), "replace": ("Replace it", "Keep the old one"),
           "move": ("Move it", "Leave it"), "restore": ("Put it back", "Leave it"), "consent": ("Agree", "Don't agree"), "credentials": ("Go on", "Don't"),
           "own-browser": ("Use my browser", "Use another"), "look": ("Let it look", "Don't look")}
# C3: the only things that may start before the sentence is finished; opening an app changes nothing
EARLY = re.compile(r"\b(?:open|start|launch)\s+(?:up\s+)?(?:the\s+|my\s+|a\s+)?(text editor|browser|web browser|file manager|files)\b", re.I)

OPENS = re.compile(r"^\s*(please\s+)?(open|start|launch)\s+(up\s+)?(the\s+|my\s+|a\s+)?[\w.-]+(\s+[\w.-]+)?[\s.!]*$", re.I)


# a sentence that reads like a correction of running work; "right" is how "write" often arrives
CORRECTION = re.compile(r"^\s*(i mean|i meant|rather|no|nope|not|actually|also|and|but|wait|sorry|please|instead|make|use|put|save|add|change|write|right|type|"
                        r"delete|remove|rename|move|copy|call it|name it|open|close|only|just|without|with|in|on|skip|keep|leave)\b", re.I)
# ... and one that is certainly for the running task, so nobody has to be asked: an order, or "no, the other one". Sentences
# that only begin with "and", "but" or "in" are talk as often ("And now the weather for the coming days"). 22 December 2026:
# those went into the task as a wish of the user
LINKS = r"(?:(?:and|but|also|so|then|oh|wait|sorry|please|just|actually|no|nope|now|ok|okay|hey|um+|uh+)\b[\s,.!]*)*"
PLAIN = re.compile(rf"^\s*{LINKS}(?:i mean|i meant|rather|instead|not|only|without|make|use|put|save|add|change|write|right(?!\s*,|\s+(?:now|so|after|before|there|here|at)\b)|"
                   r"type|delete|remove|rename|move|copy|call it|name it|open|close|skip|keep|leave|take|click|press|pick|choose|select|scroll|send|go back|undo)\b", re.I)
REFUSES = re.compile(r"^\s*(?:(?:and|but|oh)[\s,]+)?(?:no|nope|wait|sorry|actually)\b[\s,.!]*(?:it|it['’]?s|that|that['’]?s|this|these|those|them|"
                     r"the (?:other|first|second|third|last|next|previous|left|right|top|bottom|new|old|same|wrong|one|whole)|all|both|just)\b", re.I)
HOW = re.compile(r"^\s*(in|on|with|at|to|as)\b", re.I)          # "in bold", "on the second page": only a few words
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
# "stop that and open the mail": the end of one task and the beginning of another
STOP_THEN = re.compile(r"^\s*(?:stop|cancel|abort|never mind|nevermind)(?:\s+(?:it|that|this|now|please|working|typing|playing))*[\s.,;:!]+"
                       r"(?:(?:and|then|instead|now|please|just)\b[\s,]*)*(.+)$", re.I | re.S)
# words that are a thing as often as an order: "cancel that order, please" must not order (23 December 2026). After a comma or "and" they are an order
THINGS = re.compile(r"(?:order|e?-?mail|download|print|post|book|copy|search|call|message|move|play|back ?up|share|record|upload|check|show|start|close|reply|text|note|scan|update|install|"
                    r"reminder|report|request|run|test|transfer|visit|watch|play\w+|draft|chat|booking|build|sync|export|import)\b", re.I)
# programs that are named like a button in other programs, so "open settings" may mean that button
ALSO_BUTTONS = re.compile(r"\b(settings|preferences|help|search|terminal|console|calendar|mail|messages|photos|maps)\b", re.I)
# words that say nothing about which task is meant
COMMON = {"the", "and", "but", "not", "instead", "write", "right", "type", "make", "put", "save", "add", "use", "change", "open",
          "delete", "remove", "word", "words", "text", "file", "with", "without", "into", "for", "that", "this", "please", "also",
          "actually", "rather", "mean", "meant", "just", "only", "then", "now", "too", "editor", "new", "one", "other", "same"}
HELD = 4.0     # seconds a task stands still at most while the model decides whom some words were meant for
# an answer that says no, and what may follow a plain no without being a wish of its own
SAYS_NO = re.compile(r"^\s*((no|nope|cancel|never mind|nevermind)\b[\s,.;:!-]*)+", re.I)
DECLINES = re.compile(r"^\s*(please\s+)?(don['’]?t|do not)\s*([.!,]|$|(do|send|post|click|press|pay|buy|order|delete|remove|run|submit|share|"
                      r"open|move|overwrite|replace|reply|book|type|use|touch|publish|install|close)\b)", re.I)
NO_MORE = re.compile(r"^\W*((thanks?|thank you|that['’]?s (all|fine|okay|ok|it)|it['’]?s (fine|okay|ok)|not now|leave (it|that)|forget (it|that)|no need|"
                     r"please|(don['’]?t|do not)( (do|send|click|press|run|post|open|delete|touch) (it|that|this))?)\W*)*$", re.I)
THANKS = re.compile(r"^(?=.*\b(thanks?|thank you|cheers|great|perfect|nice|cool|good|awesome|wonderful|excellent|well done)\b)"
                    r"\W*((ok|okay|oh|and|(great|good|nice)( (job|work|one))?|perfect|cool|awesome|wonderful|excellent|thanks?|thank you|cheers|well done|"
                    r"so much|very much|a lot|for (that|this|it|your help|the help)|that['’]?s (great|perfect|nice|good|all|right))\b\W*)+$", re.I)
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
    """What is read aloud: a path is said as its last part ("linux.txt", "Music"), never "tilde slash ...", and "D2:D25", "lines 2-9" as "D2 to D25", "lines 2 to 9"."""
    t = _PATH.sub(lambda m: m.group(1), text)
    t = re.sub(r"\b([A-Z]{1,3}\d+):([A-Z]{1,3}\d+)\b", r"\1 to \2", t)
    t = re.sub(r"\b((?:line|row|paragraph|slide)s? )(\d[\d, -]*)", lambda m: m[1] + re.sub(r"(?<=\d)-(?=\d)", " to ", m[2]), t)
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
        self._client = False             # the task that starts now comes from an MCP client
        self.gate_before = None          # the safety gate that judged last: it knows what stands half-typed in a terminal
        self.agent: Agent | None = None
        self.worker: threading.Thread | None = None
        self.result: dict | None = None
        self.history: list[dict] = []
        self.last_rewind: Rewind | None = None
        self._offers = 0                 # how often the island's undo buttons were set anew
        self.trouble = ""             # what did not start ("I cannot listen ..."): said instead of the greeting
        self._mic_problem = ""
        self.follow_up: tuple[str, str, float, bool] | None = None   # goal, question, until, only a yes or no answers it
        self.awake_until = 0.0
        self.goes_on_until = 0.0         # after "scroll down" a short "and click the first one" needs no "OpenView"
        self._awaiting = False
        self._asked_at = 0.0             # when the open question was asked: words from before it do not answer it
        self._doing, self._said_busy = "", False
        self._claimed = ""               # the answer the user has heard already, while a second look at the result still runs
        self._voice_answer: bool | None = None
        self._early: dict | None = None      # the program started before the sentence was over (Agent.early)
        self._taken_over = False
        self._unclear: list[tuple] = []  # (words, task, answer, open question): the model is thinking about whether they were meant for OpenView
        self._sids: set[str] = set()
        self._talking = False            # somebody is speaking right now
        self._called = False             # ... and began with OpenView's name
        self._typing = False             # the island's text bar is open
        self._cut_in = False             # the user began to speak while a task was running
        self._noise, self._noise_at, self._room_until = 0, 0.0, 0.0     # talk in the room that was not for OpenView (_room_talk)
        self.asleep = False              # "go to sleep": only "OpenView, wake up" counts
        self._sees = ""                  # what the island says about which window is read, and by whom
        self._hinted = 0.0               # when the island said last that only the name counts while others talk
        self._then: list[str] = []       # said when the answer had been given and only a second look still ran: done right after it
        self._instead = ""               # "stop that and open the mail": what follows the stop
        self._back: set = set()          # (task, file) that was put back on its own
        self._too_late: list[str] = []   # said when the task had ended already
        self._after_stop: list[str] = []  # said while a stopped task winds down (it may wait for an answer of the model): done right after it
        self._parked: list[str] = []     # what waited behind a task that a locked screen has ended: "go on" takes it up too
        self._buttons = ("", "")         # what stands on the buttons of the open question, in small letters
        with contextlib.suppress(AttributeError):
            listener.wanted, listener.noisy = self._wants_words, self._room
        self.queue: list[str] = []       # new tasks said while one was running, done one after another
        # access: careful = asks before what cannot be undone; normal = "trust my words", what the task names is done
        # without a question; full = never asks: a step the task's words cover is done (also sudo, also paying), one they
        # do not cover is skipped and listed at the end (user, 22 December 2026)
        self.access = access if access in ACCESS else ("normal" if trust else "careful")
        self.trust = self.access in ("normal", "full")
        self.skipped: list[str] = []
        from .awake import Awake
        self.awake = Awake(log=lambda t: self.rec.event("awake", text=t), exact=True)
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
            overlay.on_changes = lambda: self.events.put(Speech("changes", t=time.time()))
            overlay.on_mic = self.set_microphone
            overlay.send(busy=False, can_undo=False, mic=True if listener is not None else None)
        if hasattr(backend, "on_stop"):
            backend.on_stop = lambda: self.stop_task("shortcut")
        if overlay is not None and getattr(backend, "keys", None):
            backend.on_key = lambda k: overlay.send(key=k)     # the island answers its own question card
            overlay.send(keys=backend.keys)

        self.later = later.Later(DATA / "later.json", downloads=Path(home) / "Downloads", eyes=self._eyes())      # timers, reminders, "tell me when"
        self._later_at, self._clock = 0.0, None
        threading.Thread(target=self._restore_points, daemon=True, name="restore points").start()
        if typed:
            self.read_typed()

    def _restore_points(self):
        """When OpenView starts: the old ones go, and where the first one takes a while (ext4, Windows) it is made now."""
        prune()
        try:
            first_copy([str(r) for r in self.roots])
        except OSError as e:                       # the first task tries it again, and says what is wrong
            self.rec.event("first_copy_error", error=repr(e))

    # ---------- later: timers, reminders, "tell me when ..." (later.py) ----------
    def _eyes(self) -> dict:
        """How later.py looks at the computer. All of it stays here: no model reads along."""
        from . import shells
        from .apps import shown_name

        def window():
            w = self.b.active_window() if hasattr(self.b, "active_window") else None
            return {"id": w["id"], "pid": w["pid"], "name": shown_name(w)} if w and w.get("id") is not None else None

        def command(w):
            job = next((t for t in shells.running(w["pid"]) if t["runs"]), None) if w.get("pid") and os.name != "nt" else None
            return {"name": job["runs"], "pid": job["pid"], "window": w["pid"]} if job else None

        def running(job):
            return any(t["pid"] == job["pid"] and t["runs"] == job["name"] for t in shells.running(job["window"]))
        eyes = {"window": window, "command": command, "running": running}
        if hasattr(self.b, "window_text"):
            eyes |= {"words": lambda w: self.b.window_text(w["id"]), "open": lambda wid: any(w.get("id") == wid for w in self.b.windows())}
        return eyes

    def _about_later(self, rest: str) -> bool:
        """Was that a timer, a reminder, a plan or a question about them? Then it is answered at once, also while a task runs."""
        try:
            said = self.later.answer(rest)
        except Exception as e:  # noqa: BLE001  the model can still take it
            self.rec.event("later_error", text=rest, error=repr(e))
            return False
        if said is None:
            return False
        self.rec.event("later", text=rest, answer=said)
        if self.later.pending is not None:
            self.awake_until = time.time() + 12      # "When?" - "At five."
        self.say(said)
        return True

    def _tick_later(self):
        """Something due? Told by voice, on the island and as a notification, also while OpenView sleeps."""
        now = time.time()
        if now - self._later_at < 0.2 or self._talking or self._awaiting:
            return
        self._later_at = now
        try:
            due = self.later.tick(may_look=not self.running())
        except Exception as e:  # noqa: BLE001
            self.rec.event("later_error", error=repr(e))
            return
        for d in due:
            self.rec.event("due", say=d["say"], do=d["do"])
            if not d["do"] or d["item"]["kind"] != "job":
                chime()
                self.notify(d["say"])
            self.say(d["say"])
            if d["do"]:
                self.queue.append(d["do"])
        if due and self.queue and not self.running() and self.result is None:
            self._while_idle("OpenView, " + self.queue.pop(0))
        if not self.running() and self.overlay is not None:
            t = self.later.next_timer()
            clock = {"until": t["due"], "total": t["seconds"]} if t else None
            if clock != self._clock:
                self._clock = clock
                self.overlay.send(timer=clock)

    def _tell_missed(self):
        """What came due while OpenView was closed."""
        missed, self.later.missed = self.later.missed, []
        if missed:
            said = "While I was closed: " + "; ".join(self.later.missed_line(i) for i in missed[:4]) + (f"; and {len(missed) - 4} more" if len(missed) > 4 else "") + "."
            self.notify(said)
            self.say(said)

    # ---------- small helpers ----------
    def running(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    def show(self, state: str, text: str = "", **kw):
        if self.overlay is not None:
            self.overlay.send(state=state, text=text, **kw)

    def say(self, text: str, aloud: str | None = None):
        """aloud: only this part is spoken, the user has heard the rest."""
        self.log(f"  OpenView: {text}")
        if self.overlay is not None:
            self.overlay.send(say=text)
        if self.speaker is not None:
            self.speaker.say(for_ears(text if aloud is None else aloud)[:300])

    # ---------- the microphone ----------
    def set_microphone(self, on: bool):
        """The island's switch. Off: the program that reads the microphone ends, so really nothing is heard."""
        mic = getattr(self.listener, "mic", None)
        if not hasattr(mic, "switch"):
            return
        mic.switch(on)
        self.listener.level = 0.0
        self.rec.event("microphone_switch", on=on)
        self._set_asleep(False)
        if not self.running() and not self._awaiting:
            self.show("idle", (mic.problem if isinstance(getattr(mic, "problem", ""), str) and getattr(mic, "problem", "") else 'I am listening. Say "OpenView, ..."') if on else "The microphone is off. You can type.")

    def microphone_off(self) -> bool:
        off = getattr(getattr(self.listener, "mic", None), "off", None)
        return isinstance(off, threading.Event) and off.is_set()

    def _set_asleep(self, on: bool):
        self.asleep = on
        self._sound_at = time.time()
        if self.overlay is not None:
            self.overlay.send(mic=None if self.listener is None else not (on or self.microphone_off()), asleep=on)

    def sleep(self):
        self.rec.event("asleep")
        self._set_asleep(True)
        self._talking = self._typing = self._cut_in = False     # nothing of what is being said comes in any more, so its end does not either
        self._unclear.clear()
        self._settle()                       # a running task goes on
        self.say('I am asleep. Say "OpenView, wake up" when you need me.')

    def _while_asleep(self, ev: Speech) -> bool:
        """Is this left alone, because OpenView sleeps? Nothing of it is written down, shown or sent anywhere."""
        if not self.asleep or ev.ours or ev.kind not in ("start", "partial", "final"):
            return False                     # typed, or said into the phone: that is meant for OpenView
        wake, rest = strip_wake(ev.text or "")
        if ev.kind == "final" and STOP.match(rest) and self.later.hush():
            return True                      # the alarm has been heard
        if ev.kind == "partial" or not wake:
            return not (wake and self.running() and STOP.match(rest))        # stopping is never wrong
        if (STOP.match(rest) or halts(rest)) and (self.running() or self._awaiting) or self._awaiting and (YES.match(rest) or NO.match(rest)):
            return False
        if ev.kind == "final" and (m := WAKE_UP.match(rest)):
            self.rec.event("awake")
            self._set_asleep(False)
            more = rest[m.end():].strip()
            if not more:
                self.awake_until = time.time() + 8
                self.say("I am awake.")
                return True
            ev.text = f"OpenView, {more}"
            return False
        return True

    def _tell_sees(self):
        """The small line on the island, while the pointer is on it: which window is read now, and who gets it."""
        try:
            w = self.b.active_window() if hasattr(self.b, "active_window") else None
        except Exception:  # noqa: BLE001  only a line of text
            return
        if self.agent is None or not self.running() or getattr(self.brain, "none", False):
            text = ""
        else:
            from .apps import shown_name
            who = getattr(self.brain, "who", "")
            text = f"Reads {shown_name(w)}. " if w and not self.agent._is_hidden(w) else "Reads no window now. "
            text += f"Goes to {who}." if who and not getattr(self.brain, "local", False) else "Stays on this computer."
        if text != self._sees:
            self._sees = text
            self.overlay.send(sees=text)

    def _claim(self, summary: str | None):
        """The model says it is done, and a second look at the result begins (1 to 6 seconds). The user gets the answer now.
        None: that look found something, so the answer was too early. "": the user has said more, and the task goes on with that."""
        if not summary:
            told, self._claimed = self._claimed, ""
            if told and summary == "":
                self.show("thinking", "Working on it")
            elif told:
                self.log("  [checking] not right yet")
                self.show("thinking", "Something is not right yet. I am looking again.")
                if self.speaker is not None:
                    self.speaker.say("One moment, something is not right yet.")
            return
        self._claimed = summary + ("" if summary[-1:] in ".!?" else ".")
        self.log(f"  [checking] {self._claimed}")
        self.show("checking", self._claimed)
        if self.speaker is not None:
            self.speaker.say(for_ears(self._claimed)[:300])

    def _unsure(self, objection: str):
        """A quick look at the result objects, and that is thought through now, which takes a minute or two. The user has the answer already and may be using
        the computer again: they hear that something may still change."""
        self.log(f"  [checking] thinking through: {objection}")
        if self._claimed:
            self.show("checking", f"{self._claimed} One thing I am not sure about, I am thinking it through: {proof.shorter(objection, 120)}")
            if self.speaker is not None:
                self.speaker.say("I am not sure about one thing. I am thinking it through, that can take two minutes.")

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
            if self._awaiting or self._taken_over or getattr(a, "holding", False) or self._claimed or a.stop_event.is_set() or self.speaker.busy():
                continue
            doing = re.sub(r"['\"]", "", self._doing or "").strip()
            self.speaker.say("Still working." + (f" Now: {doing[:70]}." if doing else ""))

    def read_typed(self):
        threading.Thread(target=self._read_typed, daemon=True).start()

    def _read_typed(self):
        for line in self._lines if self._lines is not None else sys.stdin:
            if line.strip():
                now = time.time()
                self.events.put(Speech("final", "OpenView, " + line.strip(), now, now, ours=True))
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
            self.show("idle", problem or 'I can hear you now. Say "OpenView, ..."')
        level = getattr(self.listener, "level", None)
        if self.overlay is None or level is None or self.asleep or self.microphone_off() or time.time() - self._metered < 0.15:
            return
        self._metered = time.time()
        loud = meter_value(self, 20 * math.log10(max(level, 1e-6)))
        if abs(loud - self._loud) > 0.04:
            self._loud = loud
            self.overlay.send(level=round(loud, 2))
        if level > 1e-5:
            self._sound_at = time.time()
        elif time.time() - self._sound_at > 6 and not problem and not self.running():   # not even noise: muted, or nothing plugged in
            self._sound_at = time.time() + 60
            self.show("idle", "The microphone is silent. Is it muted, or is another input the right one?")

    def run(self, until=None):
        self.show("idle", self.trouble or 'Say "OpenView, ..." and what you need.')
        self._tell_missed()
        while not self.quit.is_set() and not (until and until()):
            self._meter()
            self._tick_later()
            self._go_on_meanwhile()
            ev = self._next(0.05)
            if self.result is not None and not self.running():
                try:
                    self._finish()           # it also begins what waits, and that can go wrong like any request
                except Exception as e:  # noqa: BLE001
                    self._broke(Speech("finish"), e)
            if ev is None:
                continue
            if ev.kind == "eof":
                while self.running() or self.result is not None:     # also the tasks still in the queue
                    if self.running():
                        time.sleep(0.1)
                    else:
                        self._finish()
                break
            try:
                self.handle(ev)
            except Exception as e:  # noqa: BLE001
                self._broke(ev, e)
        self.close()

    def _broke(self, ev: Speech, e: Exception):
        """One request that goes wrong must not take the program along: until 22 December 2026 an "undo that" which met an odd file name
        ended OpenView without a word."""
        import traceback
        self.rec.event("error", doing=ev.kind, error=repr(e), trace="".join(traceback.format_exception(e))[-4000:])
        if (done := getattr(ev, "done", None)) is not None:
            done.set()                       # another thread waits for it
        self._talking = self._typing = self._cut_in = False
        self.say(f"That went wrong: {e.strerror if isinstance(e, OSError) and e.strerror else type(e).__name__}. " + ("The task goes on." if self.running() else "I am still here."))
        if self.running() and not self._awaiting and not self._taken_over:
            self._resume("after an error")

    # ---------- the island's own text bar and Undo button ----------
    def typed_from_island(self, text: str):
        """The user typed into the island's text bar (overlay.py). From the overlay's thread: queued for this one."""
        if text.strip():
            now = time.time()
            self.events.put(Speech("island", text.strip(), now, now))

    def _island_typing(self, on: bool):
        self.events.put(Speech("island_open" if on else "island_closed", t=time.time()))

    def _from_island(self, text: str):
        self._typing = self._cut_in = False
        self._early = None                    # what was started for a sentence before this one
        self.rec.event("typed", text=text, where="island")
        self.log(f"  You (typed): {text}")
        if self.overlay is not None:
            self.overlay.send(heard=text)
        if SLEEP.match(strip_wake(text)[1]):
            self.sleep()
            return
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
                self._client = True
                try:
                    self.start_task(ev.text)
                finally:
                    self._client = False
            ev.started = ok and self.running()
            done = getattr(ev, "done", None)
            if done is not None:
                done.set()
            return
        if self._while_asleep(ev):
            return
        if ev.kind == "undo":                 # the island's Undo button
            if self.running():
                self.show("thinking", "Stop the task first, then undo.")
            else:
                self.undo()
            return
        if ev.kind == "changes":              # ... and the button beside it: what the last task changed
            self.show_changes()
            return
        if ev.kind == "put_back":             # one of the changes, chosen on the phone
            ev.ok, ev.said = self.put_back_one(ev.text)
            ev.done.set()
            return
        if ev.kind == "island":
            self._from_island(ev.text)
            return
        if ev.kind == "island_open":          # the text bar opened: the task holds still, as when someone speaks
            self._line_soon()
            self._typing = True
            self._cut_in = self.running() and not self._awaiting
            if self._cut_in:
                self.agent.pause_event.set()
                self.rec.event("paused", why="typing")
            return
        if ev.kind == "island_closed":
            self._typing = self._cut_in = False
            self._settle()
            return
        if ev.kind == "start":
            self.marks["speech_start"], self._talking, self._called = ev.t, True, ev.ours
            self._early = None
            self._cut_in = self.running() and not self._awaiting
            if self._room() and not ev.ours:
                return                    # a TV, guests: only the name makes the task hold still now (partial)
            if self._cut_in:
                self.agent.pause_event.set()
                self.rec.event("paused", why="speech", after_s=round(time.time() - ev.t, 3))
            self.show("listening")
            return
        if ev.kind == "verdict":
            self._settle()
            return
        if ev.kind == "partial":
            woke, rest = strip_wake(ev.text)
            if self.overlay is not None and (woke or self._awaiting or not self._room()):
                self.overlay.send(heard=ev.text)
            if ev.over and self.speaker is not None and self.speaker.busy():
                # barge-in (echo cancellation, echo.py): real words over OpenView's voice, so OpenView goes quiet
                self.speaker.shutup()
                self.rec.event("barge_in", **self._noted(ev.text), after_speech_start_s=round(ev.t - self.marks.get("speech_start", ev.t), 3))
            if woke or time.time() < self.awake_until:
                self._line_soon()
            if woke and not self._called:
                self._called = True
                if self._room():
                    if self.running() and not self._awaiting:
                        self._cut_in = True
                        self.agent.pause_event.set()
                        self.rec.event("paused", why="called by name")
                    self.show("listening")
            if (STOP.match(rest) and len(rest.split()) <= 4 or self._stop_over_tv(woke, rest)) and (self.running() or self._awaiting):
                # "stop" acts on the first words already, before the sentence is over; stopping early is never wrong
                self._stopped_early = time.time()
                t = self.marks.get("speech_start")
                self.rec.event("stop_early", text=ev.text, after_speech_start_s=round(time.time() - t, 3) if t else None)
                if self._awaiting:
                    self._voice_answer = False
                self.stop_task("voice")
                return
            if self.early_start and not self.running() and self._early is None:
                self._try_early(ev.text, ev.quiet)
            return
        self._talking, late, self._cut_in = False, self._cut_in, False
        wake, rest = strip_wake(ev.text)
        stopped, self._stopped_early = time.time() - self._stopped_early < 6, 0.0
        if (stopped or self.running() or self._awaiting) and not STOP.match(rest) and self._stop_over_tv(wake, rest, all_said=True):
            ev.text = f"OpenView, {(rest := 'stop')}"
        nxt = self._stop_then(rest) if wake else ""
        if stopped and not nxt and (not rest or STOP.match(rest) or halts(rest)):
            self.rec.event("heard", text=ev.text, stt_s=round(ev.stt_s, 3), after_early_stop=True)
            return                # the same "stop" again, now as the whole sentence: it was done already
        ours, room = self._ours(ev.text), self._room()
        if nxt:
            self.rec.event("heard", text=ev.text, stt_s=round(ev.stt_s, 3))
            self.log(f"  You: {ev.text}")
            self.marks["speech_end"], self.marks["final"] = ev.t_end, ev.t
            if self.running():
                self._voice_answer = False if self._awaiting else self._voice_answer
                self.stop_task("voice")
                self._instead = nxt
            else:
                self._while_idle("OpenView, " + nxt)
            return
        self.rec.event("heard", **self._noted(ev.text), stt_s=round(ev.stt_s, 3), lag_s=round(ev.t - ev.t_end, 3) if ev.t_end else None)
        if wake and SLEEP.match(rest):
            self.sleep()
            self._settle()                   # a running task goes on, and an open question stays
            return
        self.marks["speech_end"], self.marks["final"] = ev.t_end, ev.t
        if ours and rest:
            self._noise = 0
        elif ev.more:
            self._room_talk(4)               # a TV: it goes on without a pause
        if ev.text:
            if ours:
                self.log(f"  You: {ev.text}")
            elif not room:
                self.log(f"  [{len(ev.text.split())} words, not clearly for me]")
            if self.overlay is not None and (ours or not room):
                self.overlay.send(heard=ev.text)
        if room and not wake and not STOP.match(rest):
            self._room_words(rest)
            return
        if self._awaiting:
            began = self.marks.get("speech_start", ev.t_end) if ev.t > ev.t_end else ev.t_end      # typed words begin and end at once
            if ev.t_end and began < self._asked_at:
                self._from_before(ev.text)
            else:
                self._answer(ev.text)
        elif self.running():
            self._while_running(ev.text)
        else:
            self._while_idle(ev.text, late)
            self._early = None               # no task came of these words, so nothing takes the program over

    def _stop_then(self, rest: str) -> str:
        """"Stop that and open the mail": what is to be done instead. "" if nothing follows that is a wish of its own."""
        m = STOP_THEN.match(rest)
        nxt = m[1].strip() if m else ""
        if m and THINGS.match(nxt) and not re.search(r"(?:[.,;:!?]|\b(?:and|then|instead|just))\s*$", rest[:m.start(1)], re.I):
            return ""
        return nxt if len(nxt.split()) > 1 and (NEW_TASK.match(nxt) or OPENS.match(nxt) or self.local_command(nxt)) else ""

    def _stop_over_tv(self, wake: bool, rest: str, all_said: bool = False) -> bool:
        """Called by name while a TV talks: what comes behind the "stop" is the TV's."""
        return wake and self._room() and stops(rest, all_said) is True

    def _room_words(self, rest: str):
        """A TV is on, or there are guests: only what begins with the name counts then (and "stop", which is never wrong). 22 December
        2026: sentences of a cooking show ("Now add the onions") started tasks, changed the running one and refused what it asked."""
        if self._awaiting and (YES.match(rest) or (no := SAYS_NO.match(rest)) and NO_MORE.match(rest[no.end():].strip(" ,.;:-"))):
            # a TV says "yes" too, and it must not buy anything; nor should its "no" end what the user waits for
            self.rec.event("answer_without_name")
            self.show("waiting", 'There is talk in the room. Say "OpenView, yes" or "OpenView, no", or press the button.')
        elif rest and time.time() - self._hinted > 60 and (self.running() or self.follow_up or time.time() - self._ended_at < 60) and self._plainly_for_us(rest):
            self._hinted = time.time()
            self.show("waiting" if self._awaiting else self._going() if self.running() else "idle", 'There is talk in the room. Start with "OpenView" if you mean me.')
        if rest:
            self._room_talk(2 if len(rest.split()) > 1 else 1)
        self._settle()

    def _from_before(self, text: str):
        """Words that somebody began to say before the open question was there: they cannot be its answer. A yes to
        the question before it must not approve this one."""
        _, rest = strip_wake(text)
        self.rec.event("not_an_answer", **self._noted(text), why="began before the question")
        if STOP.match(rest):
            self._answer(text)               # stopping is never wrong
        elif not rest or YES.match(rest) or NO.match(rest) and NO_MORE.match(SAYS_NO.sub("", rest)):
            if rest:
                self.show("waiting", "That came before this question. Say yes or no.")
        else:
            n = len(self.agent.extra_user_text)
            self._while_running(text)
            if len(self.agent.extra_user_text) > n:
                self._voice_answer = False       # "no, to Bob instead": the step in question was for the old words, so it is not done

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
        if halts(rest):                      # "stop, that's the wrong file"
            self._voice_answer = False
            self.stop_task("voice")
            return
        said = re.sub(r"[^\w' ]", "", rest.lower().replace("’", "'")).strip()
        if YES.match(rest) or said and said == self._buttons[0]:
            self._voice_answer = True
            return
        if said and said == self._buttons[1]:
            self._voice_answer = False
            return
        if HOLD.match(rest) or RESUME.match(rest):       # "go on" is not clearly a yes to this step, and no refusal either
            self.show("waiting", "The question waits. Say yes or no when you are ready.")
            return
        if sure and QUIT.match(rest):
            self._voice_answer = False
            self._quit_now()
            return
        if (q := self._beside_it(sure, rest)) is not None:
            self._beside(q)                  # "volume down", "what time is it?": no answer, the question stays open
            return
        if sure and W.asked(rest):
            self.about_changes(rest, self.agent.rewind)
            return
        if sure and self.is_new_task(rest) and not re.search(r"\b(first|before|then)\b", rest, re.I):      # "remove the empty box first" is about this task
            self.queue.append(rest)          # a task of its own: neither a yes nor a no to this step
            self.rec.event("queued", text=rest, waiting=len(self.queue))
            self.show("waiting", f"After this I will: {rest}. First: yes or no?")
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
        if wake and (nxt := self._stop_then(rest)):          # typed into the island: handle() has not seen it
            self.stop_task("voice")
            self._instead = nxt
            return
        stop = getattr(self.agent, "stop_event", None)
        if stop is not None and stop.is_set() and rest and not W.asked(rest):
            if STOP.match(rest) or halts(rest):
                self.stop_task("voice")          # also what was to come after it
                return
            # the user has stopped it and says what they want now, but the task still waits for an answer of the model. 23 December 2026:
            # such words went to the dying task and were lost with it
            if not (HOLD.match(rest) or THANKS.match(rest) or YES.match(rest)) and (wake or self._plainly_for_us(rest)):
                self._after_stop.append(rest)
                self.rec.event("after_the_stop", text=rest)
                self.show("paused", f"Stopping, and then: {rest}")
            return
        if self._claimed and wake and self._after_the_answer(rest):
            return
        if wake and rest and (THANKS.match(rest) or self._claimed and YES.match(rest)):
            if THANKS.match(rest):
                self.say("You're welcome.")
            self._resume("thanks")
            return
        if rest and (STOP.match(rest) or halts(rest)):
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
            self.agent.user_paused.clear()
            self._resume("next step")
            return
        if rest and RESUME.match(rest):
            self._unclear.clear()
            self.continue_task("voice")
            return
        if wake and self._about_later(rest):
            self._unclear.clear()
            self._resume("answered")
            return
        if (q := self._beside_it(wake or bool(self._plainly_for_us(rest)), rest)) is not None:
            self._unclear.clear()
            self._resume("done beside it")
            self._beside(q)
            return
        if wake and W.asked(rest):
            self._unclear.clear()
            self._resume("answered")
            self.about_changes(rest, self.agent.rewind)
            return
        if wake and self.is_new_task(rest):
            self._unclear.clear()
            self.queue.append(rest)
            self.rec.event("queued", text=rest, waiting=len(self.queue))
            self.log(f"  Next: {rest}")
            self._resume("queued")
            self.show(self._going(), f"After this I will: {rest}" + (f" ({len(self.queue)} waiting)" if len(self.queue) > 1 else ""))
            return
        sure = True if rest and wake else self._plainly_for_us(rest)
        if sure is None:
            self._ask_whom(rest)
        elif sure:
            self._join(rest)
        else:
            self._room_talk(1)           # a cough, one word
        self._settle()

    def _after_the_answer(self, rest: str) -> bool:
        """The user has the answer already, and only a second look at the result still runs: for them the task is over. "Undo that" or the
        next wish is done right after it, and the look need not come to an end. 22 December 2026: such words went to the model as a
        change of the finished task, and the voice said that something is not right yet. False: they are about the answer."""
        if not rest:
            return False
        if THANKS.match(rest) or STOP.match(rest) or halts(rest):
            return False
        if UNDO.match(rest) or QUIT.match(rest) or CLEAR.match(rest) or W.asked(rest) or W.wants_back(rest) or OPENS.match(rest) or self.is_new_task(rest) \
                or self.local_command(rest):
            self._then.append(rest)
        else:
            return False
        self._unclear.clear()
        self.rec.event("after_the_answer", text=rest)
        if (enough := getattr(self.agent, "enough", None)) is not None:
            enough.set()                     # the look at the result ends now
        self._resume("after the answer")
        return True

    @staticmethod
    def _beside_it(sure: bool, rest: str) -> dict | None:
        """The sound, the music, the time: done at once, whatever else goes on."""
        q = quick.parse(rest) if sure and rest else None
        return q if q is not None and q["action"] == "everyday" and q["op"] in everyday.BESIDE else None

    def _beside(self, q: dict):
        """The sound, the music, the time: the running task does not notice."""
        said = everyday.do(q, self.b, self.home).replace("NOT done: ", "That did not work: ", 1)
        self.rec.event("everyday", op=q["op"], said=said)
        if q["op"] in everyday.ANSWERS and self.speaker is not None:
            self.speaker.say(said)
        self.log(f"  OpenView: {said}")
        self.show("waiting" if self._awaiting else self._going(), said)

    # ---------- talk in the room ----------
    def _wants_words(self, text: str = "") -> bool:
        """Are words that do not begin with the name for OpenView right now? The listener asks when somebody talks for long."""
        now = time.time()
        if self._room():
            return False                 # a TV would be written down like a dictated letter
        return self._awaiting or now < self.awake_until or self.follow_up is not None and now < self.follow_up[2] and now - self._ended_at < 60 \
            or self.running() and self._plainly_for_us(" ".join(text.split()[:20])) is True

    def _ours(self, text: str) -> bool:
        """By the words alone: are they for OpenView? The model may still find out that others are."""
        wake, rest = strip_wake(text)
        if wake or not rest:
            return True
        if self._room():
            return bool(STOP.match(rest)) and (self._awaiting or self.running())
        if self._awaiting or self.running():
            return bool(STOP.match(rest) or halts(rest) or HOLD.match(rest) or RESUME.match(rest) or self._plainly_for_us(rest)
                        or self._awaiting and (YES.match(rest) or NO.match(rest)))
        return time.time() < self.awake_until or time.time() < self.goes_on_until and self._plainly_for_us(text) is True

    def _noted(self, text: str) -> dict:
        """What the session log keeps of words that were heard: talk in the room only as a number. Until 22 December 2026
        everything the microphone heard was written down."""
        return {"text": text} if self._ours(text) else {"words": len(text.split())}

    def _room(self) -> bool:
        return time.time() < self._room_until

    def _room_talk(self, points: int):
        """Talk or noise that was not for OpenView (words 2, a cough 1, speech without an end 4). After a few in a row, a TV
        or guests, only words that begin with the name count: the task does not hold still for every sound any more,
        nothing is sent to the model to ask about it, and the island keeps still."""
        now = time.time()
        self._noise, self._noise_at = (self._noise if now - self._noise_at < 60 else 0) + points, now
        if self._noise >= 4:
            if not self._room():
                self.rec.event("room_talk")
            self._room_until = now + 120

    def _go_on_meanwhile(self):
        """The model has not said yet whom some words were meant for (a busy service took 25 s for it, and the task stood
        still): the task goes on, and the words still count once it has."""
        if self._unclear and not self._talking and not self._typing and not self._taken_over and not self._awaiting and self.running() \
                and time.time() - self.marks.get("final", 0) > HELD and self.agent.pause_event.is_set() and not self.paused_by_user():
            self._resume("no answer yet")

    @staticmethod
    def _words(text: str) -> set[str]:
        return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if len(w) > 2 and w not in COMMON}

    def queued_target(self, text: str) -> int | None:
        """A correction that names only what a task waiting in the queue is about ("write goodbye instead of hello"
        while 'write the word hello' waits) is a change of that task, not of the running one. Which queued task."""
        said = self._words(text)
        running = self._words(self.agent.ledger.text)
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
            self.show(self._going(), f"After this I will: {self.queue[i]}")
            return
        if self.agent.steer(text) is False:
            self.rec.event("too_late", text=text)            # it has ended and only compares its files: _finish goes on with these words
            self._too_late.append(text)
            return
        self.rec.event("steer", text=text)
        self._taken_over = False
        if self.paused_by_user():
            self.show("paused", 'Noted. Still paused: say "OpenView, continue" to go on.')
            return
        self._resume("steer")

    def _settle(self):
        """Use what the model has said about unclear words; go on once nothing is open any more."""
        if self._talking and (self._called or not self._room()):
            return                       # they may go on; what they say ends in here again
        not_me = False
        for item in [x for x in self._unclear if x[2]]:
            text, agent, got, asked = item
            self._unclear.remove(item)
            if got[0] and agent is self.agent:
                self._noise = 0
                self.log(f"  You: {text}")
                if self.running():
                    if asked is not None and self._awaiting and self.question == asked:
                        self._voice_answer = False       # said instead of a yes or no
                    self._join(text)
                elif self.history:
                    self.rec.event("late_words", text=text)
                    self.start_task(text, goes_back=True)
            else:
                not_me = True
                self._room_talk(2)
        if self.running() and (not self._unclear or self._room()) and not self._typing and not self._taken_over and not self._awaiting and self.agent.pause_event.is_set() \
                and not self.paused_by_user():
            self._resume("not for OpenView")
            if not_me:
                self.show("thinking", 'There is talk in the room, so I keep working. Say "OpenView" first if you mean me.' if self._room() else
                          'Not for me, so I carry on. If it was, start with "OpenView".')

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
        n = len(text.split())
        if n <= 25 and not CHAT.search(text) and (PLAIN.match(text) or REFUSES.match(text) or HOW.match(text) and n <= 5
                                                  or re.search(r"\binstead\b", text, re.I)):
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

    def _going(self) -> str:
        return "paused" if self.paused_by_user() else "thinking"

    def _resume(self, why: str):
        """The task goes on after a sentence, unless the user has said "pause": then only "continue" does it. 22 December 2026: asking
        "what did you change?" or naming the next task set a paused one going again."""
        if self.paused_by_user():
            self.rec.event("still_paused", why=why)
            self.show("paused", 'Still paused: say "OpenView, continue" to go on.')
            return
        self.rec.event("resumed", why=why)
        self.agent.pause_event.clear()
        self.show(*(("checking", self._claimed) if self._claimed else ("thinking", "Working on it")))

    def _while_idle(self, text: str, late: bool = False):
        """late: the task ended while these words were being said."""
        wake, rest = strip_wake(text)
        now = time.time()
        if self.later.hush() and (STOP.match(rest) or THANKS.match(rest) or CLEAR.match(rest) or re.match(r"\W*(ok|okay|got it)\W*$", rest, re.I)):
            self.show("idle", "Okay.")       # a timer or an alarm has just rung
            return
        if self.follow_up and now >= self.follow_up[2]:
            self.follow_up = None
        if self.follow_up and rest.strip() and self._answers_follow_up(wake, rest):
            # the answer to the task that ended on a question, also much later and also typed (21 December 2026: a
            # typed "Yes" 16 minutes after "say yes when you are ready" became a new task called "Yes"). The step it
            # leads to still asks on the island if it is risky: typed words never approve a step themselves
            goal, question, _, _ = self.follow_up
            self.follow_up, parked, self._parked = None, self._parked, []
            if STOP.match(rest) or bare_no(rest):
                self.show("idle", "Okay, I left it.")
                return
            self.rec.event("follow_up", text=rest, goal=goal)
            self.start_task(f"{goal}. You asked: {question} My answer: {rest}", goes_back=True)
            self.queue[:0] = parked
            return
        if rest and (YES.match(rest) or bare_no(rest) and not STOP.match(rest)) and not quick.parse(rest):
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
            if self.about_changes(rest):
                return
            if GOES_ON.match(rest) if wake else self.history and self._meant_for_us(rest):
                self.rec.event("late_words", text=rest)
                self.start_task(rest, goes_back=True)
                return
        goes_on = not wake and now < self.goes_on_until and self._plainly_for_us(text) is True
        if not wake and now > self.awake_until and not goes_on:
            self._room_talk(2 if len(text.split()) > 1 else 1)
            self.show("idle", 'I heard you. To give me a task, start with "OpenView".' if text.strip() else 'Say "OpenView, ..." and what you need.')
            return
        if not rest and self._room():
            # what comes next may be the TV's: no window in which words count without the name
            self.say("Yes? Say my name and what you need in one go, there is talk in the room.", aloud="Yes? Say my name and what you need in one go.")
            return
        if not rest:
            self.awake_until = now + 8
            self.say("Yes?")
            return
        self.awake_until = 0.0
        if nxt := self._stop_then(rest):     # "stop that and open the mail", and nothing runs
            rest = nxt
        elif (m := SAYS_NO.match(rest)) and UNDO.match(rest[m.end():]):
            rest = rest[m.end():]            # "no, undo that"
        if (m := WAKE_UP.match(rest)) and not rest[m.end():].strip():
            self.awake_until = now + 8
            self.say("I am awake.")
            return
        if self._about_later(rest):
            return
        if THANKS.match(rest):               # before CLEAR: "thanks" also takes the marks away
            self.clear_marks()
            self.say("You're welcome.")
        elif CLEAR.match(rest):
            self.clear_marks()
            self.show("idle", "Okay.")
        elif QUIT.match(rest):
            self._quit_now()
        elif (STOP.match(rest) or HOLD.match(rest)) and quick.parse(rest) is None:
            self.show("idle", "Nothing is running.")
        elif UNDO.match(rest):
            self.undo()
        elif (nq := numbers.parse(rest)) is not None and nq["cmd"] == "hide":
            self.numbers = []
            self.clear_marks()
            self.show("idle", "Numbers hidden.")
        elif not self.about_changes(rest):
            self.start_task(rest)

    def _line_soon(self):
        """A task is being said or typed: open the line to the model meanwhile (half a second for a far service). Nothing is sent on it yet."""
        if not self.running():
            with contextlib.suppress(Exception):
                self.brain.ready()

    def _answers_follow_up(self, wake: bool, rest: str) -> bool:
        """After a task ended with a question: are these words its answer, or something of their own ("undo that",
        "scroll down", talk in the room minutes later)?"""
        if YES.match(rest) or bare_no(rest) or STOP.match(rest) or RESUME.match(rest):
            return True
        if self.follow_up[3] or self.is_new_task(rest) or UNDO.match(rest) or QUIT.match(rest) or CLEAR.match(rest) or W.asked(rest):
            return False
        if (q := quick.parse(rest)) is not None and q["action"] == "everyday" or later.parse(rest) is not None:
            return False                                              # "mute", "what time is it?", "timer for ten minutes"
        if OPENS.match(rest) and not re.search(r"\b(open|start|app|program|browser)\b", self.follow_up[1], re.I):
            return False                                              # "open the calculator" does not answer "For how many people?"
        if len(rest.split()) >= 2 and self.local_command(rest):       # one word ("four", "Documents") is an answer
            return False
        return wake or time.time() - self._ended_at < 60 or self._meant_for_us(rest)

    # ---------- C3 early start ----------
    def _try_early(self, partial: str, quiet: bool = False):
        """quiet: the person has paused after these words. Then "open <any program>" is no half-said name any more, and
        whatever comes behind it ("... and write a letter") needs the program too."""
        wake, rest = strip_wake(partial)
        if self.launcher is None or self.o.mode != "drive" or getattr(self.o, "dry_run", False) or not (wake or time.time() < self.awake_until):
            return
        m, q = EARLY.search(rest), quick.parse(rest) if quiet else None
        if m and not re.search(NOT_WANTED + "$", rest[:m.start()], re.I):
            app = {"web browser": "browser", "files": "file manager"}.get(m.group(1).lower(), m.group(1).lower())
        elif q is not None and q.get("program") and not ALSO_BUTTONS.search(q["app"]):
            app = q["app"]
        else:
            return
        if re.search(r"browser|firefox|chrom|edge", app, re.I) and getattr(self.launcher, "my_browser", False) is not False:
            return   # first the question whose browser it should be
        front = self.b.active_window() if hasattr(self.b, "active_window") else None
        if not m and is_web_window((front or {}).get("title") or ""):
            return   # "open Discord" may be a link on the page: the task looks first
        self._early = e = {"app": app, "at": time.time(), "windows": self.b.windows(), "front": (front or {}).get("id"), "ready": threading.Event()}
        t0 = self.marks.get("speech_start", time.time())
        self.rec.event("early_start", app=app, after_speech_start_s=round(time.time() - t0, 3), partial=partial)
        self.show("acting", f"Opening {app if app[:1].isupper() else 'the ' + app}")
        threading.Thread(target=self._launch_early, args=(e,), daemon=True).start()

    def _launch_early(self, e: dict):
        try:
            e["started"] = self.launcher(e["app"])
        except Exception as err:  # noqa: BLE001
            e["error"] = str(err)
            self.rec.event("early_error", error=str(err))
        e["ready"].set()

    # ---------- tasks ----------
    def local_command(self, goal: str) -> bool:
        """Done without any model: quick commands, show numbers and the number commands, and (with no model at all)
        a circle around a control."""
        q = quick.parse(goal)
        if q is not None and "name" in q and everyday.ready(q, self.b) is None:
            q = None                         # "switch to French": no window and no program of that name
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
            self._parked = []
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
        self.gate_before = self.gate_before or getattr(self.agent, "gate", None)
        a.client, a.line_before, self.gate_before = self._client, self.gate_before, None
        a.can_resume, a.on_warn, a.on_claim, a.on_doubt, a.goes_back = True, self._warn, self._claim, self._unsure, goes_back
        a.before = self._before(goal, goes_back)
        a.early, self._early = self._early, None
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
        self._doing, self._said_busy, self._claimed = "", False, ""
        if self.speaker is not None and not self.local_command(goal):
            self.speaker.say("On it.")                 # heard at once; the first step takes a few seconds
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
                        rw.mark_end(r["changes"])
                    except Exception as e2:  # noqa: BLE001
                        self.rec.event("undo_mark_error", error=repr(e2))
            r["marks"] = mark
            if a.rewind is not None:          # "scroll down" does not count: undo means the task before it
                self.last_rewind = rw
            elif getattr(a, "no_undo", False):   # no restore point: "undo that" must not take back the task before
                self.last_rewind = None
            self.result = r
            threading.Thread(target=prune, daemon=True, name="restore points").start()      # nobody waits for it
        self.rec.event("task", goal=goal, sid=sid)
        self.log(f"  Task: {goal}")
        self._first_act = None
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()
        if self.speaker is not None and not self.local_command(goal):
            threading.Thread(target=self._progress, args=(a, time.time()), daemon=True).start()

    def _before(self, goal: str, goes_back: bool = False) -> str:
        """What "no, the other one" refers to: the last request and what came of it, if this one seems to go back to it."""
        q = quick.parse(goal)
        if q is not None and q["action"] in ("open_app", "everyday"):
            return ""                        # "close this window" and "open the terminal" stand on their own, however short they are
        # "Write a file called a.txt" stands on its own; an old result told along with it would only mislead
        short = len(goal.split()) <= 5 and not re.search(r"\.\w{2,4}\b|\b(called|named)\b", goal)
        if not (goes_back or GOES_ON.match(goal) or BACK.search(goal) or short and CORRECTION.match(goal)):
            return ""
        told = []
        for r in reversed(self.history[-4:]):
            if time.time() - r.get("at", self._ended_at) > 600:
                break
            told.insert(0, f"the user said {r.get('goal', '')[:200]!r}; OpenView answered {(r.get('summary') or r.get('question') or r['status'])[:160]!r}")
            if not r.get("small"):
                break                        # "make it shorter" after "what time is it?" means the letter from before
        return "; then ".join(told)

    def _status(self, state: str, text: str = ""):
        if state == "acting" and self._first_act is None and text:
            self._first_act = time.time()
            end = self.marks.get("speech_end") or 0
            if end:
                d = {"speech_end_to_first_action_s": round(self._first_act - end, 2)}
                self.latencies.append(d)
                self.rec.event("latency", **d)
        if state in ("paused", "acting", "thinking"):
            # with hold_for_hand it goes on by itself once the hand is still. 23 December 2026: a cough after that held it for two minutes
            self._taken_over = state == "paused" and not getattr(self.o, "hold_for_hand", True)
        if state == "acting" and text:
            self._doing = text
        if text and state in ("acting", "guide", "blocked", "paused"):
            self.log(f"  [{state}] {text}")
        if state != "idle":
            self.show(state, text)
        if self.overlay is not None and state in ("acting", "thinking"):
            self._tell_sees()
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
            from .safety import ADD_ONLY, OPENS_ONLY, RISKY_BUTTONS, SEND_NAMES, WEIGHTY_BUTTONS, in_english
            name = in_english(name)               # "Senden" is a "Send" button too
            gives = GIVES.search(name)
            risky = not OPENS_ONLY.fullmatch(name) and (any(rx.fullmatch(name) for rx, *_ in WEIGHTY_BUTTONS) or RISKY_BUTTONS.search(name) or gives or SEND_NAMES.search(name) and not ADD_ONLY.fullmatch(name.strip()))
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
        self._buttons = tuple(x.lower() for x in ANSWERS.get(dec.category, ("Do it", "Don't")))
        self._voice_answer, self._asked_at, self._awaiting = None, time.time(), True
        self.rec.event("confirm", what=what, reason=dec.reason)
        if dec.category == "look":
            what = f"look at {act.get('window')!r}"
        if act.get("action") == "key":       # "key shift+Delete" -> "Press Shift+Delete" (in the open window)
            keys = "+".join(k[:1].upper() + k[1:] for k in str(act.get("keys", "")).split("+"))
            what = f"press {keys}"
        text = f"{what[:1].upper() + what[1:]}?\n{dec.reason[:1].upper() + dec.reason[1:]}." if dec.category in ("own-browser", "look") else \
            f"{what}\n{dec.reason[:1].upper() + dec.reason[1:]}." + f"\n{goes_out(dec)}".rstrip() + " Should I?"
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
                self._point_at(act)
                yes, no = ANSWERS.get(dec.category, ("Do it", "Don't"))
                ok = self.overlay.confirm(text, total, also=lambda: self._voice_answer, stop=self.agent.stop_event, yes=yes, no=no)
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

    def _point_at(self, act: dict):
        """While the question is open a ring stays around what it is about."""
        from .agent import AIM_VERBS
        el = self.agent._elements.get(act.get("id"))
        if el is not None and getattr(el, "box", None) and getattr(self.b, "overlay_hidden", False) and act.get("action") in AIM_VERBS:
            self.overlay.send(aim={"box": list(el.box), "label": f"{AIM_VERBS[act['action']]} {(el.name or el.role)[:40]}?", "hold": True})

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
        self._unclear.clear()                  # words from before the stop start nothing after it
        self._instead = ""
        self._after_stop.clear()
        self._too_late.clear()
        if self.queue or self._then:           # "stop" means all of it, also what was said for later
            self.rec.event("queue_dropped", texts=[*self._then, *self.queue])
            self.queue.clear()
            self._then.clear()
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
            self._clock = None               # the user's own timer comes back with the next look
        if not self.queue or r.get("status") in ("stopped", "paused-by-user", "asked"):
            self.awake.release()
        if self.overlay is not None:
            self.overlay.send(busy=False)
        st = r["status"]
        summary = (r.get("summary") or "").strip()
        facts = proof.last_words(r.get("proof") or {}, st.startswith("done"))
        if self._instead:
            st = r["status"] = "stopped"     # it may have come to its end in the same moment
        text = {"done-checked": summary or "Done.",
                "done-unchecked": summary or "Done.",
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
                     else in_words(str(r.get("error") or st), getattr(self.brain, "local", not getattr(self.brain, "who", ""))))
        if text and text[-1] not in ".!?":
            text += "."
        if facts and st in ("done-checked", "done-unchecked", "done-claimed", "step-limit", "stuck"):
            text += " " + facts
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
        q = quick.parse(r.get("goal") or "")
        r["small"] = q is not None and q["action"] == "everyday"
        self.history.append(r)
        self._ended_at = r["at"] = time.time()
        # "volume down" has nothing to undo: the task before it can still be taken back
        beside = self.agent is not None and getattr(self.agent, "rewind", self) is None and not getattr(self.agent, "no_undo", False)
        self._offer_undo(self.last_rewind if r.get("changes") or beside else None)
        self.rec.event("result", status=st, text=text, steps=r.get("steps"), seconds=r.get("seconds"),
                       changes=r.get("changes"))
        self.show("done" if st.startswith("done") and "failed" not in st and not proof.open_points(r.get("proof")) else "idle", text)
        if st == "done-quick" and not r.get("aloud"):     # the user sees it happen; a voice would only be in the way. A question gets its answer
            self.log(f"  OpenView: {text}")
            self.goes_on_until = time.time() + 4
        else:
            text = re.sub(r"\.\.+", ".", text)
            told, self._claimed = self._claimed.rstrip(" .!?"), ""
            self.say(text, *([text[len(told):].lstrip(" .!?")] if told and text.startswith(told) else ()))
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
        unseen = [t for t in [*(r.get("unseen_words") or []), *self._too_late] if t.strip()]
        self._too_late = []
        if unseen and st != "stopped" and not getattr(getattr(self.agent, "stop_event", None), "is_set", bool)():
            # said while the task ended, so the model never read them: they are not lost, they go on from here. A finished request is not
            # said again as a whole ("send the letter to Anna" would send it twice): what was done is told along with the words
            self.rec.event("unseen_words", texts=unseen)
            self.start_task(" | ".join(unseen) if st.startswith("done") else f"{r['goal'].rstrip(' .')}. Then the user said: " + " | ".join(unseen), goes_back=True)
            return
        if self._instead:
            nxt, self._instead = self._instead, ""
            self._while_idle("OpenView, " + nxt)
            return
        self.queue[:0], self._then = self._then, []
        if self.queue and st in ("screen-locked", "share-stopped"):      # they would all end at once in the same way
            self._parked, self.queue = self.queue[:], []
            self.rec.event("queue_parked", texts=self._parked)
            self.say(f"What you asked for next ({len(self._parked)}) waits too, and “go on” takes it up.")
        if self.queue and st in ("stopped", "paused-by-user", "asked"):
            self.rec.event("queue_dropped", texts=list(self.queue), why=st)
            self.say("I did not start what you asked for next, because " + {"asked": "this task ended with a question", "stopped": "this task was stopped"}.get(st, "you took over") +
                     ". Say it again when you are ready.")
            self.queue.clear()
        self.queue += self._after_stop
        self._after_stop = []
        waits = self.follow_up if st == "unanswered" else None      # the step that waited for a yes can still be taken up after the next task
        while self.queue and not self.running() and self.result is None and not self.quit.is_set():
            nxt = self.queue.pop(0)
            self.rec.event("from_queue", text=nxt, left=len(self.queue))
            self._while_idle("OpenView, " + nxt)
        self.follow_up = self.follow_up or waits

    def _warn(self, text: str):
        """Something the user has to know about the task that is running, such as "this cannot be undone"."""
        self.rec.event("warned", text=text)
        self.log(f"  OpenView: {text}")
        if self.speaker is not None:
            self.speaker.say(for_ears(text))

    def _offer_undo(self, rw: Rewind | None):
        """The island's two buttons, there while the last task's changes can be put back: "3 changes" and Undo."""
        self._offers += 1                     # what is still being counted is out of date now
        if self.overlay is None:
            return
        self.overlay.send(can_undo=rw is not None, changes=0)
        if rw is None:
            return

        def count(this=self._offers):         # beside the answer, which must not wait for it
            with contextlib.suppress(OSError, ValueError):
                n = len(W.gather(rw))
                if self._offers == this and not self.running():
                    self.overlay.send(can_undo=n > 0, changes=n)
        threading.Thread(target=count, daemon=True, name="what changed").start()

    def show_changes(self, rw: Rewind | None = None):
        """The window that shows what the last task changed, line by line. It is a program of its own (GTK 4, the island is GTK 3)."""
        from .app import launch
        self.rec.event("changes_shown")
        rw = rw or self.last_rewind
        launch("changes", *([rw.session] if rw is not None else []))

    def about_changes(self, words: str, rw: Rewind | None = None) -> bool:
        """"What did you change?", "show me the changes" and "put budget.xlsx back" are answered here, at once and from the
        disk: no model is asked. False: the words mean something else."""
        kind, rw = W.asked(words), rw or self.last_rewind
        if not kind and (rw is None or self.running() or not W.wants_back(words)):      # the words first: every request comes through here
            return False
        try:
            changes = W.gather(rw) if rw is not None else []
        except (OSError, ValueError) as e:
            self.rec.event("changes_error", error=repr(e))
            if kind:
                self.say(str(e) if isinstance(e, Gone) else "I cannot tell what changed: the files could not be compared.")
            return bool(kind)
        if kind:
            self.rec.event("changes_told", n=len(changes))
            blind = W.not_saved(rw)
            self.say(" ".join(x for x in (W.tell(changes) if changes or self.running() and not blind else "" if blind else
                                          "The last task changed no files." if self.history else "I have not changed anything yet.", blind) if x))
            if kind == "show" and changes:
                self.show_changes(rw)
            return True
        some = W.named(words, changes)
        if not some:
            if (blind := W.not_saved(rw, "undo")) and any(f.lower() in words.lower() for r in rw.skipped() if W.os.path.isdir(r["root"]) for f in W.os.listdir(r["root"])):
                self.say(blind)              # and not a new task, in which the model would make up what the file said before
                return True
            return False
        if len(some) > 1:
            self.say(f"{len(some)} changes fit that. I opened the list, so you can pick one.")
            self.show_changes()
            return True
        self.say(self._put_back(rw, some[0], changes))
        return True

    def _put_back(self, rw: Rewind, c: W.Change, every: list[W.Change]) -> str:
        return self._put_back_and_say(rw, c, every)[1]

    def _put_back_and_say(self, rw: Rewind, c: W.Change, every: list[W.Change]) -> tuple[bool, str]:
        done = W.put_back(rw, c, every)
        self.rec.event("undo", items=done, only=c.name)
        self._offer_undo(rw)
        return bool(done) and not W.stayed(c, done), W.back_words(c, done)

    def put_back_one(self, path: str) -> tuple[bool, str]:
        """(is it as it was?, what to say)"""
        if self.running():
            return False, "Stop the task first, then put it back."
        try:
            every = W.gather(self.last_rewind) if self.last_rewind is not None else []
            c = next((c for c in every if osp.slashes(c.full) == osp.slashes(path)), None)
            if c is None:
                # put back a moment ago, or on a list that is older than the last task: then nobody has looked at the file
                was = (getattr(self.last_rewind, "session", None), path) in self._back
                return was, "That is as it was already." if was else "That is not among the changes of the last task."
            done = self._put_back_and_say(self.last_rewind, c, every)
            if done[0]:
                self._back.add((self.last_rewind.session, path))
            return done
        except Gone as e:
            return False, str(e)

    def undo(self):
        rw = self.last_rewind
        try:
            before = W.gather(rw) if rw is not None else []
            if not before:
                self.say(W.not_saved(rw, "undo") or "There is nothing to undo.")
                return
            for c in before[:12]:
                self.log(f"    {c.words()}")
            done = rw.restore(0)
            self.rec.event("undo", items=done)
            after = W.gather(rw)
        except Gone as e:                    # cleaned away, or its notes are damaged: then nothing is touched
            self.rec.event("undo_error", error=str(e))
            self.last_rewind = None
            self._offer_undo(None)
            self.say(str(e))
            return
        self._offer_undo(rw if after else None)
        n = max(0, W.count(before) - W.count(after))
        back = f"{n:,} file{'s' if n != 1 else ''} put back." if n else ""
        self.say(" ".join(x for x in ("Undone." if not after else "", back, W.why_left(done) if after else "") if x))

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


def in_words(error: str, local: bool) -> str:
    """What ended a task, for somebody who has never seen "[Errno 111]"."""
    if re.search(r"Connection refused|Errno 111|WinError 10061", error):
        return "The model on this computer does not answer. Start Ollama, or choose another model in Settings, Model." if local else \
            "The model service does not answer at its address. Try again, or choose another one in Settings, Model."
    if re.search(r"name resolution|Name or service not known|getaddrinfo|Network is unreachable|No route to host", error, re.I):
        return "I cannot reach the model: this computer seems to be offline. Quick commands and timers still work."
    if re.search(r"certificate verify|CERTIFICATE_VERIFY_FAILED", error, re.I):
        return "The connection to the model could not be proven safe (certificate). Check the date of this computer, and whether a filter or antivirus reads your traffic."
    if re.search(r"is full right now|are used up|refused the API key|has no balance left", error):
        return f"The model does not answer: {error.rstrip('.')}. (Settings, Model.)"
    if re.search(r"timed? ?out", error, re.I):
        return "The model took too long to answer, so I stopped. Give the task again, or choose a faster one in Settings, Model."
    return f"Something went wrong: {error}"


def chime():
    """A short bell before a timer or a reminder is spoken. Without one it is only spoken."""
    try:
        if os.name == "nt":
            import winsound
            winsound.MessageBeep()
            return
        if sys.platform == "darwin":
            subprocess.Popen(["afplay", "/System/Library/Sounds/Glass.aiff"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        f = next((p for p in (Path("/usr/share/sounds/freedesktop/stereo") / n for n in ("alarm-clock-elapsed.oga", "complete.oga")) if p.exists()), None)
        if f is not None and shutil.which("pw-play"):
            subprocess.Popen(["pw-play", str(f)], start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        pass


def bare_no(rest: str) -> bool:
    """"No", "no thanks", "never mind", "don't": nothing but a no. "Cancel my subscription" and "no, the other one" are wishes."""
    return bool(NO.match(rest)) and NO_MORE.match(SAYS_NO.sub("", rest)) is not None


def doubt(r: dict) -> str:
    """The first thing the done-check did not find, in words."""
    bad = [x for x in (r.get("check") or {}).get("results") or [] if x.get("ok") is False]
    if not bad:
        return ""
    more = f", and {len(bad) - 1} more" if len(bad) > 1 else ""
    return f" ({describe([bad[0]['check']])}: {bad[0].get('why') or 'not so'}{more})"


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
