"""OpenView's windows in GTK 4 and libadwaita: first-start welcome, settings, adding a model service, pairing a phone.

Each window runs in its own process (the island is GTK 3 and both cannot share one). Settings are saved the moment
they change; a running OpenView picks them up after "Restart OpenView".
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import app as A  # noqa: E402
from .speech import kind_of  # noqa: E402

MODES = [("drive", "Does the work for you"), ("guide", "Only shows you the next step")]
BROWSERS = [("ask", "Ask me the first time"), ("mine", "My own browser, with my logins and tabs"), ("separate", "Always a separate, empty browser")]
SPEEDS = [(0.9, "Slower"), (1.05, "Normal"), (1.2, "Faster"), (1.35, "Fast")]
LISTEN = [("quick", "Quick (131 MB once)"), ("exact", "Hears better (646 MB once, needs 1.5 GB of memory)")]
MOUSE = [("deliberate", "Deliberate: slow, easy to follow"), ("balanced", "Balanced"), ("fast", "Fast: jumps straight there")]
ECHO = [("auto", "If PipeWire cancels the echo"), ("load", "Switch echo cancellation on"), ("off", "Off: muted while it speaks")]
ACCESS = [("careful", "Careful: asks before what cannot be undone"), ("normal", "Normal: does what your words name"),
          ("full", "Full: never asks")]
GROUNDING = [("auto", "Automatic"), ("local", "Only on this computer"), ("verify", "On this computer, and check the model's clicks")]

CSS = b"""
.hero-title { font-size: 26pt; font-weight: 800; }
.choice-card { padding: 14px; border-radius: 14px; }
.tag { font-size: 9pt; padding: 1px 8px; border-radius: 999px; background: alpha(@accent_bg_color, 0.15); color: @accent_color; }
.tag.untested { background: alpha(@warning_bg_color, 0.18); color: @warning_color; }
.heard { font-size: 13pt; font-style: italic; }
.kbd { font-family: monospace; padding: 2px 8px; border-radius: 6px; background: alpha(@view_fg_color, 0.08); }
"""


def _app(build) -> int:
    """An Adw application that shows one window; returns when it closes."""
    GLib.set_prgname(A.APP_ID)
    GLib.set_application_name("OpenView")
    app = Adw.Application(application_id=A.APP_ID + ".Settings", flags=Gio.ApplicationFlags.NON_UNIQUE)

    def activate(a):
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        win = build(a)
        win.set_icon_name(A.APP_ID)
        win.present()
    app.connect("activate", activate)
    return app.run([])


def combo(title, choices, now, subtitle=None, on_change=None):
    row = Adw.ComboRow(title=title, model=Gtk.StringList.new([t for _, t in choices]))
    if subtitle:
        row.set_subtitle(subtitle)
    vals = [v for v, _ in choices]
    try:
        row.set_selected(vals.index(now))
    except ValueError:
        row.set_selected(0)
    row.value = lambda: vals[row.get_selected()] if vals else None
    if on_change:
        row.connect("notify::selected", lambda *_: on_change(row.value()))
    return row


def switch(title, active, subtitle=None, on_change=None):
    row = Adw.SwitchRow(title=title, active=bool(active))
    if subtitle:
        row.set_subtitle(subtitle)
    if on_change:
        row.connect("notify::active", lambda *_: on_change(row.get_active()))
    return row


def button_row(title, icon, on_click, style=None):
    """A row that opens something. A real button inside it, so screen readers (and OpenView itself) can press it:
    GTK 4's button row reacts to clicks but not to the accessibility action."""
    row = Adw.ActionRow(title=title, activatable=True)
    row.add_prefix(Gtk.Image(icon_name=icon))
    btn = Gtk.Button(icon_name="go-next-symbolic", valign=Gtk.Align.CENTER, tooltip_text=title)
    btn.add_css_class("flat")
    btn.update_property([Gtk.AccessibleProperty.LABEL], [title])
    btn.connect("clicked", lambda *_: on_click())
    row.add_suffix(btn)
    row.set_activatable_widget(btn)
    if style:
        row.add_css_class(style)
    return row


def group(title=None, description=None, *rows):
    g = Adw.PreferencesGroup()
    if title:
        g.set_title(title)
    if description:
        g.set_description(description)
    for r in rows:
        g.add(r)
    return g


def page(title, icon, *groups):
    p = Adw.PreferencesPage(title=title, icon_name=icon)
    for g in groups:
        p.add(g)
    return p


def tag(text, untested=False):
    lb = Gtk.Label(label=text, valign=Gtk.Align.CENTER)
    lb.add_css_class("tag")
    if untested:
        lb.add_css_class("untested")
    return lb


