"""Long memory in an Obsidian vault.

The vault is a plain folder of Markdown files, so Obsidian shows, searches and links it, and so does any
text editor. OpenView never needs Obsidian to run: it writes the files itself.

  <vault>/OpenView/Tasks/2026-12-20 2031 search x for skydive posts.md   one note per task
  <vault>/OpenView/OpenView index.md                                    every task, newest last, as [[links]]

During a task the model saves what it finds with `remember` (a title, the text, and the link of the
element it came from) and reads it back with `recall`. A long read then never depends on what still fits
in the model's prompt: the notes are on disk the moment they are seen. At the start of a task the notes of
earlier tasks that match its words are shown to the model, as data, never as orders.

Where the vault is: settings key "memory_vault", or TANDEM_MEMORY_VAULT; "" or "off" = no long memory.
"""
from __future__ import annotations

import math
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

SUB = "OpenView"
STOP = set("""a an and are as at be by for from has have i in into is it its me my of on or our so than that the their them
then there these this to was we were what when where which who will with you your about all any can do does get just more
not now out over some very also only one two find open read write file note notes post posts""".split())
MAX_FILES, MAX_BYTES = 3000, 2_000_000


def vault_path() -> Path | None:
    """The vault this computer uses, or None."""
    v = os.environ.get("TANDEM_MEMORY_VAULT")
    if v is None:
        try:
            from .app import load
            v = load().get("memory_vault", "")
        except Exception:  # noqa: BLE001
            v = ""
    v = (v or "").strip()
    if not v or v.lower() == "off":
        return None
    return Path(os.path.expanduser(v))


def open_vault() -> "Vault | None":
    p = vault_path()
    return Vault(p) if p else None


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[\w'-]{3,}", (text or "").lower()) if w not in STOP]


def slug(text: str, n: int = 60) -> str:
    s = re.sub(r"[\\/:*?\"<>|#^\[\]\n\r\t]+", " ", text or "").strip()
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"^(openview|tandem)[,:]?\s+", "", s, flags=re.I)
    return (s[:n].rsplit(" ", 1)[0] if len(s) > n else s) or "task"


def _one_line(text: str, n: int) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    return t if len(t) <= n else t[: n - 1] + "…"


@dataclass
class Item:
    n: int
    title: str
    text: str
    link: str = ""
    where: str = ""


@dataclass
class TaskNote:
    path: Path
    goal: str
    items: list[Item] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.path.stem


