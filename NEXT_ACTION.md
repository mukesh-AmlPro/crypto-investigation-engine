# Next Action

Single source of status: [`ROADMAP.md`](ROADMAP.md) (generated from `docs/roadmap/roadmap.json`).
Order and reasons: [`docs/roadmap/ANALYSIS.md`](docs/roadmap/ANALYSIS.md).

1. **Owner (5 minutes):** sign in → Control centre → "Back up now and test restore", then download that backup to an encrypted drive (ROADMAP S1.7).
2. **Owner (10 minutes, optional):** start JARVIS on the PC with `jarvis/README.md` and open the printed link (J06).
3. **Developer (any AI agent or person; read `AGENTS.md` first):** the code items are done (overall 76%). What is left:
   - Production checks with a signed-in owner for the TESTING items: Solana timing (S2.3), Ethereum new-block feed (S6.5),
     flagged-inflow alert (S6.6), module switch (S11.4), incident examples (S4.5).
   - Page-by-page polish with Playwright screenshots (S12.6).
   - For each change: branch from `origin/main`, add tests, run the backend suite, the node UI tests and `jarvis/tests`,
     update `docs/roadmap/roadmap.json`, run `python scripts/roadmap.py`, and open a PR. Only the owner approves merges.
4. **Owner:** free API keys (S2.4) and an external security reviewer (S1.9, brief in `docs/SECURITY_REVIEW.md`). Lawyer review, operator details and person OSINT are deferred (see ROADMAP.md).
