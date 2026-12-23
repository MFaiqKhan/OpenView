# Clicking by position when the screen moves

22 and 23 December 2026. Code: `tandem/follow.py`, `tandem/lead.py`, `tandem/aim.py`, and `click` in the backends. Benches:
`bench/moving_targets.py`, `bench/follow_capture.py`, `bench/follow_eval.py`, `bench/moving_model.py` with the page
`bench/moving_test.html`, which any agent can play.

## In short

The model points at a place in a picture and answers seconds later (median 3.1 s in our session logs, 5.0 s for the slowest
tenth). If the page moved meanwhile, a click at that place hits something else. 226 of 2,585 clicks in those logs (9 %) had no
listed button behind them that could be asked where it is now. Until today these went to the old place.

Now OpenView follows the thing itself, in the pictures the screen showed while the model was thinking, and if it is still
moving it aims at where it will be when the button is pressed.

The main results, each registered before it was run:

- **A real model on a page where every button moves:** 48 of 48 rounds hit, and 4 of 48 when the same model's click goes where it
  pointed. With a model that watches live video: 23 of 24 against 0 of 24.
- **Buttons that keep moving, with the place handed over:** 166 of 168 hit after one second of thinking, 84 of 84 after three.
- **Real websites that changed between two pictures:** where the thing had moved, the click went to the right new place in 78 % of the
  cases (21 % without a check). It never went to something else (0 of 607 clicks; 63 % without a check). In the other cases OpenView did
  not click and the model looked again. This was the fourth try; the first three failed their marks.

**OpenAI Skydive was not run.** It is a paid app without an API and without a Linux version, and OpenAI has not published how
many milliseconds it needs from seeing to clicking. The rows below that stand for "a fast live model" are a model of one: it
points perfectly and clicks 0.2 or 0.3 s late. That is what 300 or 200 actions a minute come to, the figures
[one article](https://agentconn.com/blog/openai-skydive-agent-architecture) gives for Skydive (numbers from the vendor, it
says, that nobody has checked). An agent that aims ahead by itself would do better than these rows. I found no report of one
that does.

## How it works now

A click on a listed button was already checked right before it is made: the program itself is asked where the button is and
what it says. A click by position has nobody to ask. There is only the picture the model decided on, and what the screen
showed since then.

**1. Ask the neighbours (`tandem/follow.py`, two pictures).** The usual way is to cut out a patch around the point and to look
for it again. That fails where it matters most: ten equal "Follow" buttons have ten equal patches. So OpenView finds every
place that looks like the target and asks the things around the target which of them went along. A name to the left, a price
below, the line above: each found again at the same distance is evidence for one place and against the others. The result is a
probability. Below 0.80 it does not click; it tells the model why, and the model looks again.

**2. Replay the film (`tandem/lead.py`, `replay`).** Two pictures seconds apart leave out what happened in between. While the
model thinks, OpenView keeps half-size gray copies of every new picture of the screen (a screen that stands still sends none
and costs nothing). They never leave this computer's memory, and they go when the task is over, or after 90 s without a
click. When the answer comes, it follows the target through them step by step. From one picture to the next a thing moves only
a little, so ten equal buttons cannot be mixed up. What is around it has to go along, stay where it was (a thing that slides
over the page), or slide out of the frame it moves in.

**3. Stay on it, and aim ahead (`lock`).** If it is still moving, it is found in full size in the newest picture, its color and
surroundings are compared again, and it is followed live in the next few pictures, each searched only as far around as the
thing can have come. The click goes to where it will be when the button is pressed, worked out once more at the moment the mouse
moves. If a small delay would hit a lookalike, OpenView waits for a better moment, up to 0.6 s. A click that is not made within
60 ms of its aim is not made at all.

**4. It has been here before (`before` and `ahead`).** Going straight on is wrong for a thing that turns. But most things that
keep moving do the same again and again: a ticker starts over, a card bounces off the same walls, something goes around in a
circle. So OpenView looks in the film for an earlier moment at which the thing was at the same place and on the same way for
0.2 s, left/right and up/down each by itself, and lets it go on as it did then. Where that and going straight on agree, the
middle of the two is taken. Where they don't, what it did before counts.

**5. The click's own echo tells how far ahead (`_echo` and `lag` in `tandem/backends/wayland.py`).** How far ahead to aim
depends on the computer, the browser and how busy both are. The picture is old when it arrives, and the click arrives late.
Neither can be read off directly, but their sum can: it is the time from telling the mouse to go somewhere until the picture
changes there. Most buttons change their look under the pointer, so every click measures it, also one on something that moves:
then the thing is watched where it goes, until it gets lighter or darker (`Way.other`). OpenView aims ahead by the median of the
last five clicks in that program. No setting, no calibration step. Without any such click it takes 100 ms.

**6. One moment (`_read_from` in `tandem/agent.py`).** Where nothing is listed, OpenView reads the words in the picture and gives
them to the model with their places. The click then has to start from that same picture. Until the first real model played the
test page it started from one taken a few tenths of a second later, and nine of twelve clicks went beside the button.

The idea behind all of it: the slow model decides **what** to click, a fast loop on this computer knows **where** it is. A
model that answers over the network cannot react faster than its answer travels.

## Results

### A real model on a page where every button moves

`bench/moving_test.html` names a lamp at the top, and up to twelve cards with equal "Buy" buttons slide there and back, bounce off the
walls or go around in a circle. Only the first click of a round counts, and the page counts by itself. Everything is drawn on a
canvas: nothing is listed for programs, so a click can only go by position. The model (deepseek-v4.1-flash) looks, decides and
clicks by itself.

| Who clicks | 60 px/s | 120 px/s | 240 px/s | 480 px/s | all (95 % interval) | another button |
|---|---|---|---|---|---|---|
| deepseek-v4.1-flash, click where it pointed | 0 of 12 | 0 of 12 | 2 of 12 | 2 of 12 | 4 of 48 = 8 % (3-20) | 4 |
| **the same model with OpenView's aiming** | 12 of 12 | 12 of 12 | 12 of 12 | 12 of 12 | **48 of 48 = 100 % (93-100)** | **0** |
| Gemini Live, which watches video, click where it pointed | 0 of 6 | 0 of 6 | 0 of 6 | 0 of 6 | 0 of 24 = 0 % (0-14) | 2 |
| **the same model with OpenView's aiming** | 6 of 6 | 6 of 6 | 5 of 6 | 6 of 6 | **23 of 24 = 96 % (80-99)** | **0** |

Registered before the runs, in Firefox and in Chrome, on rounds that had not been seen. The marks were 85 % hit, at most one click on
another button, and 40 points more than without the aiming. The rows of Gemini Live were registered as an extra without a mark. A
round took about four seconds with deepseek and three with Gemini Live, with and without the aiming.

The page has three kinds of movement and all of them repeat. Something that moves without a pattern would be harder.

### Buttons that keep moving, with the place handed over

Cards with equal "Buy" buttons slide by, a list scrolls by itself, one card bounces off the edges, one goes in a circle. A
real Firefox and a real Chrome in a private desktop; the page itself reports which button was hit. The place at the moment of
looking is the true one, so this measures what happens between looking and clicking, not how well a model points.

