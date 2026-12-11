# Next Action

Single source of status: [`ROADMAP.md`](ROADMAP.md) (generated from `docs/roadmap/roadmap.json`).
Order and reasons: [`docs/roadmap/ANALYSIS.md`](docs/roadmap/ANALYSIS.md).

1. **Owner (5 minutes):** sign in → Control centre → "Back up now and test restore", then download that backup to an encrypted drive (ROADMAP S1.7).
2. **Owner (10 minutes, optional):** start JARVIS on the PC with `jarvis/README.md` and open the printed link (J06).
3. **Developer (any AI agent or person; read `AGENTS.md` first):** next items in order:
   S7.4 risk calibration on golden cases →
   J10 JARVIS Windows install/start/stop → S6.5 real-time subscriptions beyond BNB Smart Chain.
   For each one: branch from `origin/main`, add tests, run the backend suite, the node UI tests and `jarvis/tests`,
   update `docs/roadmap/roadmap.json`, run `python scripts/roadmap.py`, and open a PR. Only the owner approves merges.
4. **Awaiting PR and owner review (pushed branches, local tests green):** S4.5 incident examples (`feat/s4.5-incident-example-transactions`), S2.5 `NETWORK_STATUS.md` (`feat/s2.5-network-status`, stacked on S4.5), Bitcoin Cash provider validation (`fix/bch-provider-response-validation`).
5. **Owner decisions still open:** STR/SAR (S8.5), ClamAV (S1.8), lawyer review and operator details (S12.4, S12.5), free API keys (S2.4), person OSINT after a lawyer (S10.3).