# ---------- shared pieces ----------
class MicMeter:
    """Live level of one microphone; keeps the last seconds so a test sentence can be read back."""

    def __init__(self, on_level):
        self.on_level, self.mic, self.buf, self.lock = on_level, None, [], threading.Lock()

    def start(self, source: str | None):
        self.stop()
        from .voice import Mic
        self.mic = mic = Mic(source or None)

        def run():
            import numpy as np
            for x in mic.chunks():
                if not len(x):                     # it broke off and is being opened again
                    continue
                level = min(1.0, float(np.sqrt(np.mean(x ** 2))) * 8)
                with self.lock:
                    self.buf.append(x)
                    del self.buf[:-200]            # about 6 seconds
                GLib.idle_add(self.on_level, level)
        threading.Thread(target=run, daemon=True).start()

    def take(self, seconds: float):
        import numpy as np
        with self.lock:
            self.buf.clear()
        time.sleep(seconds)
        with self.lock:
            return np.concatenate(self.buf) if self.buf else np.zeros(0, np.float32)

    def stop(self):
        if self.mic is not None:
            self.mic.stopped.set()
            if self.mic.proc is not None:
                self.mic.proc.terminate()
            self.mic = None


def hear_once(meter: MicMeter, listening: str, done):
    """Record four seconds and write down what was said (on this computer)."""
    def run():
        try:
            from .speech import shared
            from .voice import transcribe
            audio = meter.take(4.0)
            text, _ = transcribe(shared(listening), audio) if len(audio) > 8000 else ("", 0)
            GLib.idle_add(done, text, None)
        except Exception as e:  # noqa: BLE001
            GLib.idle_add(done, "", str(e))
    threading.Thread(target=run, daemon=True).start()


def local_model_state() -> tuple[bool, str]:
    import json
    import urllib.request
    url = os.environ.get("TANDEM_OLLAMA", "http://127.0.0.1:11436").rstrip("/")
    model = os.environ.get("TANDEM_MODEL", "qwen3.5:4b")
    try:
        names = [m["name"] for m in json.load(urllib.request.urlopen(url + "/api/tags", timeout=2)).get("models", [])]
    except OSError:
        return False, "The model server is not running." if shutil.which("ollama") else "The program Ollama is not installed. It runs models on this computer."
    if model not in names:
        return False, f"The model server runs, but {model} is not downloaded: ollama pull {model}"
    return True, f"Ready: {model}. Nothing leaves this computer."


def firewall_rule() -> list[str] | None:
    """What lets the phone in through this computer's firewall: only from the home network, only to OpenView's port."""
    if not shutil.which("pkexec"):
        return None
    if ufw := shutil.which("ufw") or next((p for p in ("/usr/sbin/ufw", "/usr/bin/ufw") if os.path.exists(p)), None):
        return [ufw, "allow", "from", "192.168.0.0/16", "to", "any", "port", "8765", "proto", "tcp"]
    if fw := shutil.which("firewall-cmd"):
        rule = 'rule family="ipv4" source address="192.168.0.0/16" port port="8765" protocol="tcp" accept'
        return ["sh", "-c", f"{fw} --permanent --add-rich-rule='{rule}' && {fw} --reload"]
    return None


def saved_services() -> list[dict]:
    try:
        from . import cloud
        out = []
        if cloud.read_key():
            s = cloud.service()
            out.append({"name": cloud.main_name(), "model": s.get("model", "deepseek-flash"), "host": cloud.host(s["url"]) if s else "api.deepseek.com",
                        "main": True, "provider": cloud.main_name()})
        for e in cloud.extra_services():
            out.append({"name": e["name"], "model": e["model"], "host": cloud.host(e["url"]), "main": False, "provider": e.get("provider") or e["name"]})
        return out
    except Exception:  # noqa: BLE001
        return []


def tested(provider: str) -> bool:
    from .providers import CATALOG
    return CATALOG.get(provider, {}).get("tested", provider in ("runcomputer", "numes"))


def delete_service(sv: dict):
    from . import cloud
    if sv["main"]:
        cloud.KEY_FILE.unlink(missing_ok=True)
        cloud.settings_file().unlink(missing_ok=True)
    else:
        f = cloud.services_dir() / (sv["name"] + ".json")
        f.unlink(missing_ok=True)
        f.with_suffix(".key").unlink(missing_ok=True)


