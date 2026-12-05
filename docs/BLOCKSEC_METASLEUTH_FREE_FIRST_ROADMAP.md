# BlockSec / MetaSleuth-Inspired Free-First Feature Roadmap

**Product:** AMLPro Trace  
**Scope:** Read-only, evidence-led, multi-chain blockchain investigation.  
**Priority:** Maximise useful capabilities using free, open-source, self-hostable, or no-key public sources. Paid APIs must remain optional adapters, never hidden dependencies.

This is a product/engineering roadmap, not a claim that every item below is already implemented. Current implementation status remains governed by `PROJECT_STATUS.md`, `NETWORK_COVERAGE.md`, and live verification.

## Product boundaries

- No AMLPro Academy.
- Sanctions screening is limited to **blockchain addresses and transactions**. Do not expand into identity, customer, PEP, KYC/KYB, or fiat screening.
- No custody, signing, private-key/seed-phrase collection, or transaction broadcasting.
- Do not copy proprietary code, datasets, labels, or UI assets from BlockSec/MetaSleuth. Implement independent functionality from public chain data and properly licensed sources.
- No fabricated labels, coverage, USD values, risk scores, or "real-time" claims. Show provenance, freshness, pagination limits, and missing-data warnings.
- Preserve the current two-role security model, case isolation, MFA, audit trail, and existing APIs.

## Existing baseline (avoid duplicate implementation)

According to the current project status and handover, AMLPro already has code for:
- 23 network adapters, with actual live availability varying by provider and network.
- Wallet profiles, transaction investigations, forward/backward/bidirectional tracing (1–5 hops), filters, path finding, and an interactive graph.
- Address intelligence with provenance and review workflow; OFAC address-list ingestion; address/transaction screening.
- EVM token approvals/Permit2 analysis, behavioural indicators, scam-network comparisons, bridge-evidence-based cross-chain correlation.
- Watchlists and polling alerts, investigation assistant/playbooks, saved workspaces, cases, evidence vault, reports, sharing, exports, and enterprise controls.

These need continued live-data validation; a feature marked complete in code is not automatically verified against every chain/provider.

## Feature parity backlog

