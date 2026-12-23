"""openview mcp: OpenView as an MCP server (JSON-RPC 2.0 over stdio) for coding agents: Claude Code, Cursor, Codex, Kiro.

Tools: observe_screen, run_task, task_status, stop_task, execute_action, list_snapshots, rewind_task.

The MCP client is never the user:
- Every step goes through OpenView's safety gate. A step that needs a yes waits on the island (Do it / Cancel or their
  keys) or on the paired phone. Nothing a client sends can answer it: there is no tool for it, standard input is the
  protocol channel and nothing else reads it (input() gets end-of-file), a task's text goes straight to the agent and
  never to the answer path, and the agent cannot press the island's buttons or its answer keys.
- One thing at a time: while a task runs or a question waits, execute_action and rewind_task are refused.
- Changes can be undone: run_task snapshots the protected folders like every task, and each execute_action that may
  change something gets a snapshot of its own (sessions named mcp-... in list_snapshots). Undoing asks the user.
- observe_screen gives what the model gets: the window in front only, hidden apps and windows blacked out, password
  fields painted over.

Only JSON-RPC goes to standard output; everything OpenView prints goes to standard error.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import sys
import threading
import time
from pathlib import Path

PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
VERSION = "0.3.0"
# what execute_action may do: the model's own actions, without the ones that end a task or run for minutes
DIRECT = ("click", "double_click", "right_click", "select", "move_files", "copy_files", "take_back", "make_folder", "rename_file",
          "edit_text", "append_text", "save_as", "write_file", "set_cells", "fill_cells", "select_cells", "select_text", "choose",
          "type", "key", "drag", "scroll", "open_app", "focus_window", "wait", "show")
READ_ONLY = {"scroll", "wait", "focus_window", "show", "select_text"}     # no snapshot needed before these
NOT_YOURS = ("Only the person at this computer can answer: Do it or Cancel on the OpenView island (or their keys), or on "
             "the paired phone. An MCP client cannot answer it. Call task_status to see when it is answered.")
OBSERVED_FOR = 300.0        # seconds the ids of observe_screen stay usable for execute_action

INSTRUCTIONS = (
    "OpenView works the user's real desktop. Call observe_screen to see the window in front (element ids in [n]), "
    "then run_task for a whole task in plain words, or execute_action for one step. Paying, ordering, sending, "
    "deleting for good, passwords, file-changing terminal commands and private text going to a web page always wait "
    "for the user's yes on the screen; you cannot give it. task_status tells what a task does and whether it waits "
    "for the user. rewind_task undoes the file changes of a task, after the user agrees.")


def _schema(props: dict, required=()) -> dict:
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


TOOLS = [
    {"name": "observe_screen", "title": "Look at the screen",
     "description": "What OpenView sees now: the window titles, the window in front as a list of elements with ids [n] "
                    "(buttons, fields, text), and optionally its picture. Windows the user hides and password fields are "
                    "blacked out. The ids are for execute_action.",
     "inputSchema": _schema({"include_screenshot": {"type": "boolean", "description": "also return the masked picture of the window in front (JPEG)", "default": False}}),
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "run_task", "title": "Do a task",
     "description": "Give OpenView a whole task in plain words, as a user would say it (\"rename report.txt in Documents to "
                    "report-2026.txt\"). It works on the real desktop and checks its own work. Risky steps wait for the "
                    "user's yes on the screen: then the status is awaiting_confirmation and only the user can answer. "
                    "Returns after the task ends or after wait_seconds; poll task_status for the rest.",
     "inputSchema": _schema({"task": {"type": "string", "description": "the task in plain words"},
                             "wait_seconds": {"type": "number", "minimum": 0, "maximum": 600, "default": 60,
                                              "description": "how long to wait for the end before returning"}}, ["task"]),
     "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True}},
    {"name": "task_status", "title": "What is it doing",
     "description": "idle, running (with the current step), awaiting_confirmation (with the question the user sees), or the "
                    "result of the last task (status, summary, changed files, and the session to undo it with rewind_task).",
     "inputSchema": _schema({"wait_seconds": {"type": "number", "minimum": 0, "maximum": 600, "default": 0,
                                              "description": "wait up to this long for the running task to end"}}),
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "stop_task", "title": "Stop",
     "description": "Stop the running task at once (the same as the Stop button).",
     "inputSchema": _schema({}),
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}},
    {"name": "execute_action", "title": "Do one step",
     "description": "One step on the screen, judged by the same safety gate as OpenView's own steps. Call observe_screen "
                    "first; ids refer to it. Examples: {\"action\": \"click\", \"id\": 4}, {\"action\": \"type\", \"id\": 2, "
                    "\"text\": \"hello\", \"enter\": true}, {\"action\": \"key\", \"keys\": \"ctrl+s\"}, {\"action\": \"scroll\", "
                    "\"direction\": \"down\"}, {\"action\": \"open_app\", \"app\": \"text editor\"}, {\"action\": \"move_files\", "
                    "\"files\": [\"~/Downloads/a.pdf\"], \"to\": \"~/Documents\"}, {\"action\": \"edit_text\", \"path\": "
                    "\"~/Documents/list.txt\", \"old\": \"milk\", \"new\": \"oat milk\"} (without path: the text in the window in "
                    "front). A risky step waits for the user's yes on "
                    "the screen. Steps that may change files get an undo point first.",
     "inputSchema": _schema({"action": {"type": "object", "description": "the step, as {\"action\": NAME, ...}; NAME is one of: " + ", ".join(DIRECT),
                                        "properties": {"action": {"type": "string", "enum": list(DIRECT)}}, "required": ["action"]}}, ["action"]),
     "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": True}},
    {"name": "list_snapshots", "title": "Undo points",
     "description": "The newest undo points: one per task (and per execute_action that changed something), with how many "
                    "files differ now from the start of each.",
     "inputSchema": _schema({"n": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5}}),
     "annotations": {"readOnlyHint": True, "openWorldHint": False}},
    {"name": "rewind_task", "title": "Undo a task",
     "description": "Put the files a task changed back as they were (OpenView's rewind). The user is asked on the screen "
                    "first. Files the user changed after the task are left alone.",
     "inputSchema": _schema({"session": {"type": "string", "description": "from list_snapshots or task_status; default: the last task"},
                             "snapshot": {"type": "integer", "minimum": 0, "default": 0},
                             "path": {"type": "string", "description": "only this path (inside the protected folder)"}}),
     "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": False}},
]


KINDS = {"string": (str,), "number": (int, float), "integer": (int,), "boolean": (bool,), "object": (dict,)}


def _checked(schema: dict, args: dict) -> tuple[dict, str]:
    """The arguments in the types the tool counts on, within its limits, or what is wrong with them. null is the same as left out."""
    out = {}
    for k, v in args.items():
        p = schema["properties"].get(k)
        if p is None:
            return {}, f"there is no argument {k!r}"
        if v is None:
            continue
        if isinstance(v, float) and v.is_integer() and p["type"] == "integer":
            v = int(v)
        if not isinstance(v, KINDS[p["type"]]) or isinstance(v, bool) and p["type"] != "boolean" or isinstance(v, float) and math.isnan(v):
            return {}, f"{k} must be {'an' if p['type'][0] in 'aeio' else 'a'} {p['type']}"
        out[k] = min(max(v, p.get("minimum", v)), p.get("maximum", v)) if p["type"] in ("number", "integer") else v
    missing = [k for k in schema.get("required", ()) if k not in out]
    return out, f"{missing[0]} is missing" if missing else ""


def _lacks(act: dict) -> str:
    """What a step needs and does not have, in the words of the model's own action list."""
    from .brain import STEP_SCHEMA
    mine = [set(s["required"]) - {"thought", "action"} for s in STEP_SCHEMA["oneOf"] if act["action"] in s["properties"]["action"]["enum"]]
    if not mine or any(need <= set(act) for need in mine):
        return ""
    return f"{act['action']} needs " + " or ".join(sorted({" and ".join(sorted(n)) for n in mine if n}))


