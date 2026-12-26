"""OpenView's windows on the Mac, drawn with the system's own controls: settings, a model service, the phone code, what changed, and the
first start with the permissions macOS asks for. Each runs in its own process, like the other windows (ui.py)."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import AppKit as K
import objc
from Foundation import NSObject, NSOperationQueue

from . import app as A
from .mac_lazy import guard

guard()

GAP, WIDE = 12, 330
PANES = {"Accessibility": "Privacy_Accessibility", "Screen & System Audio Recording": "Privacy_ScreenCapture", "Microphone": "Privacy_Microphone"}
WHY = {"Accessibility": "To read buttons and fields, and to click and type for you.",
       "Screen & System Audio Recording": "To see the window it works in.", "Microphone": "To hear you. Typed tasks work without it."}
_keep: list = []            # Cocoa does not hold on to what a button calls


class _Act(NSObject):
    def do_(self, sender):
        self.fn()

    def windowWillClose_(self, note):
        self.fn()

    def applicationShouldTerminateAfterLastWindowClosed_(self, app):
        return True


def _act(fn) -> _Act:
    a = _Act.alloc().init()
    a.fn = fn
    _keep.append(a)
    return a


def close():
    """As the red button does, so that what a window has to clean up is cleaned up."""
    if (w := K.NSApplication.sharedApplication().keyWindow()) is not None:
        w.performClose_(None)


def later(fn, *args):
    """From another thread: do it on the window's own."""
    NSOperationQueue.mainQueue().addOperationWithBlock_(lambda: fn(*args))


# ---------- controls ----------
def text(words: str, small=False, bold=False, width=WIDE):
    t = K.NSTextField.wrappingLabelWithString_(words)
    t.setFont_(K.NSFont.systemFontOfSize_(11) if small else K.NSFont.boldSystemFontOfSize_(13) if bold else K.NSFont.systemFontOfSize_(13))
    if small:
        t.setTextColor_(K.NSColor.secondaryLabelColor())
    t.setPreferredMaxLayoutWidth_(width)
    return t


def button(title: str, fn, main=False):
    b = K.NSButton.buttonWithTitle_target_action_(title, a := _act(fn), "do:")
    _keep.append(a)
    if main:
        b.setKeyEquivalent_("\r")
    return b


class Choice:
    """A pop-up list of (value, words)."""

    def __init__(self, choices, now, fn=None):
        self.values = [v for v, _ in choices]
        self.view = K.NSPopUpButton.alloc().initWithFrame_pullsDown_(((0, 0), (WIDE, 26)), False)
        for _, words in choices:              # not addItemWithTitle: it drops an entry with the same words
            self.view.menu().addItemWithTitle_action_keyEquivalent_(words, None, "")
        self.view.selectItemAtIndex_(self.values.index(now) if now in self.values else 0)
        self.view.widthAnchor().constraintLessThanOrEqualToConstant_(WIDE).setActive_(True)
        if fn:
            self.view.setTarget_(_act(fn))
            self.view.setAction_("do:")

    @property
    def value(self):
        i = self.view.indexOfSelectedItem()
        return self.values[i] if 0 <= i < len(self.values) else self.values[0]


class Switch:
    def __init__(self, on, fn=None):
        self.view = K.NSSwitch.alloc().init()
        self.value = on
        if fn:
            self.view.setTarget_(_act(fn))
            self.view.setAction_("do:")

    @property
    def value(self):
        return self.view.state() == K.NSControlStateValueOn

    @value.setter
    def value(self, on):
        self.view.setState_(K.NSControlStateValueOn if on else K.NSControlStateValueOff)


def field(now="", secret=False, hint=""):
    f = (K.NSSecureTextField if secret else K.NSTextField).alloc().initWithFrame_(((0, 0), (WIDE, 24)))
    f.setStringValue_(now)
    f.setPlaceholderString_(hint)
    f.widthAnchor().constraintEqualToConstant_(WIDE).setActive_(True)
    return f


def stack(*views, across=False, gap=GAP):
    s = K.NSStackView.stackViewWithViews_(list(views))
    s.setOrientation_(K.NSUserInterfaceLayoutOrientationHorizontal if across else K.NSUserInterfaceLayoutOrientationVertical)
    s.setAlignment_(K.NSLayoutAttributeCenterY if across else K.NSLayoutAttributeLeading)
    s.setSpacing_(gap)
    return s


