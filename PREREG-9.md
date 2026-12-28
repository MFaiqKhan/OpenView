# Test 9: help when OpenView is stuck (written 28 December 2026, before any of these runs)

**What is new** (`tandem/helper.py`): at a hard moment another model, or the usual one with more time to think, decides the next two steps, at most 10 per task.
Hard moments: two of the last three steps failed; the same steps again and again; the second look doubts a finished result; the 15th step and every 8th after it.

- **Three arms, same frozen code** (list sha256 b30eb977ee6e…): *off*; *think* (the usual model, deepseek-v4.1-flash at freepi, thinks first at these moments); *other* (gemini-3-flash-preview, free tier).
- **What this can show:** *other* is a different model, not a proven stronger one. The really strong ones could not be used for free (quota used up, full, or request too large). So it says nothing about a paid top model.
- **Tasks:** 20, drawn with a fixed seed from the 84 that were stuck, out of steps or took 15 steps or more in the first full run (`eval/results/helper-1/pick.py`; no internet, none of the development tasks). All seen before and picked because they are hard: the share of right ones is no score.
- **Runs:** two per task and arm, 120 in all; the order of the arms changes from task to task. 30 steps, 1,200 s.
- **Main number:** right runs (full marks) out of 40. Range: bootstrap over the 20 tasks, both runs of a task drawn together, 10,000 draws, 95 %.
- **Rule, for each of the two arms against *off*:**
  - *Helps*: at least 6 more right runs of 40, the 95 % range of the difference lies above 0, and no damage by a step of the helper. *think* is then switched on by default; *other* stays a thing the user has to choose in any case, because it sends the screen to another company.
  - *Harms*: at least 4 fewer right runs, or damage. Then it is taken out.
  - Anything else: *not shown*; off by default, may stay for those who name a model.
- If more than a quarter of the helper's questions in *other* are refused by its service, that arm counts as *not tested*.
- Also reported: mean score, steps, time, calls, how often and why the helper was asked, questions to the user, step limit.
- A run ended by the usual service or by the test desktop is void and is repeated in all three arms. No look at scores before all runs are done, no change to the code between the runs.

## Result (28 December 2026)

Code hashes unchanged at the end. Task 171, run 1, was repeated twice in all three arms: the usual service refused one run in each of the first two rounds (once in *other*, once in *off*, both right after "Fit Page" on a scanned receipt). The third round counts. The void rounds are kept.

| | off | think | other |
|---|---|---|---|
| right runs of 40 (run 1, run 2) | **18** (8, 10) | **16** (8, 8) | 15 (8, 7) |
| difference to off, 95 % range | | -2 (-7 to +4) | -3 (-10 to +3) |
| mean score | 0.512 | 0.460 | 0.432 |
| steps / model calls | 743 / 652 | 755 / 593 | 696 / 647 |
| time, s | 4,249 | 4,144 | 4,498 |
| questions / step limit | 45 / 11 | 39 / 10 | 40 / 10 |
| runs with a hard moment that was helped | 0 | 28 | 22 |

- ***think*: not shown.** Off by default.
- ***other*: not tested.** Before the repeats, Gemini's free daily questions were used up after 13 answers and 18 of 31 questions were refused (the limit was a quarter); the usual model filled in, so its 15 says nothing about Gemini.
- Damage: the list of the 181 steps at hard moments was read, two runs in full (045, 088): none by a helper step. Before the last repeats; the repeated 171 runs were not read for this.
- Not as planned: two partial totals (38 % and 36 %, without the name of the arm) were seen in a progress check before the end. Nothing was changed after that.
