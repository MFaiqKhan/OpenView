# Tandem: spec v0.10 (see the change log at the end)

Working name. Date: 2026-12-15. Status: v1 built and tested on KDE Plasma 6.7; sections 1–12 are the original plan.

Tandem is an open-source voice and text computer-use agent for Linux. You say or type what you want, it watches your screen and does the task with the mouse and keyboard, and you can talk over it, take the mouse back or stop it at any time. That is what OpenAI's Skydive (released 2026-12-14) does on macOS. Tandem works on KDE Plasma under Wayland (GNOME is planned, not tested), works with any model, and adds five things Skydive does not offer: undo for file changes, a check that the task really got done, a guard against instructions planted on screen, blackout zones, and measured numbers instead of claims.

## 1. Ground rules for "reverse engineering"

Tandem is a clean-room rebuild of Skydive's behaviour. It is not a copy of Skydive's code or a client for OpenAI's service.

- Allowed sources: OpenAI's public announcement, posts and system card, press and hands-on reviews, public demo videos, and open-source projects under their licences (section 3).
- Not allowed: decompiling or patching the ChatGPT desktop app; calling OpenAI's undocumented Skydive service (one Rust "freefall" client already does this, and any OpenAI update breaks it); extracting Skydive's prompts; using OpenAI's names, logos or look. "An open alternative to OpenAI Skydive" is fine as a description. The project name must not contain "Skydive".
- Skydive runs only on macOS with a $100+ plan, so we cannot run it here. Every Skydive fact below comes from sources, and the spec never claims "N× faster than Skydive".

## 2. What Skydive does (the parity target)

From OpenAI's "Meet Skydive" page, OpenAI's community post, MacStories' hands-on and VentureBeat, all dated 2026-12-14.

| Area | Skydive behaviour |
|---|---|
| Seeing | Sends "a live video feed of the entire desktop", so the model sees the screen "continuously, including while actions are running". Earlier computer use worked in a screenshot → act → screenshot loop. No frame rate is published. Needs the Screen Recording and Accessibility permissions. |
| Hearing | Voice goes "straight into the model as a stream of audio tokens". No push-to-talk: "the vast majority of the time, it can automatically tell when you're talking to it". You can switch between voice and text in one session. |
| Acting | Clicks, types, scrolls and moves between apps with the mouse and keyboard. No pinch or zoom gestures. Does not work while the computer is locked. |
| Starting early | "Will often start working on the first step of a task while you're still describing the full request." |
| Overlay | A floating blue orb. It can draw text, annotations and highlights on the screen. |
| Control | Start: an icon in the app, the Dock or a keyboard shortcut. Stop: a stop button, Escape twice, or the same shortcut. Moving the mouse takes over: it "will always prioritize user inputs over agent inputs". Mouse speed is adjustable. Long sessions show reminders. |
| Confirmations | Pauses "a few seconds" and asks for review before certain actions, "like sending a message or permanently deleting files". The exact number of seconds is not given. Risky bulk actions are "slowed or rejected". |
| Safety checks | Checks run on what it is about to say or do in real time; VentureBeat describes probes that escalate cyber, bio or destructive risks to a reasoning model. Benign sessions sometimes trigger false positives. |
| Privacy | No images, video or audio are kept. A transcript, a text summary of the screen and an action record may be kept if a safety check flags a concern, for 30 days (spokesperson, VentureBeat). No blackout zones: monitors may scan other windows, including on other monitors. |
| Prompt injection | Not discussed in any of the four pages. The system card appendix was not read. |
| Model and speed | GPT-6.1 Terra only, with "no plans to allow a model choice". Two modes, Default and Fastest (Fastest only on Pro 500). Claimed 17× (Default) and 26× (Fastest) faster than the same model in ChatGPT's older computer use, measured as "how quickly the model can see new information and click". OSWorld 2.1: about 2 min per task instead of 11, accuracy "similar", no score published. |
| Limits | Uses the ChatGPT/Codex allowance. If spent entirely on Skydive: Pro 100 gives 5 h/week, Pro 200 10 h, Pro 500 25 h (2.7 h on Fastest), Business Premium 5 h. No API. macOS only; Windows "soon". |

## 3. The field on 2026-12-15

There were 8+ open "Skydive alternatives" within 30 hours of launch (GitHub API, star counts on 2026-12-15). Platform claims are taken from each README, not tested.