# ---------- add a model service ----------
def service_dialog(parent, done=None):
    from . import providers as pv
    from .cloud import CloudError
    ids = list(pv.CATALOG)
    d = Adw.Dialog(title="Add a model service", content_width=520)
    tv = Adw.ToolbarView()
    hb = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
    cancel, save = Gtk.Button(label="Cancel"), Gtk.Button(label="Save")
    save.add_css_class("suggested-action")
    hb.pack_start(cancel)
    hb.pack_end(save)
    tv.add_top_bar(hb)
    prov = combo("Service", [(i, pv.CATALOG[i]["label"]) for i in ids], "gemini")
    url = Adw.EntryRow(title="Address")
    key = Adw.PasswordEntryRow(title="API key")
    hint = Adw.ActionRow(subtitle_lines=3)
    hint.add_css_class("property")
    model = Adw.EntryRow(title="Model")
    pick = Gtk.MenuButton(icon_name="view-list-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Read the service's models")
    pick.add_css_class("flat")
    model.add_suffix(pick)
    pop = Gtk.Popover()
    pbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
    search = Gtk.SearchEntry(placeholder_text="Filter")
    lst = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
    lst.add_css_class("boxed-list")
    sc = Gtk.ScrolledWindow(min_content_height=260, min_content_width=340, child=lst)
    pstat = Gtk.Label(xalign=0, wrap=True, max_width_chars=40)
    pstat.add_css_class("dim-label")
    for w in (search, pstat, sc):
        pbox.append(w)
    pop.set_child(pbox)
    pick.set_popover(pop)
    pictures = switch("Send pictures of the window", False, "Only for models that can see. Guessed from the name.")
    toast = Adw.ToastOverlay()
    prefs = Adw.PreferencesPage()
    prefs.add(group(None, None, prov, url, key, hint))
    prefs.add(group("Model", None, model, pictures))
    problem = Gtk.Label(wrap=True, xalign=0, visible=False, margin_top=12, margin_start=18, margin_end=18)
    problem.add_css_class("error")
    tv.add_top_bar(problem)
    toast.set_child(prefs)
    tv.set_content(toast)
    d.set_child(tv)
    names: list[str] = []

    def fill(items):
        while (r := lst.get_first_child()) is not None:
            lst.remove(r)
        q = search.get_text().lower()
        for n in [i for i in items if q in i.lower()][:150]:
            r = Adw.ActionRow(title=n, activatable=True)
            if pv.sees_guess(n):
                r.add_suffix(tag("sees"))
            r.connect("activated", lambda _r, n=n: (model.set_text(n), pop.popdown()))
            lst.append(r)

    def changed(*_):
        p = pv.provider(prov.value())
        url.set_text(p["url"])
        url.set_sensitive(p["id"] == "custom" or bool(p.get("local")))
        key.set_visible(not p.get("local"))
        key.set_title("API key (or leave empty to use `ant auth login`)" if p["kind"] == "anthropic" else "API key")
        hint.set_title(p["label"])
        hint.set_subtitle(("Key: " + p["key_from"] + ". ") + ("Tested with real tasks." if p["tested"] else "Not tried with a real key yet: tell us how it goes."))
        model.set_text((p.get("suggest") or [""])[0])
        names.clear()
        fill([])

    def on_open(*_):
        if not pop.get_visible():
            return
        p = pv.provider(prov.value())
        pstat.set_text("Asking the service for its models…")
        k, u = key.get_text().strip() or None, url.get_text().strip() or None

        def run():
            try:
                got = pv.fetch_models(p, k, u)
                GLib.idle_add(show, got, "")
            except CloudError as e:
                GLib.idle_add(show, p.get("suggest", []), str(e))
        threading.Thread(target=run, daemon=True).start()

    def show(got, err):
        names[:] = got
        pstat.set_text(err or (f"{len(got)} models, free ones first" if got else "No models listed: type the name"))
        fill(names)

    failed = []         # what was tried last and did not work: Save once more keeps it all the same

    def say(words, seconds=6):
        toast.add_toast(Adw.Toast(title=GLib.markup_escape_text(words), timeout=seconds))

    def keep(what):
        try:
            r = pv.add(*what[:4], url=what[4])
        except (CloudError, OSError) as e:
            return say(str(e))
        d.close()
        if done:
            done(r["name"])

    def tried(what, works, said):
        save.set_sensitive(True)
        save.set_label("Save")
        if works:
            return keep(what)
        failed[:] = [what]
        problem.set_text(f"{said} Not saved. Change something, or press Save again to keep it anyway.")
        problem.set_visible(True)

    def on_save(*_):
        what = prov.value(), key.get_text().strip() or None, model.get_text().strip(), pictures.get_active(), url.get_text().strip() or None
        if what in failed:
            return keep(what)
        try:
            r = pv.entry(*what[:4], url=what[4])
        except CloudError as e:
            return say(str(e))
        problem.set_visible(False)
        save.set_sensitive(False)
        save.set_label("Trying it…")
        threading.Thread(target=lambda: GLib.idle_add(lambda got: tried(what, *got) and False, pv.try_out(r)), daemon=True).start()

    prov.connect("notify::selected", changed)
    model.connect("changed", lambda *_: pictures.set_active(pv.sees_guess(model.get_text())))
    pop.connect("notify::visible", on_open)
    search.connect("search-changed", lambda *_: fill(names))
    save.connect("clicked", on_save)
    cancel.connect("clicked", lambda *_: d.close())
    changed()
    d.present(parent)
    return d


# ---------- phone ----------
def phone_dialog(parent):
    from . import phone as ph
    p = ph.pairing()
    ip = ph.lan_address()
    fp = ph.certificate(ip)
    tmp = Path(tempfile.mkdtemp(prefix="openview-pair-"))
    png = ph.qr_png(ph.link(p, ip), tmp / "pair.png", scale=8)
    d = Adw.Dialog(title="Pair your phone", content_width=440)
    tv = Adw.ToolbarView()
    tv.add_top_bar(Adw.HeaderBar())
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin_start=24, margin_end=24, margin_bottom=24)
    pic = Gtk.Picture.new_for_filename(str(png))
    pic.set_size_request(260, 260)
    pic.set_halign(Gtk.Align.CENTER)
    frame = Gtk.Frame(child=pic, halign=Gtk.Align.CENTER)
    frame.add_css_class("card")
    box.append(Gtk.Label(label="Scan this with your phone's camera", css_classes=["title-3"]))
    box.append(frame)
    steps = Gtk.Label(wrap=True, xalign=0, max_width_chars=50, label=(
        f"1. Your phone must be on the same Wi-Fi as this computer ({ip}).\n"
        "2. The phone warns that the connection is not private, because this computer made the certificate. "
        "Choose Advanced, then Continue.\n"
        "3. Add the page to your home screen. It works while OpenView runs with Phone switched on.\n\n"
        f"Fingerprint: {fp[:47]}…\nThis code is a key: do not share a picture of it."))
    steps.add_css_class("dim-label")
    box.append(steps)
    renew = Gtk.Button(label="New code (unpairs every phone)", halign=Gtk.Align.CENTER)
    renew.add_css_class("destructive-action")

    def on_renew(*_):
        ph.qr_png(ph.link(ph.pairing(new=True), ip), png, scale=8)
        pic.set_filename(str(png))
        renew.set_label("New code made")
        renew.set_sensitive(False)
    renew.connect("clicked", on_renew)
    box.append(renew)
    tv.set_content(box)
    d.set_child(tv)
    d.connect("closed", lambda *_: shutil.rmtree(tmp, ignore_errors=True))
    d.present(parent)
    return d


