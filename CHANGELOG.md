# Changelog

## Unreleased

- **Undo one change inside a file (Linux).** "What changed" now has an Undo button at every single change of a text file or an Excel workbook: one line, one
  cell. Everything else in the file stays. A file that you changed yourself after the task is left alone, and charts or pictures still go back only with the
  whole file.
- **The same steps for the next slide, row or file are no longer refused as a loop.** After three times "Background, Color, OK" OpenView was told that it is going
  round in circles, although each time was for another slide.

- **A reminder stays on the island.** One that came up to twelve seconds after a finished task could be wiped off again at once; it was still spoken and sent as a
  notification.
- **Any model server on this computer without a key.** llama.cpp, vLLM and others under "Another service", like Ollama and LM Studio.
- **New logo:** a white eye with three sound bars on violet, with its own drawings for very small sizes.

## 0.3.5 (30 December 2026)

For Linux and Windows, now with installers. The Mac disk images are a preview.

- **Folders that are links.** If Documents or the home folder is a link to another drive (or a short name on Windows), the last check before "done" saw no
  changes in the files there, and on Windows a file that OpenView had put in the recycle bin itself could not always be put back during the same task.
- **Long sheets (Linux).** OpenView reads the beginning of a long sheet and what is on the screen. It now also says on which row the data ends, and when a
  range begins at the top and stops in the middle. Before, a pivot table was once made from 1,089 of 2,000 rows.
- **Where typed text went.** Text of more than 60 letters was often not found again, so nothing was said when it had gone into the wrong box. And typing "into
  the sheet" goes into the selected cell, not into the one in the middle of the window.
- **The box for speaker notes has a name (Linux).** LibreOffice calls it "PlaceHolder 3"; OpenView now says that it is the box for the notes.
- **Tab stops** are named in the text of Word and LibreOffice documents, so one that is set for the first paragraph only can be noticed.
- **The output of a program comes from the program.** If a task wants a program's output in a file and no command was run, OpenView does not write the file at
  the first try and says why.
- **Installers.** One file to download and open: `OpenView-Setup.exe` for Windows (nothing else needed, no administrator), packages for Ubuntu, Debian,
  Fedora and Arch, and disk images for the Mac as a preview. Every one is installed, started and removed again on a fresh machine before it goes on the
  release page.
- **Windows has its own windows.** A welcome window at the first start, settings, adding a model service (the key is tried before it is saved), the phone
  code, and what the last task changed. Until now these opened only on Linux and the Mac.
- **Windows: one copy at a time.** A second click on the icon shows the running OpenView again, and `openview quit` closes it in order. "Start when I
  sign in" and the Start menu entry work, too.
- **Dates and times on web pages (Linux).** A date field in Chrome is made of three small parts, and OpenView needed many tries at it. It now types each part at
  its place and reads the date back.
- **Ready sooner after the first start.** You can type tasks at once while the model that hears you (131 MB) is still being downloaded. OpenView says when it
  can hear you.
- **A letter begins in the word processor.** When a task asks for a new Word document, OpenView opens Writer (or Word) before it asks the model. Until now it
  often typed the letter in the text editor, noticed after saving that it was no Word document, and typed it again. Plain text is no longer written into a file
  called `.docx` at all.
- **A file that is not what its name says is noticed at once.** A letter typed in a plain text editor and saved as `.docx` cannot be opened by Word. OpenView now sees
  that when it saves, also with spaces in the name, and writes it in a program that can.
- **Web pages are read with the words of their links (Linux).** A paragraph was listed without them ("The is a native to ."), and the model filled the gaps from
  memory. Now the whole sentence is there, and its pieces are no longer listed a second time.
- **Spreadsheets.** Several separate rows are taken out in one go instead of one by one. After rows were taken out or sorted, OpenView says so, and which way the
  column runs now. A model that did not notice took out the next rows as well, or sorted again and again. The empty end of an Excel sheet no longer counts as rows.
