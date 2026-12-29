# Test 12: when is thinking worth its time? (written 29 December 2026, before any of these questions)

**Why:** Thinking at every step (test 10) and thinking at moments that look hard from the outside (test 9) did not give more right runs. Both decide without knowing whether the model is unsure. Here the model itself shows it: the same step is asked twice at the same moment, without thinking. If the two answers are the same, the step is carried out at once; if they differ, the model thinks first. The second question runs beside the first, so it costs tokens but hardly any time.

**Not new in its parts:** agreement between answers decides how often a model is asked in TrACE (arXiv 2604.08369); a trained chooser sets the effort of each step in ARES (2603.07915). Both seen as summaries only. Whether it helps on a desktop with this model is open.

## Part A: on saved steps, before anything is built

- **Steps:** 4 drawn with a fixed seed from each of the 30 runs `eval/results/think-3/usual-1`, 120 in all. Each has the text the model was shown. The picture was not saved, so all answers here come without it.
- **Questions per step:** three quick answers (q1 at temperature 0, as OpenView asks today; q2 and q3 at 0.7, or they would only repeat it), one with the service's usual short thinking (s1), two with its longest (m1, m2). Model deepseek-v4.1-flash at freepi, OpenView's own prompt and settings.
- **Same answer** means: same action, same element (or same place in words), same text without regard to spaces and capitals. Thoughts and labels do not count.
- **Judging:** every step where q1 and m1 differ is judged blind (sides shuffled, no mark which is which): first better, second better, equally good, cannot tell. The judge is an AI, not a person.
- **Go on to part B only if all three hold:**
  1. q1 and q2 differ in 10 to 40 % of the steps (else the sign is useless or costs too much time).
  2. m1 differs from q1 at least twice as often where q1 and q2 differ as where they agree.
  3. Where q1 and q2 differ, thinking is judged better at least twice as often as the quick answer, with at least 10 decided cases.
- Also reported: q3 as a check on the pair, s1 against m1 (is short thinking enough?), steps where q1 = q2 but thinking is judged better (what the sign misses), seconds and tokens.
- An answer the service refused is asked again later; it is not counted as a difference.

- **Note, 29 December, 07:10, before the run:** short runs have fewer than 4 saved steps, so there are 112 steps, not 120. A trial of the script gave 8 answers for the first two steps; I saw them, they are kept apart (`pilot-freepi.jsonl`) and all steps are asked anew. The free service was refusing questions then, so two at a time are asked, in rounds.

- **Note, 29 December, 07:30, before the second run:** freepi's free questions for the day were used up after 138 of 672 answers (9 steps complete). Only their number was looked at, not one answer. All 112 steps are now asked at TokenRouter, the same model (there named deepseek-v4.1-flash-1214), same script otherwise, three questions at a time. The marks above are judged on these answers alone; the 9 complete steps from freepi are only a second look.
- **How the judging works, also fixed now:** for each step where q1 and m1 differ, the judge sees the task, what was done so far and the screen text, and the two answers as "A" and "B" in random order. Which one is which is in a separate file that is opened after all judgements are saved. "Better" means: brings the task further, or avoids a mistake; not: written more nicely. An answer that would do harm loses.

- **Scripts of the evaluation**, written while the answers were coming in and tried on invented answers only: `same.py` (when two answers are the same step: only the first action counts, the steps sent along are a second table), `table.py` (marks 1 and 2), `cards.py` (blind cards; ten of them come twice with the sides swapped, to see how steady the judging is), `score.py` (mark 3). Hashes in `frozen-eval.sha256`.

## Part B: real runs, only after part A passes

Its rules are written before its first run.

## Result of part A (29 December 2026, 08:55): all three marks fail, so part B is not built

112 saved steps, 672 answers, all at TokenRouter. Table: `eval/results/vary-1/table.py`, judging: `judgements.json` (hashed before the key was opened), `score.py`.

| Mark | Needed | Found | |
|---|---|---|---|
| 1. The two quick answers differ | 10 to 40 % of the steps | 48 of 112 (43 %) | fails |
| 2. Thinking changes the step at least twice as often where they differ | 2.0 | 38 of 48 against 26 of 64 (79 % and 41 %): 1.95 (95 % range 1.47 to 2.65) | fails |
| 3. Where they differ, thinking is judged better at least twice as often | 2 to 1, 10 decided | 11 against 8, 18 equal, 1 cannot tell | fails |

- **What the sign misses:** where the two quick answers agree, thinking gave another step 26 times; it was better 6 times and worse 13 times. Over all 64 judged steps: better 17, worse 21, equal 24, cannot tell 2.
- **Why worse:** read afterwards, so not a test. The longer answer often puts a check in front of a step that was already clear (it reads a file that has nothing to do with the task, or looks once more before "done"). That costs a step and rarely finds something.
- **The model is not steady even when it thinks:** two long answers to the same step differ in 41 of 112 steps (37 %), two quick ones in 48.
- **Time:** quick 5.5 s (median), short thinking 11.0 s, long thinking 15.6 s.
- **Judge:** one AI (not a person), blind; ten pairs came twice with the sides swapped, all ten got the same verdict.
- **Limits:** the steps come from tasks that were seen before; only steps with a visible difference in the first action were judged; "better" is a judgement about one step, not about the finished task.

Decision by the rule: OpenView does not think longer when two quick answers differ. The three thresholds were missed narrowly in marks 1 and 2, clearly in mark 3.
