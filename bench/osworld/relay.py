"""The only way out of the test desktop: model calls, through one socket file.

The desktop container has no internet. The API key stays here, and only these requests pass:
  /v1/chat/completions  the cloud model set up with `tandem key` (always the model named at the start)
  /api/chat, /api/tags  the model server on this computer
  /ocr                  the text reader, which the container has no library for"""
from __future__ import annotations

import http.server
import json
import os
import socketserver
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np

from tandem import cloud, ocr

OLLAMA = os.environ.get("TANDEM_OLLAMA", "http://127.0.0.1:11436")


class Relay:
    def __init__(self, socket: Path, log: Path):
        self.socket, self.log, self.lock, self.reader = socket, log, threading.Lock(), None
        service = cloud.service()
        self.url = (service["url"] + "/chat/completions") if service else cloud.URL
        self.model = os.environ.get("TANDEM_API_MODEL") or service.get("model") or "deepseek-flash"
        self.key = cloud.read_key()
        pick = os.environ.get("TANDEM_SERVICE", "").strip().lower()
        if pick:       # a benchmark stays on one service: no switching in the middle of a measurement
            e = next((e for e in cloud.extra_services() if e["name"] == pick), None)
            if e is None and pick != cloud.main_name():
                raise SystemExit(f"no saved service named {pick}")
            if e:
                self.url, self.key = e["url"] + "/chat/completions", e["key_file"].read_text().strip()
                self.model = os.environ.get("TANDEM_API_MODEL") or e["model"]

        self.helper = None      # a second model at the hard moments (tandem/helper.py)
        which = os.environ.get("TANDEM_HELPER", "").strip()
        if which and which != "think":
            name, _, model = which.partition(":")
            e = next(e for e in cloud.extra_services() if e["name"] == name)
            self.helper = e["url"] + "/chat/completions", e["key_file"].read_text().strip(), model or e["model"]

    def note(self, **kw):
        with open(self.log, "a") as f:
            f.write(json.dumps({"t": round(time.time(), 2), **kw}) + "\n")

    def cloud(self, body: bytes, helper: bool = False) -> tuple[int, bytes]:
        url, key, model = self.helper if helper else (self.url, self.key, self.model)
        d = json.loads(body)
        d["model"] = model
        if os.environ.get("TANDEM_THINK") == "always" and not helper and not any(k in d for k in ("thinking", "reasoning_effort", "chat_template_kwargs", "reasoning")):
            d["reasoning_effort"] = "max"          # PREREG-10: a test of thinking has to think; the service's own default is short
        req = urllib.request.Request(url, json.dumps(d).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + (key or ""),
                                                                        "User-Agent": "api-client/1.0"})
        t = time.time()
        try:
            with urllib.request.urlopen(req, timeout=390 if d.get("reasoning_effort") == "max" else 170) as r:
                said = r.read()
                self.note(cloud=round(time.time() - t, 2), **{"helper": True} if helper else {})
                return 200, said
        except urllib.error.HTTPError as e:
            said = e.read(2000)
            self.note(cloud=round(time.time() - t, 2), **{"helper": True} if helper else {}, error=e.code, said=said[:200].decode("utf-8", "replace"))
            return e.code, said
        except (OSError, ValueError) as e:
            self.note(cloud=round(time.time() - t, 2), error=repr(e))
            return 502, b"{}"

    def ocr(self, body: bytes) -> bytes:
        h, w = np.frombuffer(body[:8], "<u4")
        img = np.frombuffer(body[8:], np.uint8).reshape(int(h), int(w), 3)
        with self.lock:
            if self.reader is None:
                self.reader = ocr.Ocr(4)
            return json.dumps([(t, [int(v) for v in b], float(s)) for t, b, s in self.reader(img)]).encode()

    def serve(self):
        relay = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def address_string(self):
                return "desktop"

            def _send(self, code, body):
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except BrokenPipeError:     # Tandem gave up waiting and asked again
                    relay.note(late=True)

            def do_GET(self):
                if self.path != "/api/tags":
                    return self._send(403, b"{}")
                try:
                    with urllib.request.urlopen(OLLAMA + self.path, timeout=3) as r:
                        self._send(200, r.read())
                except OSError:
                    self._send(502, b"{}")

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path == "/v1/chat/completions":
                    return self._send(*relay.cloud(body))
                if self.path == "/helper/v1/chat/completions" and relay.helper:
                    return self._send(*relay.cloud(body, True))
                if self.path == "/ocr":
                    return self._send(200, relay.ocr(body))
                if self.path != "/api/chat":
                    return self._send(403, b"{}")
                try:
                    with urllib.request.urlopen(urllib.request.Request(OLLAMA + self.path, body, {"Content-Type": "application/json"}), timeout=170) as r:
                        self._send(200, r.read())
                except urllib.error.HTTPError as e:
                    self._send(e.code, e.read(2000))
                except OSError:
                    self._send(502, b"{}")

        class S(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
            daemon_threads = True
        self.socket.unlink(missing_ok=True)
        srv = S(str(self.socket), H)
        os.chmod(self.socket, 0o600)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv
