# AMLPro Advanced Investigation Capability Plan

Status: engineering plan; this document does not claim the listed capabilities are implemented.

## Product boundary

AMLPro independently implements blockchain investigation, transaction forensics, and blockchain monitoring. Trace.ai, Phalcon Explorer, and Phalcon monitoring are capability-research references only. AMLPro is not affiliated with or endorsed by those vendors.

The public homepage remains `frontend/home.html`. Authenticated investigator tools remain in `frontend/index.html` and the FastAPI backend. Sanctions screening is limited to blockchain addresses and transactions. AMLPro Academy is out of scope.

## Existing foundations verified in the repository

- `POST /api/v1/intel/trace`: bounded multi-hop address-level tracing with source metadata, sanctions/label enrichment, path-to-target, and explicit coverage limitations.
- `POST /api/v1/intel/crosschain`: cross-chain correlation requiring documented bridge-label evidence; amount/time similarity alone is insufficient.
- `GET /api/v1/intel/tx/{network}/{tx_hash}/execution`: optional EVM `debug_traceTransaction` callTracer, bounded to depth 8 and 200 calls, with native-value movements and provider limitations.
- `backend/app/intel/monitoring.py`: watchlist-based polling and alert lifecycle. Current implementation is polling, not real-time; it checks a recent history page (about 50 transfers) and may miss activity between polls.
- `GET /api/v1/intel/tx/{network}/{tx_hash}`: normalized transaction detail with transfer parties, sanctions and label context.

These existing endpoints must be preserved and extended, not replaced by a new parallel stack.

## Workstream 1 — Evidence-led investigation assistant

### Intended workflow
1. Analyst starts from an address, transaction hash, or incident narrative.
2. Resolve network and validate identifiers using existing chain adapters.
3. Ask only for missing facts that materially affect scope (network, time window, known victim/source, target).
4. Invoke existing wallet profile, transaction, trace, cross-chain, sanctions, label, case, and report services as applicable.
5. Generate a structured brief from returned evidence only.

### Required output contract
- Incident question and analyst-provided assumptions.
- Observed facts with chain, transaction/address reference, provider/source, retrieval time, and links to supporting evidence.
- Trace graph/path and explicit hop/coverage boundaries.
- Provider labels and sanctions classifications separated from heuristic findings.
- Hypotheses marked as hypotheses, with confidence rationale and counter-evidence.
- Missing evidence, unsupported chains/providers, and next investigative steps.
- Case/report reference and audit trail for assistant actions.

### Safety and correctness
- No model-generated wallet ownership attribution without authoritative evidence.
- No fabricated entities, transactions, sanctions matches, or bridge links.
- No silent conversion of incomplete history into a complete trace.
- Analyst approval before adding evidence to a case, sharing a report, or invoking any external response integration.
- AI provider integration must be optional, configured server-side, permissioned, rate-limited, and covered by data-retention/privacy controls. A rules-based fallback must be labelled as such, not marketed as generative AI.

## Workstream 2 — Transaction execution forensics

### Required capabilities
- Canonical transaction overview: block, timestamp, status, sender/recipient, value, fee/gas, logs and transfer events.
- Execution call tree with parent/child frame, depth, call type, participants, gas, method selector, revert/error information.
- Internal native-value movements correlated with the execution frames.
- Receipt-log token movements and balance deltas, with event provenance and token-decoding confidence.
- State/storage diff only when the configured node/provider exposes a trustworthy trace method.
- Gas profile at call/frame granularity where provider data supports it; opcode-level analysis only where explicitly supported.
- Read-only simulation/replay only with explicit chain, block/state context and provider capability; simulation output must never be represented as canonical chain state.
- Verified-source view only where explorer verification metadata and ABI/source provenance are present.

### Provider capability model
Expose per-chain flags such as transaction receipt, logs, call trace, state diff, simulation, verified source, and history completeness. Unsupported methods must return a typed not-supported response. Do not infer support from chain family alone.

## Workstream 3 — Blockchain monitoring operations

### Required capabilities
- Watch supported addresses and, where adapters support it, contracts/tokens and transaction patterns.
- Configurable direction, assets, thresholds, sanctions exposure, high-risk counterparty, new counterparty, and unusual interaction rules.
- Event freshness fields: chain event time, provider retrieval time, ingestion/check time, and last successful poll.
- Deduplication/idempotency, grouping, severity, assignment, acknowledgement, resolution, notes, suppression windows, and case escalation.
- Alert evidence includes exact triggering transaction, matched rule, affected address, source, provider coverage, and confidence.
- Health and lag monitoring for each chain/provider; stale or failed sources must be visible.
- Response actions are disabled by default and require separately configured integrations, least-privilege permissions, and human approval.

### Truthful service-level language
The current monitor is periodic polling, not real-time streaming. Do not advertise real-time monitoring until a subscription/streaming ingestion path, reconnect/replay semantics, delivery guarantees, and measured latency tests exist. The current recent-history page limitation must remain visible until pagination/cursor checkpointing is implemented and tested.

## Workstream 4 — Intellectual property, licensing, and provenance

- Use third-party products only to understand broad user problems and capability categories.
- Do not copy source code, private APIs, page layouts, text, product names/branding, logos, icons, illustrations, screenshots, proprietary datasets, or sample reports.
- Create original AMLPro information architecture, interaction design, copy, source code, and tests.
- Maintain a provider/dependency register: name, endpoint/package, purpose, terms/licence URL, attribution requirement, redistribution restrictions, data retention, and approval date.
- Review API terms and SDK/data licences before integration. No gated scraping, credential sharing, or access-control bypass.
- Keep synthetic fixtures internally authored; label test/simulated data and never display it as live production intelligence.
- Run dependency and licence scans and conduct an IP review before release.

## Delivery gates

1. **Discovery:** route/API inventory, provider capability matrix, data contracts, threat model, and licence register.
2. **Backend:** typed schemas, authorization, tenant isolation, audit events, bounded work, idempotency, provider timeouts, and error/coverage semantics.
3. **Frontend:** original AMLPro workflows, accessible states, loading/empty/error/partial-data states, no inert controls.
4. **Tests:** unit tests for normalization/rules, API authorization tests, fixture-driven end-to-end workflows, browser regression, and provider contract tests.
5. **Release:** all CI checks green, no critical security findings, verified deployment, smoke tests, and operator documentation.

A workstream is complete only when its end-to-end acceptance tests pass and supported/unsupported provider capabilities are documented.