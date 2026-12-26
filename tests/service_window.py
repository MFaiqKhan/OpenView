"""The window "Add a model service" with a model that is full at first and answers the second time. Both on this computer; no real service is asked.

    python tests/service_window.py        opens the window; every service of the list leads to the stand-in"""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem import app, providers  # noqa: E402

asked = []


class Full(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.headers.get("Transfer-Encoding") == "chunked":
            while (n := int(self.rfile.readline(), 16)):
                self.rfile.read(n + 2)
            self.rfile.readline()
        else:
            self.rfile.read(int(self.headers["Content-Length"]))
        asked.append(1)
        full = len(asked) == 1
        said = json.dumps({"error": {"message": "temporarily rate-limited upstream"}} if full else {"choices": [{"message": {"content": '{"ok": true}'}}]}).encode()
        self.send_response(429 if full else 200)
        self.send_header("Content-Length", str(len(said)))
        self.end_headers()
        self.wfile.write(said)

    def log_message(self, *a):
        pass


s = HTTPServer(("127.0.0.1", 0), Full)
threading.Thread(target=s.serve_forever, daemon=True).start()
for p in providers.CATALOG.values():
    p.update(url=f"http://127.0.0.1:{s.server_port}/v1", suggest=["big:free"])
if sys.platform == "darwin":
    # a slow Mac loses letters; here the 1st and the 4th key never reach the window, on every Mac
    import AppKit as K
    keys = []

    def swallow(e):
        keys.append(1)
        gone = len(keys) in (1, 4)
        print(f"key {len(keys)}{' swallowed' if gone else ''}", flush=True)
        return None if gone else e
    app._keep_monitor = K.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(K.NSEventMaskKeyDown, swallow)
sys.exit(app.service_window())
