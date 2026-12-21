"""Dry run: OpenView plans on the real screen and shows where it would act, and nothing reaches the computer.

The agent does not carry out its steps in a dry run (agent.py writes each one down instead). These wrappers are the
second wall behind that: reading the screen goes through to the real backend, while every input (pointer, keys,
typing, bringing windows forward or closing them) and every program start is written down and never sent.
"""
from __future__ import annotations

import time

# Backend methods that change something on the screen or in a program. Everything else only reads.
INPUT = frozenset({"move", "button", "click", "scroll", "move_by", "key_hold", "keycode", "key", "type_text", "type_by_code",
                   "drag", "focus_window", "close_window", "place_windows"})


class DryRunBackend:
    """The real backend for reading, a notebook for everything that would act."""

    def __init__(self, real, held: list | None = None):
        object.__setattr__(self, "_real", real)
        object.__setattr__(self, "held", held if held is not None else [])

    def __getattr__(self, name):
        if name in INPUT:
            def hold(*args, **kw):
                self.held.append({"t": round(time.time(), 3), "call": name, "args": [a for a in args if not callable(a)],
                                  **({"kw": {k: v for k, v in kw.items() if not callable(v)}} if kw else {})})
                if name == "type_text":
                    return len(args[0]) if args else 0     # as if all of it had been typed
                return None
            return hold
        return getattr(self._real, name)

    def __setattr__(self, name, value):
        if name in ("_real", "held"):
            object.__setattr__(self, name, value)
        else:
            setattr(self._real, name, value)       # on_stop, on_key and the like belong to the real one


class DryRunLauncher:
    """Programs are not started in a dry run; the start is written down."""

    def __init__(self, real, held: list | None = None):
        object.__setattr__(self, "_real", real)
        object.__setattr__(self, "held", held if held is not None else [])

    def __call__(self, app: str, *args, **kw):
        self.held.append({"t": round(time.time(), 3), "call": "open", "args": [app, *args]})
        return None

    def __getattr__(self, name):
        return getattr(self._real, name)

    def __setattr__(self, name, value):
        if name in ("_real", "held"):
            object.__setattr__(self, name, value)
        else:
            setattr(self._real, name, value)
