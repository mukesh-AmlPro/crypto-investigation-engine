# AMLPro Advanced Investigation Capability Plan

Status: engineering plan; this document does not claim the listed capabilities are implemented.

## Product boundary

AMLPro independently implements blockchain investigation, transaction forensics, and blockchain monitoring. Trace.ai, Phalcon Explorer, Phalcon Monitor, MetaSuites, and MetaSleuth are capability-research references only. AMLPro is not affiliated with or endorsed by those vendors.

The public homepage remains `frontend/home.html`. Authenticated investigator tools remain in `frontend/index.html` and the FastAPI backend. Sanctions screening is limited to blockchain addresses and transactions. AMLPro Academy is out of scope.

## Legal research and clean-room implementation

- Research only public product pages, public documentation, public demonstrations, public standards, and lawfully accessible interfaces.
- Derive requirements at the level of user problems and general capabilities; independently design AMLPro workflows, data models, source code, UI, copy, icons, and tests.
- Do not copy vendor source code, proprietary/private APIs, UI layouts, product text, branding, logos, icons, illustrations, screenshots, proprietary datasets, or sample reports.
- Do not bypass authentication, paywalls, rate limits, technical controls, or contractual restrictions; do not use stolen credentials or scrape gated/private content.
- Before using any third-party API, SDK, package, label feed, or dataset, review its licence/terms, permitted use, attribution, redistribution, privacy, retention, and commercial-use restrictions.
- Maintain a provider/dependency register with source URL, version/date reviewed, licence/terms, intended use, restrictions, attribution, retention, and approval.
- Prefer independently authored synthetic fixtures for tests; mark simulated/test data clearly and never present it as live intelligence.
- A feature inspired by a public capability is not a claim of feature parity. Each AMLPro implementation needs its own acceptance criteria and evidence.

## Capability research inventory

### Trace.ai — evidence-led incident investigation

Publicly described capabilities to evaluate:
- Start an investigation from a wallet address, transaction hash, or incident narrative.
- Follow on-chain fund flows and identify key destinations across supported chains.
- Ask targeted follow-up questions to fill material investigation gaps.
- Produce a structured investigation report with fund-flow evidence, entity/label context, incident summary, and recommended next steps.

AMLPro requirements:
- Every finding must cite exact chain/address/transaction/provider evidence and retrieval time.
- Separate observed facts, third-party labels, heuristics, and analyst hypotheses.
- Show coverage boundaries, missing data, confidence rationale, and counter-evidence.
- Require analyst approval before case evidence is committed or a report is shared.

### Phalcon Explorer — transaction execution forensics

Publicly described capabilities to evaluate:
- Invocation/call flow with nested execution and event logs.
- Debugger/source-code view, call parameters and return values where verified source and trace data exist.
- Transaction simulation at a selected block/state context.
- Fund-flow and balance-change visualization.

AMLPro requirements:
- Build a provider-aware call tree, log/event decoder, internal transfer view, balance-delta view, gas profile, and explicit revert/error context.
- State/storage diff and replay/simulation only where a configured provider supports trustworthy methods.
- Distinguish simulated results from canonical chain state.
- Do not imply source verification unless verification metadata and source provenance are present.

### Phalcon Monitor — blockchain threat monitoring

Publicly described capabilities to evaluate:
- Continuous/near-real-time detection and monitoring of suspicious on-chain activity.
- Alerts for suspicious inflows, outflows, and contract/address interactions.
- Alert triage and response workflows.

AMLPro requirements:
- Watch addresses/contracts/tokens/patterns where chain adapters support them.
- Add freshness, deduplication, severity, assignment, acknowledgement, resolution, escalation, and audit.
- No real-time marketing until streaming ingestion, reconnect/replay semantics, delivery guarantees, and measured latency tests exist.
- Response integrations disabled by default and require least privilege and human approval.

### MetaSuites — explorer-side investigation and developer utilities

