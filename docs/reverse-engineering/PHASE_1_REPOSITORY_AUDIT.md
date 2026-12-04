# AMLPro Phase 1 — Repository Audit Baseline

**Audit date:** 2026-12-04  
**Repository:** `mukesh-AmlPro/crypto-investigation-engine`  
**Baseline branch:** `main`  
**Baseline commit:** `bfe7ac6e96b17f57a3d6a99369c9efb00b476ff5`  
**Audit branch:** `audit/phase-1-baseline-2026-12-04`

## 1. Executive conclusion

Continue development in this repository. The existing codebase is a substantial read-only blockchain investigation application, not a blank starter project. Replacing it with a new repository or performing a broad rewrite would introduce unnecessary regression risk.

The current structure already separates:
- chain adapters and network health;
- intelligence, tracing, cross-chain correlation and risk;
- authentication, roles, audit, evidence and case management;
- a same-origin JavaScript frontend;
- Docker/launcher and CI workflows.

The immediate need is **verification, consistency and targeted capability improvements**, not a framework migration.

This is a repository-level baseline audit based on the GitHub default-branch tree, project documentation, selected implementation files, tests and recent CI runs. It is not a full line-by-line security audit, local working-tree inspection, live blockchain verification or penetration test.

## 2. Repository and delivery baseline

| Item | Observed state | Implication |
|---|---|---|
| Default branch | `main` | Keep it as the stable integration branch |
| Default-branch commit | `bfe7ac6e96b17f57a3d6a99369c9efb00b476ff5` | Audit baseline is pinned |
| Repository visibility | Public | Do not store credentials, personal data or private case evidence in Git |
| Repository license metadata | No license detected | Clarify project license before external reuse/contributions |
| Main branch protection | GitHub branch listing reports `protected=false` | Enable protection and required checks before wider collaboration |
| Open pull request | #14, XRP Ledger adapter, opened 2026-12-03 | Review current diff, tests and overlap before merge; do not merge solely because the branch exists |
| Latest observed CI | Backend tests and security checks completed successfully on 2026-12-04 | CI is a useful gate, not proof of production readiness |
| Automated test count | TEST_RESULTS.md reports 369 passing | Re-run from the exact baseline and retain the run artifact |
| Runtime data store | SQLite | Current deployment is effectively single-instance |
| Frontend | Vanilla JavaScript, same-origin | Preserve unless a separately approved migration case is proven |

## 3. Existing implementation map

### Blockchain and data access
- `backend/app/chains/`: normalised chain adapters, validation, registry, health and routes.
- `backend/app/blockchain/`: legacy per-chain endpoints and indexer/history implementations retained for compatibility.
- Supported network catalog: 23 networks, with capability differences and provider dependencies.

### Investigation and intelligence
- `backend/app/intel/`: profile, tracing, risk, behaviour, sanctions, screening, labels, cross-chain, approvals, monitoring, scam-network analysis, reports, playbooks, workspace and history export.
- `frontend/flow.js` and related modules: investigation graph/canvas and fund-flow interactions.
- Existing reports and graph exports must be regression-tested before changes.

### Platform and security
- `backend/app/auth.py`, `roles.py`, `mfa.py`: authentication, two-role model and MFA.
- `backend/app/hardening.py`: request context, headers, CSRF, rate-limiting and readiness controls.
- `backend/app/audit.py`, `evidence_vault.py`, `case_management.py`, `sharing.py`: audit, evidence, cases and sharing.
- `backend/app/db.py`: shared SQLite connection helper.

### Frontend and delivery
- `frontend/`: dependency-free JavaScript UI.
- `start_amlpro.py`, Docker Compose files and `.github/workflows/`: startup/deployment and CI.

## 4. Verified strengths from inspected source and repository evidence

1. The project has a modular chain adapter layer and a separate intelligence layer.
2. Network health is intended to be evidence-based: `backend/app/chains/health.py` calls adapter status, balance and history rather than trusting configuration alone.
3. The risk engine explicitly models data completeness and can return an insufficient-data outcome; unknown data must not be treated as low risk.
4. Sanctions ingestion is based on OFAC-published digital-currency addresses, versions source data and preserves the prior dataset after failed ingestion.
5. Monitoring documentation and implementation disclose polling limitations, including a 15-minute default and a limited recent-history page.
6. Authentication uses PBKDF2 password hashing, TOTP MFA, session controls and a database-enforced two-role model, according to the inspected source and project documentation.
7. CI includes backend tests and a separate security workflow. The latest observed runs for both completed successfully on 2026-12-04.

## 5. Confirmed gaps and risks

