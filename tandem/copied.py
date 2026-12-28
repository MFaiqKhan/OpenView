"""Did a sentence that was to be copied arrive as it stands in its source? A model that copies by writing can slip in a word
("a small macropod" for "a macropod"), and it does not see that itself when it looks at its own text again. A program does."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

ASKED = re.compile(r"\b(cop(y|ies|ied|ying)|quot(e|es|ed|ing)|cit(e|ing)|word[ -](for|by)[ -]word|verbatim|sentence|paragraph|passage)\b", re.I)
REWORDED = re.compile(r"\b(translat\w*|shorte[nr]\w*|summar\w*|correct(ed|ing|ions?)?|fix\w*|improv\w*|re-?writ\w*|re-?word\w*|rephras\w*|proofread\w*|typos?|own words|"
                      r"replac\w*|chang\w*|edit(ed|ing)?|simpl\w*|instead of|mistakes?|spelling)\b", re.I)
FEWEST = 6          # words: shorter lines are alike by chance


def _bare(text: str) -> str:
    """Without [1] and without what stands in round brackets: both are often left out on purpose."""
    text, old = re.sub(r"\[[^\[\]\n]{0,12}\]", "", text), None
    while old != text:
        old, text = text, re.sub(r"\([^()]*\)", " ", text)
    return text


def _words(text: str) -> list[str]:
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return re.findall(r"\w+", plain.casefold())


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?…])\s+|\n+", _bare(text)) if s.strip()]


def slips(text: str, sources: list[str]) -> list[tuple[str, str]]:
    """[(what was written, what stands in the source)] for sentences that are nearly, but not quite, one of the source."""
    there = [(s, _words(s)) for src in sources for s in _sentences(src or "")]
    there = [(s, w) for s, w in there if len(w) >= FEWEST - 1]
    streams = [" " + " ".join(_words(_bare(src or ""))) + " " for src in sources]
    out = []
    for said in _sentences(text):
        w = _words(said)
        if len(w) < FEWEST or any(f" {' '.join(w)} " in s for s in streams):
            continue
        best, near = None, 0.0
        for s, v in there:
            if abs(len(v) - len(w)) > max(2, len(w) // 5) or len(set(v) & set(w)) < 0.7 * len(set(w)):
                continue
            r = SequenceMatcher(None, w, v, autojunk=False).ratio()
            if r > near:
                best, near = s, r
        if best is not None and near >= 0.8:
            out.append((said, best))
    return out


def note(asked: str, text: str, sources: list[str]) -> str:
    """What to tell the model behind its step. Empty if nothing was to be copied, or all of it is as it stands there."""
    if not text or not ASKED.search(asked or "") or REWORDED.search(asked or ""):
        return ""
    found = slips(text[:20_000], sources)
    if not found:
        return ""
    return "\nNOT THE SAME WORDS as in the source: " + "; ".join(f"you wrote {a[:300]!r}, but there it says {b[:300]!r}" for a, b in found[:3]) + \
        ". If this is to be a copy, put it right"
