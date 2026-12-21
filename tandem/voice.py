"""Voice: microphone -> streaming VAD -> Whisper (partials + final), and local speech out.

Everything runs on this machine: Silero VAD and Whisper base.en on the CPU, Kokoro-82M
through a small node process. No push-to-talk: the listener finds speech by itself.
When idle, only speech addressed to OpenView starts a task (wake word); while a task runs,
any speech interrupts or steers it.
"""
from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SR = 16000
CHUNK = 512  # 32 ms

# "OpenView, ..." (the name), as Whisper writes it; the old name still works
WAKE = re.compile(r"^\s*(hey|hi|ok|okay)?[\s,]*(open[\s-]?view|open[\s-]?few|open[\s-]?you|opener view|tandem|tendem|tandum|tan dem|tandom)\b[\s,.!]*", re.I)
STOP = re.compile(r"^\s*((tandem|open[\s-]?view|open(?=\s*,))[\s,]*)?((and|ok|okay|no|please|just|hey|now|oh)[\s,]+)*(stop|cancel|abort|never mind|nevermind)"
                  r"([\s,]+(stop|it|that|this|now|please|there|wait|right now|tandem|openview|open view|working|typing))*[\s.,!]*$", re.I)
# "pause" holds the task until "continue"; "stop" ends it
HOLD = re.compile(r"^\s*((tandem|open[\s-]?view|open(?=\s*,))[\s,]*)?((and|ok|okay|please|just|hey|now|oh)[\s,]+)*"
                  r"(pause|hold on|hold it|hang on|wait|wait a (sec|second|moment|minute|bit)|one (sec|second|moment)|"
                  r"give me a (sec|second|moment|minute)|take a break)"
                  r"([\s,]+(it|that|this|now|please|there|for now|for a (sec|second|moment|minute|bit)|a (sec|second|moment|minute|bit)|tandem|openview|open view|working))*[\s.,!]*$", re.I)
RESUME = re.compile(r"^\s*((tandem|open[\s-]?view)[\s,]*)?(continue|resume|go on|go ahead|keep going|carry on|unpause|you can go on|go back to work)\b[\s.!]*$", re.I)
YES = re.compile(r"^\s*(yes|yeah|yep|sure|ok|okay|do it|go ahead|confirm|approve|please do)"
                 r"([\s,.!]+(yes|yeah|sure|ok|okay|do it|go ahead|please|fine|that'?s fine|thanks|thank you|tandem|openview|open view))*[\s.,!]*$", re.I)
NO = re.compile(r"^\s*(no|nope|don't|do not|stop|cancel|never mind)\b", re.I)


# a sentence that cannot end here: somebody is still thinking about the rest
UNFINISHED = re.compile(r"(\b(and|or|but|then|to|the|a|an|in|into|on|of|with|from|for|as|at|my|called|named|that|which|if|when|so|because|is|are|it'?s|um+|uh+|like)[\s.]*"
                        r"|[,:;\-\u2014]|\.\.\.|\u2026)\s*$", re.I)
QUICK_PAUSE, PAUSE, LONG_PAUSE, LOOK = 0.32, 0.65, 1.4, 0.26   # seconds of silence; LOOK: the words are read already then
# talking over OpenView (Listener._person): a person starts this many times louder than the loudest rest of its voice,
# and goes on above ECHO_GOING times it; the first ECHO_WARMUP s of each answer only measure that rest
ECHO_LOUDER, ECHO_GOING, ECHO_WARMUP = 2.5, 1.2, 0.5


def pause_needed(text: str) -> float:
    """How much silence ends this sentence: hardly any after a plain command ("stop", "scroll down"), more when it
    breaks off in the middle."""
    from . import quick
    wake, rest = strip_wake(text)
    if not rest:
        return PAUSE
    if any(r.match(rest) for r in (STOP, HOLD, RESUME, YES, NO)) and len(rest.split()) <= 4 or wake and quick.parse(rest) is not None:
        return QUICK_PAUSE
    return LONG_PAUSE if UNFINISHED.search(rest) else PAUSE


