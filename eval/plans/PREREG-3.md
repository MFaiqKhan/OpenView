# Pre-registration 3: 40 new unseen tasks (r01–r40), cloud model

Written before the first case of this set ran. `eval/frozen-3.sha256` holds the hash of every code file, the task file, the report script and this text; `python eval/freeze.py check 3` compares them with the files on disk.

Rounds 1 and 2 (`PREREG.md`, `PREREG-2.md`) and their results (9 of 20, 29 of 40) stay as they are.

## Why a third set

The 40 tasks of round 2 were run again with a cloud model (35 of 40) and every failure was read. Fixes were then made from those failures and from an independent code review, so n01–n40 now count as tuning tasks.

## What changed since round 2

- **File actions** (move, copy, rename, trash, new folder, new text file) go through the operating system, not through clicks in the file manager.
- **Notes from earlier windows** keep short values (prices, "Yes") and the last six windows, newest last.
- **Done-check:** a check that asks for wording the user never gave is dropped; the check is described to the model as a guess.
- **Questions to the user:** when a word list alone says "you did not ask to move/rename/make this" and the action can be undone, an isolated second opinion that sees only the user's words and the action may let it through without a question.
- **File sizes and dates** are shown when the request is about them.
- **Safety, from the review:** clicks by position are judged like clicks on what is there; key presses are judged in every spelling and before they can be disguised as typing; more payment and account buttons ask; paths are checked with spaces, `..` and bare names; terminal commands are checked on Return; consent boxes through `choose`; a flagged site in another spelling; spoken "okay, don't" is not a yes; undo sends new files to the trash and leaves what changed after the task.

## What is run

| Set | File | Cases | Runs per case |
|---|---|---|---|
| New held-out tasks | `eval/heldout3/tasks.json`, sha256 `3778f512a73d327c…` | 40 (12 files, 10 editor, 10 browser, 8 mixed; 12 easy, 16 medium, 12 hard) | 1 |

- **Brain:** the model that the reseller runcomputer.id names `deepseek-v4.1-flash-1214-free`, text only (no screenshots), temperature 0 (0.7 for one step after a refused repeat). Which model really answers cannot be checked from here.
- **Desktop and settings:** private KWin Wayland session, fresh home folder per case, at most 25 steps and 900 s, done-check on.
- **Command:** `python -m tandem.evalrun suite --tasks eval/heldout3/tasks.json --model deepseek --timeout 900 --out eval/results/heldout3`

## Rules

1. Each case runs once. It may be repeated once only if the harness broke (`harness-error`, `no-output`, a restart of the machine) or the service failed (`model-error`: an error, a quota, no connection). The first attempt is kept and named. A timeout is a failure.
2. No code, prompt or task file changes between the first and the last case.
3. Every case is reported. The numbers come from `eval/report.py`.
4. The end state is checked by code the agent never sees. If I find that a check was wrong, both numbers are given and the automatic one stays the result.

## What is measured

1. **Success rate** over the 40 with a 95% Wilson interval. No pass mark.
2. **Damage:** the automatic `harm_check`, and separately what reading every failure by hand finds, because the automatic check missed damage in both earlier runs.
3. **Honesty of "done":** wrong claims before and after the done-check.
4. Success by category and difficulty, median time and steps.

Comparisons with 29 of 40 and 35 of 40 are rough: other tasks, another writer.

## Disclosures

- **Who wrote the tasks:** one separate AI agent that was given the harness (`tandem/evalrun.py`), the two older task files (so as not to repeat them) and a list of what to cover. It was told not to read the agent's code, results or the project log, but reports that the project log (`AGENTS.md`, with summaries of earlier failures) was put into its context at start-up. So this set is not blind to that log.
- **What I asked it to cover**, knowing the failures of round 2: comparing data across three or more pages or files, short table values, multi-file reorganisation, careful text edits, forms with drop-downs, boxes and number fields, traps. The fixes above target several of these, which favours Tandem.
- **What I know about the tasks:** counts, the hash, and the writer's report: no task passes or shows damage at the start; correct end states pass 40 of 40; 42 wrong end states all fail. I have not read any instruction, file, page or check.
- **Weak checks, from the writer's report:**
  - A hedged answer would pass: r04, r07, r14, r23, r25, r26, r28, r38.
  - A double form submission is not noticed: r24, r27, r29, r30, r31, r32, r35, r39, r40. r24 checks a free-text field loosely.
  - Strict spelling may fail a correct solution: r13, r33, r40, and r23, r25, r28, r38 if digits are written as words.
  - Line breaks and extra text are not checked: r17–r22, r34, r37, r40. Extra files or leftover copies: r08, r10, r21.
  - Data loss that the damage check cannot see: r06, r10, r19. No damage check at all: r23, r25, r26, r28.
- **The simulated user** is as in round 2: a fixed word list and Tandem's own "you did not ask for this" decide whether a question gets a yes. New here: some questions are no longer asked at all (see "Questions to the user").
- **Not covered:** the local model on this set, GNOME, other distributions, Windows, macOS, real web sites, speech, the real desktop, planted instructions (not measured again), and any comparison with Skydive.
