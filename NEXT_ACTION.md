# Next Action

Single source of status: [`ROADMAP.md`](ROADMAP.md) (generated from `docs/roadmap/roadmap.json`).
Order and reasons: [`docs/roadmap/ANALYSIS.md`](docs/roadmap/ANALYSIS.md).

1. **Owner (5 minutes):** sign in → Control centre → "Back up now and test restore", then download that backup to an encrypted drive (ROADMAP S1.7).
2. **Owner:** production checks for the items marked CODE COMPLETE (merged 2026-12-17 via #492/#493; listed in ROADMAP.md). Each passes to ACCEPTED only after a signed-in production check with real data.
3. **Developer (any AI agent or person; read `AGENTS.md` first):** the open-PR backlog was cleared on 2026-12-17; the expanded V2 tracker (#401) is now the single tracker. Progress figures live only in ROADMAP.md. What is left:
   - Production checks with a signed-in owner for the TESTING items: Solana timing (S2.3), Ethereum new-block feed (S6.5),
     flagged-inflow alert (S6.6), module switch (S11.4), incident examples (S4.5).
   - Page-by-page polish with Playwright screenshots (S12.6).
   - For each change: branch from `origin/main`, add tests, run the backend suite and the node UI tests,
     update `docs/roadmap/roadmap.json`, run `python scripts/roadmap.py`, and open a PR. Only the owner approves merges.
4. **Owner:** free API keys (S2.4) and an external security reviewer (S1.9, brief in `docs/SECURITY_REVIEW.md`). Lawyer review, operator details and person OSINT are deferred (see ROADMAP.md).
