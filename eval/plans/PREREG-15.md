# Test 15: do it twice, compare the results (written 31 December 2026, before any of these runs)

**Question.** OpenView does a job twice from the same start, the second time without knowing the first. Does a plain comparison of the finished files, by code, tell when something is wrong?

**What is known already.** For agents that answer questions: trust the answer only if repeated runs agree (arXiv 2602.11619, which compares answers and steps). For code: ask where several solutions differ (ClarifyGPT, 2310.10996). Two clean runs often end in different states (2610.10062). New here would be: finished files of real desktop work, without any judge. I give that a 5 for "new".

**Seen before (practice, no evidence).** 31 pairs of test 14: files differ in 11 of 15 pairs with a wrong run and 0 of 16 with both right; difference 0.73. Steps: 0.22 with the best limit chosen afterwards. The comparison was written with these pairs in view.

**Runs.** 60 offline OSWorld tasks (`eval/results/twice-1/pick.py`, fixed seed): 30 right in every earlier run, 30 others; none from test 14, none used while building. All were run in earlier tests, so nothing here is a score of OpenView. Two runs each, 120 in all. Frozen code of commit fdedb85, deepseek-v4.1-flash (TokenRouter, free) with pictures, 40 steps, 1,500 s. Runs ended by the service or the test desktop are void and made again. No scores are looked at before all runs are there.

**A pair counts** if both runs said "done" and could be graded as they were at the first "done". "Wrong" = OSWorld's grader below 0.99. The others are counted and reported.

**The comparison** is `eval/results/twice-1/compare.py`, unchanged: words, shown cell values, pictures; not how things look; settings and helper scripts left out.

**Marks, all needed:**
1. With a wrong run in the pair, the files differ in at least 50%.
2. With both runs right, they differ in at most 15%.
3. The difference of the two shares is at least 0.40, and the lower end of its 95% interval (10,000 bootstrap draws of pairs) is above 0.
4. It beats the older idea: a larger difference than comparing the steps, even with the best limit for the steps chosen afterwards.
5. It beats today's last look: more wrong pairs noticed only by the files than only by the look (one-sided sign test, p < 0.05).

Fewer than 10 pairs with a wrong run, or fewer than 10 with both right: no result, and I say so.
**One mark missed: the idea is dropped as research, no second version.** If all hold: a second, stronger test with another model and new tasks before anything is written as a paper.

**What it cannot show:** that users find the question helpful; that it works for things that cannot be undone; that two runs with the same mistake are noticed.

## Result (31 December 2026, counted once, after all 120 runs)

**Not passed: marks 1, 3, 4 and 5 missed. The idea is dropped as research, no second version.** Locked files unchanged at the end. The PC restarted in the morning; two runs that were cut off (066 and 202, second run) were made again.

51 pairs count, 9 do not. 13 with a wrong run, 38 with both right.

| Mark | Needed | Found | |
|---|---|---|---|
| 1. files differ, a run wrong | at least 50% | 3 of 13 (23%) | missed |
| 2. files differ, both right | at most 15% | 3 of 38 (8%) | passed |
| 3. difference of the two | at least 0.40, interval above 0 | 0.15 (-0.08 to 0.42) | missed |
| 4. better than comparing steps | above 0.45 (their best limit, chosen afterwards) | 0.15 | missed |
| 5. better than today's last look | more noticed only by the files, p < 0.05 | 2 against 2, p = 0.69 | missed |

- In 9 of the 13 wrong pairs both runs were wrong; the files differed in 2 of these 9.
- In 4 pairs only one run was wrong; the files differed in 1. In the other 3 the comparison saw no difference, although the grader did: two were colours of text (73, 89) and one a setting of the program (81), and it leaves out looks and settings on purpose.
- Today's last look objected in 3 of 13 wrong pairs and in 0 of 38 right ones.
- The practice pairs (11 of 15) had promised far too much: the comparison was written with them in view.

Per pair: `eval/results/twice-1/result.txt`; interval and sign test: `marks.py` there (bootstrap seed 15).
