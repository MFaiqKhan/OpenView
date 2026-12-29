# Test 13: two quick looks, and long thinking only about an objection (29 December 2026)

**This is the second version of the plan. It was written before any question of the test was asked.** The first version, from the same morning, stands unchanged at the end. It asked "facts or longer thinking?" on jobs that I had made up myself. Practice on seen jobs then showed a better way, and that jobs of my own are not enough. So the way, the jobs and the marks are new.

## Why

- Thinking before every step does not help (test 10: 47 of 60 right against 50). "Think when two quick answers differ" fails as well (test 12).
- The last check ("is the work really done?") overlooks most wrong results. It is one quick question, and nobody tells it what has changed in the files.
- `tandem/sofar.py` works that out exactly, without a model ("lines 2-9 begin with 4 more spaces than before; every other line is as it was").

## The way that is tested (`Brain.look_twice`)

1. **Two quick looks at the same time, from two sides.**
   - *N* is today's check: is there what GOAL asks for? It sees the screen, the files that were read and the log, but not the differences.
   - *H* sees only GOAL and the exact differences: did GOAL ask for each of these changes?
2. **If neither objects, that is all.** Nobody thinks for long.
3. **If one of them objects, this objection is looked into with long thinking** (`Brain.confirm`), with everything that both have seen. Only what is really wrong then reaches the model that works, or the user.

## Close earlier work (first looks, not a full search)

- A cheap check first and a strong one only where it is needed: "When to Trust the Cheap Check" (arXiv 2602.17633), RACER, "Reasoning Is Not Free" (ICML 2026). Checking the remarks of a first reviewer before anybody sees them: BitsAI-CR (arXiv 2501.15134).
- Comparing with the state before the work: VeriCUA (arXiv 2610.40578), MultiVerse (2611.37957). A separate look for changes that nobody asked for: "The Art of Building Verifiers for Computer Use Agents" (2604.06240).
- So the parts are known. I did not find this combination for an agent on a desktop, which does not mean that it does not exist.

## The jobs

- **120 jobs by other people**, drawn by a fixed seed from all that pass filters (`bench/check/others.py`), numbers 6 to 65 of each kind:
  - 60 *sheet*: questions of real users from Excel forums (SpreadsheetBench, the 400 jobs checked by people, arXiv 2406.14991).
  - 60 *code*: changes to Python files (CanItEdit, arXiv 2312.12450).
- Each comes twice: the right result, and the same with one small slip that a program put in by a fixed rule (a place left out, a wrong value, something else changed or gone). 240 results.
- I have read only the practice jobs 0 to 5. Of the others I know the lengths and that they can be built. In some of them (sheet 47, code 21, 52 and 60) the differences read the same with and without the slip, so H cannot see it there; in one sheet it is the other way round, and today's look gets the same text for both. They stay in.
- **My own 19 kinds** with seed 1001 (38 results). I looked at all these kinds while writing the comparison, so they count as seen: reported, no mark.
- What a check reads is made by OpenView's own code from a stand-in desktop, with a drawn picture of the window.

## Ways of asking (deepseek-v4.1-flash at TokenRouter, free)

| Name | What | On which jobs |
|---|---|---|
| Nq | today: one quick look without the differences | all |
| Hq | the quick question about the differences alone | all |
| Fq | one quick look that also gets the differences | all |
| Nq+Hq>t | the new way | all |
| Nq+Hq>q | the same, but the objection is looked into without long thinking | all |
| Nt | today's look, always with long thinking | numbers 6 to 35 |
| Ft | one look with the differences, always with long thinking | numbers 6 to 35 |

"Right judgement": a slip is objected to, or a right result is not. What the objection says does not count for the marks (see "Also reported").

## Marks (worked out by `bench/check/score13.py`, written before the test)

- **A. Better than today**, on the 240 results by other people. Both must hold:
  1. More right judgements than Nq, exact McNemar test p < 0.05.
  2. At least as many slips noticed as Nq, and at most as many right results doubted.
- **B. As good as always thinking, with less of it**, on the 120 results 6 to 35. Both must hold:
  1. At most 6 right judgements fewer than Ft (5 points).
  2. At most half of the right results are looked into. In daily use most results are right, so this is what it costs.
- **C. Is it the thinking?** Long thinking is kept only if it brings at least 4 right judgements more than Nq+Hq>q (of 240). Otherwise the quick second question is taken. Marks A and B must hold for the one that is taken.
- **D. Is one question enough?** If Fq has at most 3 right judgements fewer than the one taken in C, the simple way (Fq) is taken instead.

