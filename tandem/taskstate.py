"""Where the task stands: a few facts at the end of what the model reads, after its own long history.

What the user asked for stands at the top, thousands of words earlier. Nobody told the model which document it had changed and
not saved, or that it had only looked around for a while. All of it is worked out here, without a question to a model. These are facts and no
orders: a check list that pushed the model once turned right work into wrong work (eval/RESULTS.md, r09)."""
from __future__ import annotations

import os
import re

from . import osp

TITLE = "WHERE THE TASK STANDS (facts, no new orders; GOAL decides):"
MANY_LOOKS = 8                 # so many steps in a row that only looked
MOST_PARTS, LONGEST = 8, 220

# places where a mark does not end a sentence: quotes, addresses, file names, numbers, short forms
_WHOLE = re.compile(r"\"[^\"\n]*\"|“[^”\n]*”|(?<!\w)'[^'\n]*'(?!\w)|\w+://\S*[^\s.,;!?]|(?<!/)[~/][\w./-]*\w|\b[\w-]+(?:\.[\w-]+)+|\b(?:e\.g|i\.e|etc|vs|Mr|Mrs|Dr|No)\.")
_DO = (r"add|align|apply|append|arrange|attach|bold|book|calculate|center|change|clear|click|close|compare|compute|convert|copy|count|create|crop|"
       r"delete|do not|don['’]t|download|enter|export|extract|fill|find|format|highlight|include|insert|install|keep|leave|make|mark|merge|move|name|open|order|"
       r"paste|post|print|put|remove|rename|replace|reply|resize|save|select|send|set|show|sort|sum|summarize|switch|tell|translate|turn|underline|"
       r"unzip|update|upload|write")
_CUT = re.compile(rf"(?<=[.!?])\s+|;\s+|\n+|,?\s+(?:and\s+)?then\s+|,\s+(?:and\s+)?(?:also\s+)?(?=(?:{_DO})\b)|\s+and\s+(?:also\s+)?(?=(?:{_DO})\b)", re.I)

_NOT = re.compile(r"\b(?:not|never|without|except|instead|avoid|no)\b|n['’]t\b", re.I)

_MEANT = re.compile(r"\b(?:remove|delete|erase|replace|change|from|instead of|click|press|open|in|of|on|than)\s+(?:(?:the|a|this|column|button|link|tab|file|folder|sheet|word|text)\s+)*$", re.I)

_SECRET = re.compile(r"\b(?:pass ?(?:word|code|phrase)s?|pin|secret|api key|token|cvv|otp)\b", re.I)

LOOKS = {"scroll", "wait", "focus_window", "read_files", "read_pages", "recall"}
EDITS = {"type", "set_cells", "fill_cells", "choose", "drag", "append_text", "edit_text"}
EDIT_KEYS = re.compile(r"^(delete|backspace|return|enter|(ctrl|control)\+(v|x|b|i|u|d|m|z|y|e|l|r|j|shift\+v|shift\+z))$")
OFFICE = re.compile(r"^\*?(?P<doc>.+?) [-–—] LibreOffice (?:Calc|Writer|Impress|Draw|Math)$")


def parts(goal: str) -> list[str]:
    """What the user asked for, cut into its parts, in their own words. Nothing is left out or put differently."""
    kept: list[str] = []

    def hide(m):
        kept.append(m[0])
        return f"\x00{len(kept) - 1}\x01"
    text = _WHOLE.sub(hide, (goal or "").replace("\x00", "").replace("\x01", ""))
    out = []
    for p in _CUT.split(text):
        p = re.sub(r"\x00(\d+)\x01", lambda m: kept[int(m[1])], p or "").strip(" \t,")
        if out and re.fullmatch(r"(?:and |but )?(?:also|please|finally|next|then|and|but)", out[-1], re.I):
            p = f"{out.pop()} {p}"          # "Also, delete ..." is one part
        if re.search(r"\w", p):
            out.append(p)
    while len(out) > MOST_PARTS:       # a long letter: the shortest neighbours go together, so that nothing is lost
        i = min(range(len(out) - 1), key=lambda k: len(out[k]) + len(out[k + 1]))
        out[i:i + 2] = [f"{out[i]} {out[i + 1]}"]
    return out