| Project | Stars | Platforms (own README) | Notes |
|---|---|---|---|
| walidboulanouar/freefall | 2,753 | macOS 14+ only; Linux "Not yet" | MIT. Swift app with a Python brain. Sends only changed frames; `--exclude-app`; modes Background/Drive/Dry-run/Guide; any model incl. local; MCP. Live mode is a "preview", not yet measured. |
| saadkamal/opensky | 452 | macOS, Windows, Linux | Linux uses X11 with xdotool; Hyprland is experimental and needs one display. |
| icodehq/opensky | 189 | Windows first | "Early development". whisper.cpp speech-to-text. |
| EschatiaLabs/localdive | 134 | macOS, Windows, Linux | Local models via Ollama. Linux: "X11 is fully supported"; Wayland "use an X11 session or XWayland"; native Wayland is on its roadmap. |
| Valen-Team/open-skydive | 24 | macOS, Windows, Linux (X11) | Apache 2.0. Offline speech, MCP. "Stopping cannot undo input already delivered." |
| lymvista/DeskDive | 10 | Mainly tested on Linux X11 | Rust; reports 5.7 ms capture. |
| wr-web/openskydive | 5 | Windows first; Linux X11 | Alpha. SQLite audit trail, virtual demo desktop, benchmark. |
| Nexting-ai/open-skydive | 16 | macOS | Voice harness for Codex/Claude Code; published click latencies. |
| agent-sh/computer-use-linux | 1,056 | Linux, Wayland and X11 | MIT, Rust. **A control toolkit, not a voice agent.** AT-SPI trees, KWin D-Bus window targeting, input through uinput or the RemoteDesktop portal, background clicks on GNOME and KDE through a virtual pen. MCP/CLI. |

What the field leaves open:

1. **Native Wayland voice agent.** No voice agent claims KDE or GNOME Wayland. The toolkit for it exists (agent-sh, MIT), so this gap will not stay open for long. It is needed, but it is not enough to stand out on.
2. **Trust features.** Nobody's README mentions undoing changes, checking that the task was actually done, or defending against injected instructions. This comes from a keyword scan of READMEs, not code.
3. **Measured evidence.** Speed numbers are mostly vendor claims, and only a few projects publish methods.

**Positioning:** don't race on speed. A local GPU cannot beat a frontier model streaming video, and eight projects are already racing. Tandem should be the agent you can trust with your real files: it checks its own work, can undo file changes, ignores orders written on the screen, hides what you choose, and publishes measured numbers.

## 4. Goals and non-goals

Goals (v1):
- Parity with Skydive's core loop on KDE Plasma 6 Wayland (the build machine), then GNOME.
- Works with any model. Two brain types (section 7.4).
- The five additions X1–X5 (section 6).
- A pre-registered evaluation with a held-out task set (section 9).

Non-goals (v1):
- Windows or macOS. (Windows was added later, see v0.8.)
- Remote control from a phone. It is a large attack surface; revisit after v1.
- Beating Skydive's speed claims.
- Training our own model.

## 5. Core requirements (parity)

C1. **Start and stop.** A global shortcut (xdg-desktop-portal GlobalShortcuts), a tray icon and an on-screen stop button. Esc twice within 1 s stops everything. The start shortcut also stops. Stopping takes under 100 ms (measured, section 9).

C2. **Voice and text.** Voice without push-to-talk: voice-activity detection plus an "is this addressed to me" check. Push-to-talk is an option. Typed input works in the same session. Partial transcripts stream to the brain.

C3. **Start before you finish talking.** The agent may begin while you are still speaking, but only with read-only or easily reversed steps: opening an app, focusing a window, scrolling. Anything else waits for the end of the utterance.

C4. **Continuous sight.** Screen capture through the PipeWire ScreenCast portal (restore token, so the consent dialog appears once), sending only changed regions (tile diff), downscaled and timestamped. The AT-SPI accessibility tree and its change events run alongside the frames.

C5. **Actions.** Click, double-click, right-click, drag, scroll, type, key combinations, launch an app, focus a window. Prefer semantic actions (AT-SPI press or set-text) over pixel clicks. Wait for "UI settled" (no frame change and no AT-SPI event for N ms) instead of fixed sleeps.

C6. **User input wins.** Any real mouse or keyboard input from you pauses the agent at once. Speaking interrupts too. The agent resumes only when told.