| Priority | Capability | Expected AMLPro behaviour | Free-first implementation path | Acceptance evidence |
|---|---|---|---|---|
| P0 | Investigation graph parity | Multi-hop graph; expand inbound/outbound; path highlighting; merge/split; timeline; filters by asset, amount, time, direction and counterparty; graph notes and saved layouts | Existing graph + normalized transfer/event records; client-side graph layout | Browser tests for expand/collapse, deterministic paths, filters, save/import/export |
| P0 | Cross-chain bridge tracing | Detect bridge deposits/withdrawals and link legs only when bridge contract, event, message ID, amount/asset and time provide defensible evidence | Public bridge registries and verified contract events; curated, versioned bridge metadata | Every link includes bridge, source/destination tx, evidence fields, confidence and unresolved gaps |
| P0 | Data coverage & provenance | Per-chain/provider coverage, block range, last successful sync, rate-limit status, truncation, source and timestamp | Existing data transparency centre; adapter metadata | No partial result presented as complete; provider failures are visible |
| P1 | Transaction execution trace | EVM call tree, internal calls, logs, decoded events, calldata, return/revert reason, trace filtering | RPC methods such as `debug_traceTransaction` / `trace_transaction` where supported; optional self-hosted Erigon/Nethermind/Anvil | Capability-detected per provider; unsupported trace shown explicitly |
| P1 | Transaction asset impact | Native/token/NFT balance deltas, fee breakdown, token movements, approvals/permit changes, affected addresses | Existing receipt/log parsing and approval module; local replay only where needed | Reconcile decoded transfers and balances; label inferred vs node-reported values |
| P1 | Gas profiler | Gas used by call/frame, effective gas price, fee breakdown, expensive call identification | Receipt + trace data; no paid service required when RPC exposes traces | Trace-derived totals reconcile with receipt; unsupported networks marked |
| P1 | Contract interaction inspector | Verified source/ABI when available, method selector, decoded inputs/outputs/events, proxy implementation and contract creation details | Blockscout / Sourcify metadata and public RPC; cache with provenance | Unknown ABI never guessed; proxy resolution includes source |
| P1 | Transaction simulator / debugger | Replay a transaction at historical block context, inspect call frames and state/balance changes, optionally change call inputs in a sandbox | Optional local Anvil/Hardhat fork or compatible archive/debug RPC; simulation is read-only and never broadcasts | Deterministic fixture tests; clear state/block context; never imply simulation equals execution |
| P1 | Address/entity clustering | Group addresses only on explainable heuristics (common control, service deposit patterns, shared tags) and analyst-confirmed links | User-curated labels, public datasets with compatible licences, deterministic heuristics | Every cluster edge has method, evidence, confidence, reviewer and undo |
| P1 | Address labels and attribution | Exchange, bridge, mixer, scam, exploit, phishing, service, protocol, personal wallet, unknown; source and last-reviewed timestamp | Open datasets, public incident disclosures, user submissions with moderation | No unsupported real-world identity claims; label source and licence recorded |
| P1 | Token/NFT intelligence | Token metadata, holders where source supports it, transfer history, NFT transfers, mint/burn, suspicious token warnings | Public RPC, Blockscout, open indexers; cache and rate-limit | Chain-specific coverage matrix and exact data source |
| P2 | Mempool / pending activity | Pending transaction observation and optional address watch alerts | Public mempool feeds where available (e.g. Bitcoin Esplora-compatible services); optional node | Explicitly best-effort; never imply global mempool visibility |
| P2 | Advanced monitoring | Configurable inbound/outbound, amount, counterparty, contract, bridge, risk-signal and sanctions-match rules | Existing polling worker; user-run node/webhook integrations where available | Polling interval, lag and missed windows visible; no false real-time label |
| P2 | Incident / scam intelligence library | Searchable public incident transactions, attack patterns, root-cause tags, victim/payout graph references | Public post-mortems and open incident datasets; citations and licence | Every record links to public evidence; community/test records clearly labelled |
| P2 | Collaborative investigations | Shared graph annotations, analyst comments, immutable snapshots, review history and evidence exports | Existing secure sharing/cases; extend with per-object permissions | Tenant isolation, expiry/revocation, audit events and read-only external access |
| P2 | Investigation quality controls | Alternative hypotheses, confidence, missing evidence, false-positive cautions, analyst decision log | Rule-based explainable checks; AI optional, never required | Each conclusion links to source transactions and limitations |
| P3 | Market context (optional) | Historical token price context for transaction-time estimates | Only free/licensed market data with clear source and gaps | No USD valuation unless timestamped price source exists |
| P3 | Self-hosted data indexer | Optional local indexer/cache for deeper history and less reliance on public rate limits | Open-source node/indexer stack; operator opt-in | Document disk/CPU/network cost and sync height; public RPC remains fallback |

## Free-first data-source strategy

Use adapters so a provider can be replaced without changing investigation logic. Check current terms, quotas, attribution, and rate limits before enabling a source.

- **EVM:** public JSON-RPC for blocks, receipts, logs and balances; Blockscout APIs/explorer instances; Sourcify verified metadata. Trace/debug methods depend on the node/provider and are not guaranteed on public RPC.
- **Bitcoin and UTXO networks:** Esplora-compatible APIs (including self-hosted Esplora); public mempool.space endpoints subject to fair-use limits.
- **TRON:** public TRONGrid endpoints with documented quotas; optional self-hosted/full-node provider.
- **Solana:** public Solana RPC for supported standard methods; enhanced history/indexing is provider-dependent and often rate-limited.
- **Other chains:** use the network's official/public RPC and open explorer/indexer APIs where available. Never mark a chain fully supported merely because latest-block RPC works.
- **Local replay:** Anvil/Hardhat or a compatible local node for EVM simulation; this is optional and resource-intensive.

A free tier is not the same as unlimited, archival, indexed, or production-grade access. Paid provider keys may improve history depth, throughput, or trace support, but core UI and data models must work without them and clearly disclose reduced coverage.

## Technical implementation rules

1. Extend the existing adapter/capability registry; do not create a second chain-data architecture.
2. Add capability flags per chain/provider: history, token transfers, NFT events, traces, debug, archive state, mempool, bridge metadata.
3. Normalize source records into stable models while retaining raw source references and block/transaction identifiers.
4. Cache immutable chain data; apply bounded concurrency, backoff, per-provider quotas and request timeouts.
5. Make every trace edge explainable: transaction hash, block, asset, amount, direction, timestamp, source, and bridge evidence if cross-chain.
6. Distinguish observed facts, decoded facts, heuristics, analyst labels and hypotheses in both API and UI.
7. Never equate missing data or no sanctions match with low risk or safe.
8. Add tests for reorgs, duplicate events, pagination gaps, rate limits, provider outages, token decimals, bridge false matches and unsupported RPC methods.
9. Keep secrets server-side and encrypted; never expose provider keys to frontend code.
10. Do not start long unbounded test/history jobs. Use per-test and overall timeouts, bounded fixtures, and report skipped live tests separately.

