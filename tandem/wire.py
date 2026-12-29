"""Lines to a model service that stay open.

A new secure connection takes two or three trips to the service and back: half a second if it stands on another continent.
Then it starts slowly, with 14 KB for the first trip and twice as much for each one after it, and one step of a task is
140 KB. So a line stays open from one step to the next, a new one is opened in the background before it is needed, and
what is the same in every request (the instructions, a quarter of it) is sent ahead while the screen still settles.
Measured with a service 280 ms away: 2.0 s for a question and a one-word answer before, 0.9 s now (bench/line_speed.py)."""
from __future__ import annotations

import contextlib
import errno
import http.client
import io
import json
import os
import select
import socket
import sys
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

IDLE = 45           # seconds after which a service may have closed a line that nobody used
AHEAD = 20          # the rest of a request comes within so many seconds of its start, or it is begun anew
FAR = 0.03          # seconds to the service and back: for a nearer one nothing has to be sent ahead
LINES = 3           # so many are kept: the step, the second opinion on it, a look at the result
LOST = 8            # seconds without a sign from the other end that it got what was sent
BREAKS = 3          # so many requests in pieces that broke off in a row: this service gets whole ones


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # the key must never follow a redirect to another address


def through_a_proxy(url: str) -> bool:
    """The user's network wants a proxy for this address: Python's own way knows how to use it."""
    p = urllib.parse.urlsplit(url)
    return p.scheme in urllib.request.getproxies() and not urllib.request.proxy_bypass(p.hostname or "")


def packed(body) -> bytes:
    """A request as it goes out: in UTF-8, as the services' own programs send it. Before, every letter outside ASCII was written \\u0436, and a
    screen in Russian took 44 KB instead of 17. Half a letter, as in a file name with broken bytes, cannot be written in UTF-8: it becomes "?"."""
    return json.dumps(body, ensure_ascii=False).encode("utf-8", "replace")


class Dropped(Exception):
    """Nobody waits for this answer any more."""


class Question:
    """One question to a service, for as long as somebody wants its answer. The thread that asks it does so inside "with". Whoever no longer
    wants the answer calls drop(), from another thread: the line is cut, so that the service can stop as well, and the thread that asked
    does not wait, try again or go anywhere else, but ends with Dropped."""
    _asked = threading.local()

    def __init__(self):
        self.gone, self._lock, self._sock = threading.Event(), threading.Lock(), None

    def __enter__(self):
        self._asked.now = self
        return self

    def __exit__(self, *a):
        self._asked.now = None

    def drop(self):
        with self._lock:
            self.gone.set()
            if self._sock is not None:
                with contextlib.suppress(OSError):
                    socket.socket.shutdown(self._sock, socket.SHUT_RDWR)      # cut, not closed: the other thread still reads from it

    @classmethod
    def here(cls):
        """The question that this thread asks; None for one that nobody can drop."""
        return getattr(cls._asked, "now", None)

    @classmethod
    def on(cls, sock):
        """This line belongs to the question of this thread now. None: to nobody, so it must not be cut any more."""
        if (q := cls.here()) is not None:
            with q._lock:
                q._sock = sock
            still_wanted()


def still_wanted():
    """Raises Dropped if nobody waits for the question of this thread any more."""
    if (q := Question.here()) is not None and q.gone.is_set():
        raise Dropped


def pause(seconds: float):
    """Wait before the next try; a question that is dropped meanwhile ends here."""
    if (q := Question.here()) is None:
        time.sleep(seconds)
    elif q.gone.wait(seconds):
        raise Dropped


class _Line:
    """One connection, for one request at a time."""

    def __init__(self, p, timeout: float, context):
        port = p.port or (443 if p.scheme == "https" else 80)
        self.c = http.client.HTTPSConnection(p.hostname, port, timeout=timeout, context=context) if p.scheme == "https" else \
            http.client.HTTPConnection(p.hostname, port, timeout=timeout)
        t0, self._context = time.monotonic(), context
        self.c.connect()
        self.took, self.used, self.fresh = time.monotonic() - t0, time.monotonic(), True
        with contextlib.suppress(OSError):
            # the network may change under an open line (another Wi-Fi, a VPN, the computer slept): what nobody confirms for 8 s is lost
            self.c.sock.setsockopt(socket.IPPROTO_TCP, *((5, LOST) if os.name == "nt" else (0x80, LOST) if sys.platform == "darwin" else (socket.TCP_USER_TIMEOUT, LOST * 1000)))

    def open(self) -> bool:
        """Can it still be used? A line on which something comes without a question was closed at the other end."""
        s = self.c.sock
        if s is None or time.monotonic() - self.used > IDLE:
            return False
        try:
            if not select.select([s], [], [], 0)[0] and not (isinstance(s, ssl.SSLSocket) and s.pending()):
                return True
            s.setblocking(False)
            s.recv(1)                    # "goodbye", or an answer to nothing
        except (BlockingIOError, ssl.SSLWantReadError):
            return True                  # only a ticket for a later connection, which TLS sends right after the greeting
        except (OSError, ValueError):
            pass
        return False

    def close(self):
        with contextlib.suppress(Exception):
            self.c.close()
        if self._context is not None:
            # A TLS line that broke leaves its error in a list of OpenSSL's for this thread, and Python (3.14.7) does not always empty it. Then the next line that is read
            # here, a healthy one, seems broken as well, and its question was sent twice. A handshake empties the list when it begins; this one goes nowhere (0.25 ms).
            with contextlib.suppress(ssl.SSLError):
                self._context.wrap_bio(ssl.MemoryBIO(), ssl.MemoryBIO(), server_hostname="localhost").do_handshake()


