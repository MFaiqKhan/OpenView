"""Frame helpers: change detection, waiting for the UI to settle, masking, encoding."""
from __future__ import annotations

import base64
import io
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def small(frame: np.ndarray, w: int = 160, h: int = 100) -> np.ndarray:
    H, W = frame.shape[:2]
    ys = (np.arange(h) * H // h)
    xs = (np.arange(w) * W // w)
    return frame[ys][:, xs].astype(np.int16)


def diff(a: np.ndarray, b: np.ndarray) -> float:
    """Mean absolute difference on a 160x100 thumbnail (0-255 scale)."""
    return float(np.abs(small(a) - small(b)).mean())


def changed_pixels(a: np.ndarray, b: np.ndarray, thr: int = 30) -> int:
    """Pixels that differ at half resolution. A blinking caret is about 8, one typed word over 60."""
    return a.size if a.shape != b.shape else int(np.count_nonzero(_unlike(a, b, thr)))


def _unlike(a: np.ndarray, b: np.ndarray, thr: int = 30) -> np.ndarray:
    """Which pixels differ, at half resolution. Whole rows of bytes at once: 20 times as fast as the same in wider numbers, and it is done many times a step."""
    a, b = a[::2], b[::2]
    m = (np.maximum(a, b) - np.minimum(a, b)) > thr
    if not m.any():
        return m[:0, :0, 0]
    m = m[:, ::2]
    return m[..., 0] | m[..., 1] | m[..., 2]


def another(a: np.ndarray, b: np.ndarray, thr: int = 25) -> bool:
    """Is b another picture than a? One changed letter is enough. A caret that blinks is not: it is one thin bar."""
    if a.shape != b.shape:
        return True
    d = _unlike(a, b)
    n = int(np.count_nonzero(d))
    if n > thr or n < 3:
        return n > thr
    ys, xs = np.nonzero(d)
    at = slice(max(0, 2 * int(ys.min()) - 2), 2 * int(ys.max()) + 3), slice(max(0, 2 * int(xs.min()) - 3), 2 * int(xs.max()) + 4)
    wide = np.flatnonzero((np.abs(a[at].astype(np.int16) - b[at].astype(np.int16)).max(axis=2) > 30).any(axis=0))
    return len(wide) > 0 and int(wide[-1] - wide[0]) >= 3


def wait_settled(backend, before: np.ndarray | None, min_wait=0.12, timeout=1.5, quiet=0.25,
                 thr=25, stop=None, ignore=()):
    """Wait until the screen stops changing. Returns (frame, changed_vs_before, seconds).
    ignore: frame boxes (x, y, w, h) that do not count, such as OpenView's own overlay."""
    def diff(a, b):
        return changed_pixels(mask(a, list(ignore)), mask(b, list(ignore)))
    t0 = time.time()
    time.sleep(min_wait)
    last, _ = backend.frame()
    quiet_since = time.time()
    while time.time() - t0 < timeout:
        if stop is not None and stop.is_set():
            break
        time.sleep(0.06)
        cur, _ = backend.frame()
        if diff(cur, last) > thr:
            quiet_since = time.time()
        last = cur
        if time.time() - quiet_since >= quiet:
            break
    changed = before is not None and another(mask(before, list(ignore)), mask(last, list(ignore)), thr)
    return last, changed, time.time() - t0


ARROW = ("X...........", "XX..........", "XoX.........", "XooX........", "XoooX.......", "XooooX......", "XoooooX.....", "XooooooX....", "XoooooooX...",
         "XooooooooX..", "XoooooooooX.", "XooooooXXXXX", "XoooXooX....", "XooXXooX....", "XoX..XooX...", "XX...XooX...", "X.....XooX..", "......XXX...")


def pointer(frame: np.ndarray, x: float, y: float) -> np.ndarray:
    """The mouse pointer drawn with its tip at (x, y) of the frame."""
    out, (x, y) = frame.copy(), (int(x), int(y))
    for j, row in enumerate(ARROW):
        for i, c in enumerate(row):
            if c != "." and 0 <= y + j < out.shape[0] and 0 <= x + i < out.shape[1]:
                out[y + j, x + i] = 0 if c == "o" else 255
    return out


def mask(frame: np.ndarray, boxes: list[tuple[int, int, int, int]], scale=(1.0, 1.0)) -> np.ndarray:
    """Black out screen boxes (x, y, w, h in screen pixels) on a frame."""
    if not boxes:
        return frame
    out = frame.copy()
    sx, sy = scale
    H, W = out.shape[:2]
    for x, y, w, h in boxes:
        x0, y0 = max(0, int(x * sx)), max(0, int(y * sy))
        x1, y1 = min(W, int((x + w) * sx + 1)), min(H, int((y + h) * sy + 1))
        if x1 > x0 and y1 > y0:
            out[y0:y1, x0:x1] = 0
    return out


def paint(shown: np.ndarray, frame: np.ndarray, layers, scale=(1.0, 1.0)) -> np.ndarray:
    """Blackout by stacking order: layers is [(hide, box)] from the bottom window to the top one."""
    out = shown.copy()
    sx, sy = scale
    H, W = out.shape[:2]
    for hide, (x, y, w, h) in layers:
        if hide:
            x0, y0, x1, y1 = int(x * sx), int(y * sy), int((x + w) * sx + 1), int((y + h) * sy + 1)
        else:  # round inwards: never show a pixel of the hidden window next to this one
            x0, y0, x1, y1 = int(x * sx + 1), int(y * sy + 1), int((x + w) * sx), int((y + h) * sy)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if x1 > x0 and y1 > y0:
            out[y0:y1, x0:x1] = 0 if hide else frame[y0:y1, x0:x1]
    return out


def keep_only(frame: np.ndarray, boxes, scale=(1.0, 1.0)) -> np.ndarray:
    """Grey out everything outside the boxes (no boxes = keep all)."""
    if not boxes:
        return frame
    out = np.full_like(frame, 40)
    sx, sy = scale
    H, W = out.shape[:2]
    for x, y, w, h in boxes:
        x0, y0 = max(0, int(x * sx)), max(0, int(y * sy))
        x1, y1 = min(W, int((x + w) * sx + 1)), min(H, int((y + h) * sy + 1))
        if x1 > x0 and y1 > y0:
            out[y0:y1, x0:x1] = frame[y0:y1, x0:x1]
    return out


def part(frame: np.ndarray, box, scale=(1.0, 1.0), width: int = 0) -> np.ndarray:
    """This box of the screen, cut out of its picture; made smaller if it is wider than width."""
    H, W = frame.shape[:2]
    x0, y0 = max(0, round(box[0] * scale[0])), max(0, round(box[1] * scale[1]))
    out = frame[y0:min(H, round((box[1] + box[3]) * scale[1])), x0:min(W, round((box[0] + box[2]) * scale[0]))]
    if out.size == 0:
        return frame
    if 0 < width < out.shape[1]:
        return np.asarray(Image.fromarray(out).resize((width, round(out.shape[0] * width / out.shape[1])), Image.LANCZOS))
    return np.ascontiguousarray(out)


def jpeg_b64(frame: np.ndarray, quality: int = 80, width: int = 0, webp: bool = False) -> str:
    """width: make it smaller first, if it is wider than this. webp: a third fewer bytes for the same picture, for a model that reads it."""
    img, buf = Image.fromarray(frame), io.BytesIO()
    if 0 < width < img.width:
        img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
    img.save(buf, "WEBP", quality=quality, method=2) if webp else img.save(buf, "JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode()


def sign(text: str) -> np.ndarray:
    """A small picture with this text in large letters."""
    img = Image.new("RGB", (360, 120), "white")
    ImageDraw.Draw(img).text((40, 25), text, fill="black", font=ImageFont.load_default(size=64))
    return np.asarray(img)


def mime(b64: str) -> str:
    return "image/webp" if b64.startswith("UklGR") else "image/png" if b64.startswith("iVBOR") else "image/jpeg"


def save_png(frame: np.ndarray, path) -> None:
    Image.fromarray(frame).save(path)
