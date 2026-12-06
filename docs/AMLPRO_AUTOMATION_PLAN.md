# AMLPro CI, Testing and Autonomous Engineering Automation Plan

Date: 2026-12-05
Repository: https://github.com/mukesh-AmlPro/crypto-investigation-engine
Integration branch for this plan: `main` (PR review required)
Default safety: no unattended merge, production deploy, secret mutation, billing change or on-chain action.

## 1. What is already automated

| Workflow | Existing purpose | Current trigger shape | Planned treatment |
|---|---|---|---|
| `backend-tests.yml` | Python backend regression and frontend JS syntax | Push to main; PR targeting main | Keep; add feature-branch push validation and deterministic test artifacts. |
| `frontend-syntax.yml` | Node syntax checks for frontend JS | Push to main; PR targeting main | Keep; consolidate if redundant after coverage review. |
| `security.yml` | pip-audit and security-control regression tests; weekly schedule | Push to main; PR targeting main; weekly schedule | Keep; add secret scanning/SBOM/licence review as approved. |
| `live-network-smoke.yml` | Public blockchain source health smoke tests | PR targeting main; daily schedule; manual dispatch | Keep isolated from deterministic CI; upload health evidence and report provider outages as environment status. |
| `amlpro-free-manual-validation.yml` | Manual validation path | Manual workflow (review exact workflow file before relying on it) | Keep as an operator-triggered fallback; do not mistake it for autonomous coding. |

The PR #133 branch also contains `commercial-entitlements.yml` and `.github/codex/AMLPRO_AUTONOMOUS_TASK.md`. The latter is a task policy, not a runner.

## 2. Target workflow architecture

### A. Pull-request required checks
- Backend unit/API/regression tests (Python 3.12).
- Frontend JavaScript syntax and static checks (Node 22).
- Security-control tests: authentication, MFA, RBAC, tenant isolation, evidence vault, backup, audit and rate limits.
- Dependency vulnerability audit.
- Browser E2E on deterministic local fixtures (Playwright or equivalent, after dependency and browser runtime review).
- Accessibility smoke checks on the authenticated workspace and public homepage.
- Migration/schema compatibility checks.
- Upload test reports, coverage summary, browser screenshots/traces and environment metadata as artifacts.

### B. Scheduled operations
- Daily public-source smoke checks, separate from deterministic tests.
- Weekly dependency/security scan and dependency update review.
- Nightly backlog/PR health report: stale draft PRs, failed CI, missing progress note, tasks with no acceptance criteria, and provider freshness.
- Scheduled browser smoke tests on a staging environment only after explicit staging credentials/configuration are provisioned.
- No automatic closure of GitHub issues from a green workflow.

### C. Feature branch automation
- Every feature branch push should run focused tests selected by changed paths and a baseline syntax/security suite.
- Every PR should run the full required gate before review.
- Use concurrency groups to cancel superseded runs safely.
- Set least-privilege workflow permissions; read-only by default.
- Pin third-party actions to reviewed major versions or immutable SHAs according to repository policy.

### D. Autonomous coding agent (separate capability)
A coding agent may be added only after the operator chooses/approves:
1. Agent provider/runtime and whether it is local, hosted or GitHub-native.
2. Usage budget and hard spend limits.
3. Which repositories/branches it may read/write.
4. Whether it can create branches, commits, issues and draft PRs.
5. Which secrets/credentials are needed and their minimum scope.

Permitted agent loop:
1. Read repository instructions and the prioritized GitHub issue.
2. Inspect current branch, diff, tests and related code.
3. Pick one small, independently verifiable task.
4. Create/use a feature branch only.
5. Implement code and focused tests; no broad rewrites.
6. Run focused and regression tests.
7. Update progress note and issue with exact commands/results.
8. Open/update a draft PR for human review.
9. Stop if a paid API, credential, data licence, destructive migration, production setting or human decision is required.

The agent must not merge, push to main, deploy production, rotate secrets, change billing, sign/revoke wallets, transfer funds, or trigger emergency response actions.

## 3. Test pyramid and acceptance gates

| Layer | Required coverage |
|---|---|
| Unit | Address/transaction normalization, ABI decoders, trace traversal, pagination cursors, risk rules, label provenance, evidence hashes. |
| API integration | Auth, MFA, RBAC, tenant boundaries, quotas, provider timeouts, error/coverage contracts, alert lifecycle, case/report access. |
| Provider contract | Each adapter's supported methods, pagination semantics, rate limits, pruning, malformed responses and unsupported methods. |
| Browser E2E | Login, wallet lookup, transaction inspection, graph expansion, case creation, evidence upload/verify, report export, monitoring acknowledgement. |
| Accessibility | Keyboard navigation, focus visibility, semantic labels, contrast, reduced motion, screen-reader landmarks and responsive layouts. |
| Security | Dependency audit, secret scanning, fail-closed production config, authorization boundaries, upload scanning, SSRF/input bounds, audit integrity. |
| Live smoke | Public provider reachability, chain freshness and adapter health; never make external RPC availability a deterministic unit-test requirement. |

## 4. Definition of done for an automated task

- Implementation is committed on a feature branch.
- Focused tests and required regression gates pass on the exact commit SHA.
- Workflow run URLs, conclusions and artifacts are recorded.
- No secrets or production evidence appear in logs or artifacts.
- Backlog and progress note match the code.
- PR remains reviewable; no automatic merge/deploy.

## 5. Current blockers / operator decisions

- No unattended coding-agent runner was verified in the repository. The task prompt alone cannot execute an agent.
- Do not assume a paid OpenAI/Codex API budget; the repository has a free/manual validation workflow. A provider/runtime and spend limit must be explicitly approved before enabling autonomous code generation.
- Branch protection issue exists in the repository backlog; enforce required checks and review protection before enabling any agent write access.
- Browser E2E runner/dependencies and staging test credentials require implementation/configuration review.
- External label/monitoring feeds and AI providers require licensing, privacy and retention approval.

## 6. Immediate sequence

1. Add the complete feature matrix and issue-backed task backlog.
2. Verify all current workflow triggers and exact-head CI evidence.
3. Extend PR/feature branch test triggers and add browser E2E/accessibility checks.
4. Add scheduled backlog health reporting and artifact summaries.
5. Only then configure an approved coding-agent runner with least-privilege branch/PR permissions.

This plan automates repeatable engineering and verification without pretending that background coding is already running.
