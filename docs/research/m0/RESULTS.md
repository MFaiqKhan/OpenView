# M0: does this work on this machine? (2026-12-15)

Machine: KDE Plasma / KWin 6.7.5 on Wayland, 1920×1200 screen, RTX 3060 12 GB shared with a training run and a game, 16 GB RAM, home on btrfs. Local model: `qwen3.5:4b` through Ollama.

| Question | Result |
|---|---|
| Screen video through the desktop portal | Yes. Session ready in 20.2 s including the click on Share; 1920×1200 scaled to 1280×800 at 15.3 frames/s while the screen changes |
| Pointer input through the portal | Yes. 0.7 ms per call; KWin reported the move 1.2 ms later, but for only 4 of 10 moves in that test (see the note below) |
| Window list and cursor from a KWin script | Yes. Titles, positions, active window; 202 cursor events in 3 s |
| Element positions on Wayland | Apps report positions inside their own window. Adding the window's client area from KWin gives the right screen position: clicks on Dolphin, its menus and dialogs land (21/21 checks in `tests/wayland_backend.py`) |
| Qt popup menus | Missing from the accessibility tree; caught through "showing" events, then every item has a name and a position |
| Web page text | Firefox keeps it in the Text interface of unnamed blocks; it has to be read from there |
| Reading all elements of a window | 30–100 ms. A busy Firefox once blocked the call for 15 s, so calls now time out after 0.7 s |
| Model memory | 3.96 GB of GPU memory. llama.cpp's prompt cache also took 6–8 GB of system RAM and pushed the desktop into swap; capped at 256 MB in `scripts/model-server.sh` |
| Grounding, 20 targets | Picking an element by its number 19/20; pointing at pixels 19/20 (the model answers on a 0–1000 grid). 2.1 s and 2.3 s per answer (median) |
| Speech to text on the CPU | Whisper `base.en`: 0.88 s for 4.3 s of audio, text exact. `small.en`: 2.39 s, no better here |
| Snapshots without root | Own btrfs subvolume: create, snapshot and delete work. Reflink copies work. A snapshot of `/home` itself is refused |
| Headless test desktop | Yes, two kinds: X11 (`scripts/sandbox.sh`) and Wayland with the real KDE portals (`scripts/wayland_sandbox.sh`) |

Notes
- The "4 of 10 moves" result came from a session where a person may have been using the mouse. In the private Wayland session our own moves are always recognised and foreign moves are detected (three checks in `tests/wayland_backend.py`).
- Keys sent through the portal do not trigger KWin's global shortcuts, not even Alt+F4. So the agent cannot press its own stop key, and it cannot close a window that way either.
- KDE shows its permission dialog for "whoever started the process". Tandem registers its own identity first, so the dialog names Tandem and can remember the choice.

Reproduce: `docs/research/m0/grounding.py`, `docs/research/m0/stt.py`, `docs/research/m0/kwin_probe.py`, `docs/research/m0/portal_test.py` (this one moves your pointer), `tests/wayland_backend.py`.