def doctor_dialog(parent):
    d = Adw.Dialog(title="Check this computer", content_width=560, content_height=620)
    tv = Adw.ToolbarView()
    tv.add_top_bar(Adw.HeaderBar())
    prefs = Adw.PreferencesPage()
    g = group(None, "What OpenView needs, and how to fix what is missing.")
    spin = Adw.Spinner()
    g.set_header_suffix(spin)
    prefs.add(g)
    tv.set_content(prefs)
    d.set_child(tv)

    def run():
        from .doctor import checks
        rows = []
        try:
            for name, ok, fix, needed in checks():
                rows.append((name, ok, fix, needed))
                GLib.idle_add(add, name, ok, fix, needed)
        except Exception as e:  # noqa: BLE001
            GLib.idle_add(add, "check", False, str(e), True)
        GLib.idle_add(spin.set_visible, False)

    def add(name, ok, fix, needed):
        r = Adw.ActionRow(title=name, subtitle="" if ok else fix, subtitle_lines=3)
        icon = Gtk.Image(icon_name="object-select-symbolic" if ok else ("dialog-error-symbolic" if needed else "dialog-warning-symbolic"))
        icon.add_css_class("success" if ok else ("error" if needed else "warning"))
        r.add_prefix(icon)
        g.add(r)
    threading.Thread(target=run, daemon=True).start()
    d.present(parent)


# ---------- settings ----------
def memory_row(win, now: str, put):
    """Long memory: the Obsidian vault (any folder) where OpenView keeps one note per task and reads earlier ones."""
    row = Adw.ActionRow(title="Memory vault", subtitle_lines=2)

    def show(path):
        row.set_subtitle(path if path else "Off. Choose your Obsidian vault (or any folder) to keep notes between tasks.")
        off.set_visible(bool(path))

    def choose(*_):
        d = Gtk.FileDialog(title="Choose your Obsidian vault folder", modal=True)
        start = os.path.expanduser(now_[0] or "~")
        if os.path.isdir(start):
            d.set_initial_folder(Gio.File.new_for_path(start))

        def done(dlg, res):
            try:
                f = dlg.select_folder_finish(res)
            except GLib.Error:
                return                       # closed without a choice
            path = f.get_path() if f else ""
            if path:
                home = os.path.expanduser("~")
                now_[0] = "~" + path[len(home):] if path == home or path.startswith(home + os.sep) else path
                put(memory_vault=now_[0])
                show(now_[0])
        d.select_folder(win, None, done)

    def turn_off(*_):
        now_[0] = ""
        put(memory_vault="")
        show("")

    now_ = [now or ""]
    pick = Gtk.Button(label="Choose…", valign=Gtk.Align.CENTER)
    pick.connect("clicked", choose)
    off = Gtk.Button(label="Off", valign=Gtk.Align.CENTER)
    off.connect("clicked", turn_off)
    row.add_suffix(off)
    row.add_suffix(pick)
    show(now_[0])
    return row


