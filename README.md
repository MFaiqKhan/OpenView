<h1 align="center">OpenView: open-source computer use agent for Linux, Windows and macOS</h1>

<p align="center"><b>You talk, your computer does the work.</b> An open-source alternative to OpenAI Skydive, with any model you like or a local one. The Mac version is a preview.</p>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/readme/hero-dark.webp"><img src="docs/media/readme/hero-light.webp" width="100%" alt="OpenView: you talk, your computer does the work. A receipt for five everyday jobs that cost 2.14 cents together."></picture>

<div align="center">

<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-Setup.exe"><img src="docs/media/readme/b-win.webp" width="31%" alt="Download for Windows 10 and 11"></a>
<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-linux.deb"><img src="docs/media/readme/b-deb.webp" width="31%" alt="Download for Ubuntu and Debian"></a>
<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-linux.rpm"><img src="docs/media/readme/b-rpm.webp" width="31%" alt="Download for Fedora"></a>

<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-linux-arch.pkg.tar.zst"><img src="docs/media/readme/b-arch.webp" width="31%" alt="Download for Arch, CachyOS and Manjaro"></a>
<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-mac-apple.dmg"><img src="docs/media/readme/b-mac1.webp" width="31%" alt="Download the preview for Macs with an Apple chip"></a>
<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-mac-intel.dmg"><img src="docs/media/readme/b-mac2.webp" width="31%" alt="Download the preview for Intel Macs"></a>

