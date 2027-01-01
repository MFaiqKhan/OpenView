<picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/readme/hero-dark.webp"><img src="docs/media/readme/hero-light.webp" width="100%" alt="OpenView: you talk, your computer does the work. A receipt for five everyday jobs that cost 2.14 cents together."></picture>

<div align="center">

<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-Setup.exe"><img src="docs/media/readme/b-win.webp" width="31%" alt="Download for Windows 10 and 11"></a>
<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-linux.deb"><img src="docs/media/readme/b-deb.webp" width="31%" alt="Download for Ubuntu and Debian"></a>
<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-linux.rpm"><img src="docs/media/readme/b-rpm.webp" width="31%" alt="Download for Fedora"></a>

<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-linux-arch.pkg.tar.zst"><img src="docs/media/readme/b-arch.webp" width="31%" alt="Download for Arch, CachyOS and Manjaro"></a>
<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-mac-apple.dmg"><img src="docs/media/readme/b-mac1.webp" width="31%" alt="Download the preview for Macs with an Apple chip"></a>
<a href="https://github.com/MFaiqKhan/OpenView/releases/latest/download/OpenView-mac-intel.dmg"><img src="docs/media/readme/b-mac2.webp" width="31%" alt="Download the preview for Intel Macs"></a>

[Start](#start) · [Is it any good?](#is-it-any-good) · [Is it safe?](#is-it-safe) · [Limits](#what-it-cannot-do-yet) · [Guide](docs/GUIDE.md)

</div>

## Five jobs for two cents

<!-- FILM: a GitHub video link alone on its line becomes a player with sound -->
<a href="https://github.com/MFaiqKhan/OpenView/raw/main/docs/media/openview-0.3.5.mp4"><img src="docs/media/openview-0.3.5.webp" width="100%" alt="Film: a nickel drops into OpenView, which does five jobs and gives change"></a>

Real recordings, with the waiting cut out. The five jobs came to 2.14 cents at DeepSeek's list price. [How that was counted](docs/BENCHMARKS.md#5-what-a-task-costs).

## You say it. It does it.

OpenView works in the programs you already have. It reads the screen, clicks, types and moves files. Use any model you like, or one that runs on your own computer.

<table>
<tr>
<td width="50%"><img src="docs/media/readme/clip-map.webp" width="100%" alt="How long is the walk from the Eiffel Tower to the Louvre? OpenView opens the route and switches it to walking."></td>
<td width="50%"><img src="docs/media/readme/clip-flights.webp" width="100%" alt="Find the three cheapest flights and write them in a note. OpenView searches and writes the note."></td>
</tr>
<tr>
<td width="50%"><img src="docs/media/readme/clip-change.webp" width="100%" alt="Write a short poem about Karachi. Actually, no. Make it about the sea. OpenView changes course."></td>
<td width="50%"><img src="docs/media/readme/clip-undo.webp" width="100%" alt="Sort my downloads into folders. Undo that. Every file is back."></td>
</tr>
<tr>
<td width="50%"><img src="docs/media/readme/clip-ask.webp" width="100%" alt="OpenView asks before it publishes a repository, and waits for the answer"></td>
<td width="50%"><img src="docs/media/readme/clip-phone.webp" width="100%" alt="A phone on the same Wi-Fi gives the task and shows the screen. Simulated phone."></td>
</tr>
</table>

Say "stop", press Stop or move the mouse, and it stops. Some things need no model at all: "scroll down", "click Save", "remind me at five to call the bank", "what did you change?"

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/readme/nums-dark.webp"><img src="docs/media/readme/nums-light.webp" width="100%" alt="38 of 40 everyday jobs right. 45 of 48 moving buttons hit; the same model alone hit 4. 0 of 54 trick pages did harm without asking. 28 ms for a click to reach the page."></picture>

## Start

1. **Download** the file for your computer, at the top of this page, and open it. No terminal and no Python needed.
2. **Open OpenView** from the Start menu or the app menu. A welcome window sets up the model and the microphone.
3. **Say:** "OpenView, open the text editor and write a shopping list." You can also type it.

**Your computer will warn you the first time**, because the files are not signed with a paid certificate. Windows: "More info", then "Run anyway". Mac: System Settings → Privacy & Security → "Open Anyway".

**Which model?** Any of these: your own key for OpenAI, Anthropic, Gemini, OpenRouter, DeepSeek and others, or a local one through Ollama (a graphics card with about 4 GB free). To look around without one, choose **Skip for now** and say "show numbers", then "click 3".

Linux with Wayland needs KDE Plasma 6. [Run it from the source code](docs/GUIDE.md#install) · [Use it from a coding agent, through MCP](SKILL.md)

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
