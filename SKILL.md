---
name: openview
description: Use OpenView, a local desktop agent for KDE Plasma (Wayland) and Windows, from a coding agent over MCP. It looks at the screen, does tasks in real apps, and every risky step waits for the user's own yes on the screen. Use it when a task needs a GUI app, a web page, or files the user keeps on their desktop.
---

# OpenView over MCP

OpenView works the user's real desktop: it reads the window in front through the accessibility tree, clicks and
types, moves and writes files directly, and checks its own work. `openview mcp` serves it to coding agents over
MCP (JSON-RPC 2.0 on stdio).

## Install (zero-touch)

Run these from a terminal on the user's computer. Ask the user before you run them: the installer may ask for
`sudo` once, to install system packages.

```bash
git clone https://github.com/MFaiqKhan/OpenView.git && cd OpenView
bash scripts/install.sh --yes      # default answers, never sudo; it prints the one command for anything missing
openview doctor                    # what works on this machine
openview mcp --print-config        # the lines to paste into Claude Code, Cursor, Codex or Kiro
```

Then register the server with your client, for example:

```bash
claude mcp add openview -- openview mcp
```

`openview mcp --print-config` prints ready-made entries for Cursor (`~/.cursor/mcp.json`), Codex
(`~/.codex/config.toml`) and Kiro (`~/.kiro/settings/mcp.json`). It uses the full path of the `openview` program
when there is one.

A model is needed for `run_task`. Without one (`--model none`), only local commands work: "scroll down", "click
Save", "show numbers", "click 3". To add one: `openview key --provider NAME` (Claude, Gemini, OpenAI, OpenRouter
and others), or a local model through Ollama.

The first tool call that needs the screen starts the screen share. On KDE the user is asked once to allow it.
Only one OpenView runs at a time: quit the app (`openview quit`) before a client starts the server.

## Tools

| Tool | What it does |
|---|---|
| `observe_screen` | The window titles and the window in front as elements with ids `[n]`; optionally its masked picture |
| `run_task` | A whole task in plain words ("rename report.txt in Documents to report-2026.txt"); returns at the end or after `wait_seconds` |
| `task_status` | idle, running (current step), `awaiting_confirmation` (with the question the user sees), or the last result |
| `stop_task` | Stop the running task, like the Stop button |
| `execute_action` | One step, such as `{"action": "click", "id": 4}`, `{"action": "type", "id": 2, "text": "hi", "enter": true}`, `{"action": "key", "keys": "ctrl+s"}`, `{"action": "move_files", "files": ["~/Downloads/a.pdf"], "to": "~/Documents"}` |
| `list_snapshots` | The newest undo points and how many files differ from each |
| `rewind_task` | Put a task's files back (the user is asked first) |

Prefer `run_task` for anything with more than one or two steps: OpenView picks direct file actions and
spreadsheet cells by name over clicking, and checks the result. Use `execute_action` for one exact step after
`observe_screen`. Ids are only valid for the last observation: look again after the screen changes.

## Safety boundaries

These are enforced by OpenView, not by the client, and no MCP call can change them:

- **The user's yes.** Paying, ordering, sending a message or form, deleting for good, typing a password, a
  terminal command that changes files, and text from a private file going to a web page all wait for the user:
  Do it / Cancel on the OpenView island (or their keys), or the paired phone. There is no tool to answer, a task's
  text never counts as an answer, and the agent cannot press the island's buttons or its answer keys. While a
  question waits, `run_task`, `execute_action` and `rewind_task` are refused. When `task_status` says
  `awaiting_confirmation`, tell the user what it asks and wait.
- **A client's own step is never "asked for".** `execute_action` is judged as if the user had asked for nothing,
  so a risky step always becomes a question.
- **Undo.** Every task snapshots the protected folders (`~/Documents`, `~/Downloads`, `~/Desktop`, `~/Pictures` by
  default; `--protect` changes them). Every `execute_action` that may change something gets its own undo point
  (`mcp-...` in `list_snapshots`). Undo cannot take back a sent message, a web form or an order.
- **Privacy.** `observe_screen` returns what the model gets: the window in front only, plus the titles of other
  windows. Apps and windows the user hides (`--blackout-app`, `--blackout-title`, `--hide-open-windows`) are
  blacked out, and so are password fields. With a cloud model, that same text and picture go to the model service.
- **Dry run.** `openview mcp --dry-run` plans and shows where it would act on the screen, and sends no input.
- **Background (Linux).** `openview mcp --background` works in a desktop of its own, so the user keeps the mouse
  and keyboard; the island on the user's screen shows a live picture of it and asks the questions. Its browser has
  no logins. `openview run --background` was tested in a private test desktop; `mcp --background` has not run yet.

## Options

`openview mcp [--model NAME] [--service NAME] [--protect DIR]... [--blackout-app APP]... [--blackout-title RE]...
[--hide-open-windows] [--my-browser] [--phone] [--dry-run] [--mouse-speed deliberate|balanced|fast]
[--grounding auto|local|verify] [--background]`

Without `--my-browser`, web tasks use a separate browser profile, not the user's logins. `--phone` also shows the
questions on the paired phone (`openview phone` pairs it).

## Limits

- Tested on KDE Plasma 6 (Wayland). Windows is early. X11 is barely tested. macOS is not supported.
- One step takes 1 to 5 seconds, depending on the model.
- The MCP server has been tested offline (`tests/test_mcp.py`), not yet with every client listed above.
