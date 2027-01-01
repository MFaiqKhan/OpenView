"""The window "What changed": everything the last task did to the user's files, one row each. A row opens to the exact difference
(whatchanged.py works it out), and each one can be put back alone. Runs in its own process, like the other windows (ui.py)."""
from __future__ import annotations

import threading

from .ui import Adw, Gdk, Gio, GLib, Gtk, _app
from . import whatchanged as W
from .osp import shown

ICONS = {"edited": "document-edit-symbolic", "new": "list-add-symbolic", "moved": "go-next-symbolic", "renamed": "tag-outline-symbolic",
         "trashed": "user-trash-symbolic", "gone": "edit-delete-symbolic"}
LABELS = {"edited": "Changed", "new": "New", "moved": "Moved", "renamed": "Renamed", "trashed": "In the trash", "gone": "Deleted"}
CSS = b"""
.kind { padding: 7px; border-radius: 9px; }
.kind.edited { background: alpha(#3584e4, 0.16); color: #3584e4; } .kind.new { background: alpha(#2ec27e, 0.18); color: #26a269; }
.kind.moved, .kind.renamed { background: alpha(#e5a50a, 0.18); color: #b5820a; } .kind.trashed, .kind.gone { background: alpha(#e01b24, 0.13); color: #c01c28; }
.diff { padding: 10px 14px 14px 14px; }
.diff .at { font-size: 9pt; opacity: 0.55; font-feature-settings: "tnum"; }
.diff .one { padding: 3px 8px; border-radius: 7px; }
.diff .came { background: alpha(#2ec27e, 0.11); } .diff .went { background: alpha(#e01b24, 0.08); }
.diff .undo { padding: 2px 10px; min-height: 22px; font-size: 9pt; }
.back { opacity: 0.5; }
.count { font-size: 9pt; opacity: 0.6; }
"""


def markup(line: W.Line, dark: bool) -> str:
    """What went is crossed out in red, what came is green and bold."""
    red, green = ("#ff7b72", "#6ee7a0") if dark else ("#c01c28", "#1c7a45")
    out = []
    for text, mark in line.parts:
        t = GLib.markup_escape_text("\n".join(map(shown, text.replace("\t", "    ").split("\n"))))
        out.append(f'<span foreground="{red}" strikethrough="true">{t}</span>' if mark == "-" else
                   f'<span foreground="{green}" weight="600">{t}</span>' if mark == "+" else t)
    return "".join(f"{a} " if a and b and x[1] == "-" and y[1] == "+" else a for a, b, x, y in
                   zip(out, [*out[1:], ""], line.parts, [*line.parts[1:], ("", "")]))


def _one(line: W.Line, dark: bool) -> Gtk.Widget:
    row = Gtk.Box(spacing=12)
    at = Gtk.Label(label=line.at, xalign=1, valign=Gtk.Align.START, width_chars=9, margin_top=3, css_classes=["at"])
    text = Gtk.Label(xalign=0, wrap=True, wrap_mode=2, selectable=True, hexpand=True, css_classes=["one"])       # 2: words, or letters if a word is too long
    text.set_markup(markup(line, dark) or " ")
    marks = {m for _, m in line.parts}
    if marks == {"+"}:
        text.add_css_class("came")
    elif marks == {"-"}:
        text.add_css_class("went")
    elif marks == {""}:
        text.add_css_class("dim-label")
    row.append(at)
    row.append(text)
    return row


def _pictures(pair: tuple) -> Gtk.Widget:
    box = Gtk.Box(spacing=14, homogeneous=True, margin_top=6)
    for p, word in zip(pair, ("Before", "Now")):
        if p is None:
            continue
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        pic = Gtk.Picture.new_for_filename(str(p))
        pic.set_content_fit(Gtk.ContentFit.SCALE_DOWN)
        pic.set_size_request(120, 160)
        pic.set_can_shrink(True)
        side.append(pic)
        side.append(Gtk.Label(label=word if None not in pair else "", css_classes=["count"]))
        box.append(side)
    return box


def fill(box: Gtk.Box, d: W.Difference, dark: bool):
    while (child := box.get_first_child()) is not None:
        box.remove(child)
    if d.note:
        box.append(Gtk.Label(label=d.note, xalign=0, wrap=True, css_classes=["dim-label"]))
    if d.pictures:
        box.append(_pictures(d.pictures))
    last = None
    for line in d.lines:
        number = int(line.at[5:]) if line.at.startswith("line ") else None
        if last is not None and number is not None and number > last + 1:
            box.append(Gtk.Label(label="⋯", xalign=0, margin_start=74, css_classes=["dim-label"]))
        last = number
        box.append(_one(line, dark))
    if d.more:
        box.append(Gtk.Label(label=f"and {d.more:,} more", xalign=0, margin_start=82, margin_top=4, css_classes=["dim-label"]))


