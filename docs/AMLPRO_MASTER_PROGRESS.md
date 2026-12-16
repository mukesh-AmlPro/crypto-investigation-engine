## Hosted CI checkpoint for progress sync - 2026-12-16

- PR #401 exact head b8074082f4d12203c3db26907072f3af70b49462: Linux backend passed 1,139 tests with 1 warning, including 	est_roadmap_md_is_in_sync_with_the_json; frontend syntax, security, browser security and commercial entitlement workflows passed. Windows regression and live-network smoke were still running at observation.
- This result applies to b807408; the active-row correction now in this branch will receive its own exact-head workflows.

## Active-row staleness correction - 2026-12-16

- The saved S13.7.01 heartbeat was from 2026-12-15 and no agent/workflow remains active on that task. Its activity metadata is now stale and inactive; the task remains IN PROGRESS and its BitcoinHeist evidence is unchanged. The generated roadmap removes the green marker. No task status or progress percentage changed.

## Roadmap consistency test checkpoint - 2026-12-16

- On the updated roadmap tree, Python 3.12 ran scripts/roadmap.py and scripts/roadmap.py --check successfully. The focused suite ackend/tests/test_roadmap.py passed 10/10 using the isolated Python 3.12 environment.
- The test includes JSON/Markdown sync, generated percentages, all evidence-file references, two-decimal formatting, active-row rules, acceptance-matrix scope, duplicate-ID/status validation, and release-readiness evidence handling.
- Structural count remains 13 sections, 209 parents, 329 subtasks, 538 unique IDs. Progress and task status weights are unchanged by this documentation checkpoint.

## Exact-branch local backup regression - 2026-12-16

- On a detached checkout of PR #487 exact head f225e11657940e2f02a77acc3b4c7f6a72483404, the Windows-focused backup suites 	ests/test_backup.py and 	ests/test_backup_ops.py passed 23 tests with 1 warning in 34.30 seconds using Python 3.12 and an isolated temporary environment.
- The broad 391-pass/3-failure diagnostic was run against the older dirty primary checkout, not PR #487 or current remote main. It is retained as a local diagnostic only; its failures include full-suite SQLite file-lock interaction and POSIX permission assertions. The exact-branch backup tests and current remote Windows CI passed.

## Backup restore-drill checkpoint - 2026-12-16

- Open PR #487 (https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/487), exact head f225e11657940e2f02a77acc3b4c7f6a72483404, now includes a fail-closed restore-drill check and a regression for an unavailable audit-chain verifier. Linux and Windows backend suites each passed 1,139 tests, 1 warning; all six exact-head workflows passed (backend 49651397278, security 49651397259, frontend 49651397276, commercial 49651397479, browser 49651397307, live network 49651397263).
- S1.7 retains its original V1 production acceptance and status. The encrypted-backup follow-up is open/unmerged and does not count as accepted expanded recovery: production key provisioning and deployed recovery verification remain outstanding; weekly owner-held downloads, independent off-site storage, and capacity-safe retention also remain open.
- No production secret, merge or deployment was changed.

## Latest progress-sync checkpoint · 2026-12-16

- PR #401 roadmap branch exact head 185efc86ccd18afb403e949ed3370ff75cd055b1. The previously failing exact-head consistency workflow on f1ebd0387f89c4f6095d15b3dc39bd49d9c8bd68 identified stale generated section text: the canonical renderer computes S8 V2 as 12.00%, while the checked-in Markdown showed 11.50%. Rebuilt ROADMAP.md using Python 3.12 and scripts/roadmap.py; python scripts/roadmap.py --check exits 0.
- Structural validation: 13 sections, 209 parents, 329 subtasks, 538 unique task IDs. No roadmap task status, acceptance evidence, or percentage was changed in this renderer correction.
- Exact-head workflows on 185efc86ccd18afb403e949ed3370ff75cd055b1: commercial and frontend syntax passed; backend, security, browser-security and live-network checks are pending. The prior backend failure is corrected locally and awaits hosted verification.
- The owner worktree remains dirty and untouched. No merge or deployment occurred.

# AMLPro — master progress (persistent, resumable)

<!-- AUTO-GENERATED ROADMAP PROGRESS START -->
### Canonical task progress · updated 2026-12-16

Progress is status-weighted from stable task IDs; it is not a product accuracy or coverage claim.

| Register | Total | Weighted completion | Accepted | Testing | Code complete | In progress | Blocked | Not started |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Parent tasks | 209 | 38.76% | 60 | 3 | 0 | 62 | 0 | 84 |
| V1 parents | 59 | 100.00% | 59 | 0 | 0 | 0 | 0 | 0 |
| V2 parents | 150 | 14.67% | 1 | 3 | 0 | 62 | 0 | 84 |
| Subtasks | 329 | 2.04% | 0 | 2 | 0 | 17 | 0 | 310 |

| Section | Parent tasks | Parent weighted completion | Subtasks | Subtask weighted completion |
|---|---:|---:|---:|---:|
| S1 | 17 | 59.41% | 15 | 0.00% |
| S2 | 16 | 51.88% | 13 | 10.77% |
| S3 | 22 | 41.36% | 25 | 3.20% |
| S4 | 15 | 41.33% | 26 | 1.15% |
| S5 | 12 | 35.00% | 23 | 0.00% |
| S6 | 19 | 38.95% | 36 | 2.50% |
| S7 | 22 | 41.36% | 47 | 1.28% |
| S8 | 20 | 34.00% | 43 | 0.70% |
| S9 | 14 | 35.00% | 20 | 3.00% |
| S10 | 14 | 21.43% | 23 | 0.00% |
| S11 | 9 | 47.78% | 12 | 0.00% |
| S12 | 18 | 37.22% | 31 | 4.84% |
| S13 | 11 | 8.18% | 15 | 2.00% |

| Recent verified checkpoint | Commit | Local checks | Hosted CI | Summary |
|---|---|---:|---|---|
| S2.13 - 2026-12-16T23:21:08+00:00 | `ee5cb26b8248` | 1 | [AMLPro Trace Backend Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49083174011), [AMLPro Frontend Syntax Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49083173996), [AMLPro Commercial Entitlements Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49083174016), [AMLPro Security Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49083174020), [AMLPro Browser Security Check](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49083174035), [AMLPro Live Network Smoke Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49083174015) | Verified exact S2.13 PR #446 head ee5cb26b8248809fad8bea289df3266100fb5a5e. Windows focused asset registry and stablecoin-freeze tests passed 17/17 with one Starlette/httpx deprecation warning. All six exact-head hosted workflows passed: backend, frontend syntax, commercial entitlements, security, browser security and live-network smoke. The registry is source-backed and remains a bounded capability increment; this checkpoint does not establish full multi-network asset coverage or production acceptance. PR #446 is open/unmerged; S2.13 remains IN PROGRESS. |
| S2.12 - 2026-12-16T23:19:46+00:00 | `6833bec7fc8f` | 1 | [AMLPro Commercial Entitlements Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48996132822), [AMLPro Browser Security Check](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48996132661), [AMLPro Frontend Syntax Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48996132642), [AMLPro Security Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48996132650), [AMLPro Trace Backend Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48996132651), [AMLPro Live Network Smoke Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48996132658) | Verified current PR #403 head 6833bec7fc8f8eadb87c3e46afbbea4f1f83900d locally: tests/test_intel.py passed 35/35 with one Starlette/httpx deprecation warning. The code adds bounded in-flight history cancellation, provider-timeout versus trace-budget classification, and transfer/event identity fields for overlap deduplication. Five of six exact-head workflows passed; Tier-1 live smoke failed on external Ethereum history TimeoutError after 60,001 ms, so transaction lookup had no hash. BTC balance/history/transaction/trace passed; ETH balance and one-hop trace passed (45,003 ms); TRON balance/history/transaction/trace passed. All-registered and configured-source checks passed. This is a provider-latency observation, not a passing live acceptance result. S2.12 remains IN PROGRESS: complete provider fallback, caching permissions, and reliable history remain unverified; PR #403 is open/unmerged. |
| S2.11 - 2026-12-16T23:17:08+00:00 | `70bf8839e59e` | 1 | [AMLPro Browser Security Check](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49019459032), [AMLPro Commercial Entitlements Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49019458995), [AMLPro Frontend Syntax Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49019458972), [AMLPro Security Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49019459040), [AMLPro Live Network Smoke Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49019459086), [AMLPro Trace Backend Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49019459195) | Verified current S2.11 PR #428 head 70bf8839e59e497bade59a7e83983fb597e9f792, which includes PR #398 exact head 702ab07319b44888ff001a617dac6dc76c297872. Focused exact-head golden suites passed 8/8 locally. All six current #428 hosted workflows passed (backend, frontend syntax, security, browser security, commercial entitlement and live-network smoke). The related #398 current head has five successful workflows and a failed live-network smoke, recorded in the current PR audit table. Fixtures remain synthetic regression evidence and do not establish statistical tracing accuracy or real-provider completeness. Both PRs are open/unmerged; S2.11 remains IN PROGRESS pending independent dataset validation, review and production evidence. |
| S2.9 - 2026-12-16T23:12:36+00:00 | `5449f9d601a7` | 3 | not_run: Temporary combined integration commit; no hosted workflow runs attach to this commit. Exact PR #420 hosted results are separate; no exact-head combined workflow is represented. | Locally integrated S2.9 backend PR #420 exact head 85b1f226f81ae717ada0fbb3c170b74a3b7861e1 with S7.8 PR #406 exact head f14fc627012fc1b5e5cf0137eb37f750ef6c2fe1 and updated UI PR #421 head 399d577dc9b7cf7f976b636122a9986fc49904d3. Backend screening tests passed 17/17 with one deprecation warning; the combined screening UI suite passed 9/9, including presence, warning, fractional age and missing sync metadata cases. PR #420's separate exact-head six workflows were previously verified green; this combined temporary commit has no hosted CI. PRs #420/#421 remain open/unmerged and deployed API/UI verification remains outstanding. S2.9 remains IN PROGRESS. |
| S7.8 - 2026-12-16T23:12:36+00:00 | `5449f9d601a7` | 3 | not_run: This local integration commit combines three open PR heads and is not a hosted PR head. PR #406 and updated PR #421 have no hosted workflows on their current feature-base heads; no combined CI or production pass is claimed. | Temporary integration commit combines S7.8 PR #406 exact head f14fc627012fc1b5e5cf0137eb37f750ef6c2fe1, updated stacked UI PR #421 head 399d577dc9b7cf7f976b636122a9986fc49904d3, and S2.9 backend PR #420 exact head 85b1f226f81ae717ada0fbb3c170b74a3b7861e1. Screening UI test suite passed 9/9, covering match basis, unknown classification safety, sanitization freshness, warnings and missing metadata. Backend screening suite passed 17/17 with one Starlette/httpx deprecation warning. Current PRs remain open/unmerged; the #421 branch now contains the current #406 baseline. No combined hosted CI or production acceptance is claimed. S7.8 remains IN PROGRESS. |
| S12.10 - 2026-12-16T23:04:25+00:00 | `486c7e88e4d9` | 3 | not_run: PR #414 targets the feature branch from PR #411. Its current exact head has no hosted workflow runs; the local browser runner is blocked by the absent Playwright module. No exact-head hosted or browser pass is claimed. | Verified S12.10 at the current PR #414 head 3b43aba1159de79707584c3b9d70176510c56e0b, integrated locally with its required PR #411 base head a67da93ae23377a793374998b1268f4e8c201fd0. Backend demo and homepage regressions passed 16/16 with one Starlette/httpx deprecation warning. Node syntax checks for ffloader.js, home.js and tour.js and git diff --check passed. Browser runner backend/scripts/browser_demo_loader.cjs was attempted but could not execute because the local environment does not have the Playwright Node module; this is not a browser test pass. PR #414 has no hosted runs on its current feature-base head and remains open/unmerged. S12.10 stays IN PROGRESS pending runnable browser verification, review, authorized integration and production checks. |
| S6.9 - 2026-12-16T23:01:33+00:00 | `51d66d45c570` | 3 | not_run: The combined integration commit exists only in a temporary detached worktree. Exact-head CI for PR #483 and PR #456 is recorded separately; no hosted workflow run is claimed for this local merge commit. | Temporary detached integration tree includes exact backend PR #483 head 480fcae7e09287f856afb2a6745849c52b367008 and exact UI PR #456 head c78987ffe5d181028a558101d204929c5c958897. Backend monitoring/group tests pass 26/26 with one Starlette/httpx deprecation warning. UI current-page grouping/confirmation suite passes 4/4; server-side group/priority API suite passes 5/5; monitoring.js syntax check and git diff --check pass. Both PRs remain open/unmerged; their separate six-workflow exact-head CI sets passed, but no hosted run is claimed for this temporary combined commit. S6.9 remains IN PROGRESS pending review, authorized integration, broader end-to-end/tenant verification and production acceptance. |
| S6.9 - 2026-12-16T22:48:28+00:00 | `480fcae7e092` | 2 | [AMLPro Commercial Entitlements Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49882487056), [AMLPro Frontend Syntax Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49882487019), [AMLPro Browser Security Check](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49882488045), [AMLPro Security Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49882487247), [AMLPro Trace Backend Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49882486973), [AMLPro Live Network Smoke Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49882487395) | PR #483 backend alert grouping, priority explanation, audited overrides and suppression test correction verified at exact head 480fcae7e09287f856afb2a6745849c52b367008. Windows focused monitoring/group regression: 26 passed, 1 Starlette/httpx deprecation warning; pinned Super Admin RBAC test follow-up: 1 passed, same warning. All six exact-head workflows passed: backend (Linux and Windows, 1,139 each), frontend syntax, browser security, security, commercial entitlements and live smoke. Complementary UI PR #456 remains open at c78987ffe5d181028a558101d204929c5c958897; its six exact-head workflows passed and prior local UI/group checks were 9/9. Parent S6.9 remains IN PROGRESS: the two PRs are unmerged and API/UI end-to-end integration, full acceptance review and production verification remain outstanding. The full local regression run reported one RBAC matrix failure; isolated rerun passed, so the broader failure is recorded for follow-up rather than represented as a clean full suite. |
| S6.8 - 2026-12-16T22:44:43+00:00 | `25ff28cf53e9` | 3 | not_run: PR #467 targets feature branch feat/s6-8-per-watch-health. No hosted workflows are attached to exact head 25ff28cf53e91d6fb36bb0863e23e809937fc37b. Dependency PR #444 exact head ee644e44d3f9507327e55275a74b93b49e68bf1a has six successful hosted workflows. | Revalidated S6.8 on combined UI PR #467 head, which contains backend PR #444 exact head ee644e44d3f9507327e55275a74b93b49e68bf1a as an ancestor. Per-watch backend tests pass 6/6 and UI tests pass 6/6; syntax and diff checks pass. GitHub reports no hosted workflow on #467 feature-base head; all six hosted workflows on #444 are green. Task remains IN PROGRESS pending main-targeted integrated CI, review and production verification. |
| S4.8 - 2026-12-16T22:41:59+00:00 | `a9a348658020` | 2 | [AMLPro Frontend Syntax Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49113731965), [AMLPro Commercial Entitlements Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49113732020), [AMLPro Security Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49113732018), [AMLPro Browser Security Check](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49113732007), [AMLPro Live Network Smoke Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49113731981), [AMLPro Trace Backend Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49113732006) | Revalidated the current NFT identifier UI at PR #440 exact head. Focused tests pass 5/5, including exact large-string/zero ID handling and no ownership inference; all six exact-head hosted workflows pass. PR remains open/unmerged and S4.8 remains IN PROGRESS because this is an EVM UI slice, not full multi-network NFT coverage or production acceptance. |
| S2.16 - 2026-12-16T22:39:29+00:00 | `bb9797bbde50` | 1 | [AMLPro Browser Security Check](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49916507671), [AMLPro Live Network Smoke Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49916507595), [AMLPro Security Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49916507421), [AMLPro Trace Backend Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49916507282), [AMLPro Frontend Syntax Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49916507137), [AMLPro Commercial Entitlements Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49916507123) | All six exact-head hosted workflows are now successful on backend PR #457 at this provider-fixture commit. Focused provider-contract/chain regressions pass 139/139. The dependent PR #478 combined stack also passed local backend and UI regressions but has no hosted run because it targets a feature base. This verifies the added Litecoin fixture and exact-head backend checks, not every registered provider raw schema or production coverage; task remains IN PROGRESS. |
| S4.7 - 2026-12-16T22:38:41+00:00 | `787e6ced2df1` | 3 | [AMLPro Trace Backend Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49675415479), [AMLPro Frontend Syntax Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49675415518), [AMLPro Security Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49675415409), [AMLPro Browser Security Check](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49675415615), [AMLPro Commercial Entitlements Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49675415405), [AMLPro Live Network Smoke Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49675415511), [AMLPro ChainGate RPC Probe](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49675415449) | Revalidated provider-backed contract evidence at PR #439 exact head. Focused backend tests pass 2/2 and contract UI tests pass 7/7. Six standard hosted workflows pass. The separate free ChainGate probe failed on Arbitrum receipt/log calls with HTTP 429 (four of five RPCs live, one rate-limited; no history API); no paid fallback was used. S4.7 remains IN PROGRESS. |
| S4.6 - 2026-12-16T22:36:25+00:00 | `263db80fe1e4` | 2 | [AMLPro Frontend Syntax Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49120082406), [AMLPro Commercial Entitlements Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49120082317), [AMLPro Security Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49120082329), [AMLPro Browser Security Check](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49120082341), [AMLPro Live Network Smoke Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49120082385), [AMLPro Trace Backend Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49120082388) | Revalidated PR #437 transaction summary at current exact head. Focused UI tests pass 7/7 and all six exact-head hosted workflows pass. The page preserves technical and raw panels; receipt/production verification and review remain, so S4.6 stays IN PROGRESS. |
| S9.9 - 2026-12-16T22:35:16+00:00 | `75b08cbbdfcc` | 3 | [AMLPro Commercial Entitlements Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49668726106), [AMLPro Frontend Syntax Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49668726166), [AMLPro Security Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49668726077), [AMLPro Browser Security Check](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49668726247), [AMLPro Live Network Smoke Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49668726130), [AMLPro Trace Backend Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49668726112) | Revalidated the deterministic case handover at PR #488 exact head. Backend case/LLM/report regressions pass 40/40; case assistant UI tests pass 2/2; all six exact-head hosted workflows pass. PR remains open/unmerged; review and production verification remain, so task stays IN PROGRESS. |
| S9.7.01 - 2026-12-16T22:33:32+00:00 | `256aae59dd8b` | 1 | not_run: PR #461 combined head 256aae59dd8b87b23fb1c227b9dc1746af4b7125 targets feature branch feature/s9-7-evidence-linked-next-steps; no hosted workflow is attached to this exact head. PR #460 backend dependency separately passes six exact-head workflows. | Verified the bounded missing-target-path work included in current UI stack PR #461 head, which contains current backend PR #460 head b9aebd887c548a5bba34d5df58d3f5c2e881dfb2. The implementation reports a next step only when a target was requested and not reached and states bounded non-observation is not proof of no connection. Focused backend regressions pass 42/42. Subtask remains IN PROGRESS pending hosted verification on the combined head, integration, review and production validation. |
| S9.7 - 2026-12-16T22:32:19+00:00 | `256aae59dd8b` | 3 | not_run: PR #461 targets feature branch feature/s9-7-evidence-linked-next-steps. No hosted workflows are attached to exact head 256aae59dd8b87b23fb1c227b9dc1746af4b7125. The current backend base PR #460 at b9aebd887c548a5bba34d5df58d3f5c2e881dfb2 has six successful exact-head workflows. | Refreshed dependent UI PR #461 to include current backend PR #460 head b9aebd887c548a5bba34d5df58d3f5c2e881dfb2; exact ancestry is verified. Combined backend regressions pass 42/42 and evidence-gap UI tests pass 7/7. GitHub reports no hosted workflows on updated feature-base head. PR #460 now records its latest six green exact-head workflows. Parent remains IN PROGRESS; S9.7.01 and production acceptance remain open. |
| S9.6 - 2026-12-16T22:29:33+00:00 | `068c319d14a6` | 3 | [AMLPro Frontend Syntax Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49901464151), [AMLPro Commercial Entitlements Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49901464114), [AMLPro Security Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49901463497), [AMLPro Trace Backend Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49901463499), [AMLPro Live Network Smoke Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49901463474), [AMLPro Browser Security Check](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49901463700) | Reconciled PR #462 exact head with all six current hosted workflows green. Focused backend evidence/screening/investigation tests pass 57/57 and assistant UI suites pass 15/15. The selected graph-path explanation test confirms that path explanations are still explicitly unavailable, so S9.6 remains IN PROGRESS along with review/integration and production verification. |
| S7.14 - 2026-12-16T22:28:11+00:00 | `a8f9a9ce8336` | 3 | not_run: PR #481 targets feature branch feat/s7-14-source-category-divergence. No hosted workflows attach to exact head a8f9a9ce8336cb1ee9960198d7e09b6f255936fa. PR #480 dependency at exact head 402cb3be8037c7be2e49263499cc10f4fe2389d4 has six successful hosted workflows, recorded separately in task evidence. | Validated the S7.14 dependency stack. PR #481 UI head includes PR #480 backend exact head 402cb3be8037c7be2e49263499cc10f4fe2389d4 as an ancestor. Backend regressions passed 15/15 and UI tests passed 8/8; all six exact-head hosted workflows on backend PR #480 passed. PR #481 has no hosted workflows on its feature-base head. S7.14 remains IN PROGRESS pending main-targeted integrated checks, review and production verification. |
| S7.13.01 - 2026-12-16T22:26:45+00:00 | `62dc45b7eb13` | 3 | not_run: PR #472 targets feature branch feature/s7-13-attribution-dispute-intake. No hosted workflows are attached to exact head 62dc45b7eb13ba793fa2025c363faea93227f375. | Verified dependent UI PR #472 against current backend base PR #464 at 8ec10b24b473856562b3e293084643e7bc8a66f6; the current backend base is an ancestor of the UI head. Dispute/label-usage backend regressions passed 13/13 and UI tests passed 12/12. PR #472 has no hosted workflow run on this feature-base head. Risk reevaluation, integration and production acceptance remain; subtask remains IN PROGRESS. |
| S7.10 - 2026-12-16T22:24:30+00:00 | `d7d5623cf35e` | 3 | [AMLPro Live Network Smoke Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49678620681), [AMLPro Trace Backend Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49678620597), [AMLPro Security Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49678620547), [AMLPro Commercial Entitlements Tests](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49678620652), [AMLPro Browser Security Check](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49678620540), [AMLPro Frontend Syntax Checks](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49678620533) | Reconciled backend PR #463 and dependent UI PR #465: PR #465 contains PR #463 as an ancestor and adds only the UI/test files, so the branch stack is sequential rather than duplicate backend implementation. On exact PR #465 head, focused disposition/launch-scope/intel backend tests pass 43/43 and UI tests pass 9/9; all six hosted workflows pass. S7.10 remains IN PROGRESS while open PR review and required production audit-history verification remain. |

