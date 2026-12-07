# AMLPro — test results log

Newest first. Only actual runs are recorded. Live checks are read-only and run against public sources from GitHub-hosted runners.

| Date | Commit | What ran | Result | Run / evidence |
|---|---|---|---|---|
| 2026-12-07 | `0b96de6` (PR #197) | Backend regression + focused gas profiler tests and all PR workflows | **702 passed**; backend, security, browser security, entitlements, frontend syntax and live network smoke successful | [backend 47694199730](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47694199730), [security 47694199763](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47694199763), [browser 47694199722](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47694199722), [frontend 47694199736](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47694199736), [entitlements 47694199753](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47694199753), [live matrix 47694199781](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47694199781) |
| 2026-12-06 | `3f056b9` (PR #158) | Live DeFi decoding on real recent transactions (read-only) | Ethereum 21 events (5 official, 8 factory-verified, 8 signature-only); Arbitrum, Optimism, Polygon, Avalanche and Unichain all attributed Uniswap/Aave from evidence | job 146053012609 |
| 2026-12-06 | `3f056b9` | CI + local `pytest` | all success; 592 passed | PR #158 checks |
| 2026-12-06 | `6a940f3` (main) | CI: Backend Tests / Security / Frontend Syntax / Entitlements | all success | main runs after the #155 merge |
| 2026-12-06 | `6a940f3` | Local `pytest` | 581 passed | local |
| 2026-12-06 | `2746714` | CI: Backend Tests / Security / Frontend Syntax | success / success / success | runs 47631467543, 47631467544, 47631467552 |
| 2026-12-06 | `2746714` | Live matrix, keyless (36 enabled) | **LIVE 30**, PARTIAL 5 (BSC, Polygon, Arbitrum, Sonic, Aptos), DEGRADED 1 (Cardano) | run 47631467540 |
| 2026-12-06 | `2746714` | Live matrix, owner free keys | **LIVE 34**, PARTIAL 2 (BSC: no free indexed history; Aptos: no real tx sample found) | run 47631467540 |
| 2026-12-06 | `2746714` | Local `pytest` (backend) | 421 passed | local |
| 2026-12-06 | `0a17168` | CI: Backend Tests / Security / Frontend Syntax | success / success / success | runs 47630639619, 47630639673, 47630639605 |
| 2026-12-06 | `0a17168` | Live matrix, keyless | LIVE 30, PARTIAL 4, DEGRADED 1 (Cardano), OFFLINE 1 (Sui), RATE_LIMITED 1 (Aptos), of 37 | run 47630639608 |
| 2026-12-06 | `0a17168` | Live matrix, owner free keys | LIVE 32, PARTIAL 2 (BSC, Sonic), DEGRADED 1 (Cosmos), OFFLINE 1 (Sui), RATE_LIMITED 1 (Aptos), of 37 | run 47630639608 |
| 2026-12-06 | `0a17168` | Local `pytest` | 420 passed | local |
| 2026-12-06 | `b4da30f` | Local `pytest` | 415 passed | local; CI run superseded by the next push (concurrency) |
| 2026-12-06 | `d18307a` | CI: 4 workflows | all success | run 47629865736 (smoke) and siblings |
| 2026-12-06 | `d18307a` | Live matrix, keyless | LIVE 27, PARTIAL 5, DEGRADED 3, of 35 | run 47629865736 |
| 2026-12-06 | `d18307a` | Live matrix, owner free keys | LIVE 26, PARTIAL 6, DEGRADED 3, of 35 | run 47629865736 |
| 2026-12-06 | `fed90ee` | Candidate probe, 38 EVM chains | KEYLESS 15, FREE KEY ONLY 4 | run 47629287274 |
| 2026-12-06 | `b50354e` | Live matrix, keyless / keyed (20 enabled) | 16/20 LIVE keyless; 19/20 LIVE keyed (BSC honestly PARTIAL) | run 47628331456 |
| 2026-12-06 | `b50354e` | Candidate probe v1, 16 chains | 5 addable (first, less strict probe) | run 47628331456 |
| 2026-12-06 | `e1718ee` | Live matrix, keyed (23) | 18 LIVE; BSC LIVE found **false** (0 transfers for an active sender), fixed in `b50354e` | run 47627538016 |
| 2026-12-06 | `ca75c6c` | Live matrix, keyed (23) | 19 LIVE / 4 PARTIAL | run 47627288529 |

## Regression guards added this cycle

| Test | Guards |
|---|---|
| `test_blockscout_pro_is_not_used_for_chains_it_does_not_index` | Prevents BSC/Sonic false-empty history |
| `test_disabled_networks_are_hidden_but_code_is_kept`, `test_disabled_networks_are_listed_as_disabled` | DISABLED networks stay hidden but are listed honestly |
| `test_keyless_evm_networks_need_no_api_key` | The 15 added networks need no key |
| `test_evm_rpc_fails_over_to_next_free_endpoint` | Free RPC failover |
| `test_circuit_breaker_skips_a_failing_host` | Circuit breaker |
| `test_pruned_rpc_transaction_falls_back_to_keyless_explorer`, `test_pruned_rpc_transaction_uses_routescan_proxy` | No false "not found" |
| `tests/test_move_chains.py` (6 tests) | Sui/Aptos parsing, counterparty pairing never guessed, Aptos node fallback |

## 2026-12-06 15:30 UTC — UI sweep after the 3D home page (PRs #175–#178)

`scripts/ui_sweep.js` on a fresh local database: signed in with MFA, all dashboard sections at 1366 and 390 px. Findings: 1 (the expected pre-login `GET /auth/me` 401). Home page Playwright (SwiftShader WebGL) at 1440 and 390 px: fund-flow canvas mounts, inspector opens, format pills detect TRON, no console errors, no horizontal overflow. Backend: full pytest suite passes.