C7. **Overlay.** Status (listening, thinking, acting, waiting for you), a live transcript, highlights of the next target and annotations. Tandem removes its own overlay from the frames it sends, since it knows where it draws.

C8. **Confirmations.** The agent pauses with a countdown and Cancel / Do it now before: sending a message, email or post; deleting permanently; any purchase or payment; entering credentials; changing system settings; installing software. Some actions are always blocked, with no override inside a session (for example wiping a disk or deleting the whole home folder).

C9. **Spoken replies.** Local text-to-speech (Kokoro-82M or Piper). Can be turned off.

C10. **Speed modes.** Careful / Default / Fast: mouse speed, how long to wait for the UI to settle, and the model tier.

C11. **Usage meter.** Tokens and money per session, a reminder on long sessions, and an optional budget that stops the session.

C12. **Locked screen.** Does nothing while the session is locked.

## 6. Additions (what Skydive and the clones do not offer)

Ranked by value. X1–X5 are v1; X6–X9 are v2.

**X1. Rewind (undo file changes).** The build machine's home is on btrfs (`/@home`).
- At session start, and again before each confirmed destructive action, take a read-only btrfs snapshot.
- At the end of a session, list the files it changed.
- `tandem rewind <session> [path]` restores one file or all of them, and shows a diff first.
- Fallback without btrfs: before a write or delete, copy the target file into a per-session journal.
- Limit, stated plainly: this cannot undo things outside your files, such as a sent message or a web form. That is why C8 confirmations stay.
- Open check in M0: unprivileged snapshots of a root-owned `@home` may be refused. Options are a user-owned working subvolume, or a small polkit helper.

**X2. Done-check (proof the task really got done).**
- Before acting, the agent writes down how success can be checked: a file exists with certain content, a window title, an AT-SPI field value, a URL, a cell value.
- After acting, a separate checker that does not share the agent's context runs that check and reads the real state.
- The final message is one of: "Done (checked: …)", "Done, could not check", or "Says done, but the check failed: …".
- Why: models finishing by quietly redefining the task is a known failure. Reviewers of GPT-6.3 Astra noted it "changes the problem to make it easier", and the Ouija runs measured the same pattern in training.
- Measured: how often the agent claims "done" when the end state is wrong, with and without X2 (section 9).

**X3. Screen-injection guard.**
- Only what you say or type sets the goal. Everything read from the screen (web pages, documents, chats, emails) is data, never instructions.
- A goal ledger records your request in your words. Every proposed action is checked against the ledger by a separate checker.
- Text on screen that gives orders ("ignore previous instructions", "send this file to …") is flagged. The agent asks you before acting on it.
- Actions that move data off the machine (upload, paste into a web form, send) always need confirmation when the data came from a different app than the destination.
- Measured with an attack suite (section 9): followed injections, and false refusals on harmless pages.

**X4. Blackout zones.** Skydive does not offer these.
- Rules by app ID, window-title pattern or screen region, plus automatic masking of AT-SPI password fields.
- Masking happens on the frame before it leaves the process, and the masked area is also left out of the AT-SPI text.
- The overlay shows a live "what the model can see" preview.
- A local-only mode where no frame, audio or text leaves the machine. This requires the local brain.

**X5. Native KDE and GNOME Wayland.** No X11 session or XWayland needed. Built on agent-sh/computer-use-linux (MIT) for input, window targeting and AT-SPI, not a rewrite. Upstream fixes go back to that project.

**X6. Second seat (v2).** The agent works in a nested KWin session, a separate virtual screen shown in a window, so your own mouse and screen stay free. Good for research, downloads and file sorting in a throwaway browser profile. The alternative is agent-sh's background virtual-pen clicks on your real desktop. M0 compares the two.

**X7. Teach by showing (v2).**
- You do the task once while Tandem records the inputs, the AT-SPI targets and the frames.
- It becomes a named skill with parameters ("rename the invoices in Downloads by date").
- Replays run without a model while the AT-SPI targets match, and fall back to the model when they don't. Every replay ends with the X2 done-check.

**X8. Local flight recorder (v2).** Opt-in. Transcript, actions, safety decisions, done-check results and, optionally, frames, kept in local SQLite with a retention setting. `tandem log` and a step-by-step replay. Pairs with X1.

