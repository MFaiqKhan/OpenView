# Known issues

Found by an independent code review on 16 December 2026 and not fixed yet. The fixed ones have tests in `tests/test_offline.py` (`ReviewFixesTest`).

## Safety

- **Multi-step web forms.** "This page holds something Tandem typed" is remembered by window title. When the title changes between steps, a later "Register" button is not asked about.
- **A plain "Confirm" or "Continue" button** on a page where nothing was typed is not asked about, even if it completes a payment with a saved card.
- **Background speech** during a spoken yes/no question can still count if it is a plain "yes" or "okay".
- **Window titles.** The titles of all open windows that are not blacked out go to the model, not only the window in front.

- **The question before an order shows only what a program tells.** It lists the filled-in fields, the chosen options and the ticked boxes of that form. A price or a product that only stands beside the form is not in it.
- **The done-check is wrong more often than right with a strong model.** In round 3 it rejected right work five times and wrong work once (`eval/RESULTS.md`). With a cloud model it only tells the user now; with the local model it still sends the agent back.
- **Questions about trash and sending** still go to the user when only the wording was missed ("the folder can go"). That is safe, and one question more than needed.

- **Your own browser.** After a yes, the model can read the open page and the names of the tabs in that window. Orders hidden in a page then meet an agent that is logged in as you. The safety questions are the same as in the separate browser; they have not been tested against attacks in a logged-in one.

## Robustness

- **A model without eyes cannot judge pictures.** With a text-only cloud model, Tandem reads the words in a picture and nothing else. "The slides that show people" fails (OSWorld task 76).
- **Only the part of a long list that is on the screen** can be clicked in some programs. Tandem has to scroll first.
- **"It is not there" is not a usable answer yet** from the model that finds things by look: asked about 54 things that were missing, it noticed 42, but it also denied 65 of 108 that were there.
- **The first second after a task is given**, a short movement of the mouse does not count as taking over, because the hand is often still on it.

- **A Chrome started while accessibility was switched off on the desktop cannot be read**, and a background Chrome ("continue running background apps") keeps it that way after its windows are closed. Switch accessibility on once (README, "Your own Chrome") and restart Chrome. With it on, Tandem asks the open Chrome for its content and can use it at once (tested with Chrome 130 and 156 and VS Code).
- **Only Chrome was tested as the user's own browser** (Chrome 156, KDE Wayland). Firefox, Edge and Windows use the same code and were not tried.

- **Little testing on real desktops.** One five-task run so far (4 of 5, `eval/RESULTS.md`). Window shadows, several screens, screen scaling and other themes can move things in ways the test desktop does not show.
- **"Undo that" leaves copies in the trash.** Files that the task had created go to the trash, not away for good, so undoing a move leaves one copy of each file there.
- **Talk in the room holds the agent** until the model has decided whom it was meant for. With the free cloud model that takes up to 25 s. "Continue" ends it at once.
- **Typing is noticed only where a program reports it.** OpenView sees that text appeared in the focused field (through accessibility), not key presses. Terminals are left out, and programs that do not report text changes (some Electron and Java programs) are not watched either. Keys that do not write anything (arrows, shortcuts) are not noticed. Moving the mouse always is.
- **Island keys and dragging were tested on KDE Wayland only.** On X11 dragging uses other code that has not run yet, and the answer keys are not registered there. The Windows corner panel cannot be moved and has no answer keys.
- **A long stretch of speech without a pause** (a TV) is never cut, and is transcribed again and again (`tandem/voice.py`).
- **If Tandem starts speaking just after it heard speech start**, the task can stay paused until the next speech or for 120 s.
- **A missing `pw-record`** ends the listener without a message; the session still says "Ready".
- **If the speaker or listener fails to start**, the stop shortcut stays registered until logout (`tandem/cli.py`).
- **Two microphone inputs.** Tandem listens to the system default only. The panel shows its level and says when it is silent; choose another with `--mic`.
- **Everything the microphone hears** is written to the session log, also talk not meant for Tandem.
- **Renaming** `a.tar.gz` to "backup" gives `backup.gz`.

## Windows

Written on 16 December 2026 and tested only under Wine (Proton 11), never on a real Windows PC. The table in `README.md` says what was covered.

- **Keyboard and permission limits.** Windows does not let Tandem type into programs that run as administrator. Windows does not always say so, and then the step just has no effect.
- **The new Notepad of Windows 11** may open a file as a tab in a window that was open before. If that window is hidden (`--hide-open-windows`), Tandem cannot see the file. Close Notepad first.
- **English names.** New documents are recognised by "Untitled", and some buttons of the Save window by their English names.
- **Store apps and Explorer's file list** are read through UI Automation, which Wine does not have for them. Moving, copying and renaming files does not need the list.
- **Several screens.** Only the main screen is seen.
- **A drive without a recycle bin** (USB stick, network drive): deleting is refused. Undo moves what a task had created into Tandem's own session folder.
- **Undo copies whole files**, because NTFS has no cheap copies: large folders take time and space (limit 2 GB).
- **Firefox asks about its terms of use** when Tandem's own profile starts for the first time. Tandem asks you before it clicks "Continue" there.

## The island and the game player (18 December 2026)

- **Dragging right after pointing.** The gear and the X appear when the pointer rests on the island, and the island grows to make room. A press within about half a second of pointing can move the island once by up to about 30 px.
- **The island on Windows** was only seen under Wine, which draws the shadow and see-through corners black. The real look on Windows is not checked.
- **The game player (`play`) knows Tetris-like games only**: a well of coloured squares on a plain background. Boards drawn with outlines only, pictures or moving backgrounds are not read.
- **The bottom of the well must be on the screen.** If the page cuts it off, the player stops ("does not fit on screen"); zooming the page out helps.
- **The game player does not hold a piece or use the preview**, and it reads every piece from the screen. Only the speeds of the simulated game and one web game were tried; faster levels are untested.

## macOS

Nothing but the trash code exists, and that is untested. Needed: ScreenCaptureKit, CGEvent, the Accessibility API with its roles mapped to the names in `tandem/elements.py`, `open` for apps, TextEdit steps in `tandem/hands.py`, an NSPanel, CoreAudio.

## Windows

- **Edge drop-downs do not list their choices.** On a real Windows machine (GitHub's Windows runner) the choices of a web page's drop-down in Edge are not read, neither closed nor opened. Choosing still works: OpenView steps through it with the arrow keys and watches the value. The model just does not see the list in advance.
