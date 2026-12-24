"""The user's own browser, with their profile and their tabs. Only after they said yes to it.

A Chrome that was started without accessibility cannot be read, and that cannot be switched on later (measured
with Chrome 156). Then the words are read from its picture (eyes.py). Without that part OpenView only opens pages there,
with the keyboard. It never types or clicks blindly.
"""
from __future__ import annotations

import contextlib
import json
import re
import subprocess
import time
from urllib.parse import quote

from . import mac, osp
from .osp import os
from .safety import CONFIRM, Decision

NAMES = {"chrome": "Chrome", "chromium": "Chromium", "firefox": "Firefox", "edge": "Edge", **({"safari": "Safari"} if osp.MAC else {})}
ABOUT = re.compile(r"\b(chrome|chromium|firefox|microsoft edge|browser|tabs?)\b", re.I)
NEW_TAB = re.compile(r"\b(new|another|separate|fresh|second)\s+(\w+\s+){0,3}(tab|window)\b", re.I)
OPEN_TAB = re.compile(r"\b(current|currently open|this|same|existing|active|my|(already|the) open(ed)?)\s+(\w+\s+){0,3}tab\b"
                      r"|\btab\b.{0,25}\b(already|currently|is|i have|i've|i had)\s+(already\s+|currently\s+)?open(ed)?\b"
                      r"|\b(open(ed)?|is)\s+in\s+(the|a|my|that|one)\s+(\w+\s+)?tab\b"          # "my twitter opened in the tab"
                      r"|\b(that|which|i)\s+(is|i\s+have|have|had)?\s*(already\s+)?open(ed)?\b(?!\s+(a|an|the|new)\b)", re.I)
# the page that is open now is what the task is about ("reply to this post", "scroll down", "what does it say here")
THIS_PAGE = re.compile(r"\b(this|that|these|current|same|(already|currently) open|opened)\s+(\w+\s+){0,3}(page|site|website|video|article|post|thread|chat|form|e?mail|message|conversation|song|"
                       r"picture|photo|window|table|list|result|link|button)s?\b|\b(right )?here\b|\bon (my|the) screen\b|\bi('m| am|'ve| have)( got)? (looking|reading|watching|open)\b"
                       r"|\b(what|which|how many|all|close|list|my)\b.{0,20}\btabs?\b|^\W*(please\s+)?(scroll|click|press|reply|go back|reload|refresh|zoom|pause|close|mute|unmute)\b", re.I)
NO_TITLE = {"google", "chrome", "chromium", "firefox", "mozilla", "microsoft", "edge", "with", "from", "your", "this", "that", "page", "home", "tab"}
HOST = re.compile(r"^(www\.)?[\w-]+(\.[\w-]+)*\.[a-z]{2,}(:\d+)?([/?#]\S*)?$", re.I)
WHY = "you are logged in there, and the model can then read the pages it opens there and the tab names. Cancel = a separate, empty browser"
BLIND = ("This window cannot be read: the browser was started without it. Here you can only open pages. "
         "If GOAL is only to open a page, reply done now. If it needs more, reply ask: "
         "\"Please quit the browser completely and ask me to open it again, then I can read and click in it.\"")


def kind_of(app: str) -> str:
    """Which browser a window class belongs to, or nothing."""
    app = (app or "").lower()
    return next((k for k, cls in (("edge", "msedge"), ("edge", "microsoft-edge"), ("edge", "microsoft edge"), ("safari", "safari"), ("chromium", "chromium"), ("chrome", "chrome"), ("firefox", "firefox"))
                 if cls in app), "")


def named_kind(text: str) -> str:
    """The one browser the user names."""
    found = {k for k in NAMES if re.search(rf"\b{k}\b", text, re.I)}
    return found.pop() if len(found) == 1 else ""


def default_kind() -> str:
    """The browser that links open in on this computer."""
    try:
        if osp.WINDOWS:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice") as k:
                said = winreg.QueryValueEx(k, "ProgId")[0].lower()
            return "edge" if "msedge" in said else "firefox" if "firefox" in said else "chrome" if "chrome" in said else "edge"
        if osp.MAC:
            return kind_of(mac.default_browser()) or "safari"
        said = subprocess.run(["xdg-settings", "get", "default-web-browser"], capture_output=True, text=True, timeout=5).stdout
        return kind_of(said) or "firefox"
    except (OSError, subprocess.SubprocessError):
        return "edge" if osp.WINDOWS else "firefox"


