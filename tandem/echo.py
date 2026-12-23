"""Talking over OpenView: echo cancellation through PipeWire's own module (WebRTC), so the microphone stays open while
OpenView speaks and "stop" or "no, the other one" is heard at once.

How it works: PipeWire's echo-cancel module makes a speaker (a sink) and a cleaned microphone (a source). OpenView plays
its voice into that speaker, so the canceller knows what to take out, and listens to the cleaned microphone.
Without such a pair OpenView mutes its microphone while it speaks, as before.

  auto  use an echo-cancel pair that PipeWire already has (the user's own config); else mute while speaking
  load  load PipeWire's module for this session (pactl load-module), and unload it when OpenView ends
  off   mute while speaking

Nothing here changes PipeWire's configuration files. "load" adds a module to the running sound server until OpenView
ends (or the user logs out).
"""
from __future__ import annotations

import glob
import json
import re
import shutil
import subprocess
import sys

SOURCE, SINK = "openview-echo-cancel-source", "openview-echo-cancel-sink"
MODES = ("auto", "load", "off")


def _props(dump: list) -> list[dict]:
    return [((o.get("info") or {}).get("props") or {}) for o in dump if o.get("type") == "PipeWire:Interface:Node"]


def nodes(dump: list | None = None) -> list[dict]:
    """The properties of every PipeWire node (pw-dump), or [] without PipeWire."""
    if dump is None:
        if sys.platform == "win32" or not shutil.which("pw-dump"):
            return []
        try:
            dump = json.loads(subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=5).stdout or "[]")
        except (OSError, ValueError, subprocess.SubprocessError):
            return []
    return _props(dump)


def _is_ec(p: dict) -> bool:
    text = " ".join(str(p.get(k) or "") for k in ("node.name", "node.description", "node.nick", "media.name")).lower()
    return bool(re.search(r"echo[\s_-]?cancel|\baec\b", text))


def find(props: list[dict] | None = None) -> dict | None:
    """An echo-cancelled microphone and the speaker that feeds it: {"source": name, "sink": name}, or None.
    Our own names come first, then any other pair (from the user's own PipeWire config)."""
    props = nodes() if props is None else props
    src = [p["node.name"] for p in props if p.get("media.class") == "Audio/Source" and p.get("node.name") and _is_ec(p)]
    snk = [p["node.name"] for p in props if p.get("media.class") == "Audio/Sink" and p.get("node.name") and _is_ec(p)]
    if not src or not snk:
        return None
    pick = lambda xs, ours: ours if ours in xs else xs[0]   # noqa: E731
    return {"source": pick(src, SOURCE), "sink": pick(snk, SINK)}


def module_available() -> bool:
    return bool(glob.glob("/usr/lib*/pipewire-0.3/libpipewire-module-echo-cancel.so") +
                glob.glob("/usr/lib/*/pipewire-0.3/libpipewire-module-echo-cancel.so"))


def load(mic: str | None = None) -> int | None:
    """Load the module into the running sound server for this session. Its number, or None if that did not work."""
    if not shutil.which("pactl"):
        return None
    args = ["pactl", "load-module", "module-echo-cancel", "aec_method=webrtc", f"source_name={SOURCE}", f"sink_name={SINK}"]
    if mic:
        args.append(f"source_master={mic}")
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    out = r.stdout.strip()
    return int(out) if r.returncode == 0 and out.isdigit() else None


