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

## Hosted runs, 2026-12-25 to 2027-01-02, and the step becomes blocking

The step ran without blocking on every push to `main`. Its log was read for all 164 runs of the browser workflow in that time: 158 ran the check, 5 skipped the job
and 1 was cancelled. All 158 reported exactly one value over budget, always the same: **the case page at 1440 px jumped by 0.18 to 0.24** (0.207 or 0.208 in 156 runs).
Every other value of the six pages stayed inside its budget in every run.

Cause: the place kept for the case figures was 320 px high, but the case board grows with the cases (512 px with five cases, more on the hosted machine, where earlier
steps of the job create cases), so the case form below moved down when the cases arrived. Repair: the case board now has one height (440 px); each column scrolls
and keeps its heading in view, and the waiting place has the same parts. Measured with 0, 5 and 40 cases: the board is 517 px before and after, and the form stands
where it will stay. Local run after the repair (quiet computer, no extra room): case page at 1440 px 0.042 (0.081 before), 360 px 0.039; every value inside its budget.
Test: `scripts/tests/test_dashboards_ui.cjs` (the board has the same head in every state and while waiting, and a fixed height).

With that, the step blocks (`.github/workflows/browser-security.yml`). Still open: a real phone, Safari on Apple hardware and values from visitors.

## Fund-flow canvas (S12.20.04)

`backend/scripts/browser_graph_perf.cjs` draws invented graphs of 300, 1,000 and 2,000 addresses (three transfers on each line, 897 to 5,997 transfers) on the canvas in
Chrome with a processor slowed down four times, at 1440 px, and times a full drawing and one step of panning and of dragging the root address, each until the next
picture. "Fit" is the whole graph on the screen; "100 %" is the normal zoom around the root. It runs in the browser job without blocking, like the budgets above,
with the same room for a slower computer.

| 2,000 addresses | Draw | Pan, fit | Drag, fit | Draw, 100 % | Pan, 100 % | Drag, 100 % |
|---|---|---|---|---|---|---|
| Budget | 2,500 ms | 200 ms | 200 ms | 1,000 ms | 120 ms | 120 ms |

The 100 % budgets were tightened on 2027-01-02 (pan 300 to 120 ms, drag 320 to 120 ms, new full drawing at 100 %) when only the addresses near the screen were drawn; see below.

**Measured on 2027-01-02** (middle of three runs, same computer, same script, fixed work without extra room), before and after two changes: the minimap is drawn again
only after the canvas was drawn again, and a pan or zoom step moves only its frame; below 35 % zoom (names smaller than 4.2 px) the names, edge labels, network circles
and arrow heads are not painted. They stay in the accessible names, tooltips and the PNG export. Times in milliseconds.

| Addresses | Draw | Pan, fit | Drag, fit | Pan, 100 % | Drag, 100 % |
|---|---|---|---|---|---|
| 300, before | 711 | 63 | 52 | 59 | 49 |
| 300, after | 645 | 39 | 34 | 48 | 51 |
| 1,000, before | 1,421 | 179 | 129 | 159 | 139 |
| 1,000, after | 1,045 | 73 | 70 | 131 | 118 |
| 2,000, before | 2,399 | 404 | 319 | 310 | 261 |
| 2,000, after | 1,584 | 118 | 111 | 202 | 235 |

A second run after the change (fixed work 1.06 times slower) gave 2,086, 161, 168, 250 and 248 ms for 2,000 addresses, inside the budgets: the values vary by up to a third
between runs, so the budgets leave that room and the step does not block yet.

**Open:** at 100 % zoom every address and line is still in the page, so a step with 2,000 addresses takes about 0.2 s on the slowed processor; drawing only what is near
the screen would fix that and needs a keyboard path to addresses outside it. A slowed-down desktop browser is not a phone; a real phone has not been measured.

**Only what is near the screen, 2027-01-02.** Above 300 addresses the canvas puts in the page only the addresses and lines within one screen around the view;
a line is drawn too when one of its addresses is drawn or its curve crosses that area. The root, the selected address or line, the chosen addresses and the focused
element are always drawn. The view is drawn again when the screen leaves that area, or when zooming in leaves less than half of the drawn addresses near the screen.
Every address stays reachable by keyboard: "Go to address" lists all of them (root first) and its Go button moves the view to the address, opens its evidence and
focuses it on the canvas; the transfer table and Find move the view the same way. Counts, 3D, GraphML and the PNG export use the whole graph. Same script and
computer, middle of three runs, before and after (fixed work 1.3 to 1.6 times slower than the reference, so both sides had the same room). Times in milliseconds.

| Addresses | Cards in the page at 100 % | Draw, 100 % | Pan, 100 % | Drag, 100 % |
|---|---|---|---|---|
| 1,000, before | 1,000 | 1,569 | 129 | 138 |
| 1,000, after | 67 | 776 | 43 | 41 |
| 2,000, before | 2,000 | 3,435 | 214 | 263 |
| 2,000, after | 67 | 1,136 | 50 | 43 |

With 300 addresses everything is drawn, as before. The rest of a full drawing at 100 % is work that does not depend on what is drawn (the transfer table, the minimap
dots and the evidence digest). Fit is unchanged: the whole graph is on the screen, so everything is drawn. Not measured on a real phone.
