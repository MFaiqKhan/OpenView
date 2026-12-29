"""openview command line."""
from __future__ import annotations

import argparse
import atexit
import contextlib
import json
import re
import os
import signal
import sys
import threading
import time

from .osp import MAC, WINDOWS, expand, os

STOP_KEYS = "Meta+Shift+Esc"   # Meta is the key with the Windows sign


def _sandbox_env(name: str):
    from .sandbox import Sandbox
    sb = Sandbox(name).attach()
    # the accessibility library reads these when it first connects: set them before importing it
    os.environ.update(sb.a11y_env())
    return sb


def cmd_sandbox(a):
    from .sandbox import Sandbox
    sb = Sandbox(a.name, a.display)
    if a.action == "start":
        sb.start(fresh=True)
        print(f"sandbox {a.name} running on :{a.display}, HOME={sb.home}")
    elif a.action == "stop":
        sb.stop()
        print("stopped")
    elif a.action == "shot":
        _sandbox_env(a.name)
        from .backends.x11 import X11Sandbox
        from .vision import save_png
        b = X11Sandbox(f":{a.display}").start()
        f, _ = b.frame()
        save_png(f, a.out)
        print(a.out)


def make_confirm(yes: bool, goal: str, policy: str = "ask"):
    from .safety import goal_implies, goes_out

    def confirm(dec, act):
        if policy == "goal":
            return goal_implies(dec.category, goal)
        if yes:
            print(f"  [confirm] {dec.reason} -> approved (--yes)")
            return True
        try:
            ans = input(f"  [confirm] {dec.reason}. " + f"{goes_out(dec)} ".lstrip() + "Do it? [y/N] ").strip().lower()
        except EOFError:
            ans = ""
        return ans in ("y", "yes")
    return confirm


def use_api_model(name):
    """Another model at the cloud service the key belongs to, for this run only."""
    if name:
        from . import cloud
        saved = cloud.service()
        if saved:                          # DeepSeek itself, or no main key: nothing to change
            cloud.service = lambda: {**saved, "model": name}


def get_brain(model):
    """The model to use. Says so when text and pictures will leave this computer."""
    from .cloud import CloudError, is_cloud, make_brain
    try:
        brain = make_brain(model)
    except CloudError as e:
        sys.exit(str(e))
    if is_cloud(brain):
        print(brain.notice(), flush=True)
    return brain


def cmd_run_background(a):
    """openview run --background: the task in a desktop of its own; the island and its live picture on the real screen."""
    if WINDOWS or MAC:
        sys.exit("--background works on Linux only for now.")
    if a.record:
        sys.exit("--record does not go with --background.")
    from .background import real_session_env, run as run_bg
    real = real_session_env()           # before this process moves into the background desktop
    use_service(a.service)
    brain = get_brain(a.model)
    from .agent import Options
    home = os.path.expanduser("~")
    roots = [expand(p, home) for p in a.protect or ["~/Documents", "~/Downloads", "~/Desktop"]]
    opts = Options(mode=a.mode or "drive", speed=a.speed, max_steps=a.max_steps, hard_steps=a.max_steps, done_check=not a.no_check,
                   blackout_apps=a.blackout_app or [], blackout_titles=a.blackout_title or [], dry_run=a.dry_run, grounding=a.grounding)
    print("Working in a desktop of its own: your mouse and keyboard stay yours. Questions come on the island.", flush=True)
    res = run_bg(a.goal, brain, opts, real, roots, home, on_status=lambda state, text="": text and print(f"  [{state}] {text}", flush=True),
                 confirm=make_confirm(True, a.goal) if a.yes else None)
    print(json.dumps({k: v for k, v in res.items() if k != "steps_detail"}, indent=1, default=str))


def cmd_run(a):
    if getattr(a, "background", False):
        return cmd_run_background(a)
    if a.record and a.backend != "desktop":
        sys.exit("--record needs --backend desktop")
    use_service(a.service)
    brain = get_brain(a.model)
    if a.backend == "sandbox":
        sb = _sandbox_env(a.sandbox)
        from .backends.x11 import X11Sandbox
        backend = X11Sandbox(sb.env["DISPLAY"]).start()
        home, launcher = str(sb.home), sb.launch
    else:
        from .backends import desktop_class
        from .launcher import DesktopLauncher
        if not WINDOWS and desktop_class().__name__ == "WaylandDesktop":
            print("Starting screen sharing (KDE may ask you to allow it)...", flush=True)
        recorder = new_recorder(a.record)
        backend = (desktop_class()(record_to=str(recorder.screen_file)) if recorder else desktop_class()()).start()
        home, launcher = os.path.expanduser("~"), DesktopLauncher(a.my_browser)
    from .agent import Agent, Options
    from .rewind import Rewind
    backend.set_mouse_speed(a.mouse_speed)
    opts = Options(mode=a.mode or ("drive" if a.backend == "sandbox" or a.dry_run else "guide"), speed=a.speed, max_steps=a.max_steps, hard_steps=a.max_steps, done_check=not a.no_check,
                   blackout_apps=a.blackout_app or [], blackout_titles=a.blackout_title or [], dry_run=a.dry_run, grounding=a.grounding)
    overlay = None
    if a.dry_run and a.backend == "desktop":       # the rings and captions of a dry run are drawn on the real screen
        from .overlay import Overlay
        overlay = Overlay()
        backend.add_overlay(overlay.p.pid)
        overlay.send(state="thinking", text="Dry run: nothing will be clicked or typed")
    sid = time.strftime("%Y%m%d-%H%M%S")
    roots = a.protect or [expand(f"~/{d}", home) for d in ("Documents", "Downloads", "Desktop")]
    rw = Rewind(sid, [r for r in roots if os.path.isdir(r)]) if not a.no_rewind else None

    rec = None

    def status(state, text=""):
        if overlay is not None and state != "idle":
            overlay.send(state=state, text=text)
        if text:
            print(f"  [{state}] {text}", flush=True)
            if rec is not None and state in ("acting", "thinking", "checking", "done", "blocked", "paused"):
                rec.note("OpenView: " + text)

    def say(t):
        print("  [openview] " + t)
        if rec is not None:
            rec.note("OpenView: " + t)
    agent = Agent(backend, brain, home=home, launcher=launcher, options=opts, rewind=rw,
                  sandbox=a.backend == "sandbox", on_status=status,
                  on_confirm=make_confirm(a.yes, a.goal, a.confirm_policy), on_say=say)
    agent.on_claim = lambda summary: status("checking", summary) if summary else status("thinking", "Something is not right yet. I am looking again.")
    agent.on_doubt = lambda objection: status("checking", "I am not sure about one thing and am thinking it through: " + objection)
    if overlay is not None:
        agent.on_aim = lambda box, label: overlay.send(aim={"box": box, "label": label})
        agent.on_marks = lambda marks, moved: overlay.send(marks=marks, moved=moved)
    if a.record:
        rec = start_recorder(recorder, backend, None, lambda: hidden_boxes(backend, agent, []))
        rec.note("Task: " + a.goal)
    try:
        res = agent.run(a.goal, sid=sid)
    finally:
        if rec is not None:
            rec.finish()
        if overlay is not None:
            time.sleep(1.5)            # the last ring stays a moment
            overlay.close()
        backend.stop()
    print(json.dumps({k: v for k, v in res.items() if k != "steps_detail"}, indent=1, default=str))
    if a.dry_run:
        print("\nDry run, nothing was done. Planned steps:")
        for p in res.get("planned") or []:
            print(f"  {p['step']:2d}. {p['would']}" + (f"   (would ask first: {p['would_ask']})" if p.get("would_ask") else ""))


