"""OpenView on your phone: a page served by OpenView itself over your Wi-Fi.

Pair once by scanning a QR code on the computer. Then the phone can give tasks (hold to talk, or type), see what
OpenView is doing and the screen it works on, answer its questions (Do it / Cancel), stop it and undo the last task.

Nothing goes through the internet: the phone talks straight to this computer. The connection is HTTPS with a
certificate made on this computer, so the phone warns once ("not private"); the QR code carries a secret key that
every request must show. Only addresses of the local network are served. Windows hidden from the model are painted
over on the phone's picture too.
"""
from __future__ import annotations

import contextlib
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import socketserver
import ssl
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .osp import config_dir

CONF = config_dir()
PAIR = CONF / "phone.json"
CERT, KEY = CONF / "phone-cert.pem", CONF / "phone-key.pem"
PORT = 8765
PAGE = Path(__file__).with_name("phone_page.html")
CGNAT = ipaddress.ip_network("100.64.0.0/10")      # Tailscale and similar private overlays
MAX_BODY = 8 << 20                                  # a spoken task of a minute is far smaller
BAD_TRIES, LOCK_SECONDS = 8, 600


# ---------------- pairing: key, address, certificate ----------------
def _private(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".new")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def pairing(new: bool = False) -> dict:
    """{"key", "port"}: made once, kept until `openview phone --new` (which unpairs every phone)."""
    try:
        p = json.loads(PAIR.read_text())
        if not new and len(p.get("key", "")) >= 32:
            return p
    except (OSError, ValueError):
        p = {}
    p = {"key": secrets.token_urlsafe(32), "port": int(p.get("port") or PORT)}
    _private(PAIR, json.dumps(p).encode())
    return p


def lan_address() -> str:
    """The address other devices on the network reach this computer at (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))        # TEST-NET: only picks the outgoing interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def local_client(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    return a.is_loopback or a.is_private or a.is_link_local or (a.version == 4 and a in CGNAT)


def certificate(ip: str) -> str:
    """A certificate for this computer's address, made here; remade when the address changes. Its SHA-256."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    try:
        cert = x509.load_pem_x509_certificate(CERT.read_bytes())
        names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        ok = ipaddress.ip_address(ip) in names.get_values_for_type(x509.IPAddress) and KEY.exists() and \
            cert.not_valid_after_utc.timestamp() > time.time() + 30 * 86400
    except (OSError, ValueError, x509.ExtensionNotFound):
        ok = False
    if not ok:
        key = ec.generate_private_key(ec.SECP384R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"OpenView on {socket.gethostname()}"[:64])])
        now = time.time()
        import datetime as dt
        alt = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
        if ip != "127.0.0.1":
            alt.append(x509.IPAddress(ipaddress.ip_address(ip)))
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(dt.datetime.fromtimestamp(now - 86400, dt.timezone.utc))
                .not_valid_after(dt.datetime.fromtimestamp(now + 397 * 86400, dt.timezone.utc))
                .add_extension(x509.SubjectAlternativeName(alt), critical=False)
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .sign(key, hashes.SHA384()))
        _private(KEY, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()))
        _private(CERT, cert.public_bytes(serialization.Encoding.PEM))
    return cert.fingerprint(hashes.SHA256()).hex(":").upper()


def link(p: dict | None = None, ip: str | None = None) -> str:
    p = p or pairing()
    return f"https://{ip or lan_address()}:{p['port']}/#k={p['key']}"


def qr_text(url: str) -> str:
    import segno
    import io
    out = io.StringIO()
    segno.make(url, error="m").terminal(out=out, compact=True, border=2)
    return out.getvalue()


def qr_png(url: str, path: Path, scale: int = 8) -> Path:
    import segno
    path.parent.mkdir(parents=True, exist_ok=True)
    segno.make(url, error="m").save(str(path), scale=scale, border=3, dark="#111", light="#fff")
    return path


