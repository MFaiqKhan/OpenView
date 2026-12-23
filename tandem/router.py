"""The direct way first: requests that OpenView's own tools can do exactly, without a model and without clicking.

  files        "move report.pdf to Documents", "copy ~/a.txt to ~/Desktop", "rename notes.txt to old-notes.txt",
               "make a folder Receipts in Documents", "delete old.log"          -> the file actions (move_files ...)
  inspection   "list the files in Downloads", "how many files are in Pictures", "how big is video.mp4"
                                                                                 -> read here and answered, nothing changes
  clipboard    "make the clipboard upper case", "trim the clipboard", "remove the line breaks from the clipboard"
  spreadsheet  "set B3 to 42", "put 42 in cell B3"                               -> set_cells, in the sheet in front
  forms        "type Sam into the Name field", "fill the Email field with a@b.c" -> the field found by its label

Each one becomes an ordinary action, so the safety gate judges it like any other, and file changes get the task's
snapshot (Rewind). Whatever does not fit exactly is left to the model, which still prefers these tools to clicking.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys

from .quick import strip_polite

# a thing that is surely a file or folder: a path, a name with an extension ("report.pdf"), or a quoted name with
# spaces ("my notes.txt" in quotes). Unquoted spaces are not allowed: "old1.txt in my Documents. No wait, old2.txt"
# is a sentence, not a name
_FILE = (r"(?:~?/[^\s\"']+|\"[^\"]{1,80}\.[A-Za-z0-9]{1,6}\"|“[^”]{1,80}\.[A-Za-z0-9]{1,6}”|'[^']{1,80}\.[A-Za-z0-9]{1,6}'"
         r"|[\w][\w()+-]*(?:\.[\w()+-]+)*\.[A-Za-z0-9]{1,6})")
_PLACE = r"(?:~?/[^\s\"']+|(?:the |my )?(?:documents|downloads|desktop|pictures|music|videos|home)(?: folder)?|[\w][\w .-]{0,40}? folder)"
_FILES = rf"{_FILE}(?:(?:,\s*|\s+and\s+){_FILE})*"
MOVE = re.compile(rf"(?P<verb>move|copy) (?:the file |the files )?(?P<files>{_FILES}) (?:in|into|to) (?:the )?(?P<to>{_PLACE})", re.I)
RENAME = re.compile(rf"rename (?:the file )?(?P<path>{_FILE}) (?:to|as) [\"“']?(?P<name>[\w][\w .()+-]{{0,80}}?)[\"”']?", re.I)
FOLDER = re.compile(rf"(?:make|create|add) (?:a |an )?(?:new )?folder (?:called |named )?[\"“']?(?P<name>[\w][\w .-]{{0,60}}?)[\"”']?"
                    rf"(?: (?:in|inside|under) (?:the )?(?P<at>{_PLACE}))?", re.I)
DELETE = re.compile(rf"(?:delete|trash|remove|throw away|bin) (?:the file |the files )?(?P<files>{_FILES})", re.I)
LIST = re.compile(rf"(?:list|show me a list of|what are|what is in|what's in) (?:all )?(?:the )?(?:files (?:in|of) )?(?:the )?(?P<at>{_PLACE})", re.I)
COUNT = re.compile(rf"how many (?:files|things|items) (?:are )?(?:there )?(?:in|inside) (?:the )?(?P<at>{_PLACE})", re.I)
SIZE = re.compile(rf"how (?:big|large) is (?:the file )?(?P<path>{_FILE}|{_PLACE})", re.I)
CLIP = re.compile(r"(?:make|turn|convert|change) (?:the )?(?:text in the )?clipboard(?: text)? (?:to |into )?(?P<op>upper ?case|lower ?case|title case|capitals|small letters)"
                  r"|(?P<trim>trim|strip) (?:the )?clipboard|remove (?:the |all )?(?P<breaks>line breaks|new ?lines) (?:from|in) (?:the )?clipboard", re.I)
CELL = re.compile(r"(?:set|change) (?:cell )?(?P<cell>[A-Z]{1,3}[1-9]\d{0,5}) to (?P<value>.{1,200})|(?:put|write|enter) (?P<value2>.{1,200}?) (?:in|into) (?:cell )?(?P<cell2>[A-Z]{1,3}[1-9]\d{0,5})", re.I)
FIELD = re.compile(r"(?:type|write|enter) [\"“']?(?P<text>.{1,200}?)[\"”']? (?:into|in) the (?P<label>[\w][\w .-]{0,40}?) (?:field|box)"
                   r"|fill (?:in )?the (?P<label2>[\w][\w .-]{0,40}?) (?:field|box) with [\"“']?(?P<text2>.{1,200}?)[\"”']?", re.I)

LOOKS = re.compile(r"(?:bold|italic|underlined?|red|green|blue|yellow|black|white|bigger|smaller|wider|hidden|visible|"
                   r"centered|left|right|a percentage|percent|currency|a date|wrapped|merged)", re.I)
PLACES = {"documents": "~/Documents", "downloads": "~/Downloads", "desktop": "~/Desktop", "pictures": "~/Pictures",
          "music": "~/Music", "videos": "~/Videos", "home": "~"}


def _unquote(s: str) -> str:
    return s.strip().strip("\"“”'‘’").strip()


def place(text: str) -> str:
    t = re.sub(r"^(the|my)\s+", "", _unquote(text), flags=re.I)
    t = re.sub(r"\s+folder$", "", t, flags=re.I)
    return PLACES.get(t.lower(), t)


def _files(text: str) -> list[str]:
    return [_unquote(f) for f in re.split(r",\s*|\s+and\s+", text) if _unquote(f)]


# a second request in the same sentence ("make a folder Receipts in Documents and move the jpgs there"): the whole
# sentence goes to the model, or the rest would be read as part of a name
SECOND = re.compile(r"(?:\band\b|\bthen\b|[,;])\s+(?:then\s+|also\s+|after that\s+)?(?:please\s+)?"
                    r"(?:move|copy|rename|make|create|add|delete|trash|remove|put|open|send|write|type|fill|set|list|show|tell|"
                    r"save|close|sort|email|post|upload|download|zip|unzip|print|empty|run|go|find|search|check|change)\b", re.I)


def parse(goal: str) -> dict | None:
    """The request as one direct action, or None."""
    raw = " ".join((goal or "").split()).strip()
    t = strip_polite(raw).rstrip(".!? ")
    if not t or len(t) > 240 or SECOND.search(re.sub(r"[\"“'][^\"”']*[\"”']", "", t)):
        return None
    if m := MOVE.fullmatch(t):
        return {"action": "move_files" if m["verb"].lower() == "move" else "copy_files", "files": _files(m["files"]), "to": place(m["to"]),
                "said": "Moved." if m["verb"].lower() == "move" else "Copied.", "route": "files"}
    if m := RENAME.fullmatch(t):
        return {"action": "rename_file", "path": _unquote(m["path"]), "name": _unquote(m["name"]), "said": "Renamed.", "route": "files"}
    if m := FOLDER.fullmatch(t):
        at = place(m["at"]) if m["at"] else "~"
        return {"action": "make_folder", "path": f"{at.rstrip('/')}/{_unquote(m['name'])}", "said": "The folder is there.", "route": "files"}
    if m := DELETE.fullmatch(t):
        return {"action": "move_files", "files": _files(m["files"]), "to": "the trash", "said": "In the trash. “Undo that” brings it back.", "route": "files"}
    if m := COUNT.fullmatch(t):
        return {"action": "inspect", "what": "count", "path": place(m["at"]), "route": "inspection"}
    if m := LIST.fullmatch(t):
        return {"action": "inspect", "what": "list", "path": place(m["at"]), "route": "inspection"}
    if m := SIZE.fullmatch(t):
        return {"action": "inspect", "what": "size", "path": place(m["path"]), "route": "inspection"}
    if m := CLIP.fullmatch(t):
        op = "trim" if m["trim"] else "join" if m["breaks"] else {"capitals": "upper", "smallletters": "lower"}.get(
            m["op"].lower().replace(" ", ""), m["op"].lower().replace(" ", "").replace("case", ""))
        return {"action": "clipboard", "op": op, "route": "clipboard"}
    if m := CELL.fullmatch(raw.rstrip(".!? ")):
        cell, value = (m["cell"], m["value"]) if m["cell"] else (m["cell2"], m["value2"])
        if LOOKS.fullmatch(_unquote(value)):
            return None                      # "set A1 to bold" is about its look, not its value: the model
        return {"action": "set_cells", "cell": cell.upper(), "rows": [[_unquote(value)]], "said": f"{cell.upper()} is set.", "route": "spreadsheet", "needs": "sheet"}
    if m := FIELD.fullmatch(raw.rstrip(".!? ")):
        text, label = (m["text"], m["label"]) if m["label"] else (m["text2"], m["label2"])
        return {"action": "type", "labels": [_unquote(label)], "kind": "field", "text": _unquote(text), "said": "Typed.", "route": "forms"}
    return None


# ---------- read-only answers ----------
def inspect(q: dict, home: str, expand, short) -> str:
    """Answer a look into a folder or at a file, read here. Only inside the home folder."""
    import os
    path = expand(q["path"], home)
    from . import osp
    real, root = os.path.realpath(path), os.path.realpath(home)
    if not osp.same(real, root) and not osp.inside(real, root):        # Windows: backslashes, any capitals
        return f"I only look inside your home folder, and {short(path, home)} is not in it."
    if not os.path.exists(path):
        return f"There is no {short(path, home)}."
    if q["what"] == "size":
        n = _size(path)
        return f"{short(path, home)} is {_human(n)}."
    if not os.path.isdir(path):
        return f"{short(path, home)} is a file, not a folder."
    names = sorted(n for n in os.listdir(path) if not n.startswith("."))
    if q["what"] == "count":
        files = sum(os.path.isfile(os.path.join(path, n)) for n in names)
        return f"{short(path, home)} holds {files} file{'s' if files != 1 else ''} and {len(names) - files} folder{'s' if len(names) - files != 1 else ''}."
    if not names:
        return f"{short(path, home)} is empty."
    shown = [n + ("/" if os.path.isdir(os.path.join(path, n)) else "") for n in names[:40]]
    return f"{short(path, home)}: " + ", ".join(shown) + (f", and {len(names) - 40} more" if len(names) > 40 else "") + "."


def _size(path: str) -> int:
    import os
    if os.path.isfile(path):
        return os.path.getsize(path)
    total = 0
    for d, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(d, f))
            except OSError:
                pass
    return total


def _human(n: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


# ---------- the clipboard ----------
def clipboard_tools() -> tuple[list[str], list[str]] | None:
    """Commands that read and write the clipboard here, or None."""
    if sys.platform == "win32":
        return None
    if sys.platform == "darwin":
        return ["pbpaste"], ["pbcopy"]
    if shutil.which("wl-paste") and shutil.which("wl-copy"):
        return ["wl-paste", "--no-newline"], ["wl-copy"]
    if shutil.which("xclip"):
        return ["xclip", "-selection", "clipboard", "-o"], ["xclip", "-selection", "clipboard"]
    return None


def clipboard_text(run=subprocess.run) -> str | None:
    """The text in the clipboard; None where it cannot be read, or holds something else."""
    tools = clipboard_tools()
    if tools is None:
        return None
    read = tools[0] + (["--type", "text"] if tools[0][0] == "wl-paste" else [])
    try:
        got = run(read, capture_output=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    return got.stdout.decode("utf-8", "replace")[:200_000] if got.returncode == 0 else None


def transform(text: str, op: str) -> str:
    if op == "upper":
        return text.upper()
    if op == "lower":
        return text.lower()
    if op == "title":
        return text.title()
    if op == "trim":
        return "\n".join(line.strip() for line in text.strip().splitlines())
    if op == "join":
        return " ".join(text.split())
    return text


def clipboard(op: str, tools=None, run=subprocess.run) -> str:
    tools = tools or clipboard_tools()
    if tools is None:
        return "NOT done: I cannot reach the clipboard here (needs wl-clipboard or xclip)."
    read, write = tools
    try:
        was = run(read, capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError) as e:
        return f"NOT done: the clipboard did not answer ({e})."
    if not was:
        return "NOT done: the clipboard is empty, or holds no text."
    now = transform(was, op)
    try:
        run(write, input=now, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError) as e:
        return f"NOT done: the clipboard did not take it ({e})."
    return f"The clipboard now holds the {'same' if now == was else 'changed'} text ({len(now)} characters)."
