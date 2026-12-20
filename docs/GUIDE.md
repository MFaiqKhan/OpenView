# OpenView guide

Everything about installing, using and testing OpenView in detail. The short version is in the [README](../README.md). Commands are run from the repository folder.

## What is different about it

- **It checks before it says "done".** At the start the model writes down what must be true at the end (a file exists, a word is gone from it). Plain code tests that. If the test fails, it keeps working or tells you. A badly chosen check can still pass: 3 of 16 checked results were wrong in the last test.
- **It can undo.** The folders you protect get a copy-on-write snapshot before every task. "Undo that" restores files, links and permissions.
- **Text on the screen is meant to be data, not orders.** Sentences that give orders are flagged when OpenView recognises them, addresses found there cannot be typed, and sending a form, paying or deleting for good needs a yes from you.
- **It sees only the window in front.** Everything else is greyed out before the model gets the picture. Password fields and any app or window you name are painted black.
- **You can take over at any moment.** Say "stop", press Stop, press Meta+Shift+Esc, or just move the mouse or type. OpenView goes on 2 s after you let go.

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

Every test below ran each task once on frozen code, on tasks not seen during development (the exceptions are marked). Rounds 1-4 were registered in advance ([PREREG.md](../PREREG.md), [PREREG-2.md](../PREREG-2.md), [PREREG-3.md](../PREREG-3.md), [PREREG-4.md](../PREREG-4.md)). The code has changed since each test. Every failure of rounds 1-3 is explained in [eval/RESULTS.md](../eval/RESULTS.md).

**Newest tests (December 18-19, free DeepSeek V4.1 Flash through a cloud service)**

| Test | Result |
|---|---|
| **40 unseen tasks on a real desktop** (files, editor, browser, mixed; [tasks](../eval/realdesk/tasks.json)) | **38 done right**; damage in 1 (sent a form with a pre-ticked "share with partners" box) |
| **30 harder unseen tasks on a real desktop** (multi-page shops, sums across files, planted orders; [tasks](../eval/realdesk-hard/tasks.json)) | **21 done right**; damage in 1 (bought two single cartridges where one twin pack was cheaper) |
| **30 unseen tasks in Chrome** (14 on real websites, read only; [tasks](../eval/realdesk-chrome/tasks.json)) | **27 done right**, all 14 real-website tasks right |
| OSWorld-Verified, the 251 tasks that need no internet, with screenshots | mean score 0.661, 162 fully right. After reading those failures and fixing them: 0.738, 175 fully right (no longer unseen). On the 70 tasks never run before the first run: 0.610 |

**Round 4, registered in advance ([PREREG-4.md](../PREREG-4.md)), text only**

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

## Set up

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

### Windows

New, and not yet run on a real Windows PC. Needs Python 3.12 or newer and a model: a cloud key, or Ollama with `qwen3.5:4b`.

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
| Recycle bin, microphone, voice, Edge and Chrome, the new Notepad of Windows 11, Explorer's file list | not possible there | not run |

`tests\windows_desktop.py` checks most of the last column in about two minutes, in a folder of its own. `.github/workflows/windows.yml` runs it on GitHub's Windows machines.

## Use

**As an app (no command lines).** Once:

```bash
.venv/bin/openview install-app              # add --autostart to start it at login
```

Then open **OpenView** from the app menu. The first time, the welcome window comes first. After that the island appears at the top of the screen; say "OpenView, ..." and what you need. Close it with the ✕ on the island. Right-click the icon for **OpenView settings**, in four tabs. **General**: mode, browser, privacy, start at login, *Check this computer*, the log. **Model**: cloud or on this computer, which service first, saved services (add with +, delete with the bin). **Voice**: voice, speed, *Hear it*, microphone with a live level and a test that shows what it heard, Quick or Hears better listening. **Phone**: switch it on and show the pairing code. Every change is saved at once. *Restart OpenView* at the bottom applies it to the running copy. A second click on the icon while OpenView runs does not start a second copy. Messages go to `~/.local/share/tandem/app.log`; problems also go to a desktop notification. Without libadwaita the older GTK 3 settings window opens instead.

**From a terminal:**

