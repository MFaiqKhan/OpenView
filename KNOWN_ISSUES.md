# Known issues

What OpenView cannot do yet, or does wrong in cases we know of. Updated on 23 December 2026. What was fixed is in [CHANGELOG.md](CHANGELOG.md).
Every number of tests and seconds comes from one computer (KDE Plasma 6.7 on Wayland, one monitor at 100%), unless it says something else.

## Safety

- **A browser window whose pictures always come very late** (about 0.2 s; seen once in Chrome while the graphics card was busy): clicks on fast
  things land about 0.1 s behind them. OpenView learns the delay from its own clicks, but only up to 0.16 s. 3 of 12 missed there.
- **Window titles.** The titles of all open windows that are not blacked out go to the model, not only the window in front.
- **What the question before an order shows.** The total, if the page says "Total" with an amount next to it, the filled-in fields, the chosen
  options and the ticked boxes of that form. A product that only stands beside the form is not in it.
- **"Confirm" with a saved card.** A plain "Confirm" or "Continue" is asked about when the page shows a masked card number and a price, or when
  OpenView typed something on an earlier page of the same form. If the page shows neither, it is not asked about.
- **A plain "yes" of somebody else** in a quiet room still answers an open question. In a noisy room (a TV, other people talking) only
  "OpenView, yes" counts. "Stop" and "cancel" count from anybody.
- **Private text packed into a web address** is recognised as plain text, with percent signs and as Base64. Encrypted or split into pieces it is not.
- **Your main folders cannot be emptied by a terminal command**, at any access level, even if you ask for it. The file actions can: they use the trash. OpenView reads the command for this, not its effect: 249 spellings are tested, but a script it did not write can still do it.
- **Questions about trash and sending** still go to you when only the wording was missed ("the folder can go"). That is safe, and one question more
  than needed.
- **What a paste contains** is known on Linux with `wl-clipboard` or `xclip` only. Without them, and on Windows, pasting into a page asks.
- **Your own browser.** After a yes, the model can read the open page and the names of the tabs in that window. Orders hidden in a page then meet
  an agent that is logged in as you. The safety questions are the same as in the separate browser; they have not been tested against attacks in a
  logged-in one.

- **Private text in a web form.** OpenView compares what it types into a page with what it read in your files. In our own test it missed 7 of 58
  ways to hide private text, mostly split into pieces or reworded.
- **Harmless commands that ask.** 4 of 205 everyday command lines got a question they did not need. A command it does not know ("qls") runs
  under the same rules as any other unknown program.
- **"Accept all cookies"** is pressed without a question if it stands in the way.
- **Full access.** An attachment you did not name goes through if the second model agrees that your task needs it.

## Clicking

- **A click at a place in the picture** is checked and corrected right before it is made (`docs/research/click-check.md`). It is refused, and the model looks again, if the page was zoomed meanwhile, if everything around the thing changed, or if a focus ring all but touches its letters. Something that turns round for the first time right after OpenView aimed is missed. Clicks inside a game are not checked.
- **Chrome's list of buttons can hold old places** for things a script or an animation moved. The click itself is put right; the list the model reads is not. On Windows neither is.

- **Only the part of a long list that is on the screen** can be clicked in some programs. OpenView has to scroll first.
- **A model without eyes cannot judge pictures.** With a text-only cloud model, OpenView reads the words in a picture and nothing else. "The slides
  that show people" fails (OSWorld task 76).
- **"It is not there" is not a usable answer yet** from the model that finds things by look: asked about 54 things that were missing, it noticed
  42, but it also denied 65 of 108 that were there.
- **Seen once, not explained** (24 December 2026, hidden test desktop, Chrome): a button's label had changed half a second before a click by
  position, and OpenView clicked it as if it were the old one. Most likely the new picture had not reached it yet. Seven later runs of the
  same test refused it, as they should. The test now says whether the picture had come.

## Files, pages and undo

- **Undo covers the folders you protect, and only files.** A sent message or a web form cannot be taken back.
- **What a restore point leaves out.** On drives without cheap copies (ext4, NTFS) the first restore point copies your folders, up to 2 GB each: of a
  larger folder the biggest files stay out. Later ones copy only what changed. Files that cannot be read, or that are only a name for something in the
  cloud, are left out everywhere. If OpenView moves, renames or bins a file that was left out, undo still brings it back. If its contents were
  overwritten, they are gone: OpenView asks before it changes such a file, and undo says what it could not bring back. This was tested on btrfs and on
  RAM disks, never on ext4 or on a real Windows drive.