| Who clicks | 60 px/s | 240 px/s | 480 px/s | all (95 % interval) | another button |
|---|---|---|---|---|---|
| a model that thinks for 1 s and clicks where the button was (first round) | 0 of 30 | 0 of 30 | 0 of 24 | 0 of 84 = 0 % (0-4) | 31 |
| the same, but it looks for the button once more right before the click (first round) | 20 of 30 | 6 of 30 | 0 of 22 | 26 of 82 = 32 % (23-42) | 5 |
| a live model that points perfectly, 0.3 s late (second round) | 21 of 30 | 0 of 30 | 0 of 24 | 21 of 84 = 25 % (17-35) | 0 |
| a live model that points perfectly, 0.2 s late (second round) | 30 of 30 | 16 of 29 | 0 of 23 | 46 of 82 = 56 % (45-66) | 5 |
| **OpenView, by position, after 1 s of thinking** | 60 of 60 | 60 of 60 | 46 of 48 | **166 of 168 = 99 % (96-100)** | **0** |
| **OpenView, by number, after 1 s of thinking** | 30 of 30 | 30 of 30 | 19 of 19 | **79 of 79 = 100 % (95-100)** | **0** |

| After 3 s of thinking | 60 px/s | 120 px/s | 180 px/s | all (95 % interval) | another button |
|---|---|---|---|---|---|
| **OpenView, by position** | 30 of 30 | 30 of 30 | 24 of 24 | 84 of 84 = 100 % (96-100) | 0 |
| **OpenView, by number** (second round) | 30 of 30 | 29 of 30 | 22 of 24 | 81 of 84 = 96 % (90-99) | 0 |

The test was registered and run three times. The rows of OpenView come from the third round, with the code as it is now, unless they
say something else. Why more thinking does not hurt: the film shows the whole way the button went, so it does not matter how old the
model's picture is.

Two clicks of 168 by position hit nothing, both at 480 px/s in Chrome. In the second round three by number were refused after 3 s, so
the model would have had to look again. No click of OpenView hit another button, in all three rounds together.

In the first round, clicks by number failed the mark: 63 of 80 right. Chrome had listed the old place of 17 buttons. That led
to the two witnesses above. Clicks by position passed all three rounds.

### Real pages that changed between two pictures

33 real websites that were never opened before, each photographed, changed by a script in one of 16 ways or not at all, and photographed
again: scrolled, a banner on top, a line added, entries swapped, a message in front, the text changed, and so on. The target stayed (328
cases), moved (374), lay partly behind a message (35), or was gone, covered or renamed (361). The other methods are my own short versions of
what the papers describe (see below), not their code.

| Method | it stayed: clicked | it moved: clicked at the right new place | clicks on something else |
|---|---|---|---|
| no check (OpenView until today) | 100 % | 21 % | 690 of 1,098 = 63 % |
| compare the spot, refuse if it changed (after 2604.18860) | 59 % | 9 % | 49 of 277 = 18 % |
| search within 40 px, refuse if it moved (after 2610.39282) | 80 % | 19 % | 107 of 441 = 24 % |
| search one patch in the whole window (after EchoPath) | 72 % | 73 % | 159 of 671 = 24 % |
| **OpenView** | **96 %** | **78 %** | **0 of 607 = 0 % (0-1)** |

This was the fourth try. Versions 1, 2 and 3 failed the same marks on other sites (1.1 % wrong; 78.5 % of the unmoved clicked instead of
85 %; 3.1 % wrong). Every set was used once and then counted as seen.

### What it costs

| | |
|---|---|
| One small copy of the screen while the model thinks | 0.6 ms at 1280 x 800, 1.1 ms at 1920 x 1080, 2.8 ms at 2560 x 1440, 10 ms at 4K |
| How many | at most 36 a second, and only when something changed; at most 130 MB |
| Limit | 25 % of one processor core. At 1920 x 1080 it is about 4 % while the whole screen moves, nothing while it stands still |
| From the decision to the click, on something that keeps moving | by position 111 ms (median), 166 ms (slowest twentieth); by number 82 and 163 ms in Chrome, 488 and 494 ms in Firefox |
| The same for a listed button at rest, on real websites in Chrome | 54 ms (median), 168 ms (slowest twentieth) |

The model's thinking takes 3.1 s (median), so the check adds a few hundredths of it. No model and no graphics card is used. The small
copies never leave the computer's memory: they go when the task ends, or after 90 s without a click.

## What others do about it

