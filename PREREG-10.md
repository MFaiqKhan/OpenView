# Test 10: does thinking before every step help? (written 28 December 2026, before any of these runs)

**Why:** OpenView lets the model think first only after a step that did not work (about 17 % of its calls). In the MiniSkydive paper (arXiv 2612.35593) an agent without thinking after each step lost half of its score. This tests whether our agent would gain from more thinking, before anything is built for it.

- **Two arms, same frozen code** (list sha256 24c8c854af72…): *usual*; *always* (`TANDEM_THINK=always`, and the test's relay asks the service for its longest thinking, `reasoning_effort: max`, because its own default is only a few dozen tokens on most steps).
- **In *always* the last check and the second looks think too.** The test cannot tell apart which of them helped. Usual calls that think in *usual* (after a failed step) keep the service's default.
- **Tasks:** 30, drawn with a fixed seed from the 64 offline tasks that were solved in some earlier runs and not in others (`eval/results/think-3/pick.py`; without the development tasks and without 198, which the service refuses). All seen before: no score.
- **Runs:** two per task and arm, 120 in all; the order of the arms alternates. Model deepseek-v4.1-flash at freepi, with pictures, 30 steps, 1,200 s.
- **Main number:** right runs (full marks) out of 60. Range: bootstrap over the 30 tasks, both runs of a task drawn together, 10,000 draws, 95 %.
- **Rule:**
  - *Helps*: at least 7 more right runs, and the 95 % range of the difference lies above 0. Then "act now, think alongside" is built and tested by itself. Slow thinking before every step is not switched on because of this test.
  - *Harms*: at least 5 fewer right runs.
  - Anything else: *not shown*; nothing is built on it.
- Also reported: mean score, steps, calls, time, thought tokens, wrong "done", questions to the user, step limit.
- A run ended by the service or by the test desktop is void and is repeated in both arms. No look at scores before all runs are done, no change to the frozen code.

**28 December 2026, 13:05 (before the repeats).** The service's free daily limit ran out during the second run: 17 runs ended with "today's free questions are used up". By the rule above they are void, and both arms are repeated for these nine tasks (204, 205, 210, 213, 214, 238, 244, 248, 250; second run) on 29 December from 05:05. I had already computed the table when I noticed: usual 42, always 39 right of 60, void runs counted as wrong. Nothing was changed because of it.

**29 December 2026, 07:00 (before the last repeats).** Three of the repeated runs ended with "too many requests" from the service (task 244 *always*, task 248 both arms; second run). They are void by the rule above, so 244 and 248 are repeated in both arms. The table was already computed when this was noticed: usual 49, always 45 right of 60, void runs counted as wrong. Frozen code unchanged.

## Result (29 December 2026)

All 120 runs graded, frozen code unchanged.

| | usual | always |
|---|---|---|
| right runs of 60 (run 1, run 2) | **50** (23, 27) | **47** (22, 25) |
| difference, 95 % range | | -3 (-9 to +3) |
| mean score | 0.833 | 0.783 |
| steps / model calls | 767 / 656 | 727 / 664 |
| time, s | 3,858 | 6,024 (+56 %) |
| thought tokens | 36,746 (106 calls) | 514,456 (664 calls) |
| wrong "done" / questions / step limit | 5 / 62 / 7 | 7 / 48 / 5 |

- **Not shown.** Thinking before every step stays off, and "act now, think alongside" is not built.
- Better in 4 tasks, worse in 7, the same in 19. All tasks had been seen, one model, one service.
- One *always* run (task 64, run 1) ended as "paused by the user" although nobody was there. It was counted as it is; even as a right run the verdict would be the same.