class StreamingVAD:
    """Silero VAD with its recurrent state kept between chunks."""

    def __init__(self):
        from faster_whisper.vad import get_vad_model
        self.model = get_vad_model()
        self.reset()

    def reset(self):
        self.h = np.zeros((1, 1, 128), np.float32)
        self.c = np.zeros((1, 1, 128), np.float32)
        self.ctx = np.zeros(64, np.float32)

    def prob(self, chunk: np.ndarray) -> float:
        x = np.concatenate([self.ctx, chunk]).astype(np.float32)[None, :]
        out, self.h, self.c = self.model.session.run(None, {"input": x, "h": self.h, "c": self.c})
        self.ctx = chunk[-64:].astype(np.float32)
        return float(np.asarray(out).reshape(-1)[-1])


def _windows_mic(name: str | None, stopped: threading.Event):
    """The microphone on Windows, through PortAudio (the sounddevice package)."""
    import sounddevice as sd
    q: queue.Queue = queue.Queue(maxsize=200)
    device = int(name) if name and name.isdigit() else name
    rate = SR
    try:
        sd.check_input_settings(device=device, samplerate=SR, channels=1, dtype="float32")
    except sd.PortAudioError:   # some devices know only their own rate
        rate = int(sd.query_devices(device, "input")["default_samplerate"])

    def arrived(data, frames, when, status):
        if not q.full():
            q.put(data[:, 0].copy())
    rest = np.zeros(0, np.float32)
    with sd.InputStream(device=device, samplerate=rate, channels=1, dtype="float32", blocksize=round(CHUNK * rate / SR), callback=arrived):
        while not stopped.is_set():
            try:
                x = q.get(timeout=1.0)
            except queue.Empty:
                continue
            if rate != SR:
                n = round(len(x) * SR / rate)
                x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
            rest = np.concatenate([rest, x])
            while len(rest) >= CHUNK:
                yield rest[:CHUNK]
                rest = rest[CHUNK:]


class _Playing:
    """A sound that plays on Windows, with the few methods of a process that the speaker uses."""

    def __init__(self, path: str):
        import winsound
        self.until = time.time()
        with wave.open(path) as w:
            self.until += w.getnframes() / w.getframerate()
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)

    def poll(self):
        return 0 if time.time() >= self.until else None

    def wait(self):
        while self.poll() is None:
            time.sleep(0.02)

    def terminate(self):
        import winsound
        self.until = 0
        winsound.PlaySound(None, 0)