def grid(rows):
    """(words, control or None, note or None) one below the other, the words on the left."""
    lines = []
    for words, control, note in rows:
        head = text(words, bold=control is None and not note, width=170)
        body = [v for v in (getattr(control, "view", control), text(note, small=True) if note else None) if v is not None]
        lines.append([head, stack(*body, gap=4) if body else K.NSGridCell.emptyContentView()])
    g = K.NSGridView.gridViewWithViews_(lines)
    g.setRowSpacing_(GAP)
    g.setColumnSpacing_(16)
    g.columnAtIndex_(0).setXPlacement_(K.NSGridCellPlacementTrailing)
    g.setRowAlignment_(K.NSGridRowAlignmentFirstBaseline)
    for i, (_, control, note) in enumerate(rows):
        if control is None and not note:                 # a heading
            g.cellAtColumnIndex_rowIndex_(0, i).setXPlacement_(K.NSGridCellPlacementLeading)
            g.rowAtIndex_(i).setTopPadding_(10 if i else 0)
    return g


# ---------- windows ----------
def _start():
    app = K.NSApplication.sharedApplication()
    app.setActivationPolicy_(K.NSApplicationActivationPolicyRegular)
    app.setApplicationIconImage_(K.NSImage.alloc().initWithContentsOfFile_(str(A.ICONS / "openview-512.png")))
    d = _act(lambda: None)
    app.setDelegate_(d)
    bar, first, edit = K.NSMenu.alloc().init(), K.NSMenu.alloc().init(), K.NSMenu.alloc().initWithTitle_("Edit")
    first.addItemWithTitle_action_keyEquivalent_("Close", "performClose:", "w")
    first.addItemWithTitle_action_keyEquivalent_("Quit", "terminate:", "q")
    for words, do, key in (("Cut", "cut:", "x"), ("Copy", "copy:", "c"), ("Paste", "paste:", "v"), ("Select All", "selectAll:", "a")):
        edit.addItemWithTitle_action_keyEquivalent_(words, do, key)            # without this menu a key cannot be pasted
    for m in (first, edit):
        it = K.NSMenuItem.alloc().init()
        it.setSubmenu_(m)
        bar.addItem_(it)
    app.setMainMenu_(bar)
    return app


def window(title: str, body, buttons=(), scroll=False, closed=None):
    """A window that is as large as what is in it; with scroll at most as high as the screen lets it be."""
    parts = [body]
    if scroll:
        size = body.fittingSize()
        room = K.NSScreen.mainScreen().visibleFrame().size.height - 160
        s = K.NSScrollView.alloc().initWithFrame_(((0, 0), size))
        s.setDrawsBackground_(False)
        s.setHasVerticalScroller_(True)
        s.setDocumentView_(body)
        body.setTranslatesAutoresizingMaskIntoConstraints_(False)
        clip = s.contentView()
        for ours, theirs in ((body.topAnchor(), clip.topAnchor()), (body.leadingAnchor(), clip.leadingAnchor())):
            ours.constraintEqualToAnchor_(theirs).setActive_(True)
        s.widthAnchor().constraintEqualToConstant_(size.width + 16).setActive_(True)
        s.heightAnchor().constraintEqualToConstant_(min(size.height, room)).setActive_(True)
        parts = [s]
    if buttons:
        parts.append(stack(*buttons, across=True))
    whole = stack(*parts, gap=18)
    whole.setEdgeInsets_((20, 20, 20, 20))
    for v in parts:                           # a stack lets a wide part run over its edge
        v.trailingAnchor().constraintLessThanOrEqualToAnchor_constant_(whole.trailingAnchor(), -20).setActive_(True)
    style = K.NSWindowStyleMaskTitled | K.NSWindowStyleMaskClosable | K.NSWindowStyleMaskMiniaturizable
    w = K.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(((0, 0), whole.fittingSize()), style, K.NSBackingStoreBuffered, False)
    w.setReleasedWhenClosed_(False)
    w.setTitle_(title)
    w.setContentView_(whole)
    w.setContentSize_(whole.fittingSize())
    w.center()
    if closed:
        w.setDelegate_(_act(closed))
    w.makeKeyAndOrderFront_(None)
    _keep.append(w)
    return w


def _run(app) -> int:
    app.activateIgnoringOtherApps_(True)
    app.run()
    return 0


