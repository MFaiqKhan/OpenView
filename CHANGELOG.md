# Changelog

## Unreleased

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