class Mic:
    """pw-record (PipeWire) to 16 kHz mono float chunks; on Windows PortAudio. source=path plays a WAV file instead (tests)."""

    def __init__(self, source: str | None = None, realtime: bool = True):
        self.source = source
        self.realtime = realtime
        self.proc = None
        self.stopped = threading.Event()
        self.problem = ""        # why nothing is heard, in words for the user; empty while it works

    def chunks(self):
        if self.source and self.source.endswith(".wav"):
            w = wave.open(self.source)
            sr = w.getframerate()
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
            if sr != SR:
                n = int(len(x) * SR / sr)
                x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
            x = np.concatenate([x, np.zeros(int(1.2 * SR), np.float32)])
            t0 = time.time()
            for i in range(0, len(x) - CHUNK, CHUNK):
                if self.stopped.is_set():
                    return
                if self.realtime:
                    dt = t0 + (i + CHUNK) / SR - time.time()
                    if dt > 0:
                        time.sleep(dt)
                yield x[i:i + CHUNK]
            return
        if sys.platform == "win32":
            yield from _windows_mic(self.source, self.stopped)
            return
        args = ["pw-record", "--rate", str(SR), "--channels", "1", "--format", "s16", "--latency", "32ms"]
        if self.source:
            args += ["--target", self.source]
        need, again = CHUNK * 2, 1.0
        while not self.stopped.is_set():
            try:
                self.proc = subprocess.Popen(args + ["-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            except OSError:
                self.problem = "I cannot hear you: the program pw-record is missing (package pipewire). Typing still works."
                return
            while not self.stopped.is_set():
                b = self.proc.stdout.read(need)
                if not b or len(b) < need:
                    break
                self.problem, again = "", 1.0
                yield np.frombuffer(b, np.int16).astype(np.float32) / 32768
            self.proc.stdout.close()
            self.proc.wait()
            if self.stopped.is_set():
                return
            # the sound server was restarted, or the microphone was unplugged: listen again as soon as there is one
            self.problem = "The microphone stopped. I am trying to get it back."
            self.stopped.wait(again)
            again = min(10.0, again * 2)

    def stop(self):
        self.stopped.set()
        if self.proc:
            self.proc.terminate()


class QueueMic(Mic):
    """Silence in real time, with speech injected by play(): drives the whole voice path in tests."""

    def __init__(self):
        super().__init__()
        self.q: queue.Queue[np.ndarray] = queue.Queue()

    def play(self, wav: str) -> float:
        w = wave.open(wav)
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        n = int(len(x) * SR / sr)
        self.q.put(np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32))
        return n / SR

    def chunks(self):
        rng = np.random.default_rng(0)
        cur, pos, t0, i = None, 0, time.time(), 0
        while not self.stopped.is_set():
            i += 1
            dt = t0 + i * CHUNK / SR - time.time()
            if dt > 0:
                time.sleep(dt)
            if cur is None and not self.q.empty():
                cur, pos = self.q.get(), 0
            if cur is not None:
                c = cur[pos:pos + CHUNK]
                pos += CHUNK
                if len(c) < CHUNK:
                    c, cur = np.pad(c, (0, CHUNK - len(c))), None
                yield c.astype(np.float32)
            else:
                yield (rng.standard_normal(CHUNK) * 1e-4).astype(np.float32)


@dataclass
class Speech:
    kind: str            # start | partial | final
    text: str = ""
    t: float = 0.0       # wall time of the event
    t_end: float = 0.0   # for final: when the person stopped talking
    stt_s: float = 0.0
    over: bool = False   # said while OpenView itself was speaking (only heard with echo cancellation: echo.py)


def transcribe(stt, audio: np.ndarray) -> tuple[str, float]:
    """16 kHz mono float32 -> (text, seconds it took)."""
    t = time.time()
    # temperature 0 only: on half a sentence Whisper's retries took up to 16 s
    segs, _ = stt.transcribe(audio, language="en", beam_size=1, condition_on_previous_text=False,
                             temperature=0.0, without_timestamps=True, max_new_tokens=120,
                             initial_prompt="OpenView, write a note. Write it again. OpenView, stop.")
    text = " ".join(s.text.strip() for s in segs if s.no_speech_prob < 0.8).strip()
    return heard_no(text), time.time() - t


def heard_no(text: str) -> str:
    """Whisper writes a spoken "No, the other one" as "Know the other one" (both models, bench/stt_compare.py)."""
    return re.sub(r"^(\W*)know\b[,.!]?(?=\s+(the|that|not|no|wait|stop|don'?t|i|it|other|this|keep|leave)\b)", r"\1No,", text, flags=re.I)


class Listener(threading.Thread):
    """Emits Speech events on .events."""

    def __init__(self, mic: Mic, model_name: str = "base.en", partial_every: float = 0.8,
                 end_silence: float | None = None, start_frames: int = 4, thr: float = 0.5,
                 cpu_threads: int = 4, stt=None, barge_in: bool = False, first_partial: float = 0.45):
        super().__init__(daemon=True)
        self.mic = mic
        self.events: queue.Queue[Speech] = queue.Queue()
        self.partial_every = partial_every
        self.first_partial = first_partial  # the first words of a sentence come sooner: "stop" is short
        self.end_silence = end_silence      # a fixed pause; None: as the words need it (pause_needed)
        self.start_frames = start_frames
        self.thr = thr
        self.vad = StreamingVAD()
        if stt is None:
            from faster_whisper import WhisperModel
            stt = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=cpu_threads)
        self.stt = stt
        self.muted_until = 0.0
        self.level = 0.0
        self.speaking = False
        # with echo cancellation (echo.py) the microphone stays open while OpenView speaks: what is heard then must be
        # a person, louder than what the canceller leaves of OpenView's voice, and its own words coming back are dropped
        self.barge_in = barge_in
        self.talking_until = self.talk_started = 0.0
        self.echo_level = 0.0
        self.saying = ""

    def mute(self, seconds: float):
        """OpenView speaks for this long. Without echo cancellation the microphone is deaf meanwhile."""
        if self.barge_in:
            now = time.time()
            if now > self.talking_until + 0.3:        # a new answer: how loud its echo is gets measured again
                self.talk_started, self.echo_level = now, 0.0
            self.talking_until = max(self.talking_until, now + seconds)
        else:
            self.muted_until = max(self.muted_until, time.time() + seconds)

    def over_own_voice(self, at: float | None = None) -> bool:
        at = at or time.time()
        return self.barge_in and self.talk_started - 0.05 <= at < self.talking_until + 0.3

    def _person(self, level: float, at: float, going: bool) -> bool:
        """Heard while OpenView speaks: is this a person? A person close to the microphone is louder than what the
        canceller leaves of OpenView's voice. The first ECHO_WARMUP s of each answer only measure that rest (its
        loudest chunk). 21 December 2026, bench/fast_paths.py: without this, the rest of its voice at -30 dB cut
        OpenView off by itself in 3 of 3 tries, and kept a "stop" open until its voice ended."""
        if at - self.talk_started < ECHO_WARMUP:
            self.echo_level = max(self.echo_level, level)
            return False
        # measured only then: measured later, a person's own first, softer sounds would raise it above their voice
        return level > (ECHO_GOING if going else ECHO_LOUDER) * self.echo_level

    def _clean(self, text: str, over: bool) -> str:
        """What the person said. Heard over OpenView's voice, its own words coming back are taken out ("I found three
        flights to Lisbon. Stop." is "Stop."); nothing is left when it was all OpenView's voice. 21 December 2026: the
        whole sentence was dropped as an echo then, and "stop" waited about 2 s for OpenView's voice to end."""
        if not text or not over:
            return text
        from .echo import echoes, strip
        rest = strip(text, self.saying)
        if STOP.match(rest) or HOLD.match(rest):
            return rest
        return "" if echoes(rest, self.saying) else rest

    def _transcribe(self, audio: np.ndarray) -> tuple[str, float]:
        return transcribe(self.stt, audio)

    @staticmethod
    def _unbroken(chunks):
        """The microphone read in its own thread. Reading the words so far takes up to a few seconds with the
        larger speech models; read in the same loop, the microphone's pipe (about 2 s of sound) overflowed in that
        time and the middle of a sentence was lost ("a four-line poem about Karachi" became "a for Archie")."""
        q: queue.Queue = queue.Queue()

        def pump():
            try:
                for c in chunks:
                    q.put((time.time(), c))     # when it was heard: our own voice is muted by that time
            except Exception as e:  # noqa: BLE001  the thread that reads would only print this
                print(f"openview: the microphone failed: {e!r}", file=sys.stderr, flush=True)
            finally:
                q.put(None)
        threading.Thread(target=pump, daemon=True, name="mic").start()
        while True:
            c = q.get()
            if c is None:
                return
            yield c

    def run(self):
        pre = []
        buf = []
        speech_frames = 0
        silence = 0.0
        last_partial = last_word = 0.0
        partials, started_over = 0, False
        guess = None      # the words so far, read while the person pauses: (text, seconds it took, pause that ends it)
        for heard_at, chunk in self._unbroken(self.mic.chunks()):
            now = time.time()
            if heard_at < self.muted_until:  # our own voice was playing
                pre, buf, speech_frames, self.speaking = [], [], 0, False
                self.vad.reset()
                continue
            level = float(np.abs(chunk).mean())
            self.level = 0.9 * self.level + 0.1 * level
            p = self.vad.prob(chunk)
            over = self.over_own_voice(heard_at)
            if over and (started_over or not self.speaking) and not self._person(level, heard_at, self.speaking):
                p, chunk = 0.0, np.zeros_like(chunk)    # what the canceller left of our voice: silence, to the VAD and to Whisper
            if not self.speaking:
                pre = (pre + [chunk])[-12:]
                # over OpenView's voice the level (_person) tells a person from its echo; a higher VAD threshold
                # there missed a soft "Stop." with no echo at all (bench/fast_paths.py, 21 December 2026)
                speech_frames = speech_frames + 1 if p > self.thr else 0
                if speech_frames >= self.start_frames:
                    self.speaking, last_word = True, now
                    buf = list(pre)
                    silence = 0.0
                    last_partial, partials, started_over = now, 0, over
                    self.events.put(Speech("start", t=now, over=over))
                continue
            buf.append(chunk)
            silence = 0.0 if p > 0.35 else silence + CHUNK / SR
            if silence == 0.0:
                guess, last_word = None, now
            elif guess is None and self.end_silence is None and silence >= LOOK:
                text, dt = self._transcribe(np.concatenate(buf))
                guess = text, dt, pause_needed(text)
            if silence >= (self.end_silence if self.end_silence is not None else guess[2] if guess else LONG_PAUSE):
                t_end = last_word
                self.speaking, speech_frames = False, 0
                self.vad.reset()
                text, dt = guess[:2] if guess else self._transcribe(np.concatenate(buf))
                buf, guess = [], None
                over = started_over or self.over_own_voice(t_end)
                text = self._clean(text, over)  # all OpenView's own words: like a cough, it only lets a paused task go on
                # also sent when empty (a cough, a door): a paused task must resume
                self.events.put(Speech("final", text, time.time(), t_end, dt, over=over))
            elif now - last_partial > (self.first_partial if partials == 0 else self.partial_every) and silence < 0.2:
                last_partial = now
                partials += 1
                text, dt = self._transcribe(np.concatenate(buf))
                last_partial = time.time()
                over = started_over or self.over_own_voice(now)
                text = self._clean(text, over)
                if text:
                    self.events.put(Speech("partial", text, time.time(), 0.0, dt, over=over))


