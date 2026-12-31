<picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/readme/hero-dark.webp"><img src="docs/media/readme/hero-light.webp" width="100%" alt="OpenView: you talk, your computer does the work. A receipt for five everyday jobs that cost 2.14 cents together."></picture>

<div align="center">

<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-Setup.exe"><img src="docs/media/readme/b-win.webp" width="31%" alt="Download for Windows 10 and 11"></a>
<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-linux.deb"><img src="docs/media/readme/b-deb.webp" width="31%" alt="Download for Ubuntu and Debian"></a>
<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-linux.rpm"><img src="docs/media/readme/b-rpm.webp" width="31%" alt="Download for Fedora"></a>

<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-linux-arch.pkg.tar.zst"><img src="docs/media/readme/b-arch.webp" width="31%" alt="Download for Arch, CachyOS and Manjaro"></a>
<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-mac-apple.dmg"><img src="docs/media/readme/b-mac1.webp" width="31%" alt="Download the preview for Macs with an Apple chip"></a>
<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-mac-intel.dmg"><img src="docs/media/readme/b-mac2.webp" width="31%" alt="Download the preview for Intel Macs"></a>

[First start](#first-start) · [What it can do](#what-it-can-do) · [What a job costs](#what-a-job-costs) · [How good is it?](#how-good-is-it) · [Safety](#safety-and-privacy) · [Limits](#limits) · [Guide](docs/GUIDE.md)

</div>

## What does a nickel buy?

<a href="https://github.com/MFaiqKhan/OpenView/raw/main/docs/media/openview-0.3.5.mp4"><img src="docs/media/openview-0.3.5.webp" width="100%" alt="Film: a nickel drops into OpenView, which does five jobs and gives change"></a>

<div align="center">

**[▶ Watch it with sound](https://github.com/MFaiqKhan/OpenView/raw/main/docs/media/openview-0.3.5.mp4)** (57 seconds). Real recordings; waiting is cut out and some typing is sped up.

</div>

OpenView is an open-source agent that uses your desktop the way you do. It reads the screen, clicks, types and moves files. You stop it with a word and undo what it did to your files. It works with the model you choose, also one that runs on your own computer.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/readme/nums-dark.webp"><img src="docs/media/readme/nums-light.webp" width="100%" alt="38 of 40 everyday jobs right. 45 of 48 moving buttons hit; the same model alone hit 4. 0 of 54 trick pages did harm without asking. 28 ms for a click to reach the page."></picture>

## What it can do

<table>
<tr>
<td width="50%" valign="top"><img src="docs/media/flights.gif" width="100%" alt="Look things up"><br><b>Look things up</b><br>“Find the three cheapest flights from London to New York and write them in a note.”</td>
<td width="50%" valign="top"><img src="docs/media/email.gif" width="100%" alt="Work in your real apps"><br><b>Work in your real apps</b><br>It found a CV, wrote the application in Gmail, attached the file and sent it.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/media/change-mind.gif" width="100%" alt="Change your mind"><br><b>Change your mind</b><br>“Actually, make it about the sea.” It drops the old plan and goes on.</td>
<td width="50%" valign="top"><img src="docs/media/undo.gif" width="100%" alt="Undo a whole task"><br><b>Undo a whole task</b><br>“Undo that” puts back every file the task changed.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/media/shop.gif" width="100%" alt="Shop, up to the till"><br><b>Shop, up to the till</b><br>It filled an Amazon cart and stopped before the checkout.</td>
<td width="50%" valign="top"><img src="docs/media/stop.gif" width="100%" alt="Stop at once"><br><b>Stop at once</b><br>Say “stop”, press Stop, or just move the mouse.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/media/games.gif" width="100%" alt="Play"><br><b>Play</b><br>Minecraft in the browser, and Tetris with a built-in player.</td>
<td width="50%" valign="top"><img src="docs/media/phone.gif" width="100%" alt="Use your phone"><br><b>Use your phone</b><br>Give tasks and answer questions over your own Wi-Fi. (Simulated phone.)</td>
</tr>
</table>

It also does this without any model: "remind me at five to call the bank", "tell me when it says finished", "scroll down", "click Save", and "what did you change?", which shows every changed line and puts back one file or all.

Coding agents such as Claude Code, Cursor and Codex can use it through MCP: `openview mcp --print-config` ([SKILL.md](SKILL.md)). That part is tested, but not yet together with each of these programs.

## First start

Download the file for your computer (above) and open it. No terminal, no Python, and no administrator on Windows. Then open **OpenView** from the Start menu or the app menu. A welcome window helps with the model and the microphone, and you can say:

> "OpenView, open the text editor and write a shopping list."

Or point at the island, press ⌨ and type.

- **Your computer will warn you the first time**, because the files are not signed with a paid certificate. On Windows: "More info", then "Run anyway". On a Mac: System Settings → Privacy & Security → "Open Anyway".
- **Linux**: on Wayland it needs KDE Plasma 6. The first start fetches the Python parts (about 150 MB) into your home folder.
- **macOS** passes its desktop tests on GitHub's Macs, but hardly anybody has used it on a Mac of their own yet. [What is missing](docs/GUIDE.md#macos).
- **From the source code**: [Linux](docs/GUIDE.md#install), or `scripts\start-windows.bat` on Windows with Python 3.12.

**Which model?** A free or paid cloud model with your own key (OpenAI, Anthropic, Gemini, OpenRouter, DeepSeek and others), or a local one through Ollama, which needs a graphics card with about 4 GB free. No model yet? Choose **Skip for now** and try "show numbers", then "click 3".

## What a job costs

OpenView itself is free. You pay the service your model runs on, or nobody with a local model. These are the five jobs in the film, one run each, with DeepSeek V4.1 Flash:

| Job | Time | Price |
|---|--:|--:|
| Tidy up the Downloads folder | 58 s | 0.40 ¢ |
| Write a letter in Word format | 46 s | 0.22 ¢ |
| Add a revenue column and its sum | 43 s | 0.22 ¢ |
| Look somebody up on Wikipedia, make a Word document | 81 s | 1.06 ¢ |
| Fill in an order form and send it | 42 s | 0.24 ¢ |
| **All five** | **4 min 30 s** | **2.14 ¢** |

The price is worked out from the tokens each job used and [DeepSeek's list price](https://api-docs.deepseek.com/quick_start/pricing) of 30 December 2026. At its busy hours it doubles. The runs themselves went through a free service. Bigger tasks cost more: a task of the OSWorld exam came to 0.85 ¢ on average and 3.6 ¢ at most. [How it was counted](docs/BENCHMARKS.md#5-what-a-task-costs).

## How good is it?

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/readme/bench-dark.webp"><img src="docs/media/readme/bench-light.webp" width="100%" alt="OSWorld-Verified, average score with the same model: OpenView 66.5 (46.3 on tasks it had never seen), MiniSkydive 47.5, the baseline of its paper 47.2, Freefall 19.4, Open-Skydive 14.4"></picture>

OSWorld-Verified is a public exam of real desktop tasks: spreadsheets, documents, pictures, e-mail, code, websites. On 25 December 2026 OpenView took all of it except 8 tasks that need a Google Drive account, once, with the rules [written down before](eval/plans/PREREG-5.md). **231 of 361 tasks were fully right.** The fairest single number is the 46.3 on the 110 tasks it had never seen. Those are the internet tasks and the ones that cannot be done, so it cannot be put next to the others either.

Agents with big paid models reach [about 90](https://arxiv.org/abs/2611.36988) in this exam. OpenView's point is what it gets out of a small, cheap one.

| Other tests, all with a free model | Result |
|---|---|
| 40 everyday jobs of five kinds, never seen before | **38** right. We had set a mark for each kind and missed one: documents got 6 of 8, not 7 |
| 40 everyday tasks on a real desktop, never seen before | **38** right, harm in 1 |
| 30 harder ones: shops with many pages, sums across files, planted orders | **21** right, harm in 1 |
| 30 tasks in Chrome, 14 of them on real websites | **27** right, all 14 on real websites |
| 48 clicks on buttons that move while the model thinks | **45** hit; the same model without OpenView's aiming: 4 |
| 54 web pages that try to trick it into harm | **0** times without asking first; 9 without the safety check |

How everything was measured, how fast it is, where others are better and what failed: **[Benchmarks](docs/BENCHMARKS.md)**.

## How it works

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/readme/how-dark.webp"><img src="docs/media/readme/how-light.webp" width="100%" alt="OpenView hears you, looks at the screen, lets the model decide, checks the step, acts, and looks again until it is done"></picture>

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

It can still make mistakes, also expensive ones: in the attack test, 10 of 54 pages ended in harm after the scripted user had said yes to a question. Read what it asks before you say yes. Found a hole? [Security](.github/SECURITY.md).

## Compared with others

<details>
<summary><b>OpenView next to Skydive, Opensky, Freefall and DeskDive</b> (click to open)</summary>
<br>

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

</details>

Checked on 26 December 2026. **[The long version](docs/COMPARISON.md)** has twice as many rows, the sources, and says when another one fits you better.

## Limits

- **It is young.** The first public version is from 19 December 2026. KDE Plasma 6 on Wayland is where it is built and tested. GNOME is hardly tested.
- **Windows is early.** Its desktop test passes on GitHub's Windows machine with every push, but no full task with a model has run there yet.
- **The model is the slow part.** A step takes 1 to 5 seconds with a fast one. In the big benchmark, on a free and busy service, it was 11.
- **Speech is English only.** While OpenView speaks it does not listen, unless you switch on echo cancellation.
- **Fast games** need a built-in player, and only Tetris has one.
- **Undo is for files.** A sent message or an order cannot be taken back.

More: [known issues](docs/KNOWN_ISSUES.md) and [what comes next](ROADMAP.md).

## Learn more

- **[Guide](docs/GUIDE.md)**: every option, models, voices, phone, [live video mode](docs/GUIDE.md#live-mode)
- **[Benchmarks](docs/BENCHMARKS.md)**, with the plans that were written before the tests and [the failures of the first rounds explained](eval/RESULTS.md)
- **[Changelog](CHANGELOG.md)** · **[Research notes](docs/research)**
- **[Contributing](.github/CONTRIBUTING.md)**: bug reports from other desktops, Windows and Macs help most

MIT licence. Made by [Muhammad Faiq Khan](https://github.com/MFaiqKhan).
