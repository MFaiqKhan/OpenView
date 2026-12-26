# Shortcomings and what's coming

OpenView is a very young project. This page says plainly what it cannot do yet and what gets fixed next.
Smaller bugs, with details, are in [KNOWN_ISSUES.md](KNOWN_ISSUES.md). Want to help? Pick anything below and see
[CONTRIBUTING.md](CONTRIBUTING.md).

## What it cannot do well yet

**Speed**
- One step takes about 1–3 s with a fast cloud model and 3–5 s with the local model. A person is faster at most
  single clicks. Fast games only work through the built-in local players (Tetris-like games), not through the model.
- Live mode (Gemini Live) sees **1 frame a second**, the most that API accepts. Skydive streams continuous video.

**Seeing**
- Most tests used a free model that sees **one still picture per step**. Tasks that need judging pictures
  ("the slides that show people") fail with a text-only model.
- Things outside the visible part of a long list sometimes need a scroll first.
- On Windows only the main screen is seen when several screens are connected. On KDE all of them are, tested with virtual monitors only.

**Platforms**
- **Linux:** tested on KDE Plasma 6 Wayland. GNOME, X11 desktops and other distributions are barely tested.
- **Windows:** the desktop test passes on a real Windows machine in CI, but no full tasks with a model have run on
  real Windows yet. Edge drop-downs do not list their choices in advance (choosing still works).
- **macOS:** in development, not used by anybody yet ([KNOWN_ISSUES.md](KNOWN_ISSUES.md#macos)).

**Privacy**
- With a cloud model, screenshots and screen text go to that provider. Hidden windows are blacked out first, but
  what is on the visible window is sent. Only the local model keeps everything on your PC.
- The session log keeps what you said to OpenView. Of talk that was not meant for it, only the number of words is kept.

**Safety**
- Asking before risky steps is good but not perfect: in our approval test with the free model (on the half of the cases we tuned on) it asked about
  61 of 69 risky steps (88%) and needlessly about 5 of 61 harmless ones.
- It has not been tested against attacks while logged in to your own browser.
- A plain "Confirm" is asked about when the page shows a saved card and a price, not when it hides them.

**Phone link**
- Tested with a simulated phone (Chrome at phone size), not yet on a real phone.
- Unlock from the phone works only on Linux, only while you are logged in (locked screen), and only on your own
  network. It cannot log you in after a restart or a log-out. Windows does not let any app unlock it, so on Windows
  the phone can lock the PC and keep it awake, not unlock it.

**Voice**
- Talking over OpenView needs PipeWire's echo cancellation (`--echo-cancel load`), and it was measured with
  synthetic sound only. Without it, and on Windows, the microphone is muted while OpenView speaks.
- With a TV as loud as you, OpenView misses about half of the calls. Listening knows English only.

## Coming next

1. **Fewer steps.** A step is fast now; most of a task's time is the number of steps. Repeat what worked before without asking
   the model again, and do more of the common jobs in one step.
2. **Zero-retention mode.** One switch that uses only providers with zero data retention (or the local model),
   stops writing screenshots and speech to the session log, and wipes the session folder when the task ends.
3. **Better local model.** A bigger local model that sees pictures, so private work never needs the cloud.
4. **Real Windows runs.** The same task sets as Linux on a Windows PC, with numbers in the README.
5. **More live-video models.** OpenAI's live model (video over WebRTC) next to Gemini Live.
6. **Phone on a real phone.** Test the phone link on Android and iPhone, and add Wake-on-LAN for a sleeping PC.
7. **GNOME and X11.** Run the Linux task sets there and fix what breaks.
8. **Barge-in in a real room.** Measure talking over OpenView with real microphones and speakers, and bring it to
   Windows.
9. **A new set of tasks nobody here has seen.** All 361 OSWorld tasks have been run now, so they can no longer show whether a fix
   really helps. Somebody who does not know the code should write new ones.
10. **macOS.** The code is there and passes its desktop tests on GitHub's Macs. Next: somebody using it on their own Mac, with a model.

## Later

- Teach by showing: do a task once, OpenView repeats it.
- Several screens on Windows.
- A plugin system for app-specific skills.

Ideas and bug reports are welcome as GitHub issues.