class Speaker:
    """Local TTS with Kokoro in a node process; plays with pw-play, on Windows with winsound.
    Without Node.js or Kokoro the voice that is part of Windows speaks; on Linux OpenView then only writes."""

    def __init__(self, voice: str = "af_heart", listener: Listener | None = None, speed: float = 1.05, sink: str | None = None):
        self.listener = listener
        self.sink = sink      # echo cancellation (echo.py): the voice goes into the canceller's speaker, so it can take it out again
        self.voice, self.speed = voice if voice in VOICES else "af_heart", min(1.5, max(0.7, float(speed)))
        self.proc = None
        self.ready = False
        self.lock = threading.Lock()
        self.n = 0
        self.last = {}
        self.play_proc = None
        self.hush = threading.Event()
        node = shutil.which("node")
        if node and (ROOT / "node/node_modules/kokoro-js").exists():
            self.proc = subprocess.Popen([node, str(ROOT / "node/kokoro_server.mjs")], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                         creationflags=0x08000000 if sys.platform == "win32" else 0, cwd=ROOT / "node", env=dict(os.environ, TANDEM_VOICE=voice))
            threading.Thread(target=self._wait_ready, daemon=True).start()

    def _wait_ready(self):
        line = self.proc.stdout.readline()
        self.ready = line.strip().startswith('{"ready"')

    def say(self, text: str, block: bool = False) -> dict | None:
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return None
        if block:
            return self._say(text)
        threading.Thread(target=self._say, args=(text,), daemon=True).start()
        return None

    def _say_windows(self, text: str) -> dict | None:
        """The voice of Windows itself (SAPI)."""
        if not hasattr(sys, "coinit_flags"):
            sys.coinit_flags = 0
        import comtypes
        import comtypes.client
        t0 = time.time()
        try:
            try:
                comtypes.CoInitializeEx(0)
            except OSError:
                pass   # this thread has its own kind of COM already
            v = comtypes.client.CreateObject("SAPI.SpVoice", dynamic=True)
            self.hush.clear()
            v.Speak(text, 1)   # 1 = return at once
            while not v.WaitUntilDone(100):
                if self.listener is not None:
                    self.listener.mute(0.5)
                if self.hush.is_set() or time.time() - t0 > 60:
                    v.Speak("", 3)   # 3 = drop the rest and return at once
                    break
        except (comtypes.COMError, OSError, AttributeError):   # no voice installed, or no loudspeaker
            return None
        return {"ok": True, "audio_s": time.time() - t0}

    def _gen(self, text: str) -> dict:
        """Ask the voice process for one piece; the reply comes in order."""
        self.n += 1
        out = os.path.join(tempfile.gettempdir(), f"tandem-say-{os.getpid()}-{self.n}.wav")
        self.proc.stdin.write(json.dumps({"id": self.n, "text": text, "out": out, "voice": self.voice, "speed": self.speed}) + "\n")
        self.proc.stdin.flush()
        return {"out": out, "text": text}

    def _say(self, text: str):
        """Sentence by sentence: the first one sounds as soon as it is made, the next is made while it plays."""
        with self.lock:
            self.hush.clear()
            if self.proc is None:
                self.last = (self._say_windows(text) if sys.platform == "win32" else None) or {}
                return self.last or None
            t0 = time.time()
            while not self.ready and time.time() - t0 < 60 and self.proc.poll() is None:
                time.sleep(0.05)
            if not self.ready:
                return None
            parts = pieces(text)
            if self.listener is not None:
                self.listener.saying = text           # what may come back through the microphone
            t0 = time.time()
            waiting = [self._gen(parts[0])]
            first, total, made, r = None, 0.0, 0.0, {}
            for i in range(len(parts)):
                job = waiting.pop(0)
                r = json.loads(self.proc.stdout.readline())
                if not r.get("ok") or self.hush.is_set():          # failed, or told to be quiet: nothing more
                    _drop(job["out"])
                    break
                if i + 1 < len(parts):
                    waiting.append(self._gen(parts[i + 1]))      # made while this one plays
                made += r.get("seconds", 0)
                if first is None:
                    first = time.time() - t0
                if self.listener is not None:
                    self.listener.mute(r["audio_s"] + 0.4)
                total += r["audio_s"]
                self.play_proc = _Playing(job["out"]) if sys.platform == "win32" else \
                    subprocess.Popen(["pw-play", *(["--target", self.sink] if getattr(self, "sink", None) else []), job["out"]], stderr=subprocess.DEVNULL)
                self.play_proc.wait()
                _drop(job["out"])
            for job in waiting:                                    # a failed piece: nothing more is played
                json.loads(self.proc.stdout.readline())
                _drop(job["out"])
            self.last = {**r, "ok": bool(r.get("ok")), "audio_s": round(total, 2), "seconds": round(made, 2),
                         "first_sound_s": round(first, 2) if first is not None else None, "pieces": len(parts)}
            return self.last

    def busy(self) -> bool:
        return self.lock.locked()

    def shutup(self):
        self.hush.set()
        if self.play_proc and self.play_proc.poll() is None:
            self.play_proc.terminate()

    def stop(self):
        self.shutup()
        if self.proc is not None:
            self.proc.terminate()


