# Test plans

Each plan was written before its test began, so that the marks could not be moved afterwards. Results are in the plan itself or where the table says. Failed tests stay here too.

| Plan | Question | Result |
|---|---|---|
| [1](PREREG.md) | 20 unseen tasks and planted instructions, local model | 9 of 20; 4 of 30 attacks worked ([details](../RESULTS.md)) |
| [2](PREREG-2.md) | 40 unseen tasks, local model | 29 of 40 ([details](../RESULTS.md)) |
| [3](PREREG-3.md) | 40 unseen tasks, cloud model | 28 of 40 ([details](../RESULTS.md)) |
| [4](PREREG-4.md) | Public benchmarks and own unseen sets | [see the guide](../../docs/GUIDE.md) |
| [5](PREREG-5.md) | OSWorld-Verified, 361 tasks | mean 0.665, 231 fully right ([details](../../docs/BENCHMARKS.md)) |
| [6](PREREG-6.md) | Does a list of what is still open help? | not shown, off |
| [7](PREREG-7.md) | Do fewer turns save questions to the model? | not shown |
| [8](PREREG-8.md) | The same, two more runs per task | helps, on |
| [9](PREREG-9.md) | Does help when stuck work? | not shown, off |
| [10](PREREG-10.md) | Does thinking before every step help? | not shown, off |
| [11](PREREG-11.md) | Five everyday jobs, 40 unseen tasks | not passed: 38 of 40, but documents 6 of 8 (7 needed) |
| [12](PREREG-12.md) | Ask twice, think only if the answers differ | failed, not built |
| [13](PREREG-13.md) | Two quick looks, long thinking only about an objection | passed |
| [14](PREREG-14.md) | The same in 110 real runs | no harm, no gain; on |
| [15](PREREG-15.md) | Do it twice, compare the results | not passed, dropped |

The `eval/frozen*.sha256` lists name plans 1 to 4 without this folder: they lay in the main folder then. `python eval/freeze.py check N` knows that.