## Implementation progress (2026-12-05)

The following implementation pull requests were created against `main`. All remain open draft PRs and none is merged or deployed. A green CI result validates the fixture/unit/security checks described by that PR; it does not replace live-network or browser verification.

| PR | Milestone | Current CI state | Boundary / remaining verification |
|---|---|---|---|
| [#65](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/65) | Standardize network health status labels | Backend + security checks green | Live network reachability still needs deployment-side verification |
| [#66](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/66) | Trace provenance and per-address coverage | Backend + security checks green | Browser presentation is covered separately by #68 |
| [#67](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/67) | Evidence-led cross-chain correlation | Backend + security checks green | High confidence requires explicit matching bridge message IDs; many providers do not expose them |
| [#68](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/68) | Graph coverage/provenance UI + frontend syntax CI | Backend, security and Node syntax checks green | Interactive browser QA remains pending |
| [#69](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/69) | Optional EVM execution traces | Backend + security checks green | Public RPC trace methods are often disabled; live provider capability remains unverified |
| [#70](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/70) | ERC-721/ERC-1155 transaction receipt decoding | Backend + security checks green | Receipt-level only; not full NFT history or metadata indexing |
| [#71](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/71) | ERC-721/ERC-1155 partial RPC history fallback | Backend + security checks green | Bounded partial RPC logs; not complete NFT coverage |
| [#72](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/72) | Blockscout verified ABI inspector + Keccak method selectors | Backend + security checks green | Browser/provider verification remains pending |
| [#73](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/73) | Transaction inspector UI for ABI, execution traces, simulation and asset impact | Backend, security and Node syntax checks green | Browser QA and dependencies on #69/#72/#74 APIs remain |
| [#74](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/74) | Bounded read-only EVM simulator + transfer-derived asset impact | Backend + security checks green | Live provider-specific simulation and browser QA remain; deltas are not balance snapshots |
| [#75](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/75) | Point-in-time Esplora mempool snapshots | Backend + security checks green | Bitcoin/Litecoin Esplora only; not a real-time feed or exhaustive mempool index |
| [#76](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/76) | Manual wallet UI for pending Esplora snapshots | Frontend JavaScript syntax CI green | Depends on #75; no background polling or real-time claim |
| [#77](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/77) | Opt-in pending mempool alerts in existing watchlist monitoring | Backend 375 passed; security, dependency audit and frontend syntax green | Depends on #75; polling only; off by default; Bitcoin/Litecoin only |
| [#78](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/78) | Evidence-led UTXO co-spend clustering + wallet UI | Backend, security/dependency and frontend syntax checks green | One-hop low-confidence heuristic; confirmed transactions only; browser/live provider verification pending |
| [#79](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/79) | Bounded EVM execution call tracing | Backend, security and frontend syntax checks green | Requires provider `debug_traceTransaction`; live RPC/browser verification pending |
| [#80](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/80) | Transaction-scoped native balance deltas via `prestateTracer` diff mode | Backend, security and dependency audit green | Depends on #79; provider support required; L2 data fees may be additional |
| [#81](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/81) | Strict ERC-20 receipt token-flow decoding and coverage UI | Backend, security and dependency checks green on latest head | Depends on #80; ERC-20 only; NFT decoding and live provider/browser verification remain separate |
| [#82](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/82) | EVM contract bytecode identity, EIP-1967/EIP-1167 proxy evidence and contract inspection UI | Backend tests and security checks green after fixing storage-slot test fixture | Depends on #81; common proxy patterns only; latest-state RPC evidence; live provider/browser verification pending |
| [#83](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/83) | ERC-721 and ERC-1155 receipt movement decoding and transaction UI | Backend tests, security checks and frontend syntax green | Depends on #82; bounded receipt evidence only; ERC-1155 IDs are not automatically NFTs; live provider/browser verification pending |
| [#84](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/84) | EVM Approval and ApprovalForAll event evidence with sanctions-aware counterparties | Backend tests, security checks and dependency audit green | Depends on #83; event history only, not current allowance state; shared event signatures remain standard-ambiguous; live provider/browser verification pending |
| [#85](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/85) | Uniswap V2/V3-compatible DEX swap event evidence, raw amounts and sanctions-aware parties | Backend tests (418) and security/dependency checks green after signed-int24 fix | Depends on #84; event-shape compatibility only; no token metadata, prices or USD values; live provider/browser verification pending |
| [#86](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/86) | EVM call-frame gas profiler and receipt-level transaction fee evidence | Backend tests (418), security checks and dependency audit green | Depends on #85; provider-reported frame gas may overlap; receipt fee requires effectiveGasPrice; live provider/browser verification pending |
| [#87](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/87) | DEX pool token0/token1 resolution and transaction-block decimals normalization | Backend tests (421), security checks and dependency audit green | Depends on #86; max five pools; raw amounts retained; archive RPC may be required; live provider/browser verification pending |
| [#88](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/88) | Aave V3-compatible supply, withdraw, borrow, repay and liquidation event evidence | Backend tests and security/dependency checks green | Depends on #87; event ABI compatibility only, raw amounts, no current debt/health-factor inference; live provider/browser verification pending |
| [#89](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/89) | Transaction-block reserve decimals and normalized lending/liquidation amounts | Backend tests (433), dedicated frontend syntax, security checks and dependency audit green | Depends on #88; raw amounts preserved; max five reserve assets; archive RPC may be required; live provider/browser verification pending |
| [#90](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/90) | Compound V3-compatible supply, collateral, withdraw and liquidation event evidence | Backend tests (441), dedicated frontend syntax, security checks and dependency audit green | Depends on #89; event ABI compatibility only; no base asset guessing or USD inference; live provider/browser verification pending |
| [#91](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/91) | Compound Comet baseToken() and transaction-block decimals resolution | Backend tests (442), dedicated frontend syntax, security checks and dependency audit green | Depends on #90; read-only getter only; raw values preserved when historical RPC state unavailable; live provider/browser verification pending |
| [#92](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/92) | Cross-chain NFT movement candidates and protocol-event bridge-party coverage | Backend tests (444), dedicated frontend syntax, security checks and dependency audit green | Depends on #91; candidate-only NFT matching never raises confidence; no verified collection mapping or message-ID inference; live provider/browser verification pending |
| [#93](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/93) | Authenticated latest-state read-only EVM transaction simulation and gas estimate | Backend tests (454), dedicated frontend syntax, security checks and dependency audit green | Depends on #92; not historical replay; no state persistence/signing/broadcast; live RPC/browser verification pending |
| [#94](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/94) | Optional latest-state debug_traceCall with bounded frames and native-value movements | Backend tests (454), dedicated frontend syntax, security checks and dependency audit green | Depends on #93; provider-specific, max depth 8 / 200 frames; raw calldata/return data hidden; live RPC/browser verification pending |
| [#95](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/95) | Opt-in advanced EVM provider capability health checks | Backend tests (456), dedicated frontend syntax, security checks and dependency audit green | Depends on #94; optional advanced RPC methods are reported separately from base LIVE status; target-environment live verification required |
| [#96](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/96) | Unified EVM transaction evidence index for native/ERC-20/NFT movements, approvals, DEX and lending events | Backend tests, security/dependency checks and frontend syntax green | Depends on #94; event classes remain distinct to prevent double-counting; execution traces remain separate; live RPC/browser verification pending |
| [#97](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/97) | Bounded ERC-721/ERC-1155 wallet history fallback through EVM RPC with per-page coverage | Backend tests, security/dependency checks and frontend syntax green | Depends on #96; recent-block partial history only; native transfers and unscanned blocks excluded; live RPC/browser verification pending |
| [#98](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/98) | Hyperlane DispatchId/ProcessId exact-message bridge correlation with independently sourced mailbox labels | Backend tests, security/dependency checks and frontend syntax green | Depends on #96; exact IDs plus verified mailbox labels required; candidate-only NFT logic retained; live cross-chain verification pending |
| [#99](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/99) | ERC-4626-compatible vault deposit/withdraw event evidence, sanctions-aware parties and unified protocol index | Backend tests, security/dependency checks and frontend syntax green | Depends on #97; raw asset/share units remain separate; event ABI compatibility is not vault authentication; live RPC/browser verification pending |
| [#100](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/100) | ERC-4626 underlying asset and share-decimals resolution at transaction block | Backend tests, security/dependency checks and frontend syntax green | Depends on #99; max five vaults; raw values preserved; archive RPC may be required; live provider/browser verification pending |
| [#101](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/101) | ERC-4626 deposit/withdraw events in EVM wallet RPC history with participant screening | Backend tests, security/dependency checks and frontend syntax green | Depends on #100; recent-block partial history only; raw assets/shares separate; custom vault events excluded; live RPC/browser verification pending |
| [#102](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/102) | DEX Swap and Aave/Compound lending event history in EVM wallet profiles | Backend tests, security/dependency checks and frontend syntax green | Depends on #101; indexed parties only; Aave Supply/Borrow non-indexed user limitation documented; raw units separate; live RPC/browser verification pending |
| [#103](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/103) | Searchable analyst-reviewed incident intelligence from accepted community reports | Backend, security/dependency and frontend syntax checks green | Depends on #102; only Super Admin-accepted reports; no reporter PII/narrative/claimed loss exposed; evidence links require analyst review |
| [#104](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/104) | Uniswap V4 singleton PoolManager swap evidence with opaque pool IDs and signed raw deltas | Backend tests and security/dependency checks green | Depends on #103; event-shape compatibility only; no inferred recipient/currencies/valuation; live RPC/browser verification pending |
| [#105](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/105) | Uniswap V4 liquidity position modification evidence with tick ranges, raw liquidity deltas and unified evidence index | Backend tests (478), frontend syntax, security checks and dependency audit green on latest head | Depends on #104; sender is not position owner; liquidity delta is not token amount or valuation; live RPC/browser verification pending |
| [#106](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/106) | Uniswap V4 pool initialization, sorted currency addresses, hook/initial state evidence and same-receipt swap currency linkage | Backend tests (484), frontend syntax, security checks and dependency audit green | Depends on #105; pool ID opaque; zero currency denotes native currency; initial price is not live quote; no inferred sender or valuation |
| [#107](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/107) | Bounded authenticated Uniswap V4 pool history by PoolManager and pool ID with sanctions/labels and audit | Backend tests (488), frontend syntax, security checks and dependency audit green | Depends on #106; 2,000-block range / 500-log cap; provider history may be partial; no current LP ownership or valuation inference |
| [#108](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/108) | Balancer V2 Vault Swap event decoding with pool IDs, token addresses and raw amounts | Backend tests and security checks green | Depends on #107; Vault is not pool contract; sender/recipient absent from event; no decimals or valuation inference |
| [#110](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/110) | Balancer V2 PoolBalanceChanged and PoolBalanceManaged liquidity evidence | Backend tests (498 passed), security checks and dependency audit green | Depends on #108; raw signed deltas; no LP-share ownership, current pool balance or valuation inference; live RPC/browser verification pending |
| [#111](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/111) | Balancer V2 swap and liquidity events in bounded EVM wallet history | Backend tests, frontend syntax, security checks and dependency audit green | Depends on #110; indexed topics only; PoolBalanceChanged token-only wallet matches unavailable; partial history and live provider/browser verification pending |
| [#112](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/112) | Bounded Balancer V2 pool history with swap, liquidity and token registry events | Backend tests, frontend syntax, security checks and dependency audit green | Depends on #111; 2,000-block / 500-log cap; event-shape evidence only; live RPC/browser verification pending |



## Delivery sequence

1. **Verify baseline:** pull latest main, run bounded unit tests, inspect CI, run live network verification, reconcile documentation.
2. **P0 hardening:** fix adapter coverage/provenance and bridge evidence before adding more visual features.
3. **P1 transaction depth:** call traces, balance deltas, gas profiler, contract decoding, then local simulation/debugger.
4. **P1 intelligence depth:** labels/cluster evidence and token/NFT coverage.
5. **P2 monitoring and incident library:** enhance existing polling alerts and add cited incident records.
6. **P3 optional infrastructure:** self-hosted indexer and market context only after cost/operational analysis.

## Definition of done

A capability is not complete until:
- API and UI are implemented, with authorization enforced server-side.
- Unit, integration and browser tests pass within bounded timeouts.
- At least one real transaction/address is verified per supported network capability.
- Data source, coverage, last-updated time and limitations are visible.
- Documentation and changelog are updated.
- No paid dependency is required for the free baseline.
- No regression in MFA, role separation, case isolation, audit integrity or evidence security.

| [#113](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/113) | Hyperlane exact message-ID evidence and bridge-label-gated cross-chain correlation | Backend tests, security/dependency checks and frontend syntax green | Depends on #112; only Hyperlane DispatchId/ProcessId exact correlation; Circle CCTP V2 labels are attribution-only; independently verified sourced labels required; live RPC/browser verification pending |

| [#114](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/114) | Conservative wallet-history completeness and per-page provenance aggregation | Backend tests, security/dependency checks and frontend syntax green | Depends on #113; any incomplete page, provider error or remaining cursor keeps combined history partial |