Public documentation and repository materials describe the following capability categories. These are research inputs, not implementation claims or permission to copy vendor code/assets:
- Address fund-flow map with filtering and export of the visualization.
- Address labels, CEX deposit-address context, proxy implementation hints, and compliance/risk categories.
- Quick search/navigation for addresses, transaction hashes, NFTs, and ENS names.
- Transaction shortcuts to multiple analysis/debugging tools.
- Explorer transaction-list export (CSV/JSON), partial transaction-data export, and batch contract source/ABI download.
- Enhanced function-signature decoding and parameter formatting.
- Contract funding-source context.
- Token-approval diagnosis and suspicious-approval warnings.
- Forta-derived labels and suspicious-transaction alerts, subject to feed/API terms.
- Contract private-variable reads and variable-change history, only when technically and legally supported by public chain state/provider APIs.
- Proxy upgrade history and implementation-change references.
- Transaction simulation, with explicit block/state context and simulation-vs-chain-state distinction.
- Local private labels and optional synchronization only where user consent, access controls, and data-handling terms permit.
- Time-zone-aware timestamps and explorer-context utilities.
- NFT-related risk/marketplace information only if a separately approved data source and product scope justify it; not a prerequisite for AMLPro's core blockchain investigations.

AMLPro implementation direction:
- Integrate these capabilities into the authenticated investigation workspace rather than modifying third-party explorer pages or copying an extension UI.
- Create original fund-flow visualization, label provenance, approval-risk analysis, contract intelligence, proxy-upgrade timeline, CSV/JSON evidence export, and chain-aware search.
- Private labels must be tenant-scoped, access-controlled, auditable, and excluded from external sharing unless explicitly approved.
- Approval diagnosis must distinguish allowance facts from exploit/risk conclusions; never revoke or submit transactions automatically.
- Private storage-variable reads and variable history require verified ABI/storage-layout context and a provider method that actually supports the query. Return typed unsupported/unknown states rather than guessing.
- Third-party labels/alerts must retain source, timestamp, terms/licence approval, and confidence; do not ingest or redistribute a dataset until permitted.
- Extension/browser integration, if later justified, must be an original AMLPro extension with explicit host permissions, minimal data collection, and a documented privacy model.

### MetaSleuth — deeper fund-flow investigation

Treat MetaSleuth as a separate research reference for multi-address, multi-hop, and cross-chain fund-flow investigation. Evaluate graph exploration, path filtering, entity/label evidence, and report/export workflows through public materials only. AMLPro must independently implement evidence-backed graph traversal and never imply that amount/time similarity alone proves cross-chain identity or common ownership.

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
- Approval/allowance diagnosis from decoded on-chain approval events and current allowance reads where supported; risk explanations must distinguish observed allowance facts from heuristics.

### Provider capability model
Expose per-chain flags such as transaction receipt, logs, call trace, state diff, simulation, verified source, storage reads, approval reads, and history completeness. Unsupported methods must return a typed not-supported response. Do not infer support from chain family alone.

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

## Workstream 4 — Labels, approvals, contract intelligence, and evidence utilities

- Address labels require source, provenance, observed date, confidence, and review status; entity attribution requires authoritative evidence.
- Local labels must be private by default, tenant-scoped, permissioned, and audited.
- Approval analysis must surface spender, token, allowance, event/current-state source, and risk rationale; no automatic revocation or transaction submission.
- Contract intelligence includes verified source/ABI provenance, selector decoding, deployer funding context, proxy implementation and upgrade timeline, and storage/variable inspection only when provider/ABI/storage-layout support is explicit.
- Evidence export supports CSV/JSON for structured records and SVG/PNG for original AMLPro graphs, with export metadata, timestamps, filters, and case/audit linkage.
- Search should resolve supported address, transaction, contract, token, and name identifiers with chain disambiguation and clear ambiguity handling.
- External tool shortcuts may be offered as links, but must not imply endorsement, data sharing, or a native integration.

