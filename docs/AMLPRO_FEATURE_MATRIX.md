# AMLPro — feature and capability parity matrix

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
| 9 | DeFi protocol interaction intelligence | `intel/defi.py`: receipt decoding of 17 standard events (Uniswap V2/V3/V4 swaps, Balancer, Curve, Aave V3 supply/withdraw/borrow/repay/liquidation, flash loans, ERC-4626, WETH). Protocol named only for an official contract (183-entry pack copied from Uniswap docs, Aave address book, Balancer deployments, with source file per entry) or an on-chain verified factory; otherwise SIGNATURE ONLY. Dashboard: transaction view → "DeFi activity" | COMPLETE (core protocols) | `tests/test_defi.py` (11); live CI job 146053012609 on `3f056b9`: real recent transactions decoded on Ethereum, Arbitrum, Optimism, Polygon, Avalanche and Unichain (Ethereum: 5 OFFICIAL CONTRACT, 8 FACTORY VERIFIED, 8 SIGNATURE ONLY) | DEX aggregators, Curve/Compound address packs, wallet-level DeFi exposure summary |
| 10 | Mixer / obfuscation indicators | Label category `mixer` + risk weight; behaviour indicators (peel/fan-out) | PARTIAL | `test_intel.py` (risk weights) | No sourced mixer contract pack shipped; indicators are heuristics, labelled as such |
| 11 | Scam and phishing address intelligence | Public scam reports (unverified until reviewed), `intel/scam_network.py` | PARTIAL | `test_public_site.py`, `test_scam_network.py` | No external phishing feed; reports are never used for risk until reviewed |
| 12 | Malicious contract / suspicious activity indicators | `intel/behaviour.py` (rule-based, evidence per rule), approvals to unlabelled spenders | PARTIAL | `test_assistant.py`, `test_approvals.py` | No bytecode/drainer signature analysis |
| 13 | Graph exploration and filtering | Flow canvas (frontend `flow.js`), filters, expand from node, PDF export `canvas_export.py` | COMPLETE | `test_canvas_export.py`, `test_fund_flow.py` | Very large graphs are capped (address cap) rather than paged |
| 14 | Real-time monitoring and alerts | `intel/monitoring.py` (watchlist rules, polling loop, alerts, case-from-alert) | COMPLETE (polling) | `test_monitoring.py` | Polling interval, not push; Safe multisig monitor is in a separate PR |
| 15 | Exposure and counterparty risk | `intel/risk.py` (explainable factors, methodology version), screening | COMPLETE | `test_intel.py`, `test_screening.py` | Exposure is limited to labelled counterparties within the traced hops |
| 16 | Sanctions address and transaction screening | `intel/sanctions.py` (OFAC SDN digital-currency addresses, versioned, change detection), `intel/screening.py` | COMPLETE | `test_screening.py`, sanctions tests | Blockchain addresses/transactions only (by design); one official list (OFAC) |
| 17 | Case management and evidence exports | `case_management.py`, `case_report.py`, `evidence_vault.py`, `intel/reports.py` (PDF/CSV/JSON + SHA-256) | COMPLETE | `test_case_management.py`, `test_case_report.py`, `test_evidence_vault.py` | — |
| 18 | Historical analysis and timeline | Paginated history per network, `history_export.py`, completeness checks (`completeness.py`) | COMPLETE | `test_history_export.py`, `test_completeness_playbooks.py`, `test_account_pagination.py` | Full history depth depends on the free source of each network |

## Network coverage (free-by-default)

Live evidence comes from CI run 47630639608 at commit `0a17168`, "AMLPro Live Network Smoke Checks", matrix step. The **keyless** column has no API key at all. The **with free keys** column uses the owner's free Blockscout and Etherscan keys from GitHub secrets.

| Network | Family | Keyless | With free keys | Default | Notes |
|---|---|---|---|---|---|
| Bitcoin, Litecoin, Dogecoin, Bitcoin Cash | UTXO | LIVE | LIVE | enabled | Esplora / Blockchair-style public APIs |
| Ethereum, Optimism, Avalanche C-Chain | EVM | LIVE | LIVE | enabled | Public Blockscout / Routescan |
| Scroll, Celo, zkSync Era, Unichain, Ink, Soneium, World Chain, Rootstock, Fuse, Metis, Flare, Manta Pacific, Boba, Shape | EVM | LIVE | LIVE | enabled | Added this cycle. Keyless public Blockscout or Routescan |
| Mantle | EVM | LIVE | LIVE (page 2 not verified in keyed run) | enabled | Routescan keyless; pruned-RPC transactions read through Routescan's proxy |
| Polygon, Arbitrum One | EVM | PARTIAL | LIVE | enabled | Public Blockscout hosts return 403 to CI IPs; a free Blockscout PRO key makes them LIVE |
| Sonic | EVM | PARTIAL | LIVE (run at b50354e) / PARTIAL (run at 0a17168, Etherscan 3 req/s limit) | enabled | History needs the free Etherscan key |
| BNB Smart Chain | EVM | PARTIAL | PARTIAL | enabled | No free indexed history: the Etherscan free tier excludes chain 56. RPC, balance and transaction detail work |
| TRON, Solana, TON, NEAR, Algorand | Account | LIVE | LIVE | enabled | |
| XRP Ledger, Stellar | Ledger | LIVE | LIVE | enabled | |
| Cardano | UTXO | DEGRADED (latest) / LIVE (earlier) | LIVE | enabled | Koios occasionally misses a transaction |
| Cosmos Hub | Cosmos | LIVE | DEGRADED (latest) / LIVE (earlier) | enabled | Public REST intermittently unreachable |
| Aptos | Move | RATE_LIMITED | RATE_LIMITED | enabled | Anonymous indexer returns 429 to CI IPs. Falls back to node API (sent APT transfers only, marked incomplete) |
| Sui | Move | OFFLINE | OFFLINE | **DISABLED** | Public full nodes removed JSON-RPC; GraphQL/gRPC migration pending |
| Base | EVM | PARTIAL | PARTIAL | **DISABLED** (owner request) | Free history unavailable (Blockscout PRO 402, Etherscan paid tier) |
| Polkadot | Substrate | PARTIAL | PARTIAL | **DISABLED** (owner request) | Needs a Subscan key |
| Monero | Privacy | PARTIAL by design | — | **DISABLED** (owner request) | Address history impossible by design |

There are 40 adapters in code and 36 are enabled by default. The latest keyless matrix shows 30 of 37 LIVE, and the keyed matrix 32 of 37 LIVE; both runs predate disabling Sui. Results vary between runs because public providers rate-limit. Every run is kept as evidence and none is relabelled.

The candidate probe (`scripts/candidate_networks_probe.py`) tested 38 EVM chains. Networks not added:

- **No keyless history:** Linea, opBNB, Cronos, Taiko, Berachain, Zora, Mode, Kava, Immutable zkEVM, Core.
- **Unreachable RPC:** Moonbeam, Blast, Lisk, Ethereum Classic.
- **No sample found:** Sei EVM, Aurora.
- **Free key only:** Gnosis, Fraxtal, ApeChain.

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
