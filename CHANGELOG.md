# Changelog

## Unreleased

- Three access levels instead of the "trust my words" switch (`--access careful|normal|full`, Settings > General > Access):
  Careful asks before every risky step; Normal (the old "trust my words") does what your words name and asks about the
  rest; Full never stops to ask. At Full, steps your words cover run straight away, sudo and paying included, with no
  spending limit; steps your words do not cover are left out, never asked about, and listed when the task ends.
  Wiping disks and orders planted by a web page stay blocked at every level.
- The model works like a person with what is on the screen: an app's own buttons and right-click menus before the
  terminal, the terminal only for tasks about commands or files, never a page's HTML to find something it can see,
  and it looks at what it made before going on.
- No step numbers on the island or in spoken updates ("Still working").

Bugs found by reading the code and the logs, and fixed (22 December 2026; tests in `tests/test_bug_hunt.py` and
`tests/moving_page.py`):

- **Clicks on a page that moved.** Seconds pass between the picture the model decides from and the click. A banner that
  came late could push "Buy" to where "Cancel" was, and OpenView clicked "Buy" (shown in Firefox). Right before a click it
  now asks the program where the button is and what it says: it follows a button that moved, and does not click one that
  is gone or says something else.
- **An ended screen share.** If you stopped sharing, or the video service restarted, OpenView went on working from the
  last picture. Now it opens a broken share again, and ends the task with a message if you stopped it. "Go on" shares
  the screen again and goes on, also after the screen was locked.
- **Undo.** Your own save of a file while a task ran is kept aside instead of lost. A task that crashed, or that had no
  restore point, no longer makes "undo" take back something else. Files that could not be read are not taken for new.
  Copies no longer fill the disk, and OpenView says when something cannot be undone.
- **Files.** Two files with one name do not replace each other, half a copy does not stay behind, a failed replacement
  puts the old file back, and names like "Report v2.1" or `a.tar.gz` keep their right ending.
- **Questions.** Talk in the room, or a "yes" that began before the question, is not an answer. Words like "open the
  calculator" after a question start that task instead of answering it.
- **Asking first.** Commands hidden behind quotes, line breaks, menu "Paste" or a file you double-click are recognised.
  Everyday commands that only read ask less. "Write an email but don't send it" does not count as asking to send.
- **Microphone.** It comes back after the sound service restarts or a headset is unplugged. If nothing can be heard,
  OpenView says why. Without a voice or a speech model it still starts and works in writing.
- **Model services.** An answer that cannot be used goes to the next saved service instead of ending the task.
- **Windows and programs.** Two windows with one title are told apart, scrolling aims at the part that shows, a
  terminal can be opened in a folder, and the island comes back after it moved out of the way of a click.
- **Phone.** Only wrong keys that differ count towards the lock, a new pairing code works at once, and a phone that
  disappears in the middle of a sentence no longer leaves the task paused.

## 0.2.0 (21 December 2026)

