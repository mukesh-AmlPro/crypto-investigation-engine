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
much more room, at most four times. The jumps never get more room, because they do not depend on speed.

## Measured on 2026-12-25

MEASURED

**What was wrong and is repaired**

| Cause | Effect before | Now |
|---|---|---|
| The workspace was shown before the scripts had put their parts in | jumps of 0.88 (Overview) and 1.53 (Cases) at 360 px, 0.40 (Cases) at 1440 px | 0.04, 0.04 and 0.10 |
| The bar with the current wallet opened above the page while somebody was typing | 0.31 at 360 px and 0.14 at 1440 px | below the form: no jump measured |
| The figures of a page had no place until they arrived, and were asked for 0.8 s late | everything below moved down | place from the start, asked for at once |
| A signed-in person saw the sign-in page first on every visit | wrong first picture | "Opening your workspace…" |

**What these values are not:** no slow network, no answer time of blockchain sources (a real wallet takes seconds), no real phone, and no values from visitors.
INP is the longest of a few scripted clicks and keys, not of a whole visit.