- A command with a text of its own in the terminal (`<<EOF`) is now run to its end.
- **Copying a sentence.** If you ask for a copy of a sentence and the model changes a word in it, OpenView sees the difference to the source and has it put right.
- **Fewer needless questions.** "Sign Tomás up" now also covers sending the form, and "the rules are fine" covers the box for the rules.
- **Honest last words.** OpenView no longer says "I checked the result": in our saved runs that was right hardly more often than "I could not check this one" (78 against
  71 %). Instead you hear what is known: which files changed on the disk, a file the report names but that is not there or cannot be opened, a part of the task
  that nothing showed, and a doubt of the second look that is still open. Until now such a doubt was not told to you. If the model repaired something because
  of a doubt, OpenView looks once more. A report that does not fit the disk goes back to the model once, before you hear it.
- **No adverts in OpenView's own advice.** A free model service puts adverts into plain text answers, and OpenView read one as advice for its next steps. Text marked
  as sponsored is now taken out before OpenView sees it.
- **The model is asked less often.** With a cloud model OpenView can now go on to a button or field that its own step opens (a menu entry, a field in a new
  window) without asking the model in between. It does so only if exactly one control has that name, and every step is still checked as before. It also waits
  for a terminal command to end by itself. In a comparison of 128 runs on 32 tasks the model was asked 13.8 % less often; the effect differs a lot between
  tasks, and most of them save little (`PREREG-8.md`). `TANDEM_TURNS=off` switches it off.
- **Clicking something by sight: a proper name.** If the model gave only a place, OpenView showed the model's whole thought as the name of the thing ("The first
  line is done. Now I'll click ..."). Now the closer look says what stands there ("second line of the text box"); you see that name, and the safety check gets
  it. If nobody can say what it is, OpenView does not click. It does not hit more often than before (34 against 36 of 60 test pictures).
- **A second look from two sides before "done".** With a cloud model, two quick looks run at the same time: one at the screen, one that sees only your sentence and the
  exact differences of your files. Only if one of them objects does the model think for longer, about that one point. On 240 made-up results it judged 201 right, the
  old look 163 (`PREREG-13.md`). In 110 real runs it did no harm and took 7.6 % more time, but it rescued none either (`PREREG-14.md`). `TANDEM_CHANGED=off` switches
  it off.
- **The last words say what was changed.** "Changed on the disk: stock.xlsx (D2:D25 filled)" or "(lines 2-9: 4 more spaces in front)" instead of only the name of the file, so
  that you see at once whether a row or a line was left out. It is worked out from the copy made before the task, without asking a model.
- **"What did you change?" is right about office files.** A Word or PowerPoint file that LibreOffice had saved seemed changed in every line, because each program names
  its styles in its own way. If two programs wrote the two versions, only their words are compared now. In spreadsheets another way of writing the same number or formula is no
  change any more, and a formula that was pulled down is read in every cell. Of 121 files that were only opened and saved again, one still seems changed (LibreOffice doubles a
  paragraph in it). Long files are compared faster: 20,000 lines in 0.2 instead of 8 seconds, if none was moved. And exactly: in files with more than about 200 lines, many of
  them alike, up to eight times as many lines were told as had changed.
- Word files: two paragraphs in one table cell were read as one word ("9:00Room 5").
- **A question to the model was sometimes sent twice.** When a question was cut off (you said something new, or another service had answered), the next one could seem to
  break as soon as it had to wait, and was sent again on a new connection: half a second lost, and with a paid service one question too many. The cause is an old error
  message that Python's library for secure connections keeps; OpenView now clears it.
- For testing, off by default: more time to think, or another model you name, when a task is stuck (`TANDEM_HELPER`). It showed no gain (`PREREG-9.md`).
- For testing, off by default: a short list of what is still open in the task, shown to the model (`TANDEM_STATE=on`). It showed no gain (`PREREG-6.md`).

## 0.3.4 (27 December 2026)