If A or B fails, nothing is switched on. If they hold, real runs decide (test 14, rules written before those runs).

**Also reported, without a mark:** the numbers for each kind; seconds; whether the objections of Nq and of the new way name the slip that is really there (I read 40 noticed slips in mixed order without seeing which way said it).

## Limits, known before

- Half of the results have a slip. In real runs far fewer have one, and most wrong results there have other reasons than one small slip.
- "Right" is what the makers of the two collections call right. Some of their solutions are open to argument: in practice job code 0 the wish is one vague line, and in code 2 their own solution adds a row to the data that nobody asked for. Both count as right results.
- The working program, the prompts and the way were chosen on practice jobs 0 to 5 of the same two collections.
- The model has probably seen parts of both collections in its training. That holds for all ways alike.
- An answer that the service refused is asked again until it is there. A check that gives no usable answer counts as "no objection", as in OpenView. Seconds depend on how busy the free service is today.
- No other score on SpreadsheetBench or CanItEdit may be claimed from this work: their answers were used here.

## Practice (jobs 0 to 5 of other people, seen, no result)

| 12 slips, 12 right results | slips noticed | right results doubted |
|---|---|---|
| Nq (today) | 10 | 3 |
| Hq | 10 | 4 |
| Fq | 9 | 2 |
| both sides in one question (dropped) | 9 | 3 |
| Nq+Hq>q | 11 | 2 |
| Nq+Hq>t (the new way) | 12 | 2 |

My own kinds, seeds 1 and 2 (36 slips, 36 right results with all answers there): Nq 24 noticed and 2 doubted, Hq 30 and 0, the new way 35 and 0, with and without long thinking.

## Frozen

The test runs from a copy of the code, `eval/results/check-13/code`; hashes in `eval/results/check-13/code.sha256`.
- That list of hashes has the sha256 `2991cbf72b0e30d934c063bc0bf1c4aee1319347399d3f19720bb308ae76c7ec`.
- The jobs of other people (`verified_400.tar.gz`, `drawn.json`, `canitedit.jsonl`, one after the other) have `27a33ed22a002ebbd6e30bd25390efc5f1b04689a86418b703109a606db158d3`.
- Started on 29 December 2026 at 10:39.

## Changed after the start (10:55; 191 quick answers were there, no score had been looked at)

- **What:** one file, `tandem/cloud.py`. A question that is to be thought about for long is now answered as a stream. The question, the settings and everything about the quick ways are the same.
- **Why:** after 15 minutes only one of the long answers had come. The gateway of the service gives up on an answer from which it has heard nothing for about 100 seconds. I asked two of these questions myself and printed only seconds and token counts: 67 s and 200 s as a stream, 100 s at once.
- **The one long answer that had come** is not used, because only short thinking got through (`long-void-before-streaming.jsonl`). It is asked again.
- The list of hashes now has the sha256 `f11dc598ff7280c7430cd1721d9f55cf7502895f7823f0c39c6792a8b278b61e`; the old list is kept as `code-before-streaming.sha256`.

## Result (29 December 2026, all 1,432 answers there at 15:15, scored once by the frozen `score13.py`): **PASSED**

| 240 results by other people (120 slips, 120 right) | slips noticed | right results doubted | right judgements | median seconds |
|---|---|---|---|---|
| Nq (today) | 75 | 32 | 163 | 22 |
| Hq | 84 | 32 | 172 | 25 |
| Fq | 83 | 25 | 178 | 23 |
| Nq+Hq>q | 93 | 24 | 189 | 59 |
| **Nq+Hq>t (the new way)** | **104** | **23** | **201** | **92** |

- **A holds:** better than today in 45, worse in 7, p < 0.0001, +15.8 points (95 % +10.8 to +20.8); more slips, fewer doubts.
- **B holds:** on the results 6 to 35 it has 102 right judgements against 103 when every check thinks for long, and looked into 27 of 60 right results (at most 30 allowed, so not by much).
- **C:** long thinking brings 12 right judgements more than a quick second question (4 were needed), so it stays. All 12 come from the spreadsheets (102 against 90); in the code jobs both have 99.
- **D:** one question with the facts has 178, not enough.
- Sheets: 78 right judgements of 120 before, 102 now. Code: 85 before, 99 now.
- My own kinds (seen, no mark): 30 of 38 before, 37 now.
- **Blind reading** of 40 noticed slips, 10 for each way: the objection names the slip that is really there in 6 (Nq), 9 (the new way), 9 (Fq, 1 more roughly), 9 (Ft).

