# AMLPro Phase B recovery checkpoint

Base commit `a7695c428a06c4e8c77e517e6dbb31768622b954`. Resume by confirming current main and each PR head. All implementation branches target main and await review and authorized merge.

| Work | Status | Evidence |
|---|---|---|
| A02 audit publication and PR triage | In Review | [#207](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/207). All 54 legacy PR heads and declared bases rechecked against the pinned audit and unchanged. [Reconciliation](https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/docs/phase-a-audit-evidence/docs/PHASE_A_PULL_REQUESTS.md). |
| A02 governance | In Review | [#208](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/208). Persistent work selection, security, evidence and recovery rules. |
| A03/A20 backup integrity | In Review | [#209](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/209). Windows local regression 724 passed. Both hosted Windows and Linux jobs passed 724 tests. Hosted [Linux and Windows backend workflow](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47889926462) verifies the branch. POSIX mode checks apply on POSIX. Windows setup reports inherited directory permissions. Restore uses a stopped service and verified backup. |
| A04/A06 capability verification | In Review | [#210](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/210). 40 adapter declarations and 37 default-enabled verified offline. [Keyless hosted matrix](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47889754405/job/146876486000) observed 32 LIVE and eight PARTIAL of 40. |
| A05 provider failover | In Review | [#211](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/211) ports the topic-only log refusal handling from conflicting [#201](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/201). Local chain regressions 57 passed. The [ChainGate probe](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47890289042) reported Arbitrum rate limiting, with four of five RPC endpoints reachable. No evidence that the patch supplies full indexed BSC history. |
| A07 wallet history provenance | In Review | [#212](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/212) ports the narrow completeness and cursor behavior from stacked [#114](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/114). Local intelligence and assistant regression passed 39 tests at head `3611ecacf981`. |
| A01 branch protection | In Review | [Active ruleset](https://github.com/mukesh-AmlPro/crypto-investigation-engine/rules/28953321) targets the default branch, blocks deletion and non-fast-forward updates, requires one approving review, stale review dismissal and conversation resolution. Strict required checks are `test`, `syntax`, `security-tests`, `dependency-audit`, `entitlement-tests`, and `Stored XSS (Chromium, real API)`. The added Windows check is additional CI coverage. |
| A23 Project tracking | Blocked | [#213](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/213) implements scheduled reconciliation, with [offline CI](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47892793190) passing. [Project 4](https://github.com/users/mukesh-AmlPro/projects/4) needs a user token with edit access and the `project` scope before live apply and read-back. The execution approval policy rejected issue creation and updates. |
| A17 sanctions freshness | In Review | [#214](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/214) preserves the last verified snapshot after failed refreshes and reports stale negative results as insufficient data. Local screening and intelligence regression: 41 passed. |

The [23 work items and existing issue mappings](https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/docs/phase-a-audit-evidence/docs/PHASE_A_AUDIT.md#master-task-inventory-and-issue-mapping) contain dependency, acceptance and test details. Keep the issue mapping and preserve issue #136 as closed. After Project access is restored, reconcile existing items by issue and task ID before adding any cards. The issue-backed work remains open until accepted, reviewed and merged.

## Network capability observations

The all-registered run used public sources without provider keys. The [default-enabled job in the same run](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47889754405/job/146876485254) recorded 33 LIVE and four PARTIAL in its strict 37-network public matrix. The separate [audit PR run](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47888704905/job/146872724275) also recorded 33 LIVE and four PARTIAL in its strict matrix. Its preliminary smoke step reported 32 LIVE, demonstrating variability by probe and sample. Neither observation establishes archive completeness or production availability.

| Network | Default enabled | Result | Validation | Status | Balance | History | Pagination | Transaction |
|---|---|---|---|---|---|---|---|---|
| bitcoin | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| ethereum | Yes | PARTIAL | ok | ok | ok | provider-limited | not exercised | unverified |
| tron | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| bnb-smart-chain | Yes | PARTIAL | ok | ok | ok | provider-limited | not exercised | ok |
| polygon | Yes | PARTIAL | ok | ok | ok | provider-limited | not exercised | unverified |
| arbitrum-one | Yes | PARTIAL | ok | ok | ok | partial | ok | unverified |
| optimism | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| avalanche-c | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| base | No | PARTIAL | ok | ok | ok | provider-limited | not exercised | ok |
| sonic | Yes | PARTIAL | ok | ok | ok | provider-limited | not exercised | ok |
| scroll | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| celo | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| mantle | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| zksync-era | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| unichain | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| ink | Yes | LIVE | ok | ok | ok | ok | single | ok |
| soneium | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| worldchain | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| rootstock | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| fuse | Yes | LIVE | ok | ok | ok | ok | single | ok |
| metis | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| flare | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| manta-pacific | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| boba | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| shape | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| solana | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| litecoin | Yes | LIVE | ok | ok | ok | ok | single | ok |
| bitcoin-cash | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| dogecoin | Yes | LIVE | ok | ok | ok | ok | single | ok |
| xrp-ledger | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| cardano | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| ton | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| polkadot | No | PARTIAL | ok | ok | ok | provider-limited | not exercised | unverified |
| cosmos | Yes | LIVE | ok | ok | ok | ok | single | ok |
| near | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| stellar | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| algorand | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| sui | Yes | LIVE | ok | ok | ok | ok | ok | ok |
| aptos | Yes | LIVE | ok | ok | ok | ok | unsupported | ok |
| monero | No | PARTIAL | ok | ok | unsupported | unsupported | unsupported | ok |

Ethereum, BNB Smart Chain, Polygon, Base and Sonic public sources rejected broad log history during the all-registered run. Arbitrum returned bounded RPC history after its explorer rejected the request. Polkadot requires Subscan for history. Monero confirmed transaction lookup and cannot expose address balances or histories by design. Unverified transaction rows had no usable hash in the discovery or sampled history. Keep Base, Polkadot and Monero disabled by default unless the product decision and provider evidence change.

## Resume order

1. Review the scoped PRs above and confirm exact-head checks. Keep the pre-existing local changes in their original workspace and use a clean main-based work area for integration.
2. Recheck provider limitations on repeatable sources and retain typed partial coverage. Close or supersede the old overlapping PRs only after validating unique behavior against main.
3. Use the Phase A dependency plan for cursor evidence, normalized transaction evidence, bridge corroboration, advanced graphs, monitoring and sanctions coverage. Retain the original product scope and keep each feature under its existing issue.

## Resume checkpoint 2026-12-08

Current main verified at `49e6ec4767c22c54a15337242828e72d1730c275`, which includes the owner merge of the Project Board workflow in [#213](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/213). The dirty local checkout was preserved. The verified remote base and each development slice were reconstructed separately.

| Work | Current state | Verification |
|---|---|---|
| A23 Project diagnostics and permissions | [#215](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/215) In Review, live apply Blocked | Local 15 passed. [Hosted offline validation](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47905598655) passed. Queries list fields independently of optional evidence, include archived memberships, and check write access before apply. Diagnostic messages redact the active token and PAT-shaped values. |
| A08 EVM contract creation evidence | [#216](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/216) In Review | Local receipt/execution/forensics subset 26 passed. [Hosted backend](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47906157449) 725 passed. Successful creation credits the contract address in the receipt, reverted creation charges only gas, and a missing recipient is called out. |
| A22 Screening UI and evidence exports | [#217](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/217) In Review | 32 frontend scripts passed local syntax and 2 UI regressions passed locally and in the [required syntax job](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47906161765). Tests cover separate CSV records, safe plain-text cells, unsafe source URLs and invalidation after failed rescreen. |
| A03 CI scheduling and duplication | [#218](https://github.com/mukesh-AmlPro/crypto-investigation-engine/pull/218) In Review | Local YAML checks preserved required job IDs and PR/main triggers. The scoped optimization removes duplicate JS syntax and full Python-suite runs, keeps standalone entitlement verification, and makes provider credentials manual opt-in. Hosted backend passed 722 tests before the final keyless-workflow commit. |

### Local execution evidence

- The complete Windows integration run passed **727 tests with one warning**. The tested configuration combined reconstructed main, the backend compatibility changes from open PR #209, and the contract creation change from #216. It is integration evidence. Exact-head hosted evidence for #216 is linked above.
- The same run contained **100 passing tests** matching the CI security test selection. The high-signal scan checked **351 files** and found zero possible secrets. Production configuration failed closed when mandatory secrets were absent. Local testing used the existing offline Python dependency cache. No new local advisory database scan was performed.
- Offline checks instantiated and verified the declared capabilities for **40 registered** networks and **37 enabled by default**. New direct local Ethereum and Bitcoin public-source requests failed to connect. The latest [strict keyless hosted matrix](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47905598663/job/146930232847) observed **32 LIVE and 5 PARTIAL of 37**. Keep the historical 40-network observations above dated separately.

### Current blockers and recovery

- The [failed Project 4 run](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47899027523) stopped at its first GraphQL read. Its original diagnostics omitted the error payload, so the exact cause remains unverified. The #215 fixture run verifies the safer request and error paths. After owner review and authorized merge, start with the read-only Project preview. Confirm board identity, edit access and field configuration before applying and verifying any mutations.
- The [backend startup failure](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47900054991) returned zero jobs, with no job log explaining the startup rejection. Later standard hosted runs executed successfully. Deployments, billing settings and required rules were left untouched.
- Keep later Phalcon-style execution work, graph workflows and monitoring on their existing issue paths and honor dependent review gates. Recheck exact PR heads and CI before proceeding. Maintain the 23-item mapping and leave work in review until its acceptance and merge conditions are satisfied.
