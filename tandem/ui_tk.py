"""OpenView's windows on Windows, drawn with Tk, which comes with Python: the first start, settings, a model service, the phone code, what
changed, and a small notice. Each runs in its own process, like the windows on Linux (ui.py) and on the Mac (ui_mac.py)."""
from __future__ import annotations

import contextlib
import queue
import shutil
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from . import app as A

GREY = "#666666"


# ---------- parts ----------
def window(title: str) -> tk.Tk:
    if sys.platform == "win32":
        import ctypes

        from . import win32  # noqa: F401  it tells Windows that OpenView draws sharp letters itself, which has to come before the first window
        with contextlib.suppress(OSError, AttributeError):
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MFaiqKhan.OpenView")      # its own place in the task bar, not Python's
    w = tk.Tk()
    w.title(title)
    with contextlib.suppress(tk.TclError):
        w.iconbitmap(default=str(A.ICONS / "openview.ico"))
    w.px = lambda n: round(n * w.winfo_fpixels("1i") / 96)
    w.jobs = queue.Queue()              # Tk may only be touched by the thread that made it

    def work():
        with contextlib.suppress(queue.Empty):
            while True:
                w.jobs.get_nowait()()
        w.after(60, work)
    work()
    w.later = lambda fn, *a: w.jobs.put(lambda: fn(*a))
    return w


def centre(w: tk.Tk):
    w.update_idletasks()
    x, y = (w.winfo_screenwidth() - w.winfo_reqwidth()) // 2, (w.winfo_screenheight() - w.winfo_reqheight()) // 3
    w.geometry(f"+{max(0, x)}+{max(0, y)}")
    w.resizable(False, False)
    w.lift()
    w.focus_force()


def words(parent, text="", small=False, bold=False, width=430):
    w = parent.winfo_toplevel()
    lb = ttk.Label(parent, text=text, wraplength=w.px(width), justify="left", foreground=GREY if small else "")
    if bold:
        lb.configure(font=("Segoe UI", 12, "bold"))
    return lb


class Choice(ttk.Combobox):
    """A list of (value, words)."""

    def __init__(self, parent, choices, now, fn=None):
        super().__init__(parent, state="readonly", width=46)
        self.fill(choices, now)
        self.bind("<<ComboboxSelected>>", lambda _e: (self.selection_clear(), fn and fn()))
        self.bind("<MouseWheel>", lambda _e: "break")               # scrolling past it must not change it

    def fill(self, choices, now):
        self.choices = list(choices)
        self["values"] = [t for _, t in self.choices]
        self.current(next((i for i, (v, _) in enumerate(self.choices) if v == now), 0))

    @property
    def value(self):
        return self.choices[max(0, self.current())][0]


class Switch(ttk.Checkbutton):
    def __init__(self, parent, text, on, fn=None):
        self.v = tk.BooleanVar(parent, bool(on))
        super().__init__(parent, text=text, variable=self.v, command=fn or (lambda: None))

    value = property(lambda self: bool(self.v.get()), lambda self, on: self.v.set(bool(on)))


def grid(parent, rows):
    """(words, control or None, note or None), one below the other."""
    w = parent.winfo_toplevel()
    n = 0
    for head, control, note in rows:
        ttk.Label(parent, text=head).grid(row=n, column=0, sticky="nw", padx=(0, w.px(16)), pady=w.px(5))
        if control is not None:
            control.grid(row=n, column=1, sticky="w", pady=w.px(4))
            n += 1
        if note:
            words(parent, note, small=True).grid(row=n, column=1, sticky="w", pady=(0, w.px(6)))
            n += 1


def row_of(parent, *made):
    """Buttons side by side: (text, what it does)."""
    f = ttk.Frame(parent)
    f.b = []
    for text, fn in made:
        b = ttk.Button(f, text=text, command=fn)
        b.pack(side="left", padx=(0, parent.winfo_toplevel().px(8)))
        f.b.append(b)
    return f


