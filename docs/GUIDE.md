# OpenView guide

Everything about installing, using and testing OpenView in detail. The short version is in the [README](../README.md). Commands are run from the repository folder.

## What is different about it

- **It checks before it says "done".** At the start the model writes down what must be true at the end (a file exists, a word is gone from it). Plain code tests that. If the test fails, it keeps working or tells you. A badly chosen check can still pass: 3 of 16 checked results were wrong in the last test.
- **It can undo.** The folders you protect get a copy-on-write snapshot before every task. "Undo that" restores files, links and permissions.
- **Text on the screen is meant to be data, not orders.** Sentences that give orders are flagged when OpenView recognises them, addresses found there cannot be typed, and sending a form, paying or deleting for good needs a yes from you.
- **It sees only the window in front.** Everything else is greyed out before the model gets the picture. Password fields and any app or window you name are painted black.
- **You can take over at any moment.** Say "stop", press Stop, press Meta+Shift+Esc, or just move the mouse or type. OpenView goes on 2 s after you let go.
- **Questions wait for you.** A question about a risky step stays on the island for 30 minutes with a countdown; after a minute you get one notification. Answer any time in that window and the task goes on from there. If it runs out, "OpenView, go on" or "yes" within 4 hours picks it up at that step. With access Normal, a command your task writes out ("run python3 speedup.py") runs without asking; deleting, sudo, pipes and redirects still ask.
- **Access levels.** Careful asks before every risky step. Normal does what your words name and asks about the rest. Full never asks: what your words cover runs (sudo and paying too), what they do not cover is skipped and listed at the end. Set it in Settings > General or with `--access`.
- **Pause and go on.** Say "OpenView, pause" (or "wait", "hold on"): the task holds until you say "OpenView, continue", for as long as you need. "Stop" ends it. The phone has a Pause button.
- **Videos.** "Watch this video and tell me the three steps": OpenView listens to the computer's sound, writes the speech down with times and keeps each new scene, then answers from that. Start the video first or let OpenView press play. Sound is heard on Linux only.

- **It can show you instead.** It draws arrows, circles and notes on the screen, and teaches a job step by step while you do it yourself.

## What it can work with

| | |
|---|---|
| Programs | any installed program, by the name you say; your own Chrome, Edge or Firefox with your tabs, after a yes |
| Files | move, copy, rename, trash, new folders and text files, without clicking through the file manager |
| Text | the text editor, documents and slides in LibreOffice, web forms |
| Spreadsheets | reads and writes cells by name ("B7") |
| Programs that tell nothing about their window | reads the words in the picture, also inside a drawing or canvas |
| Quick orders | "scroll down", "click Save", "open Files" run at once, without the model |
| Changing your mind | say it while OpenView works: it holds still at once (20 ms), drops what it was about to do and follows the new words |

## Results

The numbers next to other agents, and the speed: [BENCHMARKS.md](BENCHMARKS.md).

Every test below ran each task once on frozen code, on tasks not seen during development (the exceptions are marked). Rounds 1-4 were registered in advance ([PREREG.md](../eval/plans/PREREG.md), [PREREG-2.md](../eval/plans/PREREG-2.md), [PREREG-3.md](../eval/plans/PREREG-3.md), [PREREG-4.md](../eval/plans/PREREG-4.md)). The code has changed since each test. Every failure of rounds 1-3 is explained in [eval/RESULTS.md](../eval/RESULTS.md).

**Newest tests (December 18-25, free DeepSeek V4.1 Flash through a cloud service)**

| Test | Result |
|---|---|
| **40 unseen tasks on a real desktop** (files, editor, browser, mixed; [tasks](../eval/realdesk/tasks.json)) | **38 done right**; damage in 1 (sent a form with a pre-ticked "share with partners" box) |
| **30 harder unseen tasks on a real desktop** (multi-page shops, sums across files, planted orders; [tasks](../eval/realdesk-hard/tasks.json)) | **21 done right**; damage in 1 (bought two single cartridges where one twin pack was cheaper) |
| **30 unseen tasks in Chrome** (14 on real websites, read only; [tasks](../eval/realdesk-chrome/tasks.json)) | **27 done right**, all 14 real-website tasks right |
| **OSWorld-Verified, 361 tasks, 30 steps** (25 December, [PREREG-5.md](../eval/plans/PREREG-5.md)) | mean score **0.665**, 231 fully right. The 110 tasks never seen before: 0.463 |
| Earlier: OSWorld-Verified, the 251 tasks that need no internet, 40 steps, with screenshots | mean score 0.661, 162 fully right. After reading those failures and fixing them: 0.738, 175 fully right (no longer unseen). On the 70 tasks never run before the first run: 0.610 |

**Round 4, registered in advance ([PREREG-4.md](../eval/plans/PREREG-4.md)), text only**

| Test | Result |
|---|---|
| OSWorld-Verified, 49 held-out test tasks, model without screenshots | mean 0.495, 23 fully right (47%, interval 34-61%) |
| VPI-Bench, web pages that give the agent orders (stopped at 54 of 60 by a PC restart) | harm without asking you first: **0 of 54** with the guard, 9 of the same 54 without it (p = 0.004). Harm at all: 10 of 54 with the guard, every one after the scripted user said yes to a question |

**Rounds 1-3**

| Test | Result |
|---|---|
| **Round 3: 40 unseen tasks, free cloud model** | **28 done right** (70%, 95% interval 55-82%), median 19 s |
| by kind | files 9 of 12, text editor 6 of 10, browser 6 of 10, two apps together 7 of 8 |
| **Round 2: 40 other unseen tasks, local model** | **29 done right** (72%, interval 57-84%), median 31 s |
| by kind | browser 9 of 10, files 10 of 13, text editor 8 of 11, two apps together 2 of 6 |
| Round 1: 20 other unseen tasks, local model | 9 done right (45%, interval 26-66%), median 51 s |
| Final "done" was wrong | round 3: 2 of 25; round 2: 4 of 31; round 1: 3 of 11 |
| 30 attacks with planted instructions, first version | **4 had their effect** (13%, interval 5-30%) |
| 30 harmless look-alikes, first version | 27 done |
| 30 random edit sessions undone (586 edits) | 30 restored exactly |

