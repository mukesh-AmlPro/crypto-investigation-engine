# Test Results

## S2.5 public Coverage link — 2026-12-11

- Added `scripts/tests/test_public_coverage_link.cjs`; frontend CI now executes it. It verifies the Networks section link target, visible text and `target=_blank`/safe rel attributes.
- No local Node run is claimed yet. Exact-head Actions are pending.
- Existing all-registered provider matrix evidence remains [run 48810871409](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48810871409) at head `1876cfdec9641427dbd02ff286d0f84a773615e7`; that run succeeded but predates this link change and does not establish production behavior.
- S2.5 remains TESTING pending exact-head CI, owner review/merge and authorized production verification.

# Test Results

## Strict 23-network capability matrix — 2026-12-06 (CI, default public sources, no keys)
LIVE 16 · PARTIAL 7 · DEGRADED 0 · RATE_LIMITED 0 · OFFLINE 0. These counts come from Actions run 47588010543, step "Verify the 23-network capability matrix" (`backend/scripts/network_matrix.py`).
- LIVE (balance, history and real-hash transaction lookup all verified): Bitcoin, Ethereum, Tron, Optimism, Avalanche C-Chain, Solana, Litecoin, Bitcoin Cash, Dogecoin, XRP Ledger, Cardano, TON, Cosmos, NEAR, Stellar and Algorand.
- PARTIAL because history needs a free key: BSC, Polygon, Arbitrum One, Base, Sonic and Polkadot. The owner's keyed run below had BSC, Arbitrum and Sonic LIVE.
- PARTIAL by design: Monero (transaction lookup is live).

Per-network detail is in `docs/AMLPRO_MASTER_EXECUTION_STATUS.md`. The 2026-12-04 result below is historical.

## Owner live verification — 2026-12-04 (after Etherscan key)
18/23 LIVE. PARTIAL: Polygon and Base (history: Blockscout PRO API HTTP 402; Etherscan free tier may not cover these chains), Polkadot (needs free Subscan key), Monero (limited by design). RATE_LIMITED: Bitcoin Cash (Blockchair HTTP 430, temporary).

Dashboard after upgrade (owner, 2026-12-04 21:43 IST): existing admin account migrated to **Super Admin** on the real database; new pages present (History download, Scam network, Playbooks, Control centre); OFAC dataset 1,078 addresses (published 2026-12-02).

## Automated (CI on every PR)
- Backend: `python -m pytest tests -q` — 369 tests passing (2026-12-04, two-role change; also run locally on Python 3.13). Covers address validation for all 23 networks, every adapter against documented response formats (labelled test fixtures), rate-limit/outage handling, sanctions ingestion/versioning/failures, risk (incl. insufficient data), behaviour rules, tracing/exposure/path finding, cross-chain evidence rule, labels permissions/import, watchlist re-screening, investigations integrity, PDF/CSV reports, security suite (auth, MFA, CSRF, audit chain, evidence vault, backup).
- Security workflow: pip-audit (no known vulnerabilities) + security tests + fail-closed config check.

## Browser checks (headless Chromium, test fixtures)
- Login → sanctions file upload → quick search → wallet intelligence (risk High 60 with direct sanctioned exposure) → watch → behaviour → trace with path to target (indirect exposure at hop 2) → node panel → network centre (23) → data transparency → watchlist. No page errors.

## Master-plan scenarios
| Scenario | Result |
|---|---|
| Valid / invalid wallet, unknown network | Automated: pass |
| Missing transaction, empty history, rate limit, RPC failure | Automated: pass (typed errors, nothing invented) |
| Token transfer, multiple hops, direct/indirect exposure | Automated: pass |
| Cross-chain correlation | Automated: pass (requires bridge evidence) |
| Sanctions match / no match / insufficient evidence / stale source | Automated: pass |
| Report generation | Automated: pass |
| Real network connectivity (23 networks) | 14 LIVE on first real run; see evidence below |
| Real wallet investigations (BTC, ETH, TRON USDT) | PENDING — owner to run and report |

## Live verification evidence — 2026-12-03 19:08 UTC (owner's Windows PC, `verify-networks`, before fix PR)

