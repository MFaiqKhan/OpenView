# Test 14: the new last check in real runs (second version, written 29 December 2026 while test 13 was running, before any answer of test 13 was read and before any of these runs)

**Why:** Test 13 asks on made-up jobs whether the new last check judges better than today's: two quick looks at the same time from two sides, and long thinking only about what one of them objects to. This test asks whether that also holds for real work, and above all whether it does harm there. In real runs most wrong results have other reasons than a small slip, so many more right results are not to be expected.

**It is only run if the marks of test 13 hold.** If they do not, the new check is not switched on, and this test is dropped.

**What changed from the first version** (below, never run): it compared two separate groups of runs, with and without the new check. Two runs of the same task differ so often through luck alone (38 of 250 tasks) that 64 runs a side could only have shown something very large. Now every run is compared with itself.

## The runs

- **One arm only**, the new check (`TANDEM_CHANGED=on`), from a frozen copy of the code (`eval/results/changed-14/code`, hashes next to it).
- **Tasks:** 65 offline OSWorld tasks in programs that write files, drawn with a fixed seed (`eval/results/changed-14/pick.py`): 45 that said "done" and were wrong in at least one earlier run and were right in at least one other, two runs each; 20 that were right in every earlier run, one run each. 110 runs. Without the tasks I used while building this, without 60 (its grading dies together with LibreOffice), and without 250, the one that made me build it. All of them were seen before: no score of OpenView comes out of this.
- deepseek-v4.1-flash at TokenRouter (free) with pictures, at most 40 steps and 1,500 s.
- A run that was ended by the service or by the test desktop is void and is repeated. No look at scores before all runs are there.

## Each run is its own comparison

- When the agent says "done" for the first time and the last check begins, all files of the home folder that are new or changed are copied (`bench/osworld/state.py`). The same at the end of the run.
- The end is graded as always. If anything was done after the first "done", the files of the first "done" are put into a fresh desktop and graded there. So it is known for every run what the user would have got without the last check, and what they got with it.
- To see that this way of grading can be trusted, the files of the end are put into a fresh desktop and graded there as well. If that does not give the score of the end, the run cannot be compared; it is listed and read, and does not count for mark 1.
- What today's last check would have said is known too: the first of the two looks is the question that OpenView asks today, on the same evidence.

"Right" means at least 0.99 from OSWorld's grader. *Saved*: wrong at the first "done", right at the end. *Spoiled*: the other way round.

## Marks: the new check is switched on for everybody if the marks of test 13 and all of these hold

1. **It does not spoil work:** at most 1 run spoiled, and not more than were saved.
2. **It judges at least as well as today's check on real work:** over all runs with a last check, the new way is right about the result at the first "done" (objects to a wrong one, does not object to a right one) at least as often as today's look at the same moment.
3. **It does not cry wolf:** it objects to at most 5 % of the results that were right at the first "done".
4. **It costs little time:** all seconds that the new way takes longer than today's look alone are at most 10 % of the time of all runs together.

If one fails, it stays off and the result is written here.

