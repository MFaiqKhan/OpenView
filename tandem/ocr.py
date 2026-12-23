"""The words in a picture of the screen and their places, on the processor, without a package of its own.

Models: PP-OCRv6 small by PaddlePaddle (Apache-2.0), 31 MB, fetched once from Hugging Face into OpenView's data folder
and checked against the hashes below. The work around them is written here for what a screen needs: straight lines of text."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import time
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

from . import osp

HUB = "https://huggingface.co/PaddlePaddle/PP-OCRv6_small_{part}_onnx/resolve/{rev}/{name}"
FILES = {  # where it is kept: part, revision, name there, sha256
    "words-find.onnx": ("det", "28fe5895c24fd108c19eb3e8479f4ab385fbfc62", "inference.onnx", "d73e0058b7a8086bbd57f3d10b8bcd4ff95363f67e06e2762b5e814fe9c9410e"),
    "words-read.onnx": ("rec", "b8f84f0b80c529de40b4fbb3544b84fa7233a513", "inference.onnx", "5435fd747c9e0efe15a96d0b378d5bd157e9492ed8fd80edf08f30d02fa24634"),
    "words-read.yml": ("rec", "b8f84f0b80c529de40b4fbb3544b84fa7233a513", "inference.yml", "ab078671bb49f06228eadccd34f1bb501e157f7a047095ffb943ba81512c77d1"),
}
THRESH, BOX_THRESH, UNCLIP = 0.2, 0.45, 1.4      # as in the models' own settings
HIGH, WIDEST = 48, 3200


def folder() -> Path:
    return Path(os.environ.get("TANDEM_MODELS") or Path(osp.data_dir()) / "models")


_ready: dict = {}         # folder -> (when it was looked at, was everything there)


def ready() -> bool:
    """Can words be read from pictures? Asked before every step, so the answer is kept: on a slow, busy disk the look took a
    third of a second each time (measured, 22 December 2026)."""
    where = str(folder())
    when, yes = _ready.get(where, (0.0, False))
    if not yes and time.time() - when > 5:
        yes = importlib.util.find_spec("onnxruntime") is not None and all((folder() / n).is_file() for n in FILES)
        _ready[where] = time.time(), yes
    return yes


def fetch(log=print):
    """Get the models. Only files with the expected hash are kept."""
    _ready.clear()
    folder().mkdir(parents=True, exist_ok=True)
    for name, (part, rev, there, sha) in FILES.items():
        to = folder() / name
        if to.is_file() and hashlib.sha256(to.read_bytes()).hexdigest() == sha:
            continue
        log(f"Getting {name} ...")
        with urllib.request.urlopen(HUB.format(part=part, rev=rev, name=there), timeout=60) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != sha:
            raise RuntimeError(f"{name} is not the file that was expected")
        tmp = to.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(to)


def characters(yml: str) -> list[str]:
    """The model's alphabet, from its settings file."""
    out = []
    for ln in yml.split("character_dict:\n", 1)[1].split("\n"):
        if not ln.startswith("  - "):
            break
        v = ln[4:]
        out.append(v[1:-1].replace("''", "'") if len(v) > 1 and v[0] == v[-1] == "'" else json.loads(v) if len(v) > 1 and v[0] == v[-1] == '"' else v)
    return ["", *out, " "]


