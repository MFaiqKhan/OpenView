"""Makes the phone-link video from a demo/phone_video.py recording: the test desktop on the left, the phone on the
right, a line saying what happens, and the spoken request as sound. Quiet stretches (the model thinking) run faster,
with a badge that says so. Usage: python demo/phone_video_cut.py REC_DIR OUT.mp4
"""
import bisect
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

rec, outp = Path(sys.argv[1]), Path(sys.argv[2])
W, H, FPS = 1920, 1080, 30
BG, INK, DIM, ACCENT = (247, 246, 243), (24, 24, 30), (110, 112, 124), (107, 79, 224)
FONT = "/usr/share/fonts/noto/NotoSans-{}.ttf"


def font(size, w="Regular"):
    for f in (FONT.format(w), f"/usr/share/fonts/TTF/DejaVuSans{'-Bold' if w == 'Bold' else ''}.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


F_CAP, F_SMALL, F_BADGE, F_TITLE = font(40, "Medium"), font(22), font(26, "Bold"), font(64, "Bold")
ev = json.loads((rec / "events.json").read_text())


def frames(sub):
    out = []
    for f in sorted((rec / sub).glob("*.jpg")):
        out.append((float(f.stem.split("_")[1]), f))
    return out


desk, phone = frames("desk"), frames("phone")
dt, pt = [t for t, _ in desk], [t for t, _ in phone]
start = next(e["t"] for e in ev if e["kind"] == "scene") - 0.5
end = next((e["t"] for e in ev if e["kind"] == "end"), max(pt[-1], dt[-1]))
scenes = [(e["t"], e["text"]) for e in ev if e["kind"] == "scene"]
locked = [e["t"] for e in ev if e["kind"] == "locked"]
unlocked = [e["t"] for e in ev if e["kind"] == "unlocked"]
lock_span = (locked[0], unlocked[0]) if locked and unlocked else None
speech = next((e["t"] for e in ev if e["kind"] == "speech-start"), None)
# boxes to blur on the desktop picture (recording times, desktop pixels 1280x800): paths that name the user, ...
blurs = json.loads((rec / "blur.json").read_text()) if (rec / "blur.json").exists() else []

# real speed near anything the person does on the phone, faster in between
moments = [e["t"] for e in ev if e["kind"] in ("scene", "typed", "speech-start", "speech-end", "question", "answered",
                                               "locked", "unlocked", "stopped", "task-end")]
spans = []
for m in moments:
    a, b = m - 1.5, m + 4.5
    if spans and a <= spans[-1][1]:
        spans[-1][1] = max(spans[-1][1], b)
    else:
        spans.append([a, b])
if speech is not None:
    end_sp = next(e["t"] for e in ev if e["kind"] == "speech-end")
    spans.append([speech - 1, end_sp + 3])
    spans.sort()


def speed(t):
    if any(a <= t <= b for a, b in spans):
        return 1.0
    gap_end = min([a for a, b in spans if a > t] or [end])
    gap_start = max([b for a, b in spans if b < t] or [start])
    return 4.0 if gap_end - gap_start < 20 else 12.0       # a long wait (nothing happens): much faster


# output time -> recording time
times, t = [], start
while t < end + 1.5:
    times.append(t)
    t += speed(t) / FPS


def pick(ts, fs, t):
    i = max(0, bisect.bisect_right(ts, t) - 1)
    return fs[i][1]



def grey_lines(img, box):
    """Text lines inside box whose brightest pixel is grey (a prompt), as boxes; white text has pixels above 200."""
    import numpy as np
    x0, y0, x1, y1 = box
    a = np.asarray(img.crop(box)).astype(int).max(axis=2)
    ink = a > 70
    rows = ink.any(axis=1)
    out, y = [], 0
    while y < len(rows):
        if rows[y]:
            e = y
            while e < len(rows) and rows[e]:
                e += 1
            line = a[y:e]
            if e - y >= 5 and line.max() < 185 and (line > 70).sum() > 30:
                out.append((x0, y0 + max(0, y - 3), x1, y0 + min(len(rows), e + 3)))
            y = e
        else:
            y += 1
    return out

cache = {}


def load(p, size):
    k = (p, size)
    if k not in cache:
        if len(cache) > 40:
            cache.clear()
        cache[k] = Image.open(p).convert("RGB").resize(size, Image.LANCZOS)
    return cache[k]


def rounded(img, r):
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, img.size[0] - 1, img.size[1] - 1), r, fill=255)
    return m


# layout
DW, DH = 1200, 750
DX, DY = 80, 205
PH_H = 860
PH_W = round(PH_H * 390 / 844)
PX, PY = 1440, 150
shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
sd = ImageDraw.Draw(shadow)
sd.rounded_rectangle((DX + 6, DY + 14, DX + DW + 6, DY + DH + 14), 18, fill=(0, 0, 0, 60))
sd.rounded_rectangle((PX - 14 + 6, PY - 14 + 16, PX + PH_W + 14 + 6, PY + PH_H + 14 + 16), 58, fill=(0, 0, 0, 70))
shadow = shadow.filter(ImageFilter.GaussianBlur(18))
base = Image.new("RGBA", (W, H), BG + (255,))
base.alpha_composite(shadow)
d = ImageDraw.Draw(base)
d.rounded_rectangle((PX - 14, PY - 14, PX + PH_W + 14, PY + PH_H + 14), 58, fill=(20, 20, 24))      # phone body
d.text((DX, DY + DH + 22), "Your PC  ·  OpenView's test desktop, real model (DeepSeek V4.1 Flash)", font=F_SMALL, fill=DIM)
d.text((PX - 14, PY + PH_H + 30), "Simulated phone (Chrome at phone size)", font=F_SMALL, fill=DIM)
base = base.convert("RGB")
dmask = rounded(Image.new("RGB", (DW, DH)), 14)
pmask = rounded(Image.new("RGB", (PH_W, PH_H)), 44)