Tracked scope: 209 parents + 329 subtasks = 538 unique entries.
<!-- AUTO-GENERATED ROADMAP PROGRESS END -->

## Current Expanded V2 checkpoint · 2026-12-16 · PR #401

The canonical task dashboard above is generated from `docs/roadmap/roadmap.json` by `scripts/roadmap.py`. Running the generator refreshes both `ROADMAP.md` and this dashboard; `python scripts/roadmap.py --check` verifies both generated views. Per-task CI or implementation evidence must still be reconciled in the JSON from verified sources before changing status.

A structural scan found evidence text for each accepted parent; it did not re-run every historical test or production check. No accepted status or prior acceptance evidence is changed by dashboard generation. Duplicate IDs are rejected by the renderer.

**Verified task transitions.** S8.7 and S8.7.01 moved from IN PROGRESS / NOT STARTED to CODE COMPLETE after PR #447 exact head `f022d0b28b079d7a1b2a9fdbd0e34ea4abc6cdc2`: focused Node tests passed 13/13 and all six exact-head workflows passed (backend 49069973764; security 49069973789; frontend 49069973831; commercial 49069973763; browser 49069973747; live network 49069973761). PR #447 is open and unmerged. Review/integration and authorized production verification remain; this is not ACCEPTED. The timeline shows only persisted case records, labels unknown chronology, and does not claim a complete history of unpersisted OSINT lookups or blockchain events.

S6.8 remains IN PROGRESS. Backend PR #444 exact head `ee644e44d3f9507327e55275a74b93b49e68bf1a` passed six workflows (backend 49039139501; security 49039139481; frontend 49039139507; commercial 49039139474; browser 49039139479; live 49039139490). Dependent UI PR #467 exact head `25ff28cf53e91d6fb36bb0863e23e809937fc37b` passed focused Node tests 6/6 and syntax checks; the branch-targeted lookup returned no hosted workflows. UI integration and main-targeted CI remain outstanding. Stale active highlighting was cleared; neither PR is accepted.

**BitcoinHeist work status:** UCI 526 remains a quarantined candidate; its prior saved activity heartbeat was stale and no active agent/workflow was verified at the checkpoint. The official UCI page declares CC BY 4.0; review of underlying study attribution/rights is not complete. A local ZIP CRC check and streaming parse observed 2,916,697 address/time-window records, 2,631,094 valid unique Bitcoin addresses, 41,413 ransomware-labelled observations over 20,849 addresses, 2,875,280 valid white-labelled observations over 2,610,245 addresses, four invalid-address rows, zero duplicate valid full rows, and zero repeated valid (address, year, day) keys. “White” is not confirmed safe; labels are historical through 2018. Dataset archive checksum computed locally: `CDF3BB34199367B08285CF7F9C1DB06C4A262D353AA596055E97DB77F4514E5B`; UCI-published checksum not found.

**Importer/storage gate:** existing `backend/app/intel/labels.py` Super Admin import reads uploads into memory, caps them at 5 MiB, accepts CSV/JSON, and inserts rows individually; the 235,882,597-byte CSV cannot use this importer. Railway read-only inventory shows a configured **500 MB** persistent volume mounted at `/var/lib/amlpro`. The observed service disk metric (0.092676096 GB current) is not documented as mounted-volume consumption, so free volume headroom is unknown. No production database was queried or modified. Do not import until upstream permission, approved-source overlap, measured volume headroom, backup capacity, quotas, a streaming/dry-run path, and address-disjoint/temporal evaluation are resolved. No training or accuracy improvement has been measured.

The one-off parser is not yet a committed, reproducible ingestion test. No raw dataset, customer data, credentials, or temporary local path was committed. The exact-hosted #401 status recorded below applies only to the prior branch head; the current JSON/Markdown update must be checked at its exact head.

**Previous #401 exact-head observation:** on `69fb26a516668ef0843e59e0289014e56090ed25`, frontend, security, browser, commercial, and live-network runs passed (49648545296, 49648545298, 49648545337, 49648545324, 49648545412); backend run 49648545226 was still in progress at observation. This is not CI evidence for later commits.

The shared local workspace remains dirty with owner changes and was not modified. No main merge, production deployment, risk-model activation, or additional expenditure occurred.

## PR reconciliation checkpoint · 2026-12-16

- PR #396 overlaps PR #401 in `ROADMAP.md` and `scripts/roadmap.py`. Its exact recorded run 48985342245 failed the same generated-Markdown consistency test on Linux and Windows; Linux had 1 failed, 1,132 passed, 1 warning, while Windows showed the S5 V2 generated value as 22% versus checked-in 23%. PR #401 contains the corrected artifact on its current branch. PR #396 remains open/unmerged; no closure or merge action was taken.
- No parent or subtask status is changed by this dashboard automation. Open PR, commit, test and CI evidence must be explicitly reconciled to the relevant task record; passing CI alone does not mark acceptance.

## Automated progress checkpoint · 2026-12-16

- `scripts/roadmap.py` now derives a machine-readable `progress_summary` from stable parent and subtask IDs, then regenerates `ROADMAP.md` and the marked task dashboard block in this report. It does not infer or change task statuses from an open PR or green workflow; implementation/CI evidence still must be verified and entered in the relevant JSON record.
- `python scripts/roadmap.py` and `python scripts/roadmap.py --check` passed locally with Python 3.12. `backend/tests/test_roadmap.py` passed **12 tests** on Windows. The tests validate parent/subtask calculation and both generated artifacts.
- Register unchanged: 209 parents, 329 subtasks, 538 unique IDs. Status-weighted parent progress remains 38.71% (V1 100.00%, V2 14.60%); subtask progress remains 0.91%. No task status or acceptance evidence changed.
- PR #396’s failure is confirmed from run 48985342245 logs: Linux failed only `test_roadmap_md_is_in_sync_with_the_json` (1 failed, 1,132 passed, 1 warning); Windows showed the same generator mismatch, including S5 V2 22% versus 23%. The overlapping PR remains open and unmerged.
- Exact-head CI for this automation is pending until the pushed commit SHA is known. No main merge or deployment occurred.
- Follow-on S7.14 verification: PR #480 head `402cb3be8037c7be2e49263499cc10f4fe2389d4` remains open with all six exact-head workflows successful. Dependent PR #481 head `802c6a91455a1b53b41a9e7a469e14e92ff52e13` was checked out in the isolated temporary clone; `node --check frontend/intelreview.js` and `node --test scripts/tests/test_label_divergence_ui.cjs` passed (8/8). PR #481 has no hosted runs because it targets #480. S7.14 remains IN PROGRESS, not accepted; its evidence now records this head and result without claiming the branch-only test file exists on PR #401.
- Follow-on S7.10 verification: backend PR #463 current head `1c980882bd17145a2d8fce009d9c417f74885a7d` and UI PR #465 current head `0d1614a39a5cb5513f2c7c43ca53a1157d9c9018` each have six successful hosted workflows. On exact UI head #465, Windows `node --check frontend/screening-dispositions.js` and `node --test scripts/tests/test_screening_dispositions_ui.cjs` passed (9/9). #465 targets `main` rather than #463; API/UI combined integration remains unverified, so S7.10 stays IN PROGRESS.
- Follow-on S7.11 verification: backend PR #466 current head `ff7f9259380ee0bdba1ed579f643f3ba2e2b9180` has six successful exact-head workflows. UI PR #471 current head `3ca9bc6fdf755fe9729526ffeafef86094daf6d0` passed Windows `node --check frontend/risk-history.js` and `node --test scripts/tests/test_risk_history_ui.cjs` (8/8). PR #471 has no hosted runs because it targets the feature base at `23758da586df19843ae024592ef7c3d5d8176d0f`, older than #466's current head; refresh and combined API/UI verification remain. S7.11 stays IN PROGRESS.
- Follow-on S7.13 verification: backend PR #464 current head `e8554d3edc547d0e1afdf244e31d0de5a602b9b1` has six successful exact-head workflows. UI PR #472 current head `0893fb25498e42a0dd69d7c61df92d4dac6fd424` passed Windows `node --check frontend/label-disputes.js` and `node --test scripts/tests/test_label_disputes_ui.cjs` (10/10); no hosted runs are attached. #472 targets older backend head `3b6bdc5d0a367af9e6c589000926db75f1d75a27`; refresh and combined integration remain. S7.13 and S7.13.01 remain IN PROGRESS.
- Follow-on S7.8 verification: PR #406 exact current head `f14fc627012fc1b5e5cf0137eb37f750ef6c2fe1` has six successful hosted workflows; on Windows, `node --check frontend/screening.js` and `node --test scripts/tests/test_screening_ui.cjs` passed (6/6). The roadmap records current evidence and leaves S7.8 IN PROGRESS because source-date/match-basis semantics and review coverage remain incomplete and the PR is unmerged.
- Follow-on S7.12 verification: PR #453 current exact head `363495df7d0beeaea18cb84c40424c0b24897089` has six successful hosted workflows. On Windows, `node --check frontend/playbooks.js` and `node --test scripts/tests/test_typology_library_ui.cjs` passed (6/6). PR remains open/unmerged; S7.12 stays IN PROGRESS pending remaining source-backed typology acceptance.
- Follow-on S6.9 verification: PR #483 exact head `a73552d24633845b2900fea371826431fddcf7ce` and PR #456 exact head `c78987ffe5d181028a558101d204929c5c958897` each passed six hosted workflows. On #483, `python -m pytest tests/test_monitoring_groups.py -q` passed 5 with 1 warning. On #456, `node --check frontend/monitoring.js` and `node --test scripts/tests/test_monitoring_grouping_ui.cjs scripts/tests/test_monitoring_priority_groups_ui.cjs` passed 9/9. Both PRs remain open/unmerged; API/UI tenant integration remains. S6.9.03 moved from NOT STARTED to IN PROGRESS based on the implementation and tests; overall S6.9 stays IN PROGRESS.
- Follow-on S2.16 verification: backend PR #457 exact head `709f72ecdfbc46382f8debc091fdc0499d6adec0` has six successful hosted checks, Linux/Windows each 1,188 passed/1 warning. Dependent UI PR #478 current head `2a5e7ad6d36588c180af75f99212907abb501ab0` is based on #457's same exact commit and has no hosted runs. Windows `node --check frontend/history-coverage-ui.js`, `node --check frontend/intel.js`, and `node --test scripts/tests/test_history_coverage_ui.cjs` passed (11/11). S2.16 remains IN PROGRESS because raw provider schema drift fixtures and production validation are missing.
- Follow-on S6.8 verification: PR #444 exact head `ee644e44d3f9507327e55275a74b93b49e68bf1a` has six successful exact-head workflows. Dependent PR #467 exact head `25ff28cf53e91d6fb36bb0863e23e809937fc37b` passed Windows `node --check frontend/monitoring-health.js` and `node --test scripts/tests/test_monitoring_health_ui.cjs` (6/6); no hosted runs are attached because it targets #444. Both remain open/unmerged; S6.8 stays IN PROGRESS pending integration and production evidence.
- Follow-on Explorer verification: S4.6 PR #437 exact head `263db80fe1e409683e99d0eb165754e7719b59ee`, S4.7 PR #439 exact head `0e61cfbcf1c4672aa3d6280158d37562af4b0b0f`, and S4.8 PR #440 exact head `a9a3486580203aa815797dff9e8055018d0e7db3` each have six successful hosted workflows. On Windows, all syntax checks passed; focused commands `node --test scripts/tests/test_tx_views_ui.cjs` (7/7), `node --test scripts/tests/test_contract_evidence_ui.cjs` (6/6), and `node --test scripts/tests/test_nft_transfer_ui.cjs` (5/5) passed on their respective exact heads. All PRs remain open/unmerged; S4.7 backend API evidence gaps remain, and none is marked accepted.
- Follow-on S12 verification: PR #405 exact head `05f852330f3be57a7f4b18e0aab392107c6d32b0`, #411 `2795590f33d802a7f17c8ee86029eb48eb059c9f`, #414 `3eaddb8d18b69561d962dbece59045ed252e145d`, and #473 `a6ed5529627a23ddcd427223385d71623f295e34` each have six successful hosted workflows. Focused Windows checks: #405 `node --check frontend/casereport.js`, `node --check frontend/sitefooter.js`, `node --test scripts/tests/test_legal_ui.cjs` (6/6); #411 `node --check frontend/tour.js`, same Node suite (6/6), and `python -m pytest tests/test_home_tour.py -q` (12 passed, 1 warning); #414 `node --check frontend/ffloader.js` and `python -m pytest tests/test_home_demo.py -q` (2 passed); #473 `node --test scripts/tests/test_public_entry_paths.cjs` (4/4). All remain IN PROGRESS because the PRs are open/unmerged or production acceptance is outstanding.


