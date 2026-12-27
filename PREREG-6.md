# Test 6: does "where the task stands" help? (written 27 December 2026, before any run)

- **What:** `tandem/taskstate.py`, a few facts at the end of what the model reads. Same code in both arms; only the switch `TANDEM_STATE` differs (on / off).
- **Tasks:** 32 offline OSWorld tasks, drawn with a fixed seed (`eval/results/taskstate-1/pick.py`) from the 64 that this model had solved in some but not all of three earlier runs. There a difference can show best. All of them were seen before, so the share of right tasks is **no score** for OpenView, only a comparison of the two arms.
- **Setting:** freepi `deepseek-v4.1-flash` with pictures, at most 30 steps and 20 minutes, no internet, one run per arm, both arms of a task right after each other, the order alternating. Code: `eval/results/taskstate-1/code` (sha256 of the list in the log). The model is not told how many steps are left.
- **Counted:** tasks with full marks; steps; runs that end at the step limit; wrong "done"; time and input tokens; questions.
- **Rule:**
  - *Helps*: at least 6 more tasks right with it than without it, or at least 10% fewer steps in total and not fewer tasks right.
  - *Harms*: at least 3 fewer tasks right, or at least 10% more steps without more tasks right. Then it is switched off by default.
  - Anything else: *not shown*.
- **Limits known before:** with 32 pairs only a large gain can be proven (exact McNemar test, reported). A run that ends because the service refuses or the test desktop fails does not count and is repeated in both arms.
- No change to the code between the runs. Nothing is tuned on these tasks afterwards and then measured on them again as if new.

**Change before the start of the counted runs (27 December, 4 runs finished, 2 half done, all void):** the block listed the quoted password of the
test computer as "not typed yet" on every step. Sentences about passwords and PINs are now left out of the block (they still stand in GOAL). Found by reading the
text, not the results. The runs were started again from zero with the new code; the void ones are kept in `void-password-hint`.

## Result (27 December 2026): **not shown**

All 64 runs counted, none void, code unchanged. freepi answered every run.

| 32 tasks | with the block | without |
|---|---|---|
| full marks | 23 | 23 |
| mean score | 0.719 | 0.719 |
| steps | 468 | 464 |
| ended at the step limit | 3 | 3 |
| said "done", but not right | 8 | 6 |
| questions | 40 | 38 |
| input tokens | 5.80 M | 5.61 M |
| time of the agent | 1,932 s | 1,928 s |

- Right only with it: 29, 78, 99, 132, 134. Right only without it: 48, 72, 124, 167, 232. McNemar p = 1.
- The five losses were read: in none of them did the block visibly lead the model wrong. It never spoke of the block in its reasons.
- In 375 looks, "not saved yet" stood there 122 times (12 tasks), "quoted, but missing" 35 times (9 tasks), "only looked" never.
- Likely reasons, not tested: OpenView already catches repeats, reports every save and checks for unsaved text; tasks were short (median 12 steps), while the published gain came from long
  tasks across several programs, with another model, and from several changes at once.
- The rule above did not say what "not shown" means for the default. The stop rule in the literature review (section 6 and 7: no more right tasks and not 10% fewer turns = dropped) decides: **off by default**.
- By the way: 10 of 32 tasks ended differently although both arms scored the same. One run per task says little.
