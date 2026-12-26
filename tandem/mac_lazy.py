"""One at a time, please: pyobjc finds each function of macOS when it is used for the first time, and it is not made for two threads
that use the same one for the first time at the same moment. The second one gets a KeyError (seen on GitHub's Mac, 26 December 2026)."""
from __future__ import annotations

import sys
import threading

LOCK = threading.RLock()         # one for all: a module asks the ones it is made of


def guard(modules=None) -> int:
    """All modules of macOS that are loaded by now. Call it after importing one. How many were not guarded before."""
    n = 0
    with LOCK:
        for m in list(sys.modules.values()) if modules is None else modules:
            f = getattr(m, "__dict__", {}).get("__getattr__")
            if getattr(f, "__module__", None) == "objc._lazyimport":
                m.__dict__["__getattr__"] = _one_at_a_time(m.__dict__, f)
                n += 1
    return n


def _one_at_a_time(known: dict, find):
    def __getattr__(name):
        with LOCK:
            return known[name] if name in known else find(name)      # another thread may have found it while this one waited
    return __getattr__
