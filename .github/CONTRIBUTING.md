# Contributing to OpenView

Thanks for looking. OpenView is a young project with one developer so far, and almost every part could use help. This page says how to get it running, how to test a change without risking your own files, and where help is most useful.

## Get it running

```bash
git clone https://github.com/MFaiqKhan/OpenView.git && cd OpenView
scripts/install.sh            # checks what the desktop needs, makes .venv, adds the menu entry
openview doctor               # what works on this machine and what is missing
openview key --provider NAME  # a cloud model (optional; without one OpenView uses a local model through Ollama)
openview start --typed        # type tasks instead of speaking
```

This is for Linux: KDE Plasma 6 on Wayland and Python 3.12 or newer. For a Mac see below. Other desktops are the most wanted contribution (see below).

## On a Mac

The Mac version is worked on in the branch `macos`. You need macOS 14 or newer and Python 3.12 or newer.

**Once.** Use the address of your own fork if you cannot push to this repository:

```bash
git clone -b macos https://github.com/MFaiqKhan/OpenView.git && cd OpenView
bash scripts/install-mac.sh
.venv/bin/python -m pip install pytest pytest-timeout
```

GitHub does not take your account's password for a push. The easy way is its tool `gh`: `gh auth login`.

**For every change:**

```bash
git switch macos && git pull                     # start from the newest code (in a fork: press "Sync fork" on GitHub first)
git switch -c short-name-of-the-change           # your own branch
# change the code, then try it: .venv/bin/openview quit, and open OpenView again
.venv/bin/python -m pytest -q tests/test_*.py    # offline, several minutes
.venv/bin/python tests/mac_desktop.py            # on your real desktop, see below
git add the-files-you-changed
git commit -m "What is better now, in one sentence"
git push -u origin short-name-of-the-change
```

Then open a pull request and choose **`macos`** as its base; GitHub suggests `main`. The Mac tests (an Apple chip and an Intel one) and the Windows tests run
by themselves. In a fork, somebody here may have to allow the first run. What the Macs showed is at the bottom of the run's page under "Artifacts". A
job that was cancelled after 15 minutes has most likely found no free Mac: run it again.

`tests/mac_desktop.py` takes over the mouse and the keyboard for some minutes and opens windows of its own; it works in a new folder. Save your work, and
do not touch the Mac until it is done. Your terminal needs Accessibility and Screen & System Audio Recording in System Settings > Privacy & Security.
Parts of it can be run alone, for example `--only editor,web`.

Never commit keys or session logs: a log holds the text of the windows OpenView looked at.

## Test without risking your files

On Linux, run the desktop tests only behind the wall:

```bash
.venv/bin/python -m pytest tests/test_offline.py tests/test_mcp.py tests/test_local_tools.py tests/test_fast_paths.py tests/test_bug_hunt.py   # fast, no desktop needed: run this before every pull request
scripts/contained.sh -- .venv/bin/python tests/hands.py # real programs in a private KDE session
```

`scripts/contained.sh` starts a private desktop with no access to your home folder, your drives, your trash or your real session. Please do not test the agent on your own desktop with a separate home folder instead. KDE's file manager shows the trash of every mounted drive, and on 16 December 2026 a test run restored three of the developer's deleted files from it.

The guide's [Tests](../docs/GUIDE.md#tests) section lists every desktop test.

## What a good pull request looks like

- **One change, with a test that fails without it.** Most of OpenView's bugs were found by running real tasks and reading the session log (`~/.local/share/tandem/sessions/*/events.jsonl`). A test that rebuilds that case is worth more than the fix.
- **The safety gate (`tandem/safety.py`) changes only with a test on both sides:** a case that must still be asked about, and the case that no longer needs a question.
- **Numbers in the README come from a run anyone can repeat.** Say which tasks, which model, how many runs, and whether the tasks had been seen during development. Runs on tasks you tuned on are fine, but call them that.
- Plain names and short functions. Comments say why, not what.

## Where help is most useful

| Area | What is needed | Where to start |
|---|---|---|
| **GNOME and other desktops** | OpenView has only been run on KDE Plasma 6 (Wayland). GNOME needs its own way to read window positions and to move the pointer. | `tandem/backends/wayland.py`, the KWin script in it |
| **X11** | The X11 backend is written but has never run. | `tandem/backends/x11desktop.py` |
| **Real Windows** | Windows has been tested only under Wine. A run of `tests/windows_desktop.py` on a real Windows 10 or 11 PC, with its output, would help a lot. | `scripts/pack-windows.sh`, `tandem/backends/windows.py` |
| **Benchmarks** | OSWorld runs through `bench/osworld/run.py`. More runs with other models, and WindowsAgentArena, are welcome. | `bench/` |
| **Other languages** | Voice, the wake word and the gate's word lists are English first. | `tandem/voice.py`, `tandem/safety.py` |
| **Known problems** | Each item in [KNOWN_ISSUES.md](../docs/KNOWN_ISSUES.md) is a possible first issue. | |

## Reporting a bug

Open an issue with:

1. what you asked for, word for word;
2. what happened, and what you expected;
3. your desktop, your distribution and the model you used;
4. if you can, the session's `events.jsonl`. **Read it first:** it holds the text of the windows OpenView looked at, which can include private things. Remove what you do not want to share.

## Security

If you find a way to make OpenView do something harmful from text on a web page or in a file (a planted instruction), please open an issue titled "Safety:" with the page or file that does it. These reports are the most valuable kind.

## License

By contributing you agree that your contribution is published under the MIT license of this project.