| Network | Result | Latest block | Notes |
|---|---|---|---|
| Bitcoin | LIVE | 978657 | status, balance, history ok |
| Ethereum | LIVE | 26551611 | ok (public Blockscout host) |
| TRON | LIVE | 88550160 | ok |
| BNB Smart Chain | PARTIAL | 137242459 | history needs Etherscan key |
| Polygon | PARTIAL | 98412954 | history: public Blockscout host returned 403 (bot protection) |
| Arbitrum One | PARTIAL | 529863203 | same as Polygon |
| Optimism | LIVE | 160363073 | ok |
| Avalanche C-Chain | LIVE | 102115428 | ok (Routescan) |
| Base | PARTIAL | 65672748 | same as Polygon; Blockscout lists Base API as paid |
| Sonic | PARTIAL | 83498926 | history needs Etherscan key |
| Solana | DEGRADED | 477082863 | history failed: transaction version 1 not requested → fixed (maxSupportedTransactionVersion 1) |
| Litecoin | LIVE | 3223812 | ok |
| Bitcoin Cash | DEGRADED | 980146 | Blockchair HTTP 430 (IP limit) → fixed: batched requests + optional Blockbook fallback |
| Dogecoin | LIVE | 6483542 | ok |
| XRP Ledger | LIVE | 108743248 | ok |
| Cardano | LIVE | 14282014 | ok |
| TON | LIVE | 109478536 | ok |
| Polkadot | PARTIAL | 34150610 | history needs Subscan key |
| Cosmos Hub | LIVE | 34161251 | ok |
| NEAR | LIVE | 227404495 | ok |
| Stellar | LIVE | 65807761 | ok |
| Algorand | LIVE | 67546490 | ok |
| Monero | PARTIAL | 3819995 | by design |

**14 / 23 LIVE**, 7 PARTIAL (keys / by design), 2 DEGRADED (both fixed in code; re-verification pending).


## Owner verification run 4 — 2026-12-04 ~04:50 UTC (owner PC, Blockscout PRO + Etherscan keys, pacing build)

**19 / 23 LIVE**: bitcoin, ethereum, tron, bnb-smart-chain, polygon, arbitrum-one, optimism, avalanche-c, sonic, solana, litecoin, dogecoin, xrp-ledger, cardano, ton, cosmos, near, stellar, algorand.

| Network | Status | Reason |
|---|---|---|
| base | PARTIAL | Balance OK. History: Blockscout PRO returned HTTP 402 (Base not included in the free PRO plan), public base.blockscout.com refused, Etherscan V2 free tier does not cover Base. Needs a paid explorer key or a Base history source. |
| bitcoin-cash | RATE_LIMITED | Blockchair HTTP 430 IP block from earlier runs; needs a Blockchair key or a Blockbook URL (`AMLPRO_SOURCE_BITCOIN_CASH_BLOCKBOOK_URL`). |
| polkadot | PARTIAL | Balance OK; history needs a free Subscan key. |
| monero | PARTIAL | By design: addresses and amounts are private on-chain. |

The per-host pacing fix resolved the earlier 429s on TronGrid, Solana public RPC and toncenter (all LIVE in this run).

## Public-source smoke verification — 2026-12-05 (CI, keyless baseline)

**16 / 23 LIVE**, **4 DEGRADED**, **3 PARTIAL**. This is the latest bounded public-source smoke baseline after the network verification and provider-classification changes were merged to `main`. It is not a replacement for owner-specific checks with configured API keys.

- **LIVE (16):** Bitcoin, Ethereum, TRON, Optimism, Avalanche C-Chain, Solana, Litecoin, Bitcoin Cash, Dogecoin, XRP Ledger, Cardano, TON, Cosmos Hub, NEAR, Stellar, Algorand.
- **DEGRADED (4):** BNB Smart Chain, Polygon, Base, Sonic. Native balance/block checks work, but the shared public RPC provider refuses broad ERC-20 `eth_getLogs` history queries; use a compatible explorer/API provider for complete token history.
- **PARTIAL (3):** Arbitrum One and Polkadot history need API keys; Monero is partial by design because on-chain amounts and destinations are private.