def fill_pieces(box: Gtk.Box, some: list, dark: bool, undo, most: int = 100):
    """Every single change of a file, each with a button that takes back this one and nothing else."""
    while (child := box.get_first_child()) is not None:
        box.remove(child)
    for p in some[:most]:
        row, text = Gtk.Box(spacing=8, margin_bottom=3), Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        for line in W.piece_lines(p):
            text.append(_one(line, dark))
        row.append(text)
        if p.parts:
            b = Gtk.Button(label="Undo", valign=Gtk.Align.START, css_classes=["flat", "undo"], tooltip_text="Only this change, everything else stays")
            b.reset_relation(Gtk.AccessibleRelation.LABELLED_BY)
            b.update_property([Gtk.AccessibleProperty.LABEL], [f"Undo {p.where}"])
            b.connect("clicked", lambda _b, p=p: undo(p))
            row.append(b)
        box.append(row)
    if len(some) > most:
        box.append(Gtk.Label(label=f"and {len(some) - most:,} more", xalign=0, margin_start=82, margin_top=4, css_classes=["dim-label"]))


def _unit(c: W.Change, d: W.Difference) -> str:
    """"3 cells" for the badge."""
    n = d.count()
    if not n or c.kind not in ("edited", "new"):
        return ""
    cells = sum(x.changed for x in d.lines if x.at and not x.at.startswith(("line ", "row ")) and " row " not in x.at)
    what = "cell" if cells == n else "line"
    return f"{n:,} {what}{'s' * (n != 1)}"