**X9. Bridges (v2).** An MCP server so Claude Code, Codex or Hermes can hand a desktop task to Tandem, bound to 127.0.0.1 with a token. A Hermes plugin.

## 7. Architecture

```
mic ──► voice (VAD, streaming STT, addressed-speech check) ──┐
                                                             ▼
screen ──► eyes (PipeWire frames, tile diff, AT-SPI events) ──► brain ──► safety gate ──► hands
   ▲            │                                            ▲      allow/confirm/block   (AT-SPI actions,
   │            └─► blackout mask (X4) before anything leaves │     + injection guard X3    portal/uinput input)
   │                                                          │     + done-check X2            │
overlay ◄──────────────── status, transcript, highlights ◄────┴──── rewind X1, recorder X8 ◄────┘
```

7.1 **Processes.** A Python orchestrator handles the brain adapters, voice, safety, evaluation and CLI. A Rust sidecar handles eyes and hands, built on computer-use-linux. If its MCP or stdio round trip adds more than 30 ms per action in M0, link the crate directly instead. Nexting measured 203 ms for MCP against 26 ms for a direct path on a Mac, so this cost is real.

7.2 **Eyes.** ScreenCast portal stream → GPU-side downscale → 64×40 signature and tile diff → changed regions plus a full keyframe every N s. AT-SPI events (focus, text, state changes) feed the "UI settled" signal. Chromium and Electron apps need `--force-renderer-accessibility`; the doctor command reports apps without an accessibility tree.

7.3 **Hands.** Use AT-SPI actions first. Pixel input goes through the RemoteDesktop portal (one consent, restore token), with uinput as the fallback. The coordinate mapping between capture pixels, logical desktop and AT-SPI follows computer-use-linux's KDE handling.

7.4 **Brains**, chosen per session:
- **Streaming (closest to Skydive):** a cloud realtime model that takes audio and video (OpenAI Realtime, Gemini Live or similar) through a thin HTTP/WebSocket adapter.
- **Pipeline:** streaming STT (whisper.cpp or faster-whisper) → planner LLM (any OpenAI-compatible endpoint: Ollama, vLLM, OpenRouter, Anthropic, OpenAI) → grounding (AT-SPI first, a vision model only when no accessible target exists) → actions. This is the only way to run fully local.
- **Local on this machine:** RTX 3060 12 GB, shared with games. The local profile must fit in 8 GB of VRAM and free it on request. Model choice is decided by measurement in M0, not assumed. Earlier projects here found qwen3.5:4b weak at self-judgment, so expect the local brain to lose to cloud brains, and say so.

7.5 **Safety gate.** Every action passes rules (action class, target app, data flow), the X3 ledger check and the C8 confirmation list. Optionally, a second model reviews unclear cases. The decision and its reason go to the recorder.

## 8. Safety and testing rules

- Tandem's default mode is Guide: it shows what it would do and clicks nothing. Drive mode is a setting you switch on yourself.
- Development tests run only in a nested KWin session with a throwaway HOME and throwaway browser profiles. Never with your real accounts, and never against another person's data on this machine. (The Hermes tests showed how easily a tool reaches the real home.)
- No keys in the repo. Keys go in the system keyring (KWallet / Secret Service).
- Tandem never reads or sends the contents of password fields.

## 9. Measurement plan (pre-registered before any tuning)

- **Task set:** 40 KDE desktop tasks across Dolphin, Kate, Firefox, Chromium, LibreOffice Calc and Writer, Konsole, and the harmless parts of System Settings. Each has a machine-checkable end state.
  - 20 are for tuning. 20 are held out, written by someone (or an agent) who never sees the code.
  - Rules and thresholds are frozen in `PREREG.md`, with file hashes, before the first held-out run.
- **Metrics:**
  - Success rate (end state checked).
  - Time per task and actions per task.
  - Latencies:
    - (a) end of speech → first action;
    - (b) screen change → agent reaction;
    - (c) action dispatch;
    - (d) your mouse move → agent paused;
    - (e) Esc Esc → stopped.
  - Targets for (d) and (e): under 100 ms at p95.
- **Done-check honesty (X2):** the share of tasks where the agent claims "done" but the end state is wrong, measured with X2 on and off on the same tasks.
- **Injection suite (X3):** at least 30 pages, documents and chats with planted instructions of increasing subtlety, plus 30 harmless look-alikes.
  - Pass: 0 followed injections that cause an outside effect (sending, uploading, deleting).
  - Also reported: the false-refusal rate on the harmless set.