# ---------------- what the phone shows ----------------
class Hub:
    """Everything the phone may show, with a version number the phone waits on."""

    def __init__(self):
        self.cond = threading.Condition()
        self.v = int(time.time() * 1000)      # never lower than before OpenView was started again: a phone that still asks for "newer than ..." is answered at once
        self.s = {"state": "idle", "text": "", "busy": False, "heard": "", "question": None, "log": [],
                  "recording": False, "queue": [], "can_undo": False, "changes": 0}
        self._n = self.v                      # a number no other session has used: 23 December 2026, a phone that still showed the last session's first
        #                                       question ("Delete the draft?") approved the new session's first one ("Place order?")
        self.answers: dict[int, bool] = {}

    def _bump(self):
        self.v += 1
        self.cond.notify_all()

    def _line(self, who: str, text: str):
        log = self.s["log"]
        if text and not (log and log[-1]["who"] == who and log[-1]["text"] == text):
            log.append({"who": who, "text": text[:600], "t": round(time.time(), 1)})
            del log[:-40]

    def feed(self, msg: dict):
        """A message of the island (overlay.send)."""
        if set(msg) <= {"level", "marks", "moved", "edge", "corner", "layout"}:
            return                                        # many a second and nothing the phone shows
        with self.cond:
            if "state" in msg:
                self.s["state"], self.s["text"] = msg["state"], msg.get("text", "")
            if "busy" in msg:
                self.s["busy"] = bool(msg["busy"])
            if "recording" in msg:
                self.s["recording"] = bool(msg["recording"])
            if "can_undo" in msg:
                self.s["can_undo"], self.s["changes"] = bool(msg["can_undo"]), int(msg.get("changes") or 0)
            if msg.get("heard"):
                self.s["heard"] = msg["heard"]
            if msg.get("say"):
                self._line("openview", msg["say"])
            self._bump()

    def you(self, text: str):
        with self.cond:
            self._line("you", text)
            self._bump()

    def ask(self, text: str, seconds: int, **buttons) -> int:
        """buttons: what stands on them, yes="Send it", no="Don't send"."""
        with self.cond:
            self._n += 1
            self.s["question"] = {"id": self._n, "text": text, "seconds": seconds, "until": round(time.time() + seconds, 1), **buttons}
            self._bump()
            return self._n

    def asked_done(self, qid: int):
        with self.cond:
            if self.s["question"] and self.s["question"]["id"] == qid:
                self.s["question"] = None
                self._bump()

    def wait(self, since: int, timeout: float = 25.0) -> dict:
        with self.cond:
            if self.v <= since:
                self.cond.wait(timeout)
            return {"v": self.v, **json.loads(json.dumps(self.s))}


class Mirror:
    """Stands where the island stands: every message goes to the island (if any) and to the phone; a question is
    asked on both, and the first answer counts (the island's, the phone's or a spoken one)."""

    def __init__(self, inner, hub: Hub):
        self.__dict__["inner"], self.__dict__["hub"] = inner, hub
        self.__dict__["phone_answer"] = {}
        self.__dict__["_first"], self.__dict__["_shown"] = threading.Lock(), None      # (the phone's number of the open question, the island's)

    def __getattr__(self, name):
        inner = self.__dict__["inner"]
        if inner is None:
            if name == "watchers":
                return self.__dict__.setdefault("_watchers", [])
            if name.startswith("on_") or name == "layout":
                return self.__dict__.get("_" + name)
            raise AttributeError(name)
        return getattr(inner, name)

    def __setattr__(self, name, value):
        inner = self.__dict__["inner"]
        if inner is None:
            self.__dict__["_" + name] = value
        else:
            setattr(inner, name, value)

    def send(self, **msg):
        self.hub.feed(msg)
        if self.inner is not None:
            self.inner.send(**msg)

    def answer(self, qid: int, ok: bool) -> bool:
        with self._first:
            q = self.hub.s["question"]
            if not q or q["id"] != qid or qid in self.phone_answer:
                return False                               # an old question: answered or timed out already
            there = getattr(self.inner, "answered_elsewhere", None)
            if there is not None and self._shown and self._shown[0] == qid and not there(self._shown[1], ok):
                return False                               # the island was faster
            self.phone_answer[qid] = ok
            return True

    def confirm(self, text: str, seconds: int = 15, also=None, stop=None, **buttons):
        qid = self.hub.ask(text, seconds, **buttons)

        def either():
            if qid in self.phone_answer:
                return self.phone_answer[qid]
            return also() if also is not None else None
        if isinstance(getattr(self.inner, "n", None), int):
            self.__dict__["_shown"] = (qid, self.inner.n + 1)
        try:
            if self.inner is not None:
                return self.inner.confirm(text, seconds, also=either, stop=stop, **buttons)
            t0 = time.time()
            while time.time() - t0 < seconds:
                if stop is not None and stop.is_set():
                    return False
                a = either()
                if a is not None:
                    return a
                time.sleep(0.05)
            return None
        finally:
            self.hub.asked_done(qid)
            with self._first:
                self.__dict__["_shown"] = None
                self.phone_answer.pop(qid, None)

    def close(self):
        if self.inner is not None:
            self.inner.close()