def hidden_boxes(backend, agent, before):
    """Screen boxes of the windows the model may not see, for the recorder's inset."""
    out = []
    for w in backend.windows():
        if w.get("min"):
            continue
        hid = agent._is_hidden(w) if agent is not None else w.get("pid") in before
        if hid:
            out.append(tuple(w["box"]))
    return out


def phone_hidden(backend, session, o):
    """Boxes of windows the phone must not show either: the ones hidden from the model, also between tasks."""
    out = []
    for w in backend.windows():
        if w.get("min"):
            continue
        a = session.agent
        hid = a._is_hidden(w) if a is not None else (
            w.get("pid") in o.blackout_pids or any(x.lower() in (w.get("app") or "").lower() for x in o.blackout_apps)
            or any(re.search(t, w.get("title") or "", re.I) for t in o.blackout_titles))
        if hid:
            out.append(tuple(w["box"]))
    return out


def start_phone(session, backend, o, screen: bool = True, stt_name: str = "quick"):
    from .phone import Phone, qr_text
    try:
        ph = Phone(session, backend, hidden=lambda: phone_hidden(backend, session, o), show_screen=screen,
                   log=lambda t: print(t, flush=True), stt_name=stt_name).start()
    except OSError as e:
        print(f"The phone link could not start ({e}). Is another OpenView running?", flush=True)
        return None
    if sys.stdout.isatty():                  # the key is in the code: never into a log file
        print(qr_text(ph.url()), flush=True)
        print("Phone: scan the code above with your phone's camera (same Wi-Fi).", flush=True)
    print(f"Phone link on https://{ph.ip}:{ph.port}/ . Pairing code: openview phone (or Settings, Phone).", flush=True)
    return ph


def cmd_phone(a):
    from . import phone as ph
    if a.unlock_pin or a.no_unlock:
        from . import unlock
        if a.no_unlock:
            unlock.clear_pin()
            print("Unlock from the phone is off.")
            return 0
        if unlock.WINDOWS:
            print("Windows does not let any program unlock it, so there is no unlock PIN on Windows.")
            print("The phone can still lock the PC and keep it awake (PC button on the phone page).")
            return 1
        import getpass
        pin = getpass.getpass("New unlock PIN (6-12 digits): ")
        again = getpass.getpass("The same PIN again: ")
        if pin != again:
            print("The two PINs differ. Nothing changed.")
            return 1
        try:
            unlock.set_pin(pin)
        except ValueError as e:
            print(f"Not set: {e}.")
            return 1
        print("Unlock from the phone is on. On the phone: PC button, enter the PIN, Unlock.")
        print("It works while you are logged in and the screen is locked, not after a log-out or a restart.")
        print("Five wrong PINs switch it off again. Switch it off yourself: openview phone --no-unlock")
        return 0
    p = ph.pairing(new=a.new)
    ip = ph.lan_address()
    fp = ph.certificate(ip)
    url = ph.link(p, ip)
    if a.window or not sys.stdout.isatty():
        from .app import phone_window
        phone_window()
        return 0
    print(ph.qr_text(url))
    print(f"Scan it with your phone's camera, or open {url}")
    print("The phone must be on the same Wi-Fi. It warns once that the connection is not private (the certificate was")
    print(f"made on this computer): choose Advanced and continue. Fingerprint: {fp}")
    print("OpenView must be running with the phone switched on: openview start --phone (or Settings, Phone).")
    if a.new:
        print("This is a new code: phones paired before must scan it again.")
    return 0


def new_recorder(path):
    """Made before the screen share starts: the screen is recorded from the share's first frame."""
    if not path:
        return None
    from .backends import desktop_class
    if desktop_class().__name__ != "WaylandDesktop":
        sys.exit("--record works only on the Wayland desktop for now.")
    from .record import ScreenRecorder
    return ScreenRecorder(None, path)


