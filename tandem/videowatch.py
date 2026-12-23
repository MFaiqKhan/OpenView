"""Watch a video that plays on the screen: what is said and what is shown, as a timeline the model can read.

The model sees one still picture per step, every few seconds, and hears nothing. That misses most of a
video. Here OpenView does the watching on this computer, without a model call per second:

  sound    the computer's own sound (the default speaker's monitor), 16 kHz mono, written to text by the speech model (speech.py)
           with times. Linux (PipeWire/PulseAudio) only; on Windows the timeline has pictures only.
  pictures the window in front, as the model would see it (hidden windows painted over), looked at twice a
           second; a picture is kept when it differs from the last kept one (a new scene, a new slide)
  words    the text on kept pictures (slides, captions, titles), when the text reader is installed

It ends after `seconds`, on Stop, when the user takes the mouse or says "pause", or when the picture has not
changed and the sound has been silent for `calm_end` seconds (the video ended or was paused).

What it gives back: a timeline "[0:12] said: ..." / "[0:15] on screen: ...", a contact sheet of the kept
pictures (one picture with up to 12 frames and their times) and the files it wrote. Everything stays on this
computer; only the timeline (and the sheet, for a model that sees pictures) goes to the model.

Privacy: the sound is the whole computer's sound, not only the window in front. Hidden windows are painted
over in the pictures, but a call or music in another program would be heard too.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np

RATE = 16000
LOOK_EVERY = 0.5          # seconds between two looks at the screen
NEW_SCENE = 7.0           # mean difference (0-255) of the small grey picture that counts as a new scene
STILL = 1.2               # below this the picture did not move
QUIET_RMS = 0.004         # sound below this is silence
MAX_KEPT = 60
SHEET = 12

_stt = None
_stt_lock = threading.Lock()


def clock(t: float) -> str:
    t = max(0, int(t))
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


PLAYER_TIME = re.compile(r"\b(\d{1,2}(?::\d{2}){1,2})\s*/\s*(\d{1,2}(?::\d{2}){1,2})\b")


def seconds_of(text: str) -> float | None:
    """'6:57' or '1:02:05' -> seconds; None if it is not a clock."""
    m = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))(?::(\d{2}))?\s*", text or "")
    if not m:
        return None
    a, b, c = m.group(1), m.group(2), m.group(3)
    return int(a) * 3600 + int(b) * 60 + int(c) if c is not None else int(a) * 60 + int(b)


def player_time(words: list[str]) -> float | None:
    """The player's own clock read on the screen ("6:57 / 9:38"): where the video was in that picture."""
    for w in words:
        m = PLAYER_TIME.search(w or "")
        if m:
            return seconds_of(m.group(1))
    return None


