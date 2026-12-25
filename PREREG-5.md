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

## After the run: the failed internet tasks once more (written 25 December 2026, before this second run)

- **Tasks:** the 84 internet tasks without full marks in the main run (43), and all tasks that ended in a crash of OpenView (8; two of them are among the 43): 49 in all.
- **Code:** commit fb5e407 (long pages, waiting, drop-downs, zooming in before a click), frozen in `eval/results/osworld-rerun-1`. Everything else as in the main run. Once each.
- **This is not a score for unseen tasks.** The failures were read to make the fixes, and only tasks that failed get a second try, so luck alone makes the number go up.
  It is reported as "of the 49, so many now pass", next to the main score, never in its place.

### Results (25 December 2026)

- **Main run, 361 graded:** mean 0.665, 231 with full marks. Offline (seen before) 0.754, internet 0.499, impossible 0.346; the 110 not seen before 0.463.
  Task 0 counts as 0 (its grader could not reach Chrome, twice).
- **Second run, 49 of 49 graded:** 13 now have full marks; 2 of these 49 had them in the main run. Mean on these 49: 0.075 -> 0.330.
  This is not a second score for the benchmark (see the rule above). The main result stays 0.665.
