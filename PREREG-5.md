# Round 5: all of OSWorld-Verified that needs no Google account (written 25 December 2026, before the run)

- **Tasks:** 361 = OSWorld's own list `test_nogdrive.json`: 251 that need no internet, 84 that need it, 26 that are impossible. Left out: 8 that need a
  Google Drive account. The MiniSkydive paper says 360 and does not list them.
- **One run**, in a random order fixed by a seed. Code frozen (`eval/results/osworld-360/code.sha256`). Nothing is changed or looked up to help it meanwhile.
- **Model:** `deepseek/deepseek-v4.1-flash-1214-free` on TokenRouter, still pictures plus the screen as text. **30 steps**, as in the paper (earlier runs: 40). 1,800 s a task.
- **Impossible tasks:** OSWorld's own rule. OpenView ends with `"impossible": true` = OSWorld's `FAIL`: 1 point there, 0 points on every other task.
- **Internet:** open, from Pakistan, without the proxy OSWorld suggests for 49 of the tasks. Pages that block us or look different count as they come out.
  The test user says yes to every question, except to buying.
- **Score:** mean over all 361, and the share with full marks. A task that is not graded because our test setup failed (desktop did not start, setup or grader crashed) or
  because the model service refused every request may be run again, at most twice, and is listed. After that it counts as 0. No other task is repeated.
- **Not unseen:** the failures of the 251 were read in December and OpenView was changed because of them. Of the 110 others only the one-line instructions were seen, today,
  before the freeze; none was ever run with a model. The two parts are reported separately.
- Changed today, before the freeze: the mark `impossible` with its line in the instructions (it did not exist, and an agent without it cannot score on those 26).
- Pilot: tasks 0 and 9 (seen before) with the model; setup and grader only for 256, 260, 274, 287, 343, 345, 356.