def profile_root(kind: str) -> str:
    """Where that browser keeps the user's profiles."""
    if osp.WINDOWS:
        base = {"chrome": ("LOCALAPPDATA", "Google/Chrome/User Data"), "edge": ("LOCALAPPDATA", "Microsoft/Edge/User Data"),
                "chromium": ("LOCALAPPDATA", "Chromium/User Data"), "firefox": ("APPDATA", "Mozilla/Firefox")}[kind]
        return os.path.join(os.environ.get(base[0]) or "C:/", base[1])
    if osp.MAC:
        return os.path.expanduser("~/Library/" + {"chrome": "Application Support/Google/Chrome", "edge": "Application Support/Microsoft Edge", "chromium": "Application Support/Chromium",
                                                  "firefox": "Application Support/Firefox", "safari": "Safari"}[kind])
    conf = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    if kind == "firefox":
        old = os.path.expanduser("~/.mozilla/firefox")
        return old if os.path.isdir(old) else os.path.join(conf, "mozilla/firefox")
    return os.path.join(conf, {"chrome": "google-chrome", "edge": "microsoft-edge", "chromium": "chromium"}[kind])


def profiles(kind: str) -> dict[str, list[str]]:
    """Folder of each Chrome profile -> the names it has. Read here only, never sent to the model."""
    if kind in ("firefox", "safari"):
        return {}
    try:
        with open(os.path.join(profile_root(kind), "Local State"), encoding="utf-8") as f:
            info = json.load(f)["profile"]["info_cache"]
        return {d: [x for x in (p.get("name"), p.get("gaia_name"), p.get("gaia_given_name"), p.get("user_name"), (p.get("user_name") or "").split("@")[0]) if x]
                for d, p in info.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def switch_accessibility_on() -> bool:
    """The desktop's own switch (org.gnome.desktop.interface toolkit-accessibility), which Chromium browsers and GTK
    programs read when they start: with it on, a browser started later, also by the session after a reboot, can be
    read. Undo with: gsettings reset org.gnome.desktop.interface toolkit-accessibility"""
    try:
        now = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "toolkit-accessibility"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        if now == "true":
            return False
        subprocess.run(["gsettings", "set", "org.gnome.desktop.interface", "toolkit-accessibility", "true"], timeout=5)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def last_profile(kind: str) -> str:
    """The profile used last. Without it a Chrome with several profiles starts with the question who is using it."""
    try:
        with open(os.path.join(profile_root(kind), "Local State"), encoding="utf-8") as f:
            return str(json.load(f)["profile"]["last_used"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def named_profile(text: str, have: dict[str, list[str]]) -> str:
    """The profile the user names, when they speak of a profile or an account. The longest name wins."""
    if not re.search(r"\b(profile|account)\b", text, re.I):
        return ""
    hits = sorted(((len(n), d) for d, names in have.items() for n in names if len(n) > 1 and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text, re.I)), reverse=True)
    best = {d for n, d in hits if n == hits[0][0]}
    return best.pop() if len(best) == 1 else ""


def in_open_tab(text: str) -> bool:
    """Does the user mean the tab that is open now, and not a new one?"""
    return bool(OPEN_TAB.search(text)) and not NEW_TAB.search(text)


def about_this_page(text: str, title: str) -> bool:
    """Is the task about the page that is open now? Then the model has to see it. Otherwise it is nobody's business: it can be a bank or a chat."""
    if in_open_tab(text) or THIS_PAGE.search(text) and not NEW_TAB.search(text):
        return True
    said = {w.lower() for w in re.findall(r"\w{4,}", re.sub(r"https?://\S+|~?/\S+", " ", text))}
    return bool(said & {w.lower() for w in re.findall(r"\w{4,}", title)} - NO_TITLE)


def address(arg: str) -> str:
    """What to type into the address bar."""
    if not arg or "://" in arg:
        return arg
    if HOST.match(arg) and not os.path.lexists(arg):
        return "https://" + arg
    return "file://" + ("/" if osp.WINDOWS else "") + quote(arg.replace("\\", "/"), safe="/:") if osp.is_path(arg) else arg


class OwnBrowser:
    """The part of the agent that works with the user's own browser."""

    def _own_windows_of(self, kind: str = "") -> list[dict]:
        """The user's own browser windows, the one on top last. OpenView's browser has a profile of its own."""
        tandems = getattr(self.launcher, "tandems", None)
        if tandems is None:
            return []
        return [w for w in self.b.windows() if (k := kind_of(w["app"])) and kind in ("", k) and not tandems(w["pid"])
                and w["title"] not in ("Google Chrome", "Chromium", "Microsoft Edge")]   # the list of profiles is no window to work in

    def _is_users_browser(self, w: dict) -> bool:
        tandems = getattr(self.launcher, "tandems", None)
        return tandems is not None and bool(kind_of(w["app"])) and not tandems(w.get("pid"))

    def _own_kind(self, app: str = "") -> str:
        top = self._own_windows_of()
        return named_kind(app) or named_kind(self.ledger.text) or (kind_of(top[-1]["app"]) if top else "") or default_kind()

    def _uses_own(self) -> bool:
        return bool(getattr(self.launcher, "my_browser", False)) and hasattr(self.launcher, "tandems")

    def _settle_browser(self, app: str = ""):
        """Own browser or a separate one? Asked when it first matters. A yes counts until OpenView closes, a no for this task."""
        if self.launcher is None or getattr(self.launcher, "my_browser", False) is not None or self._own_no:
            return
        kind = self._own_kind(app)
        if not self._own_windows_of(kind) and not os.path.isdir(profile_root(kind)):
            self._own_no = True   # there is nothing of the user's to use
            return
        self.on_status("waiting", "")
        yes = bool(self.on_confirm(Decision(CONFIRM, WHY, "own-browser"), {"action": "open_app", "app": f"your own {NAMES[kind]}"}))
        if yes:
            self.launcher.my_browser = True
        self._own_no = not yes
        self._rec.event("own_browser", browser=kind, allowed=yes)

    def _adopt(self, w: dict) -> bool:
        """Bring this window of the user's browser to the front. From now on the model may see it."""
        if not self._in_front(w):
            return False
        self.launcher.own_windows.add(w["id"])
        return True

    def _in_front(self, w: dict) -> bool:
        return bool(w["active"] or self.b.focus_window(w["title"], wid=w["id"]))

    def _start_in_own(self):
        """The task is about the browser: begin with the window the user has on top."""
        kind = self._own_kind()
        wins = self._own_windows_of(kind)
        if wins and not named_profile(self.ledger.text, profiles(kind)) and not self.teaching and (not self._hides() or self._page_meant(wins[-1])):
            self._adopt(wins[-1])

    def _page_meant(self, w: dict, text: str = "") -> bool:
        left = getattr(self.launcher, "left_open", {})
        return about_this_page(text or self.ledger.text, w["title"]) or left.get(w["id"]) == w["title"]

    def _leave_own(self):
        """The task is over: remember which page stands in the user's browser. If another one stands there at the next task, that one is the user's own again."""
        own = getattr(self.launcher, "own_windows", None)
        if own:
            with contextlib.suppress(Exception):         # the program may be closing
                self.launcher.left_open = {w["id"]: w["title"] for w in self.b.windows() if w["id"] in own}

    def _forget_own(self, goal: str):
        """A new task sees only what the last one left open, or what this task is about."""
        own = getattr(self.launcher, "own_windows", None)
        if own and self._hides():
            for w in self._own_windows_of():
                if w["id"] in own and not self._page_meant(w, goal):
                    own.discard(w["id"])

    def _in_own_window(self) -> bool:
        return self._front_id() in getattr(self.launcher, "own_windows", ())

    def _blind(self) -> bool:
        """The user's own browser is in front, and nothing in it can be read, not even from its picture."""
        return self._in_own_window() and not self.b.snapshot(max_elems=5) and not self.eyes.can_read()

    def _browser_line(self) -> str:
        """For the model, while the user's own browser is in use."""
        kind = self._own_kind()
        where = "in the tab that is open now" if in_open_tab(self.ledger.text) else "in a new tab"
        private = "" if self._in_own_window() or not self._hides() else " The page the user has open there is private and not shown to you; open_app comes first."
        return f'BROWSER: the user\'s own {NAMES[kind]}. open_app "{kind}" with a web address opens it {where}.{private}' + (" " + BLIND if self._blind() else "")

    def _open_own(self, app: str, arg: str) -> str:
        kind = self._own_kind(app)
        name, url, have = NAMES[kind], address(arg), profiles(kind)
        prof, wins = named_profile(self.ledger.text, have), self._own_windows_of(kind)
        if wins and not prof and self._restart_unreadable(kind, wins):
            wins = []          # it starts again below, readable, with the user's tabs back
        if prof or not wins:   # another profile has windows of its own, and a browser that OpenView starts can be read
            known = {w["id"]: w["title"] for w in wins}
            self.launcher(kind, *([url] if url else []), profile=prof or last_profile(kind))
            w = self._wait_own(kind, known)
            if w is None:
                return f"started {name}, but no window of it appeared"
            if not self._adopt(w):
                return f"error: {name} is open, but its window did not come to the front"
            where = f"a window of the user's own {name}" + (", with the profile they named" if prof else "")
            if getattr(self, "restarted_browser", ""):
                where += (f" (it could not be read, so OpenView closed {name} and started it again with its tabs; "
                          "pages it had open are back, text typed into them but not sent is gone)")
                self.restarted_browser = ""
            return self._own_result(f"opened {where}" + (f" with {url}" if url else ""))
        own = self.launcher.own_windows
        shown = not self._hides() or wins[-1]["id"] in own or self._page_meant(wins[-1])
        if not (self._adopt(wins[-1]) if shown else self._in_front(wins[-1])):
            return f"error: the window of {name} did not come to the front"
        if not url and shown:
            return self._own_result(f"the user's own {name} is in front")
        wid, here = self._front_id(), in_open_tab(self.ledger.text)
        if wid != wins[-1]["id"]:
            return "NOT done: a different window came to the front. Look at the screen again"
        self.b.key("ctrl+l" if here else "ctrl+t")
        time.sleep(0.3 if here else 0.6)
        self._keys_arrive()
        if not url:                  # the page that was open is the user's own business; its tab is still there
            own.add(wid)
            return self._own_result(f"the user's own {name} is in front with a new empty tab; the tabs that were open are still there")
        if self._type(url) < len(url) or self._front_id() != wid:
            return "NOT finished: something came in between. Look at the screen again"
        self.b.key("Delete")   # the rest of an older address that the browser added by itself
        before = self._front_title()
        self.b.key("Return")
        t0 = time.time()
        while time.time() - t0 < 8 and self._front_title() == before and not self.stop_event.is_set():
            time.sleep(0.1)
        time.sleep(0.6)
        if self._front_id() == wid:
            own.add(wid)             # only now: until here the user's own page stood there
        return self._own_result(f"opened {url} {'in the tab that was open' if here else 'in a new tab'} of the user's own {name}")

    def _restart_unreadable(self, kind: str, wins: list) -> bool:
        """The user's own browser was started while accessibility was off (after a reboot, by the session or by hand),
        so not one button in it can be read and every click would be a guess (21 December 2026: an X thread went in
        circles). Close it the clean way, so it keeps its tabs, switch the desktop's accessibility on for later starts,
        and let it start again from here, readable. Once per session; TANDEM_FIX_BROWSER=off turns it off."""
        if osp.WINDOWS or osp.MAC or os.environ.get("TANDEM_FIX_BROWSER", "auto") == "off" or getattr(self.launcher, "fixed_access", False):
            return False
        try:
            from . import a11y_linux
            pids = {w.get("pid") for w in wins if w.get("pid")}
            if not pids or any(a11y_linux.on_bus(p) for p in pids):
                return False
        except Exception:  # noqa: BLE001
            return False
        self.launcher.fixed_access = True
        switch_accessibility_on()
        for p in pids:
            try:
                os.kill(p, 15)           # a browser saves its open tabs when it is asked to end
            except OSError:
                pass
        t0 = time.time()
        while time.time() - t0 < 15 and any(os.path.exists(f"/proc/{p}") for p in pids):
            time.sleep(0.2)
        if any(os.path.exists(f"/proc/{p}") for p in pids):
            return False
        self.launcher.restore = True     # --restore-last-session: the tabs come back
        self.restarted_browser = NAMES[kind]
        return True

    def _wait_own(self, kind: str, known: dict, limit: float = 15.0) -> dict | None:
        """The window that is new, or whose page changed, after a browser was started."""
        t0 = time.time()
        while time.time() - t0 < limit and not self.stop_event.is_set():
            time.sleep(0.3)
            now = self._own_windows_of(kind)
            hit = next((w for w in reversed(now) if w["id"] not in known), None) or \
                (next((w for w in now if w["title"] != known.get(w["id"])), None) if time.time() - t0 > 2 else None)
            if hit:
                time.sleep(1.0)
                now = self._own_windows_of(kind)   # several windows can come back; the browser puts the last used one in front
                return next((w for w in now if w["active"] and w["id"] not in known), None) or next((w for w in now if w["id"] == hit["id"]), hit)
        return None

    def _own_result(self, said: str) -> str:
        said += f"; the window in front is now {self._front_title()!r}"
        if self._in_own_window() and not self.b.snapshot(max_elems=5):
            self._wake()
        t0 = time.time()
        while self._blind():      # a browser that has just started needs a moment
            if time.time() - t0 > 3:
                self.launcher.blind = True
                return f"{said}. {BLIND}"
            time.sleep(0.3)
        self.launcher.blind = False
        return said