def start_recorder(rec, backend, overlay, hidden):
    rec.b, rec.overlay, rec.hidden = backend, overlay, hidden
    try:
        return rec.start()
    except Exception as e:  # noqa: BLE001
        backend.stop()
        sys.exit(f"Recording could not start: {e}")


class Early:
    """Work that starts now, in its own thread; get() waits for it and gives its result, or its error."""

    def __init__(self, work):
        self.out = self.error = None

        def run():
            try:
                self.out = work()
            except Exception as e:  # noqa: BLE001
                self.error = e
        self.t = threading.Thread(target=run, daemon=True)
        self.t.start()

    def get(self):
        self.t.join()
        if self.error is not None:
            raise self.error
        return self.out


class HearsLater:
    """The listening model while it is still being fetched: OpenView is ready for typed tasks at once and begins to listen when it is there."""

    def __init__(self, early: Early):
        self.early, self.mic, self.failed = early, None, ""

    def hear(self, audio):
        return self.early.get().hear(audio)            # what the phone sends waits for it

    def news(self, text: str):
        if self.mic is not None and not self.failed:
            self.mic.problem = "I cannot listen yet, but you can type. " + text

    def begin(self, listener):
        self.mic = listener.mic
        self.news("The listening model is being fetched.")

        def run():
            try:
                self.early.get()
            except Exception as e:  # noqa: BLE001
                self.failed = self.mic.problem = cannot_listen(e)
                print(f"{self.failed} ({e!r})", flush=True)
                return
            if not self.mic.stopped.is_set():
                self.mic, mic = None, self.mic         # no more news
                mic.problem = ""
                listener.start()
                print("The listening model is here: you can talk to me now.", flush=True)
        threading.Thread(target=run, daemon=True).start()


def cannot_listen(e: Exception) -> str:
    if MAC and "NOT_IMPLEMENTED" in str(e):       # onnxruntime is no longer made for Intel Macs, and the last one cannot run this model
        return "I cannot listen on a Mac with an Intel chip. You can type to me."
    return "I cannot listen: the speech model did not load. Check the network and start OpenView again."


def answer_asks(overlay):
    """Windows: a second click on the icon ("show") and `openview quit` reach the running copy through a small file (app.asked)."""
    from . import app
    while True:
        what = app.asked()
        if what == "show":
            overlay.send(show=True)
        elif what == "quit":
            overlay.press_close()
        time.sleep(0.4)