def settings_window() -> int:
    from .voice import VOICES
    app, s = _start(), A.load()
    c = {}
    status = text("", small=True)

    def put():
        s.update({k: x.value for k, x in c.items() if k != "voice_speed"}, voice_speed=float(c["voice_speed"].value))
        s["trust_my_words"] = s["access"] == "normal"
        try:
            A.save(s)
            status.setStringValue_("Saved. It counts from the next start of OpenView." if A.running_pid() else "Saved.")
        except OSError as e:
            status.setStringValue_(f"Not saved: {e}")

    def choice(key, words, choices, note=None, now=None):
        c[key] = Choice(choices, s[key] if now is None else now, put)
        return words, c[key], note

    def switch(key, words, note=None):
        c[key] = Switch(s[key], put)
        return words, c[key], note
    speeds = [("0.9", "Slower"), ("1.05", "Normal"), ("1.2", "Faster"), ("1.35", "Fast")]
    have = A.models() + [("none", "None: only commands that need no model")]
    rows = [
        ("Work", None, None),
        choice("mode", "Mode", [("drive", "Does the work for you"), ("guide", "Only shows you the next step")]),
        choice("access", "Access", [("careful", "Careful: asks before what cannot be undone"), ("normal", "Normal: does what you said, asks for the rest"), ("full", "Full: never asks")],
               "Full also covers paying and sudo, if your words ask for them.", now=s["access"] or ("normal" if s["trust_my_words"] else "careful")),
        choice("browser", "Browser", [("ask", "Ask me the first time"), ("mine", "My own, with my logins and tabs"), ("separate", "Always a separate, empty one")]),
        switch("hide_open_windows", "Hide what is open", "Programs that are open when OpenView starts stay hidden from the model until you name them."),
        ("Model", None, None),
        choice("model", "Model", have, "A cloud model reads the window you work in, window titles and file names.",
               now=s["model"] if s["model"] in ("local", "none") else "cloud"),
        choice("service", "Try first", [("", "The one that answered last"), *((n, n) for n in A.service_names())]),
        ("", button("Add a Model Service…", lambda: A.launch("add-service")), None),
        ("Voice", None, None),
        choice("mic", "Microphone", [("", "System default"), *((m, m) for m in A.microphones())]),
        choice("listening", "Listening", [("quick", "Quick"), ("exact", "Hears better (646 MB once, 1.5 GB of memory)")], now=A.kind_of(s["listening"])),
        switch("speak", "Speak answers"),
        choice("voice", "Voice", list(VOICES.items())),
        choice("voice_speed", "Speed", speeds, now=min((v for v, _ in speeds), key=lambda v: abs(float(v) - s["voice_speed"]))),
        ("", button("Hear It", lambda: A.hear(c["voice"].value, float(c["voice_speed"].value))), None),
        ("Phone and start", None, None),
        switch("phone", "Phone", "Give tasks and answer questions from your phone, over your own Wi-Fi only."),
        switch("phone_screen", "Phone sees the screen"),
        ("", button("Show the Pairing Code…", lambda: A.launch("phone", "--window")), None),
        choice("island_theme", "Look", [("auto", "Like the system"), ("light", "Light"), ("dark", "Dark")]),
        switch("start_at_login", "Start at login"),
        ("", button("Permissions…", lambda: A.launch("welcome")), None)]

    def go():
        put()
        threading.Thread(target=lambda: later(status.setStringValue_, "OpenView is starting." if A.restart() else "The running OpenView did not close."), daemon=True).start()
    window("OpenView Settings", grid(rows), [button("Start or Restart OpenView", go, main=True), status], scroll=True)
    return _run(app)