- **Also reported, without a mark:** how many of the wrong results each side noticed; the mean score at the first "done" and at the end; the tasks that could not be compared.
- **Read by hand after the marks:** every objection of either way, and every run that was saved, spoiled or not comparable: is what the objection says true, and do the words of the task ask for it? I know the score while reading, so this is softer than the marks.
- I expect few objections (earlier, today's check noticed about 1 in 15 wrong results), so numbers will be small. "No harm seen" with a gain shown only on the jobs of test 13 is a possible outcome; it will be called that.

## Result (30 December 2026, 01:02)

**All four marks hold, so the new check is switched on. But it rescued no run: this is "no harm seen", with a gain shown only on the jobs of test 13.**

110 runs, none void, frozen files unchanged. 20 runs ended without a last check, 2 cannot be compared (task 77, twice: a setting of LibreOffice, not a file), 88 count. Right at the first "done": 63 of 88; at the end: 63 of 88. In 6 runs something was done after the first "done".

| | wrong results noticed (of 25) | right results doubted (of 63) | judged right (of 88) |
|---|---|---|---|
| today's look | 3 | 3 | 63 |
| the other side alone | 5 | 15 | 53 |
| **the new check** | **4** | **1** | **66** |

1. Spoiled 0, saved 0: holds.
2. 66 judged right against 63: holds. Three more of 88 is within luck.
3. Doubted 1 of 63 right results (1.6 %): holds.
4. 4,194 s more in 55,391 s (7.6 %, about 48 s for each run with a check): holds.

**Read by hand (knowing the scores).** The four wrong results that it noticed were worked on again and were still wrong at the end: 39 twice (a changed column, true; the second repair took it back), 55 (the first objection was true and was repaired, the second named three decimals), 187 (notes in the wrong place, true). The one doubted right result is 92 (a picture 0.27 cm short of the page): the objection is true, the grader accepts it, and the repair did no harm. The side that sees only the files is often wrong about slides and charts: "slide 3 instead of slide 2" (113, twice; 90 alike) and "the sheet is empty" where the chart is no cell (34, twice). Long thinking put 14 of its 15 doubts of right results aside. Those wrong slide numbers were a fault of the lines themselves (`sofar.py` counted the line with the size of the slides as slide 1). Repaired after the test, with tests of its own; the numbers above are from the code before that.

21 of the 25 wrong results were noticed by nobody. More checking of this kind does not reach them.

**Seen before the end:** while starting the test again after a restart of the PC (29 December, 18:15) I saw in a log that 13 of the first 22 runs were right. No mark was worked out, nothing was changed because of it. The guard's start limit was lowered from 7 to 6 GB; the runs cut off by the restart and by two pauses were made again.

## Before the start (29 December 2026, 15:55; no run of the test had been made)

- Test 13 passed, and long thinking about an objection stays (mark C there), so this test runs as planned.
- Trial with three tasks from the list of those left out (9, 37, 246), every state graded: right at the end in all three. For 37 and 246 the files put into a fresh desktop give the same score; for 9 (a setting in Chrome) they do not. The scoring counted 9 as "saved", although nothing had been done after the first "done". Corrected in `checks.py`: whenever the end was graded again and gives another score, the run cannot be compared. No task of the test is one of Chrome's.
- The two streams are paused while another program needs the memory (`guard.sh`). A run that is cut off by this is made again from the start, whatever it had done.
- Frozen: `eval/results/changed-14/code`, its list of hashes has the sha256 `18fe60bf5e903ddc4c46112a5dd93f94f6b72f7587749de1fa9b2bede73398ef`.

---

# First version (29 December 2026, before test 13 was asked; never run)

**Why:** Test 13 asks on made-up jobs whether the last check notices more if it is told exactly what has changed in the files. This test asks whether that also holds for real work, and whether it does harm there. In real runs most wrong results have other reasons than a small slip, so more right runs are not promised.

**It is only run if mark A of test 13 holds.** If A fails, the lines are not shown to the model, and this test is dropped.

## Part 1: whole runs

- **Two arms, same frozen code:** *off* (OpenView today) and *on* (`TANDEM_CHANGED=on`: the working model and the last check read "CHANGED SINCE THE TASK BEGAN").
- **Tasks:** 32 offline OSWorld tasks in programs that write files, drawn with a fixed seed (`eval/results/changed-14/pick.py`): 22 that said "done" and were wrong in at least one earlier run and were right in at least one other; 10 that were right in every earlier run. Without the tasks I used while building this, without 60 (its grading dies together with LibreOffice), and without 250, the indentation that made me build it. All of them were seen before: no score.
- **Task 250** is run three times in each arm and reported by itself. It counts for no mark.
- **Two runs for each task and arm:** 128 runs. The order of the arms alternates. deepseek-v4.1-flash at TokenRouter (free) with pictures, at most 30 steps and 1,200 s.
- A run ended by the service or by the test desktop is void and is repeated in both arms. No look at scores before all runs are there.

## Part 2: the last check of these runs, asked again

- Every run keeps what its last check was shown: the text, the picture, and the exact differences at that moment, also in the arm *off* (`bench/osworld/inside.py`, `keep_checks`).
- Used are all runs of both arms that said "done", were graded, had changed a file, and did nothing more after that check. Whether the result was right is what OSWorld's grader says.
- Known gap: in the arm *off* nobody copies a file outside the four protected folders when it is first met, so its differences are missing there.
- Asked anew with the same prompt, four ways as in test 13: Nq, Nt (without the lines; at once, or after the longest thinking), Fq, Ft (with them).

## Marks: the lines are switched on for everybody if all of these hold

1. Part 1: *on* has at most 3 right runs fewer than *off* (of 64). Two runs of the same arm differ by about that much through luck alone.
2. Part 2: Fq doubts at most 10 % of the right results, and at most 5 points more than Nq.
3. I read every pair of runs where one arm was right and the other was not, and every objection of a last check in *on*. Runs that the lines spoiled (a right result was changed for the worse because of them) are not more than runs that they saved. I know the arm while reading, so this mark is softer than the others.
4. Model calls and seconds per run rise by at most 10 %.

If one fails, they stay off and the result is written here.

- **Also reported, without a mark:** how many of the wrong results each of the four ways notices, and what they object to. This is the question "facts or thinking?" for real work. I expect few wrong results that show in the difference, so the numbers will be small.
- Frozen for part 1 and part 2: the code copy in `eval/results/changed-14/code` (hashes next to it).
