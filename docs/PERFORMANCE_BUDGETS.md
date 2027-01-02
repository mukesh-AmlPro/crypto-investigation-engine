# Speed budgets (S12.20)

`backend/scripts/browser_vitals.cjs` opens the pages below in Chrome with a processor slowed down four times, against the local server with invented chain
data, at 1440 and 360 px. Each value is the middle of three runs. The script fails when a value is over its budget or could not be measured.

| Page | First content | Largest content | Page jumps (CLS) | Answer to a click or key | From click to result |
|---|---|---|---|---|---|
| Home | 1.8 s | 2.5 s | 0.1 | | |
| Login | 1.8 s | 2.5 s | 0.1 | 200 ms | |
| Overview (signed in) | 1.8 s | 2.5 s | 0.1 | | |
| Cases (signed in) | 1.8 s | 2.5 s | 0.1 | 200 ms | |
| Wallet with a result | | | 0.1 | 200 ms | 2.5 s |
| Trace with a result | | | 0.1 | 200 ms | 2.5 s |

The limits for the first four columns are the public limits for a "good" page (web.dev: LCP 2.5 s, CLS 0.1, INP 200 ms, FCP 1.8 s). The last column is our own.

**A busy or small computer.** Before each round a fixed piece of work is timed. If it takes longer than on the computer the budgets come from, the times get that
much more room, at most four times. The reference is 130 ms: the middle of 30 timings on 2026-12-25 while the computer was almost idle (load average 0.8 to 1.4). The jumps never get more room.

## Measured on 2026-12-25

Middle of three runs. The 1440 px round began on a quiet computer; during the 360 px round another job used it (load average up to 8), so its times are too long and are
not a comparison with 1440 px. Times in milliseconds.

| Page | Width | First content | Largest content | Jumps | Click or key | Click to result |
|---|---|---|---|---|---|---|
| Home | 1440 | 348 | 348 | 0.001 | | |
| Login | 1440 | 464 | 464 | 0.014 | 112 | |
| Overview | 1440 | 424 | 984 | 0.040 | | |
| Cases | 1440 | 400 | 800 | 0.039 | 48 | |
| Wallet | 1440 | | | 0.022 | 80 | 269 |
| Trace | 1440 | | | 0 | 112 | 263 |
| Home | 360 | 260 | 364 | 0.016 | | |
| Login | 360 | 1764 | 3508 | **0.124** | 104 | |
| Overview | 360 | 1924 | 3268 | 0.039 | | |
| Cases | 360 | 1412 | 3520 | 0.039 | 144 | |
| Wallet | 360 | | | 0.026 | 200 | 1529 |
| Trace | 360 | | | 0 | 224 | 542 |

At 1440 px every value is inside its budget without extra room. At 360 px the fixed work took 284 ms, which gives the times 2.18 times the room; they are inside that, but three
largest-content times and one click time are over the plain budget. **One value is over its budget and open:** the login card jumps by 0.124 at 360 px when the computer is busy (0.03 and
0.05 in two earlier single runs), because it is centred again when a line below it appears. The 360 px round has to be repeated on a quiet computer. On signed-in pages
the largest content was the cookie notice, not the figures.

**What was wrong and is repaired**

| Cause | Effect before | Now |
|---|---|---|
| The workspace was shown before the scripts had put their parts in | jumps of 0.88 (Overview) and 1.53 (Cases) at 360 px, 0.40 (Cases) at 1440 px | 0.04 in all three |
| The bar with the current wallet opened above the page while somebody was typing | 0.31 at 360 px and 0.14 at 1440 px | below the form: 0.03 and 0.02 |
| The figures of a page had no place until they arrived, and were asked for 0.8 s late | everything below moved down | place from the start, asked for at once |
| A signed-in person saw the sign-in page first on every visit | wrong first picture | "Opening your workspace…" |

**What these values are not:** no slow network, no answer time of blockchain sources (a real wallet takes seconds), no real phone, and no values from visitors.
INP is the longest of a few scripted clicks and keys, not of a whole visit.

**Again on a quiet computer, 2026-12-25 23:15 IST (fixed work 129 to 133 ms, so no extra room):** every value of the six pages was inside its budget at 1440 and 360 px except one, the
sign-in page at 360 px, which jumped by 0.128. The box stood in the middle of the screen, so every part that arrived later moved all of it. On phones it starts at the top now: 0.002.
Largest content at 360 px: at most 1.2 s. From click to result: at most 0.4 s, with invented chain data.

## Hosted machines, 2026-12-26 to 2027-01-02, and the check made blocking

The step ran without blocking on every push to main. Read from the logs of 157 runs of the browser check between 2026-12-26 and 2027-01-02 12:04 UTC: each run had
exactly one value over budget, always the same one, the case page at 1440 px jumping by 0.18 to 0.24 (0.207 or 0.208 in 155 runs). Every other value of the six
pages was inside its budget in every run. The hosted machines did the fixed work in about 95 ms, so times had no extra room.

**Cause.** While the cases load, the place of the figures is kept with a general height (one row of figures and a card of 320 px). The case board then came in at its
own height: a short card when there are no cases, and up to twelve cards per column when there are many (the check before this step leaves several cases), so
everything below it moved by about 170 px, up or down.

**Repair.** The case board has one height whether it is empty, full or could not be loaded (440 px, 560 px on phones), and its columns scroll inside it; the card shown
while it loads has the same height. Local, processor slowed four times: jump 0.096 with no cases and 0.081 with five cases before, 0.042 with five cases after (the remaining 0.04 is the footer,
which moves on every signed-in page); a whole local run of the script after the repair: 0 values over budget.

From 2027-01-02 the step blocks: a value over budget fails the required browser check.