def wanted(goal: str) -> list[str]:
    """Words in quotes that belong into the result. Not those the user warns of, or that only say which thing is meant."""
    out = []
    for m in re.finditer(r"\"([^\"\n]{1,300})\"|“([^”\n]{1,300})”|(?<!\w)'([^'\n]{1,300})'(?!\w)", goal or ""):
        before = re.split(r"[.!?;,\n]\s", goal[max(0, m.start() - 60):m.start()])[-1]
        if not _NOT.search(before) and not _MEANT.search(before) and re.search(r"\w", m[0]):
            out.append(next(x for x in m.groups() if x))
    return list(dict.fromkeys(out))


def _short(p: str) -> str:
    p = " ".join(p.split())
    return p if len(p) <= LONGEST else p[:LONGEST - 60] + " [...] " + p[-50:]


class TaskState:
    def __init__(self, home: str = ""):
        self.home = home
        self.looks = 0                              # steps in a row that only looked
        self.edits: dict[str, list] = {}            # document -> [steps that changed it since it was last saved, time of the last one]
        self.typed = ""

    def step(self, act: dict, outcome: str, changed: bool, title: str, now: float):
        """After a step. title: of the window that was in front."""
        a, keys = act.get("action"), re.sub(r"\s", "", str(act.get("keys") or "")).lower()
        failed = outcome.startswith(("NOT", "error"))
        nothing = not failed and not changed and a in ("click", "right_click", "double_click", "key")
        self.looks = self.looks + 1 if a in LOOKS or a == "key" and keys in ("escape", "esc", "pagedown", "pageup") or nothing else 0
        if failed:
            return
        self.typed = (self.typed + "\n" + "\n".join(str(v) for k, v in act.items() if k not in ("thought", "effect", "action")))[-20000:]
        m = OFFICE.match(title or "")
        if m is None:
            return
        if re.search(r"\bsaved, .* was just written", outcome):
            self.edits.pop(m["doc"], None)
        elif a in EDITS or a == "key" and changed and EDIT_KEYS.match(keys):
            n = self.edits.get(m["doc"], [0, 0.0])[0]
            self.edits[m["doc"]] = [n + 1, now]

    def _open_edits(self, titles: list[str], files: list[str]) -> list[str]:
        """Office documents that were changed and not saved. Their titles do not say so; the time of the file on the disk does."""
        out = []
        for doc, (n, when) in list(self.edits.items()):
            if not any((m := OFFICE.match(t or "")) and m["doc"] == doc for t in titles):
                del self.edits[doc]                 # its window is closed
                continue
            for f in files:
                if os.path.basename(f) == doc:
                    try:
                        if os.path.getmtime(osp.expand(f, self.home)) > when:      # saved through a menu
                            del self.edits[doc]
                            break
                    except OSError:
                        pass
            if doc in self.edits:
                out.append(f"{doc!r} ({n} step{'s' * (n != 1)} since it was last saved)")
        return out

    def lines(self, goal: str, later: list[str], unsaved: list[str], titles: list[str], files: list[str], seen: str) -> list[str]:
        """The block. unsaved: titles that say so themselves. seen: what the model gets to see now, without GOAL and HISTORY."""
        out = [TITLE]
        goal = "\n".join(x for x in re.split(r"(?<=[.!?])\s+|\n", goal or "") if not _SECRET.search(x))    # a password is not repeated, nor missed ("not typed yet")
        p = parts(goal)
        if len(p) > 1:
            out.append("  GOAL in its parts (some only explain; of the others each one counts): " + " ".join(f"({i}) {_short(x)}" for i, x in enumerate(p, 1)))
        elif p:
            out.append("  GOAL once more: " + _short(p[0]))
        if later:
            out.append("  Said later, and it wins where the two differ: " + " | ".join(repr(_short(x)) for x in later[-3:]))
        there = " ".join((seen + "\n" + self.typed).lower().split())
        words = [w for w in wanted(goal) if " ".join(w.lower().split()) not in there]
        if words and not later:
            out.append("  Quoted in GOAL, but not typed yet and not to be seen now: " + ", ".join(repr(w[:80]) for w in words[:5]))
        left = [repr(t[:80]) for t in unsaved] + self._open_edits(titles, files)
        if left:
            out.append("  Changed and not saved yet: " + ", ".join(left[:4]))
        if self.looks >= MANY_LOOKS:
            out.append(f"  The last {self.looks} steps only looked, waited or had no effect; nothing was changed")
        return out