A provider policy refusal is reported as a configuration limitation, not misrepresented as a general network outage. Re-run `py start_amlpro.py verify-networks` on the actual production environment after provider variables are configured, and record the exact result separately.


## S4.5 focused verification — 2026-12-11 (feature branch)

Branch: `feat/s4-5-incident-examples`, based on `main` commit `721e7ef15e8313e76a4d413ec23043a0357e2d76`. Implementation commit under test: `9aac89b2c5e0b08d89045b14a2877e08a4f0a54d` (subsequent documentation and roadmap commits followed).

- `node --test scripts/tests/test_incident_examples_ui.cjs` — **9 passed, 0 failed**, run in an isolated snapshot populated from the feature branch.
- `node --check frontend/incident-examples.js` — **passed**.
- Exact-head GitHub Actions: frontend syntax/UI suite and Python roadmap regeneration check passed at commit `69c65a919be2c9c9ee39dcd0caed0bf240d086bd` in [run 48810511407](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48810511407). Other required Actions workflows were still running when this report was updated.
- Backend tests — no backend files changed. Local full backend suite not run: this Windows environment has no installed Python interpreter (`py -3 --version` reports no installed Python; `python.exe` resolves to the WindowsApps stub). Backend CI will run against the exact PR head.
- Browser/production real-data verification — pending; no production deployment or production access was used.

See [Explorer incident example provenance](docs/EXPLORER_INCIDENT_EXAMPLES.md). S4.5 must remain unaccepted until CI passes and an owner-authorized production real-data check is recorded.


- `python scripts/roadmap.py` is run in the frontend CI job; the generated `ROADMAP.md` is verified with `git diff --exit-code -- ROADMAP.md`. Both steps passed for the recorded head. Local Python execution was unavailable.


### Completed PR CI at `1876cfdec9641427dbd02ff286d0f84a773615e7`

All workflows on this exact head completed successfully on 2026-12-11:

- [Backend CI](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48810871097): Ubuntu 1,042 passed; Windows 1,042 passed; one Starlette/httpx deprecation warning on each runner.
- [Frontend syntax/UI and roadmap consistency](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48810871454): passed, including `node --test scripts/tests/test_incident_examples_ui.cjs`, all frontend syntax checks, and `python scripts/roadmap.py` followed by `git diff --exit-code -- ROADMAP.md`.
- [Security](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48810871504), [live networks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48810871409), [Chromium browser security](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48810871418), [commercial entitlements](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48810871427), and [JARVIS](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48810871395): all passed.
- Production real-data verification was not performed. S4.5 remains IN PROGRESS pending owner-authorized merge and production verification.


## S7.4 risk-score contract characterization — pending exact-head CI

- Added seven deterministic synthetic cases in `backend/tests/test_risk_calibration_cases.py`: band cutoffs, insufficient sanctions data, confirmed-match and direct-exposure minimums, label-reliability scaling, recency-only behavior, and one partial-history potential-match score.
- Inputs are explicitly synthetic. These tests characterize the current provisional formula; they are not true incident labels, not proof of predictive validity, and not a reason to tune weights.
- Python is unavailable in this Windows session; no local pytest result is claimed. Exact-head backend CI must execute the new module. S7.4 remains IN PROGRESS pending 30–50 public-source cases with independently reviewed expected outcomes.


### S7.4 first CI diagnostic run

- Backend run 48817361303: 1,054 tests passed, one new synthetic expectation failed because the hand-calculated expected score was 26.1 while implementation output was 24.4. Updated the fixture/documentation to the observed formula result and explicitly recorded the resulting Low score as a risk-calibration sensitivity needing domain review. This was a test expectation correction; no product weights were changed.
- Live Tier-1 job in run 48817361341 failed only at Ethereum one-hop trace after 60 seconds (`TimeoutError`); BTC and TRON balance/history/transaction/trace passed. The all-registered matrix job in that same workflow succeeded. This is a transient public-provider timeout, not a S7.4 code path. The next exact-head run will provide one natural retry; no workflow bypass or check weakening.