def cmd_start(a):
    """Voice session on the real desktop."""
    from . import app
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGINT, signal.default_int_handler)   # a launcher may have passed on "ignore Ctrl+C"
    held = app.claim_running()
    if held is None:
        pid = app.running_pid()
        print(f"OpenView is already running{f' (process {pid})' if pid and pid > 0 else ''}. Close it first: openview quit", flush=True)
        return 1
    from .overlay import Overlay
    overlay = Overlay()            # first of all, before anything large is loaded: with nothing to see for seconds, people click the icon again
    overlay.send(state="thinking", text="Starting…")
    if WINDOWS:
        threading.Thread(target=answer_asks, args=(overlay,), daemon=True).start()
    else:
        signal.signal(signal.SIGUSR1, lambda *_: overlay.send(show=True))   # started again: show the island
    use_api_model(a.api_model)
    use_service(a.service)
    brain = get_brain(a.model)
    from .agent import Options
    from .backends import desktop_class
    from .launcher import DesktopLauncher
    from .session import Session

    later = None

    def tell(t):
        print(t, flush=True)
        if later is not None:
            later.news(t)
    if not a.typed:
        from . import speech
        there = speech.ready(speech.kind_of(a.stt))
        stt = Early(lambda: speech.shared(a.stt, tell))           # it loads while the screen share starts
        later = None if there else HearsLater(stt)
    home = os.path.expanduser("~")
    roots = [expand(p, home) for p in a.protect or ["~/Documents", "~/Downloads", "~/Desktop", "~/Pictures"]]
    if not WINDOWS and desktop_class().__name__ == "WaylandDesktop":
        print("Starting screen sharing. KDE may ask: choose your screen and press Approve.", flush=True)
    from .term import Typed
    term = Typed() if a.typed else None
    recorder = new_recorder(a.record)
    if recorder is not None and getattr(a, "mic", None):
        recorder.mic = a.mic            # record the microphone OpenView listens to, not the system default
    backend = desktop_class()(stop_shortcut=None if a.no_shortcut else STOP_KEYS,
                              **({"record_to": str(recorder.screen_file)} if recorder else {}))
    atexit.register(backend.stop)      # whatever fails from here on: the stop key and the screen share do not stay behind
    behind = [backend.stop]            # what has to be given back, whichever way it ends
    with contextlib.suppress(ValueError):          # not from another thread (tests)
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))      # logging out, or "openview quit" that waited too long: atexit runs then

    def leave():
        """X while something slow loads (the speech model over a thin line): do not wait for it."""
        if not up.is_set():
            print("Closed while starting.", flush=True)
            for back in (*behind, overlay.close):
                with contextlib.suppress(Exception):
                    back()
            os._exit(0)

    up = threading.Event()             # the session has taken over

    def x_pressed():
        t = threading.Timer(2, leave)
        t.daemon = True
        t.start()
    overlay.on_close = x_pressed

    def closed_while_starting():
        if overlay.close_asked:        # X on the island before the session was ready: leave now, nothing else runs
            print("Closed while starting.", flush=True)
            up.set()                   # nobody else has to do it
            overlay.close()
            for back in behind:
                atexit.unregister(back)
                back()
            return True
        return False
    backend.on_ask = lambda text: overlay.send(state="waiting", text=text)       # the desktop asks which screen to share
    backend.give_up = lambda: overlay.close_asked
    try:
        backend.start()
    except Exception:
        if closed_while_starting():
            return 0
        raise
    backend.add_overlay(overlay.p.pid, in_pictures=a.show_in_recordings or bool(a.record))   # a demo video shows the island
    stop_key = getattr(backend, "stop_key", STOP_KEYS).replace("Meta", "Win" if WINDOWS else "Cmd" if MAC else "Meta")
    before = []
    if a.hide_open_windows:
        t0 = time.time()
        while not backend.windows() and time.time() - t0 < 3:
            time.sleep(0.1)
        before = sorted({w["pid"] for w in backend.windows()})
        print(f"The programs of your {len(backend.windows())} open windows are hidden from the model.", flush=True)
    from . import ocr
    if not ocr.ready():   # small, and without it some windows stay unreadable; a failed download is no reason to stop
        def get_reader():
            try:
                ocr.fetch(log=lambda t: None)
            except Exception as e:  # noqa: BLE001
                print(f"The text reader for pictures could not be downloaded ({e}). Try later: openview eyes", flush=True)
        threading.Thread(target=get_reader, daemon=True).start()
    from . import apps
    threading.Thread(target=apps.installed, daemon=True).start()      # "open the terminal" finds it at once then
    brain.warm()
    if closed_while_starting():
        return 0
    listener = speaker = None
    from .echo import Setup
    echo = Setup(a.echo_cancel if not (a.typed or a.no_voice) else "off", mic=a.mic, log=lambda t: print(t, flush=True))
    atexit.register(echo.close)
    behind.append(echo.close)
    pair = echo.resolve()          # talk over OpenView: its voice is taken out of the microphone (echo.py)
    trouble = ""
    if not a.no_voice:
        try:
            from .voice import Speaker
            speaker = Speaker(voice=a.voice, speed=a.voice_speed, sink=pair["sink"] if pair else None)
        except Exception as e:  # noqa: BLE001  it still works in writing
            trouble = "I cannot speak, so I only write."
            print(f"No voice: {e!r}", flush=True)
    if not a.typed:
        try:
            from .voice import Listener, Mic
            listener = Listener(Mic(pair["source"] if pair else a.mic), stt=later or stt.get(), barge_in=pair is not None)
            later.begin(listener) if later else listener.start()
        except Exception as e:  # noqa: BLE001  a file of the speech model is broken, for example
            listener, trouble = None, cannot_listen(e)
            print(f"{trouble} ({e!r})", flush=True)
    if listener is not None:
        if speaker is not None:
            speaker.listener = listener
        print("You can talk over OpenView: " + echo.why + "." if pair else
              f"While OpenView speaks, the microphone is muted ({echo.why}).", flush=True)
    backend.set_mouse_speed(a.mouse_speed)
    o = Options(mode=a.mode, speed=a.speed, max_steps=a.max_steps, record_frames=a.record_frames,
                blackout_apps=a.blackout_app or [], blackout_titles=a.blackout_title or [], blackout_pids=before,
                dry_run=a.dry_run, grounding=a.grounding)
    if closed_while_starting():       # the microphone reader is a daemon thread: it ends with the process
        return 0
    s = Session(backend, brain, home, DesktopLauncher(a.my_browser), roots, o, listener=listener, speaker=speaker, overlay=overlay,
                typed=False, confirm_seconds=60, log=term.log if term else None, lines=term, trust=a.trust_my_words,
                access=a.access or ("normal" if a.trust_my_words else os.environ.get("TANDEM_ACCESS", "")),
                keep_asking=float(os.environ.get("TANDEM_KEEP_ASKING", "1800")))
    up.set()
    s.trouble = trouble
    if a.dry_run:
        print("Dry run: OpenView plans and shows where it would act. Nothing is clicked, typed or changed.", flush=True)
    if getattr(brain, "none", False):
        print("No model: only commands that need none work (open the terminal, volume up, scroll down, click Save, close this window ...). Add one in Settings, Model.", flush=True)
    print('Ready. ' + ('Type a task and press Enter.' if a.typed else 'Say: "OpenView, open the text editor' + ('."' if getattr(brain, "none", False) else ' and write hello."'))
          + f' Stop: say "stop", press the Stop button{f" or {stop_key}" if stop_key and not a.no_shortcut else ""}, or move the mouse. Ctrl+C quits.', flush=True)
    phone = start_phone(s, backend, o, screen=not a.phone_no_screen, stt_name=a.stt) if a.phone else None
    rec = start_recorder(recorder, backend, s.overlay, lambda: hidden_boxes(backend, s.agent, before)) if recorder else None
    if a.typed:
        s.read_typed()   # only now, so that its prompt comes after the lines above
    try:
        s.run()
    except KeyboardInterrupt:
        s.close()
    finally:
        if phone is not None:
            phone.close()
        if rec is not None:
            rec.finish()
        echo.close()                   # a module loaded for this session goes again
        atexit.unregister(echo.close)
        atexit.unregister(backend.stop)
        backend.stop()
        # Nothing may keep an OpenView alive without its island: if a stuck thread holds the exit, leave anyway.
        last = threading.Timer(10, lambda: os._exit(0))
        last.daemon = True
        last.start()


def cmd_mcp(a):
    from .mcp import main as mcp_main
    return mcp_main(a)


def cmd_rewind(a):
    from .osp import shown
    from .rewind import DATA, FIRST, Rewind, _runs
    if not a.session:
        for r in reversed([r for r in _runs(DATA / "rewind") if not r["dir"].name.startswith(FIRST)][:a.n]):
            name = r["dir"].name
            try:
                rw = Rewind.load(name)
                print(f"{name}  {len(rw.snaps)} snapshot(s), {len(rw.changes(0))} change(s) since its start")
            except OSError as e:
                print(f"{name}  cannot be used: {e}")
        return 0
    try:
        rw = Rewind.load(a.session)
        ch = rw.changes(a.snapshot)
    except OSError as e:
        print(e if getattr(e, "filename", None) is None else f"There is no restore point {a.session!r}. openview rewind lists them.")
        return 1
    if a.session.startswith(FIRST):
        print("This copy was made when OpenView started. It belongs to no task, so there is nothing to undo with it.")
        return 1
    if not ch:
        print("No differences between now and that snapshot.")
        return 0
    for c in ch:
        print(f"{c['change']:9s} {c['root']}/{shown(c['path'])}")
    print("\nThis lists everything that differs NOW, including later changes you made yourself.")
    if not a.yes:
        try:
            if input("Put these files back as they were? [y/N] ").strip().lower() not in ("y", "yes"):
                return 1
        except EOFError:
            return 1
    for x in rw.restore(a.snapshot, a.path):
        print(x)
    return 0


