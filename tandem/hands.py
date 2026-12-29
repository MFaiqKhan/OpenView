"""Whole actions: named jobs that OpenView carries out on the screen step by step and then checks.

A small model loses track of the cursor, the open folder and item numbers that change. So it names
what it wants (these files, that folder, this text) and plain code does the clicking and typing."""
from __future__ import annotations

import fnmatch
import re
import time

from . import a11y
from . import files as fileops
from . import osp, proof, reading
from .elements import open_list
from .osp import os
from .rewind import straight
from .safety import OFFICE_APPS, orders_in
from .textedit import closest_line, find_all, keeps_original, line_changes, line_span, pick_option, real_breaks, to_append, whole_words

TRASH = "the trash"
EDITOR_CLASSES = ("mousepad", "kate", "kwrite", "notepad", "textedit")
FILES_CLASSES = ("dolphin", "nautilus", "thunar", "explorer.exe", *(("finder",) if osp.MAC else ()))
ENCODINGS = ("utf-8", "cp1252", "utf-16") if osp.WINDOWS else ("utf-8",)   # what Notepad may save a file in
# about places in a text. "All" and "every" alone are not: "fix the date in every open file, then add Bob" names no place
CODE = (".py", ".sh", ".js", ".ts", ".c", ".cpp", ".h", ".java", ".go", ".rs", ".rb", ".pl", ".php", ".html", ".css", ".sql", ".ps1", ".bat")
# "save the output of the script to a file", "run main.py and write the result into res.txt"
OUTPUT_OF = re.compile(r"(?=.*\b(outputs?|results?|prints?|printed)\b)(?=.*(\b(run|runs|running|execute|output of|output from)\b))"
                       r"(?=.*(\b(program|script|code|command)\b|\w\.(py|sh|js|c|cpp|java|go|rb|pl|php|ps1|bat)\b))(?=.*\b(save|store|write|put|redirect|log|into|file)\b)", re.I | re.S)
EVERYWHERE = re.compile(r"\b(everywhere|throughout|(every|each|all|both)( the| of the)? (places?|occurrences?|instances?|mentions?|times?|spots?))\b", re.I)


