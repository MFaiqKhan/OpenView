# Test 8: "fewer turns" again, two more runs per task (written 28 December 2026, before any of these runs)

Test 7 gave 8.9 % fewer calls to the model (mark: 10 %) with one run per task, which is too noisy. The same test is repeated twice.

- **Same as test 7:** the 32 tasks, both arms, model, limits, and the very same frozen code (`eval/results/turns-1/code`, list sha256 567ddb0f…). Runs 2 and 3 go to `eval/results/turns-2` and `turns-3`. In run 3 the order of the two arms is turned round.
- **What decides:** only the 128 new runs (64 per arm). Test 7 is known already, so it does not count for the verdict; all three together are reported beside it.
- **Main number:** calls to the model, summed over the new runs. Range: bootstrap over the 32 tasks, both runs of a task drawn together (10,000 draws, 95 %).
- **Rule:**
  - *Helps*, switched on by default: at least 10 % fewer calls, at most 3 fewer right runs out of 64, questions to the user not up by more than 10 %, and no damage by a named step.
  - *Harms*: at least 6 fewer right runs of 64, or damage by a named step. Stays off.
  - Anything else: *not shown*, stays off. Then no third try with these tasks.
- Also reported: time, steps, step limit, wrong "done", tokens, tasks right in all three runs, named steps (right, wrong, refused).
- A run ended by the service or by the test desktop is void and is repeated in both arms. No look at scores before all runs are done, no change to the code between the runs.
- The tasks were all seen before: the share of right ones is no score.

## Result (28 December 2026): **helps**, on by default

All 128 runs counted, code unchanged (hashes checked before and after). Script: `eval/results/turns-2/eval8.py`.
Task 198 of run 3 was repeated in both arms, twice: the service's content filter refused requests in the first run (with) and in the first repeat (both arms). It came each time after a listing of files in the whole home folder, so it has nothing to do with the change. The void runs are kept (`turns-3/void-198`, `void-198b`).

| | with, runs 2+3 | without, runs 2+3 | with, all three | without, all three |
|---|---|---|---|---|
| calls to the model | 695 | 806 | 1,033 | 1,177 |
| right runs | 46 of 64 | 41 of 64 | 70 of 96 | 63 of 96 |
| mean score | 0.719 | 0.653 | 0.729 | 0.664 |
| steps | 729 | 710 | 1,088 | 1,053 |
| time of the agent | 2,900 s | 3,090 s | 4,487 s | 4,715 s |
| ended at the step limit | 5 | 5 | 7 | 6 |
| said "done", but not right | 14 | 17 | 21 | 26 |
| questions | 72 | 69 | 112 | 107 |
| input tokens | 7.95 M | 8.65 M | 12.08 M | 12.72 M |
| tasks right in every run | 18 of 32 | 15 of 32 | 18 of 32 | 15 of 32 |

- **13.8 % fewer calls** (mark: 10 %); questions up 4 % (allowed: 10 %); 5 more right runs, not fewer; no damage by a named step. So every part of the rule is met.
- **What is not certain:** the 95 % range goes from 29 % fewer to 2 % more, so it still includes no effect. Run 2 alone: 25 % fewer, run 3 alone: 1 % fewer. The median task saves nothing.
- One task carries much of it: VLC (225) needs 5 calls instead of 19 to 36, in all three runs. Without that task the saving is 8.8 % (worked out afterwards; the rule does not leave tasks out).
- Time: 6 % less. The five more right runs are not a proven gain.
- Named steps in runs 2 and 3: 52 done, all on the control that was named; 17 refused (12 not there, 4 not clear, 1 answers a window). "Reload" in task 135 was looked at: the model had damaged the document before and loaded it again on purpose.
- Commands waited for: 14, so that half is still little tested.
- After switching it on: 2,146 offline tests pass; in the hidden Wayland desktop hands 21/21 and four of the hard2 tasks (seen) as they should be. Not run on Windows or a Mac. `TANDEM_TURNS=off` switches it off.
