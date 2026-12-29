"""What a task obviously begins with, known from the user's words alone and done before the model is asked.

In 236 logged runs the model's first answer was mostly no decision at all: it opened the file the user had named (52 times), or the web
address in the request (about 45 of 52). Such an answer costs a second or two. So the text of the files that a task works on stands in
FILES READ before the first question, and the one web page that the user named is opened before it.

Only plain cases count. Where the words leave a doubt, nothing is done here and the model decides as before. Everything still goes
through the gate (safety.py), like a step of the model. This module only reads words; agent.py does the work."""
from __future__ import annotations

import os
import re

FILES = 6                # more than that is a job for read_files
SHORT = 12_000           # characters of all of them together: a long text is for the model to ask for, it may need only a part
LIGHT = 60_000           # bytes of a text file
HEAVY = 3_000_000        # ... and of a document or PDF, which is mostly not text

DOCUMENTS = (".docx", ".odt", ".xlsx", ".ods", ".pptx", ".odp", ".pdf", ".eml")
# words that stand in file names as well as in any request
COMMON = {"note", "notes", "list", "lists", "file", "files", "text", "data", "info", "test", "todo", "plan", "plans", "page", "pages", "name", "names", "draft",
          "report", "letter", "letters", "table", "readme", "index", "summary", "copy", "final", "document", "folder", "email", "mail", "photo", "photos", "image",
          "picture", "pictures", "video", "music", "song", "today", "week", "month", "year", "date", "time", "work", "home", "house", "order", "orders", "price", "prices",
          "number", "numbers", "address", "contact", "message", "backup", "output", "input", "result", "results", "version", "form", "link", "links", "script", "main",
          "open", "save", "read", "write", "make", "move", "send", "delete", "rename", "print", "show", "tell", "find", "change", "this", "that", "with", "from", "into"}

_FILE = "\u241f"         # stands for a file name once it is known: what is in the name is not what the user wants
_FEW = r"(?:\W+(?:the|my|this|that|these|those|our|both|all|two|three|old|new|text|files?|documents?|called|named|and|whole|entire)\b)*\W*"

# something is done with what stands in a file, not only with the file
INSIDE = re.compile(
    r"\b(?:add|append|insert|change|replace|edit|fix|correct|update|swap|sort|reorder|tick|untick|cross|mark|strike|translate|summar\w+|read|tell|"
    r"compare|differ\w*|sum|total|count|calculate|work out|average|look ?up|check|fill|enter|use|using|based on|according to|as (?:in|listed)|merge|combine|"
    r"extract|convert|rewrite|shorten|spell\w*|typos?|mistakes?|proofread|rows?|lines?|columns?|entry|entries|words?|items?|order|buy|book|register|sign (?:me )?up|"
    r"what|which|when|who|whose|where|why|how)\b", re.I)
TAKEN = re.compile(r"\b(?:in|inside|from|on|per|using|with|of what is in|out of)" + _FEW + _FILE, re.I)          # "everything on FILE", "the address is in FILE"
# where a file lies is not what is in it
PLACE = re.compile(r"\b(?:which|what) (?:sub-?)?(?:folder|directory|place)\b|\bwhere (?:it|that|this|the file) (?:is|was|went|lies)\b", re.I)
# "remove FILE" is about the file, "remove the milk from FILE" about what is in it
OUT = re.compile(r"\b(?:remove|delete|take out|get rid of|cut)\b(?!" + _FEW + _FILE + r")", re.I)
# "copy the text from FILE" needs it, "a copy of FILE" does not
WHOLE = re.compile(r"\b(?:move|copy|rename|duplicate|delete|remove|trash|bin|open|attach|send|upload|print|zip|compress|back ?up|put|(?:a )?copy of|copies of)\b" + _FEW + _FILE, re.I)


def _whole(name: str) -> re.Pattern:
    """This name, standing by itself: "list.txt" is not in "blacklist.txt" and "plan" not in "plan.txt.bak"."""
    return re.compile(r"(?<![\w-])" + r"[\s_-]+".join(map(re.escape, re.split(r"[\s_-]+", name))) + r"(?![\w-]|\.\w)", re.I)