class Hands:
    """Mixed into Agent: uses its backend (b), launcher, home, ledger and pause handling."""

    # ---------------- paths ----------------
    def _abs_path(self, p: str) -> str:
        return os.path.normpath(osp.expand(str(p or "").strip().strip("'\"").rstrip("/") or "~", self.home))

    def _short(self, p: str) -> str:
        return osp.short(p, self.home)

    def _named(self, name: str) -> list[str]:
        """Every file or folder with this name in the allowed folders."""
        hits = set()
        for root in self.allowed_roots:
            for d, dirs, files in os.walk(root):
                dirs[:] = [x for x in dirs if not x.startswith(".")]
                if d[len(root):].count(os.sep) >= 4:
                    dirs[:] = []
                hits |= {os.path.join(d, n) for n in dirs + files if n.lower() == name.lower()}
        return sorted(hits)

    def _find_files(self, wanted: list) -> tuple[list[str], list[str]]:
        """Full paths of the files the model named: a path, a pattern like ~/Downloads/*.jpg, or a bare
        name that fits exactly one file. Second list: what could not be found."""
        out, missing = [], []
        for w in wanted or []:
            w = str(w).strip().strip("'\"").rstrip("/")
            p = self._abs_path(w)
            if os.path.lexists(p) and w:
                hits = [p]
            elif any(c in w for c in "*?["):
                d, pat = os.path.split(p)
                names = sorted(os.listdir(d)) if os.path.isdir(d) else []
                hits = [os.path.join(d, n) for n in names if not n.startswith(".") and fnmatch.fnmatch(n.lower(), pat.lower())]
            else:
                hits = self._named(os.path.basename(w))
                if len(hits) > 1:
                    missing.append(f"{w} (there are {len(hits)}: {', '.join(map(self._short, hits[:4]))}; give the full path)")
                    continue
            if hits:
                out += [h for h in hits if h not in out]
            else:
                missing.append(w)
        hidden = [f for f in out if self._hidden_name(f)]
        return [f for f in out if f not in hidden], missing + ["a file that the user keeps hidden"] * bool(hidden)

    # ---------------- reading without a window ----------------
    def _files_to_read(self, wanted: list) -> tuple[list[str], list[str]]:
        """Like _find_files. A folder stands for every file in it, and ** reaches into the folders below."""
        out, missing = [], []
        for w in wanted or []:
            w = str(w).strip().strip("'\"")
            p = self._abs_path(w)
            if os.path.isdir(p):
                hits = [os.path.join(p, n) for n in sorted(os.listdir(p)) if not n.startswith(".")]
                gone = [] if any(map(os.path.isfile, hits)) else [f"{w} (a folder without files in it)"]
            elif "**" in w:
                top, pat, seen, hits = p.split("**", 1)[0].rstrip("/") or "/", os.path.basename(p), 0, []
                for d, dirs, names in os.walk(top) if not self.gate._outside_path(top, True) else ():
                    dirs[:] = sorted(x for x in dirs if not x.startswith(".") and x != "node_modules")
                    hits += [os.path.join(d, n) for n in sorted(names) if not n.startswith(".") and fnmatch.fnmatch(n.lower(), pat.lower())]
                    if (seen := seen + len(names)) > 20000:
                        break
                gone = [] if hits else [w]
            else:
                hits, gone = self._find_files([w])
                hits = hits if len(hits) == 1 else [h for h in hits if os.path.isfile(h)]       # a pattern also fits folders
            out += [h for h in hits if h not in out and os.path.isfile(h)]
            missing += gone
        hidden = [f for f in out if self._hidden_name(f)]
        return [f for f in out if f not in hidden], missing + ["a file that the user keeps hidden"] * bool(hidden)

    def _read_files(self, act: dict) -> str:
        """Many files in one step: their text stands in FILES READ from the next look on."""
        files, missing = self._files_to_read(act.get("files") or [])
        missing += [m for m in act.get("missing") or [] if m not in missing]
        if not files:
            return "error: no such file: " + (", ".join(missing)[:400] or "none was named") + ". ALL FILES lists what is there"
        self._shelf.words = (lambda im: reading.as_lines(self.eyes.reader.once(im))) if self.eyes.can_read() else None
        got, why = self._shelf.read(files, int(act.get("from") or 0), self.stop_event)
        self._mark_orders(got)
        said = f"read {len(got)} file{'s' * (len(got) != 1)}, {sum(len(p.text) for p in got):,} characters: see FILES READ" if got else "error: none of these files could be read"
        if why:
            said += ". Not read: " + "; ".join(why)[:600]
        if missing:
            said += ". No such file: " + ", ".join(missing)[:300]
        open_now = [os.path.basename(p.path) for p in got if any((w["title"] or "").startswith("*") and os.path.basename(p.path) in w["title"] for w in self.b.windows())]
        return said + (f". {', '.join(open_now)[:200]} has unsaved changes in a window; this is what is on the disk" if open_now else "")

    def _mark_orders(self, papers: list):
        """What stands in a file is data: lines that give orders are marked, and the gate knows where the words came from."""
        for p in papers:
            shown = p.text[p.start:p.start + 60_000]
            before = p.text.count("\n", 0, p.start)
            bad, fl = orders_in(shown)
            p.orders = {before + i for i in bad}
            name = os.path.basename(p.path)
            self.gate.flags.texts = (self.gate.flags.texts + fl.texts)[-50:]
            self.gate.flags.tokens |= fl.tokens
            self.gate.flags.places |= {name} if fl.texts else set()
            self.gate.note_file(name, shown)

    # ---------------- windows ----------------
    def _front_kind(self) -> str:
        a = self.b.active_window() if hasattr(self.b, "active_window") else None
        c = str((a or {}).get("app") or (a or {}).get("cls") or "").lower()
        if not c and a is not None:
            c = next((str(w["app"] or "").lower() for w in self.b.windows() if w["active"]), "")
        return "files" if any(x in c for x in FILES_CLASSES) else "editor" if any(x in c for x in EDITOR_CLASSES) else \
            "browser" if any(x in c for x in ("firefox", "chrom", "msedge", "microsoft edge", "safari")) else c

    def _carry_on(self, t0: float, heard: int) -> bool:
        """False as soon as the user stops it, speaks or takes the mouse."""
        return self._wait_if_paused() and len(self.extra_user_text) == heard and not self.b.user_moved_since(t0)

    def _open_folder(self, folder: str) -> bool:
        """Bring a file manager window to the front that shows this folder."""
        base = os.path.basename(folder)

        def there():
            return self._front_kind() == "files" and base.lower() in self._front_title().lower()
        for _ in range(2):  # a forgotten dialog of the file manager would swallow the keys
            if self._front_kind() == "files" and not osp.MAC and not re.search(r"dolphin|files|thunar", self._front_title(), re.I):
                self.b.key("Escape")
                time.sleep(0.3)
        if self._front_kind() != "files":
            have = self._open_window_of("file manager")
            if not (have and hasattr(self.b, "focus_window") and self.b.focus_window(have)):
                if self.launcher is None:
                    return False
                self.launcher("file manager", folder)
                t = time.time()
                while time.time() - t < 10 and not there():
                    time.sleep(0.1)
                time.sleep(0.6)
                return there()
            time.sleep(0.2)
        self.b.key("ctrl+l")
        time.sleep(0.2)
        self.b.key("ctrl+a")
        self.b.type_text(folder)
        self.b.key("Return")
        t = time.time()
        while time.time() - t < 3 and not there():
            time.sleep(0.05)
        time.sleep(0.35)
        return there()

    def _items(self) -> dict:
        """The files and folders shown in the file manager, by name (not the places in its sidebar)."""
        els = [e for e in self.b.snapshot() if e.role in ("list item", "table cell", "tree item") and e.name]
        left = min((e.box[0] for e in els), default=0)
        return {e.name: e for e in els if not (e.box[0] <= left + 2 and e.box[3] <= 64)} or {e.name: e for e in els}

    def _select_items(self, names: list[str], t0: float, heard: int) -> list[str]:
        """Select exactly these items; scrolls if needed. Returns the names it could not find."""
        todo, n, tries = list(names), 0, 0
        while todo and tries < 32:
            shown = self._items()
            for _ in range(8):  # a click on a view that still glides would miss
                time.sleep(0.1)
                again = self._items()
                still = {k: e.box for k, e in again.items()} == {k: e.box for k, e in shown.items()}
                shown = again
                if still:
                    break
            hit = [x for x in todo if x in shown]
            for x in hit:
                if not self._carry_on(t0, heard):
                    return todo
                self._click_el(shown[x], add=n > 0)
                time.sleep(0.15)
                now = self._items().get(x)
                if now is not None and now.role == "list item" and "selected" not in now.states:
                    continue  # the click missed; look again
                n += 1
                todo.remove(x)
            if not todo:
                break
            tries += 1
            if tries > 4 and shown and not hit:
                e = list(shown.values())[len(shown) // 2]
                self.b.scroll(*e.center, 4 if tries < 18 else -4)
                time.sleep(0.2)
            time.sleep(0.15)
        return todo

    # ---------------- files ----------------
    def _in_the_way(self, act: dict) -> list[str]:
        """Names that stand at the target already: what `replace` would put in the trash."""
        to = self._abs_path(act.get("to") or "~")
        files = [self._abs_path(f) for f in act.get("files") or []]
        spots = [os.path.join(to, os.path.basename(f)) for f in files] if os.path.isdir(to) else [to]
        return [os.path.basename(p) for p in spots if os.path.lexists(p) and p not in files]

    def _transfer(self, act: dict) -> str:
        move = act["action"] == "move_files"
        files, missing = self._find_files(act.get("files") or [])
        lost = [m for m in missing if not re.search(r"[*?\[]", m)]  # a pattern may fit nothing
        if lost or missing and not files:
            return f"error: not found: {', '.join(lost or missing)}. Use the exact paths from ALL FILES"
        if not files:
            return "error: give the files as full paths, like ~/Downloads/a.pdf"
        to = act.get("to") or ""
        dest = None if to == TRASH else self._abs_path(to)
        new_name = None
        if dest is not None and not os.path.isdir(dest):
            parent, last = os.path.split(dest)
            folder_meant = str(to).rstrip().endswith(("/", "\\"))
            if len(files) == 1 and os.path.isdir(parent) and not folder_meant and last != os.path.basename(files[0]) and (
                    os.path.isdir(files[0]) or (e := os.path.splitext(last)[1]) and (e.lower() == os.path.splitext(files[0])[1].lower() or fileops.ending(last))):
                dest, new_name = parent, last      # "copy a.txt to b.txt"
            elif len(files) == 1 and last == os.path.basename(files[0]) and os.path.isdir(parent):
                dest = parent
            else:
                return f'error: there is no folder {to}. Create it first: {{"action": "make_folder", "path": "{to}"}}'
        swap = bool(act.get("replace")) and self.o.file_ops == "direct"
        how = ('. If GOAL says that this one should replace it, do the same action again with "replace": true; the old one goes to the trash'
               if self.o.file_ops == "direct" else "")
        if new_name and os.path.exists(os.path.join(dest, new_name)) and not swap:
            return f"NOT done: {self._short(dest)}/{new_name} already exists; nothing was moved or overwritten{how}"
        done, word = [], "moved" if move else "copied"
        if dest is not None:
            same = [os.path.basename(f) for f in files]
            twice = sorted({n for n in same if same.count(n) > 1})
            if twice:       # the second would take the place of the first
                return (f"NOT done: more than one of these files is called {', '.join(twice)[:120]}. Nothing was {word}. "
                        "Do them one at a time, each with a new name as its target")
            here = [f for f in files if os.path.dirname(f) == dest]
            if here and new_name:
                return self._instead(os.path.join(dest, new_name), lambda: self._rename({"path": here[0], "name": new_name}) if move
                                     else self._duplicate(here[0], new_name))
            files = [f for f in files if f not in here]
            if not files:
                return f"nothing to do: {', '.join(os.path.basename(f) for f in here)} {'is' if len(here) == 1 else 'are'} already in {to}"
            taken = [n for n in (new_name or os.path.basename(f) for f in files) if os.path.lexists(os.path.join(dest, n))]
            if taken and not swap:
                return f"NOT done: {self._short(dest)} already has {', '.join(taken)[:150]}. Nothing was moved or overwritten{how}"
            if any(os.path.isdir(os.path.join(dest, n)) for n in taken):
                return f"NOT done: {', '.join(taken)[:150]} in {self._short(dest)} is a folder; OpenView does not replace whole folders"
        if self.o.file_ops == "direct":
            failed, replaced = [], []
            for f in files:
                try:
                    if dest is None:
                        self._binned[f] = fileops.trash(f)
                        self._gone.add(f)
                    else:
                        target = os.path.join(dest, new_name or os.path.basename(f))
                        old = None
                        if swap and os.path.lexists(target):
                            old = self._binned[target] = fileops.trash(target)
                        try:
                            (fileops.move if move else fileops.copy)(f, target)
                        except OSError:
                            if old and not os.path.lexists(target):       # the new one did not come: the old one goes back
                                fileops.untrash(old, target)
                                self._binned.pop(target, None)
                            raise
                        if target in self._binned and swap:
                            replaced.append(os.path.basename(target))
                        self._made_here(f, target, copy=not move)
                        if move:
                            self._gone.add(f)
                            self._landed[f] = target
                            self._landed.pop(target, None)
                    done.append(os.path.basename(f))
                except OSError as e:
                    failed.append(f"{os.path.basename(f)} ({e.strerror or e})")
            if failed:
                return f"error: {word} {len(done)} ({', '.join(done)[:150] or 'nothing'}), but not {', '.join(failed)[:200]}"
            if replaced:
                to = f"{to} (the old {', '.join(replaced)[:150]} went to the trash)"
            if new_name:
                return f"{word} {done[0]} to {self._short(os.path.join(dest, new_name))}" + (" (the old one went to the trash)" if replaced else "") + \
                    ("" if move else "; the original stays")
            if dest is None:
                return f"moved {len(done)} to the trash: {', '.join(done)[:300]}. They are gone from their folder (take_back puts them there again)"
            return f"{word} {len(done)}: {', '.join(done)[:300]} to {to}. They are there now" + ("" if move else "; the originals stay")
        heard, t0 = len(self.extra_user_text), time.time()
        for folder in dict.fromkeys(os.path.dirname(f) for f in files):
            group = [f for f in files if os.path.dirname(f) == folder]
            names = [os.path.basename(f) for f in group]
            if not self._carry_on(t0, heard):
                return f"stopped: the user spoke or took the mouse. {word}: {', '.join(done) or 'nothing'}"
            if not self._open_folder(folder):
                return f"error: could not open {self._short(folder)} in the file manager"
            left = self._select_items(names, t0, heard)
            if left:
                return f"error: could not select {', '.join(left)[:150]} in {self._short(folder)}; nothing was moved from there. {word} so far: {', '.join(done) or 'nothing'}"
            if dest is None:
                self.b.key("Delete")
            else:
                self.b.key("ctrl+x" if move else "ctrl+c")
                time.sleep(0.15)
                if not self._open_folder(dest):
                    return f"error: could not open {self._short(dest)}"
                if not self._carry_on(t0, heard):
                    return f"stopped before pasting: the user spoke or took the mouse. {', '.join(names)[:150]} still in the old folder"
                self.b.key("ctrl+v")
            t = time.time()

            def arrived(f):
                return not os.path.lexists(f) if dest is None else \
                    os.path.exists(os.path.join(dest, os.path.basename(f))) and not (move and os.path.lexists(f))
            while time.time() - t < 6 and not all(map(arrived, group)):
                time.sleep(0.1)
            late = [os.path.basename(f) for f in group if not arrived(f)]
            done += [os.path.basename(f) for f in group if arrived(f)]
            if move and dest is not None:
                self._landed.update({f: os.path.join(dest, os.path.basename(f)) for f in group if arrived(f)})
            if late:
                return f"{word} only {len(done)} files so far, not {', '.join(late)[:150]}. Look at the screen: a dialog may be open"
        if new_name:
            said = self._rename({"path": os.path.join(dest, os.path.basename(files[0])), "name": new_name})
            return f"{word} {done[0]} to {self._short(dest)}; {said}"
        if dest is None:
            return f"moved {len(done)} to the trash: {', '.join(done)[:300]}. They are gone from their folder"
        return f"{word} {len(done)}: {', '.join(done)[:300]} to {to}. They are there now" + ("" if move else "; the originals stay")

    def _instead(self, target: str, do) -> str:
        """Do something that makes `target`; a file that stands there (replace = true, checked before) goes to the trash first."""
        if not os.path.lexists(target):
            return do()
        if os.path.isdir(target):
            return f"NOT done: {self._short(target)} is a folder; OpenView does not replace whole folders"
        try:
            old = self._binned[target] = fileops.trash(target)
        except OSError as e:
            return f"error: {os.path.basename(target)} could not be put in the trash ({e.strerror or e})"
        said = do()
        if os.path.lexists(target):
            return said + " (the old one went to the trash)"
        if old:
            fileops.untrash(old, target)
            self._binned.pop(target, None)
        return said

    def _take_back(self, act: dict) -> str:
        """Out of the trash again: only what OpenView itself put there during this task. The rest of the trash is the user's."""
        done, failed = [], []
        for x in act.get("files") or []:
            path = self._abs_path(str(x))
            path = path if path in self._binned else next((p for p in reversed(self._binned) if os.path.basename(p) == os.path.basename(path)), path)
            name = os.path.basename(path)
            if path not in self._binned:
                failed.append(f"{name}: you did not put it in the trash during this task")
                continue
            spot = self._binned[path]
            try:
                if spot and os.path.lexists(spot):
                    fileops.untrash(spot, path)
                elif os.path.lexists(path):
                    raise FileExistsError(17, "there is a new file with this name")
                elif self.rewind is not None:     # Windows does not tell where in the recycle bin it is: take the copy made before the task
                    real = straight(path)
                    root = next((r["root"] for r in self.rewind.snaps[0]["roots"] if osp.inside(real, osp.slashes(r["root"]))), None) if self.rewind.snaps else None
                    if root:
                        self.rewind.restore(0, osp.slashes(os.path.relpath(real, root)))
            except OSError as e:
                failed.append(f"{name}: {e.strerror or e}")
                continue
            if os.path.lexists(path):
                self._binned.pop(path)
                self._gone.discard(path)
                done.append(self._short(path))
            else:
                failed.append(f"{name}: it can only be put back by hand, from the trash")
        said = f"put back: {', '.join(done)[:300]}" if done else ""
        return said if not failed else f"error: {said + '. ' if said else ''}not put back: {'; '.join(failed)[:300]}"

    def _duplicate(self, path: str, name: str) -> str:
        """A copy in the same folder under another name (the file manager's "duplicate here")."""
        folder, heard, t0 = os.path.dirname(path), len(self.extra_user_text), time.time()
        if self.o.file_ops == "direct":
            try:
                fileops.copy(path, os.path.join(folder, name))
            except OSError as e:
                return f"error: no copy made ({e.strerror or e})"
            self._made_here(path, os.path.join(folder, name), copy=True)
            return f"copied {os.path.basename(path)} to {self._short(os.path.join(folder, name))}. The original stays"
        if not self._open_folder(folder) or self._select_items([os.path.basename(path)], t0, heard):
            return f"error: could not select {os.path.basename(path)}"
        before = set(os.listdir(folder))
        self.b.key("ctrl+d")
        t = time.time()
        while time.time() - t < 4 and not set(os.listdir(folder)) - before:
            time.sleep(0.1)
        new = set(os.listdir(folder)) - before
        if len(new) != 1:
            return "error: the file manager made no copy. Look at the screen"
        self.b.key("Escape")  # Dolphin opens the new name for editing
        time.sleep(0.4)
        said = self._rename({"path": os.path.join(folder, new.pop()), "name": name})
        return f"copied {os.path.basename(path)}; {said}. The original stays"

    def _rename(self, act: dict) -> str:
        files, missing = self._find_files([act.get("path")])
        if not files:
            return f"error: not found: {', '.join(missing) or act.get('path')}. Use the exact path from FILES"
        old = files[0]
        folder, name = os.path.dirname(old), os.path.basename(str(act.get("name") or "").strip().strip("'\"").rstrip("/"))
        if not name:
            return "error: give the new name"
        ext = fileops.ending(os.path.basename(old)) or os.path.splitext(old)[1]
        if ext and os.path.isfile(old) and not name.lower().endswith(ext.lower()) and not fileops.ending(name):
            name += ext
        new = os.path.join(folder, name)
        capitals = name != os.path.basename(old) and name.lower() == os.path.basename(old).lower() and os.path.exists(new) and os.path.samefile(old, new)
        if os.path.lexists(new) and not capitals:     # Windows: "Notes.txt" and "notes.txt" are one file, and may be renamed all the same
            return f"NOT done: {self._short(folder)}/{name} already exists"
        heard, t0 = len(self.extra_user_text), time.time()
        if self.o.file_ops == "direct":
            try:
                os.rename(old, new) if capitals else fileops.move(old, new)
                self._gone.add(old)
                self._made_here(old, new)
            except OSError as e:
                return f"error: not renamed ({e.strerror or e})"
        else:
            if not self._open_folder(folder):
                return f"error: could not open {self._short(folder)} in the file manager"
            if self._select_items([os.path.basename(old)], t0, heard):
                return f"error: could not select {os.path.basename(old)}"
            self.b.key("F2")
            time.sleep(0.35)
            self.b.key("ctrl+a")
            self.b.type_text(name)
            self.b.key("Return")
        t = time.time()

        def renamed():
            there = os.listdir(folder)
            return name in there and os.path.basename(old) not in there
        while time.time() - t < 4 and not renamed():
            time.sleep(0.1)
        if renamed():
            self._landed[old] = os.path.join(folder, name)
            self._landed.pop(os.path.join(folder, name), None)
            more = re.search(r"\b(files|photos|pictures|images|documents|notes|all|each|every|both|two|three|four|five)\b", self.ledger.text, re.I)
            return f"renamed {os.path.basename(old)} to {name}. It is at {self._short(os.path.join(folder, name))} now" + \
                (". If another file needs a new name, use rename_file again" if more else "")
        return "the rename did not happen. Look at the screen: a dialog may be open"

    def _make_folder(self, act: dict) -> str:
        path = self._abs_path(act.get("path"))
        if os.path.isdir(path):
            return f"the folder {self._short(path)} exists already"
        if self.o.file_ops == "direct":
            try:
                fileops.make_folder(path)
            except OSError as e:
                return f"error: the folder was not created ({e.strerror or e})"
            return f"created the folder {self._short(path)}. It is empty"
        todo = [path]
        while not os.path.isdir(os.path.dirname(todo[0])):
            todo.insert(0, os.path.dirname(todo[0]))
        for p in todo:
            if not self._open_folder(os.path.dirname(p)):
                return f"error: could not open {self._short(os.path.dirname(p))} in the file manager"
            self.b.key("ctrl+shift+n")
            t = time.time()
            while time.time() - t < 3 and "dolphin" in self._front_title().lower():
                time.sleep(0.05)
            time.sleep(0.25)
            self.b.key("ctrl+a")
            self.b.type_text(os.path.basename(p))
            time.sleep(0.1)
            self.b.key("Return")
            t = time.time()
            while time.time() - t < 4 and not os.path.isdir(p):
                time.sleep(0.1)
            if not os.path.isdir(p):
                return f"the folder {self._short(p)} was not created. Look at the screen: a dialog may be open"
        return f"created the folder {self._short(path)}. It is empty"

    # ---------------- web forms ----------------
    def _choose(self, act: dict) -> str:
        """Pick one choice of a drop-down by its text, with the arrow keys."""
        el, want = self._elements.get(act.get("id")), str(act.get("option") or "").strip()
        if el is None:
            return f"error: no element with id {act.get('id')}; use the id of the combo box"
        if want.lower() in ("portrait", "landscape"):
            self._turned = want.lower()
        if el.role in ("radio button", "check box"):
            if el.role == "check box" and want and want.lower() not in el.name.lower() and want.lower() not in ("tick", "check", "on", "yes", "true", "untick", "uncheck", "off", "no", "false"):
                return (f"NOT done: [{el.id}] is the check box {el.name!r}, not a drop-down; clicking it would tick or untick it. "
                        "choose works on combo boxes: use the id of the drop-down that holds the choice")
            self._click_el(el)
            return f"clicked {el.role} {el.name!r}"
        if "split" in el.states or "drawn" in el.states:
            return self._choose_split(el, want)
        if el.role != "combo box":
            return f"NOT done: {el.role} {el.name!r} is not a drop-down"
        opts, now = a11y.options(el)
        if not opts and osp.WINDOWS and now and want and a11y.focus(el):
            # its choices cannot be read: step through them with the arrow keys and watch the value
            self.b.key("Home")
            seen = []
            for _ in range(60):
                time.sleep(0.12)
                now = self._choice_of(el)
                if pick_option([now], want) == 0:
                    self._last_app = el.app
                    return f"chose {now!r} in {el.name!r}"
                if now in seen:
                    break
                seen.append(now)
                self.b.key("Down")
            return f"error: {el.name!r} has no choice {want!r}. Its choices: {' / '.join(seen)[:400]}"
        if not opts:
            self._click_el(el)
            return f"opened {el.name!r}; its choices are listed in ELEMENTS now, click the right one"
        i = pick_option(opts, want)
        if i is None:
            return f"error: {el.name!r} has no single choice {want!r}. Its choices: {' / '.join(opts)[:400]}"
        if now == opts[i]:
            return f"{el.name!r} is set to {now!r} already"
        self._into_view(el)
        if osp.MAC:
            return self._choose_from_menu(el, opts, opts.index(now) if now in opts else -1, i)
        if not a11y.focus(el):
            if not el.page and not osp.WINDOWS:         # the arrow keys would go to another field (GTK's file dialogs)
                return self._choose_split(el, opts[i])
            self._click_el(el)
            time.sleep(0.2)
            self.b.key("Escape")
        time.sleep(0.1)
        for _ in range(len(opts) + 2):
            at = opts.index(now) if now in opts else -1
            if at == i:
                self._last_app = el.app
                return f"chose {now!r} in {el.name!r}"
            self.b.key("Down" if at < i else "Up")
            t, was = time.time(), now
            while now == was and time.time() - t < 0.5:
                time.sleep(0.03)
                now = self._choice_of(el)
            if now == was:
                break
        if el.page and self._from_drawn_list(el, opts[i]):
            self._last_app = el.app
            return f"chose {opts[i]!r} in {el.name!r}"
        return f"error: {el.name!r} still shows {self._choice_of(el)!r}, not {opts[i]!r}"

    def _choose_from_menu(self, el, opts: list, at: int, i: int) -> str:
        """A Mac's drop-down is a menu: it opens with the present choice marked, the arrow keys only move the mark, and Return takes it.
        What cannot be chosen is stepped over, so the value is compared at the end, and the second try types the name instead."""
        def wait(done, seconds):
            t = time.time()
            while time.time() - t < seconds and not self.stop_event.is_set():
                if done():
                    return True
                time.sleep(0.05)
            return False
        shows = lambda: self._choice_of(el) == opts[i]  # noqa: E731
        for by_name in (at < 0, True):
            if shows():                                 # a slow Mac told it late: a second click would only open the list again
                break
            was = self._all_there() if el.page else None
            self._click_el(el)
            if not wait(self.b.menu_open, 3):
                if el.page and self._from_drawn_list(el, opts[i], was):      # a page can draw its list itself (VS Code): that is no menu, but it is open now
                    break
                continue
            time.sleep(0.15)
            if by_name:
                self.b.type_text(opts[i])
            else:
                for _ in range(abs(i - at)):
                    self.b.key("Down" if at < i else "Up")
            time.sleep(0.15)
            if not self.b.menu_open():                  # Return would go to the page then, and send its form
                continue
            self.b.key("Return")
            done = wait(shows, 4)
            if not wait(lambda: not self.b.menu_open(), 2):
                self.b.key("Escape")                 # nothing is left open over the page: the next click would only close it
                wait(lambda: not self.b.menu_open(), 2)
            if done:
                break
        if shows():
            self._last_app = el.app
            return f"chose {opts[i]!r} in {el.name!r}"
        return f"error: {el.name!r} still shows {self._choice_of(el)!r}, not {opts[i]!r}"

    @staticmethod
    def _choice_of(el) -> str:
        """The choice a drop-down shows now. Only that: on a Mac and in Edge, asking for its choices can open it."""
        return (a11y.read_value(el) or "").strip()[:100] if osp.MAC or osp.WINDOWS else a11y.options(el)[1]

    def _all_there(self) -> set:
        return {(e.role, e.name, e.box) for e in self.b.snapshot(2000)}

    def _from_drawn_list(self, el, want: str, was: set | None = None) -> bool:
        """A drop-down that a page draws itself (the settings of VS Code): the arrow keys do nothing until its list is open.
        was: what was there before the click that has opened it already."""
        key = lambda e: (e.role, e.name, e.box)     # noqa: E731
        if was is None:
            was = self._all_there()
            self._click_el(el)
        t, hit = time.time(), None
        while hit is None and time.time() - t < 1.5 and not self.stop_event.is_set():
            time.sleep(0.1)
            hit = next((e for e in self.b.snapshot(2000) if e.role in ("list item", "menu item", "option") and key(e) not in was and "offscreen" not in e.states and
                        (e.name == want or re.split(r"\.\s|\n", e.name)[0] == want)), None)      # "afterDelay. An editor with changes is ..."
        if hit is None:
            self.b.key("Escape")
            return False
        self._click_el(hit)
        t = time.time()
        while self._choice_of(el) != want and time.time() - t < 1:
            time.sleep(0.05)
        return self._choice_of(el) == want

    def _choose_split(self, el, want: str) -> str:
        """Open the list behind the small arrow of a button (or of a drop-down that tells nothing), and pick from it. Colors also by
        their code (#ff8000)."""
        x, y = self._safe_point(el.box[0] + el.box[2] - 7, el.center[1]) if "split" in el.states else self._safe_point(*el.center)
        self._last_app = el.app
        now = self.b.snapshot()
        if el.layer == 1 and (open_list(now) if el.app == "soffice" else any(e.layer == 0 for e in now)):      # the click would only close that one
            self.b.key("Escape")
            time.sleep(0.2)
            now = []
        was = {(e.role, e.name, e.box) for e in now if e.layer == 0}
        self.b.click(x, y)
        own = lambda e: e.layer == 0 and (e.role, e.name, e.box) not in was      # not the dialog the drop-down is in  # noqa: E731

        def listed(seconds: float, right=lambda e: True) -> list:
            t = time.time()
            while True:
                time.sleep(0.1)
                got = [e for e in self.b.snapshot() if own(e) and e.name and e.role in ("list item", "push button", "menu item", "toggle button", "radio button", "check box", "table cell", "entry", "text")]
                if any(right(e) for e in got) or time.time() - t > seconds:
                    return got
        got = listed(1.5)
        if not got and el.layer == 0:       # the click may have closed the list of another one
            self.b.click(x, y)
            got = listed(1.5)
        if not got:
            getattr(self, "_choose_failed", set()).add(el.name)
            return (f"error: no list opened at {el.name!r}. Click it to open its list (allowed now), then pick the choice by its id, "
                    "or focus it and step with the Down key")
        code = re.fullmatch(r"#?([0-9a-fA-F]{6})", want)
        names = list(dict.fromkeys(e.name for e in got))      # a color used before is there twice
        if code and (custom := next((e for e in got if e.role == "push button" and re.search(r"^(custom|more|other) colou?r|\.\.\.$|\u2026$", e.name, re.I)), None)):
            same = next((e for e in got if e.name.lstrip("#").lower() == code[1].lower()), None)     # used before: it is under "Recent"
            if same is None:
                self._click_el(custom)
                hexes = lambda e: re.search(r"\bhex\b", e.name, re.I) and e.role in ("text", "entry")     # noqa: E731
                listed(2.5, hexes)
                for _ in range(3):
                    time.sleep(0.4)             # a dialog that opens tells old places at first, and fills in the old color
                    now = self.b.snapshot()
                    field = next((e for e in now if e.layer == 0 and hexes(e)), None)
                    ok = next((e for e in now if e.layer == 0 and e.role == "push button" and e.name.lower() == "ok"), None)
                    if field is None or ok is None:
                        return f"opened the color dialog of {el.name!r}: fill in {want} there and confirm it"
                    self._click_el(field)
                    self.b.key("ctrl+a")
                    time.sleep(0.05)
                    self._type(code[1])
                    self.b.key("Tab")
                    time.sleep(0.2)
                    if (now := (a11y.read_value(field) or "").lstrip("#").lower()) == code[1].lower():
                        self._click_el(ok)
                        time.sleep(0.3)
                        return f"chose the color #{code[1]} in {el.name!r}"
                return f"error: the color dialog of {el.name!r} is open and shows {now!r} instead of {code[1]!r}: correct it there"
            self._click_el(same)
            return f"chose the color #{code[1]} in {el.name!r}"
        i = pick_option(names, want)
        for _ in range(30 if want and "drawn" in el.states else 0):       # a long list tells only the part that shows
            if i is not None:
                break
            at = got[len(got) // 2].center
            self.b.scroll(*at, 3)
            time.sleep(0.15)
            got = listed(0.5)
            more = [e.name for e in got if e.name not in names]
            if not more:
                break
            names += more
            i = pick_option([e.name for e in got], want)
            i = None if i is None else names.index(got[i].name)
        if i is None:
            return f"opened the list of {el.name!r}. " + (f"It has no single choice {want!r}. " if want else "") + f"Its choices: {' / '.join(names)[:500]}. Click one, or key Escape"
        self._click_el(next(e for e in got if e.name == names[i]))
        time.sleep(0.3)
        if any(own(e) and e.name in names and e.box != el.box for e in self.b.snapshot()):       # GTK gives the closed drop-down the name of its choice
            return f"clicked {names[i]!r} in the list of {el.name!r}, and the list is still open: click it there, or key Escape"
        if "drawn" in el.states and el.layer == 1:      # out of the side panel: there LibreOffice swallows shortcuts. What is selected stays selected
            self.b.key("Escape")
        return f"chose {names[i]!r} in {el.name!r}"

    # ---------------- text editor ----------------
    def _write_file(self, act: dict) -> str:
        """A new text file in one go: an empty document, the text, the name."""
        path, text = self._abs_path(act.get("path")), real_breaks(str(act.get("text") or ""), self._small())
        if not text.strip():
            return "error: give the whole text of the file"
        if os.path.isdir(path):
            return "error: give a full file name, like ~/Documents/name.txt"
        if path.lower().endswith(proof.ZIPS):
            return f"NOT written: a {os.path.splitext(path)[1]} file is no plain text, no program could open it. Make it in its own program (open_app \"{'spreadsheet' if path.lower().endswith(('.xlsx', '.ods', '.xlsm')) else 'presentation' if path.lower().endswith(('.pptx', '.odp')) else 'word processor'}\") and save it there with key ctrl+shift+s"
        own = path in self._made and not any(self._abs_path(t.lstrip("* ").split(" - ")[0]) == path for t in (w["title"] or "" for w in self.b.windows()))
        if os.path.lexists(path) and not own:
            return f"NOT done: {self._short(path)} exists already. " + \
                (f'Change it with edit_text or append_text and "path": "{self._short(path)}"' if self._by_path() else "Open it and use edit_text or append_text")
        if self._not_run(path):
            return "NOT written yet: GOAL asks for what a program puts out, and no command was run in this task. Such text must come from the program, never from " \
                "reading its code: run it in a terminal and send its output to the file (command > file). If you did see the real output, write_file again"
        if not os.path.isdir(os.path.dirname(path)):
            said = self._make_folder({"path": os.path.dirname(path)})
            if not os.path.isdir(os.path.dirname(path)):
                return said
        if self.o.file_ops == "direct":
            try:
                fileops.write_new(path, text, replace=own)   # exactly as given: a program's output may end without a newline
            except OSError as e:
                return f"error: not written ({e.strerror or e})"
            self._made.add(path)
            if getattr(self.brain, "series", False):
                self._shelf.read([path])         # how it is on the disk stands in FILES READ: the look at the result, without a window
            begins = " ".join(text.split())
            begins = begins if len(begins) <= 80 else begins[:77] + "..."
            return f"wrote and saved {self._short(path)}" + (" again" if own else "") + f". It now says {begins!r}. To change it later, write_file it again with the whole new text"
        said = self.execute({"action": "open_app", "app": "text editor"})
        t = time.time()
        while time.time() - t < 4 and not (self._front_kind() == "editor" and self._front_title().startswith("Untitled")):
            blank = next((w["title"] for w in self.b.windows() if (w["title"] or "").startswith("Untitled")), None)
            if blank and time.time() - t > 0.6 and hasattr(self.b, "focus_window"):
                self.b.focus_window(blank)  # KWin does not always bring a new window to the front
            time.sleep(0.15)
        if self._front_kind() != "editor" or not self._front_title().startswith("Untitled"):
            return f"error: no empty document came up ({said})"
        time.sleep(0.2)
        if self._type(text) < len(text):
            return "stopped while typing: the user spoke, took the mouse or changed the window"
        time.sleep(0.15)
        said = self._save_as({"path": path})
        return f"wrote and saved {self._short(path)}" if said.startswith("saved as") else said

    def _not_run(self, path: str) -> bool:
        """A result that nobody computed: said once, because the program may have been run in a way that does not show here."""
        if self._ran_one or self._told_run or path.lower().endswith(CODE) or not OUTPUT_OF.search(self.ledger.text):
            return False
        self._told_run = True
        return True

    def _small(self) -> bool:
        """The small model on this computer: its known slips are repaired, a better model's words are taken as they are."""
        from .brain import Brain
        return type(self.brain) is Brain

    def _editor_area(self):
        """(text area element, its full text) of the text editor in front, or of the only other one open."""
        if self._front_kind() != "editor":
            have = self._open_window_of("text editor")
            if have is None or not hasattr(self.b, "focus_window") or not self.b.focus_window(have):
                return None, ""
            time.sleep(0.3)
        if self._front_hidden():  # an error text could quote its lines
            return None, ""
        title = self._front_title()
        areas = [e for e in self.b.snapshot() if e.role == "text" and e.acc is not None and e.box[3] > 60]
        areas = [e for e in areas if e.win == title] or areas
        if not areas:
            return None, ""
        el = max(areas, key=lambda e: e.box[2] * e.box[3])
        full = a11y.full_text(el.acc)
        return (el, full) if full is not None else (None, "")

    def _menu_away(self):
        """Close an open menu or search bar, so that keys go to the text."""
        if any(e.layer == 0 for e in self._elements.values()) and self._file_dialog is None:
            self.b.key("Escape")
            time.sleep(0.15)

    def _made_here(self, old: str, new: str, copy: bool = False):
        """A copy this task made, or a file of its own under a new name: to change it is part of the same work."""
        self._came_from[new] = self._came_from.get(old, old)
        if copy:
            self._copied.add(new)
        for own in (self._made, self._copied):
            if old in own and not copy:
                own.add(new)

    def _beside_screen(self, act: dict) -> bool:
        """This change may go straight into a file: what is on the screen does not matter for it."""
        return act.get("action") in ("edit_text", "append_text") and bool(str(act.get("path") or "").strip()) and self._by_path()

    def _by_path(self) -> bool:
        """May a text file be changed without opening it? Not by the small model, which is not told about it, and not in a lesson: there the user wants to see how."""
        told = getattr(self.brain, "series", False) if self.by_path is None else self.by_path
        return bool(told) and not self.teaching and self.o.file_ops == "direct"

    by_path = None           # True: the steps come from a program that knows about it (mcp.py), whatever model OpenView itself uses

    def _shown_in(self, path: str) -> dict | None:
        """The window that shows this file, if any. What is on the screen there may not be saved yet, so it must be changed there."""
        name = re.compile(rf"(?<![\w-]){re.escape(os.path.basename(path))}(?![\w-]|\.\w)")
        return next((w for w in reversed(self.b.windows()) if name.search(w["title"] or "") and self._shows(w["title"], path)), None)

    def _off_screen(self, act: dict) -> tuple[str, str]:
        """(path, problem) of a text file that is changed right on the disk; ("", "") if it is to be done in the window of the text editor."""
        if not self._beside_screen(act):
            return "", ""
        path = self._abs_path(act["path"])
        w = self._shown_in(path)
        if w is not None and not self._is_hidden(w):
            if self._is_app(w, "text editor"):
                if w.get("id") != self._front_id() and hasattr(self.b, "focus_window"):
                    self.b.focus_window(w["title"], wid=w["id"]) if w.get("id") is not None else self.b.focus_window(w["title"])
                    time.sleep(0.15)
                return "", ""
            if re.match(r"\s*[*\u25cf]", w["title"]) or any(x in (w["app"] or "").lower() for x in OFFICE_APPS):       # what it holds is newer, or it would write its own over this
                return "", f"NOT done: {self._short(path)} is open in {w['title'][:60]!r}. Change it in that window, or close it first"
        if not os.path.lexists(path):
            return "", f"error: there is no file {self._short(path)}. For a new one use write_file"
        if not os.path.isfile(path):
            return "", f"error: {self._short(path)} is not a text file"
        if path in self._at_start and keeps_original(self.ledger.text):
            return "", f"NOT done: {self._short(path)} must stay as it is. Write the result to a new file with write_file"
        return path, ""

    def _change_file(self, path: str, change) -> str:
        """Change a text file that no window shows, in one step. change(text) -> (new text, or None if it stays; what to say)."""
        try:
            full, enc, end = fileops.load_text(path)
            want, said = change(full)
            if want is None:
                return said
            fileops.save_text(path, want, enc, end)
            if fileops.load_text(path)[0] != want:
                return f"error: {self._short(path)} was written, but it does not look as expected. Read it again"
        except fileops.NotText as e:
            return f"error: {self._short(path)} cannot be changed this way: {e}. Open it in its program"
        except UnicodeEncodeError as e:
            return f"error: not changed: the file is in the encoding {e.encoding}, which has no {e.object[e.start]!r}"
        except OSError as e:
            return f"error: not changed ({e.strerror or e})"
        self._in_file = True
        self._shelf.read([path])         # how it is on the disk now stands in FILES READ
        w = self._shown_in(path)         # one of the user's that is hidden, or a program that shows files but is no text editor
        return f"{said}. {self._short(path)} is saved, and FILES READ shows it as it is now" + ("; a window that shows this file may still have the old text" if w is not None else "")

    _in_file = False        # the last step changed a file that no window of a text editor shows

    def _edit_text(self, act: dict) -> str:
        old, new = str(act.get("old") or ""), real_breaks(str(act.get("new") or ""), self._small())
        path, problem = self._off_screen(act)
        if problem:
            return problem
        if path:
            def change(full):
                spans, why = self._places(full, old, new, bool(act.get("all")), "The file is saved. If nothing else is left to do, reply done")
                if why:
                    return None, why
                want = full
                for a, b, put in reversed(spans):
                    want = want[:a] + put + want[b:]
                return want, f"changed {len(spans)} place{'s' * (len(spans) > 1)}. " + line_changes(full, want)
            return self._change_file(path, change)
        self._menu_away()
        el, full = self._editor_area()
        if el is None:
            return "error: no text file is open. " + ('Give its full path as "path"' if self._by_path() else 'Open it first: {"action": "open_app", "app": "text editor", "text": "<its path>"}')
        spans, why = self._places(full, old, new, bool(act.get("all")),
                                  self._save_hint() if self._front_title().startswith("*") else "The file is saved. If nothing else is left to do, reply done")
        if why:
            return why
        want = full
        for a, b, put in reversed(spans):
            if not a11y.select_range(el.acc, a, b):
                return "error: could not select that text"
            time.sleep(0.06)
            if put:
                if self._type(put) < len(put):
                    return "stopped while typing: the user spoke, took the mouse or changed the window"
            else:
                self.b.key("BackSpace")
            time.sleep(0.08)
            want = want[:a] + put + want[b:]
        return self._verify_text(el, want, f"changed {len(spans)} place{'s' * (len(spans) > 1)}. " + line_changes(full, want))

    def _places(self, full: str, old: str, new: str, every: bool, saved: str) -> tuple[list[tuple[int, int, str]], str]:
        """Where the old words stand and what comes there: [(from, to, text)], or nothing and the reason."""
        if old == new:
            return [], 'error: "old" and "new" are the same, so nothing would change. Give the text as it stands now and the text that should replace it'
        if not full.strip() or not old.strip():
            return [], 'error: "old" must be text that stands in the file now' + ("; the file is empty: use append_text" if not full.strip() else "")
        hits, how = find_all(full, old)
        if not hits:
            if new.strip() and find_all(full, new)[0]:
                return [], "this change is DONE already; do not change more than GOAL asks. " + saved
            near = closest_line(full, old)
            return [], f"error: {old[:80]!r} is not in the file" + (f". The closest line is {near[:120]!r}" if near else "")
        hits = whole_words(full, hits)
        if len(hits) > 1 and not every and not EVERYWHERE.search(self.ledger.text):
            where = "; ".join(repr(full[full.rfind("\n", 0, a) + 1:(full + "\n").find("\n", b)][:60]) for a, b in hits[:4])
            return [], f'error: {old[:60]!r} is in the file {len(hits)} times ({where}). Give a longer "old" that fits only one, or "all": true'
        spans = []
        for a, b in hits:
            span = line_span(full, a, b) if not new.strip() else None
            spans.append((*span, "") if span else (a, b, new))
        return spans, ""

    def _append_text(self, act: dict) -> str:
        text = real_breaks(str(act.get("text") or ""), self._small())
        if not text.strip():
            return "error: give the text to add"
        there = f"nothing to do: the text already ends with {text.strip()[:60]!r}"
        path, problem = self._off_screen(act)
        if problem:
            return problem
        if path:
            return self._change_file(path, lambda full: (None, there) if full.rstrip().endswith("\n" + text.strip()) else
                                     (full + to_append(full, text), f"added at the end: {text.strip()[:80]!r}"))
        self._menu_away()
        el, full = self._editor_area()
        if el is None:
            return "error: no text file is open. " + ('Give its full path as "path"' if self._by_path() else 'Open it first: {"action": "open_app", "app": "text editor", "text": "<its path>"}')
        if full.rstrip().endswith("\n" + text.strip()):
            return there
        put = to_append(full, text)
        n = len(full)
        if not a11y.select_range(el.acc, n, n):
            self.b.key("ctrl+End")
        time.sleep(0.06)
        if self._type(put) < len(put):
            return "stopped while typing: the user spoke, took the mouse or changed the window"
        time.sleep(0.1)
        return self._verify_text(el, full + put, f"added at the end: {text.strip()[:80]!r}")

    def _verify_text(self, el, want: str, said: str) -> str:
        t, now = time.time(), None
        while time.time() - t < 1.0:
            now = a11y.full_text(el.acc)
            if now == want:
                return said + ". NOT SAVED yet: " + self._save_hint()
            time.sleep(0.05)
        return f"{said}, but the text does not look as expected. Read it again" if now is not None else said

    def _save_hint(self) -> str:
        if self._must_stay():
            return 'use save_as with the new file name, so that the original stays as it is'
        return "key ctrl+s saves it" if self._open_file() else "use save_as with the full path"

    def _keys_arrive(self, most: float = 3.0):
        """The keys for the address bar were pressed. A slow Mac takes a moment to go there, and the first letters typed before that are lost."""
        t = time.time()
        while osp.MAC and a11y.typing_in(self.b.scope_pids()) is None and time.time() - t < most and not self.stop_event.is_set():
            time.sleep(0.05)

    def _save_panel(self, path: str) -> str:
        """The Mac's Save dialog: the folder goes into "Go to Folder", the name into the field that has the keys at first. "" when it was sent off."""
        def wait(done, seconds):
            t = time.time()
            while time.time() - t < seconds and not self.stop_event.is_set():
                if (got := done()):
                    return got
                time.sleep(0.1)
            return None

        def panel():
            return a11y.file_dialog(self.b.scope_pids(), fresh=True)
        had = os.path.exists(path)
        self.b.key("cmd+alt+shift+s")
        if wait(panel, 5) is None:
            self.b.key("ctrl+s")                    # a page that was never saved
            if wait(panel, 5) is None:
                return "error: the Save dialog did not open. Look at the screen"
        time.sleep(0.3)
        field = lambda: (a11y.typing_in(self.b.scope_pids()) or "").rstrip("/")  # noqa: E731

        def fill(text):
            """False: only a part of it got there. The first letters can get lost, again and again: then it is put there in one piece, and only
            the last letter is typed, for the dialog to notice."""
            for turn in range(4):
                if turn % 2 and a11y.write_in(self.b.scope_pids(), text[:-1]):
                    self.b.type_text(text[-1])
                else:
                    self.b.key("ctrl+a")
                    self.b.type_text(text)
                wait(lambda: field() == text, 2)        # a slow Mac is still writing it down
                if not (now := field()) or now == text or now not in text:
                    return True
            return False
        if not fill(os.path.basename(path)):
            return "error: the Save dialog did not take the whole name of the file. Look at the screen"
        n, folder = len(self.b.focus_boxes()), os.path.dirname(path)
        self.b.key("cmd+shift+g")
        # this sheet is a window of its own. Which field gets the keys is no sign of it: macOS may go on naming the one below, with the name of the file
        sheet = wait(lambda: len(self.b.focus_boxes()) > n, 3)
        time.sleep(0.3)
        if not fill(folder):
            return "error: the Save dialog did not take the whole name of the folder. Look at the screen"
        time.sleep(0.4)
        gone = (lambda: len(self.b.focus_boxes()) <= n) if sheet else \
            (lambda: (now := field()) and now not in folder and folder not in now)      # the name of the file again
        for _ in range(10):                             # a slow Mac still looks for folders with this name, and Return does nothing yet
            self.b.key("Return")
            if wait(gone, 1.5):
                break
        else:
            return "error: the Save dialog did not go to that folder. Look at the screen"
        time.sleep(0.6)
        self.b.key("Return")
        for _ in range(0 if had else 4):                # still open and nothing saved: that Return only closed the sheet
            if wait(lambda: os.path.exists(path) or panel() is None, 2.5) or self.stop_event.is_set():
                break
            self.b.key("Return")
        return "the Save dialog asks whether to replace the file. Look at the screen" if had else ""

    def _open_file(self) -> str | None:
        """The file shown in the text editor in front (from its window title)."""
        if self._front_kind() != "editor":
            return None
        if osp.MAC:                                   # its title is only the name; the system tells the whole path
            return (self.b.active_window() or {}).get("doc") or None
        m = re.match(r"^\*?\s*(.+?)\s+[-—]\s+[\w ]+$", self._front_title())
        p = m.group(1).strip() if m else ""
        return self._abs_path(p) if osp.is_path(p) else self._known_file(p)

    def _known_file(self, name: str) -> str | None:
        """Notepad shows only the name in its title: the file OpenView opened or saved under that name, or the only one that has it."""
        if not osp.WINDOWS or name in ("", "Untitled"):
            return None
        p = self._opened.get(name)
        if p and os.path.exists(p):
            return p
        found = [f for f in self._named(name) if os.path.isfile(f) and not self._hidden_name(f)]
        return found[0] if len(found) == 1 else None

    def _save_as(self, act: dict) -> str:
        path = self._abs_path(act.get("path"))
        if os.path.isdir(path):
            return "error: give a full file name, like ~/Documents/name.txt"
        if not os.path.isdir(os.path.dirname(path)):
            return f'error: there is no folder {self._short(os.path.dirname(path))}. Create it first with make_folder'
        self._menu_away()
        el, full = self._editor_area()
        if el is None:
            return "error: no text editor is open"
        if self._open_file() == path:
            self.b.key("ctrl+s")
        elif osp.MAC:
            if (said := self._save_panel(path)):
                return said
        else:
            had = os.path.exists(path)
            self.b.key("ctrl+shift+s")
            asked, t, name = False, time.time(), None
            while time.time() - t < 8 and name is None and not self.stop_event.is_set():     # a busy computer takes its time
                time.sleep(0.1)
                if a11y.file_dialog(self.b.scope_pids(), fresh=True):
                    # "File name:" first: in Windows' dialog the folder list has a column of cells called "Name" too
                    fields = [e for e in self.b.snapshot() if e.role in ("text", "entry") and e.layer == 0]
                    name = next((e for e in fields if e.name.lower().rstrip(":") == "file name"), None) or \
                        next((e for e in fields if e.name.lower().rstrip(":") == "name"), None)
                elif osp.WINDOWS and not asked and time.time() - t > 1:   # older versions of Notepad have this only in the menu
                    self.b.key("alt+f")
                    time.sleep(0.2)
                    self.b.key("a")
                    asked = True
            if name is None:
                return "error: the Save dialog did not open. Look at the screen"
            self._click_el(name)
            time.sleep(0.08)
            self.b.key("ctrl+a")
            self.b.type_text(path.replace("/", "\\") if osp.WINDOWS else path)
            time.sleep(0.15)
            self.b.key("Return")
            if had:
                return "the Save dialog asks whether to replace the file. Look at the screen"
        t, seen = time.time(), None
        while time.time() - t < (10 if osp.MAC else 4):
            time.sleep(0.1)
            try:
                st = os.stat(path)   # a program cannot save a file while it is being read: look inside only when it is quiet
                if (st.st_mtime_ns, st.st_size) != seen:
                    seen = (st.st_mtime_ns, st.st_size)
                    time.sleep(0.15)
                    continue
                with open(path, "rb") as f:
                    raw = f.read()
                if any(raw.decode(c, "replace").replace("\r\n", "\n").lstrip("\ufeff").rstrip("\n") == full.rstrip("\n") for c in ENCODINGS):
                    self._opened[os.path.basename(path)] = path
                    return f"saved as {self._short(path)}"
            except OSError:
                pass
        return f"{self._short(path)} is not there yet. Look at the screen: a dialog may be open"