def cmd_changes(a):
    """What a task changed in the user's files: a window, or --text for the terminal."""
    from . import whatchanged as W
    from .rewind import Rewind
    done = W.tasks()
    if a.list:
        for t in done:
            print(f"{t['session']}  {W.ago(t['t']):>22}  {t['goal'][:70]}")
        return 0
    if WINDOWS and not a.text and not a.back:
        from .ui_tk import changes_window
        return changes_window(a.session)
    if MAC and not a.text and not a.back:
        from .ui_mac import changes_window
        return changes_window(a.session)
    if not a.text and not a.back and _can_show():
        from .ui_changes import changes_window
        return changes_window(a.session)
    session = a.session or (done[0]["session"] if done else None)
    if session is None:
        print("No task has changed a file yet.")
        return 0
    try:
        rw = Rewind.load(session)
    except OSError:
        print(f"There is no restore point {session!r} (they are kept for a week). openview changes --list shows them.")
        return 1
    try:
        every = W.gather(rw)
    except OSError as e:
        print(e)
        return 1
    if a.back:
        some = [c for c in every if a.back in (c.name, c.path, c.full)]
        for x in [x for c in some for x in W.put_back(rw, c, every)] or [f"No change of this task is called {a.back!r}."]:
            print(x)
        return 0 if some else 1
    print(W.tell(every) + ("\n\n" + W.as_text(every, colour=sys.stdout.isatty()) if every else ""))
    return 0


def _can_show() -> bool:
    """Is there a screen, and the program library the windows need?"""
    if WINDOWS or not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        return False
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
    except (ImportError, ValueError):
        return False
    return True


def cmd_log(a):
    from .agent import DATA
    root = DATA / "sessions"
    runs = sorted((p for p in root.glob("*/events.jsonl") if a.all or not p.parent.name.startswith(("eval-", "voice-"))),
                  key=lambda p: p.stat().st_mtime)
    if not a.session:
        for p in runs[-a.n:]:
            ev = [json.loads(x) for x in open(p, encoding="utf-8")]
            end = next((e for e in ev if e["kind"] == "end"), {})
            goal = next((e.get("goal") for e in ev if e["kind"] == "start"), "")
            print(f"{p.parent.name:24s} {end.get('status', '?'):18s} {end.get('steps', '?'):>3} steps  {goal[:80]}")
        return
    for x in open(root / a.session / "events.jsonl", encoding="utf-8"):
        e = json.loads(x)
        if e["kind"] == "step":
            g = e.get("gate") or {}
            note = f"  [{g['kind']}: {g['reason']}]" if g.get("kind") not in (None, "allow") else ""
            act = {k: v for k, v in e["action"].items() if k != "thought"}
            print(f"{e['step']:3d}. {e['action'].get('thought', '')[:110]}\n     {json.dumps(act)[:140]} -> {e.get('outcome')}{note}")
        elif e["kind"] in ("checks", "done_check", "end", "start", "takeover"):
            print(e["kind"], json.dumps({k: v for k, v in e.items() if k not in ("t", "kind", "steps_detail")})[:400])


MODEL_HELP = ("an Ollama model on this computer (default qwen3.5:4b), or cloud: every saved service, first that answers "
              "(openview key --provider ...), or deepseek, deepseek-pro (no pictures), or live: the model watches the "
              "screen as a live video (Gemini Live, needs a Gemini key and pip install 'openview[live]'), "
              "or none: no model, local commands only (scroll down, click Save, show numbers, click 3)")
MOUSE_SPEEDS = ("deliberate", "balanced", "fast")
GROUNDINGS = ("auto", "local", "verify")
GROUNDING_HELP = ("finding things by their look: auto (the small model on this computer if it is installed, else the cloud model), "
                  "local (never send a picture to a cloud model only to point at something), verify (local, and check the "
                  "model's own clicks by position with it before they are made)")
MOUSE_HELP = "how the pointer moves to what it clicks: deliberate (slow, easy to follow), balanced, or fast (default: it jumps there)"
DRY_HELP = ("plan and show where it would act (rings and captions on the screen), but send no click, key or command and "
            "change no file; the planned steps are printed and logged")


def cmd_providers(a=None):
    from .providers import CATALOG
    print("Services OpenView can use (openview key --provider NAME):")
    for pid, p in CATALOG.items():
        print(f"  {pid:<12} {p['label']:<40} {'tested with real tasks' if p['tested'] else 'not tried with a real key yet'}")
    return 0


