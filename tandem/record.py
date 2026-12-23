"""Demo recording: OpenView films its own session, in one take.

What goes into the video:
  - the screen, from the same screen share OpenView works with (a second reader of it, full size, 30 frames/s);
  - the microphone and the sound the computer plays (OpenView's voice), each as its own track first;
  - an inset "What the model can see": the screen with everything outside the window the model reads darkened,
    and hidden (blackout) windows painted over, twice a second;
  - captions from what the panel showed: what you said, what OpenView does, what it asks.

The raw parts stay next to the video with their SHA-256 in record.json, so anyone can check that the video was
made from them. Only the joining at the end (ffmpeg) is done after the session; nothing is cut.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

INSET = 0.27            # width of the inset, as part of the video's width
VIEW_EVERY = 0.5        # seconds between two pictures of the model's view


def _default(kind: str) -> str | None:
    """The default microphone ("source") or speaker ("sink") of PipeWire/PulseAudio."""
    try:
        r = subprocess.run(["pactl", f"get-default-{kind}"], capture_output=True, text=True, timeout=3)
        return r.stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def caption_of(d: dict) -> str | None:
    """A caption for one message to the panel, or None."""
    if d.get("heard"):
        return f"You: “{d['heard']}”"
    if "confirm" in d and isinstance(d["confirm"], dict):
        return "OpenView asks: " + " ".join(str(d["confirm"].get("text", "")).split())
    if d.get("say"):
        return "OpenView: " + " ".join(d["say"].split())
    if d.get("state") in ("acting", "thinking", "checking", "done", "blocked", "paused") and d.get("text"):
        return "OpenView: " + " ".join(str(d["text"]).split())
    return None


def srt(captions: list[tuple[float, str]], t0: float, end: float, longest: float = 6.0) -> str:
    """captions: (wall time, text). Each stays until the next one, at most `longest` seconds."""
    def ts(x):
        x = max(0.0, x)
        h, r = divmod(x, 3600)
        m, s = divmod(r, 60)
        return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s - int(s)) * 1000)) % 1000:03d}"

    out, n = [], 0
    caps = [(t, c) for t, c in captions if t >= t0 - 0.5]
    for i, (t, c) in enumerate(caps):
        nxt = caps[i + 1][0] if i + 1 < len(caps) else end
        a, b = t - t0, min(nxt, t + longest, end) - t0
        if b - a < 0.3:
            continue
        n += 1
        out.append(f"{n}\n{ts(a)} --> {ts(b)}\n{c}\n")
    return "\n".join(out)


def model_view(frame, screen, focus, hidden, own, width: int = 640):
    """A picture of what the model can see. frame: the screen as an RGB array (any size);
    screen: its size in screen units; focus: boxes the model reads; hidden: blackout boxes; own: OpenView's panel."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    fh, fw = frame.shape[:2]
    W, H = screen
    sx, sy = fw / W, fh / H

    def px(b):
        x, y, w, h = b
        return max(0, int(x * sx)), max(0, int(y * sy)), min(fw, int((x + w) * sx)), min(fh, int((y + h) * sy))

    view = (frame.astype(np.float32) * 0.16).astype(np.uint8)
    for b in focus:
        x0, y0, x1, y1 = px(b)
        view[y0:y1, x0:x1] = frame[y0:y1, x0:x1]
    for b in list(hidden) + list(own):
        x0, y0, x1, y1 = px(b)
        view[y0:y1, x0:x1] = (20, 20, 24)
    img = Image.fromarray(view).resize((width, int(round(fh * width / fw))), Image.BILINEAR)
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 15)
        small = ImageFont.truetype("DejaVuSans.ttf", 13)
    except OSError:
        font = small = ImageFont.load_default()
    k = width / fw
    for b in hidden:
        x0, y0, x1, y1 = (int(v * k) for v in px(b))
        if x1 - x0 > 50 and y1 - y0 > 24:
            d.rectangle((x0, y0, x1 - 1, y1 - 1), outline=(229, 72, 77), width=2)
            d.text(((x0 + x1) / 2, (y0 + y1) / 2), "hidden from the model", fill=(229, 72, 77), font=small, anchor="mm")
    for b in focus[:1]:
        x0, y0, x1, y1 = (int(v * k) for v in px(b))
        d.rectangle((x0, y0, x1 - 1, y1 - 1), outline=(53, 178, 106), width=2)
    bar = Image.new("RGB", (img.width, 26), (8, 9, 11))
    ImageDraw.Draw(bar).text((10, 13), "What the model can see", fill=(242, 243, 245), font=font, anchor="lm")
    out = Image.new("RGB", (img.width + 4, img.height + 30), (60, 64, 72))
    out.paste(bar, (2, 2))
    out.paste(img, (2, 28))
    return out


