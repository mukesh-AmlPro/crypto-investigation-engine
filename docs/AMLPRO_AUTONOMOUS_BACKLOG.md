# AMLPro Autonomous Development Backlog

This backlog is the execution queue for the repository's autonomous engineering workflow. Statuses must reflect code and test evidence, not aspirations.

## P0 — Stabilize existing foundations
- [x] Diagnose and fix the full-backend regression failures in entitlement metering and intelligence/sanctions response contracts; preserve meaningful assertions. Verified by the 420-test backend suite.
- [x] Verify entitlement reservation/release behavior for persisted users, tenant isolation, concurrency, monthly period boundaries, and failed provider requests. Dedicated entitlement tests and full regression suite pass.
- [x] Audit wallet and transaction search routes for server-side quota enforcement; validation failures and provider errors release reservations. Legacy route metering, intel routes, approval/scam-network and sanctions screening have regression coverage.
- [x] Add authenticated dashboard usage/plan counters and Super Admin quota configuration UI, matching the existing API and role model. Backend/API and frontend syntax checks pass.
- [x] Verify authentication, MFA, password recovery/change, session security, RBAC, tenant isolation, audit trail, and API rate limits with regression tests. Covered by the current backend/security test workflows.

## P1 — Investigation product completeness
- [ ] Improve wallet/address intelligence with source provenance, confidence, and clear data freshness.
- [ ] Improve transaction forensics: normalized transfers, logs/events, internal calls, gas, and balance/state deltas where providers support them.
- [ ] Improve bounded multi-hop fund-flow tracing and graph usability, including pagination and explicit data limitations.
- [ ] Improve cross-chain correlation only when supported by bridge/contract evidence; never infer a bridge solely from amount/time similarity.
- [ ] Improve case workflows, evidence integrity, analyst notes, timelines, exports, and auditable collaboration.
- [ ] Improve blockchain address/transaction sanctions screening with dataset provenance, update status, historical exposure, and false-positive controls.
- [ ] Improve watchlists and polling-based monitoring with clear polling limitations, alert lifecycle, and reliable deduplication.

## P2 — Security intelligence and enterprise readiness
- [ ] Add token-approval risk diagnosis and contract interaction context where chain/provider support exists.
- [ ] Add verified contract source/ABI and proxy-upgrade context only where reliable source evidence exists.
- [ ] Add execution/call-tree and state-diff views with strict provider capability checks and bounded resource use.
- [ ] Add tenant-safe evidence storage, retention controls, access logging, and backup/restore verification.
- [ ] Add operational health checks, structured observability, dependency/security scanning, and disaster-recovery runbooks.

## P3 — Commercial launch readiness
- [ ] Complete configurable Free plan quotas and user-visible usage/reset messaging; paid checkout remains disabled until explicitly enabled.
- [ ] Add admin-managed plan assignments and auditable quota changes.
- [ ] Verify staging deployment, smoke tests, rollback, database backup, and production release checklist.
- [ ] Complete accessibility, responsive UI, browser compatibility, and end-to-end workflows for public website and authenticated workspace.

## Status rules
- Mark an item complete only after code is merged into the development branch and its tests pass.
- Use a progress note for partial work; do not mark partially implemented capabilities complete.
- Keep blocked tasks checked as open and record the exact dependency.
- Never merge to the default branch or deploy production through the autonomous workflow.


## Master umbrella tracker

- [#144 AMLPro complete competitor-alternative platform and autonomous engineering roadmap](https://github.com/mukesh-AmlPro/crypto-investigation-engine/issues/144)

## P0 — Master audit and automation (2026-12-05)

- [ ] [#136](https://github.com/mukesh-AmlPro/crypto-investigation-engine/issues/136) Wallet history cursor pagination, checkpoints and completeness contract.
- [ ] [#143](https://github.com/mukesh-AmlPro/crypto-investigation-engine/issues/143) CI gates, feature-branch triggers, scheduled health reporting and safe coding-agent orchestration.
- [ ] Verify PR #133 exact-head CI; it is open/draft and unmerged. Do not infer checks from older commit summaries.

## P1 — Competitor capability workstreams

- [ ] [#137](https://github.com/mukesh-AmlPro/crypto-investigation-engine/issues/137) Phalcon Explorer alternative: provider-aware transaction execution forensics.
- [ ] [#138](https://github.com/mukesh-AmlPro/crypto-investigation-engine/issues/138) MetaSleuth alternative: multi-hop graph, evidence and cross-chain expansion.
- [ ] [#139](https://github.com/mukesh-AmlPro/crypto-investigation-engine/issues/139) Phalcon Network alternative: illicit-inflow monitoring and alert operations.
- [ ] [#140](https://github.com/mukesh-AmlPro/crypto-investigation-engine/issues/140) Trace.ai alternative: evidence-first investigation assistant.

## P2 — Specialist utilities

- [ ] [#141](https://github.com/mukesh-AmlPro/crypto-investigation-engine/issues/141) MetaSuites alternative: original AMLPro explorer companion and developer utilities.
- [ ] [#142](https://github.com/mukesh-AmlPro/crypto-investigation-engine/issues/142) Safe Wallet Monitor alternative: Safe multisig transaction protection.

## Audit and automation documents

- [AMLPro Complete Master Audit](AMLPRO_MASTER_AUDIT.md) — competitor matrix, code evidence, limitations, branch/CI facts and delivery order.
- [AMLPro CI and Autonomous Engineering Automation Plan](AMLPRO_AUTOMATION_PLAN.md) — current workflow inventory, target PR gates, scheduled checks, agent safety and blockers.

## Autonomous task rules

- A GitHub issue is the unit of work; each coding run should take one small issue/subtask, implement it on a feature branch, run tests, and update the progress note.
- A green CI run verifies code; it does not prove commercial parity or close an issue automatically.
- Coding-agent automation is not enabled merely because a prompt file exists. An approved runner/provider, scoped write permission and spend limit are prerequisites.
- All tasks remain subject to human review. No merge to `main`, production deployment, secret/billing changes or on-chain transaction action without explicit approval.
