# Analysis: chat history (7–10 Dec) and Master Blueprint vs the product today

Reviewed 2026-12-11 against `main` (#298). Status per item is in [`ROADMAP.md`](../../ROADMAP.md).

## Already done that the blueprint asked for

- Eight product areas exist in one workspace (Trace, Explorer, DeFi, Monitor, Assistant, Suite, Risk, Cases),
  each with a public product page.
- Read-only boundary, no custody/trading/signing, no PublicAML or commercial AML runtime dependency.
- Deterministic, explainable risk with sources and limitations; "no match never means safe" everywhere.
- Evidence vault with SHA-256, hashed reports, tamper-evident audit log, MFA, RBAC, tenant isolation.
- Monitoring with dedup, alert hub, multi-channel delivery; Control centre; network registry with live checks.
- Additions this week: freeze check, hotspots, analytics, destinations, org lists, custom risk rules, legal
  pages for India, calm light theme.

## Gaps (what can be built next, free first)

| Area | Gap | Free approach |
|---|---|---|
| LLM engine | No LLM yet | Provider abstraction, **off by default**. Local Ollama on the owner's PC, or a hosted key the owner adds. Railway's free tier cannot run a local model. The LLM only summarises retrieved evidence with citations and cannot change scores. |
| OSINT engine | Not started | Start with domains/URLs of scam sites: RDAP (WHOIS), DNS, certificate transparency (crt.sh), Wayback Machine. All free, no personal data. |
| JARVIS | Removed | Owner decision 2026-12-12: JARVIS is not part of AMLPro; code and roadmap section removed. |
| Risk calibration | Weights are provisional | Build 30–50 labelled golden cases from public incidents (OFAC listings, published hack reports) and test the score bands. |
| Tier-1 networks | BTC/ETH/TRON checked by hand | A repeatable live check script that writes `TEST_RESULTS.md`. |
| Backups | No restore drill | Scheduled SQLite backup to a private location plus one documented restore. |
| Explorer | No state-change view, no incident examples | Storage diffs via `debug_traceCall` prestate where the RPC allows; a curated list of public incident transactions. |
| Customers | Paused branch | Finish and merge (route rename). |

## Contradictions and decisions needed

1. **OSINT on people vs. "no person screening".** The blueprint lists names, emails, phones and usernames as
   OSINT targets. Today the legal page, product pages and a CI test (`test_launch_scope_guard.py`) state that
   AMLPro does not screen people, which keeps DPDP risk low. Recommendation: build OSINT for domains/URLs and
   wallet-linked public pages first; add person identifiers only after a lawyer confirms a lawful basis and
   the legal page is updated. Marked BLOCKED (S10.3).
2. **Private repository vs. branch protection and CI minutes.** Resolved 2026-12-11: the private repo used up the
   free Actions minutes and switched off ruleset enforcement, so the owner made it public again (history scanned
   for secrets first: none). CI is free and the ruleset is enforced again.
3. **"Mostly free" vs. data quality.** Free public RPCs and explorers limit history on some networks
   (PARTIAL/DEGRADED). Free API keys (Etherscan, Subscan, Blockchair) fix most of it; no payment needed.
4. **Ollama vs. 8 GB RAM.** A 3B model runs but slowly next to the browser and IDE; the LLM stays optional so
   nothing depends on it.
5. **STR/SAR template vs. the earlier master plan.** BlockSec offers STR/SAR export, but the earlier master plan §5
   (recorded in `AI_HANDOVER.md`) excludes exchange-style STR and maker-checker workflows. Not built; marked
   BLOCKED (S8.5) until the owner decides.
6. **JARVIS "can do everything on the PC" vs. "very secure".** Resolved by the allowlist + exact-action
   approval design; nothing runs from voice alone.

## Recommended order

1. Finish Customers (S8.4) — small, already built.
2. Tier-1 live check script and NETWORK_STATUS.md (S2.2, S2.5).
3. Backup + restore drill (S1.7).
4. JARVIS J00–J04 + J06: read-only status first (no voice, no actions).
5. LLM provider abstraction and evidence-grounded case summary (S9.2–S9.4).
6. OSINT for domains/URLs (S10.1–S10.2).
7. Risk calibration golden cases (S7.4).
8. JARVIS voice and approval-gated actions (J05, J07–J10).
9. Explorer extras and real-time monitoring (S4.4, S4.5, S6.5, S6.6).

## About tools on the owner's computer

Claude can only reach the owner's PC through the Claude desktop app's folder bridge. This session runs in a
cloud workspace with no such bridge, so nothing is installed on the PC from here. JARVIS will be installed by
the owner with one script (J10). Token use is kept low by keeping `ROADMAP.md`, `AI_HANDOVER.md` and
`NEXT_ACTION.md` current, so each new session starts from them instead of re-reading the whole repo.
