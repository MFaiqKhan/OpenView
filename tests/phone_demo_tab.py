"""A tiny Chrome DevTools client (no packages), shared by tests/phone_demo.py and demo/phone_video.py."""
import base64
import json
import os
import socket
import struct

shots = None

class Tab:
    def __init__(self, ws_url):
        host, rest = ws_url.split("//", 1)[1].split("/", 1)
        h, p = host.split(":")
        self.s = socket.create_connection((h, int(p)), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f"GET /{rest} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                       f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(4096)
        self.rest = buf.split(b"\r\n\r\n", 1)[1]
        self.n = 0

    def _read(self, k):
        while len(self.rest) < k:
            self.rest += self.s.recv(1 << 20)
        out, self.rest = self.rest[:k], self.rest[k:]
        return out

    def _frame(self):
        b0, b1 = self._read(2)
        k = b1 & 0x7F
        if k == 126:
            k = struct.unpack(">H", self._read(2))[0]
        elif k == 127:
            k = struct.unpack(">Q", self._read(8))[0]
        return b0 & 0x0F, b0 & 0x80, self._read(k)

    def call(self, method, **params):
        self.n += 1
        data = json.dumps({"id": self.n, "method": method, "params": params}).encode()
        mask = os.urandom(4)
        head = bytes([0x81]) + (bytes([0x80 | len(data)]) if len(data) < 126 else bytes([0x80 | 126]) + struct.pack(">H", len(data))
                                 if len(data) < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", len(data)))
        self.s.sendall(head + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(data)))
        while True:
            parts = []
            while True:
                op, fin, payload = self._frame()
                parts.append(payload)
                if fin:
                    break
            m = json.loads(b"".join(parts))
            if m.get("id") == self.n:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m.get("result", {})

    def js(self, expr):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return r.get("result", {}).get("value")

    def shot(self, name):
        if shots:
            (shots / name).write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))