def service_window() -> int:
    from . import providers as pv
    from .cloud import CloudError
    app = _start()
    p = lambda: pv.provider(which.value)                                    # noqa: E731
    url, key, hint, status = field(), field(secret=True), text("", small=True), text("", small=True)
    model = K.NSComboBox.alloc().initWithFrame_(((0, 0), (WIDE, 26)))
    model.widthAnchor().constraintEqualToConstant_(WIDE).setActive_(True)
    pictures = Switch(False)

    def fill(names):
        model.removeAllItems()
        model.addItemsWithObjectValues_(names[:200])
        model.setStringValue_(names[0] if names else "")
        pictures.value = pv.sees_guess(model.stringValue())

    def changed():
        q = p()
        url.setStringValue_(q["url"])
        url.setEnabled_(q["id"] == "custom" or bool(q.get("local")))
        key.setEnabled_(not q.get("local"))
        hint.setStringValue_("Key: " + q["key_from"] + "." + ("" if q["tested"] else " OpenView has not run tasks through this service yet."))
        fill(q.get("suggest", []))
        status.setStringValue_("")
    which = Choice([(i, q["label"]) for i, q in pv.CATALOG.items()], "openrouter", changed)
    words = lambda f: str(f.stringValue()).strip() or None                  # noqa: E731

    def show(names, err):
        status.setStringValue_(err or (f"{len(names)} models. Free ones are listed first." if names else "The service listed no models; type the name."))
        if names:
            fill(names)

    def ask():
        status.setStringValue_("Asking the service for its models…")
        q, k, u = p(), words(key), words(url)

        def run():
            try:
                later(show, pv.fetch_models(q, k, u), "")
            except CloudError as e:
                later(show, [], str(e))
        threading.Thread(target=run, daemon=True).start()

    failed = []         # (and why:) what was tried last and did not work: pressing Save once more keeps it all the same

    def keep(what, works, said):
        try:
            r = pv.add(*what[:4], url=what[4])
            s = A.load()
            A.save({**s, "model": "cloud", **({"service": r["name"]} if works else {})})
        except (CloudError, OSError) as e:
            return status.setStringValue_(f"Not saved: {e}")
        status.setStringValue_(f"Saved. {said}" + (" Press “Start or Restart OpenView” to use it." if works else ""))

    def tried(what, works, said):
        save_b.setEnabled_(True)
        if works:
            return keep(what, works, said)
        failed[:] = [what, said]
        status.setStringValue_(f"{said} Not saved. Change something, or press Save again to keep it anyway.")

    def save():
        what = p()["id"], words(key), words(model) or "", pictures.value, words(url)
        if what in failed[:1]:
            return keep(what, False, failed[1])          # what is wrong stays there to read
        try:
            r = pv.entry(*what[:4], url=what[4])
        except CloudError as e:
            return status.setStringValue_(str(e))
        save_b.setEnabled_(False)
        status.setStringValue_("Asking the model one small question…")
        threading.Thread(target=lambda: later(tried, what, *pv.try_out(r)), daemon=True).start()

    def go():
        threading.Thread(target=lambda: later(status.setStringValue_, "OpenView is starting." if A.restart() else "The running OpenView did not close."), daemon=True).start()
    save_b = button("Save", save, main=True)
    changed()
    window("Add a Model Service", grid([("Service", which, None), ("Address", url, None), ("API key", key, None), ("", hint, None), ("Model", model, None),
                                        ("", button("Read Its Models", ask), None), ("Send pictures", pictures, "Of the window it works in."), ("", status, None)]),
           [save_b, button("Start or Restart OpenView", go), button("Close", close)])
    return _run(app)


def phone_window(new: bool = False) -> int:
    from . import phone as ph
    app = _start()
    ip, folder = ph.lan_address(), Path(tempfile.mkdtemp(prefix="openview-pair-"))
    fp, view = ph.certificate(ip), K.NSImageView.alloc().init()

    def show(again):
        view.setImage_(K.NSImage.alloc().initWithContentsOfFile_(str(ph.qr_png(ph.link(ph.pairing(new=again), ip), folder / "pair.png", scale=7))))
    show(new)
    note = (f"The phone must be on the same Wi-Fi as this Mac ({ip}). It will warn that the connection is not private, because the certificate was made on this Mac: "
            f"choose Advanced, then continue. Its fingerprint:\n{fp[:47]}…\nThen add the page to your home screen. This code is a key: do not share a picture of it.")
    window("Pair Your Phone", stack(text("Scan this with your phone's camera", bold=True), view, text(note, small=True, width=380)),
           [button("Done", close, main=True), button("New Code (Unpairs Every Phone)", lambda: show(True))],
           closed=lambda: shutil.rmtree(folder, ignore_errors=True))
    return _run(app)


