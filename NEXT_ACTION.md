# Next Action

Single source of status: [`ROADMAP.md`](ROADMAP.md) (generated from `docs/roadmap/roadmap.json`).
Order and reasons: [`docs/roadmap/ANALYSIS.md`](docs/roadmap/ANALYSIS.md).

1. **Owner (5 minutes):** sign in → Control centre → "Back up now and test restore", then download that backup to an encrypted drive (ROADMAP S1.7).
2. **Owner (10 minutes, optional):** start JARVIS on the PC with `jarvis/README.md` and open the printed link (J06).
3. **Developer (any AI agent or person; read `AGENTS.md` first):** next items in order:
   S4.5 PR verification and owner review (branch `feat/s4-5-incident-examples`; #144) → S2.5 per-network capability register → S7.4 risk calibration on golden cases →
   J10 JARVIS Windows install/start/stop → S6.5 real-time subscriptions beyond BNB Smart Chain.
   For each one: branch from `origin/main`, add tests, run the backend suite, the node UI tests and `jarvis/tests`,
   update `docs/roadmap/roadmap.json`, run `python scripts/roadmap.py`, and open a PR. Only the owner approves merges.
4. **Owner decisions still open:** STR/SAR (S8.5), ClamAV (S1.8), lawyer review and operator details (S12.4, S12.5), free API keys (S2.4), person OSINT after a lawyer (S10.3).


S4.5 checkpoint (2026-12-11): curated Explorer examples implemented on `feat/s4-5-incident-examples`; 9/9 focused Node UI tests and JS syntax check passed locally in an isolated snapshot. Frontend UI/syntax and roadmap-generation CI passed at commit `69c65a919be2c9c9ee39dcd0caed0bf240d086bd`; all exact-head PR workflows passed at commit `1876cfdec9641427dbd02ff286d0f84a773615e7` (backend 1,042/1,042 on Linux and Windows; frontend, security, live-network, browser-security and roadmap checks green). Production verification remains pending. Do not mark ACCEPTED. The local working tree is owner-modified and was not used for checkout or edits.
