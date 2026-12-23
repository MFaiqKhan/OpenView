"""Live mode: the model watches the screen as a video stream while it works.

Every other model gets one still picture per step. Here a live session stays open for the whole task
and the screen goes into it continuously (Gemini Live takes up to one frame a second), so the model also
sees what happens between its steps: a page that loads, a dialog that flashes up, a game that moves on.
Each step it still gets the ELEMENTS list as text and answers by calling the function `act` with one
action, and that action goes through the same gate, questions and undo as with every other model.

What the stream shows is what the model would see in a still picture: only the active window, the
user's hidden windows painted over, OpenView's own island left out (Agent._model_frame).

The other questions OpenView asks a model (the done-check, "was this said to me?", the isolated judge)
are short text questions; they go to the saved text services as before. Without one, they use the
live model's text sibling on the same key.

Speech stays on this computer (tandem/speech.py): no microphone audio goes into the live session.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import queue
import threading
import time

from .brain import parse_json, schema_for, system_for, tidy
from .cloud import CloudError, DeepSeek, extra_services, fits

LIVE_MODEL = "gemini-live-1"
TEXT_MODEL = "gemini-3.5-flash"          # the same key's text model, for the short side questions
FPS = 1.0                                 # Gemini Live's limit for video frames
WIDTH = 1280                              # frames are made smaller than this before they are sent
IDLE_CLOSE = 20.0                         # no step for this long: the session (and its bill) ends

LIVE_RULES = """