def restart(w, status):
    status.configure(text="OpenView is starting…")

    def run():
        ok = A.restart()
        w.later(lambda: status.configure(text="OpenView is starting." if ok else "The running OpenView did not close."))
    threading.Thread(target=run, daemon=True).start()


# ---------- windows ----------
def own_voices() -> bool:
    """Are OpenView's own voices there, or does the voice of Windows speak?"""
    from .voice import kokoro_there
    return kokoro_there()


def settings_window(run=True):
    from .voice import VOICES
    s, w = A.load(), window("OpenView settings")
    p, c = w.px, {}
    tabs = ttk.Notebook(w)
    status = words(w, small=True, width=560)

    def put():
        for k, x in c.items():
            s[k] = float(x.value) if k == "voice_speed" else x.value
        s["trust_my_words"] = s["access"] == "normal"
        try:
            A.save(s)
            status.configure(text="Saved. It counts from the next start of OpenView." if A.running_pid() else "Saved.")
        except OSError as e:
            status.configure(text=f"Not saved: {e}")

    def page(name):
        f = ttk.Frame(tabs, padding=p(16))
        tabs.add(f, text=name)
        return f

    def choice(f, key, head, choices, note=None, now=None):
        c[key] = Choice(f, choices, s[key] if now is None else now, put)
        return head, c[key], note

    def switch(f, key, text, note=None):
        c[key] = Switch(f, text, s[key], put)
        return "", c[key], note
    f = page("Work")
    grid(f, [
        choice(f, "mode", "Mode", [("drive", "Does the work for you"), ("guide", "Only shows you the next step")]),
        choice(f, "access", "Access", [("careful", "Careful: asks before what cannot be undone"), ("normal", "Normal: does what you said, asks for the rest"),
                                       ("full", "Full: never asks")],
               "Full also covers paying, if your words ask for it.", now=s["access"] or ("normal" if s["trust_my_words"] else "careful")),
        choice(f, "browser", "Browser", [("ask", "Ask me the first time"), ("mine", "My own, with my logins and tabs"), ("separate", "Always a separate, empty one")]),
        switch(f, "hide_open_windows", "Hide what is open", "Programs that are open when OpenView starts stay hidden from the model until you name them."),
        choice(f, "island_theme", "Look", [("auto", "Like Windows"), ("light", "Light"), ("dark", "Dark")]),
        switch(f, "start_at_login", "Start when I sign in")])
    f = page("Model")
    names = lambda: [("", "The one that answered last"), *((n, n) for n in A.service_names())]                                    # noqa: E731
    have = lambda: A.models() + [("none", "None: only commands that need no model")]                                              # noqa: E731
    grid(f, [
        choice(f, "model", "Model", have(), "A cloud model reads the window you work in, window titles and file names.",
               now=s["model"] if s["model"] in ("local", "none") else "cloud"),
        choice(f, "service", "Try first", names()),
        ("", row_of(f, ("Add a model service…", lambda: A.launch("add-service"))), None)])
    f = page("Voice")
    speeds = [("0.9", "Slower"), ("1.05", "Normal"), ("1.2", "Faster"), ("1.35", "Fast")]
    grid(f, [
        choice(f, "mic", "Microphone", [("", "System default"), *((m, m) for m in A.microphones())]),
        choice(f, "listening", "Listening", [("quick", "Quick"), ("exact", "Hears better (646 MB once, 1.5 GB of memory)")], now=A.kind_of(s["listening"])),
        switch(f, "speak", "Speak answers"),
        *([choice(f, "voice", "Voice", list(VOICES.items()))] if own_voices() else [("Voice", words(f, "The voice of Windows"), None)]),
        choice(f, "voice_speed", "Speed", speeds, now=min((v for v, _ in speeds), key=lambda v: abs(float(v) - s["voice_speed"]))),
        ("", row_of(f, ("Hear it", lambda: A.hear(s["voice"], float(c["voice_speed"].value)))), None)])
    f = page("Phone")
    grid(f, [
        switch(f, "phone", "Use OpenView from my phone", "Give tasks and answer questions, over your own Wi-Fi only. Nothing goes through the internet."),
        switch(f, "phone_screen", "The phone may see the screen"),
        ("", row_of(f, ("Show the pairing code…", lambda: A.launch("phone", "--window"))), None)])
    seen = [A.service_names()]

    def look():             # a service was added in its own window
        now = A.service_names()
        if now != seen[0]:
            seen[0], fresh = now, A.load()
            s.update(model=fresh["model"], service=fresh["service"])
            c["model"].fill(have(), s["model"] if s["model"] in ("local", "none") else "cloud")
            c["service"].fill(names(), s["service"])
        w.after(1500, look)
    w.after(1500, look)
    tabs.pack(fill="both", expand=True, padx=p(14), pady=(p(14), p(6)))
    status.pack(anchor="w", padx=p(16))
    foot = row_of(w, ("Start or restart OpenView", lambda: (put(), restart(w, status))), ("Close", w.destroy))
    foot.pack(anchor="e", padx=p(8), pady=p(12))
    centre(w)
    w.parts, w.tabs, w.status = c, tabs, status
    return _run(w) if run else w