def changes_window(session: str | None = None) -> int:
    """What the last task did to the user's files, with one button per change to put it back."""
    from . import whatchanged as W
    from .osp import shown
    from .rewind import Rewind
    app = _start()
    tasks = W.tasks()
    session = session or (tasks[0]["session"] if tasks else None)
    try:
        rw = Rewind.load(session) if session else None
        every = W.gather(rw) if rw else []
        head = W.tell(every) if rw else "No task has changed a file yet."
    except OSError as e:
        rw, every, head = None, [], str(e)
    rows = []
    for ch in every[:60]:
        done = text("", small=True)
        rows.append((shown(ch.name), stack(text(W.as_text([ch], colour=False), small=True),
                                           button("Put Back", lambda c=ch, d=done: d.setStringValue_("\n".join(W.put_back(rw, c, every)))), done, gap=4), None))
    if len(every) > 60:
        rows.append(("", text(f"{len(every) - 60} more: openview changes --text", small=True), None))
    window("What Changed", stack(text(head, bold=True, width=520), *([grid(rows)] if rows else [])), [button("Done", close, main=True)], scroll=bool(rows))
    return _run(app)


def allowed() -> dict[str, bool]:
    """What macOS lets this program do so far."""
    from .backends.mac import missing
    need = missing()
    out = {n: n not in need for n in PANES if n != "Microphone"}
    try:
        import AVFoundation as V
        out["Microphone"] = V.AVCaptureDevice.authorizationStatusForMediaType_(V.AVMediaTypeAudio) == V.AVAuthorizationStatusAuthorized
    except ImportError:
        pass
    return out


def ask(name: str):
    """The system's own question the first time; after that the user has to go to System Settings, so that opens too."""
    if name == "Microphone":
        import AVFoundation as V
        if V.AVCaptureDevice.authorizationStatusForMediaType_(V.AVMediaTypeAudio) == V.AVAuthorizationStatusNotDetermined:
            return V.AVCaptureDevice.requestAccessForMediaType_completionHandler_(V.AVMediaTypeAudio, lambda ok: None)
    else:
        from .backends.mac import ask_for
        ask_for(name)
    subprocess.Popen(["open", f"x-apple.systempreferences:com.apple.preference.security?{PANES[name]}"])


def welcome_window() -> int:
    """0: go on and start OpenView. 1: closed."""
    app, out, rows, marks = _start(), [1], [], {}
    for name in (n for n in PANES if n in allowed()):
        marks[name] = (text("", width=80), button("Allow…", lambda n=name: ask(n)))
        rows.append((name, stack(stack(*marks[name], across=True), text(WHY[name], small=True), gap=4), None))
    hint = text("", small=True, width=420)

    def look():
        now = allowed()
        for n, (word, b) in marks.items():
            word.setStringValue_("✓ Allowed" if now[n] else "Not yet")
            b.setHidden_(now[n])
        ok = all(v for n, v in now.items() if n != "Microphone")
        go.setEnabled_(ok)
        hint.setStringValue_("Say “OpenView, open TextEdit and write hello”, or press the keyboard sign on its island and type." if ok else
                             "Switch OpenView on in the list that opens. If macOS asks to quit and reopen it, do that. It is on, and here it still says "
                             "“Not yet”? Then macOS means an older copy: press “Ask Again”. OpenView opens anew, and you allow it once more.")
        anew.setHidden_(ok)

    def again():
        """OpenView ends, what was allowed is forgotten, and the app opens by itself (it needs some seconds to notice that OpenView ended)."""
        A.mac_ask_again()
        subprocess.Popen(["/bin/sh", "-c", 'sleep 7; open "$0"', str(A._mac_app())], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        w.close()

    def start():
        s = A.load()
        A.save({**s, "welcomed": True, "model": s["model"] if A.service_names() or s["model"] in ("local", "none") else "none"})
        out[0] = 0
        w.close()
        app.stop_(None)
        app.postEvent_atStart_(K.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
            K.NSEventTypeApplicationDefined, (0, 0), 0, 0, 0, None, 0, 0, 0), True)       # stop() counts only after the next event
    app.setDelegate_(None)
    go, anew = button("Start OpenView", start, main=True), button("Ask Again", again)
    w = window("Welcome to OpenView", stack(text("macOS asks you before a program may help you like this.", bold=True, width=460), grid(rows), hint),
               [go, anew, button("Add a Model Service…", lambda: A.launch("add-service"))], closed=lambda: out[0] and app.stop_(None))
    look()
    K.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(1.0, _act(look), "do:", None, True)
    _run(app)
    return out[0]


assert objc                      # pyobjc is there: said here, not in the middle of a window