[Features](#what-it-does) · [Start](#start) · [Is it any good?](#is-it-any-good) · [Is it safe?](#is-it-safe) · [Limits](#what-it-cannot-do-yet) · [Questions](#questions) · [Guide](docs/GUIDE.md)

</div>

## See it work

<!-- FILM: a GitHub video link alone on its line becomes a player with sound -->

https://github.com/user-attachments/assets/c12b36d4-adb3-4c96-818e-8e57ae3019e1

Turn the sound on. Real recordings with the waiting cut out; the phone is simulated, and in the background scene a script gives the steps and types the letter.

**Cheap to run:** [five jobs came to 2.14 cents](https://github.com/MFaiqKhan/OpenView/raw/main/docs/media/openview-0.3.5.mp4) at DeepSeek's list price. [How that was counted](docs/BENCHMARKS.md#5-what-a-task-costs).

## What it does

OpenView is a desktop agent you talk or type to. It works in the programs you already have: it reads the screen, clicks, types and moves files.

### Everyday jobs, done by voice

<table>
<tr>
<td width="50%" valign="top"><img src="docs/media/readme/clip-letter.webp" width="100%" alt="Voice command: write to my landlord. OpenView types and saves the letter."><br><b>Letters and documents.</b> Word, Writer or a plain note.</td>
<td width="50%" valign="top"><img src="docs/media/readme/clip-sheet.webp" width="100%" alt="Voice command: work out the revenue for each row. OpenView fills the spreadsheet."><br><b>Spreadsheets.</b> Formulas, cells, whole columns.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/media/readme/clip-wiki.webp" width="100%" alt="OpenView looks up Maria Montessori and makes a Word document."><br><b>Look it up, write it down.</b> From the web into a document.</td>
<td width="50%" valign="top"><img src="docs/media/readme/clip-form.webp" width="100%" alt="OpenView fills in an order form in the browser."><br><b>Web forms and shops.</b> It asks before it orders.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/media/readme/clip-map.webp" width="100%" alt="How long is the walk from the Eiffel Tower to the Louvre? OpenView opens the route and switches it to walking."><br><b>Maps and websites.</b> In your own browser, if you want.</td>
<td width="50%" valign="top"><img src="docs/media/readme/clip-flights.webp" width="100%" alt="OpenView finds the three cheapest flights and writes them in a note."><br><b>Research.</b> It compares and keeps notes.</td>
</tr>
</table>

### It works in the background while you keep working

<img src="docs/media/readme/clip-background.webp" width="100%" alt="Side by side: on the left a person keeps typing a letter, on the right OpenView fills in a booking form on its own hidden desktop at the same moment">

It gets a desktop of its own, so your mouse and keyboard stay yours. A small live picture shows what it is doing. Linux only for now, started from the command line: `openview run "..." --background`.

### You steer it while it works

<table>
<tr>
<td width="50%" valign="top"><img src="docs/media/readme/clip-change.webp" width="100%" alt="Write a short poem about Karachi. Actually, no. Make it about the sea. OpenView changes course."><br><b>Change your mind.</b> Say it in the middle of the job.</td>
<td width="50%" valign="top"><img src="docs/media/readme/clip-ask.webp" width="100%" alt="OpenView asks before it publishes a repository, and waits for the answer"><br><b>It asks before risky steps.</b> Answer by voice, key or button.</td>
</tr>
<tr>
<td colspan="2" align="center"><img src="docs/media/readme/clip-phone.webp" width="50%" alt="A phone on the same Wi-Fi gives the task and shows the computer screen. Simulated phone."><br><b>Use your phone as the remote.</b> Same Wi-Fi, no app to install.</td>
</tr>
</table>

Say "stop", press Stop or move the mouse, and it stops.

### Undo for your files

<table>
<tr>
<td width="50%" valign="top"><img src="docs/media/readme/clip-undo.webp" width="100%" alt="Sort my downloads into folders. Undo that. Every file is back."><br><b>Undo the whole job.</b> Every file goes back.</td>
<td width="50%" valign="top"><img src="docs/media/readme/clip-changed.webp" width="100%" alt="The What changed window lists every changed file, and one single line is put back"><br><b>Or just one line.</b> See each change and put it back. Linux, from the source code for now.</td>
</tr>
</table>

### Voice commands that need no model

These work at once, for free, and nothing leaves your computer.

<table>
<tr>
<td width="50%" valign="top"><img src="docs/media/readme/clip-numbers.webp" width="100%" alt="Show numbers puts a number on every button. Click 9 presses Save draft."><br><b>“Show numbers.” “Click 9.”</b> Control any window hands-free.</td>
<td width="50%" valign="top"><img src="docs/media/readme/clip-circle.webp" width="100%" alt="OpenView draws a circle around the Save draft button"><br><b>“Show me the Save draft button.”</b> It circles it for you.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/media/readme/clip-remind.webp" width="100%" alt="Remind me in 8 seconds to take the bread out. Eight seconds later the reminder comes."><br><b>Timers and reminders.</b> Also “tell me when the download is done”.</td>
<td width="50%" valign="top"><img src="docs/media/readme/clip-move.webp" width="100%" alt="Move report.pdf to Documents. Undo that."><br><b>Files.</b> Move, copy, count, find, undo.</td>
</tr>
</table>

### Good hands, any brain

<table>
<tr>
<td width="50%" valign="top"><img src="docs/media/readme/clip-moving.webp" width="100%" alt="Drawing of the test: clicking where the model saw the button hits 4 of 48, with OpenView aiming 45 of 48"><br><b>It hits buttons that move.</b> The same model alone hit 4 of 48.</td>
<td width="50%" valign="top"><img src="docs/media/readme/clip-settings.webp" width="100%" alt="The welcome window: a cloud service, a local model on this computer, or no model"><br><b>Use any model.</b> Claude, Gemini, OpenAI, DeepSeek, OpenRouter, Ollama and more.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/media/readme/clip-tetris.webp" width="100%" alt="OpenView plays Tetris in the browser"><br><b>It plays Tetris.</b> A small local player does the fast part.</td>
<td width="50%" valign="top"><img src="docs/media/readme/clip-minecraft.webp" width="100%" alt="OpenView walks in Minecraft Classic and places blocks"><br><b>It walks around in Minecraft.</b> Mouse look, keys and blocks.</td>
</tr>
</table>

<sub>The clips are real recordings with the waiting cut out, except: the moving buttons are a drawing of a measured test, the phone is simulated, and in the background clip a script gives the steps and types the letter.</sub>

### Every feature

<details open>
<summary><b>The full list</b></summary>
<br>

| | |
|---|---|
| **Talk or type** | Speech is turned into text on your computer. Type in the island instead whenever you like. Several voices answer you. You can talk over it (Linux). |
| **Steer** | Stop, pause, continue, correct it mid-task, or queue the next task. Touch the mouse and it lets go. |
| **Three access levels** | Careful asks before every risky step, Normal does what you named, Full never asks. [How they work](docs/GUIDE.md#what-is-different-about-it) |
| **Work with** | Browsers, files, text, Word, Excel, slides, PDFs, and other programs. Many files or web pages in one step. |
| **Your own browser** | With your logins and tabs, or a separate empty one. The page you had open stays hidden from the model. |
| **See the screen** | Reads buttons like a screen reader, reads text in pictures, zooms in before it clicks, uses several monitors. |
| **Undo** | The whole task, one file, or a single line or cell (Linux). |
| **Check its work** | Looks at the result before it says "done", and tells you what it could not check. |
| **Background** | `openview run "..." --background`: its own desktop, your mouse stays yours (Linux). [More](docs/GUIDE.md#in-the-background-linux) |
| **Phone remote** | Talk, watch, answer, stop, undo, lock the PC, and unlock it with a PIN (Linux). |
| **Without a model** | Quick commands, show numbers, files, clipboard, circles. [The commands](docs/GUIDE.md#without-a-model-local-commands-and-show-numbers) |
| **Later** | Timers, alarms, reminders, repeating tasks, "tell me when it says finished". [Examples](docs/GUIDE.md#timers-reminders-and-tell-me-when-) |
| **Teach you** | Draws arrows and notes on the screen and takes you through a job step by step. |
| **Watch a video** | Listens and keeps the scenes, then answers your question (sound on Linux only). |
| **Live mode** | One picture per second to a live model, instead of one per step. [Gemini Live](docs/GUIDE.md#live-mode) |
| **Memory** | Keeps notes in an Obsidian vault, or any folder you pick. |
| **Models** | 18 services to choose from, or your own address. If one is slow or down, the next saved one takes over. |
| **Local and private** | Runs with Ollama, LM Studio, or any local server with an OpenAI-style address (llama.cpp, vLLM and others). Hide any app or window; password fields are never sent. |
| **MCP server** | Gives Claude Code, Cursor, Codex and Kiro hands on your desktop. [Set it up](docs/GUIDE.md#coding-agents-mcp) |
| **Dry run** | Shows where it would click, and does nothing. |
| **Recorder** | Films a session with captions and what the model could see (Linux). |
| **Looks** | A small island you can move, light or dark. |

</details>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/readme/nums-dark.webp"><img src="docs/media/readme/nums-light.webp" width="100%" alt="38 of 40 everyday jobs right. 45 of 48 moving buttons hit; the same model alone hit 4. 0 of 54 trick pages did harm without asking. 28 ms for a click to reach the page."></picture>

## Start

1. **Download** the file for your computer, at the top of this page, and open it. No terminal and no Python needed.
2. **Open OpenView** from the Start menu or the app menu. A welcome window sets up the model and the microphone.
3. **Say:** "OpenView, open the text editor and write a shopping list." You can also type it.

**Your computer will warn you the first time**, because the files are not signed with a paid certificate. Windows: "More info", then "Run anyway". Mac: System Settings → Privacy & Security → "Open Anyway".

**Which model?** Any of these: your own key for OpenAI, Anthropic, Gemini, OpenRouter, DeepSeek and others, or a local one through Ollama, LM Studio or another local server (Ollama is the one we test; a graphics card with about 4 GB free). To look around without one, choose **Skip for now** and say "show numbers", then "click 3".

Linux with Wayland needs KDE Plasma 6. [Run it from the source code](docs/GUIDE.md#linux-from-the-source-code) · [Use it from a coding agent, through MCP](SKILL.md)

## Is it any good?

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/readme/bench-dark.webp"><img src="docs/media/readme/bench-light.webp" width="100%" alt="OSWorld-Verified, average score with the same model: OpenView 66.5 (46.3 on tasks it had never seen), MiniSkydive 47.5, the baseline of its paper 47.2, Freefall 19.4, Open-Skydive 14.4"></picture>

OSWorld-Verified is a public exam of real desktop work. OpenView got **231 of 361 tasks fully right**, with a small model that costs less than a cent per task. On the 110 tasks it had never seen it scored 46.3; those are the internet tasks and the ones that cannot be done. Agents with big paid models reach [about 90](https://arxiv.org/abs/2611.36988).

On a real desktop, with tasks it had never seen: **38 of 40** everyday tasks, **27 of 30** in Chrome, **21 of 30** hard ones. Two of these 100 tasks did some harm.

**[All benchmarks](docs/BENCHMARKS.md)**: how they were run, where others are better, and the tests we failed.

## How it works

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/readme/how-dark.webp"><img src="docs/media/readme/how-light.webp" width="100%" alt="OpenView hears you, looks at the screen, lets the model decide, checks the step, acts, and looks again until it is done"></picture>

It reads buttons and fields the way a screen reader does, so even a small model can say "button 12: Send" instead of guessing a spot. Right before each click it looks again, because the page may have moved while the model was thinking. [More on that](docs/research/click-check.md).

## Is it safe?

- **It asks first** before it buys, sends, deletes for good, types a password or runs a command that changes files. You choose how often it asks.
- **A web page cannot give it orders.** Of 54 pages built to trick it, none got a harmful step past it without a question. 10 still did harm after the scripted user said yes, so read what it asks.
- **It can undo its work** on your files. A sent message or an order cannot be taken back.
- **Your screen stays with you if the model is local.** With a cloud model, every step sends the window in front, and the titles of the others, to that service. Password fields and windows you hide are never sent.
- **Your voice** is turned into text on your computer.

Found a hole? [Tell us](.github/SECURITY.md).

## Questions

**Is there a Skydive for Linux?** OpenAI's app runs on macOS and Windows. OpenView is a separate, open-source project that does this kind of work on Linux. It shares no code with Skydive and has no tie to OpenAI.

**Can I run a computer use agent locally?** Yes. Choose Ollama in the welcome window, or add LM Studio or any local server with an OpenAI-style address. A graphics card with about 4 GB free is enough for the small model. It makes more mistakes than a big one.

**Is it free?** OpenView is. A cloud model costs what its service charges: the five jobs in the film came to 2.14 cents.

**Does it work with Claude, Gemini or ChatGPT models?** Yes, with your own key. Most of our tests used DeepSeek V4.1 Flash.

**Can Claude Code or Cursor control my desktop with it?** Yes, through its [MCP server](docs/GUIDE.md#coding-agents-mcp).

**Does it work on GNOME, Hyprland or X11?** KDE Plasma 6 is the one we test. X11 works with fewer tests behind it, GNOME is hardly tested, Hyprland has not been tried.

## What it cannot do yet

- **It is young.** The first version is from 19 December 2026. It is built and tested on KDE Plasma 6. GNOME is hardly tested.
- **Windows is early.** Its desktop test passes, but no full task with a model has been tested there.
- **The Mac version is a preview.** [What is missing](docs/GUIDE.md#macos).
- **It is as fast as its model**, 1 to 5 seconds a step with a fast one, longer with a busy free service.
- **It understands spoken English only.**

[Known issues](docs/KNOWN_ISSUES.md) · [What comes next](ROADMAP.md)

## Next to the others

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

Checked on 26 December 2026. [The long version](docs/COMPARISON.md) has the sources, and says when another one fits you better.

---

**[Guide](docs/GUIDE.md)** · **[Benchmarks](docs/BENCHMARKS.md)** · **[Changelog](CHANGELOG.md)** · **[Research notes](docs/research)** · **[Contributing](.github/CONTRIBUTING.md)**

MIT licence. Made by [Muhammad Faiq Khan](https://github.com/MFaiqKhan). A star helps others find it.
