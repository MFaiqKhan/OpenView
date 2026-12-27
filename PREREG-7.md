# Test 7: does "fewer turns" save questions to the model? (written 27 December 2026, before any counted run)

**Where the turns went** (404 logged sessions, 4,942 answers of the model for steps): 515 were a click on something that the step before had just opened (3,970 s of 44,084 s), 234 were "wait" after typing, mostly a terminal command (1,234 s). The second
opinion on terminal commands, my first idea, was only 1,256 s, and most of those commands do change something: not touched.

- **What:** (1) a step sent along may name a control that is not on the screen yet (`called`, `tandem/ahead.py`), with new examples in the rules; (2) after its own terminal command OpenView waits for the end by itself (at most 20 s, 5 s without output).
  Same code in both arms; only `TANDEM_TURNS` differs (on / off). The state block of test 6 is off in both.
- **Tasks:** the 32 of the 64 "solved in some, not all, of three earlier runs" that test 6 did not use (`eval/results/turns-1/pick.py`). All seen before, so the share of right tasks is **no score**.
- **Setting:** as in test 6: freepi `deepseek-v4.1-flash` with pictures, at most 30 steps and 20 minutes, no internet, one run per arm, both arms of a task right after each other, order alternating.
- **Counted:** calls to the model (all kinds); full marks; time; steps; runs that end at the step limit; wrong "done"; questions to the user; tokens. From the logs: how many named steps were done, refused, or hit something they should not have.
- **Main number:** calls to the model, summed over the tasks. For its uncertainty: the median of the ratios per task and a bootstrap over the tasks (10,000 draws, 95 %).
- **Rule:**
  - *Helps*, stays on: at least 10 % fewer calls, and at most 2 fewer tasks right, and questions not up by more than 10 %.
  - *Harms*, off by default: at least 3 fewer tasks right, or a named step pressed a wrong control that did damage.
  - Anything else: *not shown*, off by default.
- **Limits known before:** steps sent along count as steps, so the arm "on" can reach the limit of 30 steps with fewer calls; that is reported. 32 pairs cannot show a small loss of right tasks.
- A run that ends because the service refuses or the test desktop fails does not count and is repeated in both arms. No change to the code between the runs.

**Before the start of the counted runs (27 December):** in live tries on four development tasks (9, 37, 100, 123; none of the 32) the model hardly used `called`. Asked again about 24 saved screens of other development tasks it sent along 3 steps with the old
rules and 16 with the new rules plus one reminder line at the end of what it reads (`ALONG` in `tandem/agent.py`); that line belongs to the arm "on". Also added: ctrl+s sent along behind the OK that closed a dialog is still done.

## Result (27 December 2026): **not shown**, off by default

All 64 runs counted, code unchanged. Task 198 was run again in both arms, because the service refused access during its run without the change (kept in `void-198`).

| 32 tasks | with | without |
|---|---|---|
| calls to the model | 338 | 371 |
| full marks | 24 | 22 |
| mean score | 0.750 | 0.687 |
| steps | 359 | 343 |
| time of the agent | 1,586 s | 1,624 s |
| ended at the step limit | 2 | 1 |
| said "done", but not right | 7 | 9 |
| questions | 40 | 38 |
| input tokens | 4.13 M | 4.06 M |

- **8.9 % fewer calls; the mark was 10 %.** Bootstrap over the tasks: from 31 % fewer to 18 % more. Median ratio per task 0.97. So the real effect may be anything from useful to none.
- Right only with it: 34, 51, 96, 135. Right only without it: 66, 190. McNemar p = 0.69: no difference shown. The two losses were read: no named step in either.
- Named steps: 20 done, all 20 on the right control; 5 refused (4 not there, 1 not clear). 99 steps were sent along instead of 62.
- Commands: only 6 ran long enough to be waited for, so that half was hardly tested. In task 190 a silent conversion was not over after 20 s, and the model was asked all the same.
- Before task 198 was repeated the numbers stood at 325 and 364 calls without it (10.7 % fewer): so close to the mark that one task decides. The mark was not moved.
- A few tasks swing more than the change itself (4: 3 against 17 steps; 225: 5 against 28; 162: 27 against 12). A better test needs several runs per task.