def cmd_add_provider(a):
    """openview key --provider NAME: paste the key, pick a model from the service's own list, done."""
    import getpass
    from .cloud import CloudError
    from . import providers as pv
    try:
        p = pv.provider(a.provider)
        url = a.api_url or p["url"] or input("The service's address (https://.../v1): ").strip()
        key = None
        if p["kind"] == "anthropic":
            key = getpass.getpass("Anthropic API key (not shown; just press Enter to use your `ant auth login` sign-in or ANTHROPIC_API_KEY): ").strip() or None
        elif not p.get("local"):
            key = getpass.getpass(f"API key for {p['label']} ({p['key_from']}; it is not shown while you paste): ").strip()
            if not key:
                print("Nothing changed.")
                return 1
        model = a.api_model
        if not model:
            try:
                names = pv.fetch_models(p, key, url)
            except CloudError as e:
                print(f"{e}. Give the model with --api-model NAME.")
                names = p.get("suggest", [])
            names = names or p.get("suggest", [])
            if not names:
                print("The service listed no models. Give one with --api-model NAME.")
                return 2
            for i, n in enumerate(names[:60], 1):
                print(f"  {i:>2}. {n}{'  (sees pictures, a guess from its name)' if pv.sees_guess(n) else ''}")
            pick = input("Which model? Number or name [1]: ").strip() or "1"
            model = names[int(pick) - 1] if pick.isdigit() and 0 < int(pick) <= len(names[:60]) else pick
        pictures = a.pictures if a.pictures else (False if a.no_pictures else None)
        asked = pv.entry(p["id"], key, model, pictures, name=a.name, url=url)
        r = pv.add(p["id"], key, model, pictures, name=a.name, url=url)
    except (CloudError, EOFError, KeyboardInterrupt) as e:
        print(e or "Nothing changed.")
        return 2
    print(f"Saved {r['name']}: {r['model']} at {r['url']}." + ("" if p["tested"] else " OpenView has not been tried with this service yet; tell us how it goes.") +
          f"\nUse it first: openview start --model cloud --service {r['name']}   (the other saved services stay as fallbacks)")
    print("Asking the model one small question...", flush=True)
    print(pv.try_out(asked)[1])
    return 0


def cmd_key(a):
    from .cloud import extra_command, key_command, list_services
    if a.providers:
        return cmd_providers()
    if a.provider:
        return cmd_add_provider(a)
    if a.list:
        return list_services()
    if a.name:
        return extra_command(a.name, a.delete, a.api_url, a.api_model, a.pictures)
    return key_command(a.delete, a.api_url, a.api_model, a.pictures)


def use_service(name):
    """--service NAME: start with that saved cloud service; the others stay as fallbacks."""
    if name:
        os.environ["TANDEM_SERVICE"] = name


def cmd_eyes(a):
    """Download what reads and finds things in pictures. Both run on this computer."""
    from . import eyes, ocr
    if not ocr.ready():
        ocr.fetch()
    print("The text reader is ready." if ocr.ready() else "The text reader could not be downloaded.")
    if a.find:
        import urllib.request
        url = os.environ.get("TANDEM_OLLAMA", "http://127.0.0.1:11436").rstrip("/")
        print(f"Asking the model server at {url} to download {eyes.MODEL} (3.4 GB) ...", flush=True)
        try:
            with urllib.request.urlopen(urllib.request.Request(url + "/api/pull", json.dumps({"model": eyes.MODEL}).encode()), timeout=3600) as r:
                last = ""
                for line in r:
                    d = json.loads(line)
                    if d.get("error"):
                        raise OSError(d["error"])
                    said = d.get("status", "") + (f" {d['completed'] * 100 // d['total']} %" if d.get("completed") and d.get("total") else "")
                    if said != last:
                        print("  " + said, end="\r" if "%" in said else "\n", flush=True)
                        last = said
            print("The finder is ready.")
        except OSError as e:
            print(f"That did not work: {e}")
            return 1
    return 0 if ocr.ready() else 1


def cmd_doctor(a):
    from .doctor import run
    return run()


def cmd_forget(a):
    if WINDOWS:
        print("Nothing to forget: on Windows OpenView asks for no permission and keeps none.")
        return
    if MAC:
        print("Switch OpenView off in System Settings > Privacy & Security, under Accessibility, Screen & System Audio Recording and Microphone.")
        return
    from .backends.wayland import TOKEN_FILE
    if TOKEN_FILE.exists():
        TOKEN_FILE.unlink()
        print("Forgot the screen-sharing permission; KDE will ask again next time.")
    else:
        print("Nothing to forget.")


