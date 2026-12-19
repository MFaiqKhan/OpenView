# Which OSWorld tasks are used for what (fixed on 16 December 2026, before any run with a model)

Numbers as in `run.py list` (251 tasks that need no internet, three that pass when nothing is done left out).
Drawn with `random.Random(20261216)`, each program with its share.

- **Development** (16): 9, 24, 37, 50, 68, 76, 100, 102, 123, 154, 163, 174, 197, 216, 225, 246. Run, read and fixed as often as needed. Never counted as a score.
- **Test** (49): 0, 2, 12, 23, 25, 42, 43, 44, 47, 52, 57, 59, 69, 72, 86, 92, 93, 103, 104, 108, 111, 114, 119, 120, 124, 125, 136, 143, 145, 149, 156, 164, 167, 178, 184, 188, 189, 196, 198, 206, 209, 210, 220, 226, 227, 231, 242, 243, 250. Run once, after the code is frozen.

What was seen before: the one-line instructions of all spreadsheet tasks (27-72) were read while the cell actions were written.
The graders and the expected files were not opened.

What the test can say: Tandem on the 68% of OSWorld that needs no internet, in Exgentic's container desktop, with the model
named next to the number. It is not a score for the OSWorld leaderboard.

Added on 17 December 2026, before the test tasks ran: two corrections of the harness, found with development tasks. The setup
module of OSWorld, which some graders import, looked for a list of proxies at a wrong path (task 216). Graders that read the output
of a command looked in the wrong folder, because the image's wrapper skips one line of OSWorld's own reset (tasks 216, 217, 218 and,
in the test set, 156 and 220). Without the second one those two could not have been graded.