LIVE: you are watching the screen as a live video while you work, one frame a second, so you also see
what happened between your steps. Answer ONLY by calling the function act, with the fields of your next
action as its arguments (the same fields as the JSON form above). Do not speak."""


def act_schema(schema: dict) -> tuple[dict, str]:
    """All actions as one function: the fields of every action, and which of them each action needs."""
    props, actions, needs = {}, [], []
    for a in schema["oneOf"]:
        kinds = a["properties"]["action"]["enum"]
        actions += [k for k in kinds if k not in actions]
        needs.append(f"{'/'.join(kinds)}: {', '.join(r for r in a['required'] if r not in ('thought', 'action'))}")
        for k, v in a["properties"].items():
            if k == "action":
                continue
            if k in props and props[k] != v:
                props[k] = {k2: v2 for k2, v2 in props[k].items() if k2 == "description"} or {"description": "number or text"}
            else:
                props.setdefault(k, v)
    props = {"thought": {"type": "string"}, "action": {"type": "string", "enum": actions}, **props}
    return ({"type": "object", "properties": props, "required": ["thought", "action"]},
            "Fields each action needs (besides thought and action): " + "; ".join(dict.fromkeys(needs)) + ".")


def _key(name: str = "gemini") -> str | None:
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    for e in extra_services():
        if e["name"] == name or e.get("provider") == "gemini":
            try:
                return e["key_file"].read_text().strip()
            except OSError:
                return None
    return None


class Usage:
    """Tokens the live session reported, by kind. Gemini reports them per turn of the model."""

    def __init__(self):
        self.turns = 0
        self.prompt = self.out = self.total = 0
        self.by_kind: dict[str, int] = {}
        self.frames = 0
        self.seconds = 0.0

    def add(self, u):
        self.turns += 1
        self.prompt += u.prompt_token_count or 0
        self.out += u.response_token_count or 0
        self.total += u.total_token_count or 0
        for d in (u.prompt_tokens_details or []):
            k = "in-" + str(getattr(d.modality, "value", d.modality)).lower()
            self.by_kind[k] = self.by_kind.get(k, 0) + (d.token_count or 0)
        for d in (u.response_tokens_details or []):
            k = "out-" + str(getattr(d.modality, "value", d.modality)).lower()
            self.by_kind[k] = self.by_kind.get(k, 0) + (d.token_count or 0)

    def line(self) -> str:
        kinds = ", ".join(f"{k} {v:,}" for k, v in sorted(self.by_kind.items()))
        return (f"live session: {self.seconds:.0f} s, {self.frames} frames, {self.turns} model turns, "
                f"{self.prompt:,} tokens in, {self.out:,} out" + (f" ({kinds})" if kinds else ""))

    def as_dict(self) -> dict:
        return {"seconds": round(self.seconds, 1), "frames": self.frames, "turns": self.turns,
                "prompt_tokens": self.prompt, "out_tokens": self.out, "total_tokens": self.total, "by_kind": self.by_kind}


class LiveBrain(DeepSeek):
    """decide() goes through a Gemini Live session that watches the screen; everything else is a normal text model."""
    series = False            # one action per call keeps the stream and the steps in step
    sees = True               # it sees the video; positions still come from ELEMENTS (aims False)
    check_steers = True
    live = True
    hasty = False             # the stream shows it every change anyway

    def __init__(self, model: str | None = None, frames=None):
        try:
            from google import genai  # noqa: F401
        except ImportError as e:
            raise CloudError("live mode needs Google's SDK: pip install 'openview[live]'  (google-genai)") from e
        self._gkey = _key()
        if not self._gkey:
            raise CloudError("live mode needs a Gemini key: openview key --provider gemini   (or GEMINI_API_KEY)")
        self.live_model = model or os.environ.get("TANDEM_LIVE_MODEL", LIVE_MODEL)
        self.fps = min(FPS, float(os.environ.get("TANDEM_LIVE_FPS", FPS)))
        try:
            super().__init__("cloud")                  # side questions: the saved text services, as before
            self._side = True
        except CloudError:
            Brain_init(self)
            self._side = False
        self.sees, self.series = True, False
        self.frames = frames                           # set by the agent: () -> numpy frame for the model
        self.usage = Usage()
        self._loop = None
        self._thread = None
        self._out: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._last_use = 0.0
        self._handle = None
        self._pending = None                           # the function call the next step answers
        self._closing = threading.Event()

    def ahead(self):
        """The next step goes through the open session, not as a request of its own."""

    def notice(self) -> str:
        return (f"Live mode: while a task runs, the window in front is streamed as video (1 frame a second) to Google's "
                f"{self.live_model}, with your task, the window's text, the titles of the open windows and file names. "
                "Hidden windows are painted over in the video too. The stream ends when the task ends. "
                "Side questions go to " + (f"{self.model} at {self.who}." if self._side else f"{TEXT_MODEL} on the same key."))

    # ---- the session, in its own thread with its own event loop ----
    def _start(self):
        if self._thread and self._thread.is_alive():
            return
        self._closing.clear()
        self.usage = Usage()                           # one count per task
        self._handle = None
        self._loop = asyncio.new_event_loop()
        ready = threading.Event()
        self._thread = threading.Thread(target=self._run_loop, args=(ready,), daemon=True, name="openview-live")
        self._thread.start()
        if not ready.wait(30):
            raise CloudError("the live session did not open in 30 s")
        if getattr(self, "_err", None):
            raise CloudError(f"live session: {self._err}")

    def _run_loop(self, ready):
        asyncio.set_event_loop(self._loop)
        self._err = None
        try:
            self._loop.run_until_complete(self._session(ready))
        except Exception as e:  # noqa: BLE001
            self._err = str(e)[:300]
            ready.set()
            self._out.put(("error", self._err))

    def _config(self):
        from google.genai import types as t
        params, needs = act_schema(schema_for(self))
        act = t.FunctionDeclaration(name="act", description="Do the next step of the task. " + needs,
                                    parameters_json_schema=params)
        res = {"low": t.MediaResolution.MEDIA_RESOLUTION_LOW, "high": t.MediaResolution.MEDIA_RESOLUTION_HIGH}.get(
            os.environ.get("TANDEM_LIVE_RES", "medium"), t.MediaResolution.MEDIA_RESOLUTION_MEDIUM)
        return t.LiveConnectConfig(
            response_modalities=["AUDIO"],               # live models answer in audio only; we use their function calls
            system_instruction=system_for(self) + LIVE_RULES,
            tools=[t.Tool(function_declarations=[act])],
            media_resolution=res,
            # every step brings the whole screen as text again, so old steps are dead weight that is billed on
            # every turn: keep only the last few (measured: without this a 2.5 minute task sent 2.3M tokens)
            context_window_compression=t.ContextWindowCompressionConfig(
                trigger_tokens=int(os.environ.get("TANDEM_LIVE_KEEP", 24000)),
                sliding_window=t.SlidingWindow(target_tokens=int(os.environ.get("TANDEM_LIVE_KEEP", 24000)) // 2)),
            session_resumption=t.SessionResumptionConfig(handle=self._handle),
            realtime_input_config=t.RealtimeInputConfig(
                automatic_activity_detection=t.AutomaticActivityDetection(disabled=True)))

    async def _session(self, ready):
        from google import genai
        client = genai.Client(api_key=self._gkey, http_options={"api_version": "v1beta"})
        first = True
        while not self._closing.is_set():
            t0 = time.time()
            again = False
            try:
                async with client.aio.live.connect(model=self.live_model, config=self._config()) as s:
                    self._s = s
                    self._pending = None                   # a call from an earlier connection cannot be answered here
                    if first:
                        ready.set()
                        first = False
                    pump = asyncio.create_task(self._pump(s))
                    try:
                        again = await self._receive(s)
                    finally:
                        pump.cancel()
            except Exception as e:  # noqa: BLE001
                if first or self._closing.is_set() or not self._handle:
                    raise
                self._out.put(("note", f"reconnecting after: {str(e)[:120]}"))
                again = True
            finally:
                self.usage.seconds += time.time() - t0
            if not again:
                break

    async def _pump(self, s):
        """The screen, as a video: one frame per 1/fps seconds while the session is open."""
        from google.genai import types as t
        from PIL import Image
        while True:
            t1 = time.time()
            try:
                f = self.frames() if self.frames else None
            except Exception:  # noqa: BLE001
                f = None
            if f is not None:
                im = Image.fromarray(f[..., :3])
                if im.width > WIDTH:
                    im = im.resize((WIDTH, round(im.height * WIDTH / im.width)))
                b = io.BytesIO()
                im.save(b, "JPEG", quality=70)
                await s.send_realtime_input(video=t.Blob(data=b.getvalue(), mime_type="image/jpeg"))
                self.usage.frames += 1
            await asyncio.sleep(max(0.05, 1 / self.fps - (time.time() - t1)))

    async def _receive(self, s) -> bool:
        """Hand function calls to decide(); True = the server asked us to come back on a new connection."""
        while not self._closing.is_set():
            async for m in s.receive():                   # one model turn; the loop starts the next
                if m.usage_metadata:
                    self.usage.add(m.usage_metadata)
                u = m.session_resumption_update
                if u and u.resumable and u.new_handle:
                    self._handle = u.new_handle
                if m.go_away is not None:
                    return bool(self._handle)
                if m.tool_call:
                    for fc in m.tool_call.function_calls or []:
                        self._out.put(("call", fc))
                if m.server_content and m.server_content.turn_complete:
                    self._out.put(("turn", None))
        return False

    def _send(self, coro_fn):
        fut = asyncio.run_coroutine_threadsafe(coro_fn(), self._loop)
        return fut.result(30)

    def end(self):
        """The task is over: close the session, so nothing more is streamed or billed."""
        self._closing.set()
        if self._loop and self._thread and self._thread.is_alive():
            s = getattr(self, "_s", None)
            if s is not None:
                try:
                    asyncio.run_coroutine_threadsafe(s.close(), self._loop).result(10)
                except Exception:  # noqa: BLE001
                    pass
            self._thread.join(10)
        self._pending = None

    def _idle_watch(self):
        while self._thread and self._thread.is_alive():
            time.sleep(2)
            if time.time() - self._last_use > IDLE_CLOSE:
                self.end()
                return

    # ---- one step ----
    def decide(self, observation: str, image_b64: str | None = None) -> tuple[dict, float, str]:
        from google.genai import types as t
        with self._lock:
            t0 = time.time()
            self._last_use = t0
            fresh = not (self._thread and self._thread.is_alive())
            self._start()
            if fresh:
                threading.Thread(target=self._idle_watch, daemon=True).start()
            while not self._out.empty():                 # left over from a step nobody waits for any more
                self._out.get_nowait()
            text = observation + "\n\nThe video shows the screen now. Call act with your next action."
            schema = schema_for(self)
            tried = []
            for attempt in range(4):
                p = self._pending
                if p is not None:
                    self._pending = None
                    self._send(lambda p=p, text=text: self._s.send_tool_response(function_responses=[
                        t.FunctionResponse(id=p.id, name=p.name, response={"result": text})]))
                else:
                    self._send(lambda text=text: self._s.send_client_content(
                        turns=t.Content(role="user", parts=[t.Part(text=text)]), turn_complete=True))
                raw = self._wait_call(90)
                tried.append((raw or "(spoke, no call)")[:160])
                if raw is None:
                    text = "You did not call act. Call act now with your next action as JSON."
                    continue
                d = tidy(parse_json(raw))
                d.setdefault("thought", "")
                wrong = fits(d, schema)
                if not wrong:
                    self.calls.append({"t": round(time.time() - t0, 3), "prompt_tokens": None, "out_tokens": None, "live": True})
                    return d, time.time() - t0, raw
                tried[-1] += f" [{wrong}]"
                text = (f"Not done: that action has the wrong form ({wrong}). Call act again with all the fields "
                        f"this action needs; effect is one of none, sends, pays, deletes, shares, installs, settings, password, runs.")
            raise CloudError("the live model did not give a valid action: " + " | ".join(tried))

    def _wait_call(self, timeout: float) -> str | None:
        end = time.time() + timeout
        while time.time() < end:
            try:
                kind, v = self._out.get(timeout=max(0.1, end - time.time()))
            except queue.Empty:
                break
            if kind == "error":
                raise CloudError(f"live session: {v}")
            if kind == "call" and v.name == "act":
                self._pending = v
                args = v.args or {}
                return args["json"] if isinstance(args.get("json"), str) else json.dumps(dict(args))
            if kind == "turn" and self._pending is None:
                return None                               # it talked instead of acting
        if not (self._thread and self._thread.is_alive()):
            raise CloudError(f"live session closed: {getattr(self, '_err', None) or 'no reason given'}")
        raise CloudError("the live model gave no action in 90 s")


def Brain_init(self):
    """No saved text service: the side questions go to Gemini's text model on the same key."""
    from .cloud import Brain
    Brain.__init__(self, model=TEXT_MODEL)
    self.url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    self._key, self.who, self.other, self.name, self.gemini = self._gkey, "Gemini", True, "gemini", True
    self._route, self._busy, self.routes, self.switches = {"name": "gemini"}, [], [], []
    self._twins, self._ailing, self._pace = {}, {}, {}