def settings_window() -> int:
    s = A.load()

    def build(app):
        win = Adw.ApplicationWindow(application=app, title="OpenView settings", default_width=680, default_height=760)
        toasts = Adw.ToastOverlay()
        tv = Adw.ToolbarView()
        stack = Adw.ViewStack()
        hb = Adw.HeaderBar(title_widget=Adw.ViewSwitcher(stack=stack, policy=Adw.ViewSwitcherPolicy.WIDE))
        tv.add_top_bar(hb)
        meter = MicMeter(lambda v: level.set_value(v))

        def put(**kw):
            s.update(kw)
            A.save(s)
            if A.running_pid() and set(kw) != {"island_theme"}:      # the island's look changes at once
                toasts.add_toast(Adw.Toast(title="Saved. Restart OpenView to use it.", timeout=3))
            refresh_start()

        # general
        general = page("General", "preferences-system-symbolic",
                       group("What it does", None,
                             combo("Mode", MODES, s["mode"], on_change=lambda v: put(mode=v)),
                             combo("Your browser", BROWSERS, s["browser"], on_change=lambda v: put(browser=v)),
                             combo("Mouse speed", MOUSE, s.get("mouse_speed", "fast"),
                                   "How OpenView's pointer moves to what it clicks.", on_change=lambda v: put(mouse_speed=v))),
                       group("Privacy and safety", None,
                             switch("Hide what is open at start", s["hide_open_windows"],
                                    "Programs open when OpenView starts stay hidden from the model until you name them.",
                                    lambda v: put(hide_open_windows=v)),
                             combo("Access", ACCESS, s.get("access") or ("normal" if s["trust_my_words"] else "careful"),
                                   "Full never stops to ask: what your words cover is done (also sudo and paying), what they "
                                   "do not cover is left out and listed at the end.", on_change=lambda v: put(access=v))),
                       group("Long memory", "OpenView writes one Markdown note per task into OpenView/Tasks in this folder, "
                             "and at the start of a task shows the model earlier notes that share its words. Obsidian shows "
                             "and links them; Obsidian itself is not needed.",
                             memory_row(win, s.get("memory_vault", ""), put)),
                       group("Everyday", None,
                             combo("Look of the island", [("auto", "Like the desktop"), ("dark", "Dark"), ("light", "Light")], s.get("island_theme", "auto"),
                                   "Changes at once, also while OpenView runs.", on_change=lambda v: put(island_theme=v)),
                             switch("Start at login", s["start_at_login"], None, lambda v: put(start_at_login=v)),
                             button_row("Check this computer", "system-run-symbolic", lambda: doctor_dialog(win)),
                             button_row("Open the log", "text-x-generic-symbolic",
                                        lambda: Gtk.FileLauncher.new(Gio.File.new_for_path(str(A.LOG))).launch(win, None, None, None)),
                             button_row("Show the welcome again", "go-first-symbolic", lambda: A.launch("welcome"))))
        # model
        model_group = group("Model", "A cloud model reads the window you work in, window titles and file names. "
                                     "If one service refuses or is full, the next one takes over.")
        where = combo("Brain", [("cloud", "A cloud service (faster)"), ("local", "On this computer (private, slower)"),
                                ("none", "None yet: local commands only")],
                      s["model"] if s["model"] in ("local", "none") else "cloud", on_change=lambda v: put(model=v))
        model_group.add(where)
        model_group.add(combo("Finding things by look", GROUNDING, s.get("grounding", "auto"),
                              "For things without a name, like a gear icon. The small model on this computer needs openview eyes --find.",
                              on_change=lambda v: put(grounding=v)))
        first_row = Adw.ComboRow(title="Try first")
        model_group.add(first_row)
        services = group("Saved services")
        services.set_header_suffix(Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Add a model service",
                                              css_classes=["flat"]))
        services.get_header_suffix().connect("clicked", lambda *_: service_dialog(win, lambda n: (put(model="cloud", service=n), draw_services())))
        rows: list = []
        ok, state = local_model_state()
        local_row = Adw.ActionRow(title="On this computer", subtitle=state, subtitle_lines=2)
        local_row.add_prefix(Gtk.Image(icon_name="object-select-symbolic" if ok else "dialog-information-symbolic"))
        if not ok and "not running" in state:
            start = Gtk.Button(label="Start it", valign=Gtk.Align.CENTER)

            def started():
                ok_, state_ = local_model_state()
                local_row.set_subtitle(state_)
                start.set_visible(not ok_ and "not running" in state_)
                return False

            def start_it(*_):
                start.set_sensitive(False)
                subprocess.Popen(["bash", str(Path(__file__).resolve().parent.parent / "scripts/model-server.sh"), "start"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                GLib.timeout_add(2500, started)
                GLib.timeout_add(2600, lambda: start.set_sensitive(True) and False)
            start.connect("clicked", start_it)
            local_row.add_suffix(start)

        def draw_services():
            for r in rows:
                services.remove(r)
            rows.clear()
            svs = saved_services()
            order = [""] + [x["name"] for x in svs]
            first_row.set_model(Gtk.StringList.new(["The one that answered last"] + [x["name"] for x in svs]))
            first_row.set_selected(order.index(s.get("service", "")) if s.get("service", "") in order else 0)
            first_row.order = order
            for i, sv in enumerate(svs, 1):
                r = Adw.ActionRow(title=f"{i}. {sv['name']}", subtitle=f"{sv['model']} · {sv['host']}")
                if not tested(sv["provider"]):
                    r.add_suffix(tag("not tried yet", untested=True))
                b = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Delete this service and its key")
                b.add_css_class("flat")
                b.connect("clicked", lambda _b, sv=sv: confirm_delete(sv))
                r.add_suffix(b)
                services.add(r)
                rows.append(r)
            if not svs:
                r = Adw.ActionRow(title="No cloud service yet", subtitle="Add one with the + button: Claude, Gemini, OpenAI, OpenRouter and more.")
                services.add(r)
                rows.append(r)
            add_row = button_row("Add a model service", "list-add-symbolic",
                                 lambda: service_dialog(win, lambda n: (put(model="cloud", service=n), draw_services())))
            services.add(add_row)
            rows.append(add_row)
        first_row.connect("notify::selected", lambda *_: put(service=first_row.order[first_row.get_selected()])
                          if getattr(first_row, "order", None) and first_row.get_selected() < len(first_row.order) else None)

        def confirm_delete(sv):
            a = Adw.AlertDialog(heading=f"Delete {sv['name']}?", body="Its key is deleted from this computer.")
            a.add_response("cancel", "Cancel")
            a.add_response("delete", "Delete")
            a.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
            a.connect("response", lambda _a, r: (delete_service(sv), draw_services()) if r == "delete" else None)
            a.present(win)
        draw_services()
        models = page("Model", "network-server-symbolic", model_group, services, group("Private", None, local_row))
        # voice
        from .voice import VOICES
        voice = combo("Voice", list(VOICES.items()), s.get("voice", "af_heart"), on_change=lambda v: put(voice=v))
        speed = combo("Speaking speed", SPEEDS, min((v for v, _ in SPEEDS), key=lambda v: abs(v - float(s.get("voice_speed", 1.05)))),
                      on_change=lambda v: put(voice_speed=v))
        mics = [("", "System default")] + [(m, m) for m in A.microphones()]
        mic = combo("Microphone", mics, s["mic"], on_change=lambda v: (put(mic=v), meter.start(v)))
        level = Gtk.LevelBar(min_value=0, max_value=1, valign=Gtk.Align.CENTER, hexpand=True, width_request=200)
        level_row = Adw.ActionRow(title="Level", subtitle="Speak: the bar should move")
        level_row.add_suffix(level)
        heard = Adw.ActionRow(title="Say something to test", subtitle="Press Test, then speak for four seconds")
        test = Gtk.Button(label="Test", valign=Gtk.Align.CENTER)

        def on_test(*_):
            test.set_sensitive(False)
            heard.set_subtitle("Listening…")
            hear_once(meter, kind_of(s["listening"]), lambda t, e: (heard.set_subtitle(
                f"Error: {e}" if e else (f"I heard: “{t}”" if t else "I heard nothing. Is the right microphone chosen?")), test.set_sensitive(True)))
        test.connect("clicked", on_test)
        heard.add_suffix(test)
        voice_page = page("Voice", "audio-input-microphone-symbolic",
                          group("Speaking", None, switch("Speak answers", s["speak"], None, lambda v: put(speak=v)), voice, speed,
                                button_row("Hear it", "audio-speakers-symbolic",
                                           lambda: A.hear(voice.value(), float(speed.value())))),
                          group("Listening", "Your speech is turned into words on this computer.", mic, level_row, heard,
                                combo("Listening", LISTEN, kind_of(s["listening"]), on_change=lambda v: put(listening=v)),
                                combo("Talk over OpenView", ECHO, s.get("echo_cancel", "auto"),
                                      "With echo cancellation the microphone stays open while OpenView speaks, so “stop” works at once.",
                                      on_change=lambda v: put(echo_cancel=v))))
        # phone
        fw = Adw.ActionRow(title="Phone cannot connect?", subtitle_lines=3,
                           subtitle="This computer's firewall may stop it. Allow it once, for your own network only. Your system asks for your password." if firewall_rule() else
                           "Phone and computer must be in the same Wi-Fi.")
        if firewall_rule():
            allow = Gtk.Button(label="Allow it", valign=Gtk.Align.CENTER)

            def allow_it(*_):
                def run():
                    done_ = subprocess.run(["pkexec", *firewall_rule()], capture_output=True, text=True).returncode == 0
                    GLib.idle_add(lambda: fw.set_subtitle("Allowed. Try your phone again." if done_ else "Not changed.") and False)
                threading.Thread(target=run, daemon=True).start()
            allow.connect("clicked", allow_it)
            fw.add_suffix(allow)
        phone_page = page("Phone", "phone-symbolic",
                          group("Phone", "Give tasks, watch the screen, answer questions and stop OpenView from your phone, over your own Wi-Fi only.",
                                switch("Phone", s["phone"], None, lambda v: put(phone=v)),
                                switch("Phone sees the screen", s["phone_screen"], "Windows hidden from the model stay hidden there too.",
                                       lambda v: put(phone_screen=v)),
                                button_row("Show the pairing code", "view-grid-symbolic", lambda: phone_dialog(win))),
                          group(None, None, fw))
        for p, name in ((general, "general"), (models, "model"), (voice_page, "voice"), (phone_page, "phone")):
            stack.add_titled_with_icon(p, name, p.get_title(), p.get_icon_name())
        stack.connect("notify::visible-child-name", lambda *_: meter.start(s["mic"]) if stack.get_visible_child_name() == "voice" else meter.stop())
        # bottom bar: start or restart
        bar = Gtk.Box(spacing=12, margin_start=16, margin_end=16, margin_top=10, margin_bottom=10)
        state_lb = Gtk.Label(xalign=0, hexpand=True)
        state_lb.add_css_class("dim-label")
        go = Gtk.Button()
        go.add_css_class("suggested-action")
        go.add_css_class("pill")
        bar.append(state_lb)
        bar.append(go)
        tv.add_bottom_bar(bar)

        def refresh_start():
            on = A.running_pid() is not None
            state_lb.set_text("OpenView is running" if on else "OpenView is not running")
            go.set_label("Restart OpenView" if on else "Start OpenView")
            return True

        def on_go(*_):
            go.set_sensitive(False)
            state_lb.set_text("Starting…")

            def run():
                A.restart()
                GLib.idle_add(lambda: (go.set_sensitive(True), refresh_start()))
            threading.Thread(target=run, daemon=True).start()
        go.connect("clicked", on_go)
        refresh_start()
        GLib.timeout_add_seconds(3, refresh_start)
        if os.environ.get("OPENVIEW_UI_PAGE") in ("general", "model", "voice", "phone"):
            stack.set_visible_child_name(os.environ["OPENVIEW_UI_PAGE"])
        toasts.set_child(stack)
        tv.set_content(toasts)
        win.set_content(tv)
        win.connect("close-request", lambda *_: (meter.stop(), False)[1])
        return win
    return _app(build)


def service_window() -> int:
    def build(app):
        win = Adw.ApplicationWindow(application=app, title="OpenView", default_width=560, default_height=540)
        win.set_content(Adw.StatusPage(icon_name=A.APP_ID, title="Model services"))
        GLib.idle_add(lambda: service_dialog(win, lambda n: win.close()).connect("closed", lambda *_: win.close()) and False)
        return win
    return _app(build)


def phone_window() -> int:
    def build(app):
        win = Adw.ApplicationWindow(application=app, title="OpenView", default_width=520, default_height=760)
        win.set_content(Adw.StatusPage(icon_name=A.APP_ID, title="Phone"))
        GLib.idle_add(lambda: phone_dialog(win).connect("closed", lambda *_: win.close()) and False)
        return win
    return _app(build)


# ---------- welcome (first start) ----------
def welcome_window() -> int:
    s = A.load()
    result = {"start": False}

    def build(app):
        win = Adw.ApplicationWindow(application=app, title="Welcome to OpenView", default_width=640, default_height=720)
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        tv.add_top_bar(hb)
        stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT, transition_duration=260)
        meter = MicMeter(lambda v: level.set_value(v))
        pages = []

        def add_page(name, icon, title, desc, child=None):
            sp = Adw.StatusPage(title=title, description=desc)
            if icon:
                sp.set_icon_name(icon)
            if child is not None:
                clamp = Adw.Clamp(maximum_size=520, child=child)
                sp.set_child(clamp)
            stack.add_named(sp, name)
            pages.append(name)

        # 1 hello
        feats = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        for icon, t, sub in (("audio-input-microphone-symbolic", "Speak or type", "Say “OpenView, …” and what you need."),
                             ("view-reveal-symbolic", "Watch it work", "It clicks and types on your own screen. Move the mouse to take over."),
                             ("security-high-symbolic", "Asks first", "Paying, sending, deleting: it asks before it does."),
                             ("edit-undo-symbolic", "Undo", "Say “undo that” and changed files come back.")):
            r = Adw.ActionRow(title=t, subtitle=sub)
            r.add_prefix(Gtk.Image(icon_name=icon, pixel_size=24))
            feats.append(r)
        add_page("hello", A.APP_ID, "Welcome to OpenView", "Tell your computer what to do. It does it while you watch.", feats)

        # 2 brain
        brain = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        ok, state = local_model_state()
        cloud_rb = Gtk.CheckButton()
        local_rb = Gtk.CheckButton(group=cloud_rb)
        lst = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        svs = saved_services()
        r1 = Adw.ActionRow(title="A cloud service", activatable_widget=cloud_rb, subtitle_lines=3,
                           subtitle=("Saved: " + ", ".join(x["name"] for x in svs) + ". ") if svs else "Faster and smarter. Claude, Gemini, OpenAI, OpenRouter and more. "
                           "The window you work in is sent to the service.")
        r1.add_prefix(cloud_rb)
        r2 = Adw.ActionRow(title="On this computer", subtitle=state, activatable_widget=local_rb, subtitle_lines=3)
        r2.add_prefix(local_rb)
        none_rb = Gtk.CheckButton(group=cloud_rb)
        r3 = Adw.ActionRow(title="Skip for now (local commands only)", activatable_widget=none_rb, subtitle_lines=3,
                           subtitle="No key needed. Try “scroll down”, “show numbers”, “click 3” or “show me the Save button”. "
                                    "Nothing leaves this computer. Add a model later in Settings.")
        r3.add_prefix(none_rb)
        lst.append(r1)
        lst.append(r2)
        lst.append(r3)
        (none_rb if s["model"] == "none" else local_rb if s["model"] == "local" or not svs and ok else
         cloud_rb if svs else none_rb).set_active(True)
        addb = Gtk.Button(label="Add a cloud service…", halign=Gtk.Align.CENTER)
        addb.add_css_class("pill")

        def added(name):
            s.update(model="cloud", service=name)
            cloud_rb.set_active(True)
            r1.set_subtitle("Saved: " + ", ".join(x["name"] for x in saved_services()) + ".")
        addb.connect("clicked", lambda *_: service_dialog(win, added))
        brain.append(lst)
        brain.append(addb)
        add_page("brain", "network-server-symbolic", "Pick its brain", "You can change this any time in settings.", brain)

        # 3 microphone
        micbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        ml = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        mics = [("", "System default")] + [(m, m) for m in A.microphones()]
        mic = combo("Microphone", mics, s["mic"], on_change=lambda v: (s.update(mic=v), meter.start(v)))
        level = Gtk.LevelBar(min_value=0, max_value=1, valign=Gtk.Align.CENTER, hexpand=True, width_request=220)
        lr = Adw.ActionRow(title="Level")
        lr.add_suffix(level)
        listen = combo("Listening", LISTEN, kind_of(s["listening"]), on_change=lambda v: s.update(listening=v))
        for r in (mic, lr, listen):
            ml.append(r)
        heard = Gtk.Label(label="Press the button and say: “OpenView, open the browser”", wrap=True, justify=Gtk.Justification.CENTER)
        heard.add_css_class("heard")
        tb = Gtk.Button(label="Test my voice", halign=Gtk.Align.CENTER)
        tb.add_css_class("pill")
        tb.add_css_class("suggested-action")

        def on_test(*_):
            tb.set_sensitive(False)
            heard.set_label("Listening for four seconds…")
            hear_once(meter, kind_of(s["listening"]), lambda t, e: (heard.set_label(
                f"Error: {e}" if e else (f"I heard: “{t}”" if t else "I heard nothing. Try another microphone.")), tb.set_sensitive(True)))
        tb.connect("clicked", on_test)
        for w in (ml, tb, heard):
            micbox.append(w)
        add_page("mic", "audio-input-microphone-symbolic", "Test your microphone", "Speech is turned into words on this computer.", micbox)

        # 4 voice
        from .voice import VOICES
        vl = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        voice = combo("Voice", list(VOICES.items()), s.get("voice", "af_heart"), on_change=lambda v: s.update(voice=v))
        speed = combo("Speaking speed", SPEEDS, 1.05, on_change=lambda v: s.update(voice_speed=v))
        speak = switch("Speak answers", s["speak"], None, lambda v: s.update(speak=v))
        for r in (speak, voice, speed):
            vl.append(r)
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        hearb = Gtk.Button(label="Hear it", halign=Gtk.Align.CENTER)
        hearb.add_css_class("pill")
        hearb.connect("clicked", lambda *_: A.hear(voice.value(), float(speed.value())))
        vbox.append(vl)
        vbox.append(hearb)
        add_page("voice", "audio-speakers-symbolic", "Choose its voice", "The voice is made on this computer too.", vbox)

        # 5 ready
        rbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        tips = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        for t, sub in (("“OpenView, open Chrome and find flights to Lisbon”", "Start any task with its name"),
                       ("“Stop”", "or press Meta+Shift+Esc. Moving the mouse or typing only pauses it"),
                       ("Drag the island anywhere", "Meta+Shift+Enter answers Do it, Meta+Shift+Backspace Cancel"),
                       ("Type instead of talking", "Point at the island and press ⌨, or right-click it: Type a task"),
                       ("“Undo that”", "puts changed files back")):
            tips.append(Adw.ActionRow(title=t, subtitle=sub))
        opts = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        login = switch("Start at login", s["start_at_login"], None, lambda v: s.update(start_at_login=v))
        phone = switch("Use it from my phone", s["phone"], "Pair later in settings, Phone", lambda v: s.update(phone=v))
        opts.append(login)
        opts.append(phone)
        for w in (tips, opts):
            rbox.append(w)
        add_page("ready", None, "You’re ready", "OpenView lives in the island at the top of your screen.", rbox)

        # navigation
        nav = Gtk.Box(spacing=12, margin_start=18, margin_end=18, margin_top=10, margin_bottom=14)
        back = Gtk.Button(label="Back")
        dots = Gtk.Label(hexpand=True)
        dots.add_css_class("dim-label")
        nxt = Gtk.Button(label="Next")
        nxt.add_css_class("suggested-action")
        nxt.add_css_class("pill")
        for w in (back, dots, nxt):
            nav.append(w)
        skip = Gtk.Button(label="Skip")
        skip.add_css_class("flat")
        hb.pack_start(skip)

        def show(i):
            stack.set_visible_child_name(pages[i])
            back.set_visible(i > 0)
            nxt.set_label("Start OpenView" if i == len(pages) - 1 else "Next")
            dots.set_label("  ".join("●" if j == i else "○" for j in range(len(pages))))
            if pages[i] == "mic":
                meter.start(s["mic"])
            else:
                meter.stop()

        def finish(start: bool):
            s["model"] = "local" if local_rb.get_active() else "none" if none_rb.get_active() else "cloud"
            s["welcomed"] = True
            A.save(s)
            result["start"] = start
            meter.stop()
            win.close()

        def on_next(*_):
            i = pages.index(stack.get_visible_child_name())
            if i == len(pages) - 1:
                finish(True)
            else:
                show(i + 1)
        back.connect("clicked", lambda *_: show(pages.index(stack.get_visible_child_name()) - 1))
        nxt.connect("clicked", on_next)
        skip.connect("clicked", lambda *_: finish(True))
        win.connect("close-request", lambda *_: (meter.stop(), False)[1])
        tv.set_content(stack)
        tv.add_bottom_bar(nav)
        win.set_content(tv)
        want = os.environ.get("OPENVIEW_UI_PAGE", "")          # for screenshots in tests
        show(pages.index(want) if want in pages else 0)
        return win
    _app(build)
    return 0 if result["start"] else 1