class ScreenRecorder:
    def __init__(self, backend, out: str | Path, overlay=None, hidden=None, mic: str | None = None,
                 sound: bool = True, log=print):
        self.b, self.overlay, self.hidden, self.log = backend, overlay, hidden or (lambda: []), log
        self.out = Path(out).expanduser().resolve()
        if self.out.suffix.lower() != ".mp4":
            self.out = self.out.with_suffix(".mp4")
        self.parts = self.out.with_name(self.out.stem + "-parts")
        # written on a fast local disk while recording (a stalling network or NTFS drive froze the screen share),
        # moved next to the video at the end
        cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "tandem"
        self.work = cache / ("recording-" + time.strftime("%Y%m%d-%H%M%S"))
        (self.work / "view").mkdir(parents=True, exist_ok=True)
        self.screen_file = self.work / "screen.h264"     # give it to the desktop backend as record_to, before it starts
        self.mic = mic or _default("source")
        sink = _default("sink") if sound else None
        self.monitor = sink + ".monitor" if sink else None
        self.captions: list[tuple[float, str]] = []
        self.views: list[tuple[float, str]] = []
        self.audio: list[dict] = []
        self._stop = threading.Event()
        self.t0 = None

    # ---------- during the session ----------
    def start(self):
        if not hasattr(self.b, "start_recording"):
            raise RuntimeError("recording works only with the Wayland desktop for now")
        if not shutil.which("ffmpeg"):
            raise RuntimeError("recording needs ffmpeg")
        self.out.parent.mkdir(parents=True, exist_ok=True)
        if self.parts.exists():
            shutil.rmtree(self.parts)
        for name, dev in (("mic", self.mic), ("computer", self.monitor)):
            if not dev:
                continue
            f = self.work / f"{name}.wav"
            p = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "pulse", "-i", dev,
                                  "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", "-y", str(f)],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            self.audio.append({"name": name, "device": dev, "file": f, "proc": p, "t": time.time()})
        self.t0 = self.b.start_recording(str(self.screen_file))
        if self.overlay is not None:
            self.overlay.watchers.append(self._watch)
            self.overlay.send(recording=True)
        threading.Thread(target=self._views, daemon=True).start()
        self.log(f"Recording to {self.out}")
        return self

    def note(self, text: str):
        """A caption from somewhere other than the panel (`openview run` has no panel)."""
        if text:
            self.captions.append((time.time(), " ".join(text.split())[:240]))

    def _watch(self, d: dict):
        c = caption_of(d)
        if c:
            self.captions.append((time.time(), c[:240]))

    def _views(self):
        last = None
        while not self._stop.is_set():
            t = time.time()
            try:
                frame, _ = self.b.frame()
                if frame is not None:
                    own = self.b.overlay_boxes() if hasattr(self.b, "overlay_boxes") else []
                    hid = [b for b in self.hidden() or []]
                    focus = [] if any(self._covers(h, f) for h in hid for f in self.b.focus_boxes()[:1]) else self.b.focus_boxes()
                    key = (frame.shape, tuple(map(tuple, focus)), tuple(map(tuple, hid)), int(frame[::37, ::41].sum()))
                    if key != last:
                        f = self.work / "view" / f"{len(self.views):05d}.jpg"
                        model_view(frame, self.b.screen_size(), focus, hid, own).save(f, quality=82)
                        self.views.append((t, f.name))
                        last = key
            except Exception as e:  # noqa: BLE001  the inset never stops the session
                self.log(f"recorder: model view skipped ({e})")
            self._stop.wait(max(0.05, VIEW_EVERY - (time.time() - t)))

    @staticmethod
    def _covers(h, f):
        return abs(h[0] - f[0]) < 4 and abs(h[1] - f[1]) < 4 and abs(h[2] - f[2]) < 8 and abs(h[3] - f[3]) < 8

    # ---------- after the session ----------
    def finish(self) -> Path | None:
        if self.t0 is None:
            return None
        # "openview quit" waits while this file exists: moving and joining a long recording takes minutes,
        # and ending OpenView in the middle of it loses the sound and the captions
        busy = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "tandem" / "recording.finishing"
        try:
            busy.parent.mkdir(parents=True, exist_ok=True)
            busy.write_text(str(os.getpid()))
        except OSError:
            busy = None
        import signal
        import threading
        old = None
        if threading.current_thread() is threading.main_thread():
            old = signal.signal(signal.SIGINT, signal.SIG_IGN)   # a second Ctrl+C must not cut the saving in half
        try:
            return self._finish()
        finally:
            if old is not None:
                signal.signal(signal.SIGINT, old)
            if busy is not None:
                busy.unlink(missing_ok=True)

    def _finish(self) -> Path | None:
        end = time.time()
        self._stop.set()
        if self.overlay is not None:
            self.overlay.send(recording=False)
            if self._watch in self.overlay.watchers:
                self.overlay.watchers.remove(self._watch)
        self.b.stop_recording()
        for a in self.audio:
            try:
                a["proc"].communicate(b"", timeout=0.1)
            except subprocess.TimeoutExpired:
                pass
            a["proc"].terminate()      # ffmpeg ends its file properly on SIGTERM
            try:
                a["proc"].wait(5)
            except subprocess.TimeoutExpired:
                a["proc"].kill()
        shutil.move(str(self.work), str(self.parts))
        for a in self.audio:
            a["file"] = self.parts / a["file"].name
        self.log("Joining the recording (this takes about as long as a third of the video)...")
        (self.parts / "captions.srt").write_text(srt(self.captions, self.t0, end), encoding="utf-8")
        self._view_list(end)
        ok = self._join(end)
        meta = {"started": self.t0, "ended": end, "seconds": round(end - self.t0, 2), "video": self.out.name if ok else None,
                "audio": [{"name": a["name"], "device": a["device"], "offset_s": round(a["t"] - self.t0, 3)} for a in self.audio],
                "captions": len(self.captions), "model_view_pictures": len(self.views),
                "sha256": {p.name: _sha(p) for p in sorted(self.parts.glob("*")) if p.is_file() and p.name != "record.json"}}
        if ok:
            meta["sha256"]["video:" + self.out.name] = _sha(self.out)
        (self.parts / "record.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        if ok:
            shutil.copy(self.parts / "captions.srt", self.out.with_suffix(".srt"))
            self.log(f"Video: {self.out}  (captions also in {self.out.with_suffix('.srt').name}; raw parts and their hashes in {self.parts.name}/)")
            return self.out
        self.log(f"The video could not be joined; the raw parts are in {self.parts}")
        return None

    def _view_list(self, end):
        lines = ["ffconcat version 1.0"]
        views = [(t, f) for t, f in self.views]
        if not views:
            return
        if views[0][0] > self.t0:
            views[0] = (self.t0, views[0][1])
        for i, (t, f) in enumerate(views):
            nxt = views[i + 1][0] if i + 1 < len(views) else end
            lines += [f"file 'view/{f}'", f"duration {max(0.04, nxt - max(t, self.t0)):.3f}"]
        lines.append(f"file 'view/{views[-1][1]}'")    # the last one twice: ffmpeg's concat needs it to keep the last duration
        (self.parts / "view.txt").write_text("\n".join(lines) + "\n")

    def _join(self, end) -> bool:
        cmd = ["nice", "-n", "19", "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
               "-r", "30", "-f", "h264", "-i", str(self.parts / "screen.h264")]
        n = 1
        audio_in = []
        for a in self.audio:
            if a["file"].exists() and a["file"].stat().st_size > 1000:
                cmd += ["-itsoffset", f"{a['t'] - self.t0:.3f}", "-i", str(a["file"])]
                audio_in.append(n)
                n += 1
        view = self.parts / "view.txt"
        # PipeWire sends no frames while nothing on the screen changes, so a still end is missing: hold the last frame
        r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v", "-show_entries",
                            "stream=nb_read_packets", "-of", "csv=p=0", str(self.parts / "screen.h264")], capture_output=True, text=True)
        try:
            short = max(0.0, (end - self.t0) - int(r.stdout.strip().split(",")[0]) / 30)
        except ValueError:
            short = 0.0
        hold = f"tpad=stop_mode=clone:stop_duration={short + 0.5:.2f}," if short > 0.05 else ""
        fc = []
        if view.exists():
            cmd += ["-f", "concat", "-safe", "0", "-i", str(view)]
            W = getattr(self.b, "record_size", (min(self.b.screen_size()[0], 1920), 0))[0]     # the size the screen is encoded at
            fc.append(f"[{n}:v]scale={int(W * INSET) // 2 * 2}:-2,format=yuv420p[ins];"
                      f"[0:v]{hold}null[base];[base][ins]overlay=x=24:y=main_h-overlay_h-24:shortest=0:eof_action=repeat[v]")
            n += 1
        else:
            fc.append(f"[0:v]{hold}null[v]")
        if audio_in:
            fc.append("".join(f"[{i}:a]" for i in audio_in) + f"amix=inputs={len(audio_in)}:normalize=0:duration=longest[a]")
        subs = (self.parts / "captions.srt").read_text().strip() != ""
        if subs:
            cmd += ["-i", str(self.parts / "captions.srt")]
        cmd += ["-filter_complex", ";".join(fc), "-map", "[v]"]
        if audio_in:
            cmd += ["-map", "[a]", "-c:a", "aac", "-b:a", "160k"]
        if subs:
            cmd += ["-map", f"{n}:s", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng"]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-t", f"{end - self.t0:.2f}", "-movflags", "+faststart", str(self.out)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            (self.parts / "join-error.txt").write_text(" ".join(cmd) + "\n\n" + r.stderr)
            return False
        return True