# Kokoro voices offered in the settings (all English; a = American, b = British, f = female, m = male)
VOICES = {"af_heart": "Heart (US, warm)", "af_bella": "Bella (US)", "af_nicole": "Nicole (US, soft)", "am_michael": "Michael (US)",
          "am_fenrir": "Fenrir (US, deep)", "am_puck": "Puck (US, lively)", "bf_emma": "Emma (UK)", "bm_george": "George (UK)"}


def pieces(text: str, first_max: int = 60) -> list[str]:
    """Text cut at sentence ends. A short first piece makes the first sound come sooner; tiny pieces join the next."""
    out = []
    for p in re.split(r"(?<=[.!?;:])\s+", text.strip()):
        if out and len(out[-1]) < 18:
            out[-1] += " " + p
        else:
            out.append(p)
    if out and len(out[0]) > first_max + 40:                      # a long first sentence: cut at its first comma
        m = re.search(r",\s+", out[0][12:first_max + 40])
        if m:
            k = 12 + m.end()
            out[0:1] = [out[0][:k].rstrip(), out[0][k:]]
    return [p for p in out if p.strip()] or [text]


def _drop(path: str):
    try:
        os.unlink(path)
    except OSError:
        pass


def strip_wake(text: str) -> tuple[bool, str]:
    woke = False
    while (m := WAKE.match(text)) is not None:      # also said or typed twice: "OpenView, OpenView, undo that"
        woke, text = True, text[m.end():]
    return woke, text.strip()
