# AMLPro Implementation Roadmap

**Baseline:** Phase 1 repository audit, 2026-12-04  
**Strategy:** Improve the existing `crypto-investigation-engine`; no new repository and no broad rewrite.

## Delivery rules

- Every milestone uses a dedicated feature branch and pull request.
- Never push directly to `main`.
- Require backend tests, security checks and browser tests where applicable.
- Preserve existing routes and frontend workflows unless a change is explicitly justified.
- No production deployment, secrets rotation, database migration or destructive operation without owner approval.
- Report actual results; do not claim local or live tests that were not run.

## Phase 0 — Stabilise repository governance (P0)

**Work**
- Enable main branch protection and require CI checks.
- Decide and add an explicit repository license.
- Review repository history and current tracked files for secrets, real case data and personal data.
- Verify backup and recovery procedures.

**Acceptance**
- Pull requests required for main.
- Backend and security workflows are required checks.
- No credentials or real investigation data in repository history.
- License decision documented.

## Phase 1 — Audit and baseline consistency (in progress)

**Work**
- Reconcile README, PROJECT_STATUS, TEST_RESULTS, KNOWN_ISSUES, PRODUCT_SCOPE, TECH_STACK, ARCHITECTURE and competitor gap analysis.
- Create one timestamped live-network evidence record.
- Record baseline commit and exact CI run identifiers.
- Review open PR #14 separately.

**Acceptance**
- One source of truth for feature status, test count and live network coverage.
- Stale roadmap statements are marked historical or corrected.
- All known limitations are documented in product-facing language.

## Phase 2 — Live data reliability (P1)

**Work**
- Re-verify BTC, ETH and TRON USDT known-wallet investigations.
- Resolve or accurately disclose Base, Bitcoin Cash and Polkadot source limitations.
- Add robust pagination, provider backoff, caching and per-provider budgets where missing.
- Verify EVM internal-transfer coverage strategy and UTXO tracing limitations.
- Verify token decimals/metadata handling.

**Acceptance**
- Each network has capability-specific status: balance, native history, token history, internal transfers, pagination and latest indexed height.
- Partial data never appears as complete.
- Reproducible live investigation evidence is stored without secrets or private user data.

## Phase 3 — Fund tracing engine (P1)

**Work**
- Review current tracing algorithm for transfer identity, deduplication, cycles, fan-out, pagination and resource budgets.
- Add path-level provenance and completeness.
- Improve multi-wallet comparison and repeated-counterparty analytics.
- Add UTXO outpoint-aware tracing as a separate capability, not a false claim over address-level tracing.

**Acceptance**
- Deterministic fixtures cover forward/backward/bidirectional paths, cycles, parallel transfers, token transfers, partial history and provider failures.
- Resource limits and partial-result reasons are exposed.
- No fabricated transfers or unsupported correlations.

## Phase 4 — Cross-chain intelligence (P1)

**Work**
- Version bridge contract/event registry.
- Add bridge-specific adapters/mappers only with authoritative contract references.
- Link source and destination transactions with token/amount/fee evidence.
- Mark uncertain matches as candidates.

**Acceptance**
- Positive and negative tests per supported bridge.
- Graph distinguishes confirmed bridge evidence from candidate correlations.
- Mapping source, version and update date are visible.

## Phase 5 — Entity and risk intelligence (P1)

**Work**
- Improve label provenance, confidence, source licensing and reviewer workflow.
- Validate risk weights using a labelled dataset with benign and suspicious examples.
- Add explainable typology rules and false-positive tracking.
- Consider public open-source tag packs only after license and quality review.

**Acceptance**
- Risk methodology is versioned.
- Precision, recall, false-positive rate and calibration are reported only from reproducible labelled evaluation.
- Unknown data yields an explicit insufficient-data state.

## Phase 6 — Investigation graph and analyst workflow (P2)

**Work**
- Improve graph performance for large investigations.
- Add clustering only as clearly labelled heuristics with supporting evidence.
- Improve timeline, multi-wallet compare, saved views and evidence export.
- Preserve current UI patterns.

**Acceptance**
- Browser tests cover graph expansion, filters, timeline, notes, undo, save/import/export and report snapshots.
- Graph edges carry source and evidence references.
- Large graph limits are visible and predictable.

## Phase 7 — Monitoring and alert reliability (P2)

**Work**
- Keep polling status explicit.
- Add robust cursor persistence, retry/backoff and missed-window reporting.
- Design event-driven ingestion only if provider support and operating costs justify it.
- Add alert deduplication, replay and recovery tests.

**Acceptance**
- Monitoring shows last successful scan, lag, covered range and source errors.
- A provider outage does not silently advance the scan cursor.
- "Real-time" is not claimed unless the ingestion path actually supports it.

## Phase 8 — Enterprise platform readiness (P1/P2)

**Work**
- Independent security review and remediation.
- Multi-instance database architecture when justified.
- Tenant isolation, audit integrity, evidence retention/legal hold and backup restore drills.
- SSO/passkeys only after threat model and deployment needs are defined.
- Operational metrics, alerting and incident response runbooks.

**Acceptance**
- Penetration-test findings triaged and closed or risk-accepted.
- Restore drill is reproducible.
- Concurrency and tenant-isolation tests pass.
- No unresolved critical/high security findings at release.

## Phase 9 — Optional capabilities

- USD valuation using a permitted, timestamped price source.
- AI-assisted narrative summaries with evidence citations and human approval.
- Additional asset standards and network adapters.
- Additional collaboration features.

These are optional and must not weaken the core investigation engine or require unsupported vendor integrations.

## Immediate next action

Complete Phase 1 consistency fixes and repository governance review, then proceed to Phase 2 live data reliability. The owner must provide live verification output from the machine running AMLPro because this environment cannot inspect the owner's local runtime or API credentials.