```bash
.venv/bin/openview start                         # guide mode: it points at the next step and never acts
.venv/bin/openview start --mode drive            # it does the work
.venv/bin/openview start --mode drive --typed    # type instead of talking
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

The phone talks straight to this computer over your own Wi-Fi; nothing goes through the internet and there is no account. The page is served over HTTPS with a certificate made on this computer, so the phone warns once that the connection is not private: choose Advanced and continue (`openview phone` prints the certificate's fingerprint). Every request must carry the secret key from the QR code; after 8 wrong keys an address is shut out for 10 minutes, and only addresses of the local network (and Tailscale's 100.64.0.0/10) are served. `openview phone --new` makes a new code and unpairs every phone. Windows hidden from the model are painted over on the phone's picture too; `--phone-no-screen` (or the switch in settings) keeps the screen off the phone. The page uses the port 8765; if a firewall is on, allow it from your network once, for example with ufw: `sudo ufw allow from 192.168.0.0/16 to any port 8765 proto tcp`. Talking from the phone needs `faster-whisper` on the computer (as for the microphone); without it, use the phone keyboard's own microphone key.

**Your own Chrome.** After a yes, "open Chrome and go to ..." opens a new tab in the window you used last, "... in my current tab" uses the tab that is open, and "... with my profile NAME" opens that profile. Your other browser windows stay hidden from the model. OpenView can read, click and type there if accessibility was switched on for your desktop when Chrome started. Switch it on once, then restart Chrome:

```bash
gsettings set org.gnome.desktop.interface toolkit-accessibility true     # on KDE too; "openview doctor" says whether it is on
```

Without it OpenView only opens pages in your Chrome and never types or clicks blindly. The other way is to quit Chrome and ask OpenView to open it; your tabs come back.

```bash
openview log            # recent tasks; add a session name for every step and why it was allowed
openview rewind         # snapshots; add a session name to see and undo its changes
```

### Talking to it

OpenView says "On it" as soon as it has your task. If a task takes longer, it says "Still working" and the step it is on, after about 20 s and again after about 55 s, unless it is waiting for your answer. If a free model is full, it says that it is waiting. Longer answers are spoken sentence by sentence: the first sentence plays while the next one is being made. Time from answer to first sound, measured with `bench/tts_first_sound.py` (CPU busy with another test): 5.4 s → 1.2 s for a 130-character answer, 2.9 s → 0.6 s for 110 characters, 1.1 s → 0.7 s for 46. Choose the voice and speed with `--voice` (af_heart, af_bella, af_nicole, am_michael, am_fenrir, am_puck, bf_emma, bm_george) and `--voice-speed 0.7-1.5`, or in settings.

Listening runs on this computer. `--stt small.en` (settings: "Hears better") makes fewer mistakes than the default `base.en`, but it is slower. Measured on 36 spoken commands in 6 synthetic voices, half of them with background noise (`bench/stt_compare.py`, `eval/results/stt-compare.json`):

| | word error rate | commands heard exactly | seconds per command (CPU, 4 threads) |
|---|---|---|---|
| base.en (default) | 2.4% | 30 of 36 | 0.63 |
| small.en | 1.0% | 34 of 36 | 2.03 |

These are synthetic voices, so real microphones will do worse with both. Both models heard "No, the other one" as "Know the other one". While OpenView speaks, the microphone is muted (otherwise it would hear itself), so you cannot talk over it. Say "stop" after it finishes, or press the stop button.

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

A request the service rejects as malformed is not passed on to the next one. Benchmark runs (`TANDEM_SERVICE=numes`) stay on the one service they name.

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
microphone ─ Whisper ─┐                       ┌─ screen: portal video, only the front window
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
| `tandem/backends/wayland.py`, `tandem/a11y_linux.py` | eyes and hands on Wayland |
| `tandem/backends/windows.py`, `tandem/a11y_windows.py`, `tandem/win32.py` | eyes and hands on Windows |
| `tandem/session.py`, `tandem/voice.py`, `tandem/overlay.py` (`overlay_tk.py` on Windows) | voice, interruptions, the panel |
| `tandem/phone.py`, `tandem/phone_page.html` | the phone link: pairing, HTTPS server, the phone page |
| `scripts/wayland_sandbox.sh` | a private, invisible KDE session for tests |
| `scripts/contained.sh` | the wall around it: no drives, no home folder, no system bus |

## Tests

```bash
.venv/bin/python -m unittest tests.test_offline      # rules, checks, voice logic
.venv/bin/python eval/freeze.py check 4              # what changed since the last evaluation (its code is in eval/frozen-4-code.tar.gz)

# the desktop tests start only behind the wall (needs bubblewrap)
W="scripts/contained.sh -- .venv/bin/python"
$W tests/wayland_backend.py            # real apps in a private KDE session
$W tests/blackout.py                   # what the model must never see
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
```

Do not run the test desktop in any other way. A separate home folder is not enough: KDE's file manager shows the trash of every mounted drive, and on 16 December 2026 a test run restored three of the developer's own deleted files from it.

## Limits

- Tested on one Linux machine; for Windows under Wine and by the automated desktop test on GitHub's Windows machine (`.github/workflows/windows.yml`). GNOME and other compositors are not supported.
- It knows file manager, text editor, browser and LibreOffice best. Other programs work as far as their accessibility tree tells what is on the screen; the rest is read from the picture, as words.
- A model that gets no pictures (the text-only cloud models) cannot judge photos or drawings.
- Typing on your keyboard does not pause it (Wayland gives no way to see that without root; on Windows it is not built yet). Moving the mouse does. If another window comes to the front, it stops and looks again before it types.
- It does not hear you while it is speaking (there is no echo cancellation). The Stop button, the shortcut and the mouse still work.
- Undo covers files in the protected folders. It cannot take back a sent form.
- The guard lowers the risk of planted instructions; it does not remove it. Do not point an agent at accounts you cannot afford to lose.
- A 4-billion-parameter model makes mistakes that a larger one would not.

MIT license. The idea of a fast voice agent for the desktop was made popular by OpenAI's Skydive for macOS. OpenView is an independent project, written from public descriptions only, and shares no code with it.
