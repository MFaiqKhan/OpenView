"""Speech to text on the processor, and OpenView's name found in the sound itself.

Models: NVIDIA's Parakeet TDT, English (CC-BY-4.0), as int8 ONNX files by others, fetched once from Hugging Face and checked against
the hashes below. The work around them (the sound's features, the search for the words) is written here, in numpy.

Why not Whisper any more: it is made for 30 s of sound and always listens to 30 s, so two words took as long as a speech. And told
to expect the name "OpenView", it wrote it where nobody had said it. 22 December 2026, on this processor (Ryzen 5 3600), the same
recordings for all: see docs/GUIDE.md, "Listening".

Why the name is not looked for in the text: over a TV the text is a mixture ("The Main View make a folder"). In the sound the name has
its own score at every moment: how likely its pieces are, one right after the other. The words for OpenView are then read from
there on, by a model that has just "heard" the name."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .app import kind_of

SR = 16000
HUB = "https://huggingface.co/{repo}/resolve/{rev}/{name}"


@dataclass(frozen=True)
class Kind:
    repo: str
    rev: str
    size: int                    # MB to fetch
    files: dict                  # name -> sha256


KINDS = {
    "quick": Kind("OpenVoiceOS-Model-Exports/nvidia-parakeet-tdt_ctc-110m-onnx", "40cd0e28e787fc8a2635abf5258e0f886b5304a9", 131, {
        "encoder-model.int8.onnx": "5a7f8c7dcba5b224b967b7b42ce4f1c84e91bc623d0cc76d954c6e0317f1325e",
        "decoder_joint-model.int8.onnx": "e1b261a5888667e38d8f700d55ea51171117e14b1e2ee5ebd22f2957dc4fe4c8",
        "vocab.txt": "450e56bd2f036fe5b6aa821865838cc5aa9d8b0106134ce9a9ba0664abe6cd10",
        "config.json": "78ea780965f996730ac39defe6718ff3afee686d03b363e62ebf512cfa8e4728"}),
    "exact": Kind("istupakov/parakeet-tdt-0.6b-v2-onnx", "5493f90c6c3e427f793f61f4529a9d4038c54ca6", 646, {
        "encoder-model.int8.onnx": "cae99be49f7c3534ca5325aa268a824cea7892041683d52e2827d6797b1da93f",
        "decoder_joint-model.int8.onnx": "6f7419a468f5d001f29d80ff0fbaf11974232e92de5de69e98ac3b1598a527f4",
        "vocab.txt": "ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d",
        "config.json": "eaab520009b972fb278a2ecdadb80661031aac7d14cda8b23b6a89eefe1ddd1c"}),
}


# ---------------- the files ----------------
def folder(kind: str) -> Path:
    from . import osp
    return Path(os.environ.get("TANDEM_MODELS") or Path(osp.data_dir()) / "models") / f"speech-{kind}"


def ready(kind: str) -> bool:
    return all((folder(kind) / n).is_file() for n in KINDS[kind].files)


def fetch(kind: str, log=print, waits=(2, 6)):
    """Get a model. A file is only kept if it is exactly the one that was tested. log("Listening model: 40 of 131 MB").
    A connection that breaks off is tried again after each of the waits (seconds)."""
    k, to = KINDS[kind], folder(kind)
    to.mkdir(parents=True, exist_ok=True)
    done = 0
    for name, sha in k.files.items():
        f = to / name
        if f.is_file():
            continue
        for wait in (*waits, None):
            try:
                done = _get(k, name, sha, f, done, log)
                break
            except (OSError, http.client.HTTPException, _NotWhole) as e:
                if wait is None or isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 404, 410):
                    raise
                log(f"Listening model: the connection broke off, trying again ({type(e).__name__})")
                time.sleep(wait)


class _NotWhole(RuntimeError):
    pass


def _get(k, name: str, sha: str, f: Path, done: int, log) -> int:
    """One file. Returns how many bytes there are now in all."""
    tmp, h = f.with_name(f"{f.name}.part-{os.getpid()}"), hashlib.sha256()
    got = said = done
    try:
        with urllib.request.urlopen(HUB.format(repo=k.repo, rev=k.rev, name=name), timeout=60) as r, open(tmp, "wb") as out:
            while block := r.read(1 << 20):
                out.write(block)
                h.update(block)
                got += len(block)
                if got - said > 10_000_000:
                    said = got
                    log(f"Listening model: {got / 1e6:.0f} of {k.size} MB")
        if h.hexdigest() != sha:
            raise _NotWhole(f"{name} is not the file that was expected")
        tmp.replace(f)
        return got
    finally:
        tmp.unlink(missing_ok=True)


# ---------------- what the model gets to see ----------------
N, WIN, HOP = 512, 400, 160            # samples: 25 ms every 10 ms
FRAME = 8 * HOP                        # samples behind one of the model's own steps (80 ms)


def bank(bands: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Mel bands (Slaney's), as NVIDIA's NeMo makes them: which frequencies each one adds up, with what weights, and where each begins
    in these two. Not as a matrix: multiplying with it took 0.2 ms, but numpy's 12 threads then turned in circles for 220 ms."""
    top = 15 + np.log(SR / 2 / 1000) * 27 / np.log(6.4)
    mel = np.linspace(0, top, bands + 2)
    edge = np.where(mel < 15, 200 / 3 * mel, 1000 * np.exp((mel - 15) * np.log(6.4) / 27))
    f = np.arange(N // 2 + 1) * SR / N
    up, down = (f - edge[:-2, None]) / np.diff(edge)[:-1, None], (edge[2:, None] - f) / np.diff(edge)[1:, None]
    table = (np.maximum(0, np.minimum(up, down)) * (2 / (edge[2:] - edge[:-2]))[:, None]).astype(np.float32)
    of = [np.flatnonzero(row) if row.any() else np.array([0]) for row in table]
    return np.concatenate(of), np.concatenate([row[k] for row, k in zip(table, of)]), np.cumsum([0, *map(len, of)])[:-1]


WINDOW = np.pad(0.5 - 0.5 * np.cos(2 * np.pi * np.arange(WIN) / (WIN - 1)), (N - WIN) // 2).astype(np.float32)


def features(x: np.ndarray, bands: tuple) -> tuple[np.ndarray, np.ndarray]:
    """16 kHz sound -> (1, bands, steps of 10 ms), each band with mean 0 and spread 1; and how many steps count."""
    x = np.concatenate([x[:1], x[1:] - 0.97 * x[:-1]]).astype(np.float32)
    n = len(x) // HOP
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(x, N // 2), N)[::HOP][:n + 1]
    power = np.abs(np.fft.rfft(frames * WINDOW, axis=1)).astype(np.float32) ** 2
    which, weight, begins = bands
    v = np.log(np.add.reduceat(power[:, which] * weight, begins, axis=1) + 2 ** -24)[:n]
    v = (v - v.mean(0)) / (v.std(0, ddof=1) + 1e-5)
    return np.concatenate([v, np.zeros((len(frames) - n, len(begins)), np.float32)]).T[None].astype(np.float32), np.array([n], np.int64)


# ---------------- the model ----------------
# the name in the pieces the model writes words with: what may come after what
O, V = ("\u2581O", "p", "en"), ("\u2581v", "\u2581V", "V", "v")
PIECES = {(): ("\u2581O", "\u2581open"), O[:1]: ("p",), O[:2]: ("en",), O: V, ("\u2581open",): V[:2],
          **{(*before, v): ("iew",) for before, some in ((O, V), (("\u2581open",), V[:2])) for v in some}}
GAP = 5                 # steps of 80 ms that may lie between two pieces
CALLED, MAYBE = 0.1, 0.04       # how likely the pieces of the name must be on average; and if one of COMMANDS follows right behind it
# over a TV these few are often written as other words ("points", "pods" for "pause"), so they are looked for in the sound as well
COMMANDS, PLAIN = ("stop", "pause", "continue", "cancel"), 0.3
MOST = 24.0             # seconds that are read in one go


@dataclass
class Word:
    text: str
    sure: float                      # how sure the model is of it, 0 to 1: of its least sure piece
    at: float                        # seconds from the start of the sound


@dataclass
class Heard:
    text: str = ""                   # everything, the name written as "OpenView"
    name: float = 0.0                # how likely it is in there at all (compare with CALLED)
    start: float = 0.0               # seconds: where the name begins, and where it ends (0 and 0: it is not there)
    end: float = 0.0
    words: list = field(default_factory=list)        # of Word, without the name

    def sure(self, word: str) -> float | None:
        """How sure this word is, behind the name if there is one. None: it is not there."""
        return max((w.sure for w in self.words if w.at >= self.end and w.text.lower().strip(" ,.!?;:-") == word), default=None)


class Parakeet:
    """hear(sound) -> Heard. Nothing is kept between two calls: many threads may use one."""

    def __init__(self, kind: str = "quick", threads: int = 3, where: Path | None = None):
        import onnxruntime as ort

        def options(n):
            o = ort.SessionOptions()
            o.log_severity_level, o.intra_op_num_threads, o.inter_op_num_threads = 3, n, 1
            # without this, processors before AVX-VNNI (2019 to 2021) let 8-bit sums run over: the large model then heard nothing at all
            o.add_session_config_entry("session.x64quantprecision", "1")
            o.add_session_config_entry("session.intra_op.allow_spinning", "0")     # as fast, with half of the processor time
            return o
        d = Path(where or folder(kind))
        self.kind = kind
        self.encoder = ort.InferenceSession(str(d / "encoder-model.int8.onnx"), options(threads), providers=["CPUExecutionProvider"])
        self.decoder = ort.InferenceSession(str(d / "decoder_joint-model.int8.onnx"), options(1), providers=["CPUExecutionProvider"])
        self.words = [line.rsplit(" ", 1)[0] for line in (d / "vocab.txt").read_text(encoding="utf-8").splitlines()]
        self.blank = len(self.words) - 1
        self.bands = bank(json.loads((d / "config.json").read_text())["features_size"])
        self._fresh = (self.blank, *(np.zeros([1 if isinstance(s, str) else s for s in i.shape], np.float32)
                                     for i in self.decoder.get_inputs() if i.name.startswith("input_states")))
        self._no = {w: i for i, w in enumerate(self.words)}
        # what may come where a new word begins: the beginning of one, a comma, or nothing yet
        self._begins = np.array([w.startswith("\u2581") or not re.search(r"\w", w) or i == self.blank for i, w in enumerate(self.words)])
        wide = self.decoder.get_inputs()[0].shape[1]
        self._nothing = np.zeros((1, wide, 1), np.float32)
        self._after = {(): self._fresh}                    # what the word part of the model expects after these pieces
        self._ways = {w: [self._pieces(w), self._pieces(w.capitalize())] for w in COMMANDS}
        self.lock = threading.Lock()

    def _pieces(self, word: str) -> tuple:
        out, rest = [], "\u2581" + word
        while rest:
            k = next(k for k in range(len(rest), 0, -1) if rest[:k] in self._no)
            out.append(rest[:k])
            rest = rest[k:]
        return tuple(out)

    def _said(self, pieces: tuple) -> tuple:
        """The state of the word part right after these pieces."""
        if pieces not in self._after:
            self._after[pieces] = (self._no[pieces[-1]], *self._step(self._nothing, self._said(pieces[:-1]))[1:])
        return self._after[pieces]

    def _step(self, steps: np.ndarray, state: tuple, words_only: bool = False):
        last, h, c = state
        return self.decoder.run(["outputs"] if words_only else ["outputs", "output_states_1", "output_states_2"], {
            "encoder_outputs": steps, "targets": np.array([[last]], np.int32), "target_length": np.array([1], np.int32),
            "input_states_1": h, "input_states_2": c})

    def listen(self, x: np.ndarray) -> np.ndarray:
        """The model's view of the sound: one step for each 80 ms."""
        f, n = features(np.asarray(x, np.float32), self.bands)
        with self.lock:                                    # two at once would only take each other's processor
            out, m = self.encoder.run(None, {"audio_signal": f, "length": n})
        return out[:, :, :int(m[0])]

    def write(self, steps: np.ndarray, start: int = 0, end: int | None = None, state: tuple | None = None) -> list[Word]:
        """The words between two steps. state: what was said right before; then a new word begins ("OpenView, scroll down" would
        otherwise be read as "OpenViews roll down")."""
        end, new, state = steps.shape[2] if end is None else end, state is not None, state or self._fresh
        out, t, here = [], start, 0
        while t < end:
            o, h, c = self._step(steps[:, :, t:t + 1], state)
            o = o.reshape(-1)
            w, on = int((np.where(self._begins, o[:self.blank + 1], -1e9) if new else o[:self.blank + 1]).argmax()), int(o[self.blank + 1:].argmax())
            if w != self.blank:
                state, here = (w, h, c), here + 1
                piece, p = self.words[w], float(1 / np.exp(o[:self.blank + 1] - o[w]).sum())
                new = new and not piece.startswith("\u2581")
                if piece.startswith("\u2581") or not out:
                    out.append(Word(piece.lstrip("\u2581"), p, t * FRAME / SR))
                else:
                    out[-1].text, out[-1].sure = out[-1].text + piece, min(out[-1].sure, p)
            if on == 0 and (w == self.blank or here >= 10):
                on = 1
            if on:
                t, here = t + on, 0
        return out

    def find_name(self, steps: np.ndarray) -> tuple[float, int, int, tuple]:
        """The place where the name is most likely: (how likely its pieces are on average, its first step, the step from which on
        the words behind it are read, its pieces)."""
        n, best = steps.shape[2], (0.0, 0, 0, ())
        if not n:
            return best
        rows = np.arange(n)

        def go(before, so_far, start):         # so_far[t]: the best sum with the last piece at step t; start[t]: where that began
            nonlocal best
            p_of, whole = self._chances(steps, self._said(before))
            for w in PIECES[before]:
                p = p_of(w)
                if so_far is None:
                    s, b = p, rows
                else:                          # the piece before came 0 to GAP steps ago
                    ago = _last(so_far)
                    k = ago.argmax(1)
                    s, b = ago[rows, k] + p, np.concatenate([np.zeros(GAP, int), start])[rows + k]
                now = (*before, w)
                if now in PIECES:
                    go(now, s, b)
                    continue
                t = int(s.argmax())
                score = float(np.exp(s[t] / len(now)))
                if score > best[0]:            # the model itself says how many steps the last piece takes
                    best = (score, int(b[t]), t + int(whole[t, self.blank + 1:].argmax()), now)
        go((), None, None)
        return best

    def _chances(self, steps: np.ndarray, state: tuple):
        """piece -> how likely it is at each of these steps (log), and everything the model says about them."""
        whole = self._step(steps, state, words_only=True)[0].reshape(steps.shape[2], -1)
        o = whole[:, :self.blank + 1]
        total = np.log(np.exp(o - o.max(1, keepdims=True)).sum(1)) + o.max(1)
        return lambda w: o[:, self._no[w]] - total, whole

    def find_command(self, steps: np.ndarray, start: int, name: tuple) -> tuple[float, str]:
        """How likely one of COMMANDS begins within half a second behind the name, and which."""
        near, best = steps[:, :, start:start + 12], (0.0, "")
        if not near.shape[2]:
            return best
        for word, ways in self._ways.items():
            for pieces in ways:
                s = None
                for i, w in enumerate(pieces):
                    p = self._chances(near, self._said(name + pieces[:i]))[0](w)
                    s = np.where(np.arange(len(p)) < 6, p, -1e9) if s is None else _last(s).max(1) + p
                best = max(best, (float(np.exp(s.max() / len(pieces))), word))
        return best

    def hear(self, x: np.ndarray, name: bool = True) -> Heard:
        """The words, with the name where it is in the sound: "... OpenView, open the mail". name=False: nobody calls here (a video)."""
        if len(x) > MOST * SR:
            return self._long(x, name)
        if len(x) < SR // 10:
            return Heard()
        steps = self.listen(x)
        score, a, b, pieces = self.find_name(steps) if name else (0.0, 0, 0, ())
        sure, command = self.find_command(steps, b, pieces) if score >= MAYBE else (0.0, "")
        if score < CALLED and sure < PLAIN:
            words = self.write(steps)
            return Heard(" ".join(w.text for w in words), score, words=words)
        before, rest = self.write(steps, 0, a), self.write(steps, b, None, self._said(pieces))
        while before and "openview".startswith(re.sub(r"\W", "", before[-1].text).lower()) and a * FRAME / SR - before[-1].at < 0.5:
            before.pop()                       # the name's own first letters, heard a moment earlier
        while rest and not re.search(r"\w", rest[0].text):
            rest.pop(0)
        if sure >= PLAIN and (not rest or sure > rest[0].sure and rest[0].text.lower().strip(" ,.!?") != command):
            # "stopped that video": only its first word is wrong; a lone "Council." is all of a "cancel"
            goes_on = len(rest) > 1 and (rest[0].text.lower().startswith(command[:4]) or len(rest) > 2)
            rest = [Word(command, sure, b * FRAME / SR), *(rest[1:] if goes_on else [])]
        said = " ".join(w.text for w in rest).lstrip(" ,.!?;:-")
        return Heard(" ".join([*(w.text for w in before), "OpenView" + (f", {said}" if said else ".")]), score, a * FRAME / SR, b * FRAME / SR, before + rest)

    def _long(self, x: np.ndarray, name: bool) -> Heard:
        parts = [(a / SR, self.hear(x[a:b], name)) for a, b in cuts(x)]
        at, best = max(parts, key=lambda p: p[1].name)
        words = [Word(w.text, w.sure, w.at + t) for t, h in parts for w in h.words]
        there = best.end > 0
        return Heard(" ".join(h.text for _, h in parts if h.text), best.name, best.start + at if there else 0.0, best.end + at if there else 0.0, words)


def _last(s: np.ndarray) -> np.ndarray:
    """For every step the sums of the GAP steps before it and its own."""
    return np.lib.stride_tricks.sliding_window_view(np.concatenate([np.full(GAP, -1e9, np.float32), s]), GAP + 1)


def cuts(x: np.ndarray) -> list[tuple[int, int]]:
    """A long recording in pieces of at most MOST s, cut in the quietest 0.16 s of each piece's last five seconds."""
    out, a, wide = [], 0, int(0.16 * SR)
    while len(x) - a > MOST * SR:
        end = a + int(MOST * SR)
        total = np.concatenate([[0.0], np.cumsum(np.abs(x[end - 5 * SR:end]), dtype=np.float64)])
        cut = end - 5 * SR + int((total[wide:] - total[:-wide]).argmin()) + wide // 2
        out.append((a, cut))
        a = cut
    return [*out, (a, len(x))]


# ---------------- one model for the microphone, the phone and videos ----------------
_loaded: dict[str, Parakeet] = {}
_loading = threading.Lock()


def shared(name: str | None = "quick", log=print) -> Parakeet:
    """The model, fetched the first time (log gets a line now and then), loaded once for everybody who listens."""
    kind = kind_of(name)
    with _loading:
        if kind not in _loaded:
            if not ready(kind):
                fetch(kind, log)
            _loaded[kind] = Parakeet(kind, min(3, max(1, (os.cpu_count() or 4) // 2)))
            _loaded[kind].hear(np.zeros(SR, np.float32))            # the first time takes longer: not when somebody speaks
        return _loaded[kind]


# ---------------- numbers and names the way they are typed ----------------
_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
                                    "seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_NTH = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth".split(), 1)}
_ORDINAL = {w: {1: "st", 3: "rd"}.get(i, "th") for w, i in _NTH.items() if w != "second"}
_NUMBER = "|".join([*_ONES, *_TENS, "hundred", "thousand"])
_RUN = re.compile(rf"(?<![\w'-])(?:{_NUMBER})(?:(?:[ -]| and )(?:{_NUMBER}|oh))*(?: point (?:{_NUMBER}|oh)(?: (?:{_NUMBER}|oh))*)?(?![\w'-])", re.I)
_COUNTED = re.compile(r"\b(?:page|row|column|line|slide|chapter|version|number|step|item|part|room|level|section|figure|question|tab|cells? [a-z]|to [a-z])\s$", re.I)
_ENDING = r"(?:com|org|net|io|ai|edu|gov|txt|pdf|docx?|xlsx?|pptx?|csv|png|jpe?g|gif|svg|py|js|html?|md|zip|json|mp[34]|odt|ods)"


def _below_thousand(w: list[str]) -> int | None:
    n = 0
    if "hundred" in w:
        k = w.index("hundred")
        if k != 1 or not 0 < _ONES.get(w[0], 0) < 20:
            return None
        n, w = 100 * _ONES[w[0]], w[2:]
        if w[:1] == ["and"]:
            w = w[1:]
            if not w:
                return None
    if not w:
        return n
    if w[0] in _TENS and (len(w) == 1 or len(w) == 2 and 0 < _ONES.get(w[1], 0) < 10):
        return n + _TENS[w[0]] + (_ONES[w[1]] if len(w) == 2 else 0)
    return n + _ONES[w[0]] if len(w) == 1 and w[0] in _ONES else None


def _value(w: list[str]) -> int | None:
    """The number these words are, or None if they are not one ("twelve fifty" may be a price or a time)."""
    if "thousand" in w:
        k = w.index("thousand")
        many, rest = _below_thousand(w[:k]) if k else None, w[k + 1:]
        rest = rest[1:] if rest[:1] == ["and"] else rest
        less = _below_thousand(rest) if rest else 0
        return None if not many or less is None or w[-1] == "and" else 1000 * many + less
    if len(w) >= 2 and w[0] in ("nineteen", "twenty") and "hundred" not in w:             # a year: nineteen eighty four, twenty twenty seven
        less = _below_thousand(w[1:])
        if less is not None and 10 <= less < 100:
            return 100 * _below_thousand(w[:1]) + less
    return _below_thousand(w)


def tidy(text: str) -> str:
    """"forty two" -> "42", "report dot txt" -> "report.txt": the model writes what is said. One to nine stay words, except in
    "page three" or "cell B three"; what can be read in two ways stays as it was said."""
    def number(m):
        words = re.split(r"[ -]+", m[0].lower())
        whole, dot, part = (words, None, None) if "point" not in words else (words[:words.index("point")], True, words[words.index("point") + 1:])
        digit = lambda w: "0" if w == "oh" else str(_ONES[w]) if _ONES.get(w, 99) < 10 else None      # noqa: E731
        if part is not None:
            n, digits = _value(whole), [digit(w) for w in part]
            tail = _value(part) if None in digits else None
            behind = "".join(d for d in digits if d) if None not in digits else str(tail) if tail is not None else None
            return m[0] if n is None or behind is None else f"{n}.{behind}"
        if len(words) >= 3 and all(digit(w) is not None for w in words):
            return "".join(digit(w) for w in words)                                 # a phone number, a code
        after = re.match(r" (\w+)", text[m.end():])
        after = after[1].lower() if after else ""
        n = _value(words)
        if words[-1] in _TENS and (after in _ORDINAL or after == "second"):
            return m[0]                                                             # "twenty first": below; "twenty second" is a day or a time
        if n is None or n < 10 and not _COUNTED.search(text[:m.start()]):
            return m[0]
        return str(n)
    out = _RUN.sub(number, text)
    out = re.sub(rf"\b({'|'.join(_TENS)})[ -]({'|'.join(_ORDINAL)})\b", lambda m: f"{_TENS[m[1].lower()] + _NTH[m[2].lower()]}{_ORDINAL[m[2].lower()]}", out, flags=re.I)
    out = re.sub(rf"(?<=\w)(?:\s+dot\s+|\.\s+)(?={_ENDING}\b)", ".", out)
    out = re.sub(rf"(\.{_ENDING}(?:/\S+)?)\s+slash\s+(?=\w)", r"\1/", out, flags=re.I)
    return re.sub(r"\b(cells? [A-Za-z]|to [A-Z]) (?=\d)", lambda m: m[1][:-1] + m[1][-1].upper(), out)

