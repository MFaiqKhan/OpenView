"""tandem/wire.py against a stand-in service on this computer: lines that stay open, requests that are begun ahead, and everything
that may go wrong with both. No real service is asked."""
import contextlib
import http.server
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tandem import wire  # noqa: E402

through_a_proxy = wire.through_a_proxy          # the real one: the tests below look away from this computer's own proxy


class Service:
    """Speaks HTTP/1.1 and keeps its lines open, like the real ones. `on` answers a request: (status, dict), with a dict of headers behind it
    if it likes, or None to break it off."""

    def __init__(self, on=None, tls=None):
        me = self
        self.on, self.lines, self.asked, self.pieces, self.open_now = on or (lambda n, body: (200, {"n": n})), 0, [], 0, []
        self.slam = False            # close the line right after an answer, without saying so in the answer
        self.heads, self.here = [], threading.local()

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self):
                super().setup()
                me.lines += 1
                me.open_now.append(self.connection)

            def do_POST(self):
                if self.headers.get("Transfer-Encoding") == "chunked":
                    me.pieces += 1
                    refuse = getattr(me, "refuse_pieces", 0)
                    if refuse == -1:
                        self.close_connection = True
                        return
                    if refuse:
                        self.close_connection = True
                        self.say(refuse, {"error": "no pieces"})
                        self.connection.settimeout(0.3)          # as nginx does: read on for a moment, so that the answer arrives
                        with contextlib.suppress(OSError):
                            while self.connection.recv(4096):
                                pass
                        return
                    body = b""
                    while (size := self.rfile.readline()) and (n := int(size, 16)):
                        body += self.rfile.read(n)
                        self.rfile.readline()
                    if not size:                     # the line ended in the middle of the request: nothing was asked
                        self.close_connection = True
                        return
                    self.rfile.readline()
                else:
                    body = self.rfile.read(int(self.headers["Content-Length"]))
                me.asked.append(body)
                me.heads.append({k.lower(): v for k, v in self.headers.items()})
                me.here.line = self.connection
                got = me.on(len(me.asked), body)
                if got is None:
                    self.close_connection = True
                    return
                self.say(*got)
                if me.slam:
                    self.close_connection = True

            def say(self, code, d, headers=None):
                b = json.dumps(d).encode()
                self.send_response(code)
                for k, v in {"Content-Type": "application/json", "Content-Length": len(b), **(headers or {})}.items():
                    self.send_header(k, str(v))
                if code == 302:
                    self.send_header("Location", "http://127.0.0.1:9/elsewhere")
                self.end_headers()
                self.wfile.write(b)

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.srv.handle_error = lambda *a: None
        if tls:
            self.srv.socket = tls.wrap_socket(self.srv.socket, server_side=True)
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.url = f"http{'s' if tls else ''}://127.0.0.1:{self.srv.server_address[1]}/v1/chat"

    def hang_up(self):
        """The service closes every line it has open, as it does with idle ones."""
        for c in self.open_now:
            with contextlib.suppress(OSError):
                c.shutdown(socket.SHUT_RDWR)
        self.open_now.clear()
        time.sleep(0.05)

    def cut(self, seconds=3.0) -> bool:
        """For `on`: does the other side cut the line on which it is just asking?"""
        self.here.line.settimeout(seconds)
        try:
            return self.here.line.recv(1) == b""
        except TimeoutError:
            return False
        except OSError:
            return True

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


def soon(true, seconds=3.0):
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        time.sleep(0.01)
    return true()


class WireTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(wire, "FAR", -1).start()          # this service is near, but it stands for a far one
        mock.patch.object(wire, "through_a_proxy", lambda url: False).start()
        self.made = []

    def service(self, on=None, tls=None):
        s = Service(on, tls)
        self.addCleanup(s.stop)
        return s

    def wire(self, s, **headers):
        w = wire.Wire(s.url, {"Content-Type": "application/json", "Authorization": "Bearer k"} | headers)
        self.addCleanup(w.close)
        return w

    def ask(self, w, body=b'{"a": 1}', timeout=5):
        return json.loads(w.send(body, timeout))

    def test_one_line_serves_many_requests(self):
        s = self.service()
        w = self.wire(s)
        self.assertEqual([self.ask(w)["n"] for _ in range(5)], [1, 2, 3, 4, 5])
        self.assertEqual(s.lines, 1)
        self.assertEqual((w.counts["new"], w.counts["kept"]), (1, 4))

    def test_a_line_the_service_closed_is_noticed_before_it_is_used(self):
        s = self.service()
        w = self.wire(s)
        self.ask(w)
        s.hang_up()
        self.assertEqual(self.ask(w)["n"], 2)
        self.assertEqual((s.lines, w.counts["again"]), (2, 0))

    def test_a_line_that_closes_at_the_same_moment_is_replaced_at_once(self):
        s = self.service()
        w = self.wire(s)
        self.ask(w)
        s.hang_up()
        with mock.patch.object(wire._Line, "open", lambda self: True):      # it looked fine a moment ago
            self.assertEqual(self.ask(w)["n"], 2)
        self.assertEqual((s.lines, w.counts["again"]), (2, 1))

    def test_a_new_line_that_breaks_is_an_error(self):
        s = self.service(on=lambda n, body: None)
        w = self.wire(s)
        with self.assertRaises(urllib.error.URLError):
            self.ask(w)
        self.assertEqual(len(s.asked), 1)               # asked once: no endless trying

    def test_an_old_line_is_not_trusted(self):
        s = self.service()
        w = self.wire(s)
        self.ask(w)
        with mock.patch.object(wire, "IDLE", -1):
            self.ask(w)
        self.assertEqual(s.lines, 2)

    def test_the_beginning_goes_ahead_and_the_rest_follows(self):
        s = self.service()
        w = self.wire(s)
        self.ask(w)
        w.ahead(b'{"model": "m", "messages": [1, ')
        self.assertTrue(soon(lambda: w._begun))
        self.assertEqual(len(s.asked), 1)                # nothing is asked yet
        w.send(b'{"model": "m", "messages": [1, 2]}', 5)
        self.assertEqual(s.asked[-1], b'{"model": "m", "messages": [1, 2]}')
        self.assertEqual((s.lines, s.pieces, w.counts["ahead"]), (1, 1, 1))
        self.assertEqual(self.ask(w)["n"], 3)            # and the line is still good
        self.assertEqual(s.lines, 1)

    def test_a_question_that_begins_differently_gets_its_own_line(self):
        s = self.service()
        w = self.wire(s)
        w.ahead(b'{"model": "m", "messages": [1, ')
        self.assertTrue(soon(lambda: w._begun))
        w.send(b'{"model": "other"}', 5)
        self.assertEqual(s.asked, [b'{"model": "other"}'])
        self.assertIsNone(w._begun)

    def test_the_same_beginning_is_not_sent_twice(self):
        s = self.service()
        w = self.wire(s)
        for _ in range(4):
            w.ahead(b'{"a": ')
            self.assertTrue(soon(lambda: w._begun))
        self.ask(w, b'{"a": 1}')                         # now the service has seen all lines that were opened before
        self.assertEqual((s.lines, s.pieces), (1, 1))

    def test_the_question_waits_for_a_beginning_that_is_just_being_sent(self):
        s = self.service()
        w = self.wire(s)
        real = w._new

        def slow(timeout):
            time.sleep(0.3)
            return real(timeout)
        w._new = slow
        w.ahead(b'{"a": ')
        w.send(b'{"a": 1}', 5)
        self.assertEqual((s.lines, w.counts["ahead"]), (1, 1))

    def test_a_service_that_wants_no_pieces_gets_whole_requests_from_then_on(self):
        for code in (400, 411, 501):
            with self.subTest(code=code):
                s = self.service()
                s.refuse_pieces = code
                w = self.wire(s)
                w.ahead(b'{"a": ')
                self.assertTrue(soon(lambda: w._begun))
                self.assertEqual(json.loads(w.send(b'{"a": 1}', 5))["n"], 1)
                self.assertFalse(w.pieces)
                w.ahead(b'{"a": ')
                time.sleep(0.05)
                self.assertIsNone(w._begun)
                self.assertEqual(json.loads(w.send(b'{"a": 1}', 5))["n"], 2)

    def test_requests_in_pieces_that_break_off_again_and_again_are_given_up(self):
        s = self.service()
        s.refuse_pieces = -1                              # no answer at all: the line just ends
        w = self.wire(s)
        for i in range(wire.BREAKS + 1):
            w.ahead(b'{"a": ')
            soon(lambda: w._begun, 0.3)
            self.assertEqual(json.loads(w.send(b'{"a": 1}', 5))["n"], i + 1)
        self.assertEqual((s.pieces, w.pieces), (wire.BREAKS, False))

    def test_a_wrong_question_is_not_blamed_on_the_pieces(self):
        s = self.service(on=lambda n, body: (400, {"error": "no such model"}))
        w = self.wire(s)
        w.ahead(b'{"a": ')
        self.assertTrue(soon(lambda: w._begun))
        with self.assertRaises(urllib.error.HTTPError) as e:
            w.send(b'{"a": 1}', 5)
        self.assertEqual(e.exception.code, 400)
        self.assertIn("no such model", e.exception.read().decode())
        self.assertTrue(w.pieces)

    def test_errors_look_like_urllibs(self):
        s = self.service(on=lambda n, body: (429, {"error": "busy"}))
        w = self.wire(s)
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.ask(w)
        self.assertEqual((e.exception.code, e.exception.headers.get("retry-after")), (429, None))
        self.assertIn(b"busy", e.exception.read())
        self.assertEqual(s.lines, 1)
        with self.assertRaises(urllib.error.HTTPError):
            self.ask(w)
        self.assertEqual(s.lines, 1)                      # a "no" does not cost the line

    def test_the_key_does_not_follow_a_redirect(self):
        s = self.service(on=lambda n, body: (302, {}))
        w = self.wire(s)
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.ask(w)
        self.assertEqual(e.exception.code, 302)

    def test_no_service_there(self):
        w = wire.Wire("http://127.0.0.1:9/v1", {})
        w.ready()
        w.ahead(b"{")
        with self.assertRaises(urllib.error.URLError):
            self.ask(w)

    def test_a_service_that_does_not_answer_in_time(self):
        s = self.service(on=lambda n, body: time.sleep(1.5) or (200, {}))
        w = self.wire(s)
        t = time.monotonic()
        with self.assertRaises(urllib.error.URLError):
            self.ask(w, timeout=0.3)
        self.assertLess(time.monotonic() - t, 1.2)
        self.assertEqual(len(s.asked), 1)

    def test_a_line_opened_early_is_used(self):
        s = self.service()
        w = self.wire(s)
        w.ready()
        self.assertTrue(soon(lambda: w._idle))
        w.ready()                                         # one is enough
        time.sleep(0.05)
        self.ask(w)
        self.assertEqual((s.lines, w.counts["kept"]), (1, 1))

    def test_several_at_the_same_time(self):
        s = self.service(on=lambda n, body: time.sleep(0.1) or (200, json.loads(body)))
        w, got = self.wire(s), {}

        def one(i):
            got[i] = self.ask(w, json.dumps({"i": i}).encode())["i"]
        for _ in range(2):
            ts = [threading.Thread(target=one, args=(i,)) for i in range(5)]
            [t.start() for t in ts]
            [t.join(5) for t in ts]
        self.assertEqual(got, {i: i for i in range(5)})   # nobody gets the answer of somebody else
        self.assertLessEqual(len(w._idle), wire.LINES)

    def test_a_beginning_nobody_needs_is_taken_back(self):
        s = self.service()
        w = self.wire(s)
        w.ahead(b'{"a": ')
        self.assertTrue(soon(lambda: w._begun))
        w.rest()
        self.assertIsNone(w._begun)
        self.assertEqual(self.ask(w)["n"], 1)

    def test_a_beginning_that_is_too_old_is_not_used(self):
        s = self.service()
        w = self.wire(s)
        w.ahead(b'{"a": ')
        self.assertTrue(soon(lambda: w._begun))
        with mock.patch.object(wire, "AHEAD", -1):
            self.assertEqual(json.loads(w.send(b'{"a": 1}', 5))["n"], 1)
        self.assertEqual((s.lines, w.counts["ahead"]), (2, 0))

    def test_a_network_with_a_proxy_keeps_pythons_own_way(self):
        s = self.service()
        w = self.wire(s)
        with mock.patch.object(wire, "through_a_proxy", lambda url: True), \
                mock.patch.dict("os.environ", {"no_proxy": "*"}):
            w.ready()
            w.ahead(b'{"a": ')
            self.ask(w)
            self.assertEqual((w._idle, w._begun, w.counts["new"]), ([], None, 0))

    def secure(self):
        """A service behind TLS, and a wire that trusts it."""
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        key, cert = d.name + "/k.pem", d.name + "/c.pem"
        try:
            subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "2",
                            "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", key, "-out", cert],
                           check=True, capture_output=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            self.skipTest("no openssl here")
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        c.load_cert_chain(cert, key)
        s = self.service(tls=c)
        w = self.wire(s)
        w._context = ssl.create_default_context(cafile=cert)
        return s, w

    def test_a_secure_line_opened_early_survives_the_tickets(self):
        """With TLS 1.3 a service sends two tickets right after the greeting: something to read on a line nobody asked anything on."""
        s, w = self.secure()
        w.ready()
        self.assertTrue(soon(lambda: w._idle))
        time.sleep(0.1)
        self.assertTrue(w._idle[0].open())
        self.assertEqual([self.ask(w)["n"] for _ in range(2)], [1, 2])
        self.assertEqual((s.lines, w.counts["kept"]), (1, 2))
        s.hang_up()
        self.assertFalse(w._idle[0].open())
        self.assertEqual(self.ask(w)["n"], 3)

    def test_a_line_that_is_just_being_opened_is_waited_for(self):
        """The task opens it when it begins. With a far service the first question came before it was there, and opened another one from the start."""
        s = self.service()
        w = self.wire(s)
        real = w._new

        def slow(timeout):
            time.sleep(0.2)
            return real(timeout)
        w._new = slow
        w.ready()
        self.assertEqual(self.ask(w)["n"], 1)
        self.assertEqual((s.lines, w.counts["kept"]), (1, 1))

    # ---------- a question that nobody waits for any more ----------
    def dropped(self, w, s) -> list:
        """Ask, and drop the question once the service has all of it. Did the service see that the line was cut?"""
        q, saw, answer = wire.Question(), [], s.on

        def on(n, body):
            q.drop()
            saw.append(s.cut())
        s.on = on
        t = time.monotonic()
        with q, self.assertRaises(wire.Dropped):
            w.send(b'{"a": 1}', 5)
        self.assertLess(time.monotonic() - t, 1)
        self.assertTrue(soon(lambda: saw))
        s.on = answer
        return saw

    def test_a_dropped_question_is_cut_off_and_the_next_one_is_fine(self):
        for secure in (False, True):
            with self.subTest(secure=secure):
                s, w = self.secure() if secure else (self.service(), None)
                w = w or self.wire(s)
                self.ask(w)
                self.assertEqual(self.dropped(w, s), [True])
                self.assertEqual(self.ask(w)["n"], 3)
                self.assertEqual(w.counts["again"], 0)

    def test_the_question_after_a_dropped_one_is_asked_once(self):
        """29 December 2026: Python leaves the error of a TLS line that was cut lying around for its thread, and the next line that is read there, a healthy one, seems
        broken as soon as it has to wait for its answer: the question was sent a second time. Seen on lines that have been used before."""
        s, w = self.secure()
        both = threading.Barrier(2)
        s.on = lambda n, body: (both.wait(5), (200, {"n": n}))[1]
        two = [threading.Thread(target=self.ask, args=(w,)) for _ in range(2)]
        for t in two:
            t.start()
        for t in two:
            t.join()
        s.on = lambda n, body: (time.sleep(0.1), (200, {"n": n}))[1]
        self.assertEqual(self.dropped(w, s), [True])
        self.assertEqual(self.ask(w)["n"], 4)
        self.assertEqual((len(s.asked), s.lines, w.counts["again"]), (4, 2, 0))

    def test_dropped_questions_are_not_blamed_on_requests_in_pieces(self):
        s = self.service()
        w = self.wire(s)
        for _ in range(wire.BREAKS + 1):
            w.ahead(b'{"a": ')
            self.assertTrue(soon(lambda: w._begun))
            self.assertEqual(self.dropped(w, s), [True])
        self.assertTrue(w.pieces)
        w.ahead(b'{"a": ')
        self.assertTrue(soon(lambda: w._begun))
        self.ask(w, b'{"a": 1}')
        self.assertEqual((w.counts["ahead"], w.counts["again"]), (1, 0))

    def test_a_question_dropped_before_it_goes_out_leaves_all_as_it_was(self):
        s = self.service()
        w = self.wire(s)
        self.ask(w)
        q = wire.Question()
        q.drop()
        for begun in (False, True):
            if begun:
                w.ahead(b'{"a": ')
                self.assertTrue(soon(lambda: w._begun))
            with q, self.assertRaises(wire.Dropped):
                w.send(b'{"a": 1}', 5)
        self.assertEqual(self.ask(w, b'{"a": 1}')["n"], 2)
        self.assertEqual((s.lines, w.counts["ahead"]), (1, 1))        # what was sent ahead was for the next question then

    def test_a_question_dropped_just_before_it_goes_out_is_not_sent(self):
        """While it gets a line (that one is kept), or when it has one, but whoever drops it cannot cut it yet."""
        for step, lines in (("_take", 1), ("_wait", 2)):
            with self.subTest(step=step):
                s = self.service()
                w = self.wire(s)
                q, real = wire.Question(), getattr(w, step)
                setattr(w, step, lambda *a: q.drop() or real(*a))
                with q, self.assertRaises(wire.Dropped):
                    w.send(b'{"a": 1}', 5)
                setattr(w, step, real)
                self.assertEqual((self.ask(w)["n"], len(s.asked)), (1, 1))
                self.assertTrue(soon(lambda: s.lines == lines))

    def test_dropping_a_question_that_was_answered_cuts_nothing(self):
        s = self.service()
        w = self.wire(s)
        with mock.patch.object(wire, "FAR", 99), wire.Question() as q:
            self.ask(w)
        q.drop()
        self.assertEqual(self.ask(w)["n"], 2)
        self.assertEqual((s.lines, w.counts["kept"], w.counts["again"]), (1, 1, 0))

    def test_a_far_service_has_another_line_ready_when_one_is_cut(self):
        s = self.service()
        w = self.wire(s)
        self.assertEqual(self.dropped(w, s), [True])
        self.assertTrue(soon(lambda: w._idle))
        self.ask(w)
        self.assertEqual((s.lines, w.counts["kept"]), (2, 1))

    def test_a_wait_before_the_next_try_ends_with_the_question(self):
        q, t = wire.Question(), time.monotonic()
        threading.Timer(0.1, q.drop).start()
        with q, self.assertRaises(wire.Dropped):
            wire.pause(30)
        self.assertLess(time.monotonic() - t, 5)
        wire.pause(0)                                      # a question that nobody can drop just waits

    # ---------- letters, and networks with a proxy ----------
    def test_letters_go_out_as_they_are(self):
        self.assertEqual(wire.packed({"a": "Привет, دنیا"}), '{"a": "Привет, دنیا"}'.encode())
        self.assertEqual(wire.packed({"a": b"Caf\xe9.txt".decode("utf-8", "surrogateescape")}), b'{"a": "Caf?.txt"}')     # a file name that is not UTF-8

    def test_what_breaks_off_behind_a_proxy_is_an_error_of_the_network(self):
        """It was IncompleteRead, which nobody expected, and one answer that broke off ended the task."""
        for head in (b"200 OK", b"429 Too Many Requests"):
            with self.subTest(head=head), Proxy([b"HTTP/1.1 " + head + b"\r\nContent-Length: 500\r\n\r\n{\"n\""]) as p, \
                    mock.patch.object(wire, "through_a_proxy", through_a_proxy):
                with self.assertRaises(urllib.error.URLError) as e:
                    self.ask(wire.Wire("http://service.example/v1", {}))
                self.assertNotIsInstance(e.exception, urllib.error.HTTPError)
                self.assertIn(b"http://service.example/v1", p.asked[0])


class Proxy:
    """The proxy of a network: every request of this program goes to it while it is open. It answers with these bytes, one after the other, and hangs up."""

    def __init__(self, answers):
        self.answers, self.asked, self.srv = list(answers), [], socket.create_server(("127.0.0.1", 0))
        self.env = mock.patch.dict(os.environ, {"http_proxy": f"http://127.0.0.1:{self.srv.getsockname()[1]}", "no_proxy": "", "NO_PROXY": ""})

    def __enter__(self):
        self.env.start()
        threading.Thread(target=self.run, daemon=True).start()
        return self

    def __exit__(self, *a):
        self.env.stop()
        self.srv.close()

    def run(self):
        with contextlib.suppress(OSError):
            while self.answers:
                c, _ = self.srv.accept()
                with c, c.makefile("rb") as f:
                    head = b""
                    while not head.endswith(b"\r\n\r\n"):
                        head += f.readline()
                    n = next((int(line.split(b":")[1]) for line in head.splitlines() if line.lower().startswith(b"content-length")), 0)
                    self.asked.append(head + f.read(n))
                    c.sendall(self.answers.pop(0))


if __name__ == "__main__":
    unittest.main()