def service_window(run=True):
    """Add a model service: pick it, paste the key, read its models, try it, save."""
    from . import providers as pv
    from .cloud import CloudError
    w = window("Add a model service")
    f = ttk.Frame(w, padding=w.px(18))
    f.pack()
    url, key = ttk.Entry(f, width=49), ttk.Entry(f, width=49, show="•")
    hint, status = words(f, small=True), words(f, small=True)
    model, pictures = ttk.Combobox(f, width=46), Switch(f, "Send pictures of the window it works in", False)
    p = lambda: pv.provider(which.value)                                    # noqa: E731
    text = lambda e: e.get().strip() or None                                # noqa: E731
    say = lambda t: status.configure(text=t)                                # noqa: E731

    def fill(names):
        model["values"] = names[:200]
        model.set(names[0] if names else "")
        pictures.value = pv.sees_guess(model.get())

    def changed():
        q = p()
        url.configure(state="normal")
        url.delete(0, "end")
        url.insert(0, q["url"])
        url.configure(state="normal" if q["id"] == "custom" or q.get("local") else "readonly")
        key.configure(state="disabled" if q.get("local") else "normal")
        hint.configure(text="Key: " + q["key_from"] + "." + ("" if q["tested"] else " OpenView has not run tasks through this service yet."))
        fill(q.get("suggest", []))
        say("")
    which = Choice(f, [(i, q["label"]) for i, q in pv.CATALOG.items()], "openrouter", changed)
    model.bind("<<ComboboxSelected>>", lambda _e: setattr(pictures, "value", pv.sees_guess(model.get())))

    def show(names, err):
        say(err or (f"{len(names)} models. Free ones are listed first." if names else "The service listed no models; type the name."))
        if names:
            fill(names)

    def ask():
        say("Asking the service for its models…")
        q, k, u = p(), text(key), text(url)

        def go():
            try:
                w.later(show, pv.fetch_models(q, k, u), "")
            except CloudError as e:
                w.later(show, [], str(e))
        threading.Thread(target=go, daemon=True).start()

    failed = []             # (and why:) what was tried last and did not work: Save once more keeps it all the same

    def keep(what, works, said):
        try:
            r = pv.add(*what[:4], url=what[4])
            A.save({**A.load(), "model": "cloud", **({"service": r["name"]} if works else {})})
        except (CloudError, OSError) as e:
            return say(f"Not saved: {e}")
        say(f"Saved. {said}" + (" You can close this window." if works else ""))

    def tried(what, works, said):
        foot.b[0].configure(state="normal")
        if works:
            return keep(what, works, said)
        failed[:] = [what, said]
        say(f"{said} Not saved. Change something, or press Save again to keep it anyway.")

    def save():
        what = p()["id"], text(key), text(model) or "", pictures.value, text(url)
        if what in failed[:1]:
            return keep(what, False, failed[1])
        try:
            r = pv.entry(*what[:4], url=what[4])
        except CloudError as e:
            return say(str(e))
        foot.b[0].configure(state="disabled")
        say("Asking the model one small question…")
        threading.Thread(target=lambda: w.later(tried, what, *pv.try_out(r)), daemon=True).start()
    changed()
    grid(f, [("Service", which, None), ("Address", url, None), ("API key", key, None), ("", hint, None), ("Model", model, None),
             ("", row_of(f, ("Read its models", ask)), None), ("", pictures, None), ("", status, None)])
    foot = row_of(w, ("Save", save), ("Close", w.destroy))
    foot.pack(anchor="e", padx=w.px(8), pady=(0, w.px(12)))
    centre(w)
    w.parts = {"which": which, "changed": changed, "key": key, "url": url, "model": model, "status": status, "save": foot.b[0]}
    return _run(w) if run else w


