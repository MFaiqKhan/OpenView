"""Frame helpers: change detection, waiting for the UI to settle, masking, encoding."""
from __future__ import annotations

import base64
import io
import time

import numpy as np
from PIL import Image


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
    if a.shape != b.shape:
        return a.size
    d = np.abs(a[::2, ::2].astype(np.int16) - b[::2, ::2].astype(np.int16)).max(axis=2)
    return int((d > thr).sum())


def changed_tiles(a: np.ndarray, b: np.ndarray, grid=(16, 10), thr=6.0) -> list[tuple[int, int]]:
    sa, sb = small(a), small(b)
    h, w = sa.shape[:2]
    gh, gw = h // grid[1], w // grid[0]
    out = []
    for j in range(grid[1]):
        for i in range(grid[0]):
            d = np.abs(sa[j*gh:(j+1)*gh, i*gw:(i+1)*gw] - sb[j*gh:(j+1)*gh, i*gw:(i+1)*gw]).mean()
            if d > thr:
                out.append((i, j))
    return out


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
    changed = before is not None and diff(last, before) > thr
    return last, changed, time.time() - t0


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


def jpeg_b64(frame: np.ndarray, quality: int = 80, width: int = 0) -> str:
    """width: make it smaller first, if it is wider than this."""
    img, buf = Image.fromarray(frame), io.BytesIO()
    if 0 < width < img.width:
        img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
    img.save(buf, "JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode()


def save_png(frame: np.ndarray, path) -> None:
    Image.fromarray(frame).save(path)
