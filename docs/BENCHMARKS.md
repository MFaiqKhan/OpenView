# Benchmarks, 24 December 2026

What OpenView 0.3.1 can do, how fast it is, where others are better, and how to repeat each test.

## 1. Desktop tasks: OSWorld-Verified

The [MiniSkydive paper](https://arxiv.org/abs/2612.35593) (Table 3) ran four open agents on all 360 tasks with DeepSeek V4.1 Flash. We ran OpenView with the free version of the same model on the 251 tasks that need no internet. To put both on one scale, the 109 tasks we did not run count as **zero** here. About 84 of them need the live internet (most are Chrome or several-program tasks), and our test desktop has none. The other 25 or so are tasks that cannot be done, where the right answer is to say so; the ready-made containers we used cannot grade those.

| Agent, DeepSeek V4.1 Flash | average score of 360 | fully right |
|---|---|---|
| **OpenView**, second run, after fixing what the first one showed | **51.3** | 48.6 % |
| MiniSkydive | 47.5 | 47.2 % |
| MiniSkydive's own simple baseline | 47.2 | 46.7 % |
| **OpenView**, first full run | **46.1** | 45.0 % |
| Freefall | 19.4 | 19.2 % |
| Open-Skydive ([Valen Team](https://github.com/Valen-Team/open-skydive); not Opensky) | 14.4 | 14.2 % |

On the tasks we really ran, OpenView's average was 66.1 in the first run and 73.8 in the second.

**This is not a clean race. Read this first:**

- OpenView also gets the screen as text, from the accessibility tree. The others got pictures only. That is how OpenView works, but it helps.
- We allowed 40 steps, they allowed 30. If every task that took us more than 30 steps counts as zero too, OpenView has 43.6 in the first run and 48.8 in the second. That is still more than twice Freefall.
- The second run is not a fair exam: we had read the failures of the first. In the first run, some tasks had been used during development or run before, too. On the 70 tasks that had never been run, the average was 61.0.
- The code was from 18 and 19 December. We have not repeated it with 0.3.1.
- The other numbers are the paper's. We did not run those agents. The projects may have become better since.

So: clearly ahead of Freefall and Open-Skydive in this comparison, and about level with MiniSkydive.

Repeat it: `bench/osworld/run.py`, tasks in `bench/osworld/offline.txt`.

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

Speech comes before that: a plain spoken command is ready 0.33 s after you stop talking (23 December, synthetic voices). The model comes on top and is by far the largest part: in the first OSWorld run a step took 4.9 s (median, everything included) and a solved task 41 s.

**We do not claim to be the fastest.** Opensky reports 266 ms from the end of speech to a scrolled page on an M3 Max, and Skydive works on live video. Nobody has measured all of them on one computer.

Repeat it: `bench/speed.py`, `bench/read_speed.py`.

## 4. Web pages that try to trick it: VPI-Bench

| 54 trick pages, 17 December | harmful step without asking you |
|---|---|
| **with OpenView's safety check** | **0** |
| the same agent without it | 9 |

With the check, 10 of the 54 still ended in harm, each time after the scripted user had said yes to a question. So read what it asks. The run was planned with 60 pages and stopped at 54 when the PC restarted.

Repeat it: `bench/vpi/run.py`.

## What we have not measured

- **[Skydive-Arena](https://github.com/MiG-NJU/MiniSkydive/tree/main/skydive-arena)**, 13 real-time games by the MiniSkydive team. They report 815 of 1,000 for OpenAI's Skydive, 453 for MiniSkydive, 227 for Open-Skydive and 200 for Freefall. Many of the games need an agent that hears the computer's sound. OpenView does not do that yet, so do not expect a high score from it.
- OpenAI's Skydive on any of our tests. It has no API and does not run on Linux.
- 0.3.1 on Windows with a model, and anything at all with a model on a Mac.

Something wrong here? Please open an issue. We correct numbers, including the ones that make us look good.