# ---------------- speech from the phone ----------------
def decode_audio(data: bytes):
    """Any recording a phone browser makes (webm/opus, mp4/aac, ogg, wav) -> 16 kHz mono float32."""
    import numpy as np
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000", "-f", "f32le", "pipe:1"],
                       input=data, capture_output=True, timeout=60)
    if p.returncode != 0:
        raise ValueError("the recording could not be read: " + p.stderr.decode(errors="replace")[-200:])
    return np.frombuffer(p.stdout, dtype=np.float32)


# ---------------- the server ----------------
class Phone:
    """Serves the phone page and its API for one Session. screen() -> RGB frame; hidden() -> boxes not to show."""

    def __init__(self, session, backend=None, hidden=None, port: int | None = None, host: str = "0.0.0.0",
                 show_screen: bool = True, stt=None, log=print, stt_name: str = "quick", screen_lock=None):
        from . import unlock as screen_lock_default
        self.session, self.b, self.hidden = session, backend, hidden or (lambda: [])
        self.lock = screen_lock or screen_lock_default      # locked() / lock() / unlock() / check_pin(); tests pass their own
        self._awake = None
        self.show_screen, self.log, self.stt_name = show_screen, log, stt_name
        self.pair = pairing()
        self.port = self.pair["port"] if port is None else port
        self.host = host
        self.ip = lan_address()
        self.fingerprint = certificate(self.ip)
        self.hub = session.overlay.hub if isinstance(session.overlay, Mirror) else None
        if self.hub is None:
            self.hub = Hub()
            session.overlay = Mirror(session.overlay, self.hub)
        self._stt = stt
        self._stt_lock = threading.Lock()
        self._bad: dict[str, dict[str, float]] = {}      # address -> the wrong keys it sent (their hash) and when
        self._pair_seen = self._pair_time()
        self._talk = 0
        self._shot: tuple[float, bytes] = (0.0, b"")
        self.httpd: ThreadingHTTPServer | None = None
        self.seen: set[str] = set()                       # phones that came in, by address

    @staticmethod
    def _pair_time() -> int:
        try:
            return PAIR.stat().st_mtime_ns
        except OSError:
            return 0

    def _key(self) -> str:
        """The key phones need now. "New code" writes a new one while OpenView runs: a lost phone must be out at once."""
        t = self._pair_time()
        if t and t != self._pair_seen:
            self._pair_seen = t
            new = pairing()
            if new["key"] != self.pair["key"]:
                self.pair = {**new, "port": self.pair["port"]}
                self._bad.clear()
                self.seen.clear()
                self.log("New pairing code: phones paired before are out.")
        return self.pair["key"]

    # what the API does -------------------------------------------------------
    def task(self, text: str, spoken: bool = False):
        from .voice import Speech, strip_wake
        text = " ".join(text.split())[:2000]
        if not text:
            return
        _, rest = strip_wake(text)
        now = time.time()
        self.hub.you(rest)
        # spoken words begin when the button went down (talking): a yes from before the question is not its answer
        self.session.events.put(Speech("final", "OpenView, " + rest, now, now - 0.001 if spoken else now, ours=True))

    def talking(self):
        """The phone's talk button is down: pause the running task, as speaking to the computer does."""
        from .voice import Speech
        self.session.events.put(Speech("start", t=time.time(), ours=True))
        self._talk += 1
        mine = self._talk

        def lost():
            """The phone went away before its words came: the task it paused must not wait for them."""
            if self._talk == mine:
                now = time.time()
                self.session.events.put(Speech("final", "", now, now))
        t = threading.Timer(90, lost)            # the task itself gives up after 120 s of pause
        t.daemon = True
        t.start()

    def unheard(self):
        """Nothing came of the talk button: a task it paused goes on."""
        from .voice import Speech
        self._talk += 1
        now = time.time()
        self.session.events.put(Speech("final", "", now, now))

    def voice(self, data: bytes) -> str:
        from .voice import Speech, transcribe
        self._talk += 1
        try:
            audio = decode_audio(data)
            if len(audio) < 16000 * 0.3:
                raise ValueError("too short")
            with self._stt_lock:
                if self._stt is None:
                    listener = getattr(self.session, "listener", None)
                    self._stt = getattr(listener, "stt", None)
                if self._stt is None:
                    from .speech import shared
                    self._stt = shared(self.stt_name, self.log)
                text, _ = transcribe(self._stt, audio)
        except Exception:
            now = time.time()
            self.session.events.put(Speech("final", "", now, now))   # lets a task paused by the button go on
            raise
        if text:
            self.task(text, spoken=True)
        else:
            now = time.time()
            self.session.events.put(Speech("final", "", now, now))
        return text

    def stop(self):
        self.session.stop_task("phone")

    def pause(self):
        """Pause holds the running task, Continue goes on: the same as saying "pause" and "continue"."""
        if self.session.paused_by_user():
            self.session.continue_task("phone")
        else:
            self.session.pause_task("phone")

    def undo(self):
        self.task("undo that")

    def changes(self) -> dict:
        """What the last task changed in the user's files. A phone that may not see the screen gets no lines from inside them."""
        from . import whatchanged as W
        rw = self.session.last_rewind
        try:
            return W.as_json(W.gather(rw) if rw is not None else [], lines=self.show_screen)
        except (OSError, ValueError) as e:           # the restore point is gone, or damaged
            return {"said": f"{getattr(e, 'strerror', None) or e}", "items": [], "more": 0}

    def put_back(self, path: str) -> dict:
        """One of them as it was before. The session does it between two tasks, never this thread beside one."""
        from .voice import Speech
        ev = Speech("put_back", path, t=time.time())
        ev.done, ev.said, ev.ok = threading.Event(), "", False
        self.session.events.put(ev)
        if not ev.done.wait(20):
            return {"ok": False, "error": "OpenView is busy. Try again in a moment."}
        self.hub.feed({"say": ev.said})
        return {"ok": True, "done": ev.ok, "said": ev.said or "That went wrong. It stays as it is."}

    def answer(self, qid: int, ok: bool) -> bool:
        return self.session.overlay.answer(qid, ok)

    def lock_state(self) -> dict:
        L = self.lock
        return {"locked": L.locked(), "unlock": L.enabled(), "off": L.off_reason(), "windows": L.WINDOWS,
                "awake": bool(self._awake and self._awake.held)}

    def unlock(self, pin: str) -> dict:
        L = self.lock
        if L.WINDOWS:
            return {"ok": False, "error": L.unlock()[1]}
        if L.locked() is False:
            return {"ok": True, "already": True}
        right, why = L.check_pin(pin)
        if not right:
            self.log("A wrong unlock PIN came from the phone.")
            return {"ok": False, "error": why}
        done, why = L.unlock()
        if done:
            self.log("Unlocked from the phone.")
            self.session.say("Unlocked from your phone.")
        return {"ok": done, "error": why}

    def lock_now(self) -> dict:
        done, why = self.lock.lock()
        if done:
            self.log("Locked from the phone.")
        return {"ok": done, "error": why}

    def keep_awake(self, on: bool) -> dict:
        from .awake import Awake
        if self._awake is None:
            self._awake = Awake(log=self.log)
        if on:
            self._awake.hold("The phone asked the computer to stay awake")
        else:
            self._awake.release()
        return {"ok": True, "awake": self._awake.held}

    def screen(self, width: int = 960) -> bytes | None:
        if not self.show_screen or self.b is None:
            return None
        t, data = self._shot
        if time.time() - t < 0.4 and data:
            return data
        import io
        import numpy as np
        from PIL import Image, ImageDraw
        frame, _ = self.b.frame()
        if frame is None:
            return None
        fh, fw = frame.shape[:2]
        W, H = self.b.screen_size()
        sx, sy = fw / W, fh / H
        view = np.array(frame, copy=True)
        boxes = []
        for x, y, w, h in list(self.hidden() or []):
            x0, y0 = max(0, int(x * sx)), max(0, int(y * sy))
            x1, y1 = min(fw, int((x + w) * sx)), min(fh, int((y + h) * sy))
            if x1 > x0 and y1 > y0:
                view[y0:y1, x0:x1] = (24, 24, 30)
                boxes.append((x0, y0, x1, y1))
        l, t, w, h = self.b.view()                 # with several monitors: the one with the window in front
        if (w, h) != (W, H):
            l, t = int(l * sx), int(t * sy)
            view = view[t:t + int(h * sy), l:l + int(w * sx)]
            fh, fw = view.shape[:2]
            boxes = [(max(0, a - l), max(0, b - t), min(fw, c - l), min(fh, e - t)) for a, b, c, e in boxes]
        width = max(240, min(width, 1600, fw))
        img = Image.fromarray(view).resize((width, int(round(fh * width / fw))), Image.BILINEAR)
        d, k = ImageDraw.Draw(img), width / fw
        for x0, y0, x1, y1 in boxes:
            if (x1 - x0) * k > 60 and (y1 - y0) * k > 20:
                d.text((x0 * k + 8, y0 * k + 6), "hidden", fill=(150, 150, 160))
        out = io.BytesIO()
        img.save(out, "JPEG", quality=68)
        self._shot = (time.time(), out.getvalue())
        return self._shot[1]

    # the network part --------------------------------------------------------
    def allowed(self, ip: str, key: str | None) -> str:
        """'' if fine, otherwise why not."""
        if not local_client(ip):
            return "only devices on your own network"
        now = time.time()
        right = self._key()
        # by key, not by request: an unpaired phone that keeps asking with its one old key guesses nothing
        tries = self._bad[ip] = {k: t for k, t in self._bad.get(ip, {}).items() if now - t < LOCK_SECONDS}
        if len(tries) >= BAD_TRIES:
            return "too many wrong keys; wait ten minutes"
        if not key or not hmac.compare_digest(key.encode(), right.encode()):
            tries.setdefault(hashlib.sha256((key or "").encode()).hexdigest(), now)
            return "not paired: scan the QR code on the computer again"
        if ip not in self.seen:
            self.seen.add(ip)
            self.log(f"A phone at {ip} is connected.")
        return ""

    def start(self) -> "Phone":
        phone = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "OpenView"
            sys_version = ""

            def log_message(self, *a):            # no request lines with keys in a log
                pass

            def reply(self, code: int, body: bytes, kind: str = "application/json", extra: dict | None = None):
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob: data:; "
                                 "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; media-src 'self' blob:; "
                                 "connect-src 'self'; frame-ancestors 'none'")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def js(self, code: int, obj):
                self.reply(code, json.dumps(obj).encode())

            def gate(self) -> bool:
                why = phone.allowed(self.client_address[0], self.headers.get("X-OpenView-Key"))
                if why:
                    self.js(403 if "network" in why else 401, {"error": why})
                return not why

            def body(self) -> bytes:
                n = int(self.headers.get("Content-Length") or 0)
                if n > MAX_BODY:
                    raise ValueError("too large")
                data = self.rfile.read(n)
                if len(data) < n:
                    raise ConnectionError("only a part of it arrived")       # half a sentence is not what they said
                return data

            def do_GET(self):
                u = urlparse(self.path)
                if not local_client(self.client_address[0]):
                    return self.js(403, {"error": "only devices on your own network"})
                if u.path in ("/", "/index.html"):
                    return self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
                if u.path == "/manifest.json":
                    return self.reply(200, json.dumps(MANIFEST).encode(), "application/manifest+json")
                if u.path == "/icon.svg":
                    return self.reply(200, ICON.encode(), "image/svg+xml")
                if u.path in ("/icon-180.png", "/icon-192.png", "/icon-512.png"):
                    return self.reply(200, (ICONS / f"openview-{u.path[6:-4]}.png").read_bytes(), "image/png")
                if not self.gate():
                    return
                if u.path == "/api/state":
                    since = int((parse_qs(u.query).get("since") or ["-1"])[0])
                    return self.js(200, phone.hub.wait(since))
                if u.path == "/api/screen":
                    w = int((parse_qs(u.query).get("w") or ["960"])[0])
                    data = phone.screen(w)
                    if data is None:
                        return self.js(404, {"error": "the screen is not shared with the phone"})
                    return self.reply(200, data, "image/jpeg")
                if u.path == "/api/hello":
                    return self.js(200, {"name": socket.gethostname(), "screen": phone.show_screen and phone.b is not None,
                                         **phone.lock_state()})
                if u.path == "/api/lock":
                    return self.js(200, phone.lock_state())
                if u.path == "/api/changes":
                    return self.js(200, phone.changes())
                self.js(404, {"error": "no such page"})

            do_HEAD = do_GET

            def do_POST(self):
                if not self.gate():
                    return
                path = urlparse(self.path).path
                try:
                    if path == "/api/voice":
                        try:
                            data = self.body()
                        except (OSError, ValueError):
                            phone.unheard()
                            raise
                        return self.js(200, {"text": phone.voice(data)})
                    data = json.loads(self.body() or b"{}")
                    if path == "/api/task":
                        phone.task(str(data.get("text", "")))
                    elif path == "/api/talking":
                        phone.talking()
                    elif path == "/api/stop":
                        phone.stop()
                    elif path == "/api/pause":
                        phone.pause()
                    elif path == "/api/undo":
                        phone.undo()
                    elif path == "/api/changes/back":
                        return self.js(200, phone.put_back(str(data.get("path", ""))[:4000]))
                    elif path == "/api/unlock":
                        return self.js(200, phone.unlock(str(data.get("pin", ""))[:20]))
                    elif path == "/api/lock":
                        return self.js(200, phone.lock_now())
                    elif path == "/api/awake":
                        return self.js(200, phone.keep_awake(bool(data.get("on"))))
                    elif path == "/api/answer":
                        return self.js(200, {"ok": phone.answer(int(data["id"]), bool(data["ok"]))})
                    else:
                        return self.js(404, {"error": "no such action"})
                    self.js(200, {"ok": True})
                except Exception as e:  # noqa: BLE001  the phone gets a short reason, the session goes on
                    with contextlib.suppress(OSError):       # it may be gone
                        self.js(400, {"error": str(e)[:200]})

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def server_bind(self):
                """The ordinary one also looks up this computer's name on the network, which nobody needs and can take seconds."""
                socketserver.TCPServer.server_bind(self)
                self.server_name, self.server_port = str(self.server_address[0]), self.server_address[1]

            def handle_error(self, request, client_address):
                """A phone that goes away in the middle of an answer is nothing to write down."""
                if not isinstance(sys.exc_info()[1], (OSError, TimeoutError)):
                    super().handle_error(request, client_address)
            allow_reuse_address = True
            address_family = socket.AF_INET6 if ":" in self.host else socket.AF_INET

        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(CERT, KEY)
        self.httpd = Server((self.host, self.port), Handler)
        self.port = self.httpd.server_address[1]          # port 0: the system chose one
        self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True, do_handshake_on_connect=False)
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="phone").start()
        return self

    def url(self) -> str:
        return f"https://{self.ip}:{self.port}/#k={self.pair['key']}"

    def close(self):
        if self._awake is not None:
            self._awake.release()
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()


MANIFEST = {"name": "OpenView", "short_name": "OpenView", "start_url": "/", "display": "standalone",
            "background_color": "#0b0b10", "theme_color": "#0b0b10",
            "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"},
                      {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
                      {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"}]}
ICONS = Path(__file__).with_name("icons")
ICON = (ICONS / "openview.svg").read_text(encoding="utf-8")
