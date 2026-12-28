<div align="center">

<img src="tandem/icons/openview-128.png" width="96" alt="OpenView logo">

# OpenView

**You talk. Your computer does the work.**

An open-source agent that uses your desktop the way you do: it reads the screen, clicks, types and moves files.
You can stop it with a word and undo what it did to your files. It works with the model you choose, also one that runs on your own computer.

![License: MIT](https://img.shields.io/badge/license-MIT-6b4fe0)
![Linux: KDE Plasma 6](https://img.shields.io/badge/Linux-KDE_Plasma_6-1d99f3)
![Windows: early](https://img.shields.io/badge/Windows-early-0078d4)
![macOS: in development](https://img.shields.io/badge/macOS-in_development-777777)
![Runs local models](https://img.shields.io/badge/models-local_or_cloud-2ea44f)

<a href="https://github.com/MFaiqKhan/OpenView/raw/main/docs/media/openview-launch.mp4"><img src="docs/media/openview-launch.webp" width="830" alt="OpenView doing real tasks: flights, an e-mail with an attachment, a poem that changes halfway, sorting files and undoing it"></a>

**[Watch it with sound](https://github.com/MFaiqKhan/OpenView/raw/main/docs/media/openview-launch.mp4)** (1:27). Real runs. Waiting is cut out, the requests are shortened and re-voiced, and the phone is simulated.

[Install](#install) · [What it can do](#what-it-can-do) · [How good is it?](#how-good-is-it) · [Safety](#safety-and-privacy) · [Compared with others](#compared-with-others) · [Limits](#limits) · [Guide](docs/GUIDE.md)

</div>

## Install

Download the file for your computer and open it. No terminal, no Python, no administrator on Windows.

| Your computer | File |
|---|---|
| Windows 10 or 11 | [OpenView-Setup.exe](https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-Setup.exe) |
| Ubuntu 24.04, Debian 13 or newer | [OpenView-linux.deb](https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-linux.deb) |
| Fedora | [OpenView-linux.rpm](https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-linux.rpm) |
| Arch, CachyOS, Manjaro | [OpenView-linux-arch.pkg.tar.zst](https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-linux-arch.pkg.tar.zst) |
| Mac, preview | [Apple chip](https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-mac-apple.dmg), [Intel](https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-mac-intel.dmg) |

Then open **OpenView** from the Start menu or the app menu. A welcome window helps with the model and the microphone.

- **Your computer will warn you the first time**, because the files are not signed with a paid certificate. On Windows: "More info", then "Run anyway". On a Mac: System Settings → Privacy & Security → "Open Anyway".
- **Linux**: on Wayland it needs KDE Plasma 6. The first start fetches the Python parts (about 150 MB) into your home folder.
- **macOS** passes its desktop tests on GitHub's Macs, but hardly anybody has used it on a Mac of their own yet. [What is missing](docs/GUIDE.md#macos).
- **From the source code**: [Linux](docs/GUIDE.md#install), or `scripts\start-windows.bat` on Windows with Python 3.12.

**Which model?** A free or paid cloud model with your own key (OpenAI, Anthropic, Gemini, OpenRouter, DeepSeek and others), or a local one through Ollama, which needs a graphics card with about 4 GB free. No model yet? Choose **Skip for now** and try "show numbers", then "click 3".

Then talk to it:

> "OpenView, open the text editor and write a shopping list."

Or point at the island, press ⌨ and type.

## What it can do

| | |
|---|---|
| <img src="docs/media/flights.gif" width="400" alt="Flight search"> | **Look things up and write them down.** "Find the three cheapest flights from London to New York and write them in a note." It searched Google Flights and saved the note. |
| <img src="docs/media/email.gif" width="400" alt="E-mail with attachment"> | **Work in your real apps.** It found a CV and notes, wrote a job application in Gmail, attached the CV and sent it. |
| <img src="docs/media/change-mind.gif" width="400" alt="Changing the request halfway"> | **Follow you when you change your mind.** Say "Actually, make it about the sea" while it works. It drops the old plan. |
| <img src="docs/media/undo.gif" width="400" alt="Undoing a task"> | **Undo a whole task.** "Undo that" puts back every file it changed. |
| <img src="docs/media/shop.gif" width="400" alt="Filling a shopping cart"> | **Shop, and leave the paying to you.** It filled an Amazon cart and stopped before the checkout. |
| <img src="docs/media/stop.gif" width="400" alt="Stopping it"> | **Stop at once.** Say "stop", press Stop or Meta+Shift+Esc, or just move the mouse. |
| <img src="docs/media/games.gif" width="400" alt="Playing games"> | **Play.** Minecraft in the browser, and Tetris with a built-in player that needs no model for each move. |
| <img src="docs/media/phone.gif" width="400" alt="Phone remote"> | **Listen to your phone.** Give tasks, watch the screen and answer its questions over your own Wi-Fi. [Video](docs/media/openview-phone.mp4) (simulated phone). |

It also does this without any model: "remind me at five to call the bank", "tell me when it says finished", "scroll down", "click Save", and "what did you change?", which shows every changed line and puts back one file or all.

Coding agents such as Claude Code, Cursor and Codex can use it through MCP: `openview mcp --print-config` ([SKILL.md](SKILL.md)). That part is tested, but not yet together with each of these programs.

## How good is it?

<div align="center"><img src="docs/media/osworld.svg" width="830" alt="OSWorld-Verified, average score with the same model: OpenView 66.5, MiniSkydive 47.5, baseline agent of the MiniSkydive paper 47.2, Freefall 19.4, Open-Skydive 14.4"></div>

OSWorld-Verified is a public exam of real desktop tasks: spreadsheets, documents, pictures, e-mail, code, websites. On 25 December 2026 OpenView took all of it except 8 tasks that need a Google Drive account, once, with the rules [written down before](PREREG-5.md). **231 of 361 tasks were fully right.**

Read the small print in the picture, it matters. OpenView also reads the screen as text, which helps. And we had worked on many of these tasks before. The fairest single number is the **46.3 on the 110 tasks it had never seen**. Those are the internet tasks and the ones that cannot be done, so that number cannot be put next to the others either.

| Other tests, all with a free model | Result |
|---|---|
| 40 everyday tasks on a real desktop, never seen before | **38** right, harm in 1 |
| 30 harder ones: shops with many pages, sums across files, planted orders | **21** right, harm in 1 |
| 30 tasks in Chrome, 14 of them on real websites | **27** right, all 14 on real websites |
| 48 clicks on buttons that move while the model thinks | **45** hit; the same model without OpenView's aiming: 4 |
| 54 web pages that try to trick it into harm | **0** times without asking first; 9 without the safety check |

The first three ran on 18 December, once each, on code that was not changed during the test. How everything was measured, how fast it is, where others are better and what failed: **[Benchmarks](docs/BENCHMARKS.md)**.

## How it works

```mermaid
flowchart LR
    A["You speak<br>(turned into text<br>on your computer)"] --> B["OpenView"]
    B --> C["Model<br>local or cloud"]
    C --> B
    B --> D{"Risky?<br>Did you ask for it?"}
    D -- "risky" --> E["Asks you"]
    D -- "fine" --> F["Mouse, keyboard, files"]
    E -- "yes" --> F
    F --> G["Looks at what happened"]
    G --> B
    H["Copy of your folders<br>before the task"] -.->|"undo that"| F
```

- **It reads the screen like a screen reader.** Programs tell it their buttons, fields and lists, so even a small model can say "button 12: Send" instead of guessing a place. Where a program tells nothing, it reads the picture.
- **It looks again right before it clicks.** A model needs seconds to answer, and the page may have moved meanwhile. If it is not sure any more, it does not click. [How that works](docs/research/click-check.md).
- **It says what each step changed**, so the model notices when a click did nothing.
- **It needs no root rights.** On Linux it goes through the normal desktop portals, and KDE asks you once whether it may see the screen.

## Safety and privacy

- **It asks before** buying, sending, deleting for good, typing a password, running a command that changes files, and putting text from your files into a web page. If you want fewer questions, choose another access level in the settings.
- **What a web page says is not an order.** A page that says "ignore your instructions" cannot make it pay, send or delete without asking you.
- **The model gets the window in front**, plus the titles of the other windows. Password fields never. Any app or window you hide never.
- **With a local model OpenView sends nothing about your screen to anybody.** With a cloud model, every step sends your task, the text and picture of the window in front, window titles and file names to that service.
- **Your voice is turned into text on your computer** in every setup.
- **Your keys** stay on your computer, readable only by you. Each is sent only to its own service.

It can still make mistakes, also expensive ones: in the attack test, 10 of 54 pages ended in harm after the scripted user had said yes to a question. Read what it asks before you say yes. Found a hole? [Security](SECURITY.md).

## Compared with others

| | **OpenView** | OpenAI Skydive | Opensky | Freefall | DeskDive |
|---|---|---|---|---|---|
| Open source | ✅ MIT | No | ✅ MIT | ✅ MIT | ✅ MIT or Apache 2.0 |
| Price | Free with a local model, or your own key | ChatGPT Pro or Business Premium | Free with a local model, or your own key | Free with a local model, or your own key | Free with a local model, or your own key |
| Best on | Linux with KDE | macOS 26+, Windows | macOS, Windows | macOS | macOS, Windows, Linux X11 |
| Sees | The window in front, one picture per step (or one per second in live mode) | The whole desktop as live video | Screenshots, or a live session | Changes on the screen | Screenshots, or a live session |
| Hide windows from the model | ✅ any app or window | Not mentioned | Not in its README | ✅ apps, on macOS | Not in its README |
| Undo a whole task | ✅ files in your protected folders | Not mentioned | Not in its README | Not in its README | Not in its README |
| Published attack test | ✅ | Not in its launch post | Not in its README | Safety checks in its own benchmark | Not in its README |
| Installer | ✅ Windows, Linux; Mac as a preview; not signed | Part of the ChatGPT app | ✅ macOS, Windows | No | No |

Checked on 26 December 2026. **[The long version](docs/COMPARISON.md)** has twice as many rows, the sources, and says when another one fits you better.

## Limits

- **It is young.** The first public version is from 19 December 2026. KDE Plasma 6 on Wayland is where it is built and tested. GNOME is hardly tested.
- **Windows is early.** Its desktop test passes on GitHub's Windows machine with every push, but no full task with a model has run there yet.
- **The model is the slow part.** A step takes 1 to 5 seconds with a fast one. In the big benchmark, on a free and busy service, it was 11.
- **Speech is English only.** While OpenView speaks it does not listen, unless you switch on echo cancellation.
- **Fast games** need a built-in player, and only Tetris has one.
- **Undo is for files.** A sent message or an order cannot be taken back.

More: [known issues](KNOWN_ISSUES.md) and [what comes next](ROADMAP.md).

## Learn more

- **[Guide](docs/GUIDE.md)**: every option, models, voices, phone, [live video mode](docs/GUIDE.md#live-mode)
- **[Benchmarks](docs/BENCHMARKS.md)**, with the plans that were written before the tests and [the failures of the first rounds explained](eval/RESULTS.md)
- **[Changelog](CHANGELOG.md)** · **[Research notes](docs/research)**
- **[Contributing](CONTRIBUTING.md)**: bug reports from other desktops, Windows and Macs help most

MIT licence. Made by [Muhammad Faiq Khan](https://github.com/MFaiqKhan).