- Long X threads: each post box is scrolled into sight before it is typed into (a box below the compose window's edge lost the start of its post), and a box X is building again is waited for.
- Your own browser that cannot be read (started while the desktop's accessibility was off, for example by the
  session after a reboot) is closed the clean way and started again by OpenView, readable, with its tabs back; the
  desktop's accessibility switch is turned on so later starts are readable too. Before, every click in it was a guess.
  `TANDEM_FIX_BROWSER=off` turns this off. (A running Chrome cannot be switched over: chrome://accessibility does not help.)
- Empero is a known model service (Muse Glimmer, Otter Alpha, NemoChonk).
- With "trust my words", a terminal command the task writes itself ("run python3 speedup.py", "run npm test"), or a
  script it names ("run speedup.py" -> `python3 speedup.py`), runs without a question. Still asked: pipes, redirects,
  sudo, deleting, moving, rights, killing, shells, and paths outside the folder it runs in.
- After a question waited the full 30 minutes, the message names the step ("I waited 30 minutes for your yes to run
  `python3 speedup.py` ...") and "go on" or "yes" within 4 hours picks the task up from that step.
- When the wait for an answer runs out, the task ends at that step and names it. Before, it went on, a review sent
  its "done" back, and it typed a command into whatever window the user had in front meanwhile (VS Code).
- Typing and keys are refused when another window came to the front while OpenView waited (a question, a pause):
  the user brought it there. OpenView has to focus its own window first.
- Windows: questions about folders inside the home folder were answered "not in your home folder" (backslash paths).
- A question nobody answers no longer ends the task: it stays open for 30 minutes (`TANDEM_KEEP_ASKING`, seconds),
  the island counts down in minutes ("Cancel (29:12)"), and Do it, the answer keys, a spoken yes or the phone still
  answer it; the task goes on from that step with everything it knew. After the first minute one desktop
  notification says what waits for a yes. When the time runs out the task ends and says nothing was done after that step.
- A bare "yes", "no", "ok" or "do it" with nothing waiting is answered ("Nothing is waiting for a yes. The last step
  that waited was ...") and never starts a task (a "Yes" typed late had become a task called "Yes").
- Where no long wait is set, a yes said or typed within 30 minutes still goes back to the task whose step waited.
- Video watching, after a first real YouTube run (IBM's 9:38 talk on speculative decoding): the island shows the
  watch time, the number of scenes and whether there is sound every 2 s (a talk at one board kept "0:00, 1 scene"
  for minutes); timelines use the video's own clock (`from` = the player's time, or "6:57 / 9:38" read off the
  player), so a video watched in parts lines up; words from you end a watch at once; the video's address is saved
  with its note, so a summary's real link is no longer taken for a made-up one.
- "Stop" while a question is open now ends the task; "cancel" or "never mind" turn down only that step.
- Settings, General, *Long memory*: choose the Obsidian vault (or any folder) where OpenView keeps one note per task
  and finds earlier ones; *Off* switches it off. Before, the vault could only be set with TANDEM_MEMORY_VAULT.
- Pause and continue. "OpenView, pause" (also "wait", "hold on", "one moment") now holds the running task instead
  of ending it, for up to 4 hours; "OpenView, continue" goes on from where it was, after looking at the screen
  again (a step decided before the pause is not carried out). "Stop" still ends the task. While paused, a correction
  is noted and the task keeps holding; "wait" while a question is open keeps the question open. The phone page has
  a Pause / Continue button. A timed task gets the paused time back.
- Watch a video (`watch_video`): OpenView watches the video in the window in front on this computer, without a
  model call per second. It records the computer's sound and writes the speech down with times (Whisper), looks at
  the window twice a second, keeps each new scene, reads text on the scenes, and ends after the time asked for or
  8 s after the picture stood still and the sound went silent. The model gets a timeline ("[0:05] said: ...",
  "[0:05] on screen: ...") and, if it sees pictures, a sheet of the scenes as its next picture; with a memory vault
  the timeline is saved as a note. Linux sound only (PipeWire/PulseAudio); on Windows pictures only. The sound is
  the whole computer's sound. Test: `tests/video_live.py` (a two-slide lesson with spoken sentences, played by
  ffplay in the walled test desktop with its own PipeWire): 8/8.

- Talk over OpenView (Linux, PipeWire): with echo cancellation the microphone stays open while OpenView speaks.
  Words said over its voice make it go quiet, and "stop" acts on its first words. `--echo-cancel auto|load|off`
  (Settings, Voice, *Talk over OpenView*): `auto` uses an echo-cancel pair PipeWire already has, `load` switches
  PipeWire's WebRTC canceller on for the session and off at the end, `off` mutes as before; without a pair it mutes
  as before. `openview doctor` says which. Over its voice a person must be 2.5 times as loud as the rest of its voice
  measured in the first half second, and its own words coming back are taken out of what was heard. Measured with
  synthetic voices and echo (`bench/fast_paths.py`): "Stop." said over it was heard 9 of 9 times (before: 0 of 3) and
  stopped the task 0.83 to 0.99 s (median) after the word ended; its echo alone stopped or cut off nothing in 9
  tries. Not measured in a real room yet.
- Change gate: when the screen still moves at the end of the usual wait (a spinner, "Loading…", a progress bar),
  OpenView waits up to 2.5 s more for it to hold still, and a model's "wait" that saw no change gets one more wait
  without the model. On a scripted loading page: 36 model calls instead of 51, 3,144 observation tokens instead of 4,797.
- The direct way: exact requests about files ("move report.pdf to Documents"), a folder ("how many files are in
  Pictures"), the clipboard ("make the clipboard upper case"), cells ("set B3 to 42", with a spreadsheet in front) and
  labelled fields ("type Sam into the Name field") are done with OpenView's own tools and no model. A sentence with a
  second request ("make a folder Receipts in Documents and move the jpgs there") goes to the model whole. They pass the
  safety gate and get the task's snapshot like any step. Ten such requests: no model call instead of 27.
- Finding things by look (Settings, Model; `--grounding auto|local|verify`): `local` never sends a picture to a cloud
  model only to point at something; `verify` also checks the model's clicks by position with the small model on this
  computer and refuses one that is more than 40 px (or 5% of the screen width) away.
- `--background` (Linux; `openview run` and `openview mcp`): the task works in a desktop of its own, a second KWin
  with no screen, while you keep the mouse and keyboard. The island shows a live picture of it (click to enlarge)
  and its questions. Tested in the walled test desktop: the page there got the click and the text, the visible window
  got nothing, and the pointer never moved.

- `openview mcp`: OpenView as an MCP server for coding agents (Claude Code, Cursor, Codex, Kiro), with
  `observe_screen`, `run_task`, `task_status`, `stop_task`, `execute_action`, `list_snapshots` and `rewind_task`.
  Risky steps wait for the user's yes on the island or the phone; no tool, text or key of a client can give it.
  Every client step that may change files gets its own undo point. `openview mcp --print-config` prints the setup
  lines; [SKILL.md](SKILL.md) describes the install and the safety boundaries.
- The island has a text bar (⌨, or right-click: Type a task…): type and talk in the same session. Typed words never
  answer a question. An **Undo** button shows after a task that changed files.
- Show numbers: "show numbers" puts a numbered tag on every control of the window in front; "click 4" and "type
  into 2 ..." use them, with no model. "show me the Save button" draws a circle when no model is set up.
- The welcome window has **Skip for now (local commands only)** (`--model none`): quick commands and show numbers
  work without any key.
- `--dry-run` (start, run, mcp): the model plans and the screen shows where it would act; no input is sent and no
  file changes. The planned steps are logged and printed.
- Mouse speed: deliberate, balanced or fast (Settings, General; `--mouse-speed`). Fast, the default, jumps as before.
- The agent never presses the island's own answer keys (Meta+Shift+Enter / Backspace).

- Finish line: before Post, Send or Submit, OpenView compares the page with the finished result the task asks for (every dictated text there once, no empty box in a thread or list, nothing twice, the right order). The model sees what still differs and cannot send until nothing does.
- `post_thread`: on X the model writes the whole thread once; plain code adds boxes, waits until each is there, types, reads every box back, removes empty leftover boxes and attaches the named file. Posting stays a separate step with its question.
- A task is a conversation: a "no" turns down one step and the task goes on (four in a row end it); words said instead of yes or no answer the question and steer the task; words said as a task ends are not lost.
- AI/ML API (aimlapi.com) is a known service.
- Long memory in an Obsidian vault (`memory_vault` setting or `TANDEM_MEMORY_VAULT`): one Markdown note per task. `remember` saves what the model finds the moment it sees it, with the post's own web address (read from the link inside that post); `recall` reads it back. Notes of earlier tasks that share words with a new task are shown to the model as data. A file the model writes is checked against the saved links.
- The island never grows wider than 640 px: a long Done text ends in "…" instead of running off the screen.
- Clicking a post whose text mentions paying no longer counts as a purchase.
- X's post box is found again (it sits 42 levels deep); a file to attach is typed into the file dialog directly.

- Rich text boxes on web pages (X's post box, and editors like it) are read as one field with all their lines, so
  replacing a post's text no longer drops the new words into the middle of the old ones.
- Chrome: signs the keyboard does not have (an em dash, é, ö) are typed by their code; Chrome used to drop them.
- Short words that publish or pay ("Post all", "Send", "Pay now") now ask first whatever role the page gives them;
  X showed "Post all" as a paragraph and a half-written thread went out without a question.
- When something the task names (a draft, a file, a window) cannot be found, OpenView asks you instead of searching on or guessing.
- "Add post" and similar buttons that only add an empty part are no longer asked about; "Post all" still is.
- Phone: a **PC** button to lock the computer, keep it awake and, on Linux, unlock a locked screen with a PIN
  (`openview phone --unlock-pin`; off by default, five wrong PINs switch it off). Windows cannot be unlocked by any
  app, so there it offers Lock now and Keep awake.
- Live mode: the model watches the screen as video through Gemini Live (`--model live`).
- One yes to a deletion now also covers the program's own "are you sure?" for it in the next steps (it asked twice).
- Questions about keys read "Press Shift+Delete", not "key shift+Delete".
- Windows: Save As finds the "File name" box, drop-downs are chosen with the arrow keys, windows come to the front.
- [ROADMAP.md](ROADMAP.md): shortcomings and what's coming next.

## 0.1.0 (December 2026)

First public release.

- Voice or typed tasks on KDE Plasma 6 (Wayland, X11 with fewer tests) and Windows (tested only under Wine so far).
- Any model: one on your own computer through Ollama or LM Studio, or a cloud service (Claude, Gemini, OpenAI, DeepSeek, OpenRouter, Groq, Mistral, xAI and other OpenAI-style services), with automatic fallback to the next saved service.
- Safety gate: asks before paying, sending, deleting for good, passwords, file-changing terminal commands and sharing private text; text on the screen cannot give orders.
- Undo of a whole task from a snapshot of the folders you allow.
- Hide any app or window from the model; password fields are always hidden.
- The island panel with Stop, questions with Cancel / Do it, answers by voice or keys.
- Phone remote over your own Wi-Fi, a settings app, a welcome window and a one-command installer.
- Built-in players for real-time games (Tetris), and a screen recorder for demos.