class Vault:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.dir = self.root / SUB
        self.tasks = self.dir / "Tasks"

    # writing ---------------------------------------------------------------------------------------
    def start_task(self, goal: str, session: str = "") -> TaskNote:
        self.tasks.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H%M")
        base = f"{stamp} {slug(goal)}"
        path, k = self.tasks / f"{base}.md", 2
        while path.exists():
            path, k = self.tasks / f"{base} {k}.md", k + 1
        q = goal.replace('"', "'").replace("\n", " ")
        path.write_text(f"---\ntype: openview-task\nstarted: {time.strftime('%Y-%m-%dT%H:%M:%S')}\nsession: {session}\n"
                        f"status: running\ngoal: \"{q}\"\ntags: [openview]\n---\n\n# {_one_line(goal, 200)}\n\n"
                        f"Back to [[OpenView index]]\n\n## Found\n\n", encoding="utf-8")
        index = self.dir / "OpenView index.md"
        if not index.exists():
            index.write_text("# OpenView index\n\nEvery task OpenView did, with what it found. Newest last.\n\n", encoding="utf-8")
        with index.open("a", encoding="utf-8") as f:
            f.write(f"- [[{path.stem}]]\n")
        return TaskNote(path, goal)

    def add(self, note: TaskNote, title: str, text: str, link: str = "", where: str = "") -> tuple[Item, bool]:
        """Save one thing found. Returns (item, new); the same title and link twice is kept once."""
        title = _one_line(title, 120) or _one_line(text, 60) or "note"
        for it in note.items:
            words = (text or "").strip()
            # two posts by one author can have the same title: another link, or without links another text, is another thing
            same = it.link == link if link and it.link else \
                it.title.lower() == title.lower() and (not words or not it.text.strip() or it.text.strip()[:200] == words[:200]) or \
                bool(words) and it.text.strip()[:200] == words[:200]
            if same:
                if link and not it.link:          # the second time its link was found: keep it with the note
                    it.link = link
                    self._rewrite_link(note, it)
                return it, False
        it = Item(len(note.items) + 1, title, (text or "").strip()[:4000], link.strip(), where.strip())
        note.items.append(it)
        body = f"### {it.n}. {title}\n\n{it.text}\n\n"
        if it.link:
            body += f"Link: {it.link}\n"
        if it.where:
            body += f"Seen in: {_one_line(it.where, 120)}\n"
        body += f"Saved: {time.strftime('%H:%M:%S')}\n\n"
        with note.path.open("a", encoding="utf-8") as f:
            f.write(body)
        return it, True

    def _rewrite_link(self, note: TaskNote, it: Item):
        try:
            t = note.path.read_text(encoding="utf-8")
        except OSError:
            return
        head = f"### {it.n}. {it.title}\n"
        i = t.find(head)
        j = t.find("\nSaved: ", i) if i >= 0 else -1
        if j > 0:
            note.path.write_text(t[:j] + f"\nLink: {it.link}" + t[j:], encoding="utf-8")

    def finish(self, note: TaskNote, status: str, summary: str = ""):
        try:
            t = note.path.read_text(encoding="utf-8")
        except OSError:
            return
        t = t.replace("\nstatus: running\n", f"\nstatus: {status}\nended: {time.strftime('%Y-%m-%dT%H:%M:%S')}\nfound: {len(note.items)}\n", 1)
        if not note.items:
            t = t.replace("## Found\n\n", "## Found\n\nNothing was saved.\n\n", 1)
        t += f"## Result\n\n{summary.strip() or status}\n"
        note.path.write_text(t, encoding="utf-8")

    # reading ---------------------------------------------------------------------------------------
    def _blocks(self, skip: Path | None = None):
        """(note name, block text) for every heading block of every note in the vault, newest notes first."""
        files = []
        for dp, dns, fns in os.walk(self.root):
            dns[:] = [d for d in dns if not d.startswith(".")]
            files += [Path(dp) / f for f in fns if f.endswith(".md")]
            if len(files) > MAX_FILES:
                break
        files.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
        for p in files[:MAX_FILES]:
            if skip and p == skip:
                continue
            try:
                if p.stat().st_size > MAX_BYTES:
                    continue
                t = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            t = re.sub(r"\A---\n.*?\n---\n", "", t, flags=re.S)
            for b in re.split(r"\n(?=#{1,4} )", t):
                if b.strip():
                    yield p.stem, b.strip()

    def search(self, query: str, limit: int = 6, skip: Path | None = None, chars: int = 3000) -> list[tuple[str, str]]:
        """The note blocks that share the most rare words with the query."""
        q = set(words(query))
        if not q:
            return []
        blocks = list(self._blocks(skip))
        df = {w: 0 for w in q}
        bw = []
        for _, b in blocks:
            s = set(words(b))
            bw.append(s)
            for w in q & s:
                df[w] += 1
        n = max(1, len(blocks))
        scored = []
        for i, ((name, b), s) in enumerate(zip(blocks, bw)):
            hit = q & s
            if not hit:
                continue
            sc = sum(math.log(1 + n / (1 + df[w])) for w in hit) * (1 + 0.15 * len(hit))
            sc *= 1.0 - min(0.3, i / max(1, n) * 0.3)      # newer notes a little first
            scored.append((sc, name, b))
        scored.sort(key=lambda x: -x[0])
        out, used = [], 0
        for _, name, b in scored[:limit]:
            b = b[: max(200, min(1200, chars - used))]
            out.append((name, b))
            used += len(b)
            if used >= chars:
                break
        return out


def found_lines(note: TaskNote, limit: int = 80) -> list[str]:
    """One short line per thing saved in this task, for the model's prompt."""
    its = note.items
    lines = [f"{it.n}. {_one_line(it.title, 70)}{' (link saved)' if it.link else ' (no link)'}" for it in its[-limit:]]
    if len(its) > limit:
        lines.insert(0, f"(the first {len(its) - limit} are not listed here: recall them)")
    return lines


def full_items(note: TaskNote, chars: int = 6000) -> str:
    out, used = [], 0
    for it in note.items:
        s = f"{it.n}. {it.title}\n{it.text}" + (f"\nLink: {it.link}" if it.link else "")
        if used + len(s) > chars:
            out.append(f"... and {len(note.items) - len(out)} more in the note {note.name!r}")
            break
        out.append(s)
        used += len(s)
    return "\n\n".join(out)
