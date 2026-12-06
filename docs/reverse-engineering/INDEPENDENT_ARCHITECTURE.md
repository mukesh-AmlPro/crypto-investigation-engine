# AMLPro Independent Architecture Direction

**Status:** Proposed target direction; not a declaration that every component is implemented.  
**Baseline:** Existing Python/FastAPI backend, vanilla JavaScript frontend, SQLite persistence and modular chain/intelligence packages.

## 1. Preserve the working foundation

Do not migrate frameworks or replace the current architecture as a prerequisite for feature work. The existing repository already has:
- a normalised chain adapter layer;
- intelligence and tracing modules;
- authentication and platform security modules;
- a functioning same-origin frontend;
- automated backend and security workflows.

New work should be incremental and backwards-compatible unless an evidenced defect requires a breaking change.

## 2. Target logical layers

1. **Provider adapters** — RPC, explorers and indexers, with timeouts, quotas, retries, source identity and health.
2. **Canonical chain data** — network, block, transaction, address, asset, transfer, fee and source metadata.
3. **Completeness and provenance** — pagination state, coverage windows, provider limitations, freshness and raw-source references.
4. **Investigation engine** — forward/backward tracing, path finding, multi-wallet comparison and transaction relationships.
5. **Intelligence layer** — sanctions, sourced labels, bridge registry, behaviour indicators and explainable risk.
6. **Graph and workspace** — graph state, timeline, notes, saved investigations, cases and collaboration.
7. **Evidence and reporting** — immutable source references, reproducible exports, evidence hashes and analyst decisions.
8. **Platform controls** — authentication, MFA, authorization, audit, quotas, monitoring and backup.

## 3. Canonical transfer record (target contract)

Each normalised transfer should preserve at least:
- network identifier;
- transaction hash and block reference;
- event/log or output index where applicable;
- timestamp and confirmation/finality state;
- from/to address;
- asset identifier, symbol and decimals where known;
- raw amount and normalized amount where safe;
- transfer type (native, token, internal, UTXO output, bridge event, etc.);
- source provider and retrieval time;
- completeness/coverage status;
- original provider reference or raw payload hash.

Never silently convert missing decimals, missing pagination or unavailable internal transfers into zero or complete history.

## 4. Tracing contract

Tracing should:
- state direction, hop count, time range, asset and amount filters;
- enforce maximum nodes, edges, provider calls and wall-clock budgets;
- deduplicate by network + transaction + transfer/event identity;
- preserve parallel transfers rather than collapsing distinct events;
- distinguish observed edges from inferred/heuristic relationships;
- return partial results with explicit reasons when a provider limit is reached;
- retain provenance for every edge and every path;
- avoid describing an address as a real-world person or entity without reliable attribution evidence.

## 5. Cross-chain contract

A cross-chain relationship is confirmed only when supported by documented bridge contract/event evidence or another independently verifiable mechanism. Amount/time similarity alone is a candidate correlation, not proof. Keep:
- source chain and transaction;
- bridge contract and event;
- destination chain and transaction;
- asset/token mapping;
- amount/fee conversion;
- confidence and evidence source;
- unresolved or failed correlation reason.

## 6. Risk and attribution contract

- Risk output must be explainable factor-by-factor.
- Unknown or incomplete data must not lower risk by default.
- Separate sanctions match, sourced label, behaviour signal and analyst conclusion.
- Show data freshness and coverage next to risk.
- Keep risk weights versioned and validate them on labelled cases.
- Never state that a risk score proves criminal activity.

## 7. Storage evolution

SQLite remains the current single-instance baseline. Before multi-instance or high-volume deployments, design a migration path to PostgreSQL with:
- explicit schema migrations;
- tenant/case isolation;
- transactional audit/evidence writes;
- indexed chain/time/address queries;
- backup/restore verification;
- concurrency and retention tests.

Do not introduce PostgreSQL merely to match a competitor's stack; introduce it when measured workload and deployment requirements justify it.

## 8. API and UI evolution

- Keep existing API contracts stable; version breaking changes.
- Preserve the current visual language and graph workflows.
- Keep data coverage, provider, freshness and uncertainty visible in UI and exports.
- Avoid adding frontend dependencies without security, bundle-size and maintenance review.
- Add browser regression coverage for every investigation workflow change.

## 9. Non-goals

- Holding funds, signing transactions or requesting seed phrases/private keys.
- Claiming certainty from probabilistic clustering or risk scores.
- Copying proprietary vendor code or bypassing protected interfaces.
- Presenting fixture data as live evidence.
