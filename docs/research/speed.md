# Where the time went, and what was done about it

22 and 23 December 2026. One computer: Ryzen 5 3600, 16 GB of memory, RTX 3060, KDE Plasma 6.7 on Wayland. The model answers over the
network (deepseek-v4.1-flash). Other computers and services will give other numbers.

| What | Before | Now | How it was measured |
|---|---|---|---|
| finding out which files a task changed, 2,800 files | 30 s (median of 53 real runs, at most 44 s) | 0.04 s | session logs; then the same folders again |
| what the way to the model service and back costs, for every step | 1.0 s | 0.4 s | the line to the service stays open, the first part of the question goes ahead |
| one large question to two services that went on thinking in secret | 4.3 s | 1.6 s | the same question, both ways |
| reading a page with 400 elements | 278 ms | 67 ms | `bench/read_speed.py` |
| waiting after a click | 0.40 s | 0.16 s | session logs |
| waiting for a window to open | 0.90 s | 0.35 s | session logs |
| your words are ready after you stop speaking, plain command | 0.92 s | 0.33 s | `bench/voice_turns.py`, synthetic voices |
| one look at a window that lies behind another | not possible | 2 ms | `tests/later_live.py` |
| processor use of the island at rest | not measured | 0.0 % (0.2 to 0.3 % while a timer counts down) | processor time while nothing happens |

Six web pages are read in one step in 1.4 s, and a paper of 39 pages in 2 to 5 s.

## Whole tasks

Eight seen tasks were done twice with the same code. Once the model was asked while the screen was still settling after a step, once
only when it stood still. Both ways did all eight right. The mean was 13.8 s against 15.6 s, and asking early was faster in 5 of 8.
Eight tasks are too few to call that proven.

Most of what is left is the model itself: in those runs it took about ten of the fourteen seconds. OpenView cannot make a service
answer faster. It can ask less often, ask sooner and ask for less, and that is what the changes above do.

## What was tried and not kept

- **A comparison of every file at the end of a task**, "to be sure": it found nothing that sizes and times had not shown, and it was
  the 30 s in the first row.
- **A second look at the result for strong models.** After 50 of 53 right results it said "my own check does not agree".