## Verified roadmap checkpoint ? 2026-12-16 ? S7.13 evidence refresh

- Reconciled S7.13 and S7.13.01 to current GitHub heads: backend PR #464 `8ec10b24b473856562b3e293084643e7bc8a66f6` is open/unmerged with six successful exact-head workflows and a 1,146-test full backend run (1 warning); dependent UI PR #472 `62dc45b7eb13ba793fa2025c363faea93227f375` is open/unmerged, based on #464, with 12 focused UI tests passing and no hosted run on its feature-branch base.
- Removed an invalid repository-local evidence path for a test that exists only on the dependent PR branch. No task status changed; dependent risk reevaluation, combined review and production acceptance remain.
- Ran `py -3.12 scripts/roadmap.py`, `py -3.12 scripts/roadmap.py --check`, and `backend/tests/test_roadmap.py`: 12 passed. Structural register remains 209 parent tasks + 329 subtasks = 538 entries.
- Verified parent weighted progress 38.61% (V1 100.00%, V2 14.47%) and separate subtask weighted progress 1.25%. No acceptance or progress percentage was inferred from an open PR or CI alone.

## Current PR and evidence reconciliation ? 2026-12-16

- Audited every task/subtask record for evidence presence and stable ID uniqueness: 209 parents + 329 subtasks = 538 entries; all non-NOT-STARTED records have evidence. Queried the 91 distinct PRs referenced by task evidence: 76 are open and 15 are merged. Current PR head SHAs were checked; exact-head workflow results were queried for all 91 heads.
- Refreshed stale task evidence on S2.8, S2.9, S7.21, S7.21.05, S11.5, S12.16, S12.16.01/.02 and S12.20/.01/.02/.05. No task status or percentage changed. Current exact-head backend PR #425 checks pass; its predecessor #404 overlaps the same core files and has a public-provider smoke failure (Ethereum history/trace timeout and TronGrid HTTP 429). The candidate UI branches touch the same files, and S11.5 PR #477 still targets the older #404 base; integration with #425 remains unverified.
- Current PR #406 exact-head checks all pass; it remains open/unmerged. PR #411 exact-head checks all pass; it remains open/unmerged. PR #401 is now at `6b7dfbbbaeb73987fc4225903e5f496e1db5e387`: frontend, security, commercial and browser checks passed; backend and live-network checks were in progress when recorded. No hosted results are claimed for feature-base PRs without runs.
- Historical live/ChainGate failures inspected from job logs are provider constraints (Ethereum timeouts, TronGrid HTTP 429 and ChainGate HTTP 429); they are retained as failures and are not treated as code regressions or ignored. Some merged PRs also have historical smoke failures; they do not erase separate documented production acceptance evidence.
- Roadmap generator/check and 12 roadmap tests passed at the prior checkpoint. Scope and current weighted progress remain 538 entries, parents 38.61% (V1 100.00%, V2 14.47%) and subtasks 1.25%. No statuses were promoted from CI alone.

## Exact-head CI evidence checkpoint ? 2026-12-16 17:43 UTC

- Added current exact-head workflow outcomes to 37 task/PR evidence records across 30 parent/subtask IDs. This includes run IDs and success, failure or in-progress state; task statuses and all calculated percentages are unchanged.
- Current PR #401 documentation head at the time of this checkpoint was `87c49819cdf9ce3a3c86ebc5fb86198a7ba2f726`: frontend, security, browser, commercial and live-network workflows passed; backend run 49861884767 was still in progress. This check is for that exact head only.
- All 91 PRs referenced by the task register had their current head and workflow state queried. 76 are open and 15 are merged; feature-base PRs with no workflows remain explicitly unverified for hosted integration. Failed live/ChainGate runs were retained as failures, with inspected logs showing public-provider timeouts/rate limits rather than a passing result.
- Parent/subtask scope remains 209 + 329 = 538; parent progress 38.61% (V1 100.00%, V2 14.47%), subtask progress 1.25%. No status was promoted from CI alone.

## S2.8 / S11.5 dependency integration checkpoint ? 2026-12-16 17:51 UTC

- Existing PR #477 was retargeted from PR #404 to PR #425 branch `feat/s2-8-health-job-history-telemetry` at `c2e5ebb4730bfabb2a8e9bed33b4235395a98c30`. GitHub confirms #477 head `0648debabaadcf1edc2fc9ba4041ba78c3c8b543`, open/unmerged/mergeable. No hosted workflow is attached to that feature-base PR.
- Replayed the ten unique #477 UI commits onto an isolated worktree based on #425. Focused UI tests passed 10/10; focused backend health-history/scheduler tests passed 15/15 with one deprecation warning; JS syntax and diff checks passed. Full backend suite evidence remains on #425 exact head, not the combined tree.
- S2.8 and S11.5 remain IN PROGRESS pending review, authorized eventual integration, hosted verification on an eligible main-targeted candidate, and production scheduler/health verification. No code was merged or deployed.

## Resume procedure (Expanded V2)

1. Inspect the existing worktree and branch before changing files; preserve all uncommitted owner changes.
2. Verify the repository remote, current `origin/main`, open feature branches/PRs, exact-head CI, and the current task checkpoint.
3. Use `ROADMAP.md` and `docs/roadmap/roadmap.json` as the authoritative Expanded V2 task queue. Check dependencies and existing PRs before selecting the highest-priority eligible task.
4. Treat an active task row as current only when its agent/workflow metadata has a recent verified checkpoint. Keep active highlighting limited to those exact rows.
5. Run the actual roadmap generator and consistency tests for roadmap edits; run focused, regression, security and platform checks for code changes. Record exact commit SHAs and workflow links.
6. Update the task register and this checkpoint at meaningful transitions. Keep implementation, testing, merge, and production acceptance distinct.
7. Use isolated task branches and focused PRs. Never merge to `main` or deploy without explicit owner approval; do not push directly to protected `main`.

Current status vocabulary is defined by the Expanded V2 roadmap:

| Status | Meaning |
|---|---|
| NOT STARTED | No implementation work has begun |
| IN PROGRESS | Active analysis or implementation is underway |
| CODE COMPLETE | Implementation exists; acceptance checks remain |
| TESTING | Required automated or real-data checks are running |
| BLOCKED | A named dependency, security issue or owner decision prevents progress |
| ACCEPTED | Acceptance criteria, tests, review and authorized merge are satisfied |

"Production verified" is never claimed without a deployment check (see `AMLPRO_DEPLOYMENT_STATUS.md`).

## Owner directives in force

These directives define scope and limits for all work:

- **Free by default.** No paid API key or subscription is mandatory for core investigation. Free keys are optional enhancements.
- **Disabled networks.** Base, Polkadot and Monero are disabled by default and their code is kept. Sui is also disabled by default, for a technical reason (see below).
- **Honest status.** Network states are LIVE, PARTIAL, DEGRADED, OFFLINE and DISABLED. A responding RPC alone is never LIVE.
- **Sanctions scope.** Screening covers blockchain addresses and transactions only. AMLPro Academy is out of scope.
- **Merges:** current owner instruction (2026-12-12): no protected-main merge and no production deployment without explicit owner approval. This supersedes earlier merge authorization recorded in historical checkpoints.
- **Hard prohibitions:**
  - no production deploy by the agent (the owner deploys on Railway);
  - no change to production Railway variables or secrets;
  - no paid services;
  - no blockchain signing or transfers.

## Milestone history (this branch)