def small_grey(frame: np.ndarray) -> np.ndarray:
    """The picture at about 128x72, colours kept (a red slide after a blue one of the same brightness is a new scene)."""
    f = np.asarray(frame, dtype=np.float32)
    if f.ndim == 2:
        f = f[..., None]
    f = f[..., :3]
    h, w = f.shape[:2]
    sy, sx = max(1, h // 72), max(1, w // 128)
    f = f[: h - h % sy, : w - w % sx]
    return f.reshape(f.shape[0] // sy, sy, f.shape[1] // sx, sx, f.shape[2]).mean(axis=(1, 3))


def monitor_device() -> str | None:
    """The default speaker's monitor: what the computer plays."""
    if sys.platform == "win32" or not shutil.which("pactl"):
        return None
    try:
        r = subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return None
    sink = r.stdout.strip()
    return sink + ".monitor" if sink else None


class Sound:
    """The computer's sound as 16 kHz mono float32, read live (so silence can end the watch)."""

    def __init__(self, device: str | None):
        self.device, self.chunks, self.proc, self.error = device, [], None, ""
        self._t = None

    def start(self) -> "Sound":
        if not self.device:
            self.error = "no sound: " + ("Windows" if sys.platform == "win32" else "no PipeWire/PulseAudio speaker found")
            return self
        if not shutil.which("ffmpeg"):
            self.error = "no sound: ffmpeg is missing"
            return self
        try:
            self.proc = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "pulse",
                                          "-i", self.device, "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
                                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError as e:
            self.error = f"no sound: {e}"
            return self
        self._t = threading.Thread(target=self._read, daemon=True)
        self._t.start()
        return self

    def _read(self):
        while self.proc and self.proc.stdout:
            b = self.proc.stdout.read(RATE // 5 * 2)        # 0.2 s
            if not b:
                return
            self.chunks.append(np.frombuffer(b[: len(b) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0)

    def level(self, seconds: float) -> float:
        n = max(1, int(seconds / 0.2))
        recent = self.chunks[-n:]
        if not recent:
            return 0.0
        a = np.concatenate(recent)
        return float(np.sqrt(np.mean(a * a))) if a.size else 0.0

    def stop(self) -> np.ndarray:
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self._t:
            self._t.join(2)
        return np.concatenate(self.chunks) if self.chunks else np.zeros(0, np.float32)


class _Whisper:
    """For videos in other languages: TANDEM_VIDEO_STT=small (any Whisper model), needs the package faster-whisper."""

    def __init__(self, name: str):
        from faster_whisper import WhisperModel
        self.model = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=max(1, (os.cpu_count() or 4) // 2))

    def hear(self, audio: np.ndarray, name: bool = False):
        from .speech import Heard, Word
        segs, _ = self.model.transcribe(audio, beam_size=1, temperature=0.0, condition_on_previous_text=False, vad_filter=True)
        return Heard(words=[Word(w, 1.0, s.start) for s in segs if s.no_speech_prob < 0.8 for w in s.text.split()])


def stt_model():
    """The speech model the microphone uses, or the Whisper model that TANDEM_VIDEO_STT names."""
    global _stt
    with _stt_lock:
        if _stt is None:
            from .speech import shared
            _stt = _Whisper(os.environ["TANDEM_VIDEO_STT"]) if os.environ.get("TANDEM_VIDEO_STT") else shared()
        return _stt


def speech_lines(audio: np.ndarray, model=None) -> list[tuple[float, str]]:
    """(start second, words) for what was said."""
    if audio.size < RATE // 2 or float(np.sqrt(np.mean(audio * audio))) < QUIET_RMS:
        return []
    out, last = [], -9.0                    # a line for every sentence, and after every pause
    for w in (model or stt_model()).hear(audio, name=False).words:
        if out and not re.search(r"[.!?]$", out[-1][1]) and w.at - last < 1.6 and len(out[-1][1]) < 220:
            out[-1] = (out[-1][0], f"{out[-1][1]} {w.text}")
        else:
            out.append((w.at, w.text))
        last = w.at
    return out


def contact_sheet(kept: list[tuple[float, np.ndarray]], n: int = SHEET, width: int = 1280) -> np.ndarray | None:
    """Up to n kept pictures, evenly chosen, in a grid with their times."""
    if not kept:
        return None
    from PIL import Image, ImageDraw
    pick = kept if len(kept) <= n else [kept[round(i * (len(kept) - 1) / (n - 1))] for i in range(n)]
    cols = 1 if len(pick) == 1 else 2 if len(pick) <= 4 else 3 if len(pick) <= 9 else 4
    rows = -(-len(pick) // cols)
    cw = width // cols
    h0, w0 = pick[0][1].shape[:2]
    ch = max(1, round(cw * h0 / w0))
    sheet = Image.new("RGB", (cw * cols, ch * rows), (20, 20, 20))
    d = ImageDraw.Draw(sheet)
    for i, (t, f) in enumerate(pick):
        im = Image.fromarray(np.ascontiguousarray(f[..., :3])).resize((cw - 4, ch - 4))
        x, y = i % cols * cw + 2, i // cols * ch + 2
        sheet.paste(im, (x, y))
        label = clock(t)
        d.rectangle((x, y, x + 9 * len(label) + 8, y + 20), fill=(0, 0, 0))
        d.text((x + 4, y + 4), label, fill=(255, 255, 255))
    return np.asarray(sheet)


def timeline(said: list[tuple[float, str]], shown: list[tuple[float, str]], scenes: list[float], limit: int = 7000) -> str:
    rows = [(t, 0, f"said: {s}") for t, s in said] + [(t, 1, f"on screen: {s}") for t, s in shown]
    if not shown:
        rows += [(t, 2, "new scene") for t in scenes]
    rows.sort()
    out = "\n".join(f"[{clock(t)}] {s}" for t, _, s in rows)
    if len(out) > limit:
        out = out[: limit // 2] + "\n[... middle cut ...]\n" + out[-limit // 2:]
    return out


class VideoWatch:
    """frame: () -> RGB picture of what the model may see (hidden windows painted); area: () -> (x0, y0, x1, y1) in it."""

    def __init__(self, frame, area=None, read_text=None, stop=None, hands=None, deadline: float | None = None,
                 status=None, out_dir: Path | None = None, sound: Sound | None = None, stt=None, calm_end: float = 8.0,
                 look_every: float = LOOK_EVERY):
        self.frame, self.area, self.read_text = frame, area, read_text
        self.stop = stop or threading.Event()
        self.hands = hands or (lambda since: False)
        self.deadline, self.status, self.out_dir = deadline, status or (lambda text: None), out_dir
        self.sound = sound if sound is not None else Sound(monitor_device())
        self.stt, self.calm_end, self.look_every = stt, calm_end, look_every
        self.kept: list[tuple[float, np.ndarray]] = []
        self.sheet = None
        self.files: list[str] = []

    def _cut(self, f):
        if self.area is None:
            return f
        x0, y0, x1, y1 = self.area()
        c = f[y0:y1, x0:x1]
        return c if c.size else f

    def run(self, seconds: float = 60.0, start: float | None = None) -> dict:
        """start: where the video was when watching began, by its own clock (None: read the player's clock on the
        kept pictures if it shows, else count from 0). The timeline then gives the video's own times."""
        t0 = time.time()
        end = t0 + max(3.0, float(seconds))
        if self.deadline is not None:
            end = min(end, self.deadline)
        self.sound.start()
        last_kept, last, still_since, why = None, None, t0, "the time was up"
        shown_at = -99.0
        scenes = []
        try:
            while time.time() < end:
                if self.stop.is_set():
                    why = "stopped"
                    break
                if self.hands(t0):
                    why = "the user took over"
                    break
                try:
                    f = self._cut(self.frame())
                except Exception:  # noqa: BLE001
                    f = None
                now = time.time() - t0
                if f is not None:
                    g = small_grey(f)
                    if last is not None and g.shape == last.shape and float(np.abs(g - last).mean()) > STILL:
                        still_since = time.time()
                    last = g
                    if last_kept is None or g.shape != last_kept.shape or float(np.abs(g - last_kept).mean()) > NEW_SCENE:
                        last_kept = g
                        scenes.append(now)
                        if len(self.kept) < MAX_KEPT:
                            self.kept.append((now, np.array(f)))
                if now - shown_at >= 2.0:
                    # every 2 s, not only on a new scene: a talk in front of one board keeps 1 scene for minutes
                    shown_at = now
                    hearing = "sound on" if self.sound.proc is not None and self.sound.level(2.0) >= QUIET_RMS else "silent"
                    self.status(f"Watching for {clock(now)} · {len(self.kept)} scene{'s' if len(self.kept) != 1 else ''} · {hearing}")
                quiet = self.sound.proc is None or self.sound.level(self.calm_end) < QUIET_RMS
                if now > self.calm_end and time.time() - still_since > self.calm_end and quiet:
                    why = "the picture stood still and it was silent (the video ended or is paused)"
                    break
                time.sleep(self.look_every)
        finally:
            audio = self.sound.stop()
        watched = time.time() - t0
        self.status("Writing down what was said")
        said, err = [], self.sound.error
        try:
            said = speech_lines(audio, self.stt)
        except Exception as e:  # noqa: BLE001
            err = f"the speech could not be written down: {e}"
        shown, seen = [], set()
        if self.read_text is not None:
            for t, f in self.kept:
                try:
                    words = [w.strip() for w in self.read_text(f) if w and len(w.strip()) > 1]   # lone letters are noise
                except Exception:  # noqa: BLE001
                    continue
                new = [w for w in words if w.lower() not in seen]
                seen.update(w.lower() for w in words)
                if new:
                    shown.append((t, " | ".join(new)[:300]))
        offset, how = (start, "given") if start is not None else (None, "")
        if offset is None and self.read_text is not None:
            for t, f in self.kept:
                try:
                    pt = player_time(self.read_text(f))
                except Exception:  # noqa: BLE001
                    pt = None
                if pt is not None:
                    offset, how = max(0.0, pt - t), "read from the player"
                    break
        if offset:
            said = [(t + offset, x) for t, x in said]
            shown = [(t + offset, x) for t, x in shown]
            scenes = [t + offset for t in scenes]
            self.kept = [(t + offset, f) for t, f in self.kept]
        self.sheet = contact_sheet(self.kept)
        if self.out_dir is not None:
            self._save(audio)
        return {"seconds": round(watched, 1), "why": why, "start": offset or 0.0, "clock": how or "from the start of this watch", "said": said, "shown": shown, "scenes": scenes,
                "timeline": timeline(said, shown, scenes), "sound": "" if self.sound.proc else err or self.sound.error,
                "error": err if self.sound.proc else "", "files": self.files}

    def _save(self, audio: np.ndarray):
        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            if audio.size:
                p = self.out_dir / "video-sound.wav"
                with wave.open(str(p), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(RATE)
                    w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
                self.files.append(str(p))
            if self.sheet is not None:
                from PIL import Image
                p = self.out_dir / "video-sheet.png"
                Image.fromarray(self.sheet).save(p)
                self.files.append(str(p))
        except OSError:
            pass