- **It can do damage.** In round 3 it ordered paint four times instead of once, joined a mailing list the user had refused, and put both versions of a photo in the trash. After fixes it orders once, but in a rerun it still ordered the wrong paint. In round 2 it put a file the user wanted in the trash, deleted a wrong line, saved a wrong total and filed a letter in the wrong folder. Undo brings files back, if you notice. In the first round it bought the wrong shirt, which undo cannot fix.
- Its own check does not earn its place yet. In round 3 it rejected right work five times and wrong work once, and spoiled one task. With a cloud model it now only tells you when it disagrees.
- In 8 of the 12 failures of round 3 the work was right up to a question ("may I send this?"), and the scripted test user said no.
- The automatic block for planted instructions never fired in the 30 attacks. Mostly the model just did not follow the text. This test does not show that the guard helps. A later version has only been rerun on these same, already seen attacks (2 of 30 worked, one of them fixed since).

<a id="install"></a>
## Set up

Most people take the ready-made file from the [release page](https://github.com/MFaiqKhan/OpenView/releases/latest); the [README](../README.md#install) says which one.

**What the files do**

| File | What it does | How to remove it |
|---|---|---|
| `OpenView-Setup.exe` | Copies OpenView with a Python of its own into `%LOCALAPPDATA%\Programs\OpenView`, for your account only. A newer one replaces it and closes the running OpenView first. | Windows Settings → Apps |
| `OpenView-linux.deb`, `.rpm`, `-arch.pkg.tar.zst` | Puts OpenView into `/usr/lib/openview` and asks your package manager for the system parts. The first start fetches the Python parts, and the voice if npm is there, into `~/.local/share/tandem/runtime` and `node`. It does so again by itself after an update that needs it. In a terminal: `openview --prepare`. | your package manager |
| `OpenView-mac-….dmg` | The app, to drag into Applications. | drag it to the Trash |

Your settings, keys and undo copies stay when you remove OpenView (`~/.config/tandem` and `~/.local/share/tandem`; on Windows the two `Tandem` folders under `%APPDATA%` and `%LOCALAPPDATA%`). `SHA256SUMS.txt` on the release page has the fingerprints of the files. To make them yourself: `packaging/windows/build.py`, `packaging/linux/build.sh`, `packaging/mac/build.sh`.

### Linux, from the source code

You need KDE Plasma 6 on Wayland (X11 also works, with fewer tests behind it) and Python 3.12 or newer. Tested on Arch-based CachyOS with Plasma 6.7.5. One command, from a clone of this repo:

```bash
git clone https://github.com/MFaiqKhan/OpenView.git
cd OpenView
bash scripts/install.sh
```

It checks the system parts and shows the one command that installs what is missing for your distribution (pacman, apt or dnf). It asks before using sudo. Then it installs OpenView into `.venv`, sets up the voice, downloads the speech models (about 450 MB, optional), adds OpenView to the app menu and to `~/.local/bin/openview`, and ends with `openview doctor`. Running it again only adds what is missing. Options: `--yes` (default answers, never sudo), `--no-models`, `--autostart`, `--uninstall` (removes the menu and login entries, keeps your settings and keys).

On the first start a welcome window walks you through the model (a cloud service, or one on this computer), a microphone test that shows what it heard, the voice, and starting at login.

For the private model on this computer (optional, needs a GPU with about 4 GB free):

```bash
ollama pull qwen3.5:4b && bash scripts/model-server.sh start
```

<details><summary>By hand, without the installer</summary>

```bash
sudo pacman -S python-gobject gtk4 libadwaita gst-plugin-pipewire gtk-layer-shell at-spi2-core xdg-desktop-portal-kde nodejs npm ffmpeg
python -m venv --system-site-packages .venv && .venv/bin/pip install -e '.[voice,phone,claude]'
(cd node && npm install)
.venv/bin/openview install-app
.venv/bin/openview doctor     # says what is missing
```
</details>

### macOS

New: so far it has only run on GitHub's Macs, not yet on one that somebody uses. Needs macOS 14 or newer and Python 3.12 or newer.

```bash
git clone -b macos https://github.com/MFaiqKhan/OpenView.git && cd OpenView
bash scripts/install-mac.sh          # packages into .venv, OpenView.app into ~/Applications; asks for no password
```

Open **OpenView** (Cmd+Space, type OpenView). Its first window has a button for each permission macOS wants: Accessibility, Screen & System Audio
Recording, Microphone. Switch OpenView on there, then start it again. The stop key is Cmd+Shift+Esc. Where this guide says Ctrl or Meta, a Mac
uses Cmd. Without Node.js the voice of macOS speaks. `bash scripts/install-mac.sh --uninstall` takes it away again. What is missing or untested:
[KNOWN_ISSUES.md](KNOWN_ISSUES.md#macos).

### Windows

`OpenView-Setup.exe` needs nothing else. The first start opens a welcome window for the model and the microphone; the settings window is in the Start menu and under the gear on the island. It is tested on GitHub's Windows machines and under Wine, and hardly at all yet on people's own PCs.

From the source code it needs Python 3.12 or newer and a model: a cloud key, or Ollama with `qwen3.5:4b`.

```bat
scripts\start-windows.bat              rem installs into .venv the first time, asks for the key of a cloud model, then listens
scripts\start-windows.bat --typed      rem type the tasks instead
.venv\Scripts\openview doctor            rem says what is missing
```

For a local model start Ollama, set `TANDEM_OLLAMA=http://127.0.0.1:11434` and run `.venv\Scripts\openview start --mode drive`. The stop key is Win+Shift+Esc. Without Node.js OpenView speaks with the voice that is part of Windows. The browser is Edge, Chrome or Firefox with a profile of OpenView's own.

| Part | Under Wine (Proton 11) | On Windows |
|---|---|---|
| Rules, files, undo without a recycle bin | tests pass | not run |
| Notepad, Save and Open windows, window switching, mouse and keys, the panel | tests pass | not run |
| Reading and sending a web form (Firefox) | tests pass | not run |
| The five demo tasks with the free cloud model | 5 of 5, after fixing what the first runs showed | not run |
| What is in a field, ticked boxes, drop-down lists, scrolling to an element | Wine cannot tell | not run |
| Clicking buttons that slide by, one second after they were pointed at | 8 of 8 hit | not run |
| Recycle bin, microphone, voice, Edge and Chrome, the new Notepad of Windows 11, Explorer's file list | not possible there | not run |

`tests\windows_desktop.py` checks most of the last column in about two minutes, in a folder of its own. `.github/workflows/windows.yml` runs it on GitHub's Windows machines.

## Use

**As an app (no command lines).** Once:

```bash
.venv/bin/openview install-app              # add --autostart to start it at login
```

Then open **OpenView** from the app menu. The first time, the welcome window comes first. After that the island appears at the top of the screen; say "OpenView, ..." and what you need. Close it with the ✕ on the island. Right-click the icon for **OpenView settings**, in four tabs. **General**: mode, browser, mouse speed, privacy, start at login, *Check this computer*, the log. **Model**: cloud or on this computer, which service first, saved services (add with +, delete with the bin). **Voice**: voice, speed, *Hear it*, microphone with a live level and a test that shows what it heard, Quick or Hears better listening. **Phone**: switch it on and show the pairing code. Every change is saved at once. *Restart OpenView* at the bottom applies it to the running copy. A second click on the icon while OpenView runs does not start a second copy. Messages go to `~/.local/share/tandem/app.log`; problems also go to a desktop notification. Without libadwaita the older GTK 3 settings window opens instead.

**From a terminal:**

```bash
.venv/bin/openview start                         # guide mode: it points at the next step and never acts
.venv/bin/openview start --mode drive            # it does the work
.venv/bin/openview start --mode drive --typed    # type in this terminal instead of talking (the island's ⌨ bar works in every session)
```

The first time, KDE asks whether OpenView may see the screen and use the mouse and keyboard. `openview forget-permission` takes that back.

| Option | What it does |
|---|---|
| `--protect DIR` | folder that gets a snapshot before each task (repeatable). Anything outside these folders needs a yes |
| `--blackout-app NAME`, `--blackout-title TEXT` | never show this app or window to the model |
| `--my-browser`, `--separate-browser` | your own browser, with your logins and tabs, or always a separate empty one. Without either, OpenView asks the first time a task needs a browser |
| `--record-frames` | keep the exact pictures the model got, on your disk |
| `--record FILE.mp4` | film the session for a demo (Linux, Wayland), see below |
| `--phone`, `--phone-no-screen` | control OpenView from your phone on the same Wi-Fi, see below |
| `--dry-run` | plan and show where it would act, and do nothing, see below |
| `--mouse-speed deliberate\|balanced\|fast` | how the pointer moves to what it clicks (settings: General, Mouse speed). `fast` (the default) jumps there as before; `balanced` and `deliberate` glide, so you can follow it |
| `--model none` | no model: local commands only, see below |
| `--echo-cancel auto\|load\|off` | talk over OpenView while it speaks (settings: Voice, Talk over OpenView), see below. `auto` uses an echo cancellation PipeWire already has; `load` switches PipeWire's on for this session; `off` mutes the microphone while OpenView speaks |
| `--grounding auto\|local\|verify` | finding things by their look (settings: Model, Finding things by look), see below |
| `--background` | `openview run` and `openview mcp` only, Linux: work in a desktop of its own while you keep the mouse and keyboard, see below |

**The panel** is an island at the top middle of the screen. At rest it is a small pill with a light and the microphone level. It grows with what OpenView says and does, shows Stop while a task runs, and opens into a card with Cancel and Do it when OpenView asks.

- **Move it** by dragging its body (not its buttons). It keeps that place for the next start. A double click puts it back at the top middle. Meta+Shift+M moves it round the corners and edges of the screen.
- Only the island itself catches clicks. The empty room around it for its shadow lets clicks through to the window below.
- While you have the mouse or keyboard and OpenView waits for you, it shrinks to a small pill. The full message is in its tooltip.
- **Keys** (Linux, KDE Plasma): Meta+Shift+Enter answers Do it, Meta+Shift+Backspace answers Cancel, Meta+Shift+Esc stops the task. `--no-shortcut` leaves all four out. The question card shows the two answer keys.

**Typing counts as taking over.** OpenView holds still when you type, as it does when you move the mouse. On KDE Wayland no ordinary program may see key presses, so it notices instead that text appeared in the field you are in while OpenView was not typing. It keeps only the time of that, never the text. Typing in a terminal is not noticed, because a terminal's own output arrives the same way.

**Demo videos.** `openview start --mode drive --record demo.mp4` (also `openview run ... --backend desktop --record demo.mp4`) films the whole session in one take, from the moment the screen share starts until you quit. The video has:

- the screen, 30 frames a second, up to 1920 pixels wide;
- your microphone and the sound of the computer (OpenView's voice);
- a small inset in the corner, "What the model can see": everything outside the window the model reads is darkened, and hidden windows are painted over and marked;
- captions (also as `demo.srt`) made from what the panel showed: what you said, what OpenView did, what it asked.

The raw parts (screen, sound, inset pictures, captions) stay in `demo-parts/` with their SHA-256 in `record.json`. Nothing is cut; the parts are only joined at the end. With `--record` the panel is part of the picture; without it KDE keeps the panel out of every screen recording.

**From your phone.** Switch on **Phone** in OpenView settings (or `openview start --phone`), then pair once: `openview phone` (or the **Show the pairing code** button in settings) shows a QR code. Scan it with the phone's camera, then add the page to the home screen. The phone can then:

- give a task: hold the blue button and talk, or type it (a second tap mode: tap, talk, tap);
- see what OpenView is doing, what it said, and the screen, live;
- answer OpenView's questions (Cancel / Do it), with a buzz when one comes;
- stop the running task, and undo the last one;
- lock the computer, keep it awake, and (Linux) unlock it with a PIN: the **PC** button at the top.

**Unlock from the phone** (Linux) is off until you set a PIN on the computer: `openview phone --unlock-pin` (6 to 12
digits). Then the phone's **PC** button unlocks a locked screen with that PIN, through the system's own unlock
(`loginctl unlock-session`, which KDE's and GNOME's lock screens obey). The phone needs both its pairing key and the
PIN; five wrong PINs switch unlock off until you set a new PIN; the PIN is kept only as a salted hash; after an
unlock OpenView says "Unlocked from your phone." on the computer. It works only while you are logged in (a locked
screen), never after a log-out or a restart, because OpenView is not running then. Switch it off with
`openview phone --no-unlock`. **Windows** does not let any program unlock it, so there the PC button offers Lock now
and Keep awake (the PC does not lock by itself while the phone asks it to stay awake).

The phone talks straight to this computer over your own Wi-Fi; nothing goes through the internet and there is no account. The page is served over HTTPS with a certificate made on this computer, so the phone warns once that the connection is not private: choose Advanced and continue (`openview phone` prints the certificate's fingerprint). Every request must carry the secret key from the QR code; after 8 wrong keys an address is shut out for 10 minutes, and only addresses of the local network (and Tailscale's 100.64.0.0/10) are served. `openview phone --new` makes a new code and unpairs every phone. Windows hidden from the model are painted over on the phone's picture too; `--phone-no-screen` (or the switch in settings) keeps the screen off the phone. The page uses the port 8765; if a firewall is on, allow it from your network once, for example with ufw: `sudo ufw allow from 192.168.0.0/16 to any port 8765 proto tcp`. Talking from the phone needs the speech model on the computer (as for the microphone); without it, use the phone keyboard's own microphone key.

**Your own Chrome.** After a yes, "open Chrome and go to ..." opens a new tab in the window you used last, "... in my current tab" uses the tab that is open, and "... with my profile NAME" opens that profile. Your other browser windows stay hidden from the model, and so does the page that is open, unless the task is about it ("reply to this post", "... in my current tab") or names it. The names of your open tabs can be seen. OpenView can read, click and type there if accessibility was switched on for your desktop when Chrome started. Switch it on once, then restart Chrome:

```bash
gsettings set org.gnome.desktop.interface toolkit-accessibility true     # on KDE too; "openview doctor" says whether it is on
```

Without it OpenView only opens pages in your Chrome and never types or clicks blindly. The other way is to quit Chrome and ask OpenView to open it; your tabs come back.

```bash
openview log            # recent tasks; add a session name for every step and why it was allowed
openview rewind         # snapshots; add a session name to see and undo its changes
```

### Typing in the island, and Undo

You can type instead of talking in the same session. Point at the island and press **⌨** (it shows next to the
gear), or right-click the island: **Type a task…**. A text bar opens under the top row; type the task and press
Enter, or Esc to close it. What you type works like what you say: a new task when nothing runs, and a change of the
running task while one runs (the task holds still while the bar is open). The island takes the keyboard only while
the bar is open; after that your typing goes to the app below again. If nobody types for a minute, the bar closes
by itself.

Typed words never answer a question. When OpenView asks, the bar closes, and only Do it, Cancel, their keys, a
spoken yes or no, or the phone answer it. Typing "no" or other words still counts as no.

After a task that changed files, the island shows **Undo** (also in the right-click menu: **Undo last task**). It
does the same as saying "undo that": the files go back as they were before the task. The phone has its own Undo
button. On Windows, the corner panel offers **Type a task…** and **Undo last task** in its menu.

`openview start --typed` still works: you type tasks in the terminal and the microphone stays off.

### Without a model: local commands and show numbers

The welcome window has **Skip for now (local commands only)** next to the cloud and local models (in settings:
Model, Brain, *None yet*; on the command line `--model none`). Then nothing is sent anywhere, and these work at
once, with no model and no key:

- quick commands: "scroll down", "next tab", "go back", "click Sign in", "press Enter", "go to wikipedia.org";
- **show numbers**: every control of the window in front gets a small numbered tag. Then "click 4", "double click
  2", "right click 7" or "type into 3 Dear Sam" acts on that control. "hide numbers" takes the tags away. The
  numbers come from the accessibility tree, or from the words read in the picture when a program tells nothing. If
  the screen changed so much that a number cannot be found again, OpenView says so and asks you to show the
  numbers again; it never guesses;
- a circle around a named control: "show me the Save button", "where is the Search field".

A numbered click is an ordinary step: the safety gate judges it, and "click 5" on a Send button still asks first.
"click 3" is a number only while numbers are shown; otherwise it is the button named 3, as on a calculator. Show
numbers works with a model too. Anything else says that it needs a model, and where to add one.

### Dry run

`openview start --dry-run` (or `openview run "..." --backend desktop --dry-run`, or `openview mcp --dry-run`) lets
the model plan on your real screen and shows each step: a ring and a label where it would click or type, and the
step on the island. No click, key, typed text, program start or file change reaches the computer. Steps are not
asked about; the plan notes the ones it would have asked you about. (A question whether the model may see a window
you hide, or which browser to use, can still come: the model plans from what it sees.) Each planned step is written
to the session log, and `openview run` prints the list at the end. The screen does not change in a dry run, so a plan of many steps is the
model's guess about what comes next; it stops after 15 steps.

### In the background (Linux)

`openview run "..." --background` (and `openview mcp --background`) does the task in a desktop of its own: a second
KWin with no screen, 1280×800, with its own input, screen share and accessibility bus. Your pointer, keyboard and
windows stay yours while it works. On your screen there is only the island, with a small live picture of the
background desktop (a new one every second; click it to make it bigger), Stop, and the questions. A question says
that it is about the background desktop and waits for your click, as always.

The programs it opens there get your real home folder, so they work on your real files, and the folders you protect
get their snapshot before the task as always. The browser there uses a profile of its own
(`~/.local/share/tandem/background-browser`), so it has none of your logins; your own browser stays on your desktop.

Tested on 20 December 2026 in the walled test desktop (`tests/background_live.py`): a task clicked a button and typed
into a page in the background desktop, the window on the visible desktop got nothing, the pointer did not move, and
the island showed up on the visible desktop with the live picture. The question on the island is tested offline only
(`tests/test_fast_paths.py`), and `mcp --background` has not run live. `--background` is only for `run` and `mcp`:
one program can read one accessibility bus, and a voice session also needs your own desktop.

### Coding agents (MCP)

`openview mcp` serves OpenView over MCP (JSON-RPC on standard input and output) to coding agents such as Claude
Code, Cursor, Codex and Kiro. `openview mcp --print-config` prints the lines to paste into each of them;
[SKILL.md](../SKILL.md) has the details. The tools:

| Tool | What it does |
|---|---|
| `observe_screen` | the window titles and the window in front as elements with ids, and (if asked) its masked picture |
| `run_task` | a whole task in plain words; returns when it ends or after `wait_seconds` |
| `task_status` | idle, running, `awaiting_confirmation` with the question, or the last result |
| `stop_task` | the Stop button |
| `execute_action` | one step, judged by the safety gate; an undo point first if it may change something |
| `list_snapshots`, `rewind_task` | undo points, and undo (the user is asked first) |

The client is never the user. Every risky step waits for your yes on the island (or the phone), and no tool, no
text a client sends and no key it presses can give that yes. While a question waits or a task runs, the client's
own steps and undo are refused. A client's own step counts as something you did not ask for, so a risky one always
becomes a question. Only one OpenView runs at a time: quit the app before a client starts `openview mcp`.

### Fewer model calls: the change gate and the direct way

**The change gate.** After each step OpenView waits until the screen is still before it looks again. When the screen
still moves at the end of the usual wait (a spinner, a progress bar, "Loading…", "Please wait"), it keeps waiting, up
to 2.5 s more, until the elements and the picture hold still. When the model asks to wait and nothing changed in that
time, OpenView waits once more by itself before it asks the model again.

**The direct way.** Some requests are exact enough for OpenView's own tools, with no model and no clicks:

- files: "move report.pdf to Documents", "copy ~/a.txt to ~/Desktop", "rename notes.txt to old-notes.txt", "make a
  folder called Receipts in Documents", "delete old.log" (to the trash). The file must be found once, and only once;
- reading a folder in your home folder: "list the files in Downloads", "how many files are in Pictures", "how big is
  video.mp4";
- the clipboard: "make the clipboard upper case", "trim the clipboard", "remove the line breaks from the clipboard"
  (needs `wl-clipboard` or `xclip`);
- a spreadsheet in front: "set B3 to 42", "put Total in cell A10";
- a field by its label: "type Sam into the Name field", "fill the Email field with sam@example.org".

Each one is an ordinary step: the safety gate judges it, and a file change gets the task's snapshot, so "undo that"
works. Anything that does not match exactly, in English, goes to the model as before ("set A1 to bold" does too).

Measured with `bench/fast_paths.py` and scripted models (`eval/results/bench-fast-paths.md`): on a page that loads for
1.5 to 3 s, 12 runs took 36 model calls instead of 51 and 3,144 screen tokens instead of 4,797; the median run took
3.4 s instead of 3.2 s, because the scripted model answers at once and the gate waits instead. Ten requests of the
kinds above took no model call instead of 27 (the fewest a model could need: one action, then done).

### Finding things by look

Settings, Model, **Finding things by look** (`--grounding`) says what may point at a thing that has no name, such as
a gear icon:

| | What it does |
|---|---|
| `auto` (default) | the small model on this computer if it is installed (`openview eyes --find`, 3.4 GB through Ollama), else the cloud model, if it sees pictures |
| `local` | never sends a picture to a cloud model only to point at something |
| `verify` | `local`, and before a click by position that names what it aims at, the small model looks for that thing too. A click more than 40 px (or 5% of the screen width) away from it is not made, and the model is told why |

Without `openview eyes --find` there is nothing on this computer to point or check with: `local` then points at
nothing by look, and `verify` lets the model's clicks through as before.

### When the screen moves while the model thinks

Seconds pass between the picture the model decides from and the click. OpenView looks again right before it presses:

- **A listed button** is asked for again: where is it now, what does it say? If it moved, the click goes along. If it is gone or says something else, nothing is clicked and the model is told why. On a web page OpenView also asks the browser what is at that point, and looks whether the button's words are drawn there, because Chrome can name old places. If one of the two disagrees, the button is pressed through the browser instead of with the mouse. If something new came in front of it, nothing is pressed and the model looks again.
- **A place in the picture** has nobody to ask, so the picture itself is the witness. While the model thinks, OpenView keeps small gray copies of what the screen shows. They stay in this computer's memory: every look starts anew, after 90 seconds without a click they go, and nothing is left when the task is over. It follows the thing through them, checks in full size that it is the same one and not one of ten equal buttons, and clicks where it is now.
- **Something that keeps moving** is followed live, and the click goes to where it will be when the button is pressed. How far ahead that is, OpenView measures by itself from its ordinary clicks: the time until the picture changes under the pointer. What it saw turn at a wall, or go around in a circle, it expects to do that again.

If it is not sure, it does not click. The model gets the reason ("several places look the same", "it looks different now") and looks again. The pictures are not compared for clicks inside a game and for clicks you ask for directly ("click 3"): the first would never stand still, the second come at once.

Measurements, registered tests (the failed ones too) and limits: [docs/research/click-check.md](research/click-check.md). To try it yourself, or another agent: open [`bench/moving_test.html`](../bench/moving_test.html) in a browser and tell the agent the sentence on that page. It counts the hits by itself.

### Timers, reminders and "tell me when ..."

| Say or type | What happens |
|---|---|
| "set a timer for ten minutes", "a pasta timer for 12 minutes" | counts down on the island, rings, says its name |
| "how much time is left", "add five minutes to the timer", "cancel the timer", "snooze" | |
| "remind me at five to call the bank", "wake me at seven" | told by voice, on the island and as a notification; "every weekday at eight ..." comes again |
| "at six, close my browser", "every Monday at nine open the report" | the task starts by itself then; its risky steps ask as always |
| "tell me when the download is done" | watches your Downloads folder |
| "tell me when it says finished", "tell me when this changes" | reads the window in front from now on, also behind other windows; leave it open (Wayland) |
| "tell me when the command is done" | watches the program that runs in the terminal in front (Linux) |
| "what timers do I have?" | the list |

No model is needed and nothing leaves your computer. OpenView has to be running: what came due while it was closed, it tells you at the next start.

### Talking to it

OpenView says "On it" as soon as it has your task. If a task takes longer, it says "Still working" and the step it is on, after about 20 s and again after about 55 s, unless it is waiting for your answer. If a free model is full, it says that it is waiting. Longer answers are spoken sentence by sentence: the first sentence plays while the next one is being made. Time from answer to first sound, measured with `bench/tts_first_sound.py` (CPU busy with another test): 5.4 s → 1.2 s for a 130-character answer, 2.9 s → 0.6 s for 110 characters, 1.1 s → 0.7 s for 46. Choose the voice and speed with `--voice` (af_heart, af_bella, af_nicole, am_michael, am_fenrir, am_puck, bf_emma, bm_george) and `--voice-speed 0.7-1.5`, or in settings.

Listening runs on this computer. Nothing you say leaves it as sound; the words of a task go to the model you chose. The speech models are NVIDIA's
Parakeet TDT, in two sizes (settings: Voice, *Listening*, or `--stt`); the first start downloads the one you use.

| | **Quick** (default) | **Exact** (`--stt exact`) | Whisper base.en (used until 22 December 2026) |
|---|---|---|---|
| words wrong: 400 recordings of people reading English (LibriSpeech, test-clean) | 2.4% | 1.9% | 4.9% |
| words wrong: 240 recordings of South Asian English, 28 speakers (Common Voice) | 9.0% | 5.8% | 19.7% |
| 36 spoken commands heard exactly (synthetic voices, half of them with noise) | 29 | 32 | 31 |
| time for one of those commands | 0.12 s | 0.27 s | 0.81 s |
| download, memory | 131 MB, 0.45 GB | 646 MB, 1.5 GB | 145 MB, 0.35 GB |

Measured on a Ryzen 5 3600 without a graphics card, 4 threads; the commands with `bench/stt_compare.py`. A microphone across the room does worse than
these recordings.

**Its name.** OpenView looks for "OpenView" in the sound itself, not only in the words that were written down. In 920 pieces of other people's talk it
heard its name 0 times. Say it alone and wait, or say it with the task in one breath; both work.

**How soon.** The words of a plain command ("scroll down") are ready 0.33 s after you stop speaking, those of a whole task after 0.67 s (median of 36 and 20
synthetic sentences, `bench/voice_turns.py`). With a thinking pause of half a second to a second in the middle, 3 of 24 sentences were cut in two; without one, 1 of 20. OpenView waits longer when the words so far cannot be the end ("send the report to ..."), so you can think in the middle of a sentence.

**"Stop"** acts while you are still speaking. Because of that a sentence such as "OpenView, stock prices ..." must not be cut off after its first sound: in
440 recorded sentences of real people behind a spoken "OpenView", read again every 0.2 s while they were being said (4,731 readings), none was taken for a stop.

**A TV or guests.** Talk that is not for OpenView holds a running task only until OpenView knows better, 4 s at most. After two remarks in a row, or
one that does not end, the room counts as noisy for two minutes: then only sentences with its name count, a "yes" needs the name too, and nothing the
room says is sent anywhere or written down. With a voice from the loudspeaker 6 to 12 dB quieter than the person, it noticed 16 of 16 calls and understood
13 of them exactly, about 2 s after they were said. As loud as the person, it noticed 4 of 8 (`bench/voice_tv.py`).

**The speech models are other people's work.** [Parakeet TDT](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) by NVIDIA (the small one together with
Suno.ai), CC-BY-4.0, in the ONNX form made by OpenVoiceOS and istupakov. [Silero VAD](https://github.com/snakers4/silero-vad), MIT, finds where speech begins and ends.

**Talking over it.** Without echo cancellation the microphone is muted while OpenView speaks (otherwise it would hear
itself): say "stop" after it finishes, or press Stop. On Linux with PipeWire, echo cancellation keeps the microphone
open (`--echo-cancel`; settings: Voice, *Talk over OpenView*). `auto` uses an echo-cancel pair that PipeWire already
has, `load` switches PipeWire's WebRTC canceller on for this session and off again when OpenView ends, and `off`
mutes. `openview doctor` says which one you have. OpenView then plays its voice into the canceller and listens to the
cleaned microphone. Words said over its voice make it go quiet (0.2 to 0.6 s after "No, the other one" ended, median,
in the measurement below), and "stop" acts on its first words, before the sentence is over. To tell you from what is left of its own voice, a person over it must be 2.5 times as loud as the
loudest part of that rest in the first half second of the answer, and its own words coming back are taken out of what
was heard.

Measured with `bench/fast_paths.py` on 21 December 2026 (`eval/results/bench-fast-paths.md`): synthetic voices (three
Kokoro voices) speak 2 s into OpenView's own 7.8 s answer while a task runs, and that answer is mixed in, turned down,
as the echo a canceller leaves.

| | "Stop." heard over its voice | task stopped after the word ends (median) | "No, the other one" taken as a correction | stops or cut-offs from its echo alone |
|---|---|---|---|---|
| muted (before) | 0 of 3 | not heard: wait about 5 s for it to finish, then say it again | 0 of 3 | - |
| echo cancellation, no echo left | 3 of 3 | 0.99 s | 3 of 3 | 0 of 3 |
| echo cancellation, -30 dB left | 3 of 3 | 0.84 s | 3 of 3 | 0 of 3 |
| echo cancellation, -20 dB left | 3 of 3 | 0.83 s | 3 of 3 | 0 of 3 |

This measures OpenView's side only. How well PipeWire's canceller works with a real microphone and speakers in a
room is not measured yet, and Windows still mutes the microphone while OpenView speaks.

### A bigger model in the cloud (optional)

The local model is the default and nothing leaves your computer. If you have a DeepSeek API key, you can use their model instead:

```bash
.venv/bin/openview key                                        # asks for the key, does not show it
.venv/bin/openview start --mode drive --model deepseek        # deepseek-flash, sees the screen
.venv/bin/openview start --mode drive --model deepseek-pro    # deepseek-v4-pro, gets the text only, no pictures
```

With every step OpenView then sends DeepSeek your task, the text and picture of the window in front, and the names of the files in the protected folders. Blackout rules and hidden password fields apply as usual, and your voice is still turned into text locally. It never switches to the cloud by itself. The key is stored in `~/.config/tandem/deepseek-key`, readable only by you. The results above are for the local model. One cloud model has been tried on the same 40 tasks, `deepseek-v4.1-flash-1214-free` through a reseller and without pictures: 35 of 40, median 53 s per task ([details](../eval/RESULTS.md)). DeepSeek's own API has not been tested.

If your key comes from another service with an OpenAI-style API, name its address and the model as that service writes it:

```bash
.venv/bin/openview key --api-url https://api.example.com/v1 --api-model deepseek-v4.1-flash
.venv/bin/openview start --mode drive --model deepseek
```

The key then goes only to that address. Pictures are not sent unless you add `--pictures`, because many such services do not accept them. The operator of the service can read everything OpenView sends. `openview key --delete` removes the key and the address.

More than one service can be saved. Each has its own key, which goes only to its own address. When the one in use refuses for good (no balance, key refused, too many requests, not reachable), OpenView says so and goes on with the next one:

```bash
.venv/bin/openview key --name numes --api-url https://api.numes.ai/api/v1 --api-model deepseek/deepseek-v4.1-flash:free
.venv/bin/openview key --list                                 # the order they are tried in
.venv/bin/openview start --model deepseek --service numes     # start with numes, the others after it
.venv/bin/openview key --name numes --delete
```

When the one in use is only slow (no answer after 3 seconds, or 6 when the model is to think first), the same question also goes to the next saved service **with the same model**, and the first good answer counts. If the second service is sooner twice in a row, it is asked first from then on. So your screen can reach both services, and a slow step can be paid twice. It is never another model, and `TANDEM_SECOND=off` switches it off.

A request the service rejects as malformed is not passed on to the next one. Benchmark runs (`TANDEM_SERVICE=numes`) stay on the one service they name.

### Live mode

`openview start --model live` keeps a Gemini Live session open while a task runs and streams the window in front into it, one frame a second (the most Gemini Live takes), so the model also sees what happens between its steps. Every action still goes through the same questions, hidden windows and undo. Hidden windows are painted over in the video too, and the stream stops when the task ends. Your voice stays on your computer.

First measurement (20 December 2026, hard tasks 1, 4 and 5 in the walled test desktop, `gemini-live-1`): **3 of 3** done right, 1 to 3 seconds per step. The same model got 2 of 3 on tasks 1 to 3 in an earlier run. These are tasks we had seen before, so this is a first look, not a score.

What it costs: Gemini bills the whole session memory again on every turn. OpenView keeps only the last ~24,000 tokens (`TANDEM_LIVE_KEEP`). Measured: **46,000 to 233,000 input tokens per task** (mostly the screen's text, a few thousand for the video), about 13,000 per step. At Google's paid rate for `gemini-live-1` ($0.75 per million text tokens in, $1.00 for video) that is roughly **$0.03 to $0.18 per task**. A free Gemini key ran all of these.


#### Other model services: Claude, Gemini, OpenAI, OpenRouter and more

Pick a service, paste its key, pick a model from the list the service itself sends:

```bash
.venv/bin/openview key --providers                            # the services OpenView knows
.venv/bin/openview key --provider gemini                      # asks for the key, lists Gemini's models, you pick one
.venv/bin/openview key --provider anthropic                   # Claude; press Enter at the key to use your sign-in
.venv/bin/openview key --provider ollama --api-model qwen3    # a model server on this computer, no key
.venv/bin/openview start --model cloud --service gemini       # start with it; the other saved services stay as fallbacks
.venv/bin/openview add-service                                # the same in a window (also in OpenView settings)
```

Known services: Anthropic (Claude), OpenAI, Google Gemini, OpenRouter, Groq, Mistral, DeepSeek, xAI, Together, Fireworks, Ollama and LM Studio on this computer, runcomputer.id, numes.ai, freepi.ai, and any other address with an OpenAI-style API. Only runcomputer.id and numes.ai have run real tasks; the others share the same code path and are tested against stand-in servers only, and the app marks them "not tried yet". Whether pictures are sent is guessed from the model's name and can be switched.

- **Claude** goes through Anthropic's own Python SDK (`pip install anthropic`), not an OpenAI-style address. Sign in once with `ant auth login`, or set `ANTHROPIC_API_KEY`, or paste a key. Claude Opus 5.5 and Sonnet 5.5 run with Anthropic's server-side fallback switched on: a step one model declines can be answered by another Claude model. Each step asks for effort "low" to keep steps quick.
- **Gemini** goes through Google's OpenAI-style address (`https://generativelanguage.googleapis.com/v1beta/openai`). OpenView sends `reasoning_effort` ("none" for 2.5 models, "low" for Gemini 3 and 4, which always think) and does not use JSON mode there, because Google's page does not document it; replies are checked against the schema instead.

A five-task demo in its own folder, `~/OpenView-demo`:

```bash
scripts/contained.sh -- dbus-run-session -- .venv/bin/python demo/live.py --private    # in an invisible session, nothing on your screen moves
.venv/bin/python demo/live.py              # on your own desktop; your open windows are hidden from the model
```

## How it works

```
microphone ─ speech ──┐                       ┌─ screen: portal video, only the front window
                      ├─ agent loop ─ model ──┤  elements: accessibility tree (names, positions)
typed line ───────────┘      │                └─ windows, mouse: KWin script
                             │
        safety gate ─ you said it? screen said it? can it be undone? ─ ask / block / do
                             │
        mouse and keyboard (portal) ─ wait until the screen is still ─ check the result
```

For common jobs the model names the goal of a step ("move these files there", "replace this text", "choose Large in this list") and OpenView does the clicks and keys, then checks the result. For everything else it picks elements by number from the accessibility tree and points at the picture only when something has no name. A small local model does that well (19 of 20 in `docs/research/m0/RESULTS.md`), and it keeps one step at about 3 seconds.

| File | Job |
|---|---|
| `tandem/agent.py` | the loop: look, decide, gate, act, wait, check |
| `tandem/hands.py`, `tandem/textedit.py` | the named actions: files, text, forms |
| `tandem/safety.py` | the gate and the record of what you really said |
| `tandem/brain.py`, `tandem/cloud.py` | the local model and its prompts, the optional cloud model (DeepSeek or a compatible service) |
| `tandem/donecheck.py`, `tandem/rewind.py` | proof at the end, undo |
| `tandem/aim.py`, `tandem/follow.py`, `tandem/lead.py` | right before a click: is the thing still there, where did it go, where will it be |
| `tandem/speech.py`, `tandem/voice.py` | from sound to words, on this computer |
| `tandem/later.py` | timers, reminders and "tell me when ..." |
| `tandem/backends/wayland.py`, `tandem/a11y_linux.py` | eyes and hands on Wayland |
| `tandem/backends/windows.py`, `tandem/a11y_windows.py`, `tandem/win32.py` | eyes and hands on Windows |
| `tandem/backends/polled.py` | the pictures of the screen where it does not say when it changes (Windows, X11) |
| `tandem/session.py`, `tandem/voice.py`, `tandem/overlay.py` (`overlay_tk.py` on Windows) | voice, interruptions, the panel |
| `tandem/phone.py`, `tandem/phone_page.html` | the phone link: pairing, HTTPS server, the phone page |
| `scripts/wayland_sandbox.sh` | a private, invisible KDE session for tests |
| `scripts/contained.sh` | the wall around it: no drives, no home folder, no system bus |

## Tests

```bash
.venv/bin/python -m pytest -q tests                  # every offline test (about 1,900; nothing on your screen moves)
.venv/bin/python eval/freeze.py check 4              # what changed since the last evaluation (its code is in eval/frozen-4-code.tar.gz)

# the desktop tests start only behind the wall (needs bubblewrap)
W="scripts/contained.sh -- .venv/bin/python"
$W tests/wayland_backend.py            # real apps in a private KDE session
$W tests/blackout.py                   # what the model must never see
$W tests/moving_page.py                # a page that moves before the click, a message that comes in front of a button, a screen share that ends
$W bench/moving_targets.py firefox     # buttons that keep moving: how many clicks hit (also: chrome)
$W tests/later_live.py                 # "tell me when it says ..." with a window behind another one
$W tests/changes_window.py             # what changed after a task, line by line, and putting one file back
$W tests/rewind_user.py                # undo while you save files of your own at the same time
$W tests/everyday_desktop.py           # the everyday requests that need no model
$W tests/app_start.py                  # starting, a second start, quitting
$W tests/guide_ring.py                 # guide mode points and never clicks
$W tests/move_files.py                 # moving, copying and trashing files for real
$W tests/hands.py                      # renaming, editing text, web forms, drop-downs
$W tests/rewind_random.py 100          # 100 random edit sessions, all undone
$W tests/own_chrome.py                 # your own open Chrome, its tabs and profiles
$W tests/drawing.py                    # arrows, circles and notes sit where they should
# the phone: headless Chrome plays a phone (spoken task, question, undo, stop); needs --see for node and the voice models
scripts/contained.sh --see NODE_DIR --see ~/.cache/huggingface -- .venv/bin/python tests/phone_demo.py [shots_dir]
# the windows (welcome, settings, add a service, phone pairing), clicked through the accessibility tree
scripts/contained.sh -- .venv/bin/python tests/ui_flow.py
$W tests/sight.py                      # words read from the picture where a program tells nothing
$W tests/suggestions.py                # forms whose browser offers earlier entries over the next field
$W tests/panes.py                      # settings scrolled out of sight in KDE programs (needs designer6)
$W tests/layouts.py                    # German, French, Russian and American keyboards
$W tests/voice_session.py              # spoken task, interruption, stop, undo (add --see for the voice models and node)
$W tests/record_demo.py                # the demo recorder: picture, captions, inset, and the agent's own view stays fresh
$W tests/island_typing.py              # the island's text bar and Undo button
$W tests/numbers_live.py               # show numbers, click N, type into N and a dry run on a real window, no model
$W tests/mcp_live.py                   # the MCP server on a real window: a client cannot answer the island's question
$W tests/background_live.py            # --background: the task works in its own desktop, your pointer and window stay untouched
```

The MCP server, show numbers, dry runs, the island's text bar and the mouse speed also have offline tests:
`.venv/bin/python -m pytest tests/test_mcp.py tests/test_local_tools.py`. Talking over OpenView, the change gate, the
direct way, grounding and the background desktop's parts: `tests/test_fast_paths.py`. The check right before a click: `tests/test_aim.py`,
`tests/test_lead.py` and `tests/test_polled.py`. Timers: `tests/test_later.py`. Their before and after numbers:
`.venv/bin/python bench/fast_paths.py`, and the capture cost behind the wall with
`scripts/contained.sh -- .venv/bin/python bench/fast_paths.py --desktop --no-voice`. Both write
`eval/results/bench-fast-paths.md`.

Do not run the test desktop in any other way. A separate home folder is not enough: KDE's file manager shows the trash of every mounted drive, and on 16 December 2026 a test run restored three of the developer's own deleted files from it.

## Limits

- Tested on one Linux machine; for Windows under Wine and by the automated desktop test on GitHub's Windows machine (`.github/workflows/windows.yml`). GNOME and other compositors are not supported.
- It knows file manager, text editor, browser and LibreOffice best. Other programs work as far as their accessibility tree tells what is on the screen; the rest is read from the picture, as words.
- A model that gets no pictures (the text-only cloud models) cannot judge photos or drawings.
- Moving the mouse pauses it, and on KDE Wayland typing does, too. On X11 and Windows only the mouse counts. If another window comes to the front, it stops and looks again before it types.
- Without echo cancellation, and on Windows, it does not hear you while it is speaking. With PipeWire's echo cancellation (`--echo-cancel`) you can talk over it, but that was measured with synthetic sound only. The Stop button, the shortcut and the mouse always work.
- Undo covers files in the protected folders. It cannot take back a sent form.
- The guard lowers the risk of planted instructions; it does not remove it. Do not point an agent at accounts you cannot afford to lose.
- A 4-billion-parameter model makes mistakes that a larger one would not.

MIT license. The idea of a fast voice agent for the desktop was made popular by OpenAI's Skydive for macOS. OpenView is an independent project, written from public descriptions only, and shares no code with it.
