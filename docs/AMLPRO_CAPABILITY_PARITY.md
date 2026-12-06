# AMLPro — investigation capability parity matrix

Reference: capabilities that blockchain investigation products such as BlockSec Phalcon and
MetaSleuth publicly document (product pages and public docs only). AMLPro implements its own
independent equivalents. No proprietary code, private API, dataset, branding or design is used.

The status describes branch `amlpro/master-execution-status` (PR #147) plus the open feature PRs
named in the table:

- **COMPLETE** means implemented, connected to the dashboard and covered by automated tests.
- **PARTIAL** means part of the capability exists, and the gap column says what is missing.
- **MISSING** means not implemented.

Real-data verification means the scheduled and PR "AMLPro Live Network Smoke Checks"
workflow. It runs read-only checks against public sources.

| # | Reference capability | AMLPro equivalent (module / API) | Status | Verification evidence | Remaining gap |
|---|---|---|---|---|---|
| 1 | Wallet profiling and address intelligence | `intel/profile.py`, `GET /intel/wallet/{network}/{address}` (balance, tokens, history sample, labels, sanctions, behaviour, risk) | COMPLETE | `test_wallet_profile.py`, `test_intel.py`; live history on every LIVE network in the matrix | Profile quality depends on the network's free history source (see network matrix) |
| 2 | Labeling, attribution, entity clustering | `intel/labels.py` (labels with source, classification, confidence), `intel/clustering.py` (UTXO co-spend, seed-centred, explained) | PARTIAL | `test_intel_review.py`, `test_clustering.py` | No account-model clustering; no large public label dataset. Only official/documented packs (bridges) and user/tenant labels |
| 3 | Multi-hop fund-flow tracing | `intel/trace.py`, `POST /intel/trace` (forward/backward/both, ≤5 hops, address cap, asset/amount/date filters, exclusions, target path) | COMPLETE | `test_fund_flow.py`, `test_token_flow.py`; every edge carries its tx hash | Hop limit 5 and address cap are deliberate bounds for free sources |
| 4 | Cross-chain transaction correlation | `intel/crosschain.py`, `POST /intel/crosschain` | COMPLETE (PR #154) | `test_crosschain_evidence.py` (29 tests) | Requires the bridge contract to be in a label pack |
| 5 | Bridge deposit/withdrawal correlation | `label_packs/official_bridges.json` with entity, evidence/counter-evidence (PR #154) | PARTIAL | `test_crosschain_evidence.py` | Pack covers documented official bridges only; no bridge-event decoding per protocol |
| 6 | Token transfer and asset movement | EVM/TRON/Solana adapters normalise token transfers; trace and export carry them | COMPLETE | `test_token_flow.py`, `test_evm_adapter.py`, `test_tron_history.py` | Internal (contract-initiated) native transfers come only from trace-capable RPCs |
| 7 | Smart contract interaction analysis | `GET /intel/contract/...` (ABI via Blockscout), method ids on transactions, `GET /intel/tx/.../execution` call tracing (PR #153) | PARTIAL | `test_evm_execution.py` | Call tracing needs a debug-capable RPC, which most free endpoints do not offer |
| 8 | Token approval and allowance risk | `intel/approvals.py` (Approval/ApprovalForAll logs + live `allowance()` re-check) | COMPLETE (EVM) | `test_approvals.py` | EVM only; log scan depth limited by free RPC log limits |
| 9 | DeFi protocol interaction intelligence | Label category `defi` exists; behaviour notes | MISSING | — | Needs a documented DeFi router/pool label pack and decoding of swaps |
| 10 | Mixer / obfuscation indicators | Label category `mixer` + risk weight; behaviour indicators (peel/fan-out) | PARTIAL | `test_intel.py` (risk weights) | No sourced mixer contract pack shipped; indicators are heuristics, labelled as such |
| 11 | Scam and phishing address intelligence | Public scam reports (unverified until reviewed), `intel/scam_network.py` | PARTIAL | `test_public_site.py`, `test_scam_network.py` | No external phishing feed; reports are never used for risk until reviewed |
| 12 | Malicious contract / suspicious activity indicators | `intel/behaviour.py` (rule-based, evidence per rule), approvals to unlabelled spenders | PARTIAL | `test_assistant.py`, `test_approvals.py` | No bytecode/drainer signature analysis |
| 13 | Graph exploration and filtering | Flow canvas (frontend `flow.js`), filters, expand from node, PDF export `canvas_export.py` | COMPLETE | `test_canvas_export.py`, `test_fund_flow.py` | Very large graphs are capped (address cap) rather than paged |
| 14 | Real-time monitoring and alerts | `intel/monitoring.py` (watchlist rules, polling loop, alerts, case-from-alert) | COMPLETE (polling) | `test_monitoring.py` | Polling interval, not push; Safe multisig monitor is in a separate PR |
| 15 | Exposure and counterparty risk | `intel/risk.py` (explainable factors, methodology version), screening | COMPLETE | `test_intel.py`, `test_screening.py` | Exposure is limited to labelled counterparties within the traced hops |
| 16 | Sanctions address and transaction screening | `intel/sanctions.py` (OFAC SDN digital-currency addresses, versioned, change detection), `intel/screening.py` | COMPLETE | `test_screening.py`, sanctions tests | Blockchain addresses/transactions only (by design); one official list (OFAC) |
| 17 | Case management and evidence exports | `case_management.py`, `case_report.py`, `evidence_vault.py`, `intel/reports.py` (PDF/CSV/JSON + SHA-256) | COMPLETE | `test_case_management.py`, `test_case_report.py`, `test_evidence_vault.py` | — |
| 18 | Historical analysis and timeline | Paginated history per network, `history_export.py`, completeness checks (`completeness.py`) | COMPLETE | `test_history_export.py`, `test_completeness_playbooks.py`, `test_account_pagination.py` | Full history depth depends on the free source of each network |

## Network coverage under the free-by-default policy

There are 38 adapters in code:

- **Enabled by default: 35.** `AMLPRO_DISABLED_NETWORKS` defaults to `base,polkadot,monero`, and those three are listed with status DISABLED.
- **Added keyless EVM networks: 15.** Scroll, Celo, Mantle, zkSync Era, Unichain, Ink, Soneium, World Chain, Rootstock, Fuse, Metis, Flare, Manta Pacific, Boba and Shape. They were chosen by `scripts/candidate_networks_probe.py`. Each answered on a public RPC with the right chain id and returned real address history from a source that needs **no API key**: a public Blockscout instance or Routescan.
- **Probed but not added:**
  - Linea, opBNB, Cronos, Taiko, Berachain, Zora, Mode, Kava, Immutable zkEVM and Core have no keyless history source. They would be RPC-only.
  - Moonbeam, Blast, Lisk and Ethereum Classic had public RPCs that did not answer from CI.
  - Sei EVM and Aurora had no sample activity found.
  - Gnosis, Fraxtal and ApeChain worked only with a free key.
- **Existing networks that need a free key for full history:**
  - Polygon and Arbitrum One need a free Blockscout PRO key, because their public Blockscout hosts refuse CI IPs with 403.
  - BNB Smart Chain has no free history source. The Etherscan free tier excludes chain 56, and Blockscout and Routescan do not index it. BSC therefore stays PARTIAL: RPC, balance and transaction detail work, address history does not.

## Resilience implemented

- **Retries:** exponential backoff and `Retry-After` handling (`chains/base.py`).
- **Pacing:** per-host request pacing for free tiers.
- **Caching:** a TTL cache.
- **Circuit breaker:** per host, with `AMLPRO_BREAKER_THRESHOLD` and `AMLPRO_BREAKER_COOLDOWN_SECONDS`.
- **RPC failover:** EVM JSON-RPC fails over across free public endpoints (`EVM_FALLBACK_RPCS`). A JSON-RPC error is a real answer and is not retried elsewhere.
- **History source ordering:**
  - Blockscout PRO is no longer tried for chains it does not index.
  - This removed a false "complete, empty" history on BSC and Sonic.
  - A history source that fails is reported with a clear error, never as an empty result.