## Workstream 5 — Intellectual property, licensing, and provenance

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

## Workstream 6 — Commercial-ready SaaS foundation (pre-monetization)

### Product and launch policy
AMLPro is being engineered as a commercial SaaS product from the beginning. The initial public access period is free and quota-limited; paid checkout and collection remain disabled until the commercial launch decision. Do not introduce a temporary architecture that must be replaced to monetize later.

### Plans and entitlements
- (Owner decision 2026-12-17: only Free and Pro are offered for now; Business and Enterprise are removed until the system is ready for them.) Define server-authoritative plans such as Free, Pro, Business, and Enterprise, with plan names, status, feature entitlements, quotas, and effective dates stored as data/configuration rather than scattered frontend constants.
- Initial Free access must have separate configurable monthly quotas for wallet-profile searches and transaction-detail searches. The initial numeric limits are deployment configuration and must be changeable by an authorized Super Admin without a code release.
- Count successful billable searches according to an explicit policy; validation failures, malformed identifiers, provider outages, and internal errors must not silently consume quota.
- Define idempotent usage events and a durable usage ledger with user/tenant, feature, request reference, outcome, timestamp, and billing period. Prevent duplicate counting on retries.
- Enforce quota and feature entitlements on the server before expensive provider calls. Frontend counters and disabled states are informative only, never security controls.
- Return a stable quota response contract: limit, used, remaining, reset time, plan, and a machine-readable limit-reached reason. Avoid leaking other users' usage.
- Apply per-user and per-tenant rate limits in addition to monthly quotas. Protect against parallel-request quota races and abuse.
- Super Admin controls must be permission-checked and audited. A user must not be able to self-assign a paid plan or change their own quota.
- Subscription records must support trial/free/active/past-due/cancelled/expired states and provider-neutral billing references. No payment provider integration or live charge is enabled in the initial free phase.
- Paid-plan activation later must be a controlled configuration and billing integration release, not a bypass of authorization or usage accounting.

### Initial free-access experience
- Show a professional plan/usage panel with wallet searches and transaction searches tracked separately, including reset date and a clear limit-reached state.
- Explain which capability is limited and when the quota resets; do not imply that a failed provider lookup was a successful investigation.
- Keep basic account access and security controls available regardless of plan. Do not paywall account recovery, privacy controls, or access to a user's own stored cases/evidence.
- Display upgrade messaging as informational only while checkout is disabled. Do not collect payment details during this phase.
- Keep demo/sample data clearly labelled and separate from live provider-backed results.

### Commercial product quality
- Preserve a cohesive public marketing site and authenticated investigator workspace with original AMLPro branding and responsive, accessible UI.
- Include tenant-aware authorization boundaries, secure session handling, password recovery, MFA readiness, auditability, data export controls, and evidence retention/deletion policies before accepting commercial customers.
- Maintain privacy disclosures, terms, acceptable-use policy, provider/data-source provenance, support/contact route, and clear service-coverage limitations before paid launch.
- Add operational visibility for provider health, quota denials, usage anomalies, latency, and error rates without exposing sensitive investigation data in logs.
- No claim of enterprise readiness, compliance certification, guaranteed coverage, or service-level commitment without independently verified controls and evidence.

### Delivery and acceptance gates
1. Plan and entitlement schema is documented and migration-safe.
2. Usage ledger is idempotent and concurrency-safe; monthly periods use an explicit timezone policy (UTC storage, clearly displayed user-local reset time).
3. Wallet and transaction quotas are independent and enforced server-side before provider calls.
4. Free limits are adjustable by authorized Super Admin and every change is audited.
5. Tests cover quota boundary, concurrent requests, retries, provider failures, monthly reset, cross-user isolation, tenant isolation, and privilege escalation.
6. UI accurately displays plan and remaining searches and remains usable on mobile and desktop.
7. Billing remains disabled until a separately approved commercial launch; no live payment collection in the initial free phase.