class Changes:
    """The window for one task; another task can be chosen at the top."""

    def __init__(self, app, session: str | None):
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.win = Adw.ApplicationWindow(application=app, title="What changed", default_width=760, default_height=720)
        self.tasks = W.tasks()
        self.session = session or (self.tasks[0]["session"] if self.tasks else None)
        view, head = Adw.ToolbarView(), Adw.HeaderBar()
        self.title = Adw.WindowTitle(title="What changed")
        head.set_title_widget(self.title)
        if len(self.tasks) > 1:
            menu = Gtk.MenuButton(icon_name="document-open-recent-symbolic", tooltip_text="Earlier tasks")
            menu.update_property([Gtk.AccessibleProperty.LABEL], ["Earlier tasks"])
            menu.set_popover(self._earlier())
            head.pack_start(menu)
        self.all = Gtk.Button(label="Put everything back", tooltip_text="All files as they were before this task")
        self.all.connect("clicked", self._all_back)
        head.pack_end(self.all)
        view.add_top_bar(head)
        self.toasts, self.scroll, self.toast = Adw.ToastOverlay(), Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER), None
        self.toasts.set_child(self.scroll)
        view.set_content(self.toasts)
        self.win.set_content(view)
        Adw.StyleManager.get_default().connect("notify::dark", lambda *_: self.show())
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, key, *_: key == Gdk.KEY_Escape and (self.win.close() or True))
        self.win.add_controller(keys)
        self.show()

    def _earlier(self) -> Gtk.Popover:
        listing = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["navigation-sidebar"])
        for t in self.tasks:
            row = Adw.ActionRow(title=GLib.markup_escape_text(t["goal"] or "A task"), subtitle=W.ago(t["t"]), title_lines=1, activatable=True)
            row.session = t["session"]
            listing.append(row)
        pop = Gtk.Popover(child=Gtk.ScrolledWindow(child=listing, propagate_natural_height=True, max_content_height=460, min_content_width=380,
                                                   hscrollbar_policy=Gtk.PolicyType.NEVER))

        def pick(_box, row):
            pop.popdown()
            self.session = row.session
            self.show()
        listing.connect("row-activated", pick)
        return pop

    def _load(self):
        from .rewind import Rewind
        self.wrong = ""
        if not self.session:
            return None, []
        try:
            rw = Rewind.load(self.session)
            return rw, W.gather(rw)
        except (OSError, ValueError, LookupError) as e:
            self.wrong = getattr(e, "strerror", None) or "The restore point of this task could not be read."
            return None, []

    def show(self):
        self.rw, self.changes = self._load()
        task = next((t for t in self.tasks if t["session"] == self.session), None)
        self.title.set_subtitle(f"{task['goal'] or 'A task'} · {W.ago(task['t'])}"[:90] if task else "")
        self.all.set_visible(any(not c.later and not c.lost for c in self.changes))
        if not self.changes:
            self.scroll.set_child(Adw.StatusPage(icon_name="object-select-symbolic", title="Nothing to show" if self.rw is None else "Everything is as it was",
                                                 description=GLib.markup_escape_text(self.wrong) or "Here you see what a task changed in your files, and can put each change back." if self.rw is None
                                                 else "What this task changed was put back, or changed again since."))
            return
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_top=18, margin_bottom=28, margin_start=16, margin_end=16)
        box.append(Gtk.Label(label=W.tell(self.changes), xalign=0, wrap=True, css_classes=["title-3"]))
        listing = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        groups, self.rows, self.put = W.together(self.changes), [], set()
        for g in groups[:300]:
            listing.append(self._row(g[0]) if len(g) == 1 else self._group(g))
        box.append(listing)
        if len(groups) > 300:
            box.append(Gtk.Label(label=f"and {len(groups) - 300:,} more", css_classes=["dim-label"]))
        self.scroll.set_child(Adw.Clamp(child=box, maximum_size=860))
        rows, few = [r for r in self.rows if hasattr(r, "box")], len(groups) <= 3
        threading.Thread(target=self._work, args=(rows, few), daemon=True).start()

    def _work(self, rows, few):
        """The differences are worked out beside the window, so that a long file does not hold it."""
        for i, r in enumerate(rows):
            d = W.difference(r.change)
            GLib.idle_add(self._ready, r, d, few or i == 0, W.pieces(r.change))

    def _ready(self, row, d: W.Difference, wide: bool, some: list = ()):
        dark = Adw.StyleManager.get_default().get_dark()
        if some:
            fill_pieces(row.box, some, dark, lambda p: self._one_back(row, p))
        else:
            fill(row.box, d, dark)
        row.count.set_label(_unit(row.change, d))
        empty = not (d.lines or d.pictures or d.note)
        row.set_enable_expansion(not empty)
        row.set_expanded(wide and bool(d.lines or d.pictures))
        return False

    def _group(self, some: list[W.Change]) -> Adw.ExpanderRow:
        """Many files that went the same way: one row, with each of them inside."""
        c = some[0]
        words = W.tell(some)[2:-1]
        row = Adw.ExpanderRow(title=GLib.markup_escape_text(words[:1].upper() + words[1:]), title_lines=2, subtitle_lines=1,
                              subtitle=GLib.markup_escape_text((f"From {c.from_where} · " if c.was else f"{c.where} · ") + ", ".join(x.name for x in some[:8])))
        row.add_prefix(Gtk.Image(icon_name=ICONS[c.kind], valign=Gtk.Align.CENTER, css_classes=["kind", c.kind]))
        inside = []
        for x in some[:300]:
            one = Adw.ActionRow(title=GLib.markup_escape_text(x.name), title_lines=1, subtitle="changed again since" if x.later else "")
            one.change = x
            one.add_suffix(self._button(one, flat=True))
            row.add_row(one)
            inside.append(one)
        rest = [x for x in some[300:] if not x.later and not x.lost]         # no rows for them, but the button means them too
        if len(some) > 300:
            row.add_row(Adw.ActionRow(title=f"and {len(some) - 300:,} more"))
        self.rows += inside
        every = Gtk.Button(label="Put all back", valign=Gtk.Align.CENTER, tooltip_text="These files as they were before the task")
        every.connect("clicked", lambda *_: self._back([one for one in inside if one.back.get_sensitive()], every, rest))
        row.add_suffix(every)
        return row

    def _button(self, row, flat: bool = False) -> Gtk.Button:
        c = row.change
        row.back = back = Gtk.Button(label="Put back", valign=Gtk.Align.CENTER, sensitive=not c.later and not c.lost, css_classes=["flat"] if flat else [],
                                     tooltip_text="You changed it after the task, so it stays as it is" if c.later else
                                     "It was too large to be saved before the task" if c.lost else "Only this one, as it was before the task")
        back.reset_relation(Gtk.AccessibleRelation.LABELLED_BY)          # a screen reader says which file, not five times "Put back"
        back.update_property([Gtk.AccessibleProperty.LABEL], [f"Put back {row.change.name}"])
        back.connect("clicked", lambda *_: self._back([row], back))
        return back

    def _row(self, c: W.Change) -> Adw.ExpanderRow:
        words = {"moved": f"Moved from {c.from_where} to {c.where}", "renamed": f"Renamed, it was {shown(W.os.path.basename(c.was))} · {c.where}"}.get(
            c.kind, f"{LABELS[c.kind]} · {c.where}" + (f" · {W._many(c.inside, 'file')} in it" if c.inside else ""))
        row = Adw.ExpanderRow(title=GLib.markup_escape_text(c.name), subtitle=GLib.markup_escape_text(words + (" · changed again since" if c.later else "")), title_lines=1, subtitle_lines=2)
        row.change = c
        icon = Gtk.Image(icon_name=ICONS[c.kind] if not c.folder else "folder-symbolic", valign=Gtk.Align.CENTER, css_classes=["kind", c.kind])
        row.add_prefix(icon)
        row.count = Gtk.Label(css_classes=["count"], valign=Gtk.Align.CENTER)
        row.add_suffix(row.count)
        if c.now is not None:
            see = Gtk.Button(icon_name="document-open-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Open it", css_classes=["flat"])
            see.update_property([Gtk.AccessibleProperty.LABEL], [f"Open {c.name}"])
            see.connect("clicked", lambda *_: Gtk.FileLauncher(file=Gio.File.new_for_path(str(c.now))).launch(self.win, None, None))
            row.add_suffix(see)
        row.add_suffix(self._button(row))
        row.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, css_classes=["diff"])
        row.add_row(Gtk.ListBoxRow(child=row.box, activatable=False, selectable=False))
        self.rows.append(row)
        return row

    def _tell(self, text: str):
        """At once: messages would otherwise wait for each other, five seconds each."""
        if self.toast is not None:
            self.toast.dismiss()
        self.toast = Adw.Toast(title=GLib.markup_escape_text(text[:1].upper() + text[1:] if text.startswith(("left ", "could not")) else text))
        self.toasts.add_toast(self.toast)

    def _back(self, rows: list, button, more: list[W.Change] = ()):
        """These changes back, with one message for all of them. button: the one that was pressed. more: those that have no row."""
        some = [*(r.change for r in rows), *more]
        if not some:
            return
        try:
            done = W.put_back(self.rw, some, self.changes)
        except OSError as e:
            self._tell(e.strerror or "That could not be put back.")
            return
        stayed = [x for c in some if (x := W.stayed(c, done))]
        for r in rows:
            r.back.set_sensitive(False)
            if W.stayed(r.change, done):
                continue
            if hasattr(r, "box"):
                r.set_expanded(False)
            r.add_css_class("back")
            r.back.set_label("Put back ✓")
            r.set_subtitle("As it was before the task")
        button.set_sensitive(False)
        if not stayed:
            button.set_label("Put back ✓")
        text = f"{some[0].name} is as it was before" if len(some) == 1 else f"{len(some):,} files are as they were before"
        self._tell((f"{len(stayed):,} of {len(some):,} stayed: " if len(some) > 1 else "") + stayed[0] if stayed else text)
        self.put.update(id(c) for c in some if not W.stayed(c, done))
        self.all.set_visible(any(not c.later and not c.lost and id(c) not in self.put for c in self.changes))

    def _one_back(self, row, p):
        """One change inside a file. What is left of the file is read again: the lines may have moved."""
        if not row.back.get_sensitive():             # the whole file went back in the meantime
            return
        c = row.change
        if why := W.take_back(self.rw, c, p):
            self._tell(why)
            return
        where = p.where if p.where[:4] in ("line", "afte") else f"{p.where} in {c.name}"
        self._tell(f"Taken back: {where}" + (". Close and open the file again to see it" if W.open_in_office(c) else ""))
        if c.before.read_bytes() == c.now.read_bytes() or not (d := W.difference(c)).lines and not d.note:
            row.back.set_sensitive(False)
            row.back.set_label("Put back ✓")
            row.set_subtitle("As it was before the task")
            row.set_expanded(False)
            row.add_css_class("back")
            self.put.add(id(c))
            self.all.set_visible(any(not x.later and not x.lost and id(x) not in self.put for x in self.changes))
            return
        self._ready(row, d, True, W.pieces(c))

    def _all_back(self, *_):
        try:
            done = self.rw.restore(0)
        except OSError as e:
            self._tell(e.strerror or "That could not be put back.")
            return
        bad = [x for x in done if x.startswith(("could not", "left "))]
        self._tell(f"{len(bad)} stayed as they are: {bad[0]}" if bad else "Everything is as it was before the task")
        self.show()


def changes_window(session: str | None = None) -> int:
    return _app(lambda app: Changes(app, session).win)