def phone_window(new=False, run=True):
    from . import phone as ph
    w = window("Pair your phone with OpenView")
    f = ttk.Frame(w, padding=w.px(20))
    f.pack()
    ip, folder = ph.lan_address(), Path(tempfile.mkdtemp(prefix="openview-pair-"))
    fp, view = ph.certificate(ip), ttk.Label(f)

    def show(again):
        w.code = tk.PhotoImage(master=w, file=str(ph.qr_png(ph.link(ph.pairing(new=again), ip), folder / "pair.png", scale=6)))
        view.configure(image=w.code)
    show(new)
    words(f, "Scan this with your phone's camera", bold=True).pack(anchor="w")
    view.pack(pady=w.px(10))
    words(f, f"The phone must be on the same Wi-Fi as this computer ({ip}). If Windows asks whether OpenView may use the network, allow private networks. "
             "The phone will warn that the connection is not private, because the certificate was made on this computer: choose Advanced, then continue. "
             f"Its fingerprint:\n{fp[:47]}…\nThen add the page to your home screen. This code is a key: do not share a picture of it.", small=True).pack(anchor="w")
    row_of(f, ("Done", w.destroy), ("New code (unpairs every phone)", lambda: show(True))).pack(anchor="e", pady=(w.px(14), 0))
    centre(w)
    try:
        return _run(w) if run else w
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def changes_window(session=None, run=True):
    """What the last task did to the user's files, with one button per change to put it back."""
    from . import whatchanged as W
    from .osp import shown
    from .rewind import Rewind
    w = window("What changed")
    tasks = W.tasks()
    session = session or (tasks[0]["session"] if tasks else None)
    try:
        rw = Rewind.load(session) if session else None
        every = W.gather(rw) if rw else []
        head = W.tell(every) if rw else "No task has changed a file yet."
    except OSError as e:
        rw, every, head = None, [], str(e)
    words(w, head, bold=True, width=600).pack(anchor="w", padx=w.px(18), pady=w.px(14))
    if every:
        holder = ttk.Frame(w)
        holder.pack(fill="both", expand=True, padx=(w.px(18), w.px(6)))
        cv = tk.Canvas(holder, highlightthickness=0, width=w.px(620), background=ttk.Style(w).lookup("TFrame", "background") or "SystemButtonFace")
        bar, f = ttk.Scrollbar(holder, command=cv.yview), ttk.Frame(cv)
        cv.create_window(0, 0, window=f, anchor="nw")
        cv.configure(yscrollcommand=bar.set)
        w.back = []
        for ch in every[:60]:
            ttk.Label(f, text=shown(ch.name), font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(w.px(8), 0))
            words(f, W.as_text([ch], colour=False), small=True, width=590).pack(anchor="w")
            r = row_of(f, ("Put back", None))
            r.pack(anchor="w", pady=w.px(3))
            r.b[0].configure(command=lambda c=ch, r=r: (words(r, "\n".join(W.put_back(rw, c, every)), small=True).pack(side="left"), r.b[0].configure(state="disabled")))
            w.back.append(r.b[0])
        if len(every) > 60:
            words(f, f"{len(every) - 60} more: openview changes --text", small=True).pack(anchor="w")
        f.update_idletasks()
        cv.configure(scrollregion=(0, 0, f.winfo_reqwidth(), f.winfo_reqheight()), height=min(f.winfo_reqheight(), w.px(420)))
        cv.pack(side="left", fill="both", expand=True)
        if f.winfo_reqheight() > w.px(420):
            bar.pack(side="right", fill="y")
            w.bind_all("<MouseWheel>", lambda e: cv.yview_scroll(-e.delta // 120, "units"))
    row_of(w, ("Done", w.destroy)).pack(anchor="e", padx=w.px(10), pady=w.px(12))
    centre(w)
    return _run(w) if run else w


def welcome_window(run=True):
    """The first start. 0: go on and start OpenView. 1: closed."""
    w, out = window("Welcome to OpenView"), [1]
    f = ttk.Frame(w, padding=w.px(22))
    f.pack()
    words(f, "Tell your computer what to do. OpenView does it.", bold=True, width=520).pack(anchor="w")
    words(f, "It sees the window it works in, uses the mouse and the keyboard for you, and can undo what it did to your files. "
             "You can stop it at any time: say “stop”, press Stop on its island, or move the mouse.", width=520).pack(anchor="w", pady=(w.px(6), w.px(14)))
    g = ttk.Frame(f)
    g.pack(anchor="w")
    s = A.load()
    brain = words(g, small=True)
    mic = Choice(g, [("", "System default"), *((m, m) for m in A.microphones())], s["mic"])
    login = Switch(g, "Start OpenView when I sign in", s["start_at_login"])
    grid(g, [("1. A model", row_of(g, ("Add a model service…", lambda: A.launch("add-service"))), None), ("", brain, None),
             ("2. Microphone", mic, "Say “OpenView, open Notepad and write hello”. Or type: right-click the island, Type a task."),
             ("3. Start", login, None)])

    def look():
        have = A.service_names()
        brain.configure(text="✓ " + ", ".join(have) if have else
                        "The model is what understands your tasks. Several services have free ones. Without a model only simple commands work, "
                        "like “volume up” or “open Notepad”.")
        foot.b[0].configure(text="Start OpenView" if have else "Start without a model")
        w.after(1000, look)

    def start():
        now = A.load()
        A.save({**now, "welcomed": True, "mic": mic.value, "start_at_login": login.value,
                "model": now["model"] if A.service_names() or now["model"] in ("local", "none") else "none"})
        out[0] = 0
        w.destroy()
    foot = row_of(f, ("Start OpenView", start), ("Not now", w.destroy))
    foot.pack(anchor="e", pady=(w.px(16), 0))
    look()
    centre(w)
    w.out, w.parts = out, {"start": foot.b[0], "brain": brain, "mic": mic, "login": login}
    if not run:
        return w
    _run(w)
    return out[0]


def notice(text: str, seconds=9.0, run=True):
    """A few words in the corner that go away by themselves."""
    w = window("OpenView")
    w.overrideredirect(True)
    w.attributes("-topmost", True)
    lb = tk.Label(w, text=text, wraplength=w.px(320), justify="left", bg="#202124", fg="white", font=("Segoe UI", 10), padx=w.px(16), pady=w.px(12))
    lb.pack()
    for x in (w, lb):
        x.bind("<Button-1>", lambda _e: w.destroy())
    w.update_idletasks()
    w.geometry(f"+{w.winfo_screenwidth() - w.winfo_reqwidth() - w.px(16)}+{w.winfo_screenheight() - w.winfo_reqheight() - w.px(64)}")
    w.after(int(seconds * 1000), w.destroy)
    return _run(w) if run else w


def _run(w) -> int:
    w.mainloop()
    return 0
