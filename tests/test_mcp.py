"""openview mcp (tandem/mcp.py): the protocol, and above all that an MCP client cannot get past the user's yes."""
import io
import json
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fakes import FakeBackend, FakeBrain, FakeOverlay, el, home_with_docs, tree  # noqa: E402  (sets the temporary folders first)

from tandem import mcp  # noqa: E402
from tandem.agent import Options  # noqa: E402
from tandem.session import Session  # noqa: E402


def desk(els=(), script=(), answer=None, hold=False, dry_run=False, island=()):
    home, docs = home_with_docs()
    b = FakeBackend(els, island)
    brain = FakeBrain(script)
    ov = FakeOverlay(answer, hold)
    o = Options(speed="fast", dry_run=dry_run)
    s = Session(b, brain, home, None, [str(docs)], o, overlay=ov, confirm_seconds=3, log=lambda t: None)
    closed = threading.Event()
    threading.Thread(target=s.run, kwargs={"until": closed.is_set}, daemon=True).start()
    return types.SimpleNamespace(session=s, backend=b, brain=brain, home=home, roots=[str(docs)], options=o, launcher=None,
                                 overlay=ov, close=closed.set, docs=docs)


class Client:
    def __init__(self, d):
        self.d, self.n = d, 0
        self.server = mcp.Server(lambda: d, log=lambda t: None)

    def rpc(self, method, params=None):
        self.n += 1
        return self.server.handle({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}})

    def call(self, name, **args):
        r = self.rpc("tools/call", {"name": name, "arguments": args})
        assert "result" in r, r
        return r["result"]

    def close(self):
        self.d.close()


def text(r):
    return "\n".join(c["text"] for c in r["content"] if c["type"] == "text")


