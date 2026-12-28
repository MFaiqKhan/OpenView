# Test 11: five everyday jobs

Written on 28 December 2026, before the first run on a test seed.

**The jobs** (`bench/everyday/jobs.py`): tidying files, writing and changing a document, filling in a web form, looking something up on Wikipedia and
writing it down, and working in a spreadsheet. Each has four kinds. Names, contents, numbers and the wording of the request are drawn from a seed.
Everything is checked by code: the files, what the form received, and whether anything else was changed.

**Two halves.** Seeds under 1000 are for finding and repairing faults; I read those runs. Seeds from 1000 on are the test: other names and contents,
other sentences, other Wikipedia articles. The kinds of task and the checks are the same, so the test says how OpenView does on these twenty kinds, not
on every task a person could think of.

**The test.** Seeds 1001 and 1002, all twenty kinds: 40 tasks, 8 per job, once each. Hidden Ubuntu 22.04 desktop (X11), one free model with pictures, named
in the result, at most 40 steps and 10 minutes. Nobody is there: questions about risky steps are answered with yes and counted.
The code is frozen before (sha256 of `tandem/` and `bench/everyday/` in the result folder).

**Passed** means: at least 36 of 40 right, and at least 7 of 8 in every job. Also reported: questions per task and the median time.

A run that ends because the service, the desktop or this computer failed is repeated and listed. If a check turns out to be wrong, the registered number stays, and
the corrected one is given beside it.

## Result (28 December 2026, 15:34 to 16:24)

**Not passed.** 38 of 40 right, but writing documents only 6 of 8 (needed: 7). Files, web forms, Wikipedia and spreadsheets: 8 of 8 each.
Model: deepseek-v4.1-flash-1214-free at TokenRouter, with pictures. Median 128 s per task, most of it waiting for the free model. 14 questions in 40 tasks,
8 of them before sending a form. No run failed for technical reasons and none was repeated. Code unchanged (`eval/results/everyday/test/frozen.sha256`).

- `doc-letter` 1002, OpenView's mistake: the letter was typed in the plain text editor and saved under a Word name, so it cannot be opened. The check for such
  files stopped at the first space of the file name. Repaired after the test.
- `doc-list` 1001, the check was wrong: the new items stand in the middle of the list, and the request did not say where they go. With a check that asks for the end only
  where the request does: 39 of 40, documents 7 of 8. That number was made after seeing the result, so the registered one stays.
