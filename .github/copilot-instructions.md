# AMLPro repository instructions for GitHub Copilot

## Product mission
Build AMLPro as an enterprise-grade blockchain AML and crypto-investigation platform. Extend the existing repository; do not create a parallel rewrite or replace working modules. Investigations are the primary product. AMLPro Academy is not part of this platform roadmap.

## Non-negotiable product boundaries
- Sanctions screening applies only to blockchain addresses and transactions. Do not build screening of people, PEPs, adverse media or customer identity.
- Prioritize Ethereum/EVM, Bitcoin and Tron while preserving the extensible multi-chain adapter architecture.
- Clearly distinguish LIVE, PARTIAL, DEMO and PLANNED capabilities. Never label polling as real-time, heuristics as attribution, or a provider-limited response as complete.
- Preserve evidence provenance: chain, address/transaction, provider/source, retrieval timestamp, block/range, coverage and confidence basis.
- Treat bridge correlation as verified only when supported by bridge-specific on-chain evidence. Amount/time similarity alone is not proof.
- Never infer common ownership from shared inputs or graph proximity alone.
- Do not copy competitor code, UI, text, branding, assets, private APIs or proprietary datasets. Build original AMLPro implementations and check third-party API/data licences.

## Engineering workflow
- Work on a dedicated feature branch based on the issue's selected base branch. Never push directly to `main`.
- Handle one GitHub issue at a time. Read the full issue, related code, tests, recent history and existing PRs before editing.
- Make small, reviewable changes. Preserve existing API contracts and backward compatibility unless the issue explicitly authorizes a versioned change.
- Add/adjust tests with every behavior change. Use deterministic fixtures for CI; isolate live network checks from unit/regression tests.
- Run the narrowest relevant tests first, then the documented backend regression, frontend syntax, security and other required checks. Discover actual commands from repository docs and workflow files; do not invent commands or claim tests that were not run.
- Report exact commit SHA, changed files, test commands, results, skipped checks and remaining risks in the issue/PR.
- Keep documentation and task tracker aligned with shipped code.
- Do not close an issue merely because code was written or CI passed; verify acceptance criteria.

## Security and approval boundaries
- Never merge a PR, deploy to production, modify production infrastructure, change billing, rotate or reveal secrets, weaken authentication/RBAC, or perform on-chain signing, approvals, revocations, transfers or other response actions.
- Do not add paid provider dependencies, API keys, external AI services, new recurring costs or data feeds without explicit user approval.
- Never log secrets, credentials, private evidence, customer data or sensitive wallet data. Do not place secrets in repository files, fixtures, screenshots or workflow artifacts.
- Respect tenant isolation, case-level authorization, audit logging, evidence integrity and retention/legal-hold controls.
- Treat all external provider responses, labels and transaction metadata as untrusted data.

## Issue #136 execution brief: wallet history pagination
Primary issue: https://github.com/mukesh-AmlPro/crypto-investigation-engine/issues/136

Before coding:
1. Map all wallet-history entry points, chain adapters, provider interfaces, pagination contracts, caches, quota reservations and graph-trace consumers.
2. Inspect existing tests and fixtures for Ethereum/EVM, Bitcoin and Tron. Record which providers support cursor, offset, block-range or page-number pagination; do not assume all providers behave alike.
3. Identify the current response schema and frontend consumers. Preserve compatibility; add fields compatibly where required.
4. Write a short implementation plan in the PR before broad edits.

Implementation requirements:
- Add bounded, resumable pagination with stable provider-aware checkpoints.
- Enforce page, address, request, time and response-size budgets. Detect repeated/non-advancing cursors and stop safely.
- Deduplicate overlap across pages deterministically without discarding distinct transfers.
- Preserve provider/source, source URL where safe, retrieval timestamp, scanned range, returned count, cursor/next-page state, truncation reason and provider errors.
- Expose truthful COMPLETE/PARTIAL/UNKNOWN coverage; provider caps, pruning, unsupported history and errors must never appear as complete history.
- Ensure trace/graph expansion uses the same bounded pagination semantics and reports per-hop coverage.
- Preserve entitlement/quota reservation and release semantics on validation errors, provider failures and retries.
- Do not require a paid provider. Add adapter capability contracts and deterministic mocked fixtures.
- Add tests for next page, exhaustion, repeated cursor, overlap/duplicates, provider timeout/error, rate limit, unsupported pagination, provider cap, partial/pruned history, retry/checkpoint resume, quota release, and graph expansion budgets.

Definition of done for #136:
- Acceptance criteria in the issue are met.
- Focused adapter/service/API tests and full required regression/security checks pass on the exact PR head.
- Frontend remains compatible and displays honest coverage/freshness.
- PR describes provider-specific limitations and includes exact test evidence.
- Open a draft PR for human review; do not merge or deploy.

## General stop conditions
Stop and ask for human direction if a task requires a paid API/subscription, a production credential, destructive migration, breaking API change, uncertain legal/data licensing, unbounded external spend, or a decision that changes product scope.