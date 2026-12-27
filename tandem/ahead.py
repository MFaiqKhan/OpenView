"""Steps the model sends along for things that are not on the screen yet: "Tools, then the entry Options...".

The model writes what is on the control ("called"), and OpenView looks for it once the step before has opened it. It is
used only if exactly one control says that; otherwise the rest of the reply is dropped and the model looks for itself.
No model call. Every step still goes through the gate like any other."""
from __future__ import annotations

import re
import unicodedata

# what can be pressed or filled. Text on a page, headings and pictures are not something to press
CONTROLS = re.compile(r"button|menu|item|tab\b|link|entry|editbar|combo|check|radio|spin|slider|switch|^text$|password")
FIELD = re.compile(r"entry|editbar|combo|spin|^text$|password")
# words that stand on the answers of any dialog: what they do depends on the question, so the question must have been there already
ANSWERS = re.compile(r"(ok(ay)?|yes|no|apply|continue|proceed|next|accept|agree|allow|confirm|submit|send|finish|done|save|don.?t save|discard|replace|overwrite|"
                     r"merge|skip|retry|delete|remove|erase|format|reset|install|uninstall|quit|exit|close|restart|stop|buy|pay|order|i agree)\b.{0,24}", re.S)
USES = {"click", "double_click", "right_click", "type", "choose"}


def plain(name) -> str:
    """The words on a control without what differs between a menu and what people write: dots, case, shortcuts, colons."""
    t = unicodedata.normalize("NFKC", str(name or "")).replace("’", "'").casefold()
    t = re.sub(r"\s*(\((ctrl|shift|alt|cmd|meta|f\d)[^)]*\)|\t.*)$", "", t)
    return re.sub(r"\s+", " ", t).strip(" .:…*")


def find(act: dict, elements, before, stayed: bool):
    """The one control the step means, or why there is none. before: what was there ahead of the last step.
    stayed: the window in front is the one the last step was done in."""
    want = plain(act.get("called"))
    if act.get("action") not in USES or not want:
        return "it does not say what is on the control"
    if not stayed and ANSWERS.fullmatch(want):
        return f"{act['called']!r} answers a window that you have not seen yet"
    kind = FIELD if act["action"] in ("type",) else CONTROLS
    hits = [e for e in elements if kind.search(e.role) and plain(e.name) == want and not {"insensitive", "disabled"} & set(e.states)]
    if len(hits) > 1:                    # "Save" in the menu that has just opened, and "Save" in the toolbar
        had = {(e.role, plain(e.name), tuple(e.box)) for e in before}
        hits = [e for e in hits if (e.role, plain(e.name), tuple(e.box)) not in had]
    if not hits:
        return f"no control called {act['called']!r} is there"
    return hits[0] if len(hits) == 1 else f"{len(hits)} controls are called {act['called']!r}"