- **Mac, a protected folder with more than 150,000 files and folders:** the deepest part of it is copied only when a step of OpenView names it, or has
  a file in it open. What a program or a script changes there by itself (a command that does not name the folder, dragging with the mouse) is not noticed
  and cannot be undone. A single command that deletes more than 150,000 files is not covered either. Of a folder with more than 5,000 files directly in
  it, the file that a step names is copied; the others are only noted.
- **Deleted with the file manager's own Delete key**, a file comes back with undo, but its copy stays in the trash. What OpenView itself put in the
  trash is taken out again.
- **Changing a text file directly** (without opening it) works for plain text up to 2 MB. A file with several names (hard links) becomes a file of its own.
- **Reading several pages at once** (`read_pages`) exists on Linux only, for Chrome and Firefox, and never ran on X11. A page that needs more than 9 s to
  show anything is left out. PDFs that the browser downloads instead of showing are not read. In Chrome, a PDF embedded in a page is read only after
  it was scrolled into view.
- **The head start** (opening the page or reading the file that your sentence names, before the model is asked) knows English only.
- **"What did you change?"** and "put the budget back" are understood in English only. The lines of a change are shown for text, Word, Excel, OpenDocument
  and CSV files; for others only size and date.
- **The last sentence of a task says what was changed** ("stock.xlsx (D2:D25 filled)") for one or two files, if it fits in a few words. Compared are files up
  to 8 MB and the first 10,000 rows of a sheet. Colors, borders and number formats of cells are not compared; in Word and PowerPoint files how the text looks
  is compared only if the same program saved both versions. What an office program changes by itself when it saves is told like the rest (1 of 121 test files:
  LibreOffice doubled a paragraph).

## Listening

- **English only.** The speech models know no other language. For videos in other languages: `TANDEM_VIDEO_STT=small` and `pip install faster-whisper`.
- **A TV as loud as you.** With a voice from the loudspeaker 6 to 12 dB quieter than the person, OpenView noticed every call in our test (16 of 16) and
  understood 13 exactly. As loud as the person, it noticed 4 of 8 and understood 1. The calls were synthetic voices, the talk behind them real recordings.
- **What the room says** goes to the model with the question "is this for you?" until OpenView takes the room for noisy (two remarks in a row
  that are not for it, or speech that does not end, like a TV). It is not written to the log. A running task waits for that answer for 4 s at most.
- **"Step back"** can sound like "stop" in noise. A stop too many only holds the task.
- **Two microphone inputs.** OpenView listens to the system default only. The panel shows its level and says when it is silent; choose another with `--mic`.
- **Talking over OpenView was measured with synthetic sound only.** `bench/fast_paths.py` mixes Kokoro voices with OpenView's own voice turned down to
  stand for what a canceller leaves (none, -30 dB, -20 dB). PipeWire's WebRTC canceller has not been measured with a real microphone and speakers
  in a room, and not on Windows (there the microphone is still muted while OpenView speaks).
- **Over its voice, a person must be louder than its echo.** In the first half second of each answer OpenView measures what is left of its voice in the
  microphone, and a person must then be 2.5 times as loud as its loudest part. Nobody can talk over it in that first half second. A person far from
  the microphone, or a canceller that leaves much of the voice, is not heard until OpenView is quiet (as without echo cancellation).
- **OpenView's own words are taken out of what it hears while it speaks.** A person who repeats two or more of its words in its order at that moment is
  not heard there ("... in a note" said over "Should I write them in a note?").

- **A dictation is cut when OpenView's own voice begins** in the middle of it: the words before that are lost.
- **Talking to somebody else right before a request.** Said 0.7 s before "OpenView, ...", such words cut 3 of 12 requests; from 1.5 s on none of 12.
- **Timers and "tell me when ..." need OpenView running.** What came due while it was closed is told at the next start. "Tell me when this
  changes" reacts to any change, also a clock or an advertisement, and watching a window works on Wayland only. New messages cannot be watched for.