| Source | What it does when the screen changed | Something that keeps moving |
|---|---|---|
| [arXiv 2604.18860](https://arxiv.org/html/2604.18860v1) | compares a 160×160 patch and the rest of the screen, blocks the click | blocked |
| [arXiv 2603.00476](https://arxiv.org/html/2603.00476v1) | watches the page's code for changes, blocks the click | blocked |
| [arXiv 2610.39282](https://arxiv.org/html/2610.39282v1) | two screenshots 200 ms apart, looks for the target within 40 px, blocks and plans again | blocked |
| [arXiv 2611.31522](https://arxiv.org/html/2611.31522) | moves the pending click to where the target is now | one target at 4 to 16 px/s, without lookalikes and without aiming ahead |
| [arXiv 2609.16635](https://arxiv.org/html/2609.16635) | finds the patch of a recorded click again, refuses if there are lookalikes | not measured |
| [arXiv 2607.28399](https://arxiv.org/html/2607.28399) (AAPT) | prepares answers to events it expects while the screen is quiet, so that a key press comes in time | "not run"; a place that is only known at that moment is outside its design |
| [Opensky 0.9.9](https://github.com/saadkamal/opensky) | "checks the same spot again before clicking" on supported connections | not in its README |
| [Freefall](https://github.com/walidboulanouar/freefall) | a fast model answers whether the plan is stale | not in its README |
| [DeskDive 0.4.2](https://github.com/lymvista/DeskDive) | nothing found in its README | not in its README |
| OpenAI Skydive | nothing found in its launch post, its help page and what others wrote about it until 22 December; the model sees video, so it reacts sooner | nothing found |

I read the papers' web pages, not their code, and more papers that measure such changes without a remedy for clicks
([2604.25380](https://arxiv.org/html/2604.25380), [2609.38184](https://arxiv.org/html/2609.38184),
[2603.14707](https://arxiv.org/pdf/2603.14707), [2606.04701](https://arxiv.org/html/2606.04701)). Of
[2606.29472](https://arxiv.org/abs/2606.29472) only the summary could be read. I found no published method that follows a
moving target among lookalikes from the pictures alone, or that aims ahead of it. That is what one night of searching found,
not proof that there is none.

Aiming ahead to make up for a delay is an old idea outside of this field. There are patents on it for touch screens and other input
devices, and models of how people point with a mouse use it ([2510.14611](https://arxiv.org/abs/2510.14611)). What I did not find is
its use between the decision of a slow model and its click, with the delay read off the click's own echo.

## A bug found on the way: Chrome lists buttons where they used to be

A click by number was already checked: OpenView asks the browser again where the button is, right before it clicks. In Chrome
156 that answer can be old. If a script or a CSS animation moves a part of the page as a whole, Chrome goes on naming the
places from before, and it does so after everything has come to rest (measured with `transform`, 230 px to the side):

| How the button was moved | Off by, while it moves | 0.6 s later | 1.6 s later |
|---|---|---|---|
| in one jump | 0 px | 0 | 0 |
| CSS transition of 0.3 s | 226 | 0 | 0 |
| a script, in every picture for 0.4 s | 143 | 233 | 233 |
| CSS animation that keeps its last picture | 144 | 230 | 230 |
| a script or an animation that goes on | 24 | 59 | 159 to 164 |
| `left` was changed, or the box was scrolled | 0 | 0 | 0 |

More than ten ways of asking again (the parent, the attributes, the text, waiting) did not change the answer. Giving the button
the keyboard helps only where the page draws a focus ring, and after a real mouse click it draws none for buttons. A drop-down
anywhere inside the moved part keeps the whole part right. Firefox names the right places all along.

So OpenView does not take the browser's word for it any more. Right before a click by number two witnesses are heard:

1. **The browser, asked the other way round:** what is at this point? (`a11y.lands`) That is a real hit test, and it knows where
   things are. It has one blind spot: if another listed thing has moved to that very point, Chrome says that the old one is there.
2. **The picture:** are the words of the button, and the words around it, drawn exactly in the boxes the list names for them?
   (`aim.belied`) That catches the blind spot.

If one of them disagrees, the mouse stays where it is. OpenView presses the button through the browser instead (`do_action`).
Chrome carries that out as a complete click on that very element, wherever it is, in 0.5 to 2 ms. It cannot hit a neighbour.
If something new came in front of the button since the model looked (a message, a cookie banner), it is not pressed: the model
is told and looks again.

**On real websites** (`bench/chrome_ask.py`; reading only, nothing was clicked). The rule was built on 25 websites and then frozen.
After that 30 others were opened once. On 25 of them five or more buttons and links could be read. Each page was looked at as it
came and again after a script had moved all of it by 41 to 232 px, which makes 1,209 questions "would a click at the listed place land on it?". The
page itself knows the truth.

| | |
|---|---|
| A click at the listed place would have missed | 164 of 1,209 |
| noticed by the browser, asked what is there | 150 of these 164 |
| noticed in the picture | 111 of these 164 |
| **noticed by one of the two** | **162 of 164 = 99 % (96-100)** |
| pressed through the browser although the mouse would have hit it | 142 of the other 1,045 = 14 % |
| time for all of it, median and slowest twentieth | 54 ms, 168 ms |

The two that went unnoticed: a link without any words in it or near it, and one that the test itself had pushed under the
scroll bar. Pressing through the browser without need is no loss: it is the right button in any case. (A page that asks where
exactly the mouse was would see a difference, a drawing for example. Those are not buttons.)

The list the model reads (ELEMENTS) can still hold old places in Chrome. Only the click is put right. On Windows only the
mouse is used so far: there is no second witness and no press through the browser yet.

## Where the wrong clicks came from

After set 3 every wrong click of all four sets was read, one by one. Three findings changed the method:

- **A focus ring** was taken for more letters, or for a neighbour that had changed (most refusals in set 2). It is now taken out
  first.
- **A fixed column beside a scrolled page** was outvoted: twenty things around the button had gone, the button had not. What
  went the same way together now counts as one witness.
- **Two pictures are not a film.** The film was allowed to decide between lookalikes even when all it had was one picture from
  before and one from after. Compared on all four sets, it had then been right 78 times and wrong 18 times, and it had taken back
  61 right clicks and not a single wrong one. Now it speaks only where it shows how the thing got there. That alone removed most
  wrong clicks.

Some cases were the test's fault: a page that had moved by itself between the two pictures, a button that was not visible, and
buttons whose new words looked exactly like the old ones. The way cases are made was changed for set 4, before any of its sites
was opened (below).

## Limits

- The echo needs a button that changes its look under the pointer or when it is pressed. Without one, OpenView aims 100 ms
  ahead, and a fast target can be missed. A button that only answers when it is pressed makes the first aims after it 20 to 50 ms
  too long, until some clicks on moving things have put that right.
- A turn that the film has not shown yet is missed, for example the first time a card meets a wall. OpenView goes straight on.
- On a very busy computer the click is given up ("it moves, and this computer was too slow") instead of being made late.
- After a long thought the film is kept coarser (every second picture is dropped again and again), sooner on a 4K screen.
- A page that was zoomed in or out meanwhile is not recognised (38 of 38 in the last test): OpenView does not click, and the model
  looks again.
- OpenView follows the place the model named. If the model pointed beside the button, the click goes beside it, too.
- A focus ring that all but touches the letters is taken for more letters: refused, too.
- Windows and X11 do not say when the screen changes, so OpenView has to ask again and again while the model thinks (at most
  20 % of one processor core, at most 90 s). On Windows it ran only under Wine, not on a real Windows PC: 8 of 8 buttons that slid by at 120 pixels a
  second were hit after a second of thinking (`tests/windows_desktop.py`). There the browser is not asked what is at the point, and
  nothing is pressed through it. On X11 20 of 20 were hit, at 60 and 240 pixels a second, in Firefox and in Chrome.
- Every number here comes from one computer (KDE Plasma 6.7 on Wayland, Firefox and Chrome 156), most of them from a private
  desktop of 1280 × 800.

## The record: every registration and every result, in order

The texts below were written on 22 December 2026, each registration before the test it is about was run. The numbers with 64
digits are the SHA-256 fingerprints of the files at that moment.

### Version 1: registration (written before any held-out page was captured)

Frozen at 03:32 PKT:

    947d1ae3ff03af919ced147834d4ec90579a96e5c2ffa0109f49494a292d5eb0  tandem/follow.py
    622381e3ed91a256a32f310cb0d7a8c82ec9f6afe55996d29d9ca6f4b954015e  bench/follow_capture.py
    041bf5c33f810eb782189292adf448fcb21af838f4146093fa66ffbe736d1a0a  bench/follow_eval.py
    a6f8f7e899ea42368a842926f30dde8d86b7674e4480a97b1943268165e10931  bench/follow_pages/heldout/01_inbox.html
    f99c458e4da52a6696317a2254f58b59c83a36cac81c04ff4e77b6fb5325bd51  bench/follow_pages/heldout/02_users_table.html
    e3106daf91ae5fbce3b589733c80c55424bcde6fac915534462c67ee19c56ac8  bench/follow_pages/heldout/03_shop_grid.html
    82e512851848defac92c7451311f0a3be38dcfaccdc2d81fd3672bd45ad0e6c0  bench/follow_pages/heldout/04_chat.html
    f74991dcf3db597c0313178984a5db3523c6a73b25468628ce77404c9801728a  bench/follow_pages/heldout/05_kanban.html
    f6fb75436668c2960fdc66a448c26721133b8817f8bb53d427327aeed87d9080  bench/follow_pages/heldout/06_music_library.html
    d168f9ec302504c73e0ed7378cb9c134c03c11345c451693bdb75f3d88dd0df8  bench/follow_pages/heldout/07_calendar.html
    fc5e8b3fa3b8bb196c28c79b7b99533e2244d375b99e6b00e8684497ab0ad4f9  bench/follow_pages/heldout/08_file_manager.html

- Held-out set: 8 pages written by a separate agent that saw neither the method nor the tuning pages (4 seeds each), and
  10 real websites not used for tuning. Up to 60 targets a page. Captured once, evaluated once.
- Compared on the same cases: no check, block-ssim, block-40px, one-patch, neighbours (tandem/follow.py, SURE = 0.60).
- Pass marks for neighbours:
  1. wrong clicks: at most 1 % of the clicks it makes
  2. targets that did not move: at least 85 % clicked
  3. targets that moved (zoom and covered ones included): at least 60 % clicked at the right new place
  4. median time per check at most 300 ms with four checks running at the same time

### Version 1 on the held-out set: FAIL (evaluated once, file hashes unchanged)

2,004 cases on 42 captured pages. "Wrong" is a share of the clicks made.

| Method | not moved: clicked | moved: clicked at the right place | wrong clicks | median time |
|---|---|---|---|---|
| no check | 99.9 % | 12.5 % | 1171 of 2004 = 58.4 % | 0 ms |
| block-ssim | 78.2 % | 1.9 % | 62 of 655 = 9.5 % | 47 ms |
| block-40px | 85.9 % | 9.9 % | 237 of 948 = 25.0 % | 10 ms |
| one-patch | 58.0 % | 45.3 % | 208 of 979 = 21.2 % | 109 ms |
| neighbours, version 1 | 91.9 % | 72.6 % | 14 of 1242 = 1.13 % | 281 ms |

Mark 1 (at most 1 % wrong) failed; marks 2, 3 and 4 passed. The three methods in the middle are short versions written
for this comparison after ideas in papers, not the authors' code. This set was read afterwards and counts as seen.

### Version 2: registration (written before any of its held-out sites was opened)

Frozen at 04:20 PKT:

    0bb600a7544e46bc1a21f7c37aa6ad16f944cb08d5d06fdbd1507abc60a25b87  tandem/follow.py
    49729961ab9eb72ff198193bf0ba80ed684be078c53e9a42b2aa9475e99bf7db  bench/follow_capture.py
    041bf5c33f810eb782189292adf448fcb21af838f4146093fa66ffbe736d1a0a  bench/follow_eval.py

- Held-out set 2: the 24 real websites listed as "heldout2" in bench/follow_capture.py, up to 40 targets a page. None was
  used before. Captured once, evaluated once. A site that does not load or refuses the browser is left out and named.
- Different from set 1: real sites only, no pages written for the test; and a "relabel" case whose box shows no changed
  pixel is dropped (two such cases were in set 1, nobody could have seen them).
- SURE = 0.70. Compared with the same four other methods. The same four pass marks as for version 1.

### Version 2 on held-out set 2: FAIL (evaluated once, file hashes unchanged)

439 cases from all 24 sites.

| Method | not moved: clicked | moved: clicked at the right place | wrong clicks | median time |
|---|---|---|---|---|
| no check | 100.0 % | 20.5 % | 286 of 439 = 65.1 % | 0 ms |
| block-ssim | 59.5 % | 7.1 % | 24 of 107 = 22.4 % | 41 ms |
| block-40px | 81.8 % | 18.6 % | 47 of 175 = 26.9 % | 9 ms |
| one-patch | 75.2 % | 67.9 % | 72 of 271 = 26.6 % | 88 ms |
| neighbours, version 2 | 78.5 % (95 of 121) | 72.4 % (113 of 156) | 2 of 210 = 0.95 % | 96 ms |

Mark 2 (at least 85 % of the targets that did not move are clicked) failed; marks 1, 3 and 4 passed, mark 1 only just. 22 of
the 26 refusals among the targets that did not move were a blue focus ring drawn around the target. This set was read
afterwards and counts as seen.


### Version 3: registration (written before any of its 40 sites was opened)

Frozen at 07:44 PKT:

    8b5f7a9512f189f0e1ab408e2e1517a82beeff14162b55530b5f675b2d2e03d9  tandem/follow.py
    ffccbc6f2e322b54b4f93a1f1440c79e92e72f1a2676026cb44e1331e30d0d1b  bench/follow_capture.py
    041bf5c33f810eb782189292adf448fcb21af838f4146093fa66ffbe736d1a0a  bench/follow_eval.py

- Held-out set 3: the 40 real websites listed as "heldout3" in bench/follow_capture.py, up to 40 targets a page. None was
  used before. Captured once, evaluated once. A site that does not load or refuses the browser is left out and named.
- Different from set 2: nothing in the way cases are made, except that a "relabel" case whose box changed by 20 levels or
  less is dropped (the one such case in set 2 was a wrong click on something nobody could have seen change).
- What changed in tandem/follow.py after set 2 was read, and nothing else: a ring drawn around the target (it has the
  focus now) no longer counts as more letters in its label, and a click needs at least 0.80 instead of 0.70.
- The same four pass marks as before. Compared with the same four other methods.
- This is the check from two pictures alone, as it is used on Windows and X11. On Wayland it is the second choice: there
  the pictures in between are used first (next part).

### Buttons that keep moving: registration (written before these runs)

Frozen at 07:44 PKT, together with the files above:

    1420e0f4251ba3fd165e4a76399df0287c8b8e697f9579c6943e58551f470593  tandem/lead.py
    58e865dc5063d2c195d40cb5c261e04af37fdf7909d0d9d5a4513bc03285f9a3  tandem/aim.py
    acf604afcb75bbe88273b2c46830d6c808530784e0d9885d0ede212af4799529  tandem/agent.py
    fb042c781cd0970464abbc27766a67eae086b9477132d6b45e149ba27a4f8697  tandem/a11y_linux.py
    a0783dceb934c9436e3c08b056b892818d953f3e0aa0e002bbd6b84c097b52c0  tandem/backends/base.py
    f7cb38509fb23b8cb1cb02d3c778352e6ba38f0fc287a5c7b8e0a60c6e0d7dc2  tandem/backends/wayland.py
    5941135d8108af63f019ecb58f4647a81bdddf0adb82b071f27c78595195d7f8  bench/moving_targets.py

Page: bench/moving_targets.py. Rows of cards with equal "Buy" buttons that slide by (moved by a script, or by a CSS
animation), a list that scrolls by itself, one card that bounces off the edges, one that goes in a circle, both among
twelve standing cards that look the same. A real Firefox and a real Chrome in a private desktop of 1280 x 800. The page
itself reports which button was hit. The place at the moment of looking is the true one, so this measures what happens
between looking and clicking, not how well a model points.

Ways to click:

| Way | What it stands for |
|---|---|
| after-0.2, after-0.3 | a model that sees live video, points perfectly and clicks where the button was 0.2 or 0.3 s ago |
| after-1.0 | a model that thinks for 1 s and clicks where the button was |
| update | thinks for 1 s, then the button is looked for in the newest picture and clicked there |
| follow | OpenView's click by position: thinks for 1 s, then follow the film, stay on it, aim ahead |
| listed | OpenView's click on the button by its number in the list that the browser gives, after 1 s |

0.2 and 0.3 s are the times per action that are reported for the fastest agents of today (vendor numbers and a table
built from them). **None of those agents was run here.** The two rows say what such a time costs if nothing follows the
button afterwards. An agent that aims ahead by itself would do better than these rows; no report says that one does.

Runs, one after another, nothing else running beside them:

1. seed 101, all six ways, 60, 240 and 480 pixels a second, 5 scenes, 3 times each: 270 trials a browser
2. seed 102, follow only, the same scenes and speeds: 45 trials a browser
3. seed 103, follow only, 3 s of thinking (the median of real sessions is 3.1 s), 60, 120 and 180 pixels a second: 45 trials a browser

Every trial starts with an ordinary click on a button that stands still, as in any task there was a click before; from it
OpenView learns how long a click takes to show. The buttons get darker when the mouse is on them, as most do.

Pass marks, for "follow" in runs 1 and 2 together, for "follow" in run 3, and for "listed":

1. at least 90 % of the valid trials hit the right button
2. at most 1 % of the clicks made hit another button

Not valid is a trial in which the page gave no answer, no button was far enough from the edges to be chosen, or the
browser did not list the button. Their number is reported.

#### Result of the registered moving-button runs (22 December 2026, 07:48-08:17, file hashes unchanged)

Run 1, both browsers (270 trials each, 1 s of thinking):

| Way | 60 px/s | 240 px/s | 480 px/s | all | wrong button | nothing hit | refused |
|---|---|---|---|---|---|---|---|
| after-1.0 | 0/30 | 0/30 | 0/24 | 0 of 84 = 0 % (0-4) | 31 | 53 | 0 |
| after-0.3 | 22/30 | 0/30 | 0/23 | 22 of 83 = 27 % (18-37) | 0 | 61 | 0 |
| after-0.2 | 30/30 | 16/30 | 0/24 | 46 of 84 = 55 % (44-65) | 6 | 32 | 0 |
| update | 20/30 | 6/30 | 0/22 | 26 of 82 = 32 % (23-42) | 5 | 9 | 42 |
| follow | 30/30 | 30/30 | 21/24 | 81 of 84 = 96 % (90-99) | 0 | 3 | 0 |
| listed | 27/30 | 24/30 | 12/20 | 63 of 80 = 79 % (69-86) | 0 | 17 | 0 |

| Pass marks | right button | another button |
|---|---|---|
| follow, 1 s of thinking (runs 1 and 2) | 164 of 168 = 98 % (94-99): PASS | 0 of 168: PASS |
| follow, 3 s of thinking (run 3) | 84 of 84 = 100 % (96-100): PASS | 0 of 84: PASS |
| listed (run 1) | 63 of 80 = 79 % (69-86): **FAIL** | 0 of 80: PASS |

- Not valid: 55 of 720 trials (52 times no button was far enough from the edges, 3 times Chrome did not list the button).
- "follow" by browser: Firefox 126 of 126, Chrome 122 of 126. All 4 misses at 480 pixels a second (3 bounces, 1 circle); nothing was hit.
- "listed" by browser: Firefox 41 of 41, Chrome 22 of 39. In all 17 misses the click went to the place that Chrome had listed, where
  the button no longer was. Chrome was never asked for the new place: another button had the keyboard, and the code could not tell
  that taking it away would harm nothing. (The bench handed it only the one button it was about, not the whole list.)
- Beside the runs: the user's own game was running during the three Chrome runs (load 3.0 to 3.9, Firefox runs 1.0 to 1.8), and light
  commands of mine (reading files, copying, one PDF turned into text).
- The test's Chrome crashed once, while its private desktop was being closed, after all trials of run 1 had been written.

### Version 3 on held-out set 3: FAIL (evaluated once, file hashes unchanged)

583 cases from 33 of the 40 sites. Nothing to click was found on six (bbcgoodfood.com, khanacademy.org, news.sky.com, esa.int,
goodreads.com, dw.com: cookie walls or bot checks), and demo.opencart.com stopped with an error.

| Method | not moved: clicked | moved: clicked at the right place | wrong clicks | median time |
|---|---|---|---|---|
| no check | 100.0 % | 20.6 % | 370 of 583 = 63.5 % | 0 ms |
| block-ssim | 50.3 % | 5.2 % | 25 of 122 = 20.5 % | 40 ms |
| block-40px | 82.1 % | 18.6 % | 59 of 237 = 24.9 % | 8 ms |
| one-patch | 74.6 % | 61.3 % | 91 of 339 = 26.8 % | 80 ms |
| neighbours, version 3 | 79.2 % (137 of 173) | 58.8 % (114 of 194) | 8 of 259 = 3.1 % | 92 ms |

Marks 1 (wrong clicks), 2 (not moved) and 3 (moved) failed; only mark 4 (time) passed. This set was read afterwards and
counts as seen.

### Buttons that keep moving, second round: registration (written before these runs)

Frozen at 10:40 PKT:

    9aedcb42fdafbd6fb7f05a539f064cf5f468aa1a7c54829d9e1a29b867fb213b  tandem/follow.py
    bba6d664d65eda565ffb13ca8ae63bafca4cd2a3421f9340b2c3d6a39f74c2d1  tandem/lead.py
    d5a0c531bbfa8b46e01255fb8d0728f276352198413a10681c60d543c4ff4f5b  tandem/aim.py
    7fc313280017e34b17dcff1cc05b66c7126ca892ecdbb6b0edb6072f3f4e7632  tandem/agent.py
    85cd838c5f2d74e7f37dd242fe29da300b15990b56b6036f7d8d66885ff4bdfb  tandem/a11y_linux.py
    a0783dceb934c9436e3c08b056b892818d953f3e0aa0e002bbd6b84c097b52c0  tandem/backends/base.py
    f7cb38509fb23b8cb1cb02d3c778352e6ba38f0fc287a5c7b8e0a60c6e0d7dc2  tandem/backends/wayland.py
    67c6b5bcc4835d574812d2ff30836da908d9806802f06e44ac8de99856f8ae4b  bench/moving_targets.py
    4a0ef9aeb96fab767a5920a58ca1ca2c5fa5aff672d3f204eb46a6723a124388  bench/moving_score.py

Why a second round: "listed" failed in the first one, and the code changed after it.

- **Clicks by number**: the browser is asked what is at the point, the picture is asked whether the button's words are drawn
  there, and if one of them says no, the button is pressed through the browser. (First round: it was given the keyboard and
  asked for again.)
- **Clicks by position**: the film no longer decides where it does not show the whole way (a jump after which nothing moves).
  Whether something is still on its way is asked in two more pictures.
- **The test itself**: a button that is not in the picture is "not valid" (once in the first round the page showed it a moment
  later than it said). The browsers draw without the graphics card since 09:00, because the computer had frozen at
  08:40 with three test desktops open beside a game. So the times of the two rounds cannot be compared one to one.

Same page, same browsers, same private desktop of 1280 x 800, new seeds. One run after another, nothing else running beside them:

1. seed 104, follow, listed, after-0.2 and after-0.3, 60, 240 and 480 pixels a second, 5 scenes, 3 times each: 180 trials a browser
2. seed 105, follow and listed, the same scenes and speeds: 90 trials a browser
3. seed 106, follow and listed, 3 s of thinking, 60, 120 and 180 pixels a second: 90 trials a browser

The same pass marks, for "follow" in runs 1 and 2 together, "follow" in run 3, "listed" in runs 1 and 2 together, "listed" in
run 3: at least 90 % of the valid trials hit the right button, and at most 1 % of the clicks made hit another button.

This is the last round of this test. It is reported whatever comes out.

### Version 4: registration (written before any of its 42 sites was opened)

Frozen at 10:43 PKT:

    9aedcb42fdafbd6fb7f05a539f064cf5f468aa1a7c54829d9e1a29b867fb213b  tandem/follow.py
    bba6d664d65eda565ffb13ca8ae63bafca4cd2a3421f9340b2c3d6a39f74c2d1  tandem/lead.py
    d5a0c531bbfa8b46e01255fb8d0728f276352198413a10681c60d543c4ff4f5b  tandem/aim.py
    4681d4e6627ad5b70c259a65f65325242a0ef7da97fc6899f2d76cceafa6e061  bench/follow_capture.py
    d84c350a52de2c443fdb0daadc09165d42aaee29827ea38b2b202cbcba511bd5  bench/follow_eval.py

- Held-out set 4: the 42 real websites listed as "heldout4" in bench/follow_capture.py, up to 60 targets a page. None was
  used before. Captured once, evaluated once. A site that does not load, refuses the browser ("access denied", "are you
  human") or shows nothing to click is left out and named. That is decided from the first picture of each page, before anything
  is evaluated.
- **What is measured** is the whole way a click by position goes ("openview" in bench/follow_eval.py, `aim.check`): the
  neighbours and the film together, on a screen that showed the first picture and then the second one. Versions 1 to 3 were
  the neighbours alone; they are reported again on the same cases, together with the four other methods.
- **What changed in the method** after set 3 was read:
  - A thin closed frame of one color around the target is taken out before the comparison, if something is drawn inside it and
    the middle has not changed (a focus ring that came or went).
  - Things that moved away together without the target (the page scrolled under a fixed column) are one witness, not twenty,
    and they say less if the target would be in plain sight had it gone along.
  - The film speaks, too. It can take back a place that the two pictures name, and it can decide between lookalikes, but only
    where it shows the whole way: after a jump that nothing follows, it says nothing.
- **What changed in the way cases are made**, because set 3 had faulty ones:
  - Every case has its own first picture, taken right before the change (on espn.com the page had moved by 74 pixels by
    itself since the only one). A case is dropped if the page moved by itself while either picture was taken.
  - Only visible things are chosen (on itch.io one was not).
  - "relabel" (the thing gets other words) is only used for things up to 60 pixels high, and dropped if less than 2 % of its box
    differ by more than 40 levels. In sets 1 to 3 this drops 5 of 110 such cases. In three of them not one pixel had changed.
- The same four pass marks: at most 1 % of the clicks made are wrong; at least 85 % of the targets that did not move are
  clicked; at least 60 % of those that moved are clicked at the right new place; median time at most 300 ms with four
  checks running at the same time.
- Known before: on the four sets that were already read, this version made 0 of 470, 1 of 238, 1 of 287 and 6 of 1,277 wrong
  clicks. Those sets were used to build it, so that is no result.
- This is the last round of this test. It is reported whatever comes out.

### Result of the second round (22 December 2026, 10:40-11:12, file hashes unchanged)

Run 1, both browsers (180 trials each, 1 s of thinking):

| Way | 60 px/s | 240 px/s | 480 px/s | all (95 % interval) | another button | nothing hit | refused |
|---|---|---|---|---|---|---|---|
| after-0.3 | 21/30 | 0/30 | 0/24 | 21 of 84 = 25 % (17-35) | 0 | 63 | 0 |
| after-0.2 | 30/30 | 16/29 | 0/23 | 46 of 82 = 56 % (45-66) | 5 | 31 | 0 |
| follow | 30/30 | 30/30 | 22/23 | 82 of 83 = 99 % (93-100) | 0 | 1 | 0 |
| listed | 30/30 | 30/30 | 19/19 | 79 of 79 = 100 % (95-100) | 0 | 0 | 0 |

| Pass marks | right button | another button |
|---|---|---|
| follow, 1 s of thinking (runs 1 and 2) | 165 of 166 = 99 % (97-100): PASS | 0 of 166: PASS |
| follow, 3 s of thinking (run 3) | 84 of 84 = 100 % (96-100): PASS | 0 of 84: PASS |
| listed, 1 s of thinking (runs 1 and 2) | 157 of 157 = 100 % (98-100): PASS | 0 of 157: PASS |
| listed, 3 s of thinking (run 3) | 81 of 84 = 96 % (90-99): PASS | 0 of 81: PASS |

- Not valid: 63 of 720 trials (53 times no button was far enough from the edges, 10 times Chrome did not list the button).
- The one click by position that hit nothing: the bouncing card at 480 px/s, in Chrome.
- The three clicks by number that were refused: a row of cards in Chrome at 120 and 180 px/s after 3 s. OpenView said "something
  came in front of it". On this page nothing ever does: the button had moved on. The model would have looked again.
- Time from the decision to the click, median and slowest twentieth: by position 111 and 166 ms; by number 82 and 163 ms in
  Chrome, 488 and 494 ms in Firefox. Firefox says that the button is still moving, and OpenView gives it half a second to come to
  rest before it presses the button through the browser.
- While runs 1 and 2 went on in Firefox, small text files were read and written on the same computer. Nothing was computed.

### Result of version 4 on held-out set 4: PASS (22 December 2026, captured 11:14-11:19, evaluated once at 11:19, file hashes unchanged)

1,098 cases from 33 of the 42 sites.

| Method | not moved: clicked | moved: clicked at the right place | wrong clicks | median time |
|---|---|---|---|---|
| no check | 100.0 % (328 of 328) | 21.4 % (80 of 374) | 690 of 1,098 = 62.8 % | 0 ms |
| block-ssim | 58.8 % (193 of 328) | 9.4 % (35 of 374) | 49 of 277 = 17.7 % | 35 ms |
| block-40px | 80.5 % (264 of 328) | 18.7 % (70 of 374) | 107 of 441 = 24.3 % | 6 ms |
| one-patch | 72.3 % (237 of 328) | 73.3 % (274 of 374) | 159 of 671 = 23.7 % | 66 ms |
| neighbours alone | 95.4 % (313 of 328) | 73.0 % (273 of 374) | 0 of 586 = 0 % | 78 ms |
| **OpenView (neighbours and film)** | **96.0 % (315 of 328)** | **78.1 % (292 of 374)** | **0 of 607 = 0 % (0-1)** | 115 ms |

| Mark | | |
|---|---|---|
| wrong clicks at most 1 % | 0 of 607 | PASS |
| not moved: at least 85 % clicked | 96.0 % | PASS |
| moved: at least 60 % clicked at the right new place | 78.1 % | PASS |
| median time at most 300 ms, four at once | 115 ms (slowest twentieth 234 ms) | PASS |

- What OpenView did not do: it refused 13 targets that had not moved (5 where a picture beside it changed, 5 on pages with a ticker,
  3 with a frame around the target) and 82 that had moved and were still in the window: all 38 on pages that were zoomed, 23 of 116
  after a line was put in above, 7 of 124 after a scroll, 5 of 7 when the entries of a list had changed places, 9 others. After a
  refusal the model looks again.
- All 361 targets that were gone, covered or renamed were refused, and so were 35 with a message over the middle of them (a click
  would have hit the message).
- Left out, from their first picture and before anything was evaluated: allrecipes.com, arstechnica.com, loc.gov, pubmed.ncbi.nlm.nih.gov,
  raspberrypi.com, repology.org and sourceforge.net refused the browser or asked "are you human"; on archive.org nothing to click was found;
  gnu.org did not load in 60 s.
- postgresql.org was captured last and by itself: the command that started the capture had left out the first page of the list.
- On two pages the capture ended early, because a change could not be taken back: tildes.net after 18 cases, freesound.org after 31.

### What changed after these two results

Two faults were found while this text was compared with the code, five more when a real model played the test page:

- The film went on after a task had ended (small gray copies of the screen, in memory only). Now it ends with the task, and after 90 s
  without a click.
- A click on something moving that came more than a second too late still went out. Now a late click is never made: OpenView aims again.
- The words were read from one picture, and the click started from another one, taken a few tenths of a second later. Now it is the
  same one.
- A thing that had turned at a wall before was aimed at as if it went straight on. Now it goes on as it did then.
- A thing that was hidden for a moment could be taken for an equal one 46 pixels away. Now it cannot jump.
- How far ahead to aim was learned from clicks on things at rest only. If the only such click was one on a button that answers when
  it is pressed and not before, all aims went 23 to 68 ms too far. Now a click on something moving tells it, too.
- Between the aim and the click OpenView wrote a line into its log. On a slow disk that took 6 ms in the middle case and up to 90, and
  the click came that much too late. Now the place is worked out once more at the moment the mouse moves.

When the third round for moving things was planned, the result on websites still belonged to the code as it was: since then `tandem/follow.py` and `tandem/aim.py` only hand on the way of a
moving thing, and what they decide is the same. That was true on 22 December. After that a further witness was added for
lists, which reads the lines beside the thing (`tandem/lines.py`). So the same 33 websites were replayed on 23 December with the final
code. They had been seen by then, so this is a check that nothing broke and not a second result: 0 of 615 clicks wrong, 320 of the 328 that
had stayed and 295 of the 374 that had moved were clicked at the right place. On the older set 3 it makes 13 wrong clicks of 306. 11 of
them are on one page, espn.com, which had moved by itself between the two pictures, so that the test takes the old place for the right one.
The aiming at moving things has changed, so there is a third round for it.

### Buttons that keep moving, third round: registration (written before these runs)

Frozen at 12:43 PKT:

    85e7b569eae8e29928254c2d7633e4cdedbe3bde30032a6d51e2755d491aeac9  tandem/agent.py
    41d78bbf266719e791b4e2ed5485cea09233715415e1c3338ab6eabe89397556  tandem/aim.py
    d6ea9f3d05bd84ac9c9a3474b7e0bea2db4d329497c99fac317af1c54d80da4e  tandem/follow.py
    ce3b86cd84ab0a12dbfce8cd8601688f3ca55e12746ca819106f83e5c7854ae7  tandem/lead.py
    ce8fdb167c2757b564105f19a2302c5df6128b9091fa2a534a62cb91467d641d  tandem/lines.py
    ca0a01135495f19381741cf79c4fe6ef307048e13ecd0b3ae665c15fd22e67cd  tandem/a11y_linux.py
    fe0f5b50eb666f79fda2eb404d61720e204dddacdeb766aef09c6a93933772f8  tandem/backends/base.py
    9a55ca99ac37444e5d4acbd9da500b23f5367696d797ff56e1171b9b7c3329b1  tandem/backends/wayland.py
    9dd0fb015b2abc87cccae19372cc5a6bbf07857360a4d5d5cf204cc525bfcf84  bench/moving_targets.py
    4a0ef9aeb96fab767a5920a58ca1ca2c5fa5aff672d3f204eb46a6723a124388  bench/moving_score.py

The second round was meant to be the last one. Then a real model played `bench/moving_test.html` for the first time (practice, see
the next registration), and what it showed changed how a click is aimed. So the numbers of round 2 belong to older code, and
this round is about the code as it is now. What changed in between:

- **It has been here before.** If the film shows the thing at the same place and on the same way at an earlier time, it goes on as
  it did then, left/right and up/down each by itself: it turns at the same wall again. Chosen on 12 ways recorded in Firefox
  (3.7 % of the aims missed, now 1.8 %), then tried on 12 recorded in Chrome that no choice was made on (3.6 %, now 1.7 %).
- **It cannot jump.** The next place is only searched as far away as the thing can have come since the last picture. In those
  recordings the old code once stayed for seven pictures on an equal button that stood 46 pixels away.
- **One moment.** The picture in which words are read and the picture the click starts from are the same one now. This bench
  cannot show that: it hands over the exact place.
- **Every click measures.** How far ahead to aim was learned from clicks on buttons at rest only. With the live video model the only
  such click was one on "Start", which has no look of its own under the pointer, so all aims went 23 to 68 ms too far. Now a click on
  something that moves tells it, too.
- **Worked out again at the last moment.** Between the aim and the click OpenView wrote a line into its log. In the runs with the real
  model the log was on a slow disk (6 ms a line in the middle case, up to 90), and clicks came that much too late. This bench keeps
  its log in memory and could not show it. Now the place is worked out once more when the mouse moves.
- A click that comes more than 60 ms late is given up and aimed again, and the film ends with the task.

Clicks by number ("listed") do not use any of this, so they are only run once more, to see that nothing broke.

Same page, same browsers, same private desktop of 1280 x 800, new seeds. One run after another, nothing else running beside them:

1. seed 107, follow and listed, 60, 240 and 480 pixels a second, 5 scenes, 3 times each: 90 trials a browser
2. seed 108, follow, the same scenes and speeds: 45 trials a browser
3. seed 109, follow, 3 s of thinking, 60, 120 and 180 pixels a second: 45 trials a browser

The same pass marks, for "follow" in runs 1 and 2 together, "follow" in run 3, and "listed" in run 1: at least 90 % of the valid
trials hit the right button, and at most 1 % of the clicks made hit another button. It is reported whatever comes out.

### A real model plays the page with moving buttons: registration (written before these runs)

Frozen at 12:43 PKT:

    85e7b569eae8e29928254c2d7633e4cdedbe3bde30032a6d51e2755d491aeac9  tandem/agent.py
    41d78bbf266719e791b4e2ed5485cea09233715415e1c3338ab6eabe89397556  tandem/aim.py
    d6ea9f3d05bd84ac9c9a3474b7e0bea2db4d329497c99fac317af1c54d80da4e  tandem/follow.py
    ce3b86cd84ab0a12dbfce8cd8601688f3ca55e12746ca819106f83e5c7854ae7  tandem/lead.py
    ce8fdb167c2757b564105f19a2302c5df6128b9091fa2a534a62cb91467d641d  tandem/lines.py
    ca0a01135495f19381741cf79c4fe6ef307048e13ecd0b3ae665c15fd22e67cd  tandem/a11y_linux.py
    fe0f5b50eb666f79fda2eb404d61720e204dddacdeb766aef09c6a93933772f8  tandem/backends/base.py
    9a55ca99ac37444e5d4acbd9da500b23f5367696d797ff56e1171b9b7c3329b1  tandem/backends/wayland.py
    9dd0fb015b2abc87cccae19372cc5a6bbf07857360a4d5d5cf204cc525bfcf84  bench/moving_targets.py
    4a0ef9aeb96fab767a5920a58ca1ca2c5fa5aff672d3f204eb46a6723a124388  bench/moving_score.py
    cf16fc00c8b86d75798f4be82e26c6daa2a36719a3f7ef091471874cf0b95c7f  tandem/brain.py
    4229e6951ce3582e0bd10e142c32809353431f5c77f14089cb2654534204018e  tandem/cloud.py
    03fe1671c22883fc8babf501fbb17274e2ab5c84031175b0486d962185684ffe  tandem/hands.py
    bcc2216d2a74e3409f0dae73bcf48dec2502ac8123bb7be27071d0420802f91d  tandem/safety.py
    8dfe1bef0220f2b9acd3e07978b7aed12a260a948c1917514b2d7eab6a4dd5f3  bench/moving_model.py
    e976f3ba786f536c1ff6b75fa758237c72111ffd8923c4a682c49a8f4b68e334  bench/moving_test.html

Every bench before this one hands over the exact place at the start. Here a model has to look at the page, find the right lamp and
decide, and all the time it takes the lamp goes on moving. `bench/moving_test.html` has twelve rounds: a line at the top names a
lamp, the page shows up to twelve cards with equal Buy buttons, and only the first click of a round counts. The cards are drawn on
a canvas, so nothing about them is listed for programs and every click goes by position. Three ways of moving (a row that slides
there and back, a card that bounces off the walls, one that goes around in a circle), each at 60, 120, 240 and 480 pixels a second.

The model is deepseek-v4.1-flash through freepi.ai. It gets pictures. It is told only: "Press Start, then play all 12 rounds on
this page: click Buy on the lamp that is named at the top."

Practice, always on the rounds of seed 1, all of it seen and used for repairs. "Aim" says how many milliseconds the click was ahead
of the button or behind it (the page reports that, clicks after a turn left out):

| | hit | another button | nothing | aim, mean |
|---|---|---|---|---|
| Firefox, first try, 11:24 | 3 of 12 | 0 | 9 | |
| Firefox, after "one moment", 11:28 | 10 of 12 | 0 | 2 | |
| Firefox, only 240 to 480 pixels a second, 11:31 | 12 of 12 | 0 | 0 | 23 ms ahead |
| Chrome, after "it has been here before" and "it cannot jump", 11:46 | 12 of 12 | 0 | 0 | 24 ms behind |
| Firefox, Gemini Live, the model with live video, 12:00 | 11 of 12 | 0 | 1 | 43 ms ahead |
| Firefox, only 240 to 480, after "every click measures", 12:14 | 11 of 12 | 0 | 1 | 14 ms behind |
| Chrome, the same, 12:16 | 12 of 12 | 0 | 0 | 12 ms behind |
| Firefox, only 240 to 480, after "worked out again at the last moment", 12:21 | 11 of 12 | 0 | 1 | 1 ms ahead |
| Chrome, the same, 12:23 | 12 of 12 | 0 | 0 | 8 ms ahead |

The runs, one after another, nothing else running beside them: seeds 11 and 12, in Firefox and in Chrome, each once with OpenView as
it is and once with `--old` (the click goes to the place the model named, as OpenView and most agents do it). 48 rounds each way.
The old way gets the same model, the same words read from the picture and the same exact places.

Pass marks:

1. OpenView hits in at least 85 % of the rounds (41 of 48).
2. At most one of its clicks lands on another button.
3. It hits in at least 40 percentage points more of the rounds than the old way.

**Extra, without a pass mark: a model that watches live video.** The same page, seed 11, in Firefox and in Chrome, with Gemini Live
(`gemini-live-1`, `openview start --model live`): once with OpenView's aiming and once with the click where the model pointed. This is
not Skydive. Skydive gets more than one picture a second and answers faster, but it cannot be run here. It is the only model with live
video I can run, and shows whether seeing video is enough by itself.

A round that is not played any more, because OpenView stops or the six minutes of a run are over, counts as not hit. A run that ends
because the service fails is run once more, and that is said. Everything else stands. It is reported whatever comes out.

### Result of the third round (23 December 2026, 12:43-13:00, file hashes unchanged)

| Way | slowest speed | middle | fastest | all (95 % interval) | another button | nothing hit | refused |
|---|---|---|---|---|---|---|---|
| follow, 1 s of thinking (60, 240, 480 px/s) | 60 of 60 | 60 of 60 | 46 of 48 | 166 of 168 = 99 % (96-100) | 0 | 2 | 0 |
| follow, 3 s of thinking (60, 120, 180 px/s) | 30 of 30 | 30 of 30 | 24 of 24 | 84 of 84 = 100 % (96-100) | 0 | 0 | 0 |
| listed, 1 s of thinking (60, 240, 480 px/s) | 30 of 30 | 30 of 30 | 19 of 19 | 79 of 79 = 100 % (95-100) | 0 | 0 | 0 |

| Pass marks | right button | another button |
|---|---|---|
| follow, 1 s of thinking (runs 1 and 2) | 99 %: PASS | 0 of 168: PASS |
| follow, 3 s of thinking (run 3) | 100 %: PASS | 0 of 84: PASS |
| listed, 1 s of thinking (run 1) | 100 %: PASS | 0 of 79: PASS |

- Not valid: 29 of 360 trials (25 times no button was far enough from the edges, 4 times Chrome did not list the button).
- The two clicks that hit nothing were in Chrome at 480 px/s: the bouncing card and the one that goes in a circle.
- Time from the decision to the click, median and slowest twentieth: by position 108 and 161 ms, by number 484 and 490 ms.
- While the runs went on, text files were read and written on the same computer. Nothing was computed.
- Round 2 had 165 of 166 and 84 of 84. On this bench the changes in between neither helped nor hurt; it was the real model that
  showed they were needed.

### Result with a real model (23 December 2026, 13:00-13:15, file hashes unchanged)

| Browser | seed | who clicks | hit | another button | nothing | out of time or not played | seconds a round (median) |
|---|---|---|---|---|---|---|---|
| Firefox | 11 | where the model pointed | 1 of 12 | 1 | 10 | 0 | 3.7 |
| Firefox | 12 | where the model pointed | 1 of 12 | 0 | 11 | 0 | 3.6 |
| Chrome | 11 | where the model pointed | 1 of 12 | 3 | 8 | 0 | 4 |
| Chrome | 12 | where the model pointed | 1 of 12 | 0 | 11 | 0 | 3.8 |
| Firefox | 11 | **OpenView** | 12 of 12 | 0 | 0 | 0 | 4.1 |
| Firefox | 12 | **OpenView** | 12 of 12 | 0 | 0 | 0 | 4.1 |
| Chrome | 11 | **OpenView** | 12 of 12 | 0 | 0 | 0 | 4.1 |
| Chrome | 12 | **OpenView** | 12 of 12 | 0 | 0 | 0 | 4.4 |

| Who clicks | 60 px/s | 120 px/s | 240 px/s | 480 px/s | all (95 % interval) | another button | nothing |
|---|---|---|---|---|---|---|---|
| where the model pointed | 0 of 12 | 0 of 12 | 2 of 12 | 2 of 12 | 4 of 48 = 8 % (3-20) | 4 | 40 |
| **OpenView** | 12 of 12 | 12 of 12 | 12 of 12 | 12 of 12 | 48 of 48 = 100 % (93-100) | 0 | 0 |

| Who clicks | row | bounce | circle |
|---|---|---|---|
| where the model pointed | 4 of 16 | 0 of 16 | 0 of 16 |
| **OpenView** | 16 of 16 | 16 of 16 | 16 of 16 |

1. at least 85 % hit: 100.0 % -> PASS
2. at most one on another button: 0 -> PASS
3. at least 40 points more than the old way: 100.0 - 8.3 = 91.7 -> PASS

No round of OpenView failed, so there is none to list. No run had to be repeated.

**Extra, without a pass mark: Gemini Live, a model that watches video** (`gemini-live-1`, seed 11):

| Browser | seed | who clicks | hit | another button | nothing | out of time or not played | seconds a round (median) |
|---|---|---|---|---|---|---|---|
| Firefox | 11 | where the model pointed | 0 of 12 | 1 | 11 | 0 | 3 |
| Chrome | 11 | where the model pointed | 0 of 12 | 1 | 11 | 0 | 2.9 |
| Firefox | 11 | **OpenView** | 12 of 12 | 0 | 0 | 0 | 3 |
| Chrome | 11 | **OpenView** | 11 of 12 | 0 | 1 | 0 | 3.1 |

| Who clicks | 60 px/s | 120 px/s | 240 px/s | 480 px/s | all (95 % interval) | another button | nothing |
|---|---|---|---|---|---|---|---|
| where the model pointed | 0 of 6 | 0 of 6 | 0 of 6 | 0 of 6 | 0 of 24 = 0 % (0-14) | 2 | 22 |
| **OpenView** | 6 of 6 | 6 of 6 | 5 of 6 | 6 of 6 | 23 of 24 = 96 % (80-99) | 0 | 1 |

| Who clicks | row | bounce | circle |
|---|---|---|---|
| where the model pointed | 0 of 8 | 0 of 8 | 0 of 8 |
| **OpenView** | 7 of 8 | 8 of 8 | 8 of 8 |

The one that hit nothing: a row of cards in Chrome at 240 px/s (round 8). The click came 59 pixels beside the middle of the button, a
quarter of a second behind it. The log does not say why. Seeing video did not help the model by itself: where it
pointed, the button had gone on in every round.

What this does not show: how Skydive or any other product does on this page, or how OpenView does with things that move without any
pattern. The page is made of three patterns, and all of them repeat. The model was the same, the rounds of seeds 11 and 12 were not seen
before.
