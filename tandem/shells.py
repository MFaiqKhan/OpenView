"""What goes on in the terminals of a window, from /proc (Linux) or ps (Mac): does a shell wait for a command, or does a program run?

The kernel knows which program of a terminal gets the keys. Only names and numbers of processes are read, never text."""
from __future__ import annotations

import os
import sys
from pathlib import Path

SHELLS = {"bash", "zsh", "fish", "sh", "dash", "ksh", "mksh", "tcsh", "csh", "nu", "xonsh", "elvish", "ash"}


def _stats() -> dict[int, tuple[str, int, int, int, int]]:
    """pid -> name, parent, process group, terminal, the group that has the terminal's keys."""
    out = {}
    if sys.platform == "darwin":
        from . import mac
        return mac.stats()
    try:
        names = os.listdir("/proc")
    except OSError:
        return out
    for d in names:
        if d.isdigit():
            try:
                left, _, right = Path(f"/proc/{d}/stat").read_text(errors="replace").rpartition(")")
                _state, parent, group, _session, tty, front = right.split()[:6]
                out[int(d)] = (left.partition("(")[2].lstrip("-"), int(parent), int(group), int(tty), int(front))
            except (OSError, ValueError):
                continue           # it ended meanwhile
    return out


def running(pid: int, stats=None) -> list[dict]:
    """One entry for each terminal (tab, pane) below this window's program: {"shell", "pid", "runs": name or None}."""
    stats = _stats() if stats is None else stats
    below, grown = {pid}, True
    while grown:
        more = {p for p, s in stats.items() if s[1] in below} - below
        below, grown = below | more, bool(more)
    mine = stats.get(pid, ("", 0, 0, 0, 0))[3]                        # the terminal the program itself was started from is not one of its own
    first: dict[int, int] = {}                                        # terminal -> its shell, the oldest process there
    for p in sorted(below - {pid}):
        name, _parent, _group, tty, _front = stats[p]
        if tty and tty != mine and name in SHELLS and tty not in first:
            first[tty] = p
    out = []
    for p in first.values():
        name, _parent, group, _tty, front = stats[p]
        runs = None if front == group else stats.get(front, ("a program",))[0]
        out.append({"shell": name, "pid": p, "runs": runs})
    return out


def waits(pid: int | None) -> bool:
    """Surely a shell waits for a command in this window: every terminal below its program stands at its prompt."""
    all_of_them = running(pid) if pid else []
    return bool(all_of_them) and all(t["runs"] is None for t in all_of_them)