title_len = 2.6
proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                         "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
                         str(rec / "video_only.mp4")], stdin=subprocess.PIPE)

# a title card
for i in range(int(title_len * FPS)):
    im = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(im)
    a = min(1, i / 12)
    col = tuple(int(BG[k] + (INK[k] - BG[k]) * a) for k in range(3))
    dr.text((W / 2, H / 2 - 40), "OpenView on your phone", font=F_TITLE, fill=col, anchor="mm")
    dr.text((W / 2, H / 2 + 40), "Talk, watch, answer, undo, lock and unlock. Over your own Wi-Fi.", font=font(34), fill=DIM, anchor="mm")
    proc.stdin.write(im.tobytes())

out_times = []
for n, t in enumerate(times):
    im = base.copy()
    dimg = load(pick(dt, desk, t), (DW, DH))
    for bl in blurs:
        if bl["from"] <= t <= bl["to"]:
            k = DW / 1280
            x0, y0, x1, y1 = [int(v * k) for v in bl["box"]]
            dimg = dimg.copy()
            if bl.get("rows") == "grey":
                # only the text lines drawn in grey (a shell prompt: user@host), not the commands in white
                for box in grey_lines(dimg, (x0, y0, x1, y1)):
                    dimg.paste(dimg.crop(box).filter(ImageFilter.GaussianBlur(7)), box[:2])
            else:
                dimg.paste(dimg.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(9)), (x0, y0))
    if lock_span and lock_span[0] <= t <= lock_span[1]:
        dimg = dimg.filter(ImageFilter.GaussianBlur(14)).point(lambda v: int(v * 0.45))
        dd = ImageDraw.Draw(dimg)
        cx, cy = DW // 2, DH // 2 - 40                 # a padlock, drawn
        dd.arc((cx - 26, cy - 62, cx + 26, cy - 10), 180, 360, fill=(255, 255, 255), width=9)
        dd.line((cx - 22, cy - 36, cx - 22, cy - 8), fill=(255, 255, 255), width=9)
        dd.line((cx + 22, cy - 36, cx + 22, cy - 8), fill=(255, 255, 255), width=9)
        dd.rounded_rectangle((cx - 40, cy - 12, cx + 40, cy + 48), 10, fill=(255, 255, 255))
        dd.text((DW / 2, DH / 2 + 50), "Locked", font=font(44, "Medium"), fill=(255, 255, 255), anchor="mm")
        dd.text((DW / 2, DH / 2 + 100), "(lock screen drawn for this video: the test desktop has none)", font=F_SMALL,
                fill=(210, 210, 220), anchor="mm")
    im.paste(dimg, (DX, DY), dmask)
    im.paste(load(pick(pt, phone, t), (PH_W, PH_H)), (PX, PY), pmask)
    dr = ImageDraw.Draw(im)
    i = bisect.bisect_right([s for s, _ in scenes], t) - 1
    if i >= 0:
        dr.text((DX, 70), scenes[i][1], font=F_CAP, fill=INK)
        dr.rectangle((DX, 135, DX + 90, 140), fill=ACCENT)
    if speed(t) > 1:
        dr.rounded_rectangle((DX + DW - 170, DY + 18, DX + DW - 20, DY + 66), 24, fill=(24, 24, 30))
        dr.text((DX + DW - 95, DY + 42), f"{speed(t):.0f}× faster", font=F_BADGE, fill=(255, 255, 255), anchor="mm")
    if lock_span and lock_span[0] - 8 <= t <= lock_span[1] + 4:
        dr.text((DX, DY + DH + 52), "Unlock with a PIN was also tested on a real KDE lock screen.", font=F_SMALL, fill=ACCENT)
    proc.stdin.write(im.tobytes())
    out_times.append(t)

# an end card
for i in range(int(3.2 * FPS)):
    im = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(im)
    dr.text((W / 2, H / 2 - 50), "github.com/MFaiqKhan/OpenView", font=F_TITLE, fill=INK, anchor="mm")
    dr.text((W / 2, H / 2 + 40), "openview start --phone   ·   openview phone --unlock-pin", font=font(34), fill=DIM, anchor="mm")
    proc.stdin.write(im.tobytes())
proc.stdin.close()
proc.wait()

# the spoken request where it was spoken (the fake microphone had 0.6 s of silence first)
audio_at = None
if speech is not None:
    k = bisect.bisect_left(out_times, speech + 0.6)
    audio_at = title_len + k / FPS
if audio_at is not None and (rec / "said.wav").exists():
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(rec / "video_only.mp4"), "-i", str(rec / "said.wav"),
                    "-filter_complex", f"[1]adelay={int(audio_at * 1000)}|{int(audio_at * 1000)},apad[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", str(outp)], check=True)
else:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(rec / "video_only.mp4"), "-c", "copy", str(outp)], check=True)
print(outp, f"{len(times) / FPS + title_len + 3.2:.1f} s")