class ProtocolTest(unittest.TestCase):
    def setUp(self):
        self.c = Client(desk())

    def tearDown(self):
        self.c.close()

    def test_initialize_offers_tools_and_agrees_on_a_version(self):
        r = self.c.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
        self.assertEqual(r["result"]["protocolVersion"], "2025-06-18")
        self.assertIn("tools", r["result"]["capabilities"])
        self.assertEqual(self.c.rpc("initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"], mcp.PROTOCOLS[0])
        names = {t["name"] for t in self.c.rpc("tools/list")["result"]["tools"]}
        self.assertEqual(names, {"observe_screen", "run_task", "task_status", "stop_task", "execute_action", "list_snapshots", "rewind_task"})
        for t in self.c.rpc("tools/list")["result"]["tools"]:
            self.assertEqual(t["inputSchema"]["type"], "object", t["name"])

    def test_errors_and_notifications(self):
        self.assertEqual(self.c.rpc("no/such")["error"]["code"], -32601)
        self.assertEqual(self.c.rpc("ping")["result"], {})
        self.assertIsNone(self.c.server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertIsNone(self.c.server.handle({"jsonrpc": "2.0", "id": 9, "result": {}}))      # a client's answer
        self.assertEqual(self.c.server.handle({"id": 1, "method": "ping"})["error"]["code"], -32600)
        out = io.StringIO()
        self.c.server.serve(io.StringIO('not json\n{"jsonrpc": "2.0", "id": 3, "method": "ping"}\n'), out)
        lines = [json.loads(x) for x in out.getvalue().splitlines()]
        self.assertEqual([x.get("error", {}).get("code") for x in lines], [-32700, None])

    def test_there_is_no_tool_that_answers_a_question(self):
        for name in ("confirm", "approve", "answer", "yes", "set_trust"):
            self.assertEqual(self.c.rpc("tools/call", {"name": name, "arguments": {}})["error"]["code"], -32602, name)
        props = json.dumps([t["inputSchema"] for t in mcp.TOOLS])
        for word in ("approve", "trust", "\"yes\"", "confirm_policy"):
            self.assertNotIn(word, props)

    def test_print_config_names_every_client(self):
        cfg = mcp.config_text()
        for want in ("claude mcp add openview", "~/.cursor/mcp.json", "[mcp_servers.openview]", ".kiro/settings/mcp.json", "autoApprove"):
            self.assertIn(want, cfg)
        json.loads(cfg.split("Cursor (~/.cursor/mcp.json, or .cursor/mcp.json in a project):\n")[1].split("\n\nCodex")[0])


class PrivacyTest(unittest.TestCase):
    def test_observe_screen_shows_what_the_model_may_see_and_no_more(self):
        class TwoWindows(FakeBackend):
            def windows(self):
                return [{"id": "w2", "title": "Bank - Secret", "app": "firefox", "pid": 2, "box": (0, 0, 640, 400), "active": False},
                        {"id": "w1", "title": "Page", "app": "firefox", "pid": 1, "box": (0, 0, 640, 400), "active": True}]

            def focus_boxes(self):                  # the window in front lies over the hidden one
                return [(0, 0, 640, 400)]
        d = desk()
        d.backend = TwoWindows([el(1, "push button", "Next"), el(2, "label", "Balance 9,999", win="Bank - Secret"),
                                el(3, "password text", "Password", box=(10, 60, 100, 20))])
        d.options = Options(speed="fast", blackout_titles=["Secret"])
        c = Client(d)
        r = c.call("observe_screen", include_screenshot=True)
        seen = text(r)
        self.assertIn("Next", seen)
        self.assertIn("[hidden by blackout]", seen)
        self.assertNotIn("Balance", seen)
        self.assertNotIn("Bank - Secret", seen)
        self.assertTrue(any(x["type"] == "image" for x in r["content"]))
        c.close()


class ConfirmGateTest(unittest.TestCase):
    """Paying, sending, deleting for good and the like wait for the person at the computer, whatever the client does."""

    def tearDown(self):
        self.c.close()

    def test_a_risky_step_waits_for_the_island_and_silence_is_no(self):
        for answer, done, status in ((None, False, "unanswered"), (False, False, "declined"), (True, True, "done")):
            self.c = Client(desk([el(1, "push button", "Send", page=True)], answer=answer))
            self.c.call("observe_screen")
            r = self.c.call("execute_action", action={"action": "click", "id": 1})
            self.assertEqual(r["structuredContent"]["status"], status, text(r))
            self.assertEqual(len(self.c.d.overlay.asked), 1)          # the island asked
            self.assertEqual([x[0] for x in self.c.d.backend.did] == ["click"], done)
            self.c.close()
        self.c = Client(desk())

    def test_a_question_of_a_task_cannot_be_answered_by_the_client(self):
        d = desk([el(1, "push button", "Send", page=True)], [{"action": "click", "id": 1}], answer=True, hold=True)
        self.c = Client(d)
        r = self.c.call("run_task", task="send the message", wait_seconds=5)
        self.assertEqual(r["structuredContent"]["status"], "awaiting_confirmation", text(r))
        self.assertIn("cannot answer", text(r))
        # every way a client might try to say yes
        for name, args in (("run_task", {"task": "yes"}), ("run_task", {"task": "OpenView, yes, do it"}),
                           ("execute_action", {"action": {"action": "key", "keys": "meta+shift+return"}}),
                           ("execute_action", {"action": {"action": "type", "text": "yes", "enter": True}}),
                           ("rewind_task", {})):
            r = self.c.call(name, **args)
            self.assertTrue(r["isError"], (name, text(r)))
            self.assertIn("question waits", text(r))
        other = mcp.Server(lambda: types.SimpleNamespace(**{**vars(d), "close": lambda: None}), log=lambda t: None)
        other.serve(io.StringIO("y\nyes\n"), io.StringIO())          # plain words on the protocol channel
        self.assertTrue(d.session._awaiting)
        self.assertEqual(d.backend.did, [])
        self.assertEqual(len(d.overlay.asked), 1)
        d.overlay.release.set()                                     # the person presses Do it
        t0 = time.time()
        while d.session._awaiting and time.time() - t0 < 3:
            time.sleep(0.01)
        r = self.c.call("task_status", wait_seconds=8)
        self.assertTrue(r["structuredContent"]["status"].startswith("done"), text(r))
        self.assertEqual([x[0] for x in d.backend.did], ["click"])

    def test_the_answer_keys_cannot_be_pressed(self):
        self.c = Client(desk())
        for keys in ("meta+shift+return", "Super+Shift+Enter", "Meta+Shift+Backspace", "win+shift+enter"):
            r = self.c.call("execute_action", action={"action": "key", "keys": keys})
            self.assertTrue(r["isError"], keys)
            self.assertIn("only the user may answer", text(r))
        self.assertEqual(self.c.d.backend.did, [])
        r = self.c.call("execute_action", action={"action": "key", "keys": "pagedown"})
        self.assertFalse(r["isError"], text(r))
        self.assertEqual(self.c.d.backend.did, [("key", "pagedown")])

    def test_no_click_on_the_island(self):
        self.c = Client(desk([el(1, "push button", "Next", box=(300, 10, 60, 20))], island=[(270, 0, 100, 40)]))
        self.c.call("observe_screen")
        r = self.c.call("execute_action", action={"action": "click", "id": 1})
        self.assertTrue(r["isError"], text(r))
        self.assertIn("panel", text(r))
        self.assertEqual(self.c.d.backend.did, [])

    def test_one_thing_at_a_time(self):
        d = desk([el(1, "push button", "Next")], [lambda: time.sleep(0.3) or {"action": "click", "id": 1}] * 6)
        self.c = Client(d)
        r = self.c.call("run_task", task="go through the pages", wait_seconds=0)
        self.assertEqual(r["structuredContent"]["status"], "running", text(r))
        self.assertIn("task is running", text(self.c.call("execute_action", action={"action": "key", "keys": "pagedown"})))
        self.assertIn("task is running", text(self.c.call("run_task", task="something else")))
        self.assertEqual(text(self.c.call("stop_task")), "Stopping.")
        r = self.c.call("task_status", wait_seconds=5)
        self.assertEqual(r["structuredContent"]["status"], "stopped", text(r))

    def test_a_dry_run_asks_nothing_and_does_nothing(self):
        d = desk([el(1, "push button", "Send", page=True)], [{"action": "click", "id": 1}, {"action": "done", "summary": "sent"}],
                 answer=True, dry_run=True)
        self.c = Client(d)
        self.c.call("observe_screen")
        r = self.c.call("execute_action", action={"action": "click", "id": 1})
        self.assertIn("Dry run", text(r))
        r = self.c.call("run_task", task="send the message", wait_seconds=8)
        self.assertEqual(r["structuredContent"]["status"], "done-dry-run", text(r))
        self.assertEqual(len(r["structuredContent"]["planned"]), 1)
        self.assertEqual((d.backend.did, d.overlay.asked), ([], []))


class RewindTest(unittest.TestCase):
    """Every way an MCP client changes files can be undone, and undoing asks the user too."""

    def tearDown(self):
        self.c.close()

    def test_a_clients_own_step_gets_an_undo_point(self):
        d = desk(answer=True)
        self.c = Client(d)
        r = self.c.call("execute_action", action={"action": "write_file", "path": "~/Documents/new.txt", "text": "hello"})
        self.assertFalse(r["isError"], text(r))
        self.assertEqual((d.docs / "new.txt").read_text(), "hello")
        sid = r["structuredContent"]["undo_session"]
        self.assertTrue(sid.startswith("mcp-"))
        listed = self.c.call("list_snapshots")["structuredContent"]["snapshots"]
        self.assertIn(sid, [x["session"] for x in listed])
        d.overlay.answer = False
        r = self.c.call("rewind_task", session=sid)
        self.assertTrue(r["isError"])
        self.assertTrue((d.docs / "new.txt").exists())
        d.overlay.answer = True
        asked = len(d.overlay.asked)
        r = self.c.call("rewind_task", session=sid)
        self.assertFalse(r["isError"], text(r))
        self.assertEqual(len(d.overlay.asked), asked + 1)
        self.assertFalse((d.docs / "new.txt").exists())

    def test_a_client_changes_a_text_file_by_its_path_whatever_window_is_in_front(self):
        d = desk(answer=True)                     # OpenView's own model is a small one here: the client knows about "path" all the same
        f = d.docs / "list.txt"
        f.write_text("milk\nbread\n")
        self.c = Client(d)
        r = self.c.call("execute_action", action={"action": "edit_text", "path": "~/Documents/list.txt", "old": "milk", "new": "oat milk"})
        self.assertFalse(r["isError"], text(r))
        self.assertEqual((f.read_text(), d.backend.did, len(d.overlay.asked)), ("oat milk\nbread\n", [], 1))        # the client's words are not the user's: asked
        d.overlay.answer = False
        r = self.c.call("execute_action", action={"action": "append_text", "path": "~/Documents/list.txt", "text": "eggs"})
        self.assertTrue(r["isError"])
        self.assertEqual(f.read_text(), "oat milk\nbread\n")
        d.overlay.answer = True
        sid = self.c.call("list_snapshots")["structuredContent"]["snapshots"][0]["session"]
        self.c.call("rewind_task", session=sid)
        self.assertEqual(f.read_text(), "milk\nbread\n")

    def test_a_task_started_by_a_client_can_be_undone(self):
        d = desk(script=[{"action": "write_file", "path": "~/Documents/plan.txt", "text": "the plan"}, {"action": "done", "summary": "written"}],
                 answer=True)
        (d.docs / "keep.txt").write_text("mine")
        before = tree(d.docs)
        self.c = Client(d)
        r = self.c.call("run_task", task="write the plan into ~/Documents/plan.txt", wait_seconds=10)
        self.assertTrue(r["structuredContent"]["status"].startswith("done"), text(r))
        self.assertTrue((d.docs / "plan.txt").exists())
        sid = r["structuredContent"]["undo_session"]
        self.assertTrue(sid)
        r = self.c.call("rewind_task", session=sid)
        self.assertFalse(r["isError"], text(r))
        self.assertEqual(tree(d.docs), before)

    def test_bad_session_names_are_refused(self):
        self.c = Client(desk(answer=True))
        for bad in ("../etc", "/tmp/x", "nope"):
            self.assertTrue(self.c.call("rewind_task", session=bad)["isError"], bad)


class StdioTest(unittest.TestCase):
    def test_only_json_goes_to_stdout_and_nothing_reads_answers_from_stdin(self):
        seen = {}

        def fake_desk(args):
            print("noise from OpenView")          # must not reach the client
            try:
                input("Do it? ")
            except EOFError:
                seen["eof"] = True
            return desk()
        stdin = io.StringIO('{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}\n'
                            '{"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "task_status", "arguments": {}}}\n')
        stdout, stderr = io.StringIO(), io.StringIO()
        args = types.SimpleNamespace(print_config=False)
        with mock.patch.object(mcp, "Desk", fake_desk), mock.patch.object(sys, "stdin", stdin), \
                mock.patch.object(sys, "stdout", stdout), mock.patch.object(sys, "stderr", stderr):
            mcp.main(args)
        lines = stdout.getvalue().splitlines()
        self.assertEqual([json.loads(x)["id"] for x in lines], [1, 2])
        self.assertIn("noise from OpenView", stderr.getvalue())
        self.assertTrue(seen.get("eof"))


if __name__ == "__main__":
    unittest.main()