- **Undo with very many files** takes its time: 8.9 s for 6,000 changed files.

## Taking over, and the screen

- **The first second after a task is given**, a short movement of the mouse does not count as taking over, because the hand is often still on it.
- **Typing counts as taking over** wherever Wayland reports that somebody uses the keyboard (`tandem/input_watch.py`; OpenView learns that a key was
  pressed, never which). That needs a small helper, built at the first start with `gcc` and `wayland-scanner`. Without them only typing that a program
  reports as new text counts, and not in terminals. On X11 only the mouse counts.
- **Several monitors** were tested in a hidden KDE desktop with two virtual monitors only: clicks, marks, a monitor that is switched off or
  scaled during a task. Not with real ones, and not with different scales.
- **Island keys and dragging were tested on KDE Wayland only.** On X11 dragging uses other code that has not run yet, and the answer keys are not
  registered there.
- **Dragging right after pointing.** The gear and the X appear when the pointer rests on the island, and the island grows to make room. A press
  within about half a second of pointing can move the island once by up to about 30 px.
- **A Chrome started while accessibility was switched off on the desktop cannot be read**, and a background Chrome ("continue running background
  apps") keeps it that way after its windows are closed. Switch accessibility on once (README, "Your own Chrome") and restart Chrome. With it on,
  OpenView asks the open Chrome for its content and can use it at once (tested with Chrome 130 and 156 and VS Code).
- **Only Chrome was tested as the user's own browser** (Chrome 156, KDE Wayland). Firefox, Edge and Windows use the same code and were not tried.

## The game player

- **`play` knows Tetris-like games only**: a well of coloured squares on a plain background. Boards drawn with outlines only, pictures or moving
  backgrounds are not read.
- **The bottom of the well must be on the screen.** If the page cuts it off, the player stops ("does not fit on screen"); zooming the page out helps.
- **It does not hold a piece or use the preview**, and it reads every piece from the screen. Only the speeds of the simulated game and one web game
  were tried; faster levels are untested.

## Without a model, dry runs, coding agents (MCP), background

- **The MCP server has not met a real client yet.** It is tested offline (`tests/test_mcp.py`), as a real process over stdio, and on a real window
  and island in a private headless KWin with no model (`tests/mcp_live.py`). It has not run with Claude Code, Cursor, Codex or Kiro, nor on Windows.
- **One request at a time.** A client's `run_task` holds its other calls until the task ends or `wait_seconds` passes. Only one OpenView can run: the
  app must be quit before a client starts `openview mcp`.
- **The text bar was tested on KDE Wayland only** (headless KWin). On X11 it takes the keyboard with a grab that has not run yet; the Windows text box
  (a small window under the island) has not run on Windows.
- **Show numbers trusts the boxes a program reports.** A program that reports wrong places gets tags in the wrong places. At most 99 controls get a number.
- **A dry run sees an unchanged screen.** After the first step the plan is the model's guess. Checks that read the screen still apply: a click on
  Send after typing into an empty field is refused even on paper, because the field is still empty.
- **The gliding pointer** (balanced, deliberate) does not look at the stop key during one glide, at most 0.6 s.
- **The change gate can add up to 2.5 s to a step** on a screen that never holds still (a video, an animation), and one more wait when the model asks
  to wait and nothing changed.
- **The direct way knows English and exact sentences only.** "move the report to Documents" (no file name) and "set A1 to bold" go to the model. A file
  name must match one file only. Cells need a spreadsheet in front. The clipboard needs `wl-clipboard` or `xclip`; without them, and on Windows,
  such a request goes to the model.
- **Grounding `local` and `verify` need `openview eyes --find`** (3.4 GB through Ollama). Without it, `local` cannot point at a thing by its look at
  all, and `verify` checks nothing.
- **Background mode (`--background`) is for `openview run` and `openview mcp` on Linux only.** It needs KWin and the programs of the test desktop
  (`scripts/wayland_sandbox.sh`). Its browser has a profile of its own with no logins. Programs there work on your real files. The question on
  the island was tested offline only, and `openview mcp --background` has not run live.

## Windows

Tested under Wine (Proton 11) and, without a model, on GitHub's Windows machine. Never used on a real Windows PC. The table in the
[guide](docs/GUIDE.md) says what was covered.

- **No settings, phone or changes window.** They are built with a toolkit that Windows does not have, so "Settings…", "Phone…" and "What changed…"
  in the island's menu do nothing there yet. Use the options of `openview start`, `openview phone` in a terminal, and `openview changes --text`.
- **Run under Wine only**: the check of a button right before the click (`tandem/a11y_windows.py`) and the following of moving things (8 of 8 sliding buttons hit). Not run at all: the island coming back after it moved out of the way.
- **Drop-downs in Edge and Chrome keep their choices to themselves until they are opened** (a rule of the browser). OpenView opens one when it needs the
  choices, reads them and closes it; until then the model only sees that there is a drop-down and what it shows now. Tested in Edge on GitHub's Windows
  machine with one simple page, not in Chrome.
- **Keyboard and permission limits.** Windows does not let OpenView type into programs that run as administrator. Windows does not always say so, and
  then the step just has no effect.
- **The new Notepad of Windows 11** may open a file as a tab in a window that was open before. If that window is hidden (`--hide-open-windows`),
  OpenView cannot see the file. Close Notepad first.
- **English names.** New documents are recognised by "Untitled", and some buttons of the Save window by their English names.
- **Store apps and Explorer's file list** are read through UI Automation, which Wine does not have for them. Moving, copying and renaming files does
  not need the list.
- **Several screens.** Only the main screen is seen.
- **A drive without a recycle bin** (USB stick, network drive): deleting is refused. Undo moves what a task had created into OpenView's own session folder.
- **Firefox asks about its terms of use** when OpenView's own profile starts for the first time. OpenView asks you before it clicks "Continue" there.
- **The island's look** was only seen under Wine, which draws the shadow and see-through corners black.

## macOS

New, on the branch `macos`. It has only run on GitHub's Macs (macOS 26 and 15), never on a Mac that somebody uses, and no task with a model
has run there yet. `tests/mac_desktop.py` checks TextEdit, the Save dialog, Finder, the trash, undo, the island, the settings windows and typed tasks.

- **Permissions.** macOS wants two before anything works: Accessibility, and Screen & System Audio Recording (and Microphone for talking).
  The first window asks for them. A copy of the app that was built anew counts as another program, so they have to be given again: the switch in System Settings may still
  look on, for the old copy. “Ask Again” in that window forgets it and asks anew.
- **Not signed.** Without an Apple developer account macOS warns before it opens a downloaded OpenView. Installed with
  `scripts/install-mac.sh` it is made on your own Mac and no warning comes.
- **Questions of macOS itself** ("... would like to access ...") are seen, and OpenView asks you before it answers one.
- **Never tried**: a real microphone in a room, your own Chrome with its logins, several screens, other languages than English, a Retina screen.
- **No listening on Intel Macs.** The listening model does not run there yet. OpenView says so; typing works.
- **Buttons that move, on a slow Mac.** If the pictures of the screen come more than a quarter of a second late, OpenView does not click on
  something that is moving, and says so.
- **Not there on a Mac**: background mode, unlocking the screen from the phone (macOS lets no program do that), echo cancellation.

## LibreOffice can crash after a dialog that stayed open for half a minute (26 December 2026)

Seen in the OSWorld containers (Ubuntu 22.04). OpenView reads a dialog (Format Cells), the dialog stays open for about 28 s because the model thinks, and OK
closes it. Later the benchmark's grader goes to work, and LibreOffice crashes. What was saved before is safe.

- **Where it crashes:** in the accessibility library of the system (`atk-bridge`), while it answers a request for its whole list of things on the screen.
  One entry in that list no longer exists. This was seen in a debugger. How the dead entry gets there is not known.
- **It is not the version of LibreOffice:** 26.8.4 on the same system crashed 3 of 3 times, 7.3 did every time on that path.
- **It needs something after the dialog.** Without the grader LibreOffice did not crash (3 runs), whether OpenView went on working, waited or had quit.
- **Whether newer systems have it is open.** A small test without OpenView did not crash on Ubuntu 24.04 and 26.04, but not on 22.04 either, so it shows nothing.
- With the reading in a process of its own that ended before the wait it did not crash (2 runs). That is not built: every new reader may ask for that list.
