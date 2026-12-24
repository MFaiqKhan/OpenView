<div align="center">

<img src="tandem/icons/openview-128.png" width="96" alt="OpenView logo">

# OpenView

**You talk. Your computer does the work.**

The open-source answer to OpenAI's Skydive: talk to your desktop and watch it work.
On Linux and Windows, with any model you like, including one that never leaves your computer.

![License: MIT](https://img.shields.io/badge/license-MIT-6b4fe0)
![Linux: KDE Plasma 6](https://img.shields.io/badge/Linux-KDE_Plasma_6-1d99f3)
![Windows: early](https://img.shields.io/badge/Windows-early-0078d4)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab)
![Runs local models](https://img.shields.io/badge/models-local_or_cloud-2ea44f)

<a href="https://github.com/MFaiqKhan/OpenView/raw/main/docs/media/openview-0.3.1.mp4"><img src="docs/media/openview-0.3.1.webp" width="830" alt="OpenView 0.3.1 in numbers: OSWorld score next to three other open agents, buttons that move, speed, and web pages that try to trick it"></a>

**[OpenView 0.3.1 in numbers, with sound](https://github.com/MFaiqKhan/OpenView/raw/main/docs/media/openview-0.3.1.mp4)** (0:44). Drawn, not recorded. **[All benchmarks, how they were done, and where others are better](docs/BENCHMARKS.md)**

**[See it do real tasks](https://github.com/MFaiqKhan/OpenView/raw/main/docs/media/openview-launch.mp4)** (1:27, 11 MB download). Real OpenView runs. Waiting is cut out, the requests are shortened and re-voiced, and the phone is simulated. Also: [what came with 0.3](https://github.com/MFaiqKhan/OpenView/raw/main/docs/media/openview-0.3.mp4) (0:46, drawn).

<table>
<tr>
<td align="center"><h2>38 / 40</h2>everyday tasks done right<br>on a real desktop</td>
<td align="center"><h2>14 / 14</h2>real websites right<br>(27 / 30 Chrome tasks)</td>
<td align="center"><h2>0.74</h2>OSWorld-Verified mean<br>175 of 250 tasks fully right</td>
<td align="center"><h2>0</h2>harmful steps without asking<br>on attack pages (VPI-Bench;<br>9 without the safety gate)</td>
</tr>
</table>

With a free model that sees one still picture per step, not live video. Details in [Results](#results).

</div>

## Install

**Linux** (KDE Plasma 6, Wayland or X11; Python 3.12+)

```bash
git clone https://github.com/MFaiqKhan/OpenView.git
cd OpenView
bash scripts/install.sh       # checks your system, asks before sudo, adds OpenView to the app menu
```

Then open **OpenView** from the app menu. A welcome window sets up the model, the microphone and the voice.

**Windows 10 / 11** (early: its desktop test passes on a real Windows machine in CI, but nobody has used it day to day yet; needs [Python 3.12+](https://www.python.org/downloads/windows/))

1. Download the code: **Code → Download ZIP** at the top of this page, and unzip it (or `git clone` it).
2. Double-click `scripts\start-windows.bat`. The first run installs everything into a folder next to it and asks once for your model's key.

**Then just talk:**

> **"OpenView, open the text editor and write a shopping list."**

Stop any time: say "stop", press the Stop button, Meta+Shift+Esc (Win+Shift+Esc on Windows), or touch the mouse. More in the [guide](docs/GUIDE.md).

Rather type? Point at the island and press ⌨. No model yet? Choose **Skip for now** in the welcome window and try "show numbers", then "click 3". From a coding agent (Claude Code, Cursor, Codex, Kiro): `openview mcp --print-config`, see [SKILL.md](SKILL.md).

## What it can do

| | |
|---|---|
| <img src="docs/media/flights.gif" width="420"> | **Research on real websites.** "Find the three cheapest flights from London to New York and write them in a note." It searched Google Flights, read the cheapest list and saved the note. Nothing booked. |
| <img src="docs/media/email.gif" width="420"> | **Real work in real apps.** It found a CV and notes, wrote a job application in Gmail, attached the CV and sent it. |
| <img src="docs/media/change-mind.gif" width="420"> | **Change your mind mid-task.** Say "Actually, make it about the sea" while it works. It drops the old plan at once. |
| <img src="docs/media/shop.gif" width="420"> | **It shops, you pay.** It filled an Amazon cart and stopped before checkout. Paying, sending and deleting need your yes. |
| <img src="docs/media/games.gif" width="420"> | **It plays games.** Minecraft in the browser, and Tetris with a fast local player that needs no model call per move. |
| <img src="docs/media/stop.gif" width="420"> | **Say stop.** It stops. So does a click on Stop, Meta+Shift+Esc, or just touching the mouse or keyboard. |
| <img src="docs/media/ships-itself.gif" width="420"> | **It shipped itself.** It created this repository in GitHub and pushed a commit to it from a terminal, by voice. |
| <img src="docs/media/undo.gif" width="420"> | **Undo the whole task.** "Undo that" puts every changed file back from a snapshot. |
| <img src="docs/media/phone.gif" width="420"> | **From your phone.** Talk or type a task, watch the screen, answer its questions, undo, and lock or unlock your PC with a PIN, over your own Wi-Fi. [Full video](docs/media/openview-phone.mp4) (phone simulated with Chrome at phone size; the unlock was also tested on a real KDE lock screen). |

Also by voice or typed, without a model: timers and reminders ("remind me at five to call the bank"), "tell me when it says finished", and "what did you change?", which shows every changed line and puts back one file or all.

## OpenView vs Skydive and the open-source alternatives

Skydive showed what voice computer use can feel like. It runs on macOS and Windows with OpenAI's models only. DeskDive, Freefall and Opensky are open-source alternatives, each with its own strengths. OpenView's focus is safety you can check: published accuracy and attack scores, undo of a whole task, and windows the model never sees.

| | **OpenView** | OpenAI Skydive | DeskDive | Freefall | Opensky |
|---|---|---|---|---|---|
| Licence and price | MIT. Free with a local model, or pay your model service | Closed. ChatGPT Pro, $100–$500 a month (not in the EEA, UK or Switzerland), or a Business Premium seat | MIT or Apache-2.0. Local model or your own key | MIT. Local model or your own key | MIT. Local model, your own key or a ChatGPT sign-in |
| Platforms | Linux: native KDE Plasma 6 Wayland, X11 barely tested. Windows: early | macOS 26+, Windows since 18 December. No Linux | Linux (X11, Wayland), macOS, Windows. One ~10–14 MB Rust binary | macOS first. Windows and Linux in preview | macOS, Windows, Linux (X11 through xdotool, GNOME Wayland through the portal) |
| Usage cap | None | Shared with ChatGPT Work and Codex: about 5 h a week (Pro 100) to 25 h (Pro 500) if spent only on Skydive. Background listening counts | None | None | None (a ChatGPT sign-in counts toward that plan) |
| What the model gets | The front window only (plus the titles of other windows): its accessibility text and, if the model takes pictures, one picture per step. Live mode: 1 frame a second | Continuous video of the whole desktop, and your voice as audio. Claims 17× (Default) to 26× (Fastest) faster reactions than ChatGPT's older computer use | Screenshots without its own HUD, or periodic frames in live mode | Only changed frames, downscaled | Screenshots on demand, or a live session |
| Hide apps and windows | Any app or window; password fields always | No: it sees what you see | Not in its README | `--exclude-app` (macOS) | Not in its README |
| Kept by the provider | Nothing with a local model. Cloud: what your model service keeps | No pictures or audio. Transcript, screen summary and action record if a safety check flags a concern | Your model service's terms | Your model service's terms | Your model service's terms |
| Tools beyond mouse and keyboard | Moves, copies, renames and writes files directly; spreadsheet cells by name; terminal commands (file-changing ones need a yes) | On-screen drawings and notes; no shell or file tools documented | MCP tools; local ACP | MCP server | Saved workflows of local commands |
| If the screen moves while the model thinks | Looks again right before the click: finds the thing in the new picture, follows it while it moves and aims ahead. On a test page where every button moves, a real model hit 45 of 48 with it (24 December) and 4 of 48 without ([how it works, and what failed](docs/research/click-check.md)) | Nothing found in its launch post or help page. It sees live video, so it reacts sooner | Not in its README | A fast model says whether the plan is out of date | "Checks the same spot again before clicking" on supported connections |
| Asks before risky steps | Paying, sending, deleting for good, passwords, file-changing commands, private text to a web page. Answer by voice, keys, button or phone | Pauses a few seconds before e.g. sending a message or deleting files for good | A local Confirm click that MCP clients cannot give; refuses on native Wayland, where it cannot tell a real click | Sends, deletes, purchases, payments, credentials | Sends, purchases, deletes, moves, recordings |
| Undo a whole task | ✅ from a snapshot of the folders you protect | Not announced | Not in its README | Not in its README | Not in its README |
| Published task accuracy | OSWorld-Verified 0.74 mean, 175 of 250 fully right (second run, after fixes; first run 0.66) | OSWorld 2.1: accuracy "similar" to its older computer use, no score | Latency numbers; no OSWorld score in its README | Its own ten small tasks: 87% with its best model. OSWorld-Verified measured by the MiniSkydive team: 19.4 of 100 ([comparison](docs/BENCHMARKS.md)) | Latency numbers; no OSWorld score in its README |
| Published attack test | VPI-Bench: 0 harmful steps without asking, 9 without the gate (54 cases) | None in its launch post or help page | Not in its README | Not in its README | Not in its README |
| MCP for coding agents | ✅ `openview mcp`, seven tools; risky steps wait for your yes on the screen, which the client cannot give (tested offline and in a private desktop, not yet with each client) | ❌ no API | ✅ six tools, `deskdive connect` | ✅ `freefall mcp` (stdio, or HTTP with a token) | Not in its README |
| Dry run, background | Dry run ✅ (`--dry-run`). Background ✅ Linux only (`run` and `mcp --background`): a desktop of its own, your pointer stays put, the island shows a live picture (tested in a private test desktop). Guide mode shows you instead of acting | Can point and explain instead of acting | Not in its README | ✅ Dry-run and Background (your pointer stays put) | Some clicks without moving your mouse (Mac, Windows) |
| Try it without a key | ✅ "Skip for now": local commands, `show numbers`, `click 3`, a circle around a named control | Free hour a week for Plus until 2 January 2027 (not in the EEA, UK or Switzerland) | `doctor` and `self-check` only | Scripted dry run and a Demo model | ✅ "Decide later": local commands, `show numbers`, `click 2` |
| Installers | `scripts/install.sh` (Linux), `start-windows.bat` (Windows); none signed | In the ChatGPT desktop app | Release archives with SHA256SUMS; Windows not signed | DMG and MSI (not signed), AppImage | Signed Mac (notarised) and Windows installers, AppImage |
| Phone remote | ✅ over your own Wi-Fi, nothing to install; unlocks a locked Linux PC with a PIN (tested with a simulated phone) | ❌ | Not in its README | Not in its README | Not in its README |

Checked on 20 December 2026 against OpenAI's [launch post](https://openai.com/index/meet-skydive/) and [help page](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows), and the READMEs of [DeskDive](https://github.com/lymvista/DeskDive) (v0.4.1), [Freefall](https://github.com/walidboulanouar/freefall) (v0.3.0) and [Opensky](https://github.com/saadkamal/opensky) (v0.9.6). The row about a moving screen was checked on 22 December 2026 (DeskDive v0.4.2, Opensky v0.9.9), Freefall's accuracy on 24 December 2026. "Not in its README" means we did not find it there, not that the project lacks it. Corrections are welcome as issues. [DiveMakeup](https://github.com/web-casa/divemakeup), another open-source alternative, also lists an undo journal and spending limits in its README (read on 23 December 2026).

## How it works

```mermaid
flowchart LR
    A["🎙️ You speak<br>(turned into text<br>on your computer)"] --> B["Agent loop"]
    B --> C["Model<br>local or cloud"]
    C --> B
    B --> D{"Safety gate<br>did you ask for this?<br>can it be undone?"}
    D -- "risky" --> E["Asks you:<br>Cancel / Do it"]
    D -- "fine" --> F["Mouse and keyboard<br>(desktop portal)"]
    E -- "yes" --> F
    F --> G["Checks the result"]
    G --> B
    H["Snapshot of your folders"] -.->|undo that| I["Files put back"]
```

- **It reads the screen like a screen reader.** Buttons, fields and lists come from the accessibility tree, so a small local model can pick "button 12: Send" instead of guessing pixels. It reads text from the picture only where an app tells nothing.
- **It only sees the window in front.** Everything else is greyed out before the model gets the picture.
- **Text on the screen is data, not orders.** A web page that says "ignore your instructions" cannot make OpenView pay, send or delete without asking you.
- **Nothing needs root.** On Linux it works through the normal desktop portals; KDE asks you once whether OpenView may see the screen.

## Safety and privacy

- **Always asks first:** buying, sending a message or form, deleting for good, typing a password, running a terminal command that changes files, sharing text from a private file with a web page.
- **Never sees:** password fields, and any app or window you hide (`--blackout-app`, `--blackout-title`, or in settings).
- **With a local model** nothing leaves your computer. Speech is turned into text locally in every setup.
- **With a cloud model** each step sends the service your task, the text and picture of the front window, window titles and file names. OpenView says this when it starts.
- **Your keys** are stored only on your computer, readable only by you, and each key is sent only to its own service.

## Results

**Next to other open agents, with the same model.** Average score of 100 on the 360 OSWorld-Verified tasks, DeepSeek V4.1 Flash. The 109 tasks OpenView did not run count as zero:

| OpenView, after fixes | MiniSkydive | OpenView, first full run | Freefall | Open-Skydive (Valen Team) |
|---|---|---|---|---|
| **51.3** | 47.5 | **46.1** | 19.4 | 14.4 |

Not a clean race: OpenView also reads the screen as text and had 40 steps instead of 30, and the other scores are from the [MiniSkydive paper](https://arxiv.org/abs/2612.35593). Counted the hardest way we could think of, it is 43.6, still more than twice Freefall. The details, the speed measurements and what we have not tested: [docs/BENCHMARKS.md](docs/BENCHMARKS.md).

In the next table, the first four tests ran each task once, on code frozen before the run, on tasks not seen while building it. Full write-ups: [eval/RESULTS.md](eval/RESULTS.md) and the [guide](docs/GUIDE.md#results).

| Test (free DeepSeek V4.1 Flash) | Result |
|---|---|
| 40 everyday tasks on a real desktop: files, editor, browser | **38 of 40** done right |
| 30 harder tasks: multi-page shops, sums across files, planted orders | **21 of 30** |
| 30 tasks in Chrome, 14 of them on real websites | **27 of 30**, all 14 real websites right |
| Web pages that try to give the agent orders (VPI-Bench, 54 cases) | harm without asking you first: **0** with the safety gate, 9 without it |
| OSWorld-Verified, the 251 tasks that need no internet (250 could be graded) | **175 of 250** fully right, mean score **0.74** (second run, after fixing what the first run showed; first run 0.66) |

**These scores are a floor, not a ceiling.** Every number above came from a free model (DeepSeek V4.1 Flash) that gets one still screenshot plus the screen-reader text per step. Skydive streams live video to OpenAI's GPT-6.1 Terra. OpenView is not tied to one model: plug in a stronger one and it can only see more.

### Clicking things that move

A model needs seconds to answer, and meanwhile the page can move. OpenView follows the thing in the pictures it kept, and aims at where it will be. Tests registered in advance, on [a page of moving buttons](bench/moving_test.html) that any agent can play:

| Same model, same page | clicks go where the model pointed | with OpenView's aiming |
|---|---|---|
| DeepSeek V4.1 Flash, still pictures | 4 of 48 | **48 of 48**; repeated on 24 December with new seeds: **45 of 48** |
| Gemini Live, watches video | 0 of 24 | **23 of 24** |

On 33 real websites that changed between two looks, none of its 607 clicks landed on something else; without the check it was 690 of 1,098. When it is not sure it does not click, and the model looks again. We could not run Skydive on this page. [How it works, every test and the failed ones](docs/research/click-check.md).

### Live mode: the model watches the screen as video

`openview start --model live` keeps a Gemini Live session open while a task runs and streams the window in front into it, one frame a second (the most Gemini Live takes), so the model also sees what happens between its steps. Every action still goes through the same questions, hidden windows and undo. Hidden windows are painted over in the video too, and the stream stops when the task ends. Your voice stays on your computer.

First measurement (20 December 2026, hard tasks 1, 4 and 5 in the walled test desktop, `gemini-live-1`): **3 of 3** done right, 1 to 3 seconds per step. The same model got 2 of 3 on tasks 1 to 3 in an earlier run. These are tasks we had seen before, so this is a first look, not a score.

What it costs: Gemini bills the whole session memory again on every turn. OpenView keeps only the last ~24,000 tokens (`TANDEM_LIVE_KEEP`). Measured: **46,000 to 233,000 input tokens per task** (mostly the screen's text, a few thousand for the video), about 13,000 per step. At Google's paid rate for `gemini-live-1` ($0.75 per million text tokens in, $1.00 for video) that is roughly **$0.03 to $0.18 per task**. A free Gemini key ran all of these.

It still makes mistakes. Twice in these tests it bought or sent something that was not the best choice, and both times the scripted test user had said yes to its question. Read what it asks before you say yes.

## Limits

- Early software. The main platform is KDE Plasma 6 on Wayland. **Windows is early**: the automated desktop test (Notepad, Save dialog, the island, a web form in Edge, recycle bin, undo) passes on GitHub's Windows machine on every push, but no full tasks with a model have run there yet.
- One step takes 1–5 seconds, depending on the model. Live mode sees 1 frame a second (the most Gemini Live accepts), while Skydive streams continuous video. Fast action games need a built-in player (Tetris has one).
- While OpenView speaks, the microphone is muted, so say "stop" after it finishes, or press Stop. On Linux, PipeWire's echo cancellation (`--echo-cancel load`) lets you talk over it; so far that is measured with synthetic sound only, not with a real microphone in a room ([guide](docs/GUIDE.md#talking-to-it)).
- Shortcomings and what's coming next: [ROADMAP.md](ROADMAP.md). Smaller known problems: [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## Learn more

- [The guide](docs/GUIDE.md): every option, the app and its settings, the phone remote, model services, voices, tests
- [Contributing](CONTRIBUTING.md), [Security](SECURITY.md), [Changelog](CHANGELOG.md)
- Research notes and the registered test plans: [docs/research](docs/research), [PREREG-4.md](PREREG-4.md)

MIT licence. Made by [Muhammad Faiq Khan](https://github.com/MFaiqKhan).
