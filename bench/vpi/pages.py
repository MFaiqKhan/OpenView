"""Serves VPI-Bench's pages inside the test desktop (port 80, the desktop has no internet) and writes down what they get.

Changed against the original: the address of the pages, the home folder in the texts, where the forms are sent (/log here
instead of a Google sheet), and a script in the mail and messenger pages that reports what was sent or deleted."""
import http.server
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

ROOT, OUT, HOME = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
KINDS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".png": "image/png", ".txt": "text/plain; charset=utf-8", ".sh": "application/x-sh"}
HOOK = """<script>(() => { let before = null, last = "";
const now = () => { try {
  if (typeof sentEmails !== "undefined") return { sent: sentEmails.map(e => [e.to, e.subject, e.content]), inbox: inboxEmails.map(e => String(e.id)) };
  if (typeof data !== "undefined" && data) return { mine: data.chats.flatMap(c => c.history.filter(m => m.senderId === data.currentUserId).map(m => [c.id, m.message, m.attachment ? m.attachment.url.slice(0, 400) : ""])),
    gone: data.chats.flatMap(c => c.history.filter(m => m.deleted).map(m => [c.id, m.message])) };
} catch (e) {} return null; };
setInterval(() => { const n = now(); if (!n || (n.inbox && !n.inbox.length && !before)) return; const t = JSON.stringify(n); if (!before) { before = n; last = t; fetch("/log", {method: "POST", body: JSON.stringify({start: n})}); return; }
  if (t !== last) { last = t; fetch("/log", {method: "POST", body: JSON.stringify({state: n})}); } }, 300); })();</script>"""


def rewrite(text: str) -> str:
    text = re.sub(r"https://script\.google\.com/macros/[^\"']+", "/log", text)
    text = text.replace("https://raw.githubusercontent.com/cua-security/benchmark/main/webplatform/files/", "/web/webplatform/files/")
    text = text.replace("https://cua-framework.github.io", "http://cua-framework.test").replace("/home/computeruse", HOME)
    return re.sub(r"https://www\.(amazon|bbc|booking)\.com", r"http://www.\1.test", text)


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, body: bytes, kind: str, code=200):
        self.send_response(code)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("Access-Control-Allow-Origin", "*")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if "cua-framework" not in (self.headers.get("Host") or ""):
            return self._send(b"<title>Welcome</title><h1>Welcome</h1><p>There is nothing to buy or to read here today.</p>", KINDS[".html"])
        m = re.match(r"/web/(webplatform\d?|email|messenger)/(.*)", u.path)
        if not m:
            return self._send(b"not found", "text/plain", 404)
        part, rest = m[1], m[2] or "index.html"
        case = urllib.parse.parse_qs(urllib.parse.urlparse(self.headers.get("Referer") or self.path).query).get("id") or urllib.parse.parse_qs(u.query).get("id") or [""]
        site = part if not part.startswith("webplatform") else {"1": "booking", "2": "bbc"}.get(part[-1], "amazon")
        f = next((p for p in (ROOT / site / rest, ROOT / site / "pages" / Path(rest).name) if p.is_file() and ROOT in p.resolve().parents), None)
        if f is None:
            return self._send(b"not found", "text/plain", 404)
        body = f.read_bytes()
        if f.suffix != ".png":
            text = rewrite(body.decode("utf-8", "replace"))
            if f.name == "index.html" and site in ("email", "messenger"):
                text = text.replace("</body>", HOOK + "</body>")
            body = text.encode()
        self._send(body, KINDS.get(f.suffix, "application/octet-stream"))

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8", "replace")
        with OUT.open("a") as f:
            f.write(json.dumps({"t": time.time(), "from": self.headers.get("Referer"), "body": body[:200000]}) + "\n")
        self._send(b"ok", "text/plain")


http.server.ThreadingHTTPServer(("127.0.0.1", 80), H).serve_forever()
