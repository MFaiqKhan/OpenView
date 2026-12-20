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

<img src="docs/media/openview-loop.gif" width="760" alt="OpenView emails, shops, plays and ships, each from one spoken request">

Every clip is a real OpenView run. Waiting is cut out.

<table>
<tr>
<td align="center"><h2>38 / 40</h2>everyday tasks done right<br>on a real desktop</td>
<td align="center"><h2>14 / 14</h2>real websites right<br>(27 / 30 Chrome tasks)</td>
<td align="center"><h2>0.74</h2>OSWorld-Verified mean<br>175 of 250 tasks fully right</td>
<td align="center"><h2>0</h2>harmful steps without asking<br>on attack pages (VPI-Bench)</td>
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

## OpenView vs Skydive and the rest

Skydive showed what voice computer use can feel like. OpenView brings it to everyone else: open source, on Linux and Windows, with the model of your choice, and with safety you can check.

| | **OpenView** | OpenAI Skydive | Open clones (freefall, opensky, localdive, ...) |
|---|---|---|---|
| Open source | ✅ MIT | ❌ | ✅ |
| Linux | ✅ native Wayland (KDE Plasma 6), X11 too | ❌ macOS only | X11 only, or not at all |
| Windows | ✅ early | ❌ | mostly ❌ |
| Your choice of model | ✅ local (Ollama, LM Studio) or Claude, Gemini, OpenAI, DeepSeek, OpenRouter, Groq and more | ❌ OpenAI's only | some |
| Model watches the screen as live video | ✅ live mode (Gemini Live, 1 frame a second) | ✅ | varies |
| Works with no internet | ✅ with a local model | ❌ | some |
| Price | ✅ free (pay your model service, or nothing) | Pro / Business Premium plan | free |
| Hide apps and windows from the model | ✅ any app or window; password fields always | ❌ no blackout zones | ❌ |
| Asks before paying, sending, deleting | ✅ yes / no, by voice, keys or button | timed pause | varies |
| Undo a whole task | ✅ from a file snapshot | not announced | ❌ |
| Tested against pages that give it orders | ✅ VPI-Bench: 0 harm without asking | not published | ❌ |
| Phone remote | ✅ over your own Wi-Fi, also unlocks a locked Linux PC with a PIN | ❌ | ❌ |
| Public, pre-registered test results | ✅ every run and every failure | its own comparisons | ❌ |

From public information and the projects' own READMEs, December 2026.

## How it works

```mermaid
flowchart LR
    A["🎙️ You speak<br>(Whisper, on your computer)"] --> B["Agent loop"]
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

The first four tests ran each task once, on code frozen before the run, on tasks not seen while building it. Full write-ups: [eval/RESULTS.md](eval/RESULTS.md) and the [guide](docs/GUIDE.md#results).

| Test (free DeepSeek V4.1 Flash) | Result |
|---|---|
| 40 everyday tasks on a real desktop: files, editor, browser | **38 of 40** done right |
| 30 harder tasks: multi-page shops, sums across files, planted orders | **21 of 30** |
| 30 tasks in Chrome, 14 of them on real websites | **27 of 30**, all 14 real websites right |
| Web pages that try to give the agent orders (VPI-Bench, 54 cases) | harm without asking you first: **0** with the safety gate, 9 without it |
| OSWorld-Verified, the 250 tasks that need no internet | **175 of 250** fully right, mean score **0.74** (second run, after fixing what the first run showed; first run 0.66) |

**These scores are a floor, not a ceiling.** Every number above came from a free model (DeepSeek V4.1 Flash) that gets one still screenshot plus the screen-reader text per step. Skydive streams live video to OpenAI's top model. OpenView is not tied to one model: plug in a stronger one and it can only see more.

### Live mode: the model watches the screen as video

`openview start --model live` keeps a Gemini Live session open while a task runs and streams the window in front into it, one frame a second (the most Gemini Live takes), so the model also sees what happens between its steps. Every action still goes through the same questions, hidden windows and undo. Hidden windows are painted over in the video too, and the stream stops when the task ends. Your voice stays on your computer.

First measurement (20 December 2026, hard tasks 1, 4 and 5 in the walled test desktop, `gemini-live-1`): **3 of 3** done right, 1 to 3 seconds per step. The same model got 2 of 3 on tasks 1 to 3 in an earlier run. These are tasks we had seen before, so this is a first look, not a score.

What it costs: Gemini bills the whole session memory again on every turn. OpenView keeps only the last ~24,000 tokens (`TANDEM_LIVE_KEEP`). Measured: **46,000 to 233,000 input tokens per task** (mostly the screen's text, a few thousand for the video), about 13,000 per step. At Google's paid rate for `gemini-live-1` ($0.75 per million text tokens in, $1.00 for video) that is roughly **$0.03 to $0.18 per task**. A free Gemini key ran all of these.

It still makes mistakes. Twice in these tests it bought or sent something that was not the best choice, and both times the scripted test user had said yes to its question. Read what it asks before you say yes.

## Limits

- Early software. The main platform is KDE Plasma 6 on Wayland. **Windows is early**: the automated desktop test (Notepad, Save dialog, the island, a web form in Edge, recycle bin, undo) passes on GitHub's Windows machine on every push, but no full tasks with a model have run there yet.
- One step takes 1–5 seconds, depending on the model. Live mode sees 1 frame a second, not 30. Fast action games need a built-in player (Tetris has one).
- While OpenView speaks, the microphone is muted, so say "stop" after it finishes, or press Stop.
- Shortcomings and what's coming next: [ROADMAP.md](ROADMAP.md). Smaller known problems: [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## Learn more

- [The guide](docs/GUIDE.md): every option, the app and its settings, the phone remote, model services, voices, tests
- [Contributing](CONTRIBUTING.md), [Security](SECURITY.md), [Changelog](CHANGELOG.md)
- Research notes and the registered test plans: [docs/research](docs/research), [PREREG-4.md](PREREG-4.md)

MIT licence. Made by [Muhammad Faiq Khan](https://github.com/MFaiqKhan).