def named(goal: str, files: list[str]) -> tuple[list[str], str]:
    """Which of these files the user named, with their full name ("budget.csv") or as people say it ("my shopping list"), and the
    request with a mark in the place of each name. The longest names first: "packing list.txt" is not also "list.txt"."""
    files = [f for f in files if not f.endswith("/")]
    out, rest = [], goal
    forms = sorted({(n, k) for f in files for n, k in ((os.path.basename(f), 0), (os.path.splitext(os.path.basename(f))[0], 1)) if n},
                   key=lambda x: (x[1], -len(x[0])))
    for name, spoken in forms:
        if spoken and (len(name) < 4 or name.lower() in COMMON or name.isdigit()):
            continue
        pat = _whole(name)
        if not pat.search(rest):
            continue
        rest = pat.sub(_FILE, rest)
        same = [f for f in files if (os.path.splitext(os.path.basename(f))[0] if spoken else os.path.basename(f)).lower() == name.lower() and f not in out]
        out += _where(goal, same)
    return out, rest


def _where(goal: str, same: list[str]) -> list[str]:
    """Of several files with one name those in the folder the user speaks of."""
    if len(same) < 2:
        return same
    near = [f for f in same if any(len(d) > 2 and _whole(d).search(goal) for d in os.path.dirname(f).strip("~/").split("/")[-2:])]
    return near or same


def files_to_read(goal: str, files: list[str], size=os.path.getsize, full=lambda f: f) -> list[str]:
    """The files whose text this task needs, or none. files: what the user's words may mean (agent.files_in_goal)."""
    found, rest = named(goal, files)
    found = [f for f in found if _readable(f, size, full)]
    if not found or len(found) > FILES:
        return []
    work = PLACE.sub(" ", WHOLE.sub(" ", rest))
    if not (INSIDE.search(work) or OUT.search(rest) or TAKEN.search(work)):
        return []                  # only moved, copied, renamed, opened, sent: nobody has to read it for that
    return found


def _readable(f: str, size, full) -> bool:
    from .reading import OTHER, PICTURES
    ext = os.path.splitext(f)[1].lower()
    if ext in PICTURES or ext in OTHER or ext in (".zip", ".tar", ".gz", ".iso", ".exe", ".appimage"):
        return False
    try:
        return 0 < size(full(f)) <= (HEAVY if ext in DOCUMENTS else LIGHT)
    except OSError:
        return False


# ---------------- the program the user named ----------------
_BEGINS = re.compile(r"^\W*(?:(?:please|ok(?:ay)?|now|hey|can you|could you|would you)\W+)*(?:open|start|launch)(?: up)? (?:(?:the|my|a|an) )?([\w][\w .+-]{1,38}?)"
                     r"(?: (app|application|program))?(?:\s*[,.;:]|,? (?:and|then)\b)", re.I)


def program_to_open(goal: str) -> str:
    """The program this task begins in: "open the text editor and write ...". "" for a browser, which has rules of its own, and when the
    words are not the exact name of one."""
    m = _BEGINS.match(goal)
    if m is None:
        return ""
    from . import quick
    q = quick.program(m[1], bool(m[2]))
    return q["app"] if q is not None and not re.search(r"\b(?:browser|firefox|chrome|chromium|edge)\b", q["app"], re.I) else ""


# ---------------- a new document for a word processor ----------------
# "letter to Rossi.docx": what a new Word document is saved as. Ten of ten saved runs began in the text editor, typed the letter there, and most
# of them found out after saving that it was no Word document and typed all of it again in Writer (28 December 2026).
_WORD_FILE = re.compile(r"[\"\u201c\u201e'\u2018]([^\"\u201c\u201d'\u2018\u2019\n]{1,90}\.(?:docx?|odt|dotx?|ott))\b|([^\s\"\u201c\u201d'\u2018\u2019()]+\.(?:docx?|odt|dotx?|ott))\b", re.I)
_AS_WORD = re.compile(r"\b(?:[Aa]n?|[Nn]ew) (?:new |short )?(?:(?:MS|Microsoft) )?[Ww]ord (?:document|file|doc)\b|\b(?:in|with|using) (?:(?:MS|Microsoft|LibreOffice) )?(?:Word|Writer)\b")
_MAKE = re.compile(r"\b(?:write|draft|compose|type|prepare|create|make|put together|need|want|give me|would like|summar\w+|collect)\b", re.I)
# made out of a file that is there, by a script, or what is open already
_ELSE = re.compile(r"\b(?:rename|convert|export|download|turn|transform|pandoc|terminal|command|script|python|macro)\b|"
                   r"\b(?:this|the open|the current) (?:\w+ )?(?:documents?|files?|text|page|letter|essay|draft|report)\b|\b(?:save|print|send|copy) (?:this|that)\b", re.I)