class Wire:
    """All lines to one address. Several threads may ask at the same time; each gets a line of its own."""

    def __init__(self, url: str, headers: dict):
        self.url, self.headers, p = url, headers, urllib.parse.urlsplit(url)
        self._p, self._path = p, (p.path or "/") + ("?" + p.query if p.query else "")
        self._context = ssl.create_default_context() if p.scheme == "https" else None
        self._idle: list[_Line] = []
        self._begun: tuple | None = None         # (line, what was sent of it, when)
        self._lock, self._opening = threading.Lock(), None      # the thread that is just opening a line
        self.trip = 0.0                           # seconds to open a line
        self.pieces = True                        # does the service take a request that comes in pieces?
        self.counts = {"new": 0, "kept": 0, "ahead": 0, "again": 0}

    # ---------- getting ready ----------
    def ready(self):
        """A question comes soon: have an open line for it. In the background; nobody waits for it."""
        if through_a_proxy(self.url):
            return
        with self._lock:
            keep = [x for x in self._idle if x.open()]
            gone, self._idle = [x for x in self._idle if x not in keep], keep
            if keep or self._opening or self._begun:
                return

            def work():
                with contextlib.suppress(Exception):      # no network: the question itself will say so
                    self._back(self._new(20))
                with self._lock:
                    if self._opening is threading.current_thread():
                        self._opening = None
            self._opening = threading.Thread(target=work, daemon=True, name="openview-line")
            self._opening.start()
        for x in gone:
            x.close()

    def ahead(self, start: bytes):
        """The beginning of the next request, sent now. In the background, too. send() uses it if the request does begin like that."""
        def work():
            line = None
            with contextlib.suppress(Exception):
                line = self._take(20)
                if self.trip < FAR or not self.pieces:
                    self._back(line)
                    return
                self._start(line, 20)
                line.c.send(b"%x\r\n%s\r\n" % (len(start), start))
                with self._lock:
                    if self._begun is None:
                        self._begun, line = (line, start, time.monotonic()), None
            if line is not None:
                line.close()
        if through_a_proxy(self.url):
            return
        with self._lock:
            b = self._begun
            if b is not None:
                if b[1] == start and time.monotonic() - b[2] < AHEAD / 2:
                    return
                self._begun = None
        if b is not None:
            b[0].close()
        if self.pieces:
            t = self._sending = threading.Thread(target=work, daemon=True, name="openview-ahead")
            t.start()

    _sending, _broke = None, 0

    def rest(self):
        """No question comes now after all: do not leave the service waiting for the end of one."""
        with self._lock:
            b, self._begun = self._begun, None
        if b is not None:
            b[0].close()

    def close(self):
        with self._lock:
            old, self._idle, begun, self._begun = self._idle, [], self._begun, None
        for x in old + ([begun[0]] if begun else []):
            x.close()

    # ---------- one request ----------
    def send(self, data: bytes, timeout: float) -> bytes:
        """The answer. Raises urllib's HTTPError and URLError, as urlopen does, and Dropped if nobody wants it any more."""
        if through_a_proxy(self.url):
            still_wanted()
            got = self._by_proxy(data, timeout)
            still_wanted()
            return self._said(got)
        if (t := self._sending) is not None and t.is_alive():      # it is just being sent ahead
            t.join(2)
        still_wanted()                               # before it takes what was sent ahead: that is for the next question then
        with self._lock:
            begun, self._begun = self._begun, None
        if begun is not None:
            line, start, when = begun
            if data.startswith(start) and time.monotonic() - when < AHEAD:
                rest, got = data[len(start):], None
                try:
                    self._wait(line, timeout)
                    with contextlib.suppress(BrokenPipeError, ConnectionResetError):      # it may have said no before the end
                        line.c.send(b"%x\r\n%s\r\n0\r\n\r\n" % (len(rest), rest))
                    got = self._answer(line)
                except (OSError, http.client.HTTPException, Dropped) as e:
                    line.close()
                    still_wanted()                   # cut on this side: nothing is wrong with the service
                    if isinstance(e, TimeoutError) and e.errno != errno.ETIMEDOUT:
                        raise urllib.error.URLError(e) from None
                if got is not None and got[0] not in (400, 408, 411, 413, 501):
                    self.counts["ahead"] += 1
                    self._broke = 0
                    return self._said(got)
                self.counts["again"] += 1            # it broke off, or the service does not like requests in pieces: once more, as a whole
                self._broke += 1
                out = self._whole(data, timeout)
                if got is not None and got[0] != 408 or self._broke >= BREAKS:
                    self.pieces = False              # the same words as a whole were fine
                return out
            line.close()
        return self._whole(data, timeout)

    def _by_proxy(self, data: bytes, timeout: float) -> tuple:
        """Python's own way, for a network with a proxy. What breaks off half-way looks the same as on a line of our own."""
        try:
            try:
                r = urllib.request.build_opener(NoRedirect).open(urllib.request.Request(self.url, data, self.headers), timeout=timeout)
            except urllib.error.HTTPError as e:
                r = e                                # a "no" has a text, too
            with r:
                return r.status, r.reason, r.headers, r.read()
        except urllib.error.URLError:
            raise
        except (OSError, http.client.HTTPException) as e:
            raise urllib.error.URLError(e) from None

    def _whole(self, data: bytes, timeout: float) -> bytes:
        while True:
            try:
                line = self._take(timeout)
            except (OSError, http.client.HTTPException) as e:
                raise urllib.error.URLError(e) from None
            try:
                still_wanted()
            except Dropped:
                self._back(line)                     # opened, or fetched, but not used: as good as before
                raise
            kept = not line.fresh
            try:
                self._wait(line, timeout)
                try:
                    line.c.request("POST", self._path, data, self.headers)
                except (BrokenPipeError, ConnectionResetError):
                    if kept:
                        raise
                got = self._answer(line)             # a service that says no (too much, wrong key) may do so before it has read everything
            except (OSError, http.client.HTTPException, Dropped) as e:
                line.close()
                still_wanted()
                if kept and (not isinstance(e, TimeoutError) or e.errno == errno.ETIMEDOUT):
                    self.counts["again"] += 1        # the service closed it at the same moment, or the network is another one now: a new line, at once
                    continue
                raise urllib.error.URLError(e) from None
            self.counts["kept" if kept else "new"] += 1
            return self._said(got)

    def _start(self, line: _Line, timeout: float):
        self._wait(line, timeout)
        line.c.putrequest("POST", self._path)
        for k, v in self.headers.items():
            line.c.putheader(k, v)
        line.c.putheader("Transfer-Encoding", "chunked")
        line.c.endheaders()

    def _wait(self, line: _Line, timeout: float):
        line.c.timeout = timeout
        if line.c.sock is not None:
            line.c.sock.settimeout(timeout)
        Question.on(line.c.sock)
        if Question.here() is not None and self.trip >= FAR:
            self.ready()                     # this line is lost if the question is dropped: have another one for the question after it

    def _answer(self, line: _Line) -> tuple:
        r = line.c.getresponse()
        body = r.read()
        Question.on(None)
        got = r.status, r.reason, r.headers, body
        if r.will_close:
            line.close()
        else:
            self._back(line)
        return got

    def _said(self, got: tuple) -> bytes:
        status, reason, headers, body = got
        if not 200 <= status < 300:
            raise urllib.error.HTTPError(self.url, status, reason, headers, io.BytesIO(body))
        return body

    # ---------- the lines ----------
    def _new(self, timeout: float) -> _Line:
        line = _Line(self._p, timeout, self._context)
        self.trip = line.took if not self.trip else min(self.trip, line.took)
        return line

    def _take(self, timeout: float) -> _Line:
        """An open line, the one that was used last first; else the one that is just being opened; else a new one."""
        while True:
            with self._lock:
                line, coming = self._idle.pop() if self._idle else None, self._opening
                if line is None:
                    self._opening = None         # whoever comes next gets another one
            if line is None and coming is None:
                return self._new(timeout)
            if line is None:
                coming.join(2)
            elif line.open():
                line.fresh = False
                return line
            else:
                line.close()

    def _back(self, line: _Line):
        line.used = time.monotonic()
        with self._lock:
            self._idle.append(line)
            old = self._idle.pop(0) if len(self._idle) > LINES else None
        if old is not None:
            old.close()
