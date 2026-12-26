"""Two threads use a function of macOS for the first time at the same moment: tandem/mac_lazy.py. Without a Mac, with a module that finds
its functions the way pyobjc does."""
import threading
import time
import types

from tandem import mac_lazy


def module():
    m, funcs = types.ModuleType("Fake"), {"Get": 7}

    def __getattr__(name):
        if name not in funcs:
            raise AttributeError(name)
        found = funcs[name]
        time.sleep(0.02)
        funcs.pop(name)
        m.__dict__[name] = found
        return found
    __getattr__.__module__ = "objc._lazyimport"
    m.__getattr__ = __getattr__
    return m


def ask(m):
    said, go = [], threading.Barrier(4)

    def one():
        go.wait()
        try:
            said.append(m.Get)
        except KeyError as e:
            said.append(repr(e))
    ts = [threading.Thread(target=one) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return said


def test_two_threads_ask_for_the_same_function():
    assert ask(module()) != [7] * 4             # so it fails without the guard
    m = module()
    assert mac_lazy.guard([m]) == 1 and mac_lazy.guard([m]) == 0
    assert ask(m) == [7] * 4
    try:
        m.Nothing
    except AttributeError:
        return
    raise AssertionError("what is not there must still be an AttributeError")