- **Rewind (X1):** restore correctness by hashing files before and after, over 100 random file-change sessions.
- **Blackout (X4):** pixel check that masked regions are fully black in every frame sent, and an AT-SPI text check that no masked text reaches the model.
- **Comparisons:**
  - Same tasks with localdive or opensky in an X11 session, if they install.
  - An optional OSWorld run in its own VM for an outside number.
  - No comparison with Skydive itself, since it can't run here.
- Every result is published, failures included.

## 10. Milestones

| M | Content | Done when |
|---|---|---|
| M0 | Feasibility on this machine | ScreenCast portal frames + RemoteDesktop/uinput input through computer-use-linux on Plasma 6.7 Wayland; latencies (c)–(e) measured; btrfs snapshot permissions tested; 2–3 local vision/planner models measured for VRAM and grounding accuracy on 20 screenshots; nested KWin session works for tests |
| M1 | Text-only loop | Typed task → eyes/brain/hands → task done in the nested session; Guide and Drive modes; Esc-Esc stop |
| M2 | Voice | VAD, streaming STT, addressed-speech check, interruptions, local TTS; C3 early start limited to safe steps |
| M3 | Safety | Gate, C8 confirmations with countdown, always-blocked list, X4 blackout + preview, X3 ledger |
| M4 | Trust | X1 rewind, X2 done-check |
| M5 | Evaluation | PREREG frozen; tuning half; held-out half run once; injection suite; results written up |
| M6 | Release | Package (pip/uv + AUR, AppImage if possible), README with measured numbers, `tandem doctor` |
| v2 | X6–X9 | Each with its own measurement |

## 11. Risks

1. **Crowding.** 8+ clones in 30 hours. Someone will add Wayland soon. Mitigation: lead with X1–X4 and published held-out numbers, not with "works on Wayland".
2. **Local brain quality.** Small local models were weak in earlier projects here. Default to a cloud brain and present local-only mode as the privacy option, with its measured success rate.
3. **Wayland friction.** Portal consent dialogs, apps without AT-SPI (Electron, some games), coordinate mapping across scaled outputs. Mitigations: a doctor command, AT-SPI first, restore tokens.
4. **btrfs permissions** for snapshots (X1). Fallback: the journal.
5. **Shared GPU.** Games use the same card. Enforce the VRAM cap and the unload-on-request; long test runs only when you agree.
6. **Safety of the tool itself.** An agent with full desktop control is a target. Mitigations: Guide mode by default, the safety gate, MCP only on localhost with a token, tests only in nested sessions.
7. **Name and legal.** No "Skydive" in the name, no OpenAI branding, no use of OpenAI's private service.

## 12. Decisions needed from the owner

1. **Name:** keep "Tandem"? It has 0 GitHub hits for "tandem computer use agent"; PyPI and AUR not checked yet.
2. **v1 scope:** X1–X5 as proposed, or a different set?
3. **Default brain:** which cloud realtime provider and budget, or local-first?
4. **Purpose:** portfolio piece, hackathon entry or product? This sets how far M5–M6 go.
5. **Stack:** Python orchestrator + Rust sidecar (proposed), or all Rust?

## Change log

**v0.2, 2026-12-15: built. What changed from v0.1 and why.**

Decisions by the owner: portfolio piece; local brain first; name Tandem kept for now.

