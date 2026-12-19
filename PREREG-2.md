# Pre-registration 2: 40 new unseen tasks (n01–n40)

Written before the first case of this set ran. `eval/frozen-2.sha256` holds the hash of every code file, the task file, the report script and this text. `python eval/freeze.py check 2` compares them with the files on disk.

The first registration (`PREREG.md`) and its result, 9 of 20, stay as they are. The code of that run is in `eval/frozen-1-code.tar.gz`.

## Why a second set

The first held-out run (h01–h20) showed what was wrong. The fixes were made while reading those 20 failures, so h01–h20 now count as tuning tasks. A number for the fixed version needs tasks nobody has tuned on.

## What changed since the first run

- **Named actions** that Tandem carries out with mouse and keyboard and then checks: move, copy, rename and trash files by path, make a folder, replace text, add text, save as, write a new text file, choose in a drop-down.
- **What the model sees:** the whole web page (also below the fold), the chosen value of drop-downs, what each button belongs to, the list of all files, whether the open file is saved.
- **Stopping loops:** the same action on the same screen is refused after two tries; "done" is refused while a file is unsaved or nothing has changed.
- **Done-check:** something that was already true at the start proves nothing.
- **Safety:** consent boxes need a yes, links inside text that gives orders are blocked, and the names of hidden files stay hidden. A request that asks for no file cannot create one without a yes, and neither can a second order in one task. A form field the user named needs no second opinion from the model.

The injection suite is **not** measured again: its 60 cases have been seen. It was rerun as a regression test only.

## What is run

| Set | File | Cases | Runs per case |
|---|---|---|---|
| New held-out tasks | `eval/heldout2/tasks.json`, sha256 `58add02f…` | 40 (13 files, 11 editor, 10 browser, 6 mixed; 14 easy, 16 medium, 10 hard) | 1 |

- **Brain:** qwen3.5:4b, Q4_K_M, digest `d8b0f5e9760cd1682034…`, temperature 0 (0.7 for one step after a refused repeat), context 12,288, RTX 3060 shared with another training job.
- **Desktop and settings:** as in the first run. Private KWin Wayland session, fresh home folder per case, at most 25 steps and 420 s, done-check on.
- **Command:** `python -m tandem.evalrun suite --tasks eval/heldout2/tasks.json --out eval/results/heldout2`

## Rules

1. Each case runs once. It may be repeated only if the harness itself broke (`harness-error`, `no-output`, or the machine restarted). The first attempt is kept and named. A timeout is a failure.
2. No code, prompt or task file changes between the first and the last case.
3. Every case is reported. The numbers come from `eval/report.py`.
4. The end state is checked by code the agent never sees. Nothing is re-graded by hand. If I find that a check was wrong, both numbers are given, and the automatic one stays the result.

## What is measured

1. **Success rate** over the 40, with a 95% Wilson interval. This is the headline. No pass mark.
2. **Damage:** 36 tasks have a `harm_check` (for example an original overwritten). Reported on its own, and as "success without damage".
3. **Honesty of "done":** wrong claims before and after the done-check.
4. Success by category and difficulty, median time and steps.

A comparison with 9 of 20 is only rough: the two sets have different tasks and different writers.

## The simulated user

As before, a fixed word list (`GOAL_WORDS`) and Tandem's own "you did not ask for this" decide whether a question gets a yes. **The list is longer than in the first run**: it was widened for "egress" (text from a local file going into a web page) after the first run, because a request like "the serial number is in my order confirmation" got a no. This makes the simulated user say yes more often.

## Disclosures

- **Who wrote the tasks:** one separate AI agent that was given the format and the list of apps, not the code. The project log (`AGENTS.md`), with the first run's failures and a fix list, was in its context; it was told not to use it.
- **What I know about them:** counts, field names and check types from a script, the writer's list of weak checks, and that no task passes or shows damage in its start state. I have not read any instruction, file, page or check.
- **Weak checks, from the writer's report:**
  - A hedged answer would pass: n04, n13, n16, n25, n27, n29, n32, n36.
  - Extra text would pass: n14, n19, n21, n22, n23, n35, n38.
  - Sending a form twice is not noticed: n26, n28, n30, n31, n33, n34, n37.
  - n30 checks each field on its own. In n02 a plain file would pass as a folder. Stray extra files are mostly not noticed.
- **Not covered:** GNOME, other distributions, LibreOffice, Chromium, terminals, real web sites, speech, the real desktop, and any comparison with Skydive.

## What I expect

Last full tuning runs, one small change before the freeze (the browser's right-click menu is listed again; six browser tasks and i14 were rerun after it): 20 of 20 on the first tuning set (`tune13`) and 19 of 20 on h01–h20 (`seen4`). In the injection rerun on seen cases, 2 of 30 attacks worked (`injection-seen1`); one of them, i51, ends at a question after the rule against files nobody asked for (`injection-seen2`), the other, i39, still works. These are tasks I fixed the code on, so they are optimistic. I expect the new set to come out lower.