def regions(prob: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Boxes (x0, y0, x1, y1) around the connected parts of the text map."""
    on = np.pad(prob > THRESH, ((0, 0), (1, 1))).astype(np.int8)
    d = np.diff(on, axis=1)
    ys, starts = np.nonzero(d == 1)
    _, ends = np.nonzero(d == -1)
    parent = list(range(len(ys)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    first = np.searchsorted(ys, np.arange(prob.shape[0] + 1))
    S, E = starts.tolist(), ends.tolist()
    for y in range(1, prob.shape[0]):        # join runs that touch the ones in the row above
        i, i1, j, j1 = first[y - 1], first[y], first[y], first[y + 1]
        while i < i1 and j < j1:
            if S[i] <= E[j] and S[j] <= E[i]:
                a, b = root(i), root(j)
                if a != b:
                    parent[max(a, b)] = min(a, b)
            if E[i] < E[j]:
                i += 1
            else:
                j += 1
    groups: dict[int, list] = {}
    Y, total = ys.tolist(), np.concatenate([np.zeros((prob.shape[0], 1), prob.dtype), np.cumsum(prob, axis=1)], axis=1)
    for i in range(len(Y)):
        g = groups.setdefault(root(i), [S[i], Y[i], E[i], Y[i] + 1, 0.0, 0])
        g[0], g[2], g[3] = min(g[0], S[i]), max(g[2], E[i]), Y[i] + 1
        g[4] += float(total[Y[i], E[i]] - total[Y[i], S[i]])
        g[5] += E[i] - S[i]
    out = []
    for x0, y0, x1, y1, s, n in groups.values():
        w, h = x1 - x0, y1 - y0
        if w < 3 or h < 3 or s / n < BOX_THRESH:
            continue
        by = w * h * UNCLIP / (2 * (w + h))   # the map marks only the core of each line
        out.append((max(0, math.floor(x0 - by)), max(0, math.floor(y0 - by)), min(prob.shape[1], math.ceil(x1 + by)), min(prob.shape[0], math.ceil(y1 + by))))
    return out


class Ocr:
    def __init__(self, threads: int = 4, where: Path | None = None):
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.intra_op_num_threads, o.inter_op_num_threads, o.log_severity_level = threads, 1, 3
        o.add_session_config_entry("session.intra_op.allow_spinning", "0")   # do not keep the processor busy between two pictures
        d = where or folder()
        self.det, self.rec = (ort.InferenceSession(str(d / n), o, providers=["CPUExecutionProvider"]) for n in ("words-find.onnx", "words-read.onnx"))
        self.chars = characters((d / "words-read.yml").read_text(encoding="utf-8"))

    def boxes(self, img: np.ndarray) -> list[tuple[int, int, int, int]]:
        H, W = img.shape[:2]
        h, w = math.ceil(H / 32) * 32, math.ceil(W / 32) * 32
        x = np.zeros((h, w, 3), np.float32)
        x[:H, :W] = img[:, :, ::-1]           # the model wants blue first
        x = (x / 255 - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
        prob = self.det.run(None, {"x": x.transpose(2, 0, 1)[None]})[0][0, 0]
        return regions(prob[:H, :W])

    def _read(self, strips: list[np.ndarray]) -> list[tuple[str, float]]:
        wide = max(s.shape[1] for s in strips)
        x = np.zeros((len(strips), 3, HIGH, wide), np.float32)
        for i, s in enumerate(strips):
            x[i, :, :, :s.shape[1]] = (s[:, :, ::-1].astype(np.float32) / 127.5 - 1).transpose(2, 0, 1)
        p = self.rec.run(None, {"x": x})[0]
        best, sure = p.argmax(2), p.max(2)
        out = []
        for b, c in zip(best, sure):
            keep = (b > 0) & np.concatenate([[True], b[1:] != b[:-1]])
            out.append(("".join(self.chars[k] for k in b[keep]), float(c[keep].mean()) if keep.any() else 0.0))
        return out

    def __call__(self, img: np.ndarray) -> list[tuple[str, tuple[int, int, int, int], float]]:
        """[(words, (x, y, w, h), how sure)] of an RGB picture."""
        found = []
        for x0, y0, x1, y1 in self.boxes(img):
            cut = Image.fromarray(img[y0:y1, x0:x1])
            w = max(8, min(WIDEST, math.ceil(HIGH * cut.width / cut.height)))
            found.append(((x0, y0, x1 - x0, y1 - y0), np.asarray(cut.resize((w, HIGH), Image.BILINEAR))))
        found.sort(key=lambda f: f[1].shape[1])   # lines of about the same length go together
        out, i = [], 0
        while i < len(found):
            j = i + 1
            while j < len(found) and j - i < 8 and found[j][1].shape[1] <= found[i][1].shape[1] * 1.35 + 32:
                j += 1
            out += [(t.strip(), b, s) for (b, _), (t, s) in zip(found[i:j], self._read([f[1] for f in found[i:j]])) if t.strip()]
            i = j
        return out