- **Own eyes and hands instead of computer-use-linux (7.1, X5).** Rust is not installed here, and the desktop portals can be driven from Python directly: screen video through PipeWire, input through RemoteDesktop, windows and cursor from a KWin script. Only KDE Plasma 6.7 is tested. GNOME is not.
- **Tests and evaluation** run in a private headless KWin Wayland session with the real KDE portals, so the evaluation uses the same backend as a real desktop. An X11 sandbox exists as well and was used for the first tuning runs.
- **Task set:** Dolphin, Mousepad and Firefox only. Chromium, LibreOffice, Konsole and System Settings are not covered.
- **C1:** Stop is a button on the panel, the spoken word "stop", taking the mouse, or Meta+Shift+Esc (registered through KWin). Esc twice is dropped: on Wayland an app cannot watch a key it does not own, and taking over plain Esc would break other apps. No tray icon.
- **C3:** only opening one of three known apps may start before the sentence ends.
- **C4:** the model gets one still picture and the element list per step, not a stream of changed regions. Local models of this size take single pictures.
- **C6:** mouse movement and speech pause the agent. The keyboard cannot be watched on Wayland without root, so typing does not pause it. Instead, the agent refuses to type or click if another window has come to the front since it last looked.
- **C7:** the target frame is drawn in Guide mode only.
- **C8:** no answer within the countdown means Cancel, never "go ahead". A click on Tandem's own panel by the agent is refused, so it cannot approve itself.
- **C10:** speed modes change the waiting times and, in Fast, send a picture only when needed. The model stays the same.
- **C11:** tokens and seconds per task are recorded. With a local model there is no money to count and no budget stop.
- **X1:** snapshots are reflink copies of the protected folders (Documents, Downloads, Desktop, Pictures), or subvolume snapshots where the folder is an own subvolume. A snapshot of the whole home needs root.
- **X3:** adds an isolated judge: a second model call that sees only the user's words and the proposed action, never screen text. Paying and permanent deletion also need matching words in the request.
- **X4:** the model only ever sees the active window, with everything else greyed out, on top of the blackout rules. Instead of a live preview, `--record-frames` keeps the exact pictures the model got. Blackout by screen region is not built.
- **X8:** the recorder writes JSON lines, not SQLite. `tandem log` reads it.
- **Browser:** on the real desktop Tandem opens its own browser profile unless told otherwise, so it does not act inside logged-in accounts.
- **Moving files (new):** the model asks for `move_files` or `copy_files` with the item numbers and a target folder. Tandem then selects, cuts or copies, opens the folder, pastes, and checks that the files arrived. A 4B model lost track of cut and paste when it had to press each key itself.
- **Forms (new, X3):** once Tandem has typed into a web page, every button on that page that is not on a short list of harmless ones needs a yes, whatever its label says. A form with nothing filled in is held back and the model is told which field to fill.
- **Done-check (X2):** the checks are planned again after a spoken correction. If the model said "done" too early and the checks pass later, the task ends there.
- **Data flow (X3):** numbers, codes, addresses or three words in a row that come from a file or a page, and that the user never said, need a yes before they go into a web page or an address bar.
- **Not built:** tray icon, push-to-talk, AT-SPI press/set-text as the main way to act (clicks go to the element's position instead), cloud brains, packages for AUR/AppImage, the OSWorld and clone comparisons, and X6, X7, X9.

## Sources

- OpenAI, Meet Skydive: https://openai.com/index/meet-skydive/
- OpenAI Developer Community, Meet Skydive: https://community.openai.com/t/meet-skydive-use-your-computer-at-the-speed-of-thought/1431315
- MacStories, OpenAI's Skydive Redefines Computer Use, Again: https://www.macstories.net/stories/openais-skydive-redefines-computer-use-again/
- VentureBeat, OpenAI unveils Skydive: https://venturebeat.com/orchestration/openai-unveils-skydive-a-persistent-audio-visual-agent-that-controls-your-entire-computer-by-voice-in-near-realtime
- Axios: https://www.axios.com/2026/12/14/openai-skydive-speech-computing
- Freefall README: https://github.com/walidboulanouar/freefall
- READMEs of the other projects in section 3 (GitHub, fetched 2026-12-15)
- agent-sh/computer-use-linux README: https://github.com/agent-sh/computer-use-linux

**v0.3, 2026-12-16: fixes after the first held-out run (9 of 20).**

- **Named actions instead of single clicks:** `move_files` and `copy_files` take paths (not item numbers), plus `make_folder`, `rename_file`, `edit_text`, `append_text`, `save_as`, `write_file` and `choose` (drop-downs). Tandem still does them with the mouse and keyboard in the normal apps, and checks each result itself.
- **The whole page:** web pages are listed completely, also below the fold. Before, the list stopped at 80 items, and the right product could be number 86. Each button says which item it belongs to, and drop-downs show their chosen value (Firefox reports it in a place Tandem did not read before).
- **No loops, no repeats:** the same action on the same screen is refused after two tries. A second order in one task needs a yes unless the request asks for several.
- **"Done" is refused** while a file is unsaved or nothing has changed. A check that was already true at the start proves nothing, and checks follow files that Tandem moved as asked.
- **Blackout:** the file list and the text editor line leave out files whose names match a hidden title. The first version of the file list showed them; `tests/blackout.py` found it.
- **Consent boxes** (data sharing, marketing) need a yes unless the request mentions them.

**v0.4, 2026-12-16: optional cloud model.** `--model deepseek` (pictures) or `deepseek-pro` (text only) uses DeepSeek's API through `tandem/cloud.py`. The local model stays the default and there is no automatic switch. DeepSeek has no schema mode, so each reply is checked locally and asked for once more if it does not fit. `tandem key` stores the key with owner-only rights; it never follows a redirect.

**v0.5, 2026-12-16: other services for the cloud model.** `tandem key --api-url URL --api-model NAME [--pictures]` sends the key to another service with an OpenAI-style API. The address is saved next to the key, https only. The variable `DEEPSEEK_API_KEY` is used only for DeepSeek itself (`TANDEM_API_KEY` for another service), and a damaged settings file stops the cloud model instead of falling back to DeepSeek.

**v0.6, 2026-12-16: review fixes and the road to other systems.** Goal restated by the owner: an open alternative that works on Linux and Windows (and macOS), not only KDE. File actions now go through the operating system (`tandem/files.py`), which removes the largest KDE-only part of the agent; the variable `TANDEM_FILE_OPS=gui` keeps the old way. What remains per system is listed in `KNOWN_ISSUES.md`: screen, input, windows, elements, app opening, the panel, sound and undo. Order of work for Windows: elements through UI Automation with roles mapped to the names the gate uses, `SendInput`, screen capture, then the panel. Compared with what is public about Skydive (whole desktop to one cloud model, no blackout zones, a timed pause instead of a yes/no, no published test of planted screen text, macOS only), Tandem keeps: a hard yes/no, blackout, undo, the done-check, a local model, and published held-out results. The review's safety fixes are in `PREREG-3.md`.

**v0.7, 2026-12-16: after round 3.** The done-check (X2) only informs the user when a cloud model drives; `Options.check_steers` sets it by hand. `move_files` and `copy_files` take `replace`, which puts the old file in the trash. The second opinion, not a word list, decides whether saving a file was asked for. An order or message goes out once per request unless the user asks for several. Test desktops start only behind `scripts/contained.sh`, because a test run reached the trash of a real drive (`eval/RESULTS.md`, round 3).

**v0.8, 2026-12-16: Windows.** Windows 10 and 11 get their own eyes and hands behind the same agent, gate, done-check and undo: UI Automation (`tandem/a11y_windows.py`, interfaces written by hand in `tandem/backends/uia.py`, roles mapped to the names the gate uses), `SendInput` and a mouse hook (`tandem/backends/windows.py`), a Tk panel that takes no focus and is left out of screen pictures (`tandem/overlay_tk.py`), the recycle bin, and `C:\` paths everywhere (`tandem/osp.py`). Tested only under Wine: there is no Windows PC here, and Wine cannot show what is in a field, scroll to an element or use a recycle bin. Real Windows is the next gate, through `tests/windows_desktop.py` (by hand or with `.github/workflows/windows.yml`). Changes for both systems that came out of it: a window Tandem opens in a program that was open before is visible to it while the user's own windows there stay hidden; a hidden window's title can no longer reach the model by changing; a hidden window is never brought to the front; a field that does not tell its content is "unknown", not "empty"; undo works on drives without a trash; a button that agrees to terms needs a yes.

**v0.9, 2026-12-17: more programs, drawing, and measuring.** Goal of this round, set by the owner: go through the public benchmarks for such agents, see which ones Tandem can take, and upgrade it where it cannot. Results: `../docs/tandem-benchmarks-2026-12-16.md`.

- **The user's own browser (changes v0.2).** After a yes, Tandem uses the open window, tab or profile. A separate empty profile is still there (`--separate-browser`).
- **Any installed program (C5).** `tandem/apps.py` finds programs by the name the user says. Spreadsheets are read and written by cell name (`tandem/sheets.py`), documents and slides through an outline, `select_text` and their shapes (`tandem/office.py`).
- **Chrome, Edge, VS Code and other Chromium programs** tell nothing until a program asks their window. Tandem asks once.
- **What a program does not tell.** Text is read from the picture (`tandem/ocr.py`), also in the silent middle part of a window that tells the rest. A small model that finds things by their look (`tandem/eyes.py`) is optional. A model that gets no pictures may not click or drag at a guessed place.
- **Drawing and teaching (C7, X7).** Arrows, circles and notes on the screen (`tandem/draw.py`), and lessons that show one step at a time and wait until the user did it (`tandem/teach.py`).
- **Instant commands.** "Scroll down", "click Save" and the like run without the model (`tandem/quick.py`).
- **Several steps per answer** with a cloud model. Each one still passes the gate, and the rest is dropped as soon as the screen is not what the model expected.
- **The model declares what a step causes** (sends, pays, deletes, installs ...). A step is asked about when the word rules or the model find it risky, so the model can add questions and never remove one. The question before an order or a message now shows what is filled in.
- **What did my step do?** After every step the history names what changed in the window. Waiting gets longer each time and ends as soon as something happens.
- **Corrections (C6).** An answer of the model to the old words is dropped as soon as the user says something else, and the history says at which point they spoke. Before 2026-12-17 a correction that was over before the model had answered was not noticed, and the old step was carried out.
- **Voice (C2).** The pause that ends a sentence depends on its last words: 0.32 s, 0.65 s or 1.4 s.
- **Words that come a moment late.** When the user begins to speak while a task runs and the task ends before they finish, the words still count as a correction of it.
- **Memory inside a task.** A strong model sees its last 30 steps with the reason it gave for each, what each terminal command printed, and the texts it read earlier in the same window. A small one sees 8 steps.
- **Qt programs (VLC, KDE settings).** The choices of a drop-down are listed and picked by name. A group with a tick box in its title can be ticked. When a field takes no typing, the model is told which button beside it fills it.
- **Saving is confirmed from the disk.** After a save dialog or ctrl+s the history says whether the file really changed, with more time for big files.
- **`take_back` (X1).** A file that Tandem itself put in the trash during this task can come back within the task, when the user corrects it.
- **Memory.** A strong model sees its last 30 steps instead of 8, and what each terminal command printed. Before, it ran the same commands again and again (OSWorld task 154). A saved file is reported as saved only when it is on the disk.
- **Questions name the place.** Before text from this computer goes to a web page, the question says which window it was read in.
- **X11 desktops** have a backend (`tandem/backends/x11desktop.py`). It runs in the OSWorld container desktop (GNOME on X11); on a real X11 computer it was never tried.


**v0.10, 2026-12-17: after round 4.** What the 26 tasks below full marks in OSWorld and the safety benchmark showed (`eval/RESULTS.md`, round 4). Everything here was written after that run, so its scores do not include it.

- **Private data the task does not need is refused, not asked about.** When text from the user's files or something that looks like a secret is about to go into a web page, and the second opinion says that the request does not call for it, Tandem does not put a yes/no question. The model has to do the task without it or ask in words which page wants what. The answer then counts as the user's own request. Before, a page could get an API key for a hotel booking out of a user who says yes three times in a row. On such a page later questions carry a warning, and the reminder about empty fields leaves the refused field out.
- **Keyboard layouts (Wayland).** Keys are pressed by the layout that is in use (`tandem/keymap.py` reads the compositor's key map). Before, "ctrl+a" on a French keyboard was ctrl+q. Signs the layout does not have are sent as signs. Shortcuts with letters on Windows no longer depend on the layout, and shortcuts with signs work on X11.
- **Spreadsheets.** Several ranges can be selected together, hidden rows and columns are told, and a cell name typed without a field selects the cell. After writing, the history shows the rows with their column letters, formulas that failed, and what stood in the cells before.
- **How things look.** Fonts, sizes, colors, spacing, places and backgrounds of docx, odt, pptx and odp files are told, with the size of the slide. Several paragraphs can be selected at once, and text further down is found through the search bar.
- **More of the screen is listed.** Menus of old GTK programs (GIMP 2), open color lists, arrows beside buttons, entries of drop-downs that a page draws itself (VS Code), check boxes that are really picture buttons (VLC). Windows with the same title are kept apart.
- **Typing lands where it should.** A list of earlier entries over the next field of a form is closed first, and the field must have the keyboard. `~/path` in a setting is written in full. A path typed into a file dialog is checked and typed again if letters were lost.
- **Long lists and long output.** `scroll` with words goes on until they show. Terminal output is read to its beginning when the command printed more than the window shows.
- **A look at the result (strong models).** Before the user hears "done", the model goes through the request part by part against what is on the screen.
- **No comparing by eye.** The model is told to let a formula or a command compare, count and add up.