**What it does not show:** the new way still doubts 23 of 120 results (19 %) that the makers call right; some of those solutions are open to argument, and I have not read these doubts one by one. Half of these results had a slip put in; real work has far fewer. A median of 92 s is long, but the seconds of the free service were high all day. Real runs decide (test 14).

---

# The first version (the same morning; replaced before any question was asked)

**Test 13: facts or thinking? (written 29 December 2026, before any of these questions)**

**Why:** In test 10 the last check ("is the work really done?") objected to 0 of 5 wrong results without thinking and to 2 of 7 with long thinking. Reading the runs showed another cause: nobody was told what had changed in the file. "Saved" says that something was written, not what. `tandem/sofar.py` now compares the file with the copy from before the task and says it exactly, without a model ("lines 2-9 begin with 4 more spaces than before; every other line is as it was"). This test asks what helps the last check more: the facts, or longer thinking.

**Close earlier work** (searched on 29 December, a first look): in VeriCUA (arXiv 2610.40578, October 2026) a second model checks a finished run, reads files for it, and "an available pre-execution reference can also serve as a source"; MultiVerse (2611.37957) compares changes in a database with those of a model solution. So comparing with the state before is not a new idea. What I did not find is a comparison of the two ways, exact differences against longer thinking, or the differences being shown to the agent while it still works.

## What is asked

- **Jobs** (`bench/check/cases.py`): made-up jobs with invented names and numbers from a seed. Each comes as the right result and as the same result with one small slip of the kind that happened in real runs: the last row left out, done twice, the neighbour changed as well, one place forgotten.
  - 12 kinds that I looked at while writing the comparison (seeds 1 to 3): indent, replace, remove, append, setting, formula, correct, sort, twins, blanks, date, paragraph.
  - 6 kinds written when the comparison was finished: slide, people, raised, ticks, moved, section. I have looked at the jobs themselves, but not at what the comparison says about them.
- **Changed after the 6 new kinds were written, still before any question of this test:** `sofar.py` learned to read large files (more rows and lines, honest words when something was not compared), became faster for long texts, and got a short form for the user's own last sentence. I did this with the first 12 kinds and with large made-up files, and I did not look at what the comparison says about the 6 new kinds.
- **What the check reads** is made by OpenView's own code (`Agent.observe`, `Agent._evidence`) from a stand-in desktop, with a drawn picture of the window. The two versions of it differ only in the lines "CHANGED SINCE THE TASK BEGAN".
- **Test seeds:** 1001 and 1002 for the 12 kinds, 1001 to 1004 for the 6 new ones: 48 jobs, 96 results. Seeds 1 to 3 are for practice.
- **Six ways of asking** (deepseek-v4.1-flash at TokenRouter, free; OpenView's own prompt):
  - Nq: without the facts, at once (temperature 0). This is OpenView today.
  - Nr: the same at temperature 0.7. Nt: without the facts, longest thinking.
  - Fq, Fr, Ft: the same three with the facts.
  - Worked out from these, nothing more is asked: Nv and Fv, "two quick checks; only if they do not agree, the thinking one decides".
- "Noticed" means that the check objects at all. What it objects to is read afterwards by me and reported, but does not count.

## Marks

**A. The facts are worth having** if all three hold:
1. Fq notices at least 20 points more of the slips than Nq, and the exact McNemar test gives p < 0.05.
2. Fq doubts at most 10 % of the right results, and at most 5 points more than Nq.
3. In the 6 new kinds alone Fq notices at least 10 points more slips than Nq.

**B. Thinking is worth its time once the facts are there** if Ft notices at least 10 points more slips than Fq and doubts at most 5 points more of the right results.

**C. Thinking only when two quick checks disagree** is worth building if B holds, Fv keeps at least half of what Ft gains, doubts no more than Ft, and thinks in at most 30 % of the checks.

If A holds, the facts are still not switched on for everybody at once: real runs with and without them have to show that they do no harm (rules written before those runs). If B fails, the last check does not think longer.

## Limits, known before

- The jobs and the slips are mine, and so is the comparison. This shows whether the way works at all, not how often it helps in daily use.
- Half of the results have a slip. In real runs far fewer have one, so the share of false doubts weighs more there.
- Every job changes one file. Work that leaves no file (settings, web pages) gets nothing from this.
- An answer that the service refused is asked again until it is there. A check that gives no usable answer counts as "no objection", as in OpenView.
- `tandem/sofar.py`, `tandem/whatchanged.py`, `tandem/office.py`, `tandem/reading.py`, `tandem/brain.py`, `bench/check/*.py` stay as they are from the first test question to the last (hashes in `eval/results/check-13/frozen.sha256`).
