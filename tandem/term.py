"""Typing tasks in the same terminal that OpenView writes to: its lines go above what the user is typing."""
from __future__ import annotations

import atexit
import sys
import threading

PROMPT = "> "


class Typed:
    def __init__(self):
        self.lock, self.asking, self.rl = threading.Lock(), False, None
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            return
        try:
            import readline
            import termios
        except ImportError:   # Windows
            return
        self.rl = readline
        fd, was = sys.stdin.fileno(), termios.tcgetattr(sys.stdin.fileno())
        atexit.register(lambda: termios.tcsetattr(fd, termios.TCSADRAIN, was))   # Ctrl+C in the middle of a line

    def __iter__(self):
        if self.rl is None:
            yield from sys.stdin
            return
        while True:
            self.asking = True
            try:
                line = input(PROMPT)
            except EOFError:
                return
            finally:
                self.asking = False
            yield line

    def log(self, text: str):
        with self.lock:
            if self.rl is not None and self.asking:
                sys.stdout.write(f"\r\x1b[K{text}\n{PROMPT}{self.rl.get_line_buffer()}")
                sys.stdout.flush()
            else:
                print(text, flush=True)