LOOK_UP = re.compile(r"\b(?:wikipedia|web|websites?|internet|online|google|look(?:ing)? up|search\w*|research\w*|browser|https?|www)\b", re.I)


def wants_word(goal: str, there=()) -> bool:
    """Does the user want one new document for a word processor? there: the files that exist. A document that exists is opened, not made."""
    names = {os.path.basename((m[1] or m[2]).strip()).lower() for m in _WORD_FILE.finditer(goal)}
    if len(names) > 1 or not (names or _AS_WORD.search(goal)):
        return False
    rest = _WORD_FILE.sub(" ", goal)
    if not _MAKE.search(rest) or _ELSE.search(rest):
        return False
    have = {os.path.basename(f).lower() for f in there}
    if any(n == h or h.endswith(" " + n) for n in names for h in have):          # "my report.docx" is "yearly report.docx"
        return False
    low = goal.lower()                                            # "a Word document from budget 2026": one that is named without its ending
    return not any(len(stem) > 4 and stem not in COMMON and _whole(stem).search(low)
                   for stem, ext in map(os.path.splitext, have) if ext in (".docx", ".doc", ".odt", ".dotx", ".ott"))


# ---------------- the web page the user named ----------------
_TLD = r"(?:com|org|net|io|ai|dev|tv|pk|uk|de|fr|nl|eu|ca|au|jp|edu|gov|info)"        # not "it", "me", "in": "Open the file.It should ..."
ADDRESS = re.compile(r"(?<![\w@./-])(?:(?i:https?)://[^\s<>\"'\u201c\u201d\u2019)\]]+|(?:[A-Za-z0-9-]+\.)+" + _TLD + r"\b(?![\w@-]|\.\w)(?::\d+)?(?:/[^\s<>\"'\u201c\u201d\u2019)\]]*)?)")
# right before the address: the user wants to be there, or something from there
THERE = re.compile(r"(?:\b(?:open|visit|browse|load|on|at|from|see|check|read|via|using|under)|\b(?:go|going|navigate|head|over|get|log ?in|sign in) to|\blook(?:ing)? at)"
                   r"\W+(?:up\W+)?(?:(?:the|my|this|our|a|that)\W+)?(?:[\w-]+\W+){0,3}?(?:web ?sites?|web ?pages?|page|site|form|shop|store|address|url)?\W*$", re.I)
# the address itself is what the user wants written, kept or sent
THING = re.compile(r"\b(?:add|write|paste|put|type|save|send|share|post|copy|bookmark|append|insert|note|mention|include|set|change|replace|links?|url|homepage|home page|"
                   r"bookmarks?|redirect\w*|e-?mail)\b[^.!?;\n]{0,60}$", re.I)
# work for the terminal, or a window of another kind
NOT_HERE = re.compile(r"\b(?:curl|wget|ping|git|clone|ssh|terminal|command|api|endpoint|download(?:ing|ed)?|incognito|private window|scrape|crawl)\b", re.I)


def page_to_open(goal: str) -> str:
    """The web address this task begins at, or "". Only one that stands there as the place to go to."""
    found = list(ADDRESS.finditer(goal))
    where = {plain(m[0]) for m in found}
    if len(where) != 1 or NOT_HERE.search(ADDRESS.sub(" ", goal)):
        return ""                  # two pages: read_pages reads both at once, the model knows that
    m = found[0]                   # a model writes https:// itself; so does this
    before = re.split(r"(?<=[.!?;])\s+|\n", goal[:m.start()])[-1]
    if not THERE.search(before) or THING.search(before) and not re.search(r"\b(?:on|at|from|open|visit|to)\W+(?:(?:the|my|this)\W+)?(?:[\w-]+\W+){0,2}?(?:site|page|form|shop|store)?\W*$", before, re.I):
        return ""
    address = m[0].rstrip(".,;:!?")
    return address if "://" in address else "https://" + address


def plain(address: str) -> str:
    """The address as two spellings of one page have it in common."""
    a = re.sub(r"^\s*(?:https?://)?(?:www\.)?", "", address or "", flags=re.I).split("#")[0].rstrip("/.,;:!? ")
    host, slash, path = a.partition("/")
    return host.lower() + slash + path


def is_open(address: str, elements) -> bool:
    """Does an address bar on the screen show this page already?"""
    want = plain(address)
    return any(e.role in ("entry", "text", "combo box") and not getattr(e, "page", False) and "address" in (e.name or "").lower() and plain(e.value or "") == want for e in elements)