def unload(index: int):
    try:
        subprocess.run(["pactl", "unload-module", str(index)], capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


class Setup:
    """What one OpenView session uses: the pair, or nothing (then the microphone is muted while OpenView speaks)."""

    def __init__(self, mode: str = "auto", mic: str | None = None, log=print):
        self.mode = mode if mode in MODES else "auto"
        self.mic, self.log = mic, log
        self.loaded: int | None = None
        self.pair: dict | None = None
        self.why = ""

    def resolve(self, wait: float = 3.0) -> dict | None:
        if self.mode == "off" or sys.platform in ("win32", "darwin"):
            self.why = "off" if self.mode == "off" else "not on Windows and the Mac"
            return None
        have = find()
        if have and not (self.mic and self.mode == "auto"):     # a chosen microphone is not what that pair listens to
            self.pair, self.why = have, "PipeWire's echo cancellation"
            return self.pair
        if self.mode != "load":
            self.why = ("a microphone was chosen with --mic; --echo-cancel load cancels the echo on it" if have else
                        "no echo cancellation in PipeWire" + ("; --echo-cancel load switches it on for a session" if module_available() else ""))
            return None
        self.loaded = load(self.mic)
        if self.loaded is None:
            self.why = "PipeWire's echo-cancel module could not be loaded"
            return None
        import time
        t0 = time.time()
        while time.time() - t0 < wait:          # the new nodes take a moment to appear
            have = find()
            if have and have["source"] == SOURCE:
                self.pair, self.why = have, "PipeWire's echo cancellation, loaded for this session"
                return self.pair
            time.sleep(0.1)
        self.close()
        self.why = "the echo-cancel module loaded, but its microphone did not appear"
        return None

    def close(self):
        if self.loaded is not None:
            unload(self.loaded)
            self.loaded = None


def status() -> tuple[bool, str]:
    """For openview doctor: can the user talk over OpenView?"""
    if sys.platform in ("win32", "darwin"):
        return False, "only on Linux so far: the microphone is muted while OpenView speaks"
    have = find()
    if have:
        return True, f"echo cancellation is on in PipeWire ({have['source']})"
    if module_available():
        return False, ("start with --echo-cancel load (or Settings, Voice, Talk over OpenView) to switch on PipeWire's echo "
                       "cancellation for a session; without it the microphone is muted while OpenView speaks")
    return False, "PipeWire's echo-cancel module is not installed; the microphone is muted while OpenView speaks"


WORD = re.compile(r"[a-z0-9']+")


def echoes(heard: str, saying: str, share: float = 0.6) -> bool:
    """Is what the microphone heard OpenView's own voice coming back (what the canceller left)? Most of its words
    are words OpenView is saying. Nothing at all counts as an echo too."""
    words = [w for w in WORD.findall((heard or "").lower()) if len(w) > 1]
    if not words:
        return True
    said = set(WORD.findall((saying or "").lower()))
    return bool(said) and sum(w in said for w in words) / len(words) >= share


def strip(heard: str, saying: str, run: int = 2) -> str:
    """The heard words without OpenView's own: every stretch of two or more words in the order OpenView says them is
    taken out. While it says "I found three flights to Lisbon. The cheapest ..." the microphone hears both voices at
    once, and "I found three flights to Lisbon. Stop." is left as "Stop.". A single word is kept ("stop" may be in its
    sentence too). A person who repeats two of its words in its order while it speaks is not heard there."""
    said = WORD.findall((saying or "").lower())
    toks = list(re.finditer(WORD.pattern, heard or "", re.I))
    if not said or not toks:
        return (heard or "").strip()
    at: dict[str, list[int]] = {}
    for j, w in enumerate(said):
        at.setdefault(w, []).append(j)
    words = [m.group().lower() for m in toks]
    own = [False] * len(words)
    i = 0
    while i < len(words):
        best = 0
        for j in at.get(words[i], ()):
            n = 0
            while i + n < len(words) and j + n < len(said) and words[i + n] == said[j + n]:
                n += 1
            best = max(best, n)
        if best >= run:
            own[i:i + best] = [True] * best
            i += best
        else:
            i += 1
    if not any(own):
        return heard.strip()
    parts, i = [], 0
    while i < len(toks):
        if own[i]:
            i += 1
            continue
        k = i
        while k + 1 < len(toks) and not own[k + 1]:
            k += 1
        end = toks[k + 1].start() if k + 1 < len(toks) else len(heard)
        tail = re.match(r"[^\w\s]*", heard[toks[k].end():end]).group()     # the stop after the last word: "Stop."
        parts.append(heard[toks[i].start():toks[k].end()] + tail)
        i = k + 1
    return " ".join(parts).strip()