| # | Milestone | Commit(s) | Evidence | Status |
|---|---|---|---|---|
| M1 | Evidence-based completion scorecard | `937000a`, `4841171` | `AMLPRO_COMPLETION_SCORECARD.md` | DONE |
| M2 | Keyed matrix in CI using the owner's GitHub secrets (values never printed) | `6f3f6ac` | run 47627288529 | DONE |
| M3 | EVM sample discovery and per-source history diagnosis | `ca75c6c`, `e1718ee` | run 47627538016 exposed a false BSC LIVE | DONE |
| M4 | Fix the false-empty BSC/Sonic history (Blockscout PRO only for chains it indexes) | `b50354e` | run 47628331456: Sonic LIVE with 7 real transfers; BSC honestly PARTIAL | DONE |
| M5 | `AMLPRO_DISABLED_NETWORKS` (default `base,polkadot,monero`), code kept, DISABLED status in APIs | `b50354e`, `d18307a` | `test_disabled_networks_*` | DONE |
| M6 | Keyless probe of 38 EVM chains | `b50354e`, `fed90ee` | run 47629287274: 15 KEYLESS, 4 free-key-only | DONE |
| M7 | 15 keyless EVM networks, free RPC failover, per-host circuit breaker | `d18307a` | run 47629865736: keyless 27/35 LIVE | DONE |
| M8 | Pruned-RPC transaction fallback (Blockscout / Routescan proxy), head margin, wider discovery | `b4da30f` | run 47630639608: Mantle, Fuse, Rootstock, Boba, Metis, Flare and Manta LIVE | DONE |
| M9 | Sui and Aptos adapters (keyless) | `0a17168` | run 47630639608: Sui OFFLINE (JSON-RPC removed upstream), Aptos RATE_LIMITED (anonymous indexer 429) | DONE (code) / see M10 |
| M10 | Sui disabled by default; Aptos node-API history fallback; persistent progress docs | `2746714` | run 47631467540: keyless 30/36 LIVE, keyed 34/36 LIVE; Aptos PARTIAL (not RATE_LIMITED) | DONE |
| M12 | PR #147 merged into `main` by the owner; free Railway domain `amlpro-intelligence.up.railway.app` | `049453d` | Railway ACTIVE; `/api/v1/public/networks` serves the new network list (owner screenshot) | DONE |
| M13 | PR #156 merged (`29063a2`) and deployed ACTIVE on Railway (owner screenshot) | `29063a2` | CI green on main; manual deploy | DONE |
| M14 | Owner instruction "khud kro sab task" (do all tasks yourself): merged feature PRs #151→#133 (investigator workspace layout), #148 (Safe monitor), #152 (evidence register), #153 (execution forensics), #154 (bridge evidence), #150 (explorer utilities; test updated for disabled Monero). Before merging, all 7 were trial-merged on main: 535 tests pass, JS syntax OK | `fac6141`, `a5ce6df`, `e1f645f`, `51f2c8a`, `2812dd4`, `e26f31d`, `374250c` | main `374250c`: backend tests, security and frontend syntax success; Playwright 1366/390 px: home shows 36 networks, no overflow | DONE (main) / PENDING (Railway deploy) |
| M15 | Merged #146 (wallet history pagination; conflicts resolved, `7669f65`) and #155 (ChainGate optional RPC, merged with breaker/failover; ChainGate unused without a key) | `af320d5`, `6a940f3` | Main CI on `6a940f3`: backend tests, security, frontend syntax, entitlements all success; 581 tests locally | DONE (main) / PENDING (Railway deploy) |
| M16 | DeFi intelligence (matrix #9): receipt decoding of 17 events, evidence-based attribution, 183-entry official pack (Uniswap, Aave, Balancer), dashboard card | `3f056b9` (PR #158) | Live job 146053012609: 6 networks decoded on real transactions | DONE |
| M11 | Feature parity matrix (18 capabilities, evidence, gaps) | `b4da30f`, `2746714` | `AMLPRO_FEATURE_MATRIX.md` | DONE |

| M17 | Bounded EVM call-frame gas profile and receipt-level fee details; provider failure leaves fee unavailable | PR #197 merged as `9a0c9fe` | Feature regression tests and the six required CI workflows passed before merge; gas profiler is on main | DONE |

Earlier cycles (1–18: #136–#142 slices, PRs #146–#154, scorecard) are recorded in `AMLPRO_MASTER_EXECUTION_STATUS.md`.

| M19 | PQ5 workspace overview redesign: responsive investigation shortcuts to wallet, transaction, fund-flow, and screening workflows; remove stale hard-coded network count | PR #202 merged as `fdd779e`; `backend/tests/test_internal_links.py` and desktop/mobile `scripts/ui_sweep.js` assertions | All six workflows green (runs 47756745485–47756745836); code complete, owner deployment and live acceptance pending | DONE |

| M18 | BSC keyless RPC history failover and broad-log refusal handling | PR #201, head `7cdc40b` | Core backend/security/browser/frontend/entitlement/live-smoke checks passed; live BSC source returned HTTP 429 and optional ChainGate probe was rate-limited (HTTP 429); keep BSC PARTIAL and PR open | TESTING |
| M20 | PQ9 BNB event-assisted monitoring with history-derived alerts and polling fallback | PR #205 merged as `36042e2`; branch `codex/bsc-monitor-websocket-events-pq9` | Six CI workflows green on final PR head `762bec5`; backend and entitlement suites each passed 721 tests. No live WSS event or production acceptance recorded; PQ9 remains PARTIAL. | TESTING |

| M21 | PQ10 sourced label expansion: Bitcoin mining-pool payout addresses | PR #206 code head `126ded0` (branch `codex/bitcoin-mining-pool-labels-pq10`) | All six workflows green (runs 47870365816, 47870365914, 47870366136, 47870365867, 47870366071, 47870365783); backend suite 722 passed. Static 2026-06-30 snapshot; the broader label-coverage gap remains. | TESTING |

| M21 | PQ10 sourced label expansion: Bitcoin mining-pool payout addresses | PR #206 (branch `codex/bitcoin-mining-pool-labels-pq10`) | 201 entries pinned to MIT upstream commit `0158b59`; imported as community labels, medium confidence, indirect association; tests and CI pending | IN PROGRESS |

## Launch checklist (public launch target: within 48 hours of 2026-12-06 11:30 UTC)

The owner has committed publicly to this launch. A scheduled task (`trig_015Ejk3ajAtC4y9Tz5rZVB5r`, every 3 hours, bound to the agent session) takes the first open agent item. "Zero error" means zero known errors after the checks below. It cannot be a guarantee.

| # | Item | Owner | Status |
|---|---|---|---|
| L1 | Login lockout and "Rate limit exceeded" hit every visitor behind Railway's proxy | Agent | DONE: PR #162 (`85acec0`); auto-deploys after CI |
| L2 | Owner can sign in to production after L1 deploys (wait 15 min after the last failed attempt; if the password is forgotten, run `python -m app.recover_super_admin --password` in the Railway Console) | Owner | PENDING |
| L3 | End-to-end sweep of every page (home, dashboard sections, share) with Playwright: console errors, failed API calls, 1366 px and 390 px layouts; fix every finding | Agent | DONE (PR #167): `scripts/ui_sweep.js` covers 19 dashboard sections and 2 public pages at 1366 and 390 px. First run: 0 JS errors, 0 failed API calls, 4 overflows (flow header, control-centre tables, sanctions header). Fixed; re-run: 0 findings except the expected pre-login `/auth/me` 401. Limit: blockchain lookups are not exercised (the sandbox cannot reach chain RPCs; the CI live matrix covers them) |
| L3c | EVM history pagination defect (issue #136; PRs #159/#166 proposed partial fixes). Confirmed still present on main: a Blockscout page 2 failed with "unsupported fields", an `rpc:0` cursor restarted at the head, and a failed continuation page silently restarted the history. Fixed in PR #190: a dedicated Blockscout cursor validator, `rpc:0` honoured, a retryable error instead of a silent restart, Etherscan page validation, and the 10,000-record limit marked "bounded". The #166 tests are included, plus 21 new ones | Agent | DONE (owner-authorized merge): #190 and #192 merged, #159/#166 closed as superseded, issue #136 closed. Evidence: full suite 680 passed; live matrix on PR #190 shows EVM page 2 working (ethereum 100 transfers, optimism 50, zksync-era 50, fuse 50, avalanche-c 17), 0 overlap, no cursor errors. The ChainGate check failed with a keyless-tier HTTP 429 (third-party rate limit, unrelated). |
| L3b | Mobile: the navigation takes three rows and the top bar about 270 px, so content starts low on phones. Collapse it behind the menu button on narrow screens | Agent | DONE: PR #184 (slide-in menu behind ☰ on ≤950 px; UI sweep asserts it opens and closes) |
| L4 | Public pages: Privacy Policy, Terms of Use, Contact, and the investigation disclaimer. The agent drafts factual pages from what the code does, marked "pending owner/legal review" | Agent drafts → Owner approves | DRAFT DONE (PR #169): `/legal` (+ `/privacy`, `/terms`, `/contact`), linked from the home footer and sign-in card. Owner: set `AMLPRO_CONTACT_EMAIL` (and optionally `AMLPRO_OPERATOR_NAME`) in Railway; after reviewing the text set `AMLPRO_LEGAL_APPROVED=true` to remove the draft notice. Governing law and company details are not stated: owner to supply |
| L2b | Production had **no Super Admin account** (console: "No Super Admin account exists yet"), so no sign-in could succeed | Owner runs the one-time create command in the Railway Console (password typed, not stored in variables) | DONE: owner reports sign-in works (2026-12-06) |
| L5 | 404 page, friendly API error messages, and the remaining wait time shown on login lockout | Agent | DONE: lockout wait time (PR #164), 404 page (PR #171), plain-language dashboard API errors by status and field, offline/unreachable message (this PR) |
| L6a | Sign-in by password **or** emailed one-time code (owner request). Code: 6 digits, 10 min, single use, 5 attempts, shared lockout, MFA still required when enrolled; hidden unless SMTP is set | Agent | DONE: PR #165 (Playwright end-to-end with a local test SMTP server) |
| L6 | Password-reset email. SMTP is not configured, so reset links are not sent. Options: (a) owner sets free SMTP variables `AMLPRO_SMTP_*` in Railway; (b) launch with admin-assisted resets and say so on the sign-in page | Owner decision | PENDING (until then the page already says (b)) |
| L7 | Railway trial credit ($4.98 / 29 days). The service stops when it ends | Owner decision | PENDING |
| L8 | Production smoke after deploy: `/ready`, `/api/v1/public/networks`, sign-in, one wallet profile, one trace, DeFi decode on a real transaction | Owner runs with agent's checklist; agent records | PUBLIC PART AUTOMATED: `.github/workflows/production-smoke.yml` runs `scripts/production_smoke.py` (GET only, no sign-in) after each successful deployment and every 6 h: pages, /ready, storage, 36 networks, signed-out API refused. Signed-in steps (wallet, trace, DeFi decode) stay with the owner |
| L4b | Home page did not list recent capabilities (call trace, DeFi and mixer decoding, approval risk) | Agent | DONE: PR #170 |
| L4c | Owner asked for a MetaSleuth/BlockSec/Arkham-style cinematic 3D website (original design, not copied) | Agent | MOSTLY DONE: gold theme site and dashboard (#179–#182), scroll-driven 3D sections (#183). Open: optional space/galaxy hero background (owner to confirm), 3D network-status constellation |
| L2c | Production data may not persist across deploys: network status reset to NOT CHECKED and the Super Admin was missing. `GET /api/v1/info` now reports `persistent_storage` (PR #176) | Owner: open `/api/v1/info`; if false, set the Railway volume mount path to `/var/lib/amlpro` | DONE: owner confirmed `persistent_storage: true` on 2026-12-06; production smoke (below) now checks it after every deploy |
| L9 | Payment collection stays disabled; no person/PEP screening; sanctions scope is blockchain only | Agent verifies | DONE: `tests/test_launch_scope_guard.py` fails the build if payment-provider code appears, billing is enabled, a non-blockchain screening route is added, or a signing/transfer route exists |
| L3d | Broken internal links and assets on the public site and dashboard shell | Agent | DONE: `tests/test_internal_links.py` crawls from `/`, `/dashboard/`, legal, report, share and all 8 product pages; every internal link and asset must resolve (more than 40 URLs checked; external links are not fetched). Runs in CI on every PR |

## Next actionable tasks (in order)

1. ~~Aptos LIVE~~ and 2. ~~Sui GraphQL~~: DONE (production smoke: both LIVE).
3. **BSC history remains PARTIAL.** PR #201 added free RPC failover and broad-log refusal handling, but the observed public endpoint returned HTTP 429 and optional ChainGate verification was HTTP 429. Do not claim indexed history; continue only after provider limits clear or owner supplies the free explorer key.
4. ~~Mixer intelligence live verification~~: DONE (PR #199, CI job 146322362008). Same PR: the EVM RPC now fails over when a provider refuses a call inside a JSON-RPC error (key, plan, rate or range limits), and the keyed Ankr Ethereum fallback is replaced by rpc.mevblocker.io (live probe evidence). Earlier text: DeFi (#9) is done (M16). Mixer labels need official or documented sources only (for example, OFAC-listed Tornado Cash contracts are already covered by sanctions).
5. ~~Sui/Aptos UI check~~: DONE (PR on 2026-12-07). Found and fixed a regression from re-enabling Sui: an EVM transaction hash (0x + 64 hex) was detected only as a Sui/Aptos wallet address, so quick search and the header search never offered the transaction. Both are now offered (wallet on Sui/Aptos, transaction on the EVM networks and Aptos). `scripts/ui_sweep.js` asserts it in the browser. Earlier text: Confirm the dashboard's network selector and address detection show the Move networks correctly, and take Playwright screenshots at 1366 and 390 px.
6. **Update the scorecard** (`AMLPRO_COMPLETION_SCORECARD.md`) with verified changes; do not recalculate completion totals without auditing every feature row.

Merge authority: on 2026-12-06 the owner granted standing permission for the agent to merge CI-green PRs ("GIVING U FUTURE MERGE ACCESS OR CONTROL").

## Blocked: needs owner action

| Item | Why | Owner action |
|---|---|---|
| Production verification of PR #147 | Merged (`049453d`); URL https://amlpro-intelligence.up.railway.app is not reachable from the agent's environment | Owner: run the Super Admin network health check in production so statuses replace "NOT CHECKED"; previously required confirming that `/health` and `/api/v1/public/networks` (36 items, 4 disabled) respond |
| Production check of `35e7ef2` | Auto deploy + Wait for CI are now ON; Railway reports success | Owner: open the site and confirm the "DeFi & mixer activity" card; send a screenshot |
| Railway trial credit | $4.98 / 29 days left on the trial | Owner decision: choose a plan before the credit ends, or the service stops |
| Older draft stack #66–#114 (DeFi: Uniswap V4, Balancer V2, Aave, Compound, ERC-4626; NFT; simulation; mempool) and #124/#131/#145/#149 | Stacked/duplicate drafts written against an old main; several superseded (see scorecard duplicates) | Agent: triage → rebase the non-duplicate DeFi intelligence onto main as fresh PRs, test, merge |
| Polygon and Arbitrum full history on Railway without keys | Public Blockscout hosts may refuse cloud IPs with 403 | Optional: set a free `AMLPRO_BLOCKSCOUT_API_KEY` in Railway (free; already set in GitHub secrets) |
| Aptos indexer volume | The anonymous tier is rate limited | Optional: a free Aptos Build key (not required; the fallback works) |
| Polkadot | Disabled by owner request; needs a free Subscan key | Optional: provide a key and remove `polkadot` from `AMLPRO_DISABLED_NETWORKS` |

### L4d — Gold theme home + scheduled network checks (2026-12-06)
- Home restyled warm gold/copper on black (original design): gradient title, pill search, network icon row,
  2×2 investigation scenarios, label-category marquee (real AMLPro categories, no invented counts), four
  "tracking" feature cards with original SVG illustrations (labelled as illustrations), gold CTA band.
- No testimonials: AMLPro has none yet and inventing them would be fabricated.
- Network cards no longer say "Data source not checked yet"; unchecked networks show SUPPORTED.
- `app.chains.health.background_loop` re-checks every network 90 s after start and then every
  `AMLPRO_HEALTH_INTERVAL_HOURS` (default 6; 0 disables), skipping when a recent result exists. Read-only.

### 2026-12-07 launch runs
- PR #199: mixer decoding live-verified. The EVM RPC fails over when a provider refuses a call inside a JSON-RPC error, and the keyed Ankr Ethereum fallback was replaced by MEV Blocker.
- PR #200: search offers both wallet and transaction choices for `0x` + 64 hex values (fixes a regression from re-enabling Sui).
- Provider error detail (this PR): HTTP 4xx refusals now carry the provider's own stated reason (for example "A maximum of 10 addresses is allowed") instead of a guessed one. Token-like strings are masked and messages are capped at 160 characters.
- PR #201 (Codex, BSC fallback): merged 2026-12-10 after required CI passed. It adds a free public BNB RPC fallback; the broad-log refusal handling it proposed is covered by the narrower logic from PR #211. Live BSC probing reported HTTP 429 and the optional ChainGate probe is rate-limited, so BSC stays PARTIAL.

## Launch readiness at the end of the 48-hour window (2026-12-07 ~09:30 UTC)

Evidence from production smoke run 47785825127 (deployed `42eaad9`, https://amlpro-intelligence.up.railway.app):
- Public pages `/`, `/report`, `/legal`, `/products/trace`, `/dashboard/` and the 3D bundle: HTTP 200. `/health`, `/ready` and `/api/v1/info`: 200. `persistent_storage: true`.
- Networks: 37 listed, 36 LIVE, 1 PARTIAL (bnb-smart-chain: "Needs an API key for history").
- Signed-out API probe: the earlier check accepted 405 from a POST-only route, which does not prove sign-in is enforced. From this PR it requires exactly 401 from two GET routes that need a session.

Agent launch-checklist items are done: L1, L3, L3b, L3c, L3d, L4 draft, L5, L6a, L8 public part, L9.

Still open, all owner actions:
- L2: signed-in acceptance in production (wallet profile, trace, DeFi decode).
- L4: legal text approval and contact email (`AMLPRO_CONTACT_EMAIL`, `AMLPRO_LEGAL_APPROVED`).
- L6: SMTP for password reset.
- L7: Railway plan before the trial credit ends.
- BSC history: needs `AMLPRO_ETHERSCAN_API_KEY` in Railway.
- Close the superseded PRs.

"Zero error" means zero known errors after these checks. It is not a guarantee.

## Open PR triage (2026-12-06, checked against `main`)

**Superseded: the feature is already on `main`. Recommended action: close. The agent was not permitted to close them; owner action needed.**

| PR | Feature | Where it is on main |
|---|---|---|
| #14 | XRP Ledger adapter | `app/chains/account.py` `XRPLedger`, LIVE in production |
| #78, #124 | UTXO co-spend clustering | PR #127, `app/intel/clustering.py` |
| #69 | EVM execution trace | PR #79, `app/intel/evm_execution.py` |
| #72 | Contract ABI inspector | PR #130, `EVMChain.inspect_contract` |
| #71 | ERC-721/1155 in RPC history fallback | `app/chains/evm.py` RPC history |
| #66 | Trace coverage and provenance | `app/intel/trace.py` `data_coverage`; issue #136 closed |
| #67 | Evidence-led cross-chain correlation | PR #154, `app/intel/crosschain.py` |
| #65 | Health label contract | `app/chains/health.py` legacy label mapping |
| #68 | Graph coverage/provenance UI | `frontend/intel.js` provider provenance table |

**Unique work not on main yet (keep; port as fresh PRs against main, one at a time):** Hyperlane message-ID evidence (#98, #113), Compound V3 (#90, #91), call-frame gas profiler (#86), mempool alerts and wallet UI (#75–#77), analyst incident library (#103), Uniswap V4 pool history and Balancer pool history (#104–#112; `app/intel/defi.py` already decodes V4 and Balancer swaps), unified transaction evidence (#96), advanced provider health (#95), history provenance aggregation (#114; check against #192).

**Owner decision:** read-only EVM simulation (#74, #93, #94, #131) conflicts with the execution-forensics "simulation not_supported" contract. The docs-only PRs #63, #64 and #145 are superseded by this tracker. Reviewed: #65 (health labels) is superseded, because main already maps legacy `UNAVAILABLE`/`RATE_LIMITED` rows to OFFLINE/DEGRADED in `health.py`. #68 (graph coverage UI) is superseded by the provenance table already on main, which now also has a "Why it stopped" column (plain-language truncation reasons and repeated transfers removed). Recommended action for both: close. PR #149 (security test matrix) is DONE and merged: every API operation must answer 401 anonymously unless it is on a reviewed public allowlist (15 operations), plus a CORS test, a secret scan in CI (0 findings) and a Chromium stored-XSS check against the real API.


## Update 2026-12-07 — BNB event-assisted monitoring (PQ9)

PR #205 is merged on main as `36042e2`. Six CI workflows passed on the final PR head; backend and entitlement suites each passed 721 tests. The polling fallback remains enabled, event data only triggers history checks, and the API still reports `real_time: false`. PQ9 remains PARTIAL until a live BNB WebSocket event and production acceptance are observed. No production deployment is claimed.

## Current evidence-based dashboard baseline

Updated 2026-12-08T19:45:19.219440+00:00.
Verified main: `49e6ec4767c22c54a15337242828e72d1730c275`.

Percentages use the mapped canonical tasks. Completed requires verified acceptance evidence.

| Group | Total | Completed | Pending | Active | Blocked | Implemented | Tested | Integrated | Accepted |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| M0 Repository audit | 3 | 0 | 1 | 1 | 1 | 0.0% | 0.0% | 0.0% | 0.0% |
| M1 Architecture | 4 | 0 | 1 | 3 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| M2 Investigation workspace | 2 | 0 | 0 | 2 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| M3 Authentication | 1 | 0 | 0 | 1 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| M4 Backend and storage | 3 | 0 | 0 | 3 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| M5 Blockchain networks | 3 | 0 | 1 | 2 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| M6 Fund tracing | 4 | 0 | 1 | 3 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| M7 Explorer | 5 | 0 | 3 | 2 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| M8 Intelligence and screening | 3 | 0 | 1 | 2 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| M9 Monitoring | 2 | 0 | 0 | 2 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| M10 Trace AI and Toolkit | 3 | 0 | 0 | 3 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| M11 Security and governance | 3 | 0 | 1 | 2 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| M12 Release readiness | 3 | 0 | 0 | 2 | 1 | 0.0% | 0.0% | 0.0% | 0.0% |
| AMLPro Trace | 3 | 0 | 0 | 3 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| AMLPro Explorer | 5 | 0 | 3 | 2 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| AMLPro Intel | 2 | 0 | 2 | 0 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| AMLPro Screen | 2 | 0 | 0 | 2 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| AMLPro Monitor | 2 | 0 | 0 | 2 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| AMLPro Trace AI | 1 | 0 | 0 | 1 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| AMLPro Toolkit | 3 | 0 | 1 | 2 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |
| AMLPro Workspace | 4 | 0 | 0 | 4 | 0 | 0.0% | 0.0% | 0.0% | 0.0% |

Live evidence availability appears in the authorized development dashboard.

The Super Admin dashboard is available at `/api/v1/admin/development-progress/view` when `AMLPRO_DEVELOPMENT_PROGRESS_PATH` points to the generated private JSON outside the public frontend. The watchdog writes updated JSON and Markdown snapshots in its private state directory. Current live Project 4, billing, and deployment access remain unverified.

### Verified hosted observations

The Project 4 preview succeeded. The apply job read back 10 item statuses after six writes. [Preview](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48146470331) · [Apply and read-back](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48147029992)

Railway reported production `SUCCESS` at `5f5d16384cd72d468b8a8ce1cbd5817d39eb0b0c`. The read-only smoke run passed and observed persistent storage. Direct transport from the Windows sandbox was unavailable. Billing remains unverified. [Hosted smoke run](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48146769719)

## Recovery checkpoint — 2026-12-10 (owner-authorized overnight run)

Owner instruction (chat, 2026-12-09 23:31 IST): follow the repository workflow, work for several hours, and merge everything ("sab kuch tum karoge, merge bhi"). Merges used squash, only after the six required checks passed on the exact head; nothing bypassed branch protection, nothing was deployed, and no production variables or secrets were touched.

**Base:** `main` at `d344b51` (updated after #257). Every push to `main` in this run finished with zero failed workflows.

**Merged open PRs (28 + #237):** #201, #207–#212, #214, #216–#231, #233–#236. Conflicts that needed real fixes, not only keeping both CI steps:
- #229 × #209: the legacy-schema backup test dropped `tenant_id` under the new reviewer index; the fixture now drops the reviewer index and columns too.
- #233 (stacked on #222, base retargeted to `main`): kept main's newer watchdog files and this branch's newer `amlpro_watchdog.py`; pinned the two new Super-Admin routes in the RBAC matrix; the development-progress and label-withdrawal browser checks now share `backend/scripts/browser_admin_mfa.cjs`, because both enrolled MFA for the same admin.
- #201 × #211: kept #211's narrower broad-log refusal logic; #201 now adds only the free BNB RPC fallback.

**New work (one PR each, tests, progress notes):**
| PR | Task | Change | Evidence |
|---|---|---|---|
| #237 | Board | Project Board Sync also runs with apply on every push to `main` (schedules were being skipped) | push-run sync succeeded |
| #238 | CI | Actions moved to Node 24 majors (checkout v5, setup-python v6, setup-node v5, upload-artifact v6) | all workflows green |
| #239, #245 | A11 | Compound V3 (Comet) events, 24 official markets, base token at the transaction block | live run 48403620509 |
| #240, #241 | A16 | Bitcoin/Litecoin pending snapshot and lifecycle (CONFIRMED/UNCONFIRMED/REPLACED/NOT_FOUND/UNAVAILABLE) API and wallet card | fixtures + UI tests |
| #242 | A16 | Safe pending transactions use the current threshold and current owners | `Safe.sol` `ec12a35` |
| #243 | A09 | Advanced EVM capability matrix in live CI | live run 48400310539 |
| #244 | A21 | Production warning when `WEB_CONCURRENCY` > 1 splits the in-memory API limiter | `test_hardening.py` |
| #247 | A21 | Dashboard provider URLs refuse local, private and cloud-metadata hosts and embedded credentials (operator opt-in `AMLPRO_ALLOW_PRIVATE_PROVIDER_URLS=1`) | `test_provider_config.py` |
| #248 | A16 | Opt-in `pending_transaction` monitor alerts for Bitcoin/Litecoin watches | `test_monitoring.py` |
| #249 | A11 | DeFi token decimals/symbols read at the transaction block (latest-block fallback recorded) | `test_defi.py` |
| #250 | A11 | Uniswap V4 Initialize / ModifyLiquidity / Donate decoding with hooks flag | v4-core `bea7f6d` |
| #251, #252 | A11 | Bounded Uniswap V4 and Balancer V2 pool history from the official singleton contracts | live runs 48409170261, 48411197124 |
| #254 | A11 | Balancer V2 `PoolBalanceChanged` (joins/exits) with a bounded dynamic-array reader | `test_defi.py` |
| #255 | A11 | DeFi pool history card on the Explorer utilities page (network lists tested against the pack) | `test_pool_history_ui.cjs` |
| #256 | A11 | Wallet-level DeFi protocol exposure summary and card | `test_intel.py` |
| #257 | A18 | Case intake: format-only candidates from pasted text, case with unverified narrative note and validated links | `test_case_intake.py`, `test_case_intake_ui.cjs` |

Board: merged PRs #226 (A13), #230 (A12), #227/#228/#229 (A18) and #231 (A16) were tagged with `AMLPro-Tasks`; a manual apply run moved #138 and #140 to In Review (read back, 2 writes).

Verified commands: `cd backend && python -m pytest tests/ -q` (866 passed on the last local run), `node --test scripts/tests/*.cjs` for the changed UI files, and the six required GitHub checks on every merged head.

**Owner actions still needed**
1. Close the superseded PRs listed in "Open PR triage" above (#14, #63–#69, #71, #72, #78, #124, #145). The agent's attempt to close them was refused by its own safety controls, so they remain open.
2. Decide on read-only EVM simulation (#74, #93, #94, #131); A10 stays blocked on that decision.
3. Deploy `main` on Railway when ready, then run the signed-in acceptance steps (L2).

**Next agent tasks:** A13 (2D/3D multi-hop case, exports, accessible fallback), A18 (evidence report from intake candidates and deterministic exports), the rest of A21 (URL trust/egress and tenancy policy record), and the analyst incident library (#103). Alert deduplication across workers is already database-enforced (`UNIQUE(watch_id, alert_type, tx_hash)` with `INSERT OR IGNORE`).

## Recovery checkpoint · 2026-12-10 21:45 IST

Base: `main` at `f9bac7f`. All six required checks green on every merged head; Railway auto-deploys `main`.

| PR | Task | Change | Evidence |
|---|---|---|---|
| #260, #261, #262 | Access | One-time env recovery for the Super Admin, temporary passwords, missing-admin bootstrap, QR code for MFA enrollment | Owner signed in with MFA on production (20:55 IST) |
| #263 | A18 | Analyst review of assistant findings inside a case; report section; stable report hash | `test_case_assistant.py` (15), `test_case_assistant_ui.cjs` (5) |
| #264 | A18 | Incident intelligence library on current main (supersedes draft #103) | `test_incident_library.py` (10) |
| #265, #267 | A13 | 3D view of the canvas (same model and evidence panel as 2D), evidence digest, Transfers CSV | `test_flow3d_ui.cjs` (3); signed-in local end-to-end run in Chromium |
| #266 | A21 | Security boundaries policy record, reviewed egress host list enforced by test, cross-tenant investigation link fixed | `test_security_boundaries.py` (14) |

Production acceptance (signed in as the owner, 20:57 IST, before #263–#267): wallet profile, trace, DeFi decode, Bitcoin pending, case intake preview and read-only simulation all answered 200 with real data.

**Owner actions**
1. Delete `AMLPRO_SUPER_ADMIN_RECOVERY_PASSWORD` from Railway variables, then change the password in Account security.
2. Optional: set the `AMLPRO_SMTP_*` variables so email sign-in codes and reset emails work.
3. Close superseded PRs: #14, #63–#69, #71, #72, #74, #78, #93, #94, #103, #124, #131, #145.
4. Decide the owner items in `docs/SECURITY_BOUNDARIES.md` (network egress allowlist, shared limiter before scaling out, SSO/SCIM).

**Unblock condition for the remaining acceptance runs:** a signed-in browser session on production to walk a live multi-hop case through 2D/3D and run the case assistant on a real wallet.

## Recovery checkpoint · 2026-12-11 01:40 IST

Base: `main` at `2043260`. Repository is **private** since 2026-12-11 00:48 IST.

| PR | Change | Production evidence |
|---|---|---|
| #269 | Password-change result shown next to the form | — |
| #270 | Email through Brevo HTTPS API (Railway Trial blocks SMTP) | Sign-in code request accepted; Brevo answered after the owner turned off API-key IP blocking |
| #271 | Sign-in UX (method tabs, show/hide, Caps Lock, code auto-submit, reset rules) + Super Admin test email | Live |
| #272 | Self sign-up with email verification and Super Admin approval | `/auth/options` → `signup: true`; `/auth/signups` 200 |
| #273 | Canvas: EVM letter case, 0x detected as Ethereum first | Vitalik wallet: Ethereum chosen, 94 transfers (86 in / 8 out), 11 nodes, 3D view renders live data |
| #274 | Board sync no longer blocks deploys (`continue-on-error`) | Railway deployed #273 after it |

Production acceptance (signed in as the owner, 2026-12-11 ~01:05 IST): case `AML-20261210-2C9FB242` (test, safe to close) — assistant run 201 with 2 findings and 30 evidence records over 194 transfers; review accepted 1 / rejected 1 (5 evidence references added); report JSON lists both decisions, hash stable across two exports; PDF 200.

**Owner actions**
1. Board sync token: give `AMLPRO_PROJECT_SYNC_TOKEN` access to this private repository (fine-grained PAT → Repository access, Issues/Pull requests read, Projects read & write). Until then the board does not update (deploys are not affected).
2. Sign-up acceptance: create an account with a `+test` alias of the owner Gmail, enter the emailed code, approve it under Users → Sign-up requests, sign in.
3. Change the Super Admin password (Account security) — sign-in currently uses the email code.
4. Optional: GitHub Pro for enforced rulesets and more Actions minutes on the private repository.


## Roadmap progress checkpoint - 2026-12-16

- Reconciled S9.6 and S9.7 evidence against open PR heads, local test evidence recorded in the task register, and exact-head Actions. S9.6 remains IN PROGRESS despite six green workflows; S9.7 remains IN PROGRESS and records exact failing live run 49117317087 for PR #461. No acceptance transition. See the task rows in ROADMAP.md for exact run links.
- PR #401 current head `ef7e4fe63726d5209402057b9473c40529e3fc12`: frontend, security, browser and commercial passed; backend and live network remain in progress. Exact head: https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/401
- Canonical register retains 538 entries (209 parent tasks + 329 subtasks); parent and subtask completion are reported separately in the generated dashboard. No task IDs or acceptance evidence were removed.


## S9.9 implementation checkpoint - 2026-12-16

- S9.9 moved from NOT STARTED to TESTING after implementation and focused regression evidence. PR #488 is open/draft at `78485ee8fe407ca4663ffa6f7551d398d4eb5f4e`; exact-head frontend, security, browser-security, and commercial checks passed; backend and live-network checks are running. The row is the only active task in the generated roadmap.
- Local: 40 focused backend tests passed with 1 deprecation warning; Node syntax and diff checks passed. No merge/deploy or task acceptance. S9.9.01 remains NOT STARTED pending checklist-specific work.

- Prior roadmap head `f0bd7f903b4ef0251999b52ba135ce1de71c0356` completed all six exact-head PR workflows successfully after the initial status observation; this is the preceding head, not the current checkpoint.

## S9.9 exact-head update - 2026-12-16

- PR #488 advanced to `75b08cbbdfcc7939348b63e6ac8efcb54b1e06f3` with an explicit tenant-isolation regression. The updated focused backend test set passed 40 tests/1 deprecation warning; frontend syntax and diff checks passed. GitHub currently reports no Actions runs attached to this head, so the preceding head results are not reused. S9.9 remains TESTING.

- Current activity marker is cleared for S9.9 while the latest feature PR head has no reported workflow runs; its status remains TESTING and no old-head result is used.

## BitcoinHeist license verification checkpoint - 2026-12-16

- Verified the official UCI entry declares CC BY 4.0; the license permits commercial sharing/adaptation subject to attribution, license link, and change disclosure. UCI donation policy requires donors to have publication permission, but the UCI page does not document specific upstream grants for the three cited ransomware-label studies. The UCI-level grant is recorded; upstream chain-of-title remains an import/training blocker. Dataset remains quarantined and unimported.

## S4.7 contract evidence checkpoint - 2026-12-16

- Reconciled the existing contract-evidence UI PR #439 against `backend/app/intel/mev_proxy.py`: the read-only `/api/v1/intel/proxy/{network}/{address}` endpoint already provides decoded standard proxy slot addresses, evidence notes and independent source/retrieval provenance. Updated PR #439 to display that separately from explorer-reported ABI/verification metadata; retained explicit limits for unavailable raw storage words, creator, creation transaction and owner/admin role calls.
- Branch `feat/s4-7-contract-evidence-ui`, commit `f0169877a0cfa6c7a897a1c86472842c262e598f`, PR #439 remains open and unmerged. Local `node --check frontend/intel.js` passed; `node --test scripts/tests/test_contract_evidence_ui.cjs` passed 6/6; `git diff --check` passed.
- Exact-head Actions are active: backend 49671112460, security 49671112405, frontend syntax 49671112590, commercial 49671113613, browser security 49671112413, live-network 49671112431 (queued at last observation). No prior-head workflow result is reused.
- S4.7 remains IN PROGRESS. Status, accepted evidence, and percentages did not change. Structural register remains 209 parent tasks + 329 subtasks = 538 entries; parent-weighted completion 38.95% (V1 100.00%, V2 14.93%) and subtask-weighted completion 0.91%.
- The latest PR #401 exact head observed for roadmap publication is `2416dc324d2cf460501af1040f66360371822eff`; its backend and live-network workflows were in progress, with frontend syntax, security, browser-security and commercial checks successful. Local `py -3.12 scripts/roadmap.py` and `py -3.12 scripts/roadmap.py --check` passed. The focused roadmap pytest suite was not available in this isolated Python environment (`pytest` is not installed).
- Owner's dirty workspace remains untouched. No main merge, production deployment, paid service or risk-model activation occurred.

## S4.7 deployment-provenance checkpoint - 2026-12-16

- PR #439 latest exact head `ae77cdc559dad1aababe92f03af71b6b98cbdeb9` now joins three separate evidence sources in Explorer: provider ABI metadata, AMLPro's standard-proxy RPC evidence, and optional creator/creation-transaction fields from the existing public Blockscout address API. Returned address/hash formats are validated; missing values remain unavailable; creator is explicitly not beneficial ownership. PR #439 remains draft/open.
- Local checks at this head: `node --check frontend/intel.js` passed; `node --test scripts/tests/test_contract_evidence_ui.cjs` passed 7/7; `py -3.12 -m py_compile backend/app/chains/evm.py backend/tests/test_chains.py` passed; `git diff --check` passed. Focused Python pytest could not run because this isolated environment lacks pytest and backend packages.
- GitHub reported no workflow runs yet for `ae77cdc559dad1aababe92f03af71b6b98cbdeb9`; hosted exact-head validation is unverified. No prior-head CI results are carried forward.
- S4.7 remains IN PROGRESS. No status, accepted evidence, or completion percentage changed. Register remains 538 entries: parent weighted 38.95% (V1 100.00%, V2 14.93%); subtask weighted 0.91%.
- At PR #401 head `c235c3c5c9a772b444915b6775f0dae809bfbe26`, frontend, security, browser-security and commercial workflows passed; backend and live-network workflows remained in progress. Local generator and `--check` passed at the previous published checkpoint; this new update will trigger fresh checks.
- No owner changes were touched; no main merge, production deployment, paid service, or risk-model activation occurred.

## S4.7 exact-head CI checkpoint - 2026-12-16

- PR #439 exact head `ae77cdc559dad1aababe92f03af71b6b98cbdeb9`: security, frontend syntax and commercial entitlement workflows passed. Backend, browser-security, live-network and ChainGate RPC probe workflows remain in progress (run IDs 49672644422, 49672644408, 49672644552, 49672644434 respectively). No terminal result is inferred for those runs.
- The focused local checks recorded above remain valid for this exact code head. The Python pytest cases remain unrun locally because this isolated environment has no pytest/backend packages; hosted backend CI is active.
- S4.7 remains IN PROGRESS. Progress is unchanged at parent 38.95% (V1 100.00%, V2 14.93%) and subtask 0.91%; 538 unique task entries remain intact.
- Latest PR #401 head `55358619812a24ac80f63ba765d005bf5010091e`: backend was queued; commercial, frontend and live-network checks were in progress at the last observation. Its next exact-head checks are pending after the current checkpoint publication.

## BitcoinHeist upstream-rights checkpoint - 2026-12-16

- Primary-source review verified the UCI CC BY 4.0 grant and the separate Montreal/Zenodo CC BY 4.0 dataset licence. The reviewed Padua source page states no dataset licence; no commercial grant for the Princeton study's ransomware label component was verified. BitcoinHeist provides no per-address provenance to isolate its source components.
- S13.7/S13.7.01 remain IN PROGRESS. The full dataset remains QUARANTINED / NOT IMPORTED; no model training, customer-facing display/export, or accuracy claim was made. Existing counts/checksum are unchanged and were not recomputed in this session. Exact sources and decision are in docs/DATA_SOURCES.md.
- Next: obtain source permissions/lineage, then perform approved-source overlap, measured storage and backup capacity, a bounded dry-run importer, and address-disjoint plus temporal evaluation.

## S4.7 exact-head correction checkpoint - 2026-12-16

- PR #439 exact head `787e6ced2df1f2bbd0706a1fa387d22eb949510f` fixes `NameError: now_iso is not defined`, found by prior exact-head backend CI (1,133 passed, 1 failed, 1 warning on Linux; same defect on Windows). Focused local backend tests passed 2/2 (77 deselected); JS syntax, focused UI tests 7/7, Python compilation and diff checks passed.
- New exact-head Actions: backend 49675415479, security 49675415409, frontend 49675415518, browser 49675415615, live 49675415511 and ChainGate 49675415449 are running; commercial run 49675415405 passed. No run is treated as final until completed.
- Prior live checks at `ae77cdc` found provider rate limits: TronGrid history HTTP 429 and ChainGate 4/5 sources available with one HTTP 429. S4.7 remains IN PROGRESS; no merge/deploy.

## S4.8 verified progress checkpoint - 2026-12-16

- S4.8 transitioned from NOT STARTED to IN PROGRESS after reconciling open PR #440 exact head `a9a3486580203aa815797dff9e8055018d0e7db3`. Frontend preserves exact NFT token identifiers and shows ERC-721/ERC-1155 transfer fields in wallet/transaction views; no NFT ownership inference is added.
- Local exact-head checks: JS syntax passed; NFT UI suite 5/5; focused backend transfer normalization and ERC-1155 batch tests 2/2; diff check passed. Six exact-head workflows passed (backend 49113732006, security 49113732018, frontend 49113731965, commercial 49113732020, browser 49113732007, live 49113731981).
- PR #440 remains open/unmerged. No ACCEPTED status, merge or deployment. Roadmap percentages are regenerated from the canonical register; remaining integration and production real-data evidence are still required.

## S4.9 verified progress checkpoint - 2026-12-16

- PR #445 exact head 16a10ef0dc0ed90581669c554d90c16968317db6: current replay UI excludes movements with ambiguous/invalid frame indexes and keeps reverted/unmatched data out of effective replay. Focused UI tests passed 7/7; syntax and diff checks passed.
- All six exact-head hosted workflows passed: backend 49107697882, security 49107697825, frontend 49107697874, commercial 49107697835, browser 49107697866, live network 49107697841.
- PR remains open/unmerged. S4.9 stays IN PROGRESS pending review, authorized integration and production evidence; no intermediate-state/simulation or causal inference is claimed.

## S7.14 verified progress checkpoint - 2026-12-16

- Backend PR #480 exact head 402cb3be8037c7be2e49263499cc10f4fe2389d4 passed all six exact-head workflows (49085413103, 49085413085, 49085413128, 49085413127, 49085413181, 49085413161). Dependent UI PR #481 exact head 802c6a91455a1b53b41a9e7a469e14e92ff52e13 passed syntax, focused UI tests 8/8 and diff check.
- PR #481 targets #480; it has no hosted main-targeted CI. Both PRs remain open/unmerged. S7.14 stays IN PROGRESS pending combined API/UI integration, tenant/browser regression and main-targeted CI. Source category divergence remains an analyst-review condition, not proof of incorrect attribution.

## S7.13 verified progress checkpoint - 2026-12-16

- Backend PR #464 exact head e8554d3edc547d0e1afdf244e31d0de5a602b9b1 passed six hosted workflows: frontend 49122659681, commercial 49122659518, security 49122659568, browser 49122659549, live 49122659606, backend 49122659617.
- Dependent UI PR #472 exact head 0893fb25498e42a0dd69d7c61df92d4dac6fd424 passed syntax, focused UI tests 10/10 and diff check. It targets #464, so hosted main-targeted CI is absent.
- Both PRs remain open/unmerged. S7.13 stays IN PROGRESS pending combined API/UI, authorization, tenant-isolation, browser and production review.


## S7.11 verified integration checkpoint - 2026-12-16

- Backend PR #466 exact head `ff7f9259380ee0bdba1ed579f643f3ba2e2b9180` has six successful exact-head workflows (49118616708, 49118616666, 49118616820, 49118616697, 49118616724, 49118616770).
- UI PR #471 branch was refreshed with that backend head using merge commit `f5990a4dfe259e9f5b8b03fe1f5c7afcc7c17403`. Combined branch local checks: node syntax passed; UI tests 8/8; focused backend tests 4/4 with one deprecation warning; diff check passed. GitHub returned no hosted runs for this feature-base PR head.
- Both PRs remain open/unmerged. S7.11 remains IN PROGRESS; wallet-profile history is bounded and does not yet satisfy case/transaction scope, retention, full review or production acceptance.


## S7.10 verified integration checkpoint - 2026-12-16

- Backend PR #463 exact head `1c980882bd17145a2d8fce009d9c417f74885a7d` has six successful hosted workflows. UI PR #465 now includes that backend head through normal merge commit `d7d5623cf35e9f33555a4e7c9042182edf8cd4bb`.
- Combined branch checks: UI syntax and tests 9/9 passed; backend disposition and launch-scope tests 12/12 passed with one deprecation warning; diff check passed. No hosted runs have yet been returned for the combined head.
- Both PRs remain open/unmerged. S7.10 remains IN PROGRESS pending combined hosted CI, case decision-log integration, broader regression and production verification.


## S7.13 verified integration checkpoint - 2026-12-16

- Backend PR #464 exact head `e8554d3edc547d0e1afdf244e31d0de5a602b9b1` has six successful exact-head workflows. UI PR #472 now includes that backend head through normal merge commit `73328384438fbd8117fbe602dad80995d175ad5c`.
- Combined branch checks: UI syntax and focused tests 10/10 passed; focused backend dispute tests 5/5 passed with one deprecation warning; diff check passed. No hosted runs have yet been returned for this feature-base UI head.
- Both PRs remain open/unmerged. S7.13 and S7.13.01 remain IN PROGRESS pending appeal/notification/versioning/rescore criteria, combined review and production verification.


## S7.10 exact-head CI checkpoint - 2026-12-16

- Combined UI PR #465 head `d7d5623cf35e9f33555a4e7c9042182edf8cd4bb`: frontend, security, browser and commercial workflows passed; Linux backend passed; Windows regression is still running. Live Tier-1, configured-source and all-registered jobs completed successfully.
- The backend PR #463 exact-head checks had already passed. S7.10 remains IN PROGRESS because the combined-head Windows result, case decision-log integration, review and production verification are outstanding.


## S7.10 case-event evidence correction - 2026-12-16

- Source review of the combined #465/#463 head confirmed case-linked dispositions append `screening_disposition_recorded` to case events; the focused backend suite contains a direct assertion and passed 12/12. Removed case decision-log integration from the pending list.
- Windows regression is still active on the combined UI head; the PR remains open and S7.10 stays IN PROGRESS pending terminal CI, review and production verification.


## Existing TESTING task verification checkpoint - 2026-12-16

- Re-fetched remote main `c87ea5a2de791a212dc84a23b30e1ea34c21c407` in an isolated worktree. Focused checks passed: S3.7 path test 1/1; S3.10 scam-network suite 4/4; S6.7 notification UI test 1/1; S12.7 home-tour/claim suite 11/11. Python tests emitted the existing Starlette/httpx deprecation warning.
- S3.7 and S3.10 fixtures do not constitute production public-case verification. S6.7 owner test-account verification and S12.7 post-deployment claim check remain. All four statuses stay TESTING; no production deployment or acceptance is claimed.


## S7.10 combined-head CI complete - 2026-12-16

- PR #465 head `d7d5623cf35e9f33555a4e7c9042182edf8cd4bb` passed all six exact-head workflows: frontend 49678620533, commercial 49678620652, security 49678620547, browser 49678620540, Linux/Windows backend 49678620597, and live-network Tier-1/configured/all-registered 49678620681.
- The case-event integration is implemented and covered by the focused backend tests. S7.10 remains IN PROGRESS because the PR is unmerged and authorized production verification/review remain.


## S12 homepage PR stack integration checkpoint - 2026-12-16

- Reconciled overlap among S12.9 #411, S12.10 #414 and S12.13 #473 without adding a duplicate PR: #414 is stacked on #411; #473 is stacked on #414. Both remain open/unmerged.
- Resolved their `frontend/home.html` responsive CSS conflict by preserving horizontally scrollable tour tabs and including the entry-path one-column mobile rule. The full integration candidate `ed02c0b4298d0f60e71b65daeccefd49af6ffd96` passed focused frontend checks 10/10, backend UI checks 14/14 with one deprecation warning, and `git diff --check`.
- Original standalone heads had six successful hosted workflows each. No main-targeted hosted CI is claimed for the new dependent heads; Playwright is not installed locally, so combined browser verification remains pending. S12.9, S12.10 and S12.13 remain IN PROGRESS pending review/integration and production acceptance.

## Verified progress checkpoint ? 2026-12-16 01:04 UTC

- Reconciled current exact PR heads and recorded verified evidence for S7.14, S9.7, S12.9, S12.10 and S12.13 in `docs/roadmap/roadmap.json`; statuses remain IN PROGRESS because PR integration/review and task-specific acceptance remain incomplete.
- S9.7 PR #461 (`877b89b068bce10db047a7e0e665e02c473ad66e`) and S12.9 PR #411 (`9b8d49ada3fc73b7f8f06e00463b55cec6b97f42`) each have all six exact-head hosted workflows green. S7.14 PR #481 (`a8f9a9ce8336cb1ee9960198d7e09b6f255936fa`), S12.10 PR #414 (`51b7b1018264915718ce2fd7c38c5ae8f491af6a`) and S12.13 PR #473 (`2075cea7424335e4983711d181395f05dc3a4d1d`) have focused local tests recorded but no hosted workflow runs on their current dependent heads. Previous standalone CI was not carried forward.
- PR #401 head before this checkpoint: `5ca0a9a1fe5b5bf53bf2bd4b46cc4dee81a3ae45`; frontend syntax, security, browser security and commercial checks passed; backend and live-network checks were still running at that verification time. The published documentation heads `15e4eba...` and `238110d...` returned no hosted workflow runs; local roadmap generation, consistency and tests are the evidence for those documentation-only commits.
- Progress is unchanged: 209 parents, 329 subtasks, 538 unique entries; parent weighted completion 38.71% (V1 100.00%, V2 14.60%); subtask weighted completion 0.91%. No statuses or acceptance evidence were promoted. The full semantic acceptance audit across all 538 entries remains outstanding; prior active-PR reconciliation covered the in-progress PR references only.
- Validation: `scripts/roadmap.py --check` passed; `backend/tests/test_roadmap.py` passed 12/12; `git diff --check` passed.

## Verified progress checkpoint ? S9.9 exact-head CI, 2026-12-16 01:05 UTC

- S9.9 remains TESTING at PR #488 head `75b08cbbdfcc7939348b63e6ac8efcb54b1e06f3`: focused local backend regression 40 passed (1 deprecation warning), frontend syntax and diff checks passed; all six exact-head hosted workflows passed (backend, frontend, security, browser security, commercial and live network). PR remains open/draft; review/integration are outstanding. S9.9.01 remains NOT STARTED because its separate checklist acceptance has not been verified.
- No parent or subtask status changed. Progress remains 38.71% parent weighted (V1 100.00%, V2 14.60%) and 0.91% subtask weighted across 209 parents + 329 subtasks = 538 unique entries.
- This is a verified CI evidence update; the broad semantic review of all 538 records remains pending.

## Verified subtask transition ? S9.9.01, 2026-12-16 01:06 UTC

- S9.9.01 moved from NOT STARTED to TESTING based on PR #488 (`75b08cbbdfcc7939348b63e6ac8efcb54b1e06f3`): deterministic case handover checklist emits evidence-linked open questions and next steps; focused backend regression passed 40 tests (1 deprecation warning), frontend syntax and diff checks passed, and all six exact-head Actions workflows passed. PR remains open/draft, so this is not ACCEPTED.
- Parent S9.9 remains TESTING. No parent status changed. The renderer recalculated detailed subtask-weighted completion from 0.91% to 1.16% (+0.25 percentage points); parent weighted progress is unchanged at 38.71% (V1 100.00%, V2 14.60%). Scope remains 209 parents + 329 subtasks = 538 entries.
- `scripts/roadmap.py --check`, `backend/tests/test_roadmap.py` (12/12), and `git diff --check` passed.

## Verified implementation checkpoint ? S7.11 transaction history, 2026-12-16 03:02 UTC

- Extended the existing S7.11 PR chain: backend PR #466 head `a66189c7541b9bca907582104c2027689a99ec76` stores transaction risk history in the existing append-only table; dependent UI PR #471 head `f8bb8d9feb306d733aaec411b356da5e37e2235e` adds transaction history display. Both are open/unmerged.
- Tests on the combined exact code: full backend suite 1,139 passed/1 warning (278.00s); focused risk-history and screening suites 21 passed/1 warning; UI suite 9/9; frontend syntax and diff checks passed.
- PR #466 hosted: frontend, security, browser security and commercial workflows passed; backend workflow remains in progress; live Tier-1 workflow failed on TRON history HTTP 429 plus an unavailable fixture. Configured and all-registered network jobs passed. PR #471 current dependent head has no hosted runs; no other head's CI is substituted.
- S7.11 remains IN PROGRESS: case-scoped assessments and retention policy are not implemented; review/integration/production verification remain. No task status or acceptance percentage changed in this checkpoint. Scope remains 538 IDs; parent weighted 38.71% (V1 100.00%, V2 14.60%), subtask weighted 1.16%.

## Verified S7.11 checkpoint ? current live CI recovered, 2026-12-16 03:10 UTC

- Current backend PR #466 head `8650f3229511be7b860d3177deaa47f664efe9dc`: frontend syntax, security, browser security, commercial and live-network workflows passed; backend workflow 49706962808 is still running. The prior head's TRON 429/missing fixture failure is superseded by current live-network pass 49706962740.
- Dependent UI PR #471 head `d0f313ffe86d6efeb52196e9e6e5f2a0e3f1e7a5`, based on #466 at 8650f32, has no hosted workflow run. Do not infer hosted UI acceptance from the backend PR.
- Combined local evidence: backend full suite 1,140 passed/1 warning (260.67s); focused risk history + screening 22 passed/1 warning; UI suite 9/9; syntax and diff checks passed. Both PRs remain open/unmerged.
- S7.11 remains IN PROGRESS; case-scoped assessments and retention policy remain incomplete. No task status or percentages changed. Scope remains 538 entries; parent weighted 38.71% (V1 100.00%, V2 14.60%), subtask weighted 1.16%.

## Verified implementation checkpoint ? case-linked S7.11 history, 2026-12-16 03:23 UTC

- Added an authorized case-linked history endpoint and case workspace panel, aggregating only saved wallet/transaction assessments for subjects linked to the case. No composite case risk score is calculated or claimed. Existing append-only history table reused.
- Backend PR #466 head `4ef623fdfccf086c25d50cf7dd7e7e9c974b0693`; dependent UI PR #471 head `2c977b3ef7946333636676f03418b84f375d2e66`. Both remain open/unmerged.
- Combined exact-tree tests: full backend 1,141 passed/1 warning (254.78s); focused risk-history + screening 23 passed/1 warning; wallet/transaction UI 9/9; case-linked UI 4/4; syntax and diff checks passed.
- PR #466 frontend syntax, security, browser security and commercial checks passed; backend and live network are still running. PR #471 has no hosted run on the current feature-base head. Do not carry base-PR checks to the dependent head.
- S7.11 remains IN PROGRESS. Retention duration/policy remains unresolved and needs owner/legal review; production review/integration remains. Percentages unchanged: 538 entries, parent weighted 38.71% (V1 100.00%, V2 14.60%), subtasks 1.16%.

## Verified S7.11 progress refresh — 2026-12-16 03:26 UTC

- Reconciled backend PR #466 exact head `4ef623fdfccf086c25d50cf7dd7e7e9c974b0693`: all six hosted workflows passed (backend 49708848085; frontend 49708848101; security 49708848079; browser security 49708848222; commercial 49708848135; live network 49708848109). Dependent UI PR #471 exact head `2c977b3ef7946333636676f03418b84f375d2e66` still has no hosted run on its feature-base head.
- Local evidence remains: full backend suite 1,141 passed/1 warning; focused backend risk-history/screening 23 passed/1 warning; UI wallet/transaction 9/9 and case-linked 4/4; syntax, roadmap consistency, 12/12 roadmap tests and diff checks pass.
- S7.11 remains IN PROGRESS. Retention policy, hosted validation of the dependent UI head, review/integration and authorized production verification remain. No acceptance or percentage transition is claimed. Scope remains 209 parents + 329 subtasks = 538 entries; parent weighted progress 38.71% (V1 100.00%, V2 14.60%), subtask weighted progress 1.16%.

## Verified S7.13 checkpoint — 2026-12-16 03:42 UTC

- Updated backend PR #464 to exact head `8e7c33b151a130bbb6f20095d308df38e75dd5ec` with append-only label revision snapshots and SHA-256 predecessor linkage. Full backend suite: 1,139 passed/1 warning; focused label/dispute/label-pack tests: 14 passed/1 warning.
- Dependent UI PR #472 exact head `274dad940776ed174173221bf3f3fa64bfc8a8f4` includes the backend head; syntax and UI tests passed 10/10; combined dispute tests passed 6/6 with 1 warning. No hosted run was returned for this dependent head.
- At this checkpoint #464 frontend syntax, security, and commercial workflows passed; browser, backend, and live-network checks remained running (49711897939, 49711898093, 49711898068). This checkpoint does not claim those workflows passed.
- S7.13 and S7.13.01 remain IN PROGRESS. Consumer notification, dependent risk reevaluation, appeal handling, combined review, and production verification remain incomplete. Scope remains 209 parents + 329 subtasks = 538 entries; parent weighted progress 38.71% (V1 100.00%, V2 14.60%), subtask weighted progress 1.16%.

## Verified PR reconciliation batch — 2026-12-16 03:50 UTC

- Reconciled current open PR heads and exact-hosted workflow state for S1.15 (#452), S1.16 (#454), S4.7 (#439), S5.5 (#442/#440), S5.7 (#479), S7.14 (#480/#481), S11.5 (#477), S12.14 (#419), and S12.15 (#417). Updated canonical evidence and regenerated `ROADMAP.md` and this dashboard; no task status was promoted.
- #452, #454, #419 and #417 have six successful exact-head hosted workflows. #439 has six standard workflows successful, but its additional ChainGate probe failed; the stale active marker was removed. #479 has five standard checks successful and the live-network workflow failed. #481 and #477 have no hosted runs on their feature-base heads; #477’s recorded 8/8 local UI result is for an older commit and was not carried forward to the current head.
- S5.5 PR #442 is still based on old #440 commit `7cf2b68`; #440 has advanced to `a9a3486`. Focused #442 UI tests pass 5/5, but no hosted workflows exist on that feature-base head. Base refresh remains pending.
- The closed-PR references reviewed in this batch map to tasks already marked ACCEPTED; no stale NOT STARTED statuses were found in that sample.
- Structural scope remains 209 parents + 329 subtasks = 538 entries. Parent weighted progress 38.71% (V1 100.00%, V2 14.60%); subtask weighted progress 1.16%. All affected PR-backed tasks remain IN PROGRESS.
- Validation: `scripts/roadmap.py --check` passed; `backend/tests/test_roadmap.py` passed 12/12; `git diff --check` passed.

## Verified integration checkpoint — 2026-12-16 03:57 UTC

- S5.5 PR #442 was refreshed onto current S4.8 UI dependency PR #440 head `a9a3486580203aa815797dff9e8055018d0e7db3`; current combined head is `2b3bb41bd54f256bcef819377621c590990725a4`. UI syntax passed and DeFi narrative + NFT regression tests passed 10/10; no hosted workflow is available on the feature-base PR.
- S11.5 current PR #477 head `0648debabaadcf1edc2fc9ba4041ba78c3c8b543` was tested directly: syntax passed, focused source-health UI tests passed 10/10, and diff check passed. Earlier 8/8 tests were on old head `c0779fd` and are kept historical; #477 still has no hosted workflow until backend #404 is integrated.
- S5.5 and S11.5 remain IN PROGRESS; neither is accepted. Canonical JSON, generated ROADMAP.md and master dashboard are refreshed. Parent/subtask progress is unchanged at 38.71% / 1.16% over 538 IDs (209 + 329).
- Validation: `scripts/roadmap.py --check` passed; `backend/tests/test_roadmap.py` passed 12/12; `git diff --check` passed.

## Verified S8.6 regression checkpoint ? 2026-12-16 04:16 UTC

- Exact PR #441 head `0bc265d152c7f0f3dd4c3c9f027d20fa2a8143d0`: isolated Windows focused tests passed 19/2 warnings; full backend suite passed 1,143/2 warnings in 530.24s; diff check passed. No GitHub Actions runs exist for this exact head. PR remains open/unmerged and S8.6 remains IN PROGRESS.
- S8.6 moved from BLOCKED to IN PROGRESS after the recorded clean-checkout blocker was resolved and exact-head local tests passed. Hosted CI, review/integration, and wider acceptance remain.
- S4.9 current head/evidence and all six exact-head workflow passes were reconciled. S7.13 backend PR #464 exact-head backend, frontend, security, browser, commercial, and live workflows all completed successfully; dependent UI #472 has no hosted run. Both tasks remain IN PROGRESS.
- Canonical scope: 209 parent tasks + 329 subtasks = 538 entries. Parent weighted progress 38.85% (V1 100.00%, V2 14.80%); subtask weighted progress 1.16%. This 0.14 percentage-point parent change reflects only S8.6 moving from BLOCKED (0 weight) to IN PROGRESS (30 weight); no subtask or acceptance count changed.
- BitcoinHeist remains quarantined/not imported: upstream study rights and row-level provenance are unresolved. Its dataset record counts are source-audit statistics, not AMLPro integrated intelligence or model validation.
- Validation: `scripts/roadmap.py`, `scripts/roadmap.py --check`, roadmap tests 12/12, and `git diff --check` passed.

## Verified S7.13 appeals checkpoint ? 2026-12-16 04:29 UTC

- Backend PR #464 exact head `caab8953ab35063ff250095ab4f850fd2b80d132` adds a one-time tenant-scoped appeal record, append-only appeal events, and Super Admin disposition that can request a separate human review without changing labels/risk. Focused backend dispute and label-review suite passed 13/13 with 1 warning. Full exact-head backend regression and live CI are running; frontend, security, browser, and commercial checks passed.
- Dependent UI PR #472 exact head `73028bb41e2a7d749b28a7cc898d1021d68de9ae` includes that backend head and adds reporter/admin appeal controls. Node syntax and focused UI suite passed 11/11; combined backend tests passed 13/13 with 1 warning. No hosted runs returned for this feature-base PR.
- S7.13 and S7.13.01 remain IN PROGRESS. Consumer notifications and dependent risk reevaluation remain blocked on missing persistent assessment-to-label usage evidence. Parent weighted completion remains 38.85% (V1 100.00%, V2 14.80%); subtask weighted completion remains 1.16%; 538 entries preserved.
- No merge or deployment.

## Verified S7.13 appeal integration checkpoint ? 2026-12-16 15:33 UTC

- Backend PR #464 exact head `deecea0a6b08a07f429ea0c7cc3ecaf468f1551b`: appeal access is restricted to the original reporter; Super Admin can disposition the appeal without editing source label/risk. Focused current-head RBAC/dispute/label-review tests passed 14/14 (1 warning). Full suite passed 1,141/1 warning on predecessor `3ee30081fe4bfc0f18b761a153f415fd503289b8`; the final auth guard was separately tested on current head. All six exact-head hosted workflows passed (49721150127, 49721150092, 49721150075, 49721150078, 49721150142, 49721150108).
- UI PR #472 exact head `d02161be1a1bcd51f579435ca248cd66c53ba586` includes backend head `deecea0a...`; syntax and UI tests passed 12/12; combined backend tests passed 14/14 (1 warning). No hosted run is available on this feature-base PR.
- S7.13 and S7.13.01 remain IN PROGRESS. Assessment-to-label usage provenance is missing, so consumer notifications/rescoring remain unimplemented.
- PR #401 previous exact head `091bcd45bd3aaf39a4ed680e89a4119f2ee68109` completed 5 workflows successfully; live network smoke failed (49718829819, 49718829462, 49718829537, 49718829551, 49718829569 passed; 49718829667 backend passed; 49718829819 live failed). This docs-branch CI result is not product acceptance evidence.
- Progress remains 538 entries (209 parents + 329 subtasks): parent weighted 38.85% (V1 100.00%, V2 14.80%); subtask weighted 1.16%. No task status changed.

## Verified S2.7 network capability checkpoint ? 2026-12-16 15:37 UTC

- Backend PR #432 exact head `471b03027d5666f8c4834dfd6b8269fe473d9070`: all six exact-head hosted workflows passed (backend 49023842329, live 49023842354, commercial 49023842398, frontend 49023842357, security 49023842326, browser 49023842347). Its capability endpoint is structural adapter-contract inspection for all 40 registered networks, not proof of live history or advanced features.
- Dependent UI PR #433 exact head `56ccd7c8bf8dc1ae206356d1be401e92b280c4fe` is based on #432. Its exact JavaScript/test content blobs passed three Windows Node syntax checks and focused UI tests 7/7; no hosted workflow exists for this feature-base PR.
- Both PRs remain open/unmerged. S2.7 remains IN PROGRESS pending dependency-chain review/integration and advanced per-network verification. Progress percentages and all 538 entries are unchanged.


## Verified S7.13 usage-provenance checkpoint ? 2026-12-16 16:03 UTC

- Backend PR #464 exact head `af02218d9609b35b668585fbe6248f16f9f7fcc7` adds a privacy-minimal usage ledger in the existing database and records generated wallet, transaction, fund-flow, trace, report and case-assistant outputs containing labels. It stores label ID, tenant/user IDs, surface and optional case ID; no email, address or transaction payload. It indicates label inclusion in generated output, not analyst reliance.
- Focused tests on the committed implementation passed 27/27 (1 Starlette/httpx deprecation warning). Full backend suite on the preceding worktree checkpoint passed 1,144/1 warning with `ENVIRONMENT=development`; exact-head hosted checks are now running (backend 49840760660, frontend 49840760652, security 49840760703, browser 49840760571, commercial 49840760740, live 49840760845).
- PR #464 remains open/unmerged. S7.13 and S7.13.01 remain IN PROGRESS; downstream notification, dependent risk reevaluation, integrated review and production verification remain incomplete. No status transition is claimed.
- Parent-weighted completion remains 38.85% (V1 100.00%, V2 14.80%); detailed subtask-weighted completion remains 1.16%. All 209 parent tasks + 329 subtasks = 538 entries remain.


## Verified S7.13 exact-head CI refresh ? 2026-12-16 16:08 UTC

- On backend PR #464 head `af02218d9609b35b668585fbe6248f16f9f7fcc7`, frontend (49840760652), browser security (49840760571), security (49840760703), and commercial entitlements (49840760740) passed. Backend tests (49840760660) and live-network smoke (49840760845) were still running when checked.
- Roadmap PR #401 head `9c9a983c41bd386e1e5a48afb4f9ed13ecef2bfd` contains the synchronized `roadmap.json`, generated `ROADMAP.md`, and master dashboard. Its five observed workflows (security 49841718074, backend 49841718083, commercial 49841718077, live 49841718102, browser 49841718064) were running; no pass is claimed.
- No task status or percentage changed. Parent weighted progress remains 38.85% (V1 100.00%, V2 14.80%); subtask weighted progress remains 1.16% across 209 parent tasks + 329 subtasks = 538 entries. PRs #401 and #464 remain open and unmerged; no deployment.


## Verified S7.13 CI blocker refresh ? 2026-12-16 16:11 UTC

- PR #464 exact head `af02218d9609b35b668585fbe6248f16f9f7fcc7`: backend workflow 49840760660 still running; frontend 49840760652, security 49840760703, browser 49840760571 and commercial 49840760740 passed. Live workflow 49840760845 failed because the public TronGrid history call returned HTTP 429 during the Tier-1 BTC/ETH/TRON smoke; balance and trace passed and other provider jobs succeeded. No paid fallback or network-acceptance claim.
- PR #401 exact head `ea4d5dd5a002b39bdc9ff489931360040bc29788`: frontend 49842330557, security 49842330662 and commercial 49842330650 passed; backend 49842330667, browser 49842330582 and live 49842330648 were running at the last check. The canonical files are published on the open PR branch.
- S7.13 and S7.13.01 remain IN PROGRESS. No status or percentage changed: 209 parents / 38.85% weighted (V1 100.00%, V2 14.80%); 329 subtasks / 1.16% weighted; 538 entries retained. PRs #401 and #464 remain unmerged.


## Verified S7.13 and S7.14 reconciliation ? 2026-12-16 16:16 UTC

- S7.13 / PR #464 head `af02218d9609b35b668585fbe6248f16f9f7fcc7`: backend Linux and Windows jobs passed (49840760660); frontend, security, browser and commercial checks passed. Live smoke 49840760845 failed because the public TronGrid history endpoint returned HTTP 429 on TRON; other tier-1 steps and live-source jobs passed. Local focused usage/dispute/case tests passed 27/27; the full local suite passed 1,144/1 warning at the preceding worktree checkpoint.
- S7.14 / PR #480 exact head `402cb3be8037c7be2e49263499cc10f4fe2389d4` has six successful hosted workflows. Dependent UI #481 exact head `a8f9a9ce8336cb1ee9960198d7e09b6f255936fa` passed current local focused backend tests 15/15, UI tests 8/8, JavaScript syntax and diff checks; no hosted runs exist for its feature-base PR.
- S7.13 and S7.14 remain IN PROGRESS; no task/status percentage changed. Parent weighted progress 38.85% (V1 100.00%, V2 14.80%); subtask weighted progress 1.16%; 209 parents + 329 subtasks = 538 entries preserved.


## Verified S7.13 correction-notification checkpoint ? 2026-12-16 16:24 UTC

- Backend PR #464 exact head `8ec10b24b473856562b3e293084643e7bc8a66f6` adds notifications when an approved label is withdrawn. Notices use the existing authenticated notification bell and database; consumers are scoped by tenant/user, with cross-tenant notices only for explicitly global labels. Notices contain no address or email and state that prior output included the label without asserting analyst reliance. Existing reports and numeric risk outputs are not rewritten.
- Focused backend/RBAC/notification tests passed 20/20 with one Starlette/httpx deprecation warning; `node --check frontend/notifications.js` passed. Full backend suite is running locally. Exact-head workflows are running/queued: backend 49845475905, frontend 49845475840, security 49845475675, browser 49845475591, commercial 49845475599, live 49845475732.
- S7.13 and S7.13.01 remain IN PROGRESS. Controlled risk reevaluation and complete dependent UI review remain; no acceptance claim.
- Parent weighted progress remains 38.85% (V1 100.00%, V2 14.80%); subtask weighted progress 1.16%; 209 parents + 329 subtasks = 538 entries.


## Verified S7.13 full-regression checkpoint ? 2026-12-16 16:30 UTC

- PR #464 exact head `8ec10b24b473856562b3e293084643e7bc8a66f6`: full backend suite passed 1,146/1 warning; focused RBAC/correction-notice tests passed 20/20/1 warning; notification JavaScript syntax passed. Frontend 49845475840, security 49845475675, browser 49845475591, and commercial 49845475599 passed; backend 49845475905 and live smoke 49845475732 were still running.
- PR #401 exact head `ebeb830cc727e472692e5de357b415a90191fd80`: frontend 49845781288, commercial 49845781296, security 49845781283 and browser 49845781013 passed; backend 49845781058 and live smoke 49845781297 were still running.
- S7.13 / S7.13.01 remain IN PROGRESS: controlled risk reevaluation, dependent UI review, and production verification remain. Parent/subtask percentages did not change: 38.85% overall parent-weighted (V1 100.00%, V2 14.80%) and 1.16% subtask-weighted; 209 + 329 = 538 entries.

## Verified roadmap progress checkpoint · 2026-12-16 16:35 UTC

- Reconciled S7.13 against PR #464 exact head `8ec10b24b473856562b3e293084643e7bc8a66f6`: full local backend suite 1,146 passed/1 warning; focused correction-notice/RBAC tests 20 passed/1 warning; frontend notification JavaScript syntax passed. All six exact-head hosted workflows passed (backend 49845475905, live 49845475732, frontend 49845475840, commercial 49845475599, security 49845475675, browser 49845475591). PR #464 remains open/unmerged. Risk reevaluation, dependent UI integration/review, and production verification remain, so S7.13 remains IN PROGRESS.
- PR #401 exact roadmap head `5a55b2c75bc5c6b2cd795a9a34f8b43500ae374f` has six successful hosted workflows (backend 49847251823, live 49847251819, frontend 49847251766, commercial 49847251796, security 49847251764, browser 49847251816). This is roadmap PR CI evidence, not product acceptance.
- The existing progress renderer reports parent-weighted completion 38.85% (V1 100.00%, V2 14.80%) and subtask-weighted completion 1.16%. Structure remains 209 parent tasks + 329 subtasks = 538 unique entries. No status or percentage was changed in this evidence refresh.
- Repository-wide active-PR reconciliation remains scoped to records with PR references; tasks without PR references and full acceptance-criterion replay require separate evidence. No claim is made that all 538 entries have been independently re-tested. No merge, deployment, or additional spending occurred.

## Verified S7.13 UI integration checkpoint · 2026-12-16 16:48 UTC

- UI PR #472 now includes backend PR #464 exact head `8ec10b24b473856562b3e293084643e7bc8a66f6`; pushed UI head `62dc45b7eb13ba793fa2025c363faea93227f375`. `node --check frontend/label-disputes.js`, focused UI suite (12/12), Python compilation for the merged backend files and `git diff --check` passed. PR #472 remains open/unmerged; no hosted workflows attach to its feature-base target.
- Canonical JSON was reconciled to this evidence and `scripts/roadmap.py` regenerated both derived dashboards. `--check` and structural validation pass: 209 parents + 329 subtasks = 538 entries. Parent weighted progress 38.85% (V1 100.00%, V2 14.80%); subtask weighted progress 1.16%. No status or percentage changed; S7.13 remains IN PROGRESS pending controlled risk reevaluation, review and production evidence.
- Local `py -3 -m pytest backend/tests/test_roadmap.py -q` could not run because pytest is absent. The existing Docker image also lacks `defusedxml`, so the test fixture import fails there. Generator consistency and `--check` passed; PR #401 CI on the previously published exact head passed all six workflows. This documentation checkpoint triggers a fresh exact-head workflow set.

## Verified PR/task reconciliation checkpoint · 2026-12-16

- Reconciled stale task evidence for S1.11 (#410), S5.5 (#442), S5.6 (#443 and dependency #442), and S5.7 (#459/#479) against the exact current GitHub heads and current-head Actions. Updated open/unmerged state, head SHAs, completed checks, missing feature-branch workflows, and the S5.7 live-smoke failure; no task was promoted based on CI alone.
- S7.13 includes PR #464's six passing exact-head workflows and PR #472's updated integration head `62dc45b7eb13ba793fa2025c363faea93227f375` with 12/12 focused UI tests, syntax, Python compile, and diff checks. PR #472 has no hosted workflows on its feature base.
- Refreshed JSON, ROADMAP.md and the generated task dashboard with the existing renderer. Progress is unchanged: parent weighted 38.85% (V1 100.00%, V2 14.80%), subtask weighted 1.16%; 209 parent tasks + 329 subtasks = 538. The broader set of tracked PR references was previously enumerated (75 references across 59 task records); this checkpoint refreshes five stale PR heads/evidence plus S7.13. It does not claim independent acceptance replay for every one of the 538 entries.

## Verified progress correction and S5.7 integration checkpoint · 2026-12-16 17:07 UTC

- Corrected S9.9 and S9.9.01 from TESTING to IN PROGRESS. Their implementation is still in open/draft PR #488; despite 40 focused local tests and six passing workflows, the canonical status definition requires merged code for TESTING. Existing test and CI evidence is preserved; no merge or acceptance is claimed.
- The correction changes parent-weighted progress from 38.85% to 38.61% (V1 100.00%, V2 14.47%) and subtask-weighted progress from 1.16% to 1.00%. The register remains 209 parents + 329 subtasks = 538 entries.
- S5.7 PR #459 head `1906aaaba7b25a84217b3b0527cbd73611de8e28` exposes the official pack's `source_last_verified` date, migrates existing labels, and records metadata backfills in review history. Exact-head local focused tests: 9 passed/1 warning; full backend suite: 1,137 passed/1 warning. Four hosted workflows passed; backend 49853915638 and live 49853915807 were in progress at this checkpoint.
- Dependent UI PR #479 head `2bde71e448274e7624ebd797699d45a06e31ff33` now reads `source_last_verified` separately from `last_reviewed`; focused UI suite passed 5/5. It is stacked on PR #459, remains open/unmerged, and has no hosted workflow attached.
- `scripts/roadmap.py` regenerated ROADMAP.md and the dashboard; `--check` and `git diff --check` passed. No new task IDs, merges, deployments or spending.

## S3.7 production-gap regression checkpoint · 2026-12-16 17:18 UTC

- Latest remote main is `c87ea5a2de791a212dc84a23b30e1ea34c21c407`. Full `backend/tests/test_intel.py` passed 31 tests/1 Starlette deprecation warning; focused `test_trace_forward_indirect_exposure_and_path` passed 1/1. The test uses synthetic Bitcoin fixture transfers and verifies exact target path, hop, direction, complete-history coverage and source provenance. This is regression evidence only; authorized real-data production verification remains outstanding. S3.7 remains TESTING.
- S5.7 PR #459 head `1906aaaba7b25a84217b3b0527cbd73611de8e28`: commercial, frontend, security, browser and live checks passed; backend 49853915638 remains in progress. Local focused/full backend results are recorded above; no new-head backend result is claimed.
- Canonical roadmap generator and `--check` pass; 538 task entries and current percentages remain unchanged at parent 38.61% (V1 100.00%, V2 14.47%) and subtask 1.00%.

## S3.10 parent/subtask reconciliation checkpoint · 2026-12-16 17:24 UTC

- S3.10 exact-main local regression passed 4 tests/1 warning. Review confirms the existing bounded multi-victim common-destination workflow and evidence paths are implemented in `backend/app/intel/scam_network.py`; the subtask S3.10.01 was incorrectly NOT STARTED. Updated it to TESTING with verified implementation/test evidence and explicit unresolved hosted-CI and production gaps.
- Historical exact-head hosted backend checks at four recorded implementation commits failed; no root cause is claimed and latest remote main has no attached workflow run. The fixture suite currently passes locally. Public-address production verification remains outstanding.
- Parent S3.10 remains TESTING. Parent weighted progress remains 38.61% (V1 100.00%, V2 14.47%); subtask-weighted progress increased from 1.00% to 1.25% due to the verified subtask transition. Register remains 209 parents + 329 subtasks = 538 entries.
- S3.7 remains TESTING after 31/31 module tests passed on exact remote main; its path fixture is synthetic and production public-case verification remains open.
- Existing renderer and consistency check pass. No task accepted, merged, or deployed.

## S5.7 terminal CI checkpoint · 2026-12-16 17:14 UTC

- Backend PR #459 exact head `1906aaaba7b25a84217b3b0527cbd73611de8e28` now passes all six hosted workflows: backend 49853915638, live 49853915807, commercial 49853915796, frontend 49853915650, security 49853915717, and browser 49853915672. Full backend regression passed 1,137 tests/1 warning; focused pack suite passed 9/9/1 warning.
- Dependent UI PR #479 exact head `2bde71e448274e7624ebd797699d45a06e31ff33` reads `source_last_verified` separately from `last_reviewed`; UI suite passed 5/5 and syntax checks passed. PR #479 is stacked on #459 and has no hosted checks on its feature base.
- S5.7 remains IN PROGRESS: both PRs are open/unmerged; review, authorized integration and production verification remain. No completion percentage changed.
- Refreshed the canonical JSON and generated ROADMAP.md/dashboard. `scripts/roadmap.py --check` and `git diff --check` pass. Current totals remain 538 entries, parent-weighted 38.61% (V1 100.00%, V2 14.47%) and subtask-weighted 1.25%.

## S6.7 notification regression checkpoint · 2026-12-16

- Reverified on latest remote main `c87ea5a2de791a212dc84a23b30e1ea34c21c407`: `backend/tests/test_notifications_ui.py -q` passed 1/1 and `node --check frontend/notifications.js` passed.
- Prior owner deployment evidence is retained. The requested authorized test-account production check remains outstanding; S6.7 stays TESTING.
- Regenerated the canonical Markdown/dashboard and verified with `scripts/roadmap.py --check`; no status or percentage changed. Register remains 538 entries, parent-weighted 38.61% (V2 14.47%), subtask-weighted 1.25%.

## S12.7/S12.9 public-claim and homepage checkpoint · 2026-12-16

- PR #411 exact head `9b8d49ada3fc73b7f8f06e00463b55cec6b97f42` has all six hosted workflows green and 13 focused `test_home_tour.py` tests passing with one deprecation warning. The PR body was refreshed with terminal evidence.
- The patch removes the blanket “every capability is live” and 37-network tracing claims, shows per-network coverage/provider health limits, and keeps examples illustrative. PR remains open/draft/unmerged; production rendering/accessibility check remains outstanding. S12.7 and S12.9 stay IN PROGRESS.
- Canonical JSON, generated ROADMAP.md and the master dashboard are synchronized; consistency check passes. No progress percentage/status changed; 538 entries remain.

## S12.8 methodology pages checkpoint · 2026-12-16

- PR #405 exact head `05f852330f3be57a7f4b18e0aab392107c6d32b0`: all six hosted workflows pass. Focused public-page/legal UI tests passed 4/4; JavaScript syntax checks for footer, case-report helper and test file passed.
- PR #405 remains open/draft/unmerged. Production rendering/accessibility and review remain; S12.8 remains IN PROGRESS.
- Canonical task evidence and generated dashboard are synchronized. `scripts/roadmap.py --check` passes; progress and 538-entry count unchanged.

## PR #401 exact-head CI observation · 2026-12-17

- At roadmap branch head `31325d45ccfc78586ffd8f89bd5bf67aaec62126`, security, browser security, frontend syntax, commercial entitlements, and live-network smoke workflows completed successfully. The backend workflow remained in progress at the observation time. These results apply only to this exact head.
- The PR remains open and unmerged. This documentation update will trigger new checks; the prior-head results are historical and do not verify the new commit.
- No task status or completion percentage changed. The register remains 209 parents + 329 subtasks = 538 entries; weighted progress is recalculated from the existing task statuses.

## S12.7 production-claim recheck · 2026-12-17 IST

- Read-only GET against the deployed homepage confirmed the 37-network meta-description, “See a live 3D trace” CTA, and static 37/blockchains-supported hero remain live; the adjacent 3D label calls it illustrative and not live.
- The public network API returned 37 enabled records and 3 disabled. The enabled rows reported LIVE 35, DEGRADED 1, OFFLINE 1. These are endpoint status labels, not proof of full transaction-history or tracing support.
- PR #411 has the correction on S12.7 implementation head `a67da93ae23377a793374998b1268f4e8c201fd0`; focused regressions pass, frontend/security/commercial/browser workflows pass, and backend/live workflows remain in progress. The PR is open and undeployed. S12.7 remains IN PROGRESS.

<!-- CURRENT OPEN PR AUDIT START -->
## Current open-PR exact-head reconciliation — 2026-12-17

Mapped 42 active/testing/code-complete task references to 39 current open PRs. All queried PRs are open and unmerged. Exact-head Actions: 25 PRs have all six workflows successful; 6 have five successes and a failed live-network smoke; 8 have no workflow runs on their current head. No status or acceptance criteria changed.

| Task IDs | PR | Current head | Base | Exact-head Actions |
|---|---:|---|---|---|
| S2.11 | [#398](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/398) | 702ab07319b44888ff001a617dac6dc76c297872 | main | 5/6 passed; failed: AMLPro Live Network Smoke Checks |
| S2.12 | [#403](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/403) | 6833bec7fc8f8eadb87c3e46afbbea4f1f83900d | main | 5/6 passed; failed: AMLPro Live Network Smoke Checks |
| S12.8 | [#405](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/405) | 05f852330f3be57a7f4b18e0aab392107c6d32b0 | main | 6/6 passed |
| S7.8 | [#406](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/406) | f14fc627012fc1b5e5cf0137eb37f750ef6c2fe1 | main | no exact-head workflows |
| S1.10 | [#407](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/407) | e8a456ca1980cb5366e3984208b0f91d3fd4a277 | main | 5/6 passed; failed: AMLPro Live Network Smoke Checks |
| S1.10 | [#409](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/409) | fcd4f65f7e10becd19986ab96c984a6b605f5227 | main | 5/6 passed; failed: AMLPro Live Network Smoke Checks |
| S1.11 | [#410](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/410) | 0255cc52d83b7541e45a7f70a726c7ff9a9802e5 | main | 6/6 passed |
| S12.9 | [#411](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/411) | a67da93ae23377a793374998b1268f4e8c201fd0 | main | 6/6 passed |
| S1.13 | [#413](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/413) | 167c5461549cdaa05a7fba2d3473d0b20743febe | main | 6/6 passed |
| S12.10 | [#414](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/414) | 3b43aba1159de79707584c3b9d70176510c56e0b | feat/s12-9-homepage-consolidation | no exact-head workflows |
| S13.2 | [#416](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/416) | 5872b5bc770f076211c3b47964903c5b4f8a618e | main | 6/6 passed |
| S1.11 | [#418](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/418) | 08f5c52a5d7b172dfe0566d5de32b397110abe24 | main | 6/6 passed |
| S2.9 | [#420](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/420) | 85b1f226f81ae717ada0fbb3c170b74a3b7861e1 | main | 6/6 passed |
| S2.9 | [#421](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/421) | 399d577dc9b7cf7f976b636122a9986fc49904d3 | f14fc627012fc1b5e5cf0137eb37f750ef6c2fe1 | no exact-head workflows |
| S2.7 | [#422](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/422) | e1fdba26f43cb873fd69758a0871293450e75556 | main | 6/6 passed |
| S1.13 | [#423](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/423) | 1cb742cfe0a46c646f43debe664f21b635cd260a | feat/s1-13-passkey-stepup | no exact-head workflows |
| S2.11 | [#428](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/428) | 70bf8839e59e497bade59a7e83983fb597e9f792 | main | 6/6 passed |
| S1.13 | [#429](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/429) | 5ca2ea8ee08ef6e8a26372699c3a843da5027aa1 | feat/s1-13-passkey-management-ui | no exact-head workflows |
| S2.10 | [#430](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/430) | 7095d1ab0eef491a44ab7904a71678cebf1c3e63 | main | 5/6 passed; failed: AMLPro Live Network Smoke Checks |
| S2.7 | [#432](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/432) | 471b03027d5666f8c4834dfd6b8269fe473d9070 | main | 6/6 passed |
| S4.6 | [#437](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/437) | 263db80fe1e409683e99d0eb165754e7719b59ee | main | 6/6 passed |
| S4.8 | [#440](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/440) | a9a3486580203aa815797dff9e8055018d0e7db3 | main | 6/6 passed |
| S6.8 | [#444](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/444) | ee644e44d3f9507327e55275a74b93b49e68bf1a | main | 6/6 passed |
| S2.13 | [#446](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/446) | ee5cb26b8248809fad8bea289df3266100fb5a5e | main | 6/6 passed |
| S8.7 | [#447](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/447) | f022d0b28b079d7a1b2a9fdbd0e34ea4abc6cdc2 | main | 6/6 passed |
| S2.15 | [#448](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/448) | c96c34b577a44fec056e5de1d317b3c7f93e64ed | main | 6/6 passed |
| S3.13 | [#449](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/449) | 9059c4d62a4ff5557d73ddc7b5cdc77d2696fd5a | main | 5/6 passed; failed: AMLPro Live Network Smoke Checks |
| S7.12 | [#453](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/453) | 363495df7d0beeaea18cb84c40424c0b24897089 | main | 6/6 passed |
| S1.17 | [#455](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/455) | d4cfb58f0ef0d99668595bad68ddf0464c1998aa | main | 6/6 passed |
| S2.10, S6.9 | [#456](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/456) | c78987ffe5d181028a558101d204929c5c958897 | main | 6/6 passed |
| S2.16 | [#457](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/457) | bb9797bbde50bfbf27e65d3a014337422599a880 | main | 6/6 passed |
| S8.11 | [#458](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/458) | 4dc1375cc5d6bfce1bd8f5569cf1b613fa6b173d | main | 6/6 passed |
| S9.6 | [#462](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/462) | 068c319d14a67f4f165086f2d42432f3edbf4eec | main | 6/6 passed |
| S6.8 | [#467](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/467) | 25ff28cf53e91d6fb36bb0863e23e809937fc37b | feat/s6-8-per-watch-health | no exact-head workflows |
| S12.13 | [#473](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/473) | cd80b52e06567062a72f431387d06cd76c93b79b | feat/s12-10-demo-clarity | no exact-head workflows |
| S2.14 | [#476](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/476) | ed9c76d117ade7ba90d6c1b09628aec33410a6b8 | main | 6/6 passed |
| S2.16 | [#478](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/478) | 49369bf6241809ee1177423865846dc5e20abed3 | test/s2-16-provider-schema-regression | no exact-head workflows |
| S5.4 | [#482](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/482) | e71fdaf4d567ccc9bee5fa4bc330df5a4a57fe77 | main | 6/6 passed |
| S6.9, S6.9.01, S6.9.02 | [#483](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/483) | 480fcae7e09287f856afb2a6745849c52b367008 | main | 6/6 passed |
<!-- CURRENT OPEN PR AUDIT END -->
