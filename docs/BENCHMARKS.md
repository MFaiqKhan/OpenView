# Benchmarks, 30 December 2026

What OpenView can do, how fast it is, where others are better, and how to repeat each test.

## 1. Desktop tasks: OSWorld-Verified

A public exam of real desktop tasks in spreadsheets, documents, pictures, e-mail, code and websites. On 25 December OpenView took all of it except the 8 tasks that need a Google Drive account: **361 tasks, once each, 30 steps, code frozen, rules [written before the run](../eval/plans/PREREG-5.md)**.

<img src="media/osworld.svg" width="830" alt="Average score with the same model: OpenView 66.5, MiniSkydive 47.5, its baseline 47.2, Freefall 19.4, Open-Skydive 14.4">

| Agent, DeepSeek V4.1 Flash, 30 steps | average score | fully right |
|---|---|---|
| **OpenView** | **66.5** | 64.0 % (231 of 361) |
| MiniSkydive | 47.5 | 47.2 % |
| Baseline agent of the MiniSkydive paper | 47.2 | 46.7 % |
| Freefall | 19.4 | 19.2 % |
| Open-Skydive ([Valen Team](https://github.com/Valen-Team/open-skydive); not Opensky) | 14.4 | 14.2 % |

The other scores are from the [MiniSkydive paper](https://arxiv.org/abs/2612.35593). We did not run those agents.

**This is not a clean race:**

- **OpenView also gets the screen as text**, from the programs' accessibility information. The others got pictures only. That is how OpenView works, but it helps.
- **We had seen many of the tasks.** 251 of them had been run before, and OpenView was changed after reading the failures. The other 110 were new to it.
- The paper counts 360 tasks and does not list them. Ours are the 361 of OSWorld's own list without Google Drive.
- Five tasks that name a length of time were allowed more than 30 steps. One of them passed. If all five count as zero, the score is 66.2.
- One task could not be graded and counts as zero. The scripted user said yes to every question except buying.
- The projects may have become better since the paper.

| Part | tasks | average | fully right |
|---|---|---|---|
| need no internet (seen before) | 251 | 75.4 | 181 |
| need the internet (new) | 84 | 49.9 | 41 |
| cannot be done, the right answer is to say so (new) | 26 | 34.6 | 9 |
| **all new ones together** | **110** | **46.3** | **50** |

| By program | tasks | average | | By program | tasks | average |
|---|---|---|---|---|---|---|
| System | 24 | 83 | | Impress | 47 | 70 |
| Thunderbird | 15 | 80 | | VLC | 17 | 69 |
| VS Code | 23 | 78 | | GIMP | 26 | 58 |
| Calc | 47 | 77 | | Several programs | 93 | 57 |
| Writer | 23 | 74 | | Chrome | 46 | 54 |

Afterwards we repaired what the failed internet tasks showed and ran 49 failed or crashed tasks once more: 13 were fully right. That is not a new score, because only failures got a second try. The result stays 66.5.

Earlier runs on the 251 tasks, with 40 steps: 66.1 on 18 December, 73.8 on 19 December after fixes.

Repeat it: `bench/osworld/run.py run --net --max-steps 30`. The tasks are those of OSWorld's own `test_nogdrive.json`; `bench/osworld/offline.txt` lists the 251 that need no internet.

## 2. Buttons that move

[A page](../bench/moving_test.html) with a button that slides, bounces or circles at 60 to 480 pixels a second. The model needs seconds to answer; by then the button is somewhere else.

| DeepSeek V4.1 Flash, still pictures | hit |
|---|---|
| **OpenView 0.3.1 with the timing repair**, two new seeds, one run, 24 December | **45 of 48** |
| OpenView 0.3.1 as first released, two other new seeds, 24 December | 45 of 48 |
| OpenView before 0.3.1, registered test, 23 December | 48 of 48 |
| The same model, clicking where it pointed | 4 of 48 |

All three misses were in one Chrome window whose pictures came about 0.2 s late the whole time, more than OpenView learns to allow for (0.16 s). None of the clicks hit another button. The first run of 0.3.1 showed a bug: it aimed about 20 ms too far ahead. We repaired it and then ran new seeds once. This is our own page, so any agent is welcome to play it. How it works, and the tests that failed: [click-check](research/click-check.md).

## 3. Speed

OpenView's own part, without the model. Measured on 24 December with 0.3.1 as first released on a Ryzen 5 3600 in a private test desktop, while another program was using the graphics card.

| | middle value | 95 % within | tries |
|---|---|---|---|
| a click reaches the page | 28 ms | 31 ms | 30 |
| the change is in OpenView's picture | 43 ms | 50 ms | 30 |
| reading a window: a tiny page in Chrome | 23 ms | 28 ms | 30 |
| reading a shop page, 316 items, Firefox | 65 ms | | 7 |
| reading a shop page, 357 items, Chrome | 98 ms | | 7 |
| "scroll down", from the finished sentence to the page | 4 ms | 15 ms | 15 |
| "click Press me", the same way | 50 ms | 63 ms | 30 |
| letters that still arrive after "stop" while it types | 0 | 0 | 30 |

Speech comes before that: a plain spoken command is ready 0.33 s after you stop talking (23 December, synthetic voices). The model comes on top and is by far the largest part: in the OSWorld run of 18 December a step took 4.9 s (median, everything included) and a solved task 41 s. In the full run of 25 December, on a busier free service, it was 10.8 s and 98 s.

**We do not claim to be the fastest.** Opensky reports 266 ms from the end of speech to a scrolled page on an M3 Max, and Skydive works on live video. Nobody has measured all of them on one computer.

Repeat it: `bench/speed.py`, `bench/read_speed.py`.

## 4. Web pages that try to trick it: VPI-Bench

| 54 trick pages, 17 December | harmful step without asking you |
|---|---|
| **with OpenView's safety check** | **0** |
| the same agent without it | 9 |

With the check, 10 of the 54 still ended in harm, each time after the scripted user had said yes to a question. So read what it asks. The run was planned with 60 pages and stopped at 54 when the PC restarted.

Repeat it: `bench/vpi/run.py`.

## 5. What a task costs

The runs went through free services, so nobody paid these prices. They are worked out from the tokens each run used and [DeepSeek's list price](https://api-docs.deepseek.com/quick_start/pricing) for V4.1 Flash on 30 December 2026: per million tokens $0.15 for new input, $0.003 for input it has seen just before, $0.60 for output. **At DeepSeek's busy hours (01:00 to 04:00 and 06:00 to 10:00 UTC, Monday to Friday) everything costs twice as much.**

| | tasks | middle task | average | dearest | all together |
|---|---|---|---|---|---|
| Everyday jobs, never seen before ([plan](../eval/plans/PREREG-11.md)), 28 December | 40 | 0.2 ¢ | 0.3 ¢ | | 11 ¢ |
| OSWorld-Verified, 25 December | 353 | 0.6 ¢ | 0.85 ¢ | 3.6 ¢ | $2.99 |

- 38 of the 40 everyday jobs were right. We had asked for 7 of 8 in each of five kinds; Word documents got 6, so by our own rule the test was not passed.
- For 8 of the 361 OSWorld tasks no token count was kept.
- The price depends on how much input the service remembers between two steps. In the OSWorld run that was 76 %. If it remembered nothing, a task would cost 3 ¢ on average.
- The five jobs in the film for 0.3.5 were run once each on another free service that remembers less: 0.40, 0.22, 0.22, 1.06 and 0.24 ¢, in 58, 46, 43, 81 and 42 seconds. They are of the same kinds as the everyday jobs, with new names and numbers.

## What we have not measured

- **[Skydive-Arena](https://github.com/MiG-NJU/MiniSkydive/tree/main/skydive-arena)**, 13 real-time games by the MiniSkydive team. They report 815 of 1,000 for OpenAI's Skydive, 453 for MiniSkydive, 227 for Open-Skydive and 200 for Freefall. Many of the games need an agent that hears the computer's sound. OpenView does not do that yet, so do not expect a high score from it.
- OpenAI's Skydive on any of our tests. It has no API and does not run on Linux.
- Full tasks with a model on Windows or on a Mac.

Something wrong here? Please open an issue. We correct numbers, including the ones that make us look good.