### P0 — Repository governance and data protection
- The repository is public and has no detected license metadata. Confirm that all committed content is intended for public release; add an explicit license decision.
- The default branch is not protected. Enable pull-request-only changes, required CI checks and no force-push/deletion.
- Review the full repository history and current tree for accidentally committed secrets, real investigation data, personal data and generated databases. This audit did not inspect every historical blob.
- No independent penetration test is recorded in SECURITY.md.

### P1 — Evidence and documentation consistency
- Network counts conflict: README and TEST_RESULTS describe 18/23 LIVE in one section, while PROJECT_STATUS and a later owner verification section report 19/23 LIVE. KNOWN_ISSUES also reports 18/23. Use a single timestamped evidence record.
- Test counts conflict: README says 367; TEST_RESULTS reports 369. CI run artifacts should become the source of truth.
- PRODUCT_SCOPE.md says sanctions/PEP/adverse-media and other modules are out of scope, while README and implementation include OFAC sanctions-address ingestion and address screening. Clarify product boundaries rather than silently removing code.
- docs/TECH_STACK.md describes React/Vite/PostgreSQL as proposed, while the current application is vanilla JS and SQLite. Mark this as a historical proposal or update it to the actual stack.
- docs/ARCHITECTURE.md still describes several capabilities as planned even though PROJECT_STATUS documents implemented modules.
- docs/COMPETITOR_GAP_ANALYSIS.md has stale entries: it describes sharing as absent even though shared investigations exist, and its real-time monitoring statement needs to distinguish polling alerts from true real-time ingestion.

### P1 — Blockchain data completeness
- Polygon/Base history is provider-plan limited; Base remains partial in the latest owner verification.
- Bitcoin Cash is affected by Blockchair HTTP 430/IP limiting; an alternative Blockbook source or provider key is needed.
- Polkadot history requires Subscan credentials and a fresh owner verification.
- Monero support is intentionally limited by privacy properties.
- EVM internal native transfers are not included in current history.
- UTXO tracing is address-level, not exact outpoint/coin-control tracing.
- Token decimals/metadata can be incomplete for unknown TRC-20, jetton and Cosmos assets.
- Monitoring reads a recent page and can miss bursts exceeding that page between polls.
- Provider coverage, indexing lag, pagination and API quotas must be visible in every investigation result.

### P1 — Analytical validity
- Risk weights are explicitly provisional and unvalidated on a labelled real-world dataset.
- A risk score must show factors, evidence, source freshness, coverage and uncertainty; it must not be presented as a finding of criminality.
- Address labels and bridge mappings need provenance, confidence, reviewer and version history.
- Cross-chain links must remain evidence-based; do not infer a bridge transfer from amount/time similarity alone.

### P2 — Scale and product expansion
- SQLite and in-process rate limits constrain multi-instance deployment.
- USD valuation requires a licensed/reliable price source and clear timestamp/market methodology.
- Real-time monitoring requires a separate ingestion architecture; shortening a polling interval is not equivalent.
- Large proprietary-scale entity attribution is not available. Use sourced, licensed labels and clearly separate verified labels from heuristics.
- AI-generated narratives, if introduced, must be optional, evidence-cited and human-reviewed.

## 6. High-priority decisions

1. Protect `main` and require successful backend/security CI.
2. Reconcile product scope, network status and test-count documentation.
3. Conduct a secrets/data exposure review appropriate for a public repository.
4. Re-verify real wallet investigations on BTC, ETH and TRON USDT using known test cases.
5. Close the live-network evidence gaps for Base, Bitcoin Cash and Polkadot.
6. Validate risk scoring on a labelled dataset before production claims.
7. Commission an independent security review before handling sensitive operational cases.

## 7. What this audit does not claim

- It does not claim all 23 networks are fully functional.
- It does not claim the 369 tests were executed by this audit session; that count is reported by the repository's TEST_RESULTS.md.
- It does not claim a penetration test or independent security certification.
- It does not inspect the owner's uncommitted local Windows working tree.
- It does not recommend merging open PR #14 without reviewing its current diff and checks.

## 8. Evidence files consulted

- `README.md`
- `PROJECT_STATUS.md`
- `NEXT_ACTION.md`
- `AI_HANDOVER.md`
- `TEST_RESULTS.md`
- `KNOWN_ISSUES.md`
- `SECURITY.md`
- `docs/ARCHITECTURE.md`
- `docs/PRODUCT_SCOPE.md`
- `docs/TECH_STACK.md`
- `docs/COMPETITOR_GAP_ANALYSIS.md`
- Selected source: `auth.py`, `roles.py`, `hardening.py`, `db.py`, `chains/health.py`, `intel/sanctions.py`, `intel/monitoring.py`, and selected security tests.
- GitHub repository metadata, branch list, open PR list, recent commits and Actions runs as observed on 2026-12-04.
