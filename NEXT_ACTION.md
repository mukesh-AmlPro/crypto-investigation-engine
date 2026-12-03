# Next Action

1. **Owner (on the PC running AMLPro):** `git pull`, then `py start_amlpro.py` (rebuilds), then `py start_amlpro.py verify-networks`. Send the printed table.
2. **Owner:** in the dashboard, Sanctions data → **Update from OFAC** (admin). Confirm the address count appears.
3. **Owner:** run 3 real investigations (one Bitcoin, one Ethereum, one TRON USDT wallet you already know) and note anything that looks wrong.
4. **Developer:** fix any adapter that is DEGRADED/UNAVAILABLE in step 1; record evidence in TEST_RESULTS.md and NETWORK_COVERAGE.md.
5. Optional keys for more coverage: `AMLPRO_ETHERSCAN_API_KEY` (BNB Smart Chain, Sonic history), `AMLPRO_SUBSCAN_API_KEY` (Polkadot history) in `amlpro.env`.