def _text(text: str, error: bool = False, data: dict | None = None) -> dict:
    out = {"content": [{"type": "text", "text": text}], "isError": error}
    if data is not None:
        out["structuredContent"] = data
    return out


class Server:
    """The MCP side. `make_desk()` builds the desktop side (Desk below, or a fake one in tests) on the first tool that needs it."""

    def __init__(self, make_desk, log=None):
        self.make_desk, self.desk = make_desk, None
        self.log = log or (lambda t: print(t, file=sys.stderr, flush=True))
        self.observer = None             # the agent that observed last: its element ids are what execute_action uses
        self.observed_at = 0.0
        self.rec = None
        self.last_gate = None            # the gate of the last task that a look went on from
        self.protocol = PROTOCOLS[0]

    # ---------- JSON-RPC ----------
    def handle(self, msg):
        if isinstance(msg, list):                       # a batch (protocol 2025-03-26)
            out = [r for r in (self.handle(m) for m in msg) if r is not None]
            return out or None
        if isinstance(msg, dict) and "method" not in msg and ("result" in msg or "error" in msg):
            return None                                 # a client's answer to a request: this server sends none
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            return {"jsonrpc": "2.0", "id": msg.get("id") if isinstance(msg, dict) else None,
                    "error": {"code": -32600, "message": "Invalid Request"}}
        mid, method, params = msg.get("id"), msg["method"], msg.get("params") or {}
        notification = "id" not in msg
        try:
            if not isinstance(params, dict):
                raise _RpcError(-32602, "params must be an object")
            result = self._dispatch(method, params)
        except _RpcError as e:
            return None if notification else {"jsonrpc": "2.0", "id": mid, "error": {"code": e.code, "message": str(e)}}
        except Exception as e:  # noqa: BLE001  one bad call never ends the server
            self.log(f"openview mcp: {method} failed: {e!r}")
            return None if notification else {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": f"Internal error: {e}"}}
        return None if notification or result is _NONE else {"jsonrpc": "2.0", "id": mid, "result": result}

    def _dispatch(self, method: str, params: dict):
        if method == "initialize":
            want = params.get("protocolVersion")
            self.protocol = want if want in PROTOCOLS else PROTOCOLS[0]
            return {"protocolVersion": self.protocol, "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "openview", "title": "OpenView", "version": VERSION}, "instructions": INSTRUCTIONS}
        if method.startswith("notifications/"):
            return _NONE
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            if not isinstance(args, dict):
                raise _RpcError(-32602, "arguments must be an object")
            fn = getattr(self, f"tool_{name}", None) if name in {t["name"] for t in TOOLS} else None
            if fn is None:
                raise _RpcError(-32602, f"Unknown tool: {name}")
            args, wrong = _checked(next(t for t in TOOLS if t["name"] == name)["inputSchema"], args)
            if wrong:
                return _text(f"Wrong arguments for {name}: {wrong}", error=True)
            try:
                return fn(**args)
            except TypeError as e:
                return _text(f"Wrong arguments for {name}: {e}", error=True)
        raise _RpcError(-32601, f"Method not found: {method}")

    def serve(self, rfile, wfile):
        if hasattr(rfile, "reconfigure"):               # Windows reads another encoding, and one odd byte must not end the server
            rfile.reconfigure(encoding="utf-8", errors="replace")
        for line in rfile:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except (ValueError, RecursionError):        # no JSON, a number with thousands of digits, thousands of brackets
                reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            else:
                reply = self.handle(msg)
            if reply is not None:
                wfile.write(json.dumps(reply) + "\n")
                wfile.flush()
        self.close()

    def close(self):
        if self.desk is not None:
            self.desk.close()

    # ---------- the desktop ----------
    def _desk(self):
        if self.desk is None:
            self.desk = self.make_desk()
        return self.desk

    def _busy(self) -> str:
        s = self._desk().session
        if s._awaiting:
            return "A question waits for the user on the screen. " + NOT_YOURS
        if s.running():
            return "A task is running. Wait for it (task_status) or stop it (stop_task) first."
        if s.result is not None:
            return "A task has just ended and is being wrapped up. Try again in a moment."
        return ""

    def _log(self):
        """The session log of what the client did (sessions/mcp-...): what it looked at, its steps, the answers."""
        if self.rec is None:
            from .agent import Recorder
            self.rec = Recorder("mcp-" + time.strftime("%Y%m%d-%H%M%S"))
        return self.rec

    def _new_observer(self):
        from .agent import Agent
        d = self._desk()
        a = Agent(d.backend, d.brain, home=d.home, launcher=d.launcher, options=d.options, rewind=None,
                  on_status=lambda state, text="": None, on_confirm=lambda dec, act: False, allowed_roots=d.roots)
        a._rec = self._log()
        a._fresh("")          # nothing is "the user's words" for a client's own steps: every risky one is asked
        if self.observer is not None:
            a.gate.goes_on_from(self.observer.gate)
        a.gate.client = True
        last = getattr(d.session.agent, "gate", None)
        if last is not None and last is not self.last_gate:          # a task ran since the last look: what it left in a terminal counts too
            a.gate.line_from(last)
            self.last_gate = last
        a.by_path = True      # edit_text and append_text with a path change that file, not the window in front
        return a

    # ---------- tools ----------
    def tool_observe_screen(self, include_screenshot: bool = False):
        a = self._new_observer()
        obs, img, _frame, shown = a.observe([], "", [], want_image=bool(include_screenshot))
        self.observer, self.observed_at = a, time.time()
        lines = [ln for ln in obs.splitlines() if not ln.startswith(("GOAL:", "Next action?"))]
        head = ("The window in front, as OpenView sees it. Other windows are not shown; windows the user hides are blacked out, "
                "password fields too. Use the [n] ids with execute_action (they stay valid for a few minutes, until the screen changes).")
        s = self._desk().session
        if s.running():
            head += " A task is running right now, so this changes as it works."
        out = _text(head + "\n\n" + "\n".join(lines), data={"elements": len(shown)})
        if img:
            out["content"].append({"type": "image", "data": img, "mimeType": "image/jpeg"})
        self._log().event("mcp_observe", elements=len(shown), picture=bool(img))
        return out

    def tool_run_task(self, task: str, wait_seconds: float = 60):
        from .voice import Speech
        task = " ".join(str(task or "").split())
        if not task:
            return _text("The task is empty.", error=True)
        busy = self._busy()
        if busy:
            return _text(busy, error=True, data=self._state())
        s = self._desk().session
        n0 = len(s.history)
        ev = Speech("external", task, t=time.time())
        ev.done, ev.started = threading.Event(), False
        s.events.put(ev)
        if not ev.done.wait(15):
            return _text("OpenView did not take the task (its session is not running).", error=True)
        if not ev.started:
            if getattr(self._desk().brain, "none", False):
                from .brain import NO_MODEL
                return _text(NO_MODEL, error=True, data={"status": "needs-model"})
            return _text(self._busy() or "OpenView did not start the task.", error=True, data=self._state())
        return self._wait(n0, float(wait_seconds or 0))

    def tool_task_status(self, wait_seconds: float = 0):
        s = self._desk().session
        if s.running() or s.result is not None or s._awaiting:
            return self._wait(len(s.history), float(wait_seconds or 0))
        if s.history:
            return self._wait(len(s.history) - 1, 0)        # the last result
        return _text("Nothing has run yet.", data={"status": "idle"})

    def tool_stop_task(self):
        s = self._desk().session
        if not s.running():
            return _text("Nothing is running.", data=self._state())
        s.stop_task("MCP client")
        return _text("Stopping.", data=self._state())

    def tool_execute_action(self, action: dict):
        from .agent import describe_action
        from .brain import tidy
        if not isinstance(action, dict) or not isinstance(action.get("action"), str) or action["action"] not in DIRECT:
            return _text("action must be an object like {\"action\": \"click\", \"id\": 4}; allowed: " + ", ".join(DIRECT), error=True)
        busy = self._busy()
        if busy:
            return _text(busy, error=True, data=self._state())
        d = self._desk()
        a = self.observer
        act = tidy({k: v for k, v in action.items() if k != "thought"})
        if (why := _lacks(act)):
            return _text(f"Wrong arguments for execute_action: {why}", error=True)
        name = act["action"]
        if a is None or time.time() - self.observed_at > OBSERVED_FOR:
            if act.get("id") is not None or act.get("ids"):
                return _text("Call observe_screen first: ids refer to the last observation.", error=True)
            a = self._new_observer()
            a.observe([], "", [], want_image=False)
            self.observer, self.observed_at = a, time.time()
        self._prepare(a, act)
        target = a._elements.get(act.get("id")) if act.get("id") is not None else None
        if act.get("id") is not None and target is None:
            return _text(f"There is no element [{act.get('id')}] in the last observation. Call observe_screen again.", error=True)
        if target is None and name in ("click", "double_click", "right_click", "drag") and "x" in act and "y" in act:
            target = a._element_at(act)
        front = d.backend.active_window() if hasattr(d.backend, "active_window") else None
        app = target.app if target is not None else (front or {}).get("app") or ""
        dec = a.gate.decide(act, target=target, focused=a._focused, app=app, screen_elements=list(a._elements.values()),
                            window=(front or {}).get("title") or "")
        what = describe_action(act, target)
        self._log().event("mcp_action", action=act, gate={"kind": dec.kind, "reason": dec.reason, "category": dec.category})
        done, self._tried = False, False
        try:
            answer = self._carry_out(a, d, act, name, what, dec)
            done = self._tried and not answer.get("isError")
            return answer
        finally:
            if not done:
                a.gate.not_done(half=self._tried)
            d.session.gate_before = a.gate           # the next task knows what this step left in a terminal

    def _carry_out(self, a, d, act: dict, name: str, what: str, dec):
        from .safety import BLOCK, CONFIRM
        if dec.mixed:
            return _text(f"Not done: {dec.reason}. Press ctrl+c, then type the whole command again.", error=True, data={"status": "blocked", "reason": dec.reason})
        if dec.kind == BLOCK:
            return _text(f"Refused by OpenView's safety gate: {dec.reason}. Nothing was done.", error=True,
                         data={"status": "blocked", "reason": dec.reason})
        if d.options.dry_run:
            asks = f" It would ask the user first: {dec.reason}." if dec.kind == CONFIRM else ""
            return _text(f"Dry run: I would {what}.{asks} Nothing was done.", data={"status": "dry-run", "would": what})
        if dec.kind == CONFIRM:
            ok = self._ask_through_session(a, dec, {"action": "type", "text": dec.line, "enter": name == "key" or bool(act.get("enter"))} if dec.line else act)
            self._log().event("mcp_confirm", ok=ok)
            if not ok:
                return _text(f"Not done: {'the user said no' if ok is False else 'the user did not answer in time'} ({dec.reason}).",
                             error=True, data={"status": "declined" if ok is False else "unanswered", "reason": dec.reason})
        rw = None
        if name not in READ_ONLY and d.roots:
            from .rewind import Rewind
            rw = Rewind("mcp-" + time.strftime("%Y%m%d-%H%M%S-") + os.urandom(2).hex(), [r for r in d.roots if Path(r).is_dir()])
            try:
                rw.snapshot(f"before {what}"[:200])
            except Exception as e:  # noqa: BLE001
                return _text(f"Not done: no undo point could be made ({e}).", error=True)
            a.rewind = rw
        a.b.hands_busy(True)
        self._tried = True
        try:
            outcome = a.execute(act)
        except Exception as e:  # noqa: BLE001
            outcome = f"error: {e}"
        finally:
            a.b.hands_busy(False)
            a.rewind = None
        undo = ""
        if rw is not None:
            try:
                changed = rw.changes(0)
                rw.mark_end(changed)
            except OSError:                   # it was cleaned away meanwhile: nothing to offer
                changed = []
            if changed:
                undo = f"\nUndo point: {rw.session} (rewind_task with this session puts the files back)."
            else:
                rw.cleanup()
        time.sleep(0.2)
        failed = outcome.startswith(("NOT", "error"))
        self.observed_at = 0.0 if not failed and name not in ("wait", "show") else self.observed_at   # the screen changed: look again
        return _text(f"{what} -> {outcome}{undo}", error=failed,
                     data={"status": "failed" if failed else "done", "outcome": outcome, **({"undo_session": rw.session} if undo else {})})

    def tool_list_snapshots(self, n: int = 5):
        from .rewind import DATA, FIRST, Rewind, _runs
        items = []
        for r in [r for r in _runs(DATA / "rewind") if not r["dir"].name.startswith(FIRST)][:max(1, min(int(n), 20))]:       # those belong to no task
            try:
                rw = Rewind.load(r["dir"].name)
                items.append({"session": rw.session, "snapshots": len(rw.snaps),
                              "first": rw.snaps[0]["label"] if rw.snaps else "",
                              "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(rw.snaps[0]["t"])) if rw.snaps else "",
                              "changed_since": len(rw.changes(0))})
            except (OSError, ValueError, KeyError, IndexError):
                continue
        text = "\n".join(f"{i['session']}  {i['time']}  {i['changed_since']} change(s) since: {i['first']}" for i in items) or "No undo points yet."
        return _text(text, data={"snapshots": items})

    def tool_rewind_task(self, session: str | None = None, snapshot: int = 0, path: str | None = None):
        from .osp import shown
        from .rewind import DATA, FIRST, Rewind, _runs
        busy = self._busy()
        if busy:
            return _text(busy, error=True, data=self._state())
        s = self._desk().session
        if not session:
            session = s.last_rewind.session if s.last_rewind is not None else None
        if not session:
            session = next((r["dir"].name for r in _runs(DATA / "rewind") if not r["dir"].name.startswith(FIRST)), None)
        if not session or "/" in session or "\\" in session or session.startswith((".", FIRST)):
            return _text("No such task to undo.", error=True)
        try:
            rw = Rewind.load(session)
        except (OSError, ValueError):
            return _text(f"No undo point {session!r}.", error=True)
        snapshot = int(snapshot or 0)
        if not 0 <= snapshot < len(rw.snaps):
            return _text(f"{session} has {len(rw.snaps)} snapshot(s).", error=True)
        try:
            ch = rw.changes(snapshot)
        except OSError as e:
            return _text(str(e), error=True)
        if path:
            want = path.strip("/")
            ch = [c for c in ch if c["path"].rstrip("/") == want or c["path"].startswith(want + "/")]
        if not ch:
            return _text("Nothing differs from that undo point: nothing to put back.", data={"status": "nothing"})
        listing = "\n".join(f"{c['change']} {shown(c['path'])}" for c in ch[:8]) + (f"\n… and {len(ch) - 8} more" if len(ch) > 8 else "")
        ok = self._ask_user(f"An MCP client asks to undo {len(ch)} change(s) of {session}:\n{listing}\nPut these files back?")
        self._log().event("mcp_rewind", session=session, ok=ok, changes=len(ch))
        if not ok:
            return _text(f"Not undone: {'the user said no' if ok is False else 'the user did not answer in time'}.", error=True,
                         data={"status": "declined" if ok is False else "unanswered"})
        try:
            done = rw.restore(snapshot, path.strip("/") if path else None)
        except OSError as e:
            return _text(str(e), error=True)
        return _text("\n".join(done) or "Done.", data={"status": "undone", "items": done})

    # ---------- helpers ----------
    @staticmethod
    def _prepare(a, act: dict):
        """What the agent's own loop does to a step before the gate judges it (agent.run): full paths, real file names."""
        for k in ("path", "to", "files"):
            if act.get(k):
                act[k] = [a._own_home(str(x)) for x in act[k]] if isinstance(act[k], list) else a._own_home(str(act[k]))
        if act["action"] in ("move_files", "copy_files"):
            act["to"] = a._target_folder(act)
            if not act.get("files"):
                act["files"] = a._files_by_number(act.get("ids") or [])
            found, missing = a._find_files(act["files"])
            if found and not missing:
                act["files"] = [a._short(f) for f in found]
            act["names"] = [os.path.basename(str(f).rstrip("/")) for f in act["files"]]

    def _ask_through_session(self, a, dec, act):
        """The island's question for one of the client's steps, exactly as for OpenView's own (Session._confirm)."""
        s = self._desk().session
        before = s.agent
        s.agent = a                 # the question names the element of this observation
        try:
            return s._confirm(dec, act)
        finally:
            s.agent = before

    def _ask_user(self, text: str):
        """A yes/no question on the island (and the phone) that only the user can answer. None: no answer in time."""
        s = self._desk().session
        s._voice_answer, s._awaiting, s.question = None, True, text
        try:
            if s.speaker is not None:
                s.speaker.say("An assistant program asks to undo files. Should I?")
            if s.overlay is not None:
                return s.overlay.confirm(text, s.confirm_seconds, also=lambda: s._voice_answer)
            t0 = time.time()
            while time.time() - t0 < s.confirm_seconds:
                if s._voice_answer is not None:
                    return s._voice_answer
                time.sleep(0.05)
            return None
        finally:
            s._awaiting, s.question = False, None

    def _state(self) -> dict:
        s = self._desk().session
        if s._awaiting:
            return {"status": "awaiting_confirmation", "question": s.question or "", "who_answers": "the user, on the screen or the phone"}
        if s.running():
            return {"status": "running", "doing": s._doing or "", "task": getattr(s.agent, "ledger", None) and s.agent.ledger.text or ""}
        if s.result is not None:
            return {"status": "finishing"}
        return {"status": "idle"}

    def _wait(self, n0: int, seconds: float) -> dict:
        s = self._desk().session
        t0 = time.time()
        while True:
            if len(s.history) > n0 and not s.running() and s.result is None:
                r = s.history[-1]
                data = {"status": r.get("status"), "summary": r.get("summary") or r.get("question") or "",
                        "steps": r.get("steps"), "seconds": r.get("seconds"),
                        "changes": [f"{c.get('change')} {c.get('path')}" for c in r.get("changes") or []][:50],
                        "undo_session": r.get("session") if r.get("changes") else None,
                        **({"planned": [p.get("would") for p in r.get("planned") or []]} if r.get("planned") else {})}
                text = f"Task ended: {data['status']}. {data['summary']}".strip()
                if data["changes"]:
                    text += f"\nChanged: {', '.join(data['changes'][:10])}" + (f"\nUndo with rewind_task session={data['undo_session']}." if data["undo_session"] else "")
                if data.get("planned"):
                    text += "\nPlanned steps (dry run): " + "; ".join(data["planned"])
                return _text(text, error=str(data["status"]).startswith(("error", "model-error")), data=data)
            st = self._state()
            if st["status"] == "awaiting_confirmation":
                return _text(f"Waiting for the user's yes: {st['question']}\n{NOT_YOURS}", data=st)
            if time.time() - t0 >= seconds:
                if st["status"] == "running":
                    return _text(f"Still running. Now: {st['doing'] or 'thinking'}. Call task_status again.", data=st)
                if st["status"] == "idle" and len(s.history) <= n0:
                    return _text("Nothing is running.", data=st)
                if time.time() - t0 >= seconds + 5:            # "finishing" lasts a moment at most
                    return _text("The task is being wrapped up. Call task_status again.", data=st)
            time.sleep(0.1)


class _RpcError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


_NONE = object()


class Desk:
    """The real desktop: the screen share, the island for the questions, a session with no microphone."""

    def __init__(self, args):
        self.bg = self.preview = None
        real = dict(os.environ)
        bg_backend = None
        if getattr(args, "background", False):
            # a desktop of its own (background.py): before anything reads the accessibility bus of the real one
            from . import background
            self.bg = background.Background().start()
            bg_backend = background.enter(self.bg)
        from .agent import Options
        from .backends import desktop_class
        from .cli import STOP_KEYS, get_brain, use_service
        from .launcher import DesktopLauncher
        from .osp import WINDOWS, expand
        from .overlay import Overlay
        from .session import Session
        self.held = None
        if not WINDOWS and self.bg is None:        # a background desktop does not share the real one's pointer
            from . import app
            self.held = app.claim_running()
            if self.held is None:
                raise RuntimeError("OpenView is already running. Quit it first (openview quit), then the MCP client can start it.")
        use_service(getattr(args, "service", None))
        self.brain = get_brain(args.model)
        self.home = os.path.expanduser("~")
        self.roots = [expand(p, self.home) for p in args.protect or ["~/Documents", "~/Downloads", "~/Desktop", "~/Pictures"]]
        self.backend = (bg_backend if bg_backend is not None else desktop_class()(stop_shortcut=STOP_KEYS)).start()
        self.backend.set_mouse_speed(args.mouse_speed)
        before = []
        if args.hide_open_windows:
            t0 = time.time()
            while not self.backend.windows() and time.time() - t0 < 3:
                time.sleep(0.1)
            before = sorted({w["pid"] for w in self.backend.windows()})
        self.overlay = Overlay(env=real)            # always on the real screen
        if self.bg is None:
            self.backend.add_overlay(self.overlay.p.pid)
        self.options = Options(mode="drive", blackout_apps=args.blackout_app or [], blackout_titles=args.blackout_title or [],
                               blackout_pids=before, dry_run=args.dry_run, grounding=getattr(args, "grounding", "auto"))
        if self.bg is not None:
            from . import background
            self.launcher = background.launcher(self.bg)
            self.preview = background.Preview(self.backend, self.overlay)
            self.preview.start()
        else:
            self.launcher = DesktopLauncher(True if args.my_browser else False)
        self.session = Session(self.backend, self.brain, self.home, self.launcher, self.roots, self.options, overlay=self.overlay,
                               confirm_seconds=120, log=lambda t: print(t, file=sys.stderr, flush=True), trust=False)
        self.phone = None
        if args.phone:
            from .cli import start_phone
            self.phone = start_phone(self.session, self.backend, self.options)
        self._closed = threading.Event()
        threading.Thread(target=self.session.run, kwargs={"until": self._closed.is_set}, daemon=True).start()
        self.overlay.send(state="idle", text="An assistant program is connected (MCP). It cannot answer my questions: you do.")

    def close(self):
        self._closed.set()
        if self.session.running():
            self.session.stop_task("MCP client gone")
        time.sleep(0.3)
        if self.phone is not None:
            self.phone.close()
        if self.preview is not None:
            self.preview.stop()
        try:
            self.backend.stop()
        except Exception:  # noqa: BLE001
            pass
        if self.bg is not None:
            self.bg.stop()


def command() -> list[str]:
    """How a client starts this server: the openview program, or this Python with the module."""
    exe = sys.executable if getattr(sys, "frozen", False) else shutil.which("openview")
    return [exe, "mcp"] if exe else [sys.executable, "-m", "tandem.cli", "mcp"]


def config_text() -> str:
    cmd = command()
    js = json.dumps({"mcpServers": {"openview": {"command": cmd[0], "args": cmd[1:]}}}, indent=2)
    kiro = json.dumps({"mcpServers": {"openview": {"command": cmd[0], "args": cmd[1:], "disabled": False,
                                                    "autoApprove": ["observe_screen", "task_status", "list_snapshots"]}}}, indent=2)
    toml = "[mcp_servers.openview]\ncommand = " + json.dumps(cmd[0]) + "\nargs = " + json.dumps(cmd[1:])
    quoted = " ".join(json.dumps(c) if " " in c else c for c in cmd)
    return f"""OpenView MCP server. Paste one of these into your coding agent.

Claude Code (one command):
  claude mcp add openview -- {quoted}

Cursor (~/.cursor/mcp.json, or .cursor/mcp.json in a project):
{js}

Codex (~/.codex/config.toml):
{toml}

Kiro (~/.kiro/settings/mcp.json, or .kiro/settings/mcp.json in a workspace):
{kiro}

autoApprove in Kiro only skips Kiro's own prompt for the read-only tools. OpenView's safety gate is separate:
paying, ordering, sending, deleting for good, passwords, file-changing commands and private text going to a web page
always wait for your yes on the OpenView island or the phone, whatever the client allows.
"""


def main(args) -> int:
    if args.print_config:
        print(config_text())
        return 0
    proto_in, proto_out = sys.stdin, sys.stdout
    sys.stdout = sys.stderr                        # OpenView's own messages must never mix with the protocol
    sys.stdin = open(os.devnull, encoding="utf-8")  # and nothing may read answers from the protocol channel
    server = Server(lambda: Desk(args))
    try:
        server.serve(proto_in, proto_out)
    except KeyboardInterrupt:
        server.close()
    return 0