def main(argv=None):
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, "reconfigure"):
            f.reconfigure(errors="replace")   # a sign the console does not know must not end a task (Windows, output sent to a file)
    p = argparse.ArgumentParser(prog="openview")
    sub = p.add_subparsers(dest="cmd", required=True)
    ap = sub.add_parser("app", help="start with the saved settings (what the app-menu icon runs)")
    ap.set_defaults(fn=lambda a: __import__("tandem.app", fromlist=["x"]).run_app())
    qu = sub.add_parser("quit", help="close the running OpenView (also one whose island you cannot see)")
    qu.set_defaults(fn=lambda a: print(__import__("tandem.app", fromlist=["x"]).quit_running()) or 0)
    se = sub.add_parser("settings", help="the settings window")
    se.set_defaults(fn=lambda a: __import__("tandem.app", fromlist=["x"]).settings_window())
    we = sub.add_parser("welcome", help="the first-start window: model, microphone, voice")
    we.set_defaults(fn=lambda a: __import__("tandem.app", fromlist=["x"]).welcome_window())
    no = sub.add_parser("notice", help="show a few words in the corner of the screen (Windows)")
    no.add_argument("text")
    no.set_defaults(fn=lambda a: __import__("tandem.ui_tk", fromlist=["x"]).notice(a.text))
    sv = sub.add_parser("add-service", help="a window to add a model service (Claude, Gemini, OpenAI, OpenRouter ...)")
    sv.set_defaults(fn=lambda a: __import__("tandem.app", fromlist=["x"]).service_window())
    ia = sub.add_parser("install-app", help="put OpenView in the app menu")
    ia.add_argument("--autostart", action="store_true", help="also start it when you log in")
    ia.add_argument("--no-autostart", action="store_true", help="do not start it at login any more")
    ia.set_defaults(fn=lambda a: __import__("tandem.app", fromlist=["x"]).install(True if a.autostart else False if a.no_autostart else None))
    s = sub.add_parser("sandbox", help="headless test desktop")
    s.add_argument("action", choices=["start", "stop", "shot"])
    s.add_argument("--name", default="s47")
    s.add_argument("--display", type=int, default=47)
    s.add_argument("--out", default="sandbox.png")
    s.set_defaults(fn=cmd_sandbox)
    r = sub.add_parser("run", help="do one task")
    r.add_argument("goal")
    r.add_argument("--backend", choices=["sandbox", "desktop"], default="desktop" if WINDOWS or MAC else "sandbox")
    r.add_argument("--sandbox", default="s47")
    r.add_argument("--record", metavar="FILE.mp4", help="film the task (desktop backend only): screen, sound, captions and what the model can see")
    r.add_argument("--mode", choices=["drive", "guide"], default=None, help="default: drive in the sandbox, guide on the desktop")
    r.add_argument("--speed", choices=["careful", "default", "fast"], default="default")
    r.add_argument("--model", default=None, help=MODEL_HELP)
    r.add_argument("--service", metavar="NAME", help="start with this saved cloud service (openview key --list)")
    r.add_argument("--max-steps", type=int, default=25)
    r.add_argument("--no-check", action="store_true")
    r.add_argument("--no-rewind", action="store_true")
    r.add_argument("--protect", action="append")
    r.add_argument("--blackout-app", action="append")
    r.add_argument("--blackout-title", action="append")
    r.add_argument("--my-browser", action="store_true", help="use your own browser profile instead of OpenView's")
    r.add_argument("--yes", action="store_true", help="approve confirmations without asking")
    r.add_argument("--confirm-policy", choices=["ask", "goal"], default="ask")
    r.add_argument("--dry-run", action="store_true", help=DRY_HELP)
    r.add_argument("--mouse-speed", choices=MOUSE_SPEEDS, default="fast", help=MOUSE_HELP)
    r.add_argument("--grounding", choices=GROUNDINGS, default="auto", help=GROUNDING_HELP)
    r.add_argument("--background", action="store_true", help="Linux: work in a desktop of its own (a second, invisible KWin) while you keep the mouse and keyboard; the island shows a live picture of it")
    r.set_defaults(fn=cmd_run)
    st = sub.add_parser("start", help="voice session on your desktop")
    st.add_argument("--typed", action="store_true", help="type tasks in this terminal instead of speaking (the island's ⌨ text bar works in every session)")
    st.add_argument("--dry-run", action="store_true", help=DRY_HELP)
    st.add_argument("--mouse-speed", choices=MOUSE_SPEEDS, default="fast", help=MOUSE_HELP)
    st.add_argument("--grounding", choices=GROUNDINGS, default="auto", help=GROUNDING_HELP)
    st.add_argument("--echo-cancel", choices=["auto", "load", "off"], default="auto",
                    help="talk over OpenView while it speaks: auto (if PipeWire already cancels the echo), load (switch PipeWire's "
                         "echo cancellation on for this session), off (the microphone is muted while OpenView speaks)")
    st.add_argument("--no-voice", action="store_true", help="do not speak answers")
    st.add_argument("--mic", default=None, help="PipeWire source name, on Windows the name or number of the device (default: the system default)")
    st.add_argument("--stt", default="quick", help="speech to text: quick, or exact (fewer mistakes; 646 MB once, needs 1.5 GB of memory)")
    st.add_argument("--voice", default="af_heart", help="OpenView's voice: af_heart, af_bella, af_nicole, am_michael, am_fenrir, am_puck, bf_emma, bm_george")
    st.add_argument("--voice-speed", type=float, default=1.05, help="how fast it speaks, 0.7 to 1.5")
    st.add_argument("--mode", choices=["drive", "guide"], default="guide",
                    help="guide (default): point at the next step, never act. drive: do it")
    st.add_argument("--speed", choices=["careful", "default", "fast"], default="default")
    st.add_argument("--model", default=None, help=MODEL_HELP)
    st.add_argument("--max-steps", type=int, default=25)
    st.add_argument("--protect", action="append", help="folder that Rewind snapshots before each task (repeatable)")
    st.add_argument("--blackout-app", action="append", help="app the model never sees (repeatable)")
    st.add_argument("--blackout-title", action="append", help="window title pattern the model never sees (repeatable)")
    st.add_argument("--hide-open-windows", action="store_true", help="hide the programs that are open now from the model")
    st.add_argument("--api-model", metavar="NAME", help="another model at the service of your key, for this session")
    st.add_argument("--service", metavar="NAME", help="start with this saved cloud service (openview key --list); the others are used if it refuses")
    own = st.add_mutually_exclusive_group()
    own.add_argument("--my-browser", action="store_true", default=None, help="use your own browser, with your logins and tabs, without asking first")
    own.add_argument("--separate-browser", action="store_false", dest="my_browser", help="always use a separate, empty browser (default: OpenView asks)")
    st.add_argument("--record", metavar="FILE.mp4", help="film the session: screen, microphone, OpenView's voice, captions and what the model can see (one take; raw parts and hashes kept next to it)")
    st.add_argument("--show-in-recordings", action="store_true", help="keep OpenView's panel and drawings in your own screen recordings (for demo videos)")
    st.add_argument("--record-frames", action="store_true", help="keep every picture the model gets (local disk only)")
    st.add_argument("--no-shortcut", action="store_true", help="do not register Meta+Shift+Esc (Cmd+Shift+Esc on a Mac) as the stop key")
    st.add_argument("--trust-my-words", action="store_true", help="do what the task itself names (book, send, delete ...) without asking; "
                    "paying, deleting for good, passwords, commands and private file contents going to a web page are still asked")
    st.add_argument("--access", choices=["careful", "normal", "full"], help="careful: asks before anything that cannot be undone; "
                    "normal: the same as --trust-my-words; full: never asks, does what your words cover (sudo and paying too) and "
                    "leaves out, and lists, steps they do not cover")
    st.add_argument("--phone", action="store_true", help="control OpenView from your phone on the same Wi-Fi (pair with: openview phone)")
    st.add_argument("--phone-no-screen", action="store_true", help="the phone does not see the screen")
    st.set_defaults(fn=cmd_start)
    mc = sub.add_parser("mcp", help="serve OpenView to coding agents (Claude Code, Cursor, Codex, Kiro) over MCP on stdio; "
                                    "risky steps still wait for your yes on the screen")
    mc.add_argument("--print-config", action="store_true", help="print the lines to paste into Claude Code, Cursor, Codex and Kiro")
    mc.add_argument("--model", default=None, help=MODEL_HELP)
    mc.add_argument("--service", metavar="NAME", help="start with this saved cloud service (openview key --list)")
    mc.add_argument("--protect", action="append", help="folder that Rewind snapshots before each task (repeatable)")
    mc.add_argument("--blackout-app", action="append", help="app the model and the client never see (repeatable)")
    mc.add_argument("--blackout-title", action="append", help="window title pattern the model and the client never see (repeatable)")
    mc.add_argument("--hide-open-windows", action="store_true", help="hide the programs that are open now")
    mc.add_argument("--my-browser", action="store_true", help="let tasks use your own browser with your logins (default: a separate one)")
    mc.add_argument("--phone", action="store_true", help="also answer the questions on your paired phone")
    mc.add_argument("--dry-run", action="store_true", help=DRY_HELP)
    mc.add_argument("--mouse-speed", choices=MOUSE_SPEEDS, default="fast", help=MOUSE_HELP)
    mc.add_argument("--grounding", choices=GROUNDINGS, default="auto", help=GROUNDING_HELP)
    mc.add_argument("--background", action="store_true", help="Linux: work in a desktop of its own (a second, invisible KWin) while you keep the mouse and keyboard; the island shows a live picture of it")
    mc.set_defaults(fn=cmd_mcp)
    ph = sub.add_parser("phone", help="the QR code that pairs your phone")
    ph.add_argument("--new", action="store_true", help="a new code; phones paired before must scan it again")
    ph.add_argument("--unlock-pin", action="store_true", help="let the paired phone unlock this computer's locked screen with a PIN (Linux; asks for the PIN)")
    ph.add_argument("--no-unlock", action="store_true", help="switch unlock from the phone off")
    ph.add_argument("--window", action="store_true", help="show it in a window")
    ph.set_defaults(fn=cmd_phone)
    rw = sub.add_parser("rewind", help="list sessions, or show and undo what one changed")
    rw.add_argument("session", nargs="?")
    rw.add_argument("--snapshot", type=int, default=0)
    rw.add_argument("--path", help="only this file (path inside the protected folder)")
    rw.add_argument("--yes", action="store_true")
    rw.add_argument("-n", type=int, default=10)
    rw.set_defaults(fn=cmd_rewind)
    wc = sub.add_parser("changes", help="what the last task changed in your files, line by line, and put back single changes")
    wc.add_argument("session", nargs="?", help="an earlier task (--list shows them)")
    wc.add_argument("--text", action="store_true", help="in the terminal instead of a window")
    wc.add_argument("--list", action="store_true", help="the last tasks that changed something")
    wc.add_argument("--back", metavar="NAME", help="put back only this file or folder")
    wc.set_defaults(fn=cmd_changes)
    lg = sub.add_parser("log", help="what OpenView saw and did")
    lg.add_argument("session", nargs="?")
    lg.add_argument("-n", type=int, default=10)
    lg.add_argument("--all", action="store_true", help="include evaluation runs")
    lg.set_defaults(fn=cmd_log)
    sub.add_parser("overlay").set_defaults(fn=lambda a: __import__("tandem.overlay", fromlist=["x"]).main())      # the island's own process in the packaged app
    sub.add_parser("doctor", help="check that this machine has what OpenView needs").set_defaults(fn=cmd_doctor)
    ey = sub.add_parser("eyes", help="download the text reader for pictures (31 MB), so OpenView can read windows that do not tell their text")
    ey.add_argument("--find", action="store_true", help="also the model that finds things without words, like a gear icon (3.4 GB, through Ollama)")
    ey.set_defaults(fn=cmd_eyes)
    ky = sub.add_parser("key", help="save the API key for --model deepseek (from DeepSeek, or from another service with --api-url)")
    ky.add_argument("--api-url", metavar="URL", help="the key is from another service with an OpenAI-style API, for example https://api.example.com/v1")
    ky.add_argument("--api-model", metavar="NAME", help="the model's name at that service")
    ky.add_argument("--pictures", action="store_true", help="that model can see pictures, so send the window's picture too")
    ky.add_argument("--no-pictures", action="store_true", help="never send pictures to it (with --provider)")
    ky.add_argument("--provider", metavar="NAME", help="add a known service: anthropic, openai, gemini, openrouter, groq, mistral, deepseek, xai, "
                    "together, fireworks, ollama, lmstudio, runcomputer, numes, freepi, custom (the key is asked, the model picked from its list)")
    ky.add_argument("--providers", action="store_true", help="list the known services")
    ky.add_argument("--name", metavar="NAME", help="save one more service under this name (for example numes); it is used when the one before it refuses")
    ky.add_argument("--list", action="store_true", help="show the saved services in the order they are tried")
    ky.add_argument("--delete", action="store_true")
    ky.set_defaults(fn=cmd_key)
    sub.add_parser("forget-permission", help="delete the saved screen-sharing permission").set_defaults(fn=cmd_forget)
    a = p.parse_args(argv)
    if WINDOWS:
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(errors="replace")   # output that goes to a file may not know every sign
    sys.exit(a.fn(a) or 0)


if __name__ == "__main__":
    main()
