# AMLPro Trace vs MetaSleuth (BlockSec) — feature and pricing comparison

Checked 2026-12-11 on metasleuth.io (live, signed-in Free account, wallet `0xd8dA…6045`), metasleuth.io/plans and docs.metasleuth.io. Public information only; no MetaSleuth code, data or design assets are used in AMLPro.

## Pricing (MetaSleuth, monthly)

| Plan | Price | Notable limits |
|---|---|---|
| Free | $0 | 12 chains, essential features, 5 saved charts, 10 labels, 1 monitored address |
| Basic | $50 | 200 investigations/month, edit shared charts, memos, 10 interchain tracks |
| Pro | $180 | 2,000 investigations, Data Explorer, batch import (100/month), custom watermark |
| Ultra | $900 | 5,000 investigations, 500 monitors, no limitation on most features |
| AML API | $699 (labels) / $1,199 (labels + risk score) | 10k addresses/day, 5 qps |
| Case investigation | per quote | professional forensic service |

## Feature comparison

| Area | MetaSleuth | AMLPro (after 2026-12-11) |
|---|---|---|
| Chains | 12 | 25+ registered networks (EVM, Bitcoin family, TRON, Solana, Cosmos, …) |
| Click address → counterparties → continue | Related Address list with show/hide | **Addresses tab** per node with ➕/✓, filter, click to continue (#276); Expand in/out |
| Depth limit | none (bounded by transfers retrieved) | none (bounded by transfers retrieved; Load more history) |
| Edge labels | index, first time, total + token | **#n by first transfer, total + token, tx count, first date** (#277) |
| Undo / redo | 3 steps | 40-step undo, **redo** (#277) |
| Filters | address, token, advanced analysis (direction, token, date, amount) | asset, min amount, **hide zero-value** (#277), dates, network, risk, highlight modes; expand options |
| Add address / tx (batch) | batch import (Pro) | **+ Address / Tx: up to 50 addresses and transaction hashes** (#277) |
| Cross-chain | InterChain Tracker (auto-parse major bridges) | bridge linking with evidence checks and confidence; cross-chain page |
| 3D view | — | **2D + 3D with the same evidence digest** |
| Evidence | export CSV/PNG, shared snapshot links | evidence digest, Transfers CSV, PNG, PDF, JSON, saved investigations, share links, signed audit trail |
| Monitoring | monitors with email alerts | watchlist rules, pending transactions, alerts; **email alerts via Brevo** (#278) |
| Cases | — | full case management, evidence register, rules-based assistant with analyst review, PDF reports |
| Sanctions / labels | AML labels, 5-level risk score | OFAC screening with dataset provenance, label packs, incident library, risk indicators |
| Teams | team plans, roles, custom roles (Ultra) | Super Admin + Investigators, self sign-up with approval, MFA, tenancy |
| Memos on canvas, custom watermark | yes (paid) | node notes and custom names; no free-floating memos or watermark yet |

## Not built (candidates)

1. Free-floating memo boxes on the canvas.
2. Automatic bridge resolution for well-known bridges (Across, Stargate, Wormhole, …) in addition to evidence-based linking.
3. Paginated "data explorer" table across all retrieved transfers with amount/token/date filters and bulk add.
4. Watermark / case reference on PNG exports.
5. Team roles beyond Super Admin / Investigator.