For Linux and Windows. The Mac version is still in development; this version has the first code from a contributor, [@IkramahAhmed](https://github.com/IkramahAhmed).

- **Windows: the choices of a drop-down in Edge and Chrome.** These browsers tell other programs a drop-down's choices only while it is open.
  OpenView now opens it when the choices are needed, waits until they are there, reads them, closes it again and remembers them for the page.
  Before, it waited too short and could leave the list open.
- Windows: while OpenView chose something in such a drop-down, its list opened and closed after every arrow key. It is now opened once.
- **Clicking something that moves, on a slow computer.** OpenView aims at it for 0.6 seconds, and on a slow computer one look could take all of that; then
  it refused the click. It now gets three looks at least, for up to 4 seconds. Each one checks as strictly as before that it is the right thing.
  And if the next picture of the screen only came late, OpenView no longer takes the thing for one that has stopped: it goes on following it.
- Mac: OpenView could crash when two parts of it used the same function of macOS for the first time at the same moment.
- Mac: in a field that takes in what is typed very late, the first letter could stay there twice.
- Adding a model service: a key that belongs to another service is said to be one ("This looks like a key for Google Gemini"). On the Mac the reason why a
  service does not work stays readable after pressing Save a second time.
- Mac: Accessibility and Screen Recording could be on in System Settings while OpenView still said "Not yet", because macOS had remembered them for an older
  build of the app. A new version no longer builds the app anew, and the first window has a button "Ask Again".
- **Mac: undo in very large folders.** A Downloads folder with hundreds of thousands of files looked like a hang, because all of them were copied before
  every task. Now up to 150,000 files and folders are copied before the task, and what stands in the rest just before OpenView touches it. A folder in the
  rest that was moved, renamed or put in the trash goes back as it is.
- Mac, by @IkramahAhmed: restore points of whole folders are made in seconds, old copies of protected folders can be deleted, mouse and key events that
  other programs send no longer count as your hand, and the installer goes on where onnxruntime cannot be installed.

## 0.3.3 (26 December 2026)

For Linux and Windows. The Mac version is still in development; its repairs here come from the first person who tried it on their own Mac.

- **A model service is tried before it is saved.** "Add a model service" (and `openview key --provider`) asks the model one small question first and
  says in words what is wrong: the free model is full right now, today's free questions are used up, the key was refused, there is no such model, it
  cannot read pictures. Before, the window only said "Saved", and the first task failed. Pressing Save again keeps it anyway.
- On the Mac the window has a button that restarts OpenView, and the new service is asked first.
- A task that ends because the model is full or the key was refused says so, too.
- **Mac: OpenView brings its own list of certificate authorities** where Python has none (Python from python.org), so https connections work there.
- **Mac: no letter gets lost on a slow computer.** The first letter has to show in the field before the others follow, and at the end the field is looked at
  once more; if letters are missing, it is typed again. This holds for password fields, too: they show how many letters they hold. Fields of web pages
  are checked by OpenView's own look at the field, as before.

## 0.3.2 (26 December 2026)

For Linux and Windows. The Mac version is still in development. This version comes from one big test: all 361 OSWorld tasks that need no Google
Drive account, 66.5 of 100 ([docs/BENCHMARKS.md](docs/BENCHMARKS.md)). That score was measured at the start of these changes; most of what follows
are repairs of what it showed, and the whole test has not been repeated with them.

### Bugs from the full OSWorld run (26 December 2026)

- **Rows in Qt lists and trees can be clicked.** Qt gives a row a new address with every question, and OpenView took each one for "no longer on the
  screen". In VLC's settings 0 clicks got through before, now 14 of 14 rows; Qt Designer 5 of 5 (`tests/rows_and_numbers.py`).
- **Number fields with - and + inside (GTK 3) take what is typed.** The click went to the edge of the - button. LibreOffice's Position and Size works now.
  If a field still holds its old value after typing, OpenView says so instead of "typed".
- "No file has changed" is no longer said when a file directly in the home folder changed.
- The model is told today's date.
- "This cannot be done" stands if there is no other real way. Before, OpenView always asked for three other ideas and went on with them.
- A program that hangs for half a minute no longer ends the task: OpenView goes on with the other windows. (Tested with a stand-in only.)
- **The check at the end no longer reads the worker's own reasons and report,** only what was done and what is there. An answer the user asked for is still checked.
  What nothing shows is looked at once more instead of passing silently.
  This made the check hardly better: on 50 wrong and 50 right results of the benchmark it objects to 4 wrong ones (before: 2) and to 2 right ones (before: 1).
- The download of the listening model is tried again when the connection breaks off (three tries). Before, one break ended it.
- **Right-click menus of GTK 3 programs are read in the right place on Wayland.** They were listed at the corner of the program's window, wherever they
  really were, so clicks on them missed. On X11 the menus of LibreOffice were not listed at all, because it counts their shadow (`tests/context_menu.py`).
- **After typing without naming a field, OpenView says where the text went**: "the text went into table cell 'A3', which now reads 'Gamma'". Before, it said
  only "typed 5 characters into window ...", and a wrong cell or search box was noticed many steps later. It says nothing when it cannot tell.
- **Cells of a table on a slide are written directly.** LibreOffice says yes when the cursor is to be put into another cell, but leaves it in the old one,
  so the text went there.
- Buttons without a name are the first to leave a list that is too long. Before, the cells of a table were cut and the nameless buttons stayed.
- Copying cells and then typing "H1" to go there wrote the letters into the sheet, over the data that had just been copied. Right after a copy, or when it says that it
  wants to paste, OpenView now goes to that cell. A "Q1" typed at any other time is still text, and the answer tells how to go there instead.
- The same five to eight steps twice in a row, without the result, went unnoticed until the steps ran out (only rounds of up to four were seen). It is told now, and asked
  once for other ways. Nothing is refused, because the same round for the next row can be right.
- A palette that a program builds anew all the time and that has a color twice ("Blue" in two rows) could not be clicked: "it is no longer on the screen". If all of
  that name are at the same places as before, it is clicked now. On web pages it is still refused.

### Real websites (25 December 2026)

Found by reading the failed internet tasks of the full OSWorld run.

- **Long web pages: calendar days, search results and open menus were missing from what the model gets.** The list was cut at 160 things, in the
  order of the page, and web pages say most texts twice. Now repeats and empty rows are left out, what is on the screen comes before what is
  scrolled away, and a strong model gets up to 240 things (a small local one still 160).
- **Waiting costs one step instead of twenty.** In a terminal one wait lasts until the command has ended, for a download until it is there (at most
  90 seconds each). "Watch until calm" no longer ends while a silent command is still running.
- A drop-down that does not tell its choices is opened by a click. Before, OpenView asked for a choice by name and named none.
- Several web pages or files read at once fit for a strong model. Before, each was cut, and the same pages were read again and again.
- "Apply Filters" and "Search" no longer want every field filled in. Calendar days, date fields and arrows no longer count as sending something.
- An address that stood in full on a web page may be opened, even if its words also stand in one of your files.
- A program that does not answer for a few seconds no longer ends the task.
- Commands are checked on Python 3.10 too (only the benchmark's containers use it; seven tasks crashed there).
- New rule for the model: stay on the site that is open and use its own search and filters.

### Zooming in before a click (25 December 2026)

- **A model that sees well but aims badly may point again.** It says what it wants and about where. OpenView enlarges that part of the picture and asks
  once more, until two looks agree, then clicks. If the thing does not show in that part, the whole picture is searched again. If the looks never agree,
  there is no click. Before, a place that was not in the list was refused ("you cannot aim by eye").
- Measured with DeepSeek V4.1 Flash on 210 pictures of OSWorld-G that were not used before, once: right 129 times (61%), 26 times no click. The way
  before (one closer look, not enlarged): 105 (50%). One look at the whole picture: 102 (49%). The closer looks take 1.8 s (median), so what has a number is still clicked by its number.
- On a page whose buttons are only drawn: 12 of 12, and 11 of 12 when the first point was 150 to 420 pixels off (`tests/closer_look.py`).
- Dragging between two places that are not in the list is still refused for such a model.

### Right after 0.3.1 (24 December 2026)

- **Clicks on things that move were aimed about 20 ms too far ahead** on Wayland and on the Mac. 0.3.1 aims a second time right before
  the press, and counted the pause before the press again there. Found by repeating our own benchmark: 45 of 48 hit with 0.3.1, 48 of 48
  before it. After the repair the
  clicks are in the middle again (median 4 ms behind it, instead of 20 ms ahead). Two new seeds then gave 45 of 48 again, with all three
  misses in one slow Chrome window (KNOWN_ISSUES.md).
- Writing into a web editor such as X's post box: OpenView waits until the letters have arrived, and no longer types a right text again because
  the page reports an empty line as two.
- New: [docs/BENCHMARKS.md](docs/BENCHMARKS.md), OpenView next to other open agents, its speed, and what has not been measured.

## 0.3.1 (24 December 2026)

For Linux and Windows. The code for a Mac version is in the repository too, but it is not finished: no task with a model has run on a Mac yet.

- **In some lists that were scrolling, every click by position was refused** ("what is in one line with it is something else now"). The soft
  corner of a button was read as a word, and a word that could not be found again. Tested on X11 in Firefox and Chrome, and with a test of
  its own for all systems.
- Windows and X11: how long a click takes to show was measured up to one picture too long, so a click on something that moves was aimed a
  few pixels too far ahead.
- Windows: OpenView always believed that the web field it had clicked had the keyboard. Now it asks, and clicks again if not.
- Windows: a fault in the code that reads the choices of an open drop-down is repaired. Edge's choices are still not read; choosing works
  with the arrow keys.
- Something that moves is aimed at a second time right before the click, from the newest picture.
- A new file with a bare name ("plan.txt") was looked up in the folder OpenView was started from, not in your home folder. A file of
  that name at home could then be overwritten without the question. Now the home folder counts.
- With a home folder behind a link, OpenView asked again before it changed a copy that it had just made itself.
- Windows: a new file in `AppData`, where programs keep their own files, was made without the question that every other such place gets.
- **Lists came out with two marks.** GitHub's text box begins the next line of a list with "- " by itself, and OpenView typed its own one
  after it. Now it looks at what the box wrote and types only what is missing. The same goes for numbered lists and for editors that
  repeat the indentation. Afterwards every line is compared, and the model is told which one is wrong. Tested in Firefox and Chrome.
- "Update release" was refused until words that nobody had asked for stood on the page: quotation marks were paired wrongly, and text
  that a request only mentions ("the line about ...", "remove ...") counted as text to write.
- Of a long text box, only the first 400 characters were compared before it was sent.
- **A slow model service no longer holds everything up.** If you have the same model saved at two services and the first has not answered
  after 3 seconds, the second is asked too, and the first good answer counts. If the second is sooner twice in a row, it goes first.
- "Set a timer" is understood when the speech model hears "said a timer".

## 0.3.0 (23 December 2026)

**Timers, reminders and "tell me when ..."** (23 December 2026)

- "Set a pasta timer for twelve minutes", "remind me at five to call the bank", "every weekday at eight open my mail", "tell me when the
  download is done", "tell me when it says finished", "how much time is left", "cancel the timer". Understood by rules: no model is
  asked, it works offline and also while a task runs. The next timer counts down on the island. The list is kept over a restart, and
  what came due while OpenView was closed is told at the next start.
- "Tell me when it says ..." reads a window that lies behind another one (2 ms a look, every 2.5 s) and sends nothing anywhere.

**The island, new.** At rest it is only the eye. It grows with what it says, goes to the other edge when the mouse comes near, and uses no
processor time while nothing happens. Larger fonts and the desktop's "more contrast" setting count.

**Faster** (22 December 2026; measured on one computer, a Ryzen 5 3600; how: `docs/research/speed.md`)

- **Half a minute after every task.** At the end of each task OpenView compared your folders by reading every file twice. In 53 runs
  with real folders (2,800 files) that took 30 s (median), up to 44 s, before "Done" was over. Now it looks at sizes and times and
  reads only what changed: 0.04 s for as many files. No test had shown it, because test folders are small.
- **The restore point is made while the model thinks**, not before. Where the disk has no cheap copies (ext4, Windows), only what
  changed since the last one is copied, not everything again.
- **The model answers sooner.** The line to the model service stays open and the first part of the question goes ahead: 0.4 s on the
  way instead of 1.0 s, for every step. Two services went on thinking in secret although told not to (4.3 s instead of 1.6 s for a
  large question); they are now told in the way they understand.
- **It thinks while the screen settles.** The question goes out as soon as the effect of a step can be seen. If the screen changes
  after that, the answer is thrown away and asked again.
- **The obvious first step needs no model.** "Read notes.txt and ...", "open example.com and ...": the file is read, the page opened,
  before the model is asked.
- **Text files are changed directly**, in one step, instead of opening an editor, typing and saving. Undo works as always.
- **Many files, many web pages, whole PDFs in one step** (`read_files`, `read_pages`): six pages in 1.4 s, a paper of 39 pages in 2 to 5 s.
- **Reading a window** takes a third to a sixth of the time (a page with 400 elements: 67 ms instead of 278).
- **No more fixed waits** after a click or for a program to open: 0.35 s instead of 0.90 s for a window, 0.16 s instead of 0.40 s for a click.
- **Your words are ready 0.33 s after you stop speaking** a plain command (before: 0.92 s).
- **The start.** The island is there at once, not after everything is loaded. If OpenView's folder is on an old hard disk or a Windows
  partition, `scripts/fast_disk.sh` keeps its packages on your fast disk (the installer does it by itself).

**New**

- **What changed.** After a task the island says how many files it changed. A click shows each of them, line by line, also inside Word,
  Excel and OpenDocument files, and puts back a single one. By voice: "OpenView, what did you change?", "put the budget back".
  On the phone too, and as `openview changes`.
- **Another speech model.** NVIDIA's Parakeet instead of Whisper: 2.4 % of the words wrong instead of 4.9 % on 400 recordings of read
  English, 9 % instead of 20 % on South Asian English, about eight times faster, and the install is 225 MB smaller. `--stt exact`
  hears still better. The name "OpenView" is looked for in the sound itself: in 920 pieces of other talk it was never found by mistake.
- **A TV or a talk in the room** no longer holds a task up or steers it. In a room with other voices only what is said to
  OpenView by name counts, and a "yes" from the TV answers no question.
- **Several monitors** are read and pointed at rightly, and unplugging one no longer ends the task (KDE).
- **The question before an order names the total**, not only the first product.
- **PDFs in the browser** are read completely, not only the page in sight.

**Privacy**

- **onnxruntime**, the library that runs the speech models, sends the kind of computer, the program's path and a device number to
  Microsoft unless it is told not to. It is told now. It never sent sound or words.
- What people in the room say to each other is no longer written into OpenView's log, only how many words it was.

**Fixed**

- **A second click on the icon** while OpenView was starting ended it.
- **Ordinary sentences** that begin like "stop" ("OpenView, stock prices ...") were taken for it while half spoken: 42 of 64 with the
  old speech model, 0 of 64 now, and 0 of 440 with other people's voices.
- **"But my own check does not agree"** was said after 50 of 53 results that were right. The check behind it is gone for strong models.
- **The gate that asks first** takes a command line apart the way a shell does. Erasing the disk, the home folder or a main folder is
  blocked in every spelling we could think of; everyday commands that only sound like it are not.
- **Undo** left files that a task had moved, and copies in new folders. It takes back exactly the task, also after renames.
- **Two programs' own buttons.** Chrome's own buttons and tabs could not be pressed without the mouse, and Firefox's links opened the
  wrong address when it was asked for them.
- **Scrolled pages** lost what was above the visible part. **Windows in System Settings** that were read in two halves are read whole.
- **Stop** works while a program opens (it waited up to 12 s), and words said in the first moment of a task no longer crash it.

**More that was wrong, and is fixed** (23 December 2026; four reviews of the code, each finding first shown with a script)

- **Your voice.** A request of 10 s or more, or of two sentences, was cut in a room that counted as noisy (8 to 18 of 20 came through whole,
  now 20 of 20 with synthetic voices). "Stop that video", half said, ended the running task (13 of 80 tries, now 0). "Stop" or "cancel" at
  the beginning swallowed the words behind it in 25 of 288 readings, now 0. "Yes, but only two tickets" counted as a plain yes.
- **The question before a risky step.** Buttons for buying and sending are known in more languages. What you have in a file and what goes to a page is compared
  also when a number is written in another way or the text is encoded. More browsers, chats and mail programs are recognised.
- **The terminal.** Something half typed at the prompt, by you, OpenView or another program, no longer runs together with the next command.
- **Coding agents (`openview mcp`).** One odd byte or broken line ended the server. Wrong arguments are named now. What one call typed is
  remembered in the next one.
- **Clicks by number.** With the mouse pointer beside a button the wrong line could be taken for it (88 of 300 made-up lists, now 0).
- **Your own browser.** The page you had open (a chat, a bank) was shown to the model as soon as a task needed the browser. Now it stays
  hidden, unless the task is about that page or you name it. OpenView works in a new tab, and after a task your other tabs are yours again.
- **A guessed home folder** (`file:///home/user/...`) is put right. Before, Chrome found nothing there and the page was opened again and again.
- **Windows:** the island no longer changes its width every second while a timer runs.
- **Undo on Windows.** Restore points did not recognise the copy made before, so every task copied all files again. A file in the
  recycle bin was listed under "What changed" as deleted. Found by running the offline tests with Windows Python (under Wine).
- **Old output above an empty prompt** (`main -> install`) was taken for a command somebody had left there, and OpenView refused to type.
- **A command left in a Windows terminal** (`rm -rf …`, `Remove-Item …`) is noticed there too, not only on Linux.
- **Undo.** On Windows and ext4 a restore point that failed half way could have moved files into the trash that no task had touched.
- **The phone.** After a restart it could show an old question while its button answered a new one.

**Clicks that find their target**

- **Clicks by position.** A click at a place in the picture (no listed button there) went to where the thing was seconds ago.
  Now OpenView keeps small copies of what the screen shows while the model thinks, follows the thing through them, and
  clicks where it is now. Something that keeps moving is followed live and aimed ahead of; how far ahead, OpenView measures
  from its own clicks. What turned at a wall before is expected to turn there again. Of ten equal buttons it takes the one
  that was meant, or none. With a real model on a page where every button moves, it hit 48 of
  48; the same model's clicks at the place it pointed hit 4 of 48.
  How it works, the tests and their limits: `docs/research/click-check.md`.
- **A test page for any agent**, `bench/moving_test.html`: twelve rounds of buttons that move. It needs nothing installed and counts
  the hits by itself.
- **Words read from the picture** (a canvas, a program that lists nothing) and the click now come from the same picture. They
  were a few tenths of a second apart, so a click on something moving went beside it.
- **Buttons that moved in Chrome.** Chrome goes on listing a button at its old place when a script or an animation moved it,
  so a click by number could miss it or hit its neighbour. Right before the click OpenView now asks the browser what is at that point
  and looks whether the button's words are drawn there. If not, it presses the button through the browser.
- **A message that comes in front of a button** while the model thinks is noticed: nothing is pressed, the model looks again.
- **The first click by identity in Firefox** failed because Firefox names a button's actions only when asked twice.

**Access, and working like a person**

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
