"""Another model at the hard moments of a task.

Most steps are plain, and a small quick model does them well. Some tasks go wrong because it is stuck and does not see it. Then another
model, which the user has named, decides the next few steps. Nothing else changes: it sees what the first one would see, and each of its
steps goes through the same checks and questions. It is another company's computer, so it is never chosen without the user.

    TANDEM_HELPER=gemini:gemini-3-flash-preview     a saved service, and one of its models (without one: the model saved with it)
    TANDEM_HELPER=think                             no other model: the usual one takes its time at these moments"""
from __future__ import annotations

import contextlib
import re
import time

from . import cloud
from .brain import parse_json, schema_for, system_for, tidy

FEW = 2             # so many steps in a row are its own, then the first model goes on
MOST = 10           # and not more than this in one task: it may cost money
LONG, AGAIN = 15, 8       # a task that takes so many steps is often going wrong; and once more every so many steps
PATIENCE = 45.0     # seconds for its answer
RESTS = 600.0       # it refused or was full: not asked again for so long

_LOOP = re.compile(r"you repeated the same steps|did exactly this|read exactly this|typed exactly this|undo was pressed 6 times|are the same as the \d+ before them")
_BAD = re.compile(r"-> (?:NOT|error|BLOCKED|CHECK FAILED)|\(screen did not change\)|your last reply was not")
_NO_FAULT = re.compile(r"NOT (?:clicked|dragged): .*(?:changed while you were deciding|came in front of|moves or has moved)|the user (?:said no|took the mouse)", re.S)


def hard(history: list[str], long: bool = False) -> str:
    """Why this is a hard moment, or ""."""
    done = [h for h in history if "-> " in h or h.startswith("(your last reply")]
    last = done[-1] if done else ""
    if _LOOP.search(last):
        return "loop"
    if last.startswith(("done -> a second look", "done -> NOT YET: a second look")):
        return "doubt"
    if last and _BAD.search(last) and sum(bool(_BAD.search(h)) and not _NO_FAULT.search(h) for h in done[-3:]) >= 2:
        return "failed"
    return "long" if long else ""


def make(which: str) -> cloud.DeepSeek:
    """The model that is named: at its own service, and nowhere else."""
    name, _, model = which.partition(":")
    r = next((s for s in cloud.extra_services() if s["name"] == name.strip().lower()), None)
    if r is None:
        raise cloud.CloudError(f"no saved service named {name}. Saved: {', '.join(s['name'] for s in cloud.extra_services()) or 'none'}")
    return at({**r, "model": model.strip() or r["model"]})


def at(route: dict) -> cloud.DeepSeek:
    b = cloud.DeepSeek(key="none")
    b._use(route)
    b.routes, b.waits, b._second_round = [], ((), ()), True         # full or refused: no waiting and no other service, the first model goes on
    return b


class Helper:
    def __init__(self, which: str, tell=None):
        self.which, self.tell, self.brain, self.left, self.used, self.why, self.rests = which.strip(), tell, None, 0, 0, "", 0.0
        self.long_at = LONG
        self.thinks = self.which.lower() == "think"

    def begin(self):
        self.left, self.used, self.why, self.long_at = 0, 0, "", LONG

    def turn(self, history: list[str], step: int) -> bool:
        """Is this step a matter for the helper?"""
        if self.used >= MOST:
            return False
        long = step >= self.long_at        # not "step 15": that one may have been sent along with the step before
        if long:
            self.long_at = step + AGAIN
        if why := hard(history, long):
            self.left, self.why = FEW, why
        if self.left <= 0:
            return False
        self.left, self.used = self.left - 1, self.used + 1
        return True

    def _ready(self):
        if self.thinks or time.monotonic() < self.rests:
            return None
        if self.brain is None:
            try:
                self.brain = make(self.which)
            except (cloud.CloudError, OSError):
                self.rests = float("inf")
                raise
        return self.brain

    def _ask(self, msgs: list, schema, first):
        """The helper's answer, or None if there is none now."""
        b = self._ready()
        if b is None:
            return None
        if self.tell:
            with contextlib.suppress(Exception):
                self.tell(f"This is a hard one. Asking {b.model}")
        n = len(b.calls)
        try:
            return b._chat(msgs, schema, timeout=PATIENCE)
        except cloud.CloudError:
            self.rests = time.monotonic() + RESTS
            raise
        finally:
            first.calls += [{**c, "helper": True} for c in b.calls[n:]]

    def decide(self, first, obs: str, img: str | None):
        """The next step, as first.decide gives it. first: the usual model, whose rules and abilities count (what it may do is checked by them)."""
        b = self._ready()
        if b is None:
            return None
        b.temperature = first.temperature
        msg = {"role": "user", "content": obs} | ({"images": [img]} if img and b.sees else {})
        raw, dt = self._ask([{"role": "system", "content": system_for(first)}, msg], schema_for(first), first)
        act = tidy(parse_json(raw))
        if not act.get("action") or act.get("thought") == "unparseable reply":
            raise ValueError(f"no step in the reply: {raw[:80]!r}")
        return act, dt, raw

    def advise(self, first, prompt: str) -> tuple[str, float]:
        """An answer in words: the helper's, or the usual model's if it has none now."""
        if self.used < MOST:
            with contextlib.suppress(cloud.CloudError, OSError):
                if (said := self._ask([{"role": "user", "content": prompt}], None, first)) is not None:
                    self.used += 1
                    return said
        return first.ask_text(prompt)
