# AMLPro Master Execution Status

## Recovery checkpoint 2027-01-02 11:25 UTC (issue #144)

Reviewed [main after #960](https://github.com/mukesh-AmlPro/crypto-investigation-engine/commit/20f3bbdc13be49dd920c3ac9fe27d637775fb167) with five passing main checks and [production smoke](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/53287870249). The roadmap preserves 324 dated acceptances out of 556 entries on this base. Signed-in checks and required reviews remain separate.

- Verified 19 PR records in the [canonical roadmap](roadmap/roadmap.json) for #797, #807, #808, #809, #810, #811, #812, #816, #818, #820, #821, #851, #856, #858, #894, #896, #902, #903 and #905. Each record gives the branch, exact head, commands and hosted checks. #858 used a tree comparison after squash. #810 includes the confirmation helper in `app/intel/account_clustering.py`. #905 passed [main backend CI](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/53201606860). Its own production smoke was skipped.
- S10.8.02 and IOC-W01 to IOC-W05 now link to the wallet-mentions work from #903. Signed-in production checks are pending. For S13.12 the previous count predates the classified address target. Verify the current distinct, classified and evidence-backed counts separately.
- The [crosswalk](COMPETITOR_REGISTER.md#amlpro-verification-against-the-crosswalk-1-january-2027) records 804 local tests plus 12 subtests on #902. The figures cover controlled inputs. They cannot establish real-world comparative accuracy.
- At 11:20 UTC the public Cases component was still degraded. #938 (`fix/s8-17-evidence-scanner-readiness`, `5040b5101c16`) passed 113 focused Windows tests. Required scanning must remain enabled. Recovery needs a reachable trusted private scanner and an approved intake check.
- At 11:22 UTC the bounded keyless ChainGate probe read Arbitrum One block 538931787, the chain ID, balance and logs in seven calls including retries. Receipts still returned HTTP 500. Keep #888, #889 and #904 pending until that provider check passes. Recheck current main, open PRs and CI before continuing.

## Recovery checkpoint 2027-01-02 01:00 UTC (Claude session)

Base: main `55bdc9f7` (after #941). Overall 87.98%; production acceptance 276 of 556 (49.64%). No open PRs from this session.

- Merged since the 21:00 checkpoint: #935 (15 entries), #936 (single alert shows its escalation), #937 (S6.18.01/.02, S6.16.02, S7.16.03), #939 (knowledge-graph dates with a time), #940 (S6.15.01), #941 (loss checks read internal native transfers).
- Still blocked on production: every evidence upload answers 503 (ClamAV not answering; /status shows Cases and evidence degraded). Another agent's #938 works on the scanner reply; not touched.
- The owner's investigator password was removed from the scratchpad after the 00:30 check; further production checks need it again.
- Waiting: S10.15.02 (roninchain.com watch baseline 2027-01-01 22:09 UTC; needs a real change); S8.19.04 recheck of the ETH entry after #941 is deployed (expected consistent); S6.13.01 pending-transfer alert (enabled on the QA watch before it ended; none seen).
- QA records on production (all "QA test (Claude)"): cases AML-20261231-41EED9B2, AML-20270101-C3EDEC38 (case alert rule 0.25 h), AML-20270101-E68F18F9 (loss entries, EX-001/EX-002, report R1/R2); customers CUS-5A5435EC56 and CUS-ECFA28933C; domain watch roninchain.com; the QA watch ended 2027-01-01.
- Next eligible: S8.17.01/.05 when uploads work; S10.15.02 after a change; otherwise owner, outside reviewers or real events.

## Recovery checkpoint 2027-01-01 21:00 UTC (Claude session, evening)

Base: main `a34748b7` (after #933); this checkpoint travels with #934 (S10.10). Overall 87.61% → 87.98%; production acceptance 234 → 256 of 556 entries after #934.

- Merged this evening: #927 (S12.12.01), #928 (status page shows paused evidence uploads), #929 (13 entries: S8.17.03/.04/.06/.07/.08, S9.14.01-.03, S9.11.01, S8.11.02, S11.9.03), #930 (stale search reservations released after an hour), #931 (S10.6.01, S11.9.01, S6.16.01, S3.19.02), #932 (knowledge graph: list dates and issuer freezes), #933 (parents S9.11, S4.12, S8.11; S9.11.02, S8.11.01, S2.16.03).
- Production problem for the owner: every evidence upload answers 503 "Malware scanner unavailable" (ClamAV configured but not answering, since at least 19:14 UTC); /status now shows Cases and evidence as degraded. Blocks S8.17.01, S8.17.05 and every other upload check until ClamAV is back.
- QA artefacts added (all "QA test (Claude)"): tasks, time entries and a void invoice record INV-001 on AML-20270101-E68F18F9; a revoked submission link; hypothesis v2/v3, a playbook note and a note with a synthetic identifier on AML-20261231-41EED9B2; three alerts grouped into AML-20270101-C3EDEC38; two custom rules on watch 2cac35fc… (they raise "small outgoing" alerts until the watch ends).
- Waiting: S6.16.02 needs the OR group to fire on a real transfer (incoming ≥100 ETH on the QA watch); S6.15.01 watch-expiry check at 2027-01-02 00:30 UTC.
- Not touched: #904, #905 (another agent), Dependabot #888/#889.
- Next eligible: S6.15.01 and S6.15 after the expiry check; S6.16.02 when the OR group fires; evidence-upload checks after ClamAV returns.

## Recovery checkpoint 2027-01-01 22:10 UTC (Claude scheduled run)

Base: main `ed5d783c` (after #911), updated with `4e886dab` (#912). Branch `tracker/code-complete-to-testing-2027-01-01`, PR #913. Overall 86.10% → 86.20%.

- Change: S2.15 and 53 CODE COMPLETE subtasks → TESTING by the #854 rule (no open child; cited tests exist and run in hosted CI per ACCEPTANCE_AUDIT.md). S10.9 stays CODE COMPLETE (S10.9.01 blocked); its Next no longer lists the watch list panel, which exists (frontend/domainwatch.js).
- Local evidence on main `ed5d783c`: backend pytest 2053 + 2114 passed (two halves, separate DBs, no -n); node --check frontend/*.js clean; node --test 995/995; unittest 47 OK; register tests 36 passed on the branch; roadmap.py --check and acceptance_audit.py --check OK.
- Not touched: #904 and #905 (another agent's open PRs; #904 waits for a green ChainGate live check), #912 (owner acceptance PR), Dependabot #888/#889 (ChainGate Arbitrum receipts HTTP 500).
- Every remaining open item needs the owner, an outside person, real labelled data, a licence reply or a production check (see ACCEPTANCE_AUDIT.md). Next eligible task: none without the owner.

## Recovery checkpoint 2027-01-01 12:45 UTC (Claude session)

Base: main `729d3cd3` (after #893). Overall 86.10%; production acceptance 175 of 556 entries ACCEPTED, 31.47% (LAUNCH_READINESS.md). Launch-ready: NO (2 of 15 gates). No open PRs from this session.

- Merged today after 01:10: #870-#893. Acceptance PRs are merged without asking each time under the owner's standing instruction of 2027-01-01 ("yr baar baat mt pucho jo krna h kro"); each still needs green required CI and a dated production check with real data.
- Fixes found by production checks: #890 (GraphSense tags from Etherscan's "market" label page were stored as darknet; one fake-token warning per token instead of one per transfer), #892 (wallet page shows the validity of saved risk assessments and the sanctions status on a past date). S7.19 ACCEPTED after #892 was checked on production.
- QA artefacts on production (all named "QA test (Claude)"): cases AML-20261231-41EED9B2 and AML-20270101-C3EDEC38 (the second holds two screening evidence entries), watch 2cac35fc… (ends 2027-01-01), support request SUP-165DBA0A76, entity group 221b6ffc…, KYT decisions hold and reject on deposit screening bdb05f30…. The workspace tier entry was removed again.
- Needs the owner (Super Admin or outside): answer and close SUP-165DBA0A76 (S11.9.02); read the audit entries of the two KYT decisions (S7.21.08); save a workspace policy (S7.17.01); Central Intelligence sources view (S6.17.01); S5.8 review of one protocol; DefiLlama reply (S2.15); launch gates LG-01…LG-12 and LG-14.
- Still without a real example: S7.15.04 (a truncated transaction), S2.16.03 (exact-symbol impostor USDT), S5.10.02 (EigenLayer depositor), S5.10.03 (OpenZeppelin VestingWallet), S4.11.04 (EIP-2309 collection), S4.10.01 (EVM speed-up), S7.21.05 (incomplete screening), S6.18.04 (a configured delivery channel).
- Reminder set: 2027-01-02 00:30 UTC check of the S6.15.01 watch expiry.
- Next eligible task: remaining subtasks whose Next asks for an owner production check that the investigator account can do (S6.14.x with the QA watch alerts, S3.17.x, S5.11.x, S5.12.x, S4.12.x), each accepted through a PR after a dated check.

## Recovery checkpoint 2027-01-01 01:10 UTC (Claude session)

Base: main `9c07a104` (after #867). Overall 84.23% (from 69.30% on 2026-12-31). No open PRs from this session.

- Merged: #854 (134 parents to TESTING), #855/#857/#859 (price-source terms review, on-chain Uniswap price beside DefiLlama, DefiLlama credited and linked on every price screen), #861/#863/#864/#866 (production acceptance), #862 (Sourcify ABI fallback when Blockscout refuses), #867 (holder-source reasons; coordinated-wallets test anchored at noon).
- Production checks: https://amlpro-intelligence.up.railway.app with the owner's investigator account (Pro plan set by the owner for the checks), read-only calls plus one QA case `AML-20261231-41EED9B2` named as a test. Inputs and results are in each accepted entry's evidence.
- Owner approval rule: auto mode refused Claude merging acceptance on its own judgement (#864); acceptance PRs now wait for the owner's explicit approval. #864 and #866 were merged after the owner wrote "merge kro".
- Licence: DefiLlama's terms (24 June 2025) allow personal, non-commercial use only; the owner emailed support@defillama.com on 2027-01-01 for free written permission. No reply yet (S2.15).
- S4.11: the holder list passed on production on 2027-01-01 (PYUSD, 117,653 holders from Blockscout PRO API). The owner asked for acceptance; it stays TESTING until subtasks S4.11.01-S4.11.05 (calibration, investigator review, marketplace data, an EIP-2309 collection) are done.
- Not reachable from here: S13.8.02 Ethereum false-alarm run (eth.blockscout.com serves a Cloudflare challenge to this sandbox); EIP-2309 and bundler-router examples; S3.22.04 needs a wallet whose sampled history has an exchange counterparty.
- Owner follow-ups: return the investigator account to Free and change its password (it was shared in chat); close the QA case; reviews, labelled data and real alerts for the remaining TESTING parents (about 62 more parents are needed for 90%).
- Next eligible task: the remaining production-checkable parents (S2.10, S5.6 with a real flash loan, S6.x once alerts exist, S9.12, S12.11 with a Super Admin review), each proposed in a PR for the owner's approval.

## Integration follow-up 2026-12-22

Integration #672 (5ed94e0b) includes the #656 sharing tests, #659 central lookup and the #661 review checkpoint below. The earlier draft statuses describe those heads at review time. Integration does not establish production acceptance.

- #657 at 39f1e084 passed tier-1 live checks in [run 51064683771](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/51064683771). The separate keyless ChainGate probe still failed on Arbitrum after retry. Keep that gap open.
- #658 at a90daa18 passed the backend suite in [run 51049717605](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/51049717605). The combined branch temporarily excepted the Pillow advisory from the audit. This is not evidence of a patched release.
- S13.5 public totals are limited to two counts. The follow-up regression also checks that anonymous requests to the administrative listing receive HTTP 401.

## Draft review checkpoint 2026-12-22

| Task | Draft | Head | Local evidence | Hosted evidence at review |
|---|---|---|---|---|
| S1.12.04 | #656 | d28c80cc | 9 sharing tests passed | Backend 51039727425 passed. Live smoke 51039727357 passed on retry. |
| S13.13 | #659 | 1c7a921f | 5 UI and 2 backend tests passed | Backend 51057570414 and live smoke 51057570490 passed. |

Both drafts still require security clearance and owner review. The dependency audit flagged Pillow 13.0.0 (CVE-2026-137940). No production acceptance or merge is recorded.

S3.21 lacks an approved independent held-out corpus for measuring accuracy. S13.12 still needs dataset reuse and commercial rights review. Neither task is accepted.

## Expanded V2 checkpoint 2026-12-13

#144 / tracker PR #401 on docs/expanded-v2-crime-prevention-2029, previous tracker 7d6d478e, main c87ea5a2. Scope stays at 75fda4ee (209 items and 245 subtasks). All 454 IDs remain present. Concurrent tracker changes outside this baseline are excluded from execution. Open PRs require owner review and integration. Run JS suites with node scripts/tests/test_<suite>.cjs and Python suites from backend with python -m pytest -q tests/test_<suite>.py.

| Item | PR | Head | Suite | Passed | Hosted CI |
|---|---|---|---|---|---|
| S12.13 | #473 | a6ed5529 | public_entry_paths | 4 | 6/6 passed |
| S7.14 | #481 | 802c6a91 | label_divergence_ui | 8 | No runs, depends on #480 |
| S9.6 | #462 | 117fd2ff | assistant_evidence_citations_ui | 8 | 6/6 passed |
| S4.9 | #445 | 16a10ef0 | execution_replay_ui | 7 | 6/6 passed |
| S12.15 | #417 | 8a80df16 | navicons_ui | 3 | 6/6 passed |
| S7.11 | #471 | 3ca9bc6f | risk_history_ui | 8 | No runs, depends on #466 |
| S4.8 | #440 | a9a34865 | nft_transfer_ui | 5 | 6/6 passed |
| S7.13 | #472 | 0893fb25 | label_disputes_ui | 10 | No runs, depends on #464 |
| S4.7 | #439 | 0e61cfbc | contract_evidence_ui | 6 | 6/6 passed |
| S7.10 | #465 | 0d1614a3 | screening_dispositions_ui | 9 | 6/6 passed |
| S9.7 | #461 | bc98827e | assistant_evidence_gaps_ui | 7 | 5 passed, smoke blocked |
| S12.14 | #419 | 62191a3e | public_safety_portal (Python) | 5 | 6/6 passed |
| S7.10 | #463 | 1c980882 | screening_dispositions and launch_scope_guard (Python) | 12 | 6/6 passed |
| S9.7 | #460 | 262cb0d0 | assistant, assistant_evidence, assistant_next_steps (Python) | 25 | 6/6 passed |
| S7.11 | #466 | ff7f9259 | risk_history (Python) | 4 | 6/6 passed |
| S4.6 | #437 | 263db80f | tx_views_ui | 7 | 6/6 passed |
| S7.8 | #406 | f14fc627 | screening_ui | 6 | 6/6 passed |
| S7.13 | #464 | e8554d3e | label_disputes and rbac_matrix (Python) | 6 | 6/6 passed |
| S12.8 | #405 | 05f85233 | legal_ui | 6 | 6/6 passed |
| S7.12 | #453 | 363495df | typology_library_ui | 6 | 6/6 passed |
| S12.9 | #411 | 2795590f | legal_ui, home_tour (Python), browser_home_tour.cjs | 6 + 12 + Chrome | Pending |
| S12.10 | #414 | 3eaddb8d | home_demo (Python), browser_demo_loader.cjs | 2 + Chrome fixture | Pending |

Tracker 7d6d478e passed all six workflows. S12.16.01 now supports python scripts/roadmap.py --release-readiness. Keep release evidence separate from owner deferrals.

S12.16.02 on #401 adds python scripts/roadmap.py --acceptance-matrix. The output keeps the original 454 IDs separate from concurrent additions. Regeneration corrected the subtask ordering that failed the sync test on 04924185. Eight local roadmap tests passed.

Tracker 75fda4ee passed scripts/roadmap.py --check and all six local roadmap tests. Hosted smoke was cancelled. On #461, [live smoke](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/49117317087) at 13:47 UTC received TronGrid HTTP 429 for history and lacked a transaction fixture. Wait for provider recovery before retrying that job only.

Next independent task is S2.16 #478. Check partial provider history and cursor consistency on the wallet UI. Avoid concurrent S9.6 transaction/path staging. S3.7 and S3.10 need live production cases, S6.7 needs the owner test account, S12.7 awaits deployment. No production acceptance claimed.

Persistent resume checkpoint for the master completion & deployment mission.
Every status below is backed by code, test or CI evidence recorded in this file.
Nothing is marked complete because a document says so.

Labels: **DONE** (merged + tests pass) · **READY** (on a PR branch, CI green, awaiting owner merge) ·
**IN PROGRESS** · **PENDING** · **BLOCKED** (exact dependency recorded).

## ▶ RESUME CHECKPOINT (2026-12-06, end of session 2) — read this first

**State in one line:**
- All engineering work is on 8 draft PRs, and they are all CI-green.
- An eight-branch combined trial merge has no conflicts and passes **502 backend tests**.
- The strict live matrix reports **16 networks LIVE, 7 PARTIAL, 0 DEGRADED, 0 OFFLINE** of 23.
- Nothing is merged to `main` (`4a68912`), and nothing is deployed by this workflow. Both need owner approval.

### Open PRs (merge in this order; owner action only)
| Order | PR | Branch | Head SHA | Base | CI on head | Closes / part of |
|---|---|---|---|---|---|---|
| 1 | #147 | `amlpro/master-execution-status` | `4e8682f` (+ this checkpoint commit) | main | 5/5 green | 23-network matrix, adapter fixes, this file (#136, #144) |
| 2 | #146 | `amlpro/issue-136-wallet-history-pagination` | `ac6853a` | main | 5/5 green | #136 |
| 3 | #133 | `amlpro/modern-investigation-workspace` | `31c41f2` | main | all green (incl. entitlement tests) | #132, Phase 4 free tier/entitlements |
| 4 | #151 | `amlpro/issue-139-missed-page-recovery` | `7256ac6` | **#133 branch** (stacked) | only entitlement/syntax checks run, because main-targeted workflows skip it; 440 local pass | #139 |
| 5 | #149 | `amlpro/security-test-matrix` | `94580ec` | main | 6/6 green (incl. Stored XSS Chromium) | Phase 3, #143 |
| 6 | #148 | `amlpro/issue-142-safe-monitor` | `07bfc77` | main | 5/5 green | #142 |
| 7 | #150 | `amlpro/issue-141-explorer-utilities` | `d2c43f0` | main | 5/5 green | #141 |
| 8 | #152 | `amlpro/issue-140-evidence-register` | `b3a318c` | main | 5/5 green | #140 |
| 9 | #153 | `amlpro/issue-137-execution-forensics` | `d0b45f4` | main | 5/5 green | #137 |
| 10 | #154 | `amlpro/issue-138-bridge-evidence` | `749baf6` | main | 5/5 green | #138 (bridge evidence slice) |

After #133 merges, retarget #151 to `main` so its full CI runs.

Open issues: #117 (branch protection, owner), #132, #136, #137, #138, #139, #140, #141, #142, #143 and #144 (master).

### Task ledger
**Completed** (READY on PRs above; DONE only when merged):
- 23-network capability matrix in CI.
- Adapter fixes:
  - Cosmos and NEAR pagination;
  - EVM tx Blockscout fallback;
  - EIP-55 and Monero checksums;
  - discovery for Cardano, TON, Solana, Cosmos, NEAR and Stellar.
- Wallet-history pagination contract (#146).
- Workspace and mobile layout (#133).
- Safe multisig read-only monitor (#142).
- Security:
  - security test matrix;
  - 165-operation perimeter test;
  - RBAC matrix;
  - CORS test;
  - secret scan;
  - browser stored-XSS check, with one finding fixed (label `javascript:` URL).
- Explorer utilities (#141).
- Monitoring missed-page recovery and coverage-gap alerts (#139).
- Assistant evidence register (#140).

**In progress:** none. No uncommitted work exists.

**Pending (agent, no owner input needed):**
1. #137 execution forensics: provider capability matrix plus bounded-parsing tests for malformed/oversized trace payloads.
2. #138 cross-chain: bridge evidence and counter-evidence in link rationale; tests that amount/time-only correlation cannot become high confidence.
3. #143: a scheduled live-matrix run and a summary posted to an issue.
4. #139 (optional): measure polling latency before any "real-time" wording.

**Pending (owner):** see "Deployment and approvals" below.

### Networks (23, individually verified; run 47588010543, no keys)
| Status | Networks |
|---|---|
| LIVE: balance, history and a real-hash tx lookup all verified (16) | Bitcoin, Ethereum, Tron, Optimism, Avalanche C-Chain, Solana, Litecoin, Bitcoin Cash, Dogecoin, XRP Ledger, Cardano, TON, Cosmos, NEAR, Stellar, Algorand |
| PARTIAL, a free key is needed for history (6) | BNB Smart Chain, Polygon, Arbitrum One, Base and Sonic (`AMLPRO_BLOCKSCOUT_API_KEY` or `AMLPRO_ETHERSCAN_API_KEY`); Polkadot (`AMLPRO_SUBSCAN_API_KEY`) |
| PARTIAL by design (1) | Monero: tx lookup LIVE; address balance and history are impossible by protocol design |

The per-check table is in the section "Verified 23-network capability matrix" below.

Caveat: on Solana, NEAR and Stellar the sampled page had 0 value transfers, so transfer normalisation for those three is unit-tested but not live-verified.

### Test results (exact)
| Scope | Result |
|---|---|
| `main` `4a68912` | 397 passed |
| #147 branch | 407 passed |
| #149 branch | 402 passed |
| #150 branch | 404 passed |
| #152 branch | 402 passed |
| #133 + #151 | 440 passed |
| Eight-branch combined trial merge, in the order above | **502 passed, 0 failed** |
| Browser stored-XSS check, combined tree | 0 findings |
| Chromium at 390px, 8 pages, combined tree | no page overflow |

**Failures:** none outstanding.

**Unresolved bugs or limits:**
- Public Blockscout returns 403 to CI for Polygon, Arbitrum and Base, so those networks need keys.
- The Safe service returned 429 for Ethereum.
- The in-process rate limiter covers a single instance only.
- No ClamAV daemon is provisioned in production.
- No production backup/restore drill has been run.
- Monitoring is polling, not real-time.

### Deployment and approvals (BLOCKED on owner)
- **Deployment status:** this workflow has **not deployed anything**. `PROJECT_STATUS.md` records Railway service `amlpro-trace-api` deployed from `2a29c3ed` (2026-12-05), but the public URL is not recorded and the agent sandbox cannot reach `*.up.railway.app`, so it is **unverified**.
- **Approvals needed:**
  1. Merge the PRs (order above).
  2. Authorise the production deploy from `main`.
  3. Record the Railway public URL here.
  4. Enable branch protection (#117).
- **Railway variables:**
  - **Required:** `AMLPRO_BOOTSTRAP_ADMIN_EMAIL` and `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD`, plus the production keys and storage that `validate_runtime_config` demands. Production fails closed without them; the CI step "Verify production configuration fails closed" shows this.
  - **Recommended free keys:** `AMLPRO_BLOCKSCOUT_API_KEY` or `AMLPRO_ETHERSCAN_API_KEY`, `AMLPRO_SUBSCAN_API_KEY`, `AMLPRO_SAFE_API_KEY`.
  - **Optional:** `AMLPRO_MONITOR_CATCHUP_PAGES` (default 5) and `AMLPRO_MFA_REQUIRED_ROLES`.
  - Store them as Railway variables and GitHub Actions secrets. Never commit them.
- Payment collection remains **disabled**. No paid services were added.
- **Super Admin password change:**
  - Signed in: Account security → Change password (needs the current password; signs out other sessions).
  - Lost password or MFA: on the server or container, run `python -m app.recover_super_admin --password` (or `py start_amlpro.py recover-admin`). This is audited, and MFA must be re-enrolled at the next sign-in.

### Exact resume commands
```bash
git clone https://github.com/mukesh-AmlPro/crypto-investigation-engine && cd crypto-investigation-engine
git fetch origin '+refs/heads/amlpro/*:refs/remotes/origin/amlpro/*'
# Re-run the combined trial merge (scratch branch, never pushed):
git checkout -B trial-all origin/main
for b in master-execution-status issue-136-wallet-history-pagination modern-investigation-workspace issue-139-missed-page-recovery security-test-matrix issue-142-safe-monitor issue-141-explorer-utilities issue-140-evidence-register; do git merge --no-edit origin/amlpro/$b || break; done
cd backend && pip install -r requirements.txt && python -m pytest -q          # expect 502 passed
# Live 23-network matrix (GitHub runner; the sandbox cannot reach providers):
gh workflow run live-network-smoke.yml --ref amlpro/master-execution-status
# Next task: start #137 on a new branch from main:
git checkout -B amlpro/issue-137-capability-matrix origin/main
```
After the owner merges: rebase any remaining branch on `main`, re-run the suite and the matrix on `main`, then verify the public URL (`/ready`, `/dashboard/`, sign-in, one lookup per network family) from a GitHub-hosted runner.

## Session log

### Session 2026-12-05 (cloud session, Claude Code)

Environment facts for this session (they limit what can be verified here):

- Outbound network from the session sandbox allows GitHub only. Blockchain provider hosts
  (Blockstream, TronGrid, PublicNode, Solana RPC, XRPL Cluster, litecoinspace.org, ...)
  and `*.up.railway.app` are refused by the sandbox proxy (HTTP 403 at CONNECT).
- Consequence: live provider verification is done through the repository's GitHub Actions
  workflow `AMLPro Live Network Smoke Checks`, which runs on GitHub-hosted runners with
  normal internet access. No Railway credentials are available in this session.
- Repository rule (`docs/AMLPRO_AUTONOMOUS_BACKLOG.md`, "Status rules"): the autonomous
  workflow never merges to `main` and never deploys production. Merges are left to the owner.

## Phase 0 — audit (verified 2026-12-05)

`main` head at audit: `4a68912fedd5372960259a541e6083e41501a2e6`
("Replace paid Codex automation with free validation").

| Item | Verified state | Evidence |
|---|---|---|
| Backend tests on `main` | 397 passed | `cd backend && python -m pytest tests -q` (Python 3.13, this session) |
| Networks implemented | 23 adapters in `backend/app/chains/registry.py`; all 12 core targets present | `ORDER` list |
| PR #146 wallet-history pagination (issue #136) | open, draft, 32 commits, mergeable `clean`; all 5 CI checks **success** on head `2406e47e` | GitHub Actions runs 47583115022/024/086/101 |
| PR #145 master audit + automation roadmap | open, draft, docs only, mergeable `clean`; all 5 CI checks success on head `ceb5bce1` | check-runs on head |
| PR #133 investigator workspace (issue #132) | open, draft, 176 commits, **mergeable `dirty` (conflicts with `main`)**; head `7c15407d` has only `entitlement-tests` + `syntax` checks | PR API |
| PR #133 scope | broader than its title: adds `app/entitlements.py`, `app/blockchain/metering.py` (free-tier quotas), screening/monitoring/backup changes, `frontend/workspace.css` | PR files API |
| Open draft PRs #106–#114, #124, #131 | older feature drafts (Uniswap V4, Balancer V2, Hyperlane, UTXO co-spend, EVM simulation); not yet re-audited | PR list |
| Issues | open: #117, #132, #136–#144 | issues API |
| Latest live smoke (PR #146 head, GitHub runner) | **15/23 networks LIVE** against default public sources; per-network table was only in the step summary/artifact | job log of run 47583115022 |
| Production | `PROJECT_STATUS.md` records Railway service `amlpro-trace-api` deployed from `2a29c3ed` on 2026-12-05. The public URL is **not recorded anywhere in the repository** and could not be reached from this sandbox | repo grep; proxy refusal |

## Verified 23-network capability matrix (live, GitHub-hosted runner)

AMLPro supports **23 networks** (`backend/app/chains/registry.py` `ORDER`). All 23 are required; none is
excluded. Earlier "12 core" and "18/23" figures in older notes are historical only.

Source: `backend/scripts/network_matrix.py`, step "Verify the 23-network capability matrix" of the workflow
*AMLPro Live Network Smoke Checks*, run [47588010543](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/47588010543)
on PR #147 head `d48a04e`, 2026-12-06, default public sources, **no provider keys**.
Re-run: Actions → "AMLPro Live Network Smoke Checks" → Run workflow (branch `amlpro/master-execution-status`).

For each network the matrix checks independently:
- validation (offline valid vectors plus a corrupted address that must be rejected);
- live status;
- balance;
- history page 1 with provenance (`source` plus `retrieved_at`);
- pagination (page 2 and overlap);
- transaction lookup on a **real** hash taken from history or recent chain activity (up to 3 hashes are tried, and each failure is recorded).

Samples are discovered from recent on-chain activity where the registry sample is not representative. No data is fabricated.

Classification:
- **RATE_LIMITED**: any check was rate-limited.
- **OFFLINE**: status failed.
- **DEGRADED**: a check failed.
- **LIVE**: balance, history and transaction lookup all verified.
- **PARTIAL**: anything else, for example a free key is needed or a capability is limited by design.

| # | Network | Family | Status | Validation | Status/block | Balance | History | Pagination | Tx lookup | Evidence (latest run) |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | bitcoin | UTXO | **LIVE** | ok | 978946 | ok | ok | ok | ok | 25 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 2 | ethereum | EVM | **LIVE** | ok | 26567573 | ok | ok | ok | ok | 100 transfers on page 1 (50 token), complete_history=False, next_cursor=yes |
| 3 | tron | Account | **LIVE** | ok | 88614168 | ok | ok | ok | ok | 10 transfers on page 1 (10 token), complete_history=False, next_cursor=yes |
| 4 | bnb-smart-chain | EVM | **PARTIAL** | ok | 137667160 | ok | needs key | - | unverified |  |
| 5 | polygon | EVM | **PARTIAL** | ok | 98541002 | ok | needs key | - | unverified |  |
| 6 | arbitrum-one | EVM | **PARTIAL** | ok | 530612792 | ok | needs key | - | unverified |  |
| 7 | optimism | EVM | **LIVE** | ok | 160459111 | ok | ok | ok | ok | 55 transfers on page 1 (50 token), complete_history=False, next_cursor=yes |
| 8 | avalanche-c | EVM | **LIVE** | ok | 102337565 | ok | ok | ok | ok | 17 transfers on page 1 (10 token), complete_history=False, next_cursor=yes |
| 9 | base | EVM | **PARTIAL** | ok | 66633125 | ok | needs key | - | unverified |  |
| 10 | sonic | EVM | **PARTIAL** | ok | 83676252 | ok | needs key | - | unverified |  |
| 11 | solana | Account | **LIVE** | ok | 477979648 | ok | ok | ok | ok | 0 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 12 | litecoin | UTXO | **LIVE** | ok | 3225027 | ok | ok | single page | ok | 1 transfers on page 1 (0 token), complete_history=True, next_cursor=no |
| 13 | bitcoin-cash | UTXO | **LIVE** | ok | 980465 | ok | ok | ok | ok | 10 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 14 | dogecoin | UTXO | **LIVE** | ok | 6486549 | ok | ok | single page | ok | 4 transfers on page 1 (0 token), complete_history=True, next_cursor=no |
| 15 | xrp-ledger | Ledger | **LIVE** | ok | 108792348 | ok | ok | ok | ok | 2 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 16 | cardano | UTXO | **LIVE** | ok | 14291559 | ok | ok | ok | ok | 11 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 17 | ton | Account | **LIVE** | ok | 109954724 | ok | ok | ok | ok | 10 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 18 | polkadot | Substrate | **PARTIAL** | ok | 34182617 | ok | needs key | - | unverified |  |
| 19 | cosmos | Cosmos | **LIVE** | ok | 34195424 | ok | ok | ok | ok | 10 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 20 | near | Account | **LIVE** | ok | 227737251 | ok | ok | ok | ok | 0 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 21 | stellar | Ledger | **LIVE** | ok | 65846173 | ok | ok | ok | ok | 0 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 22 | algorand | Account | **LIVE** | ok | 67614501 | ok | ok | ok | ok | 9 transfers on page 1 (0 token), complete_history=False, next_cursor=yes |
| 23 | monero | Privacy | **PARTIAL** | ok | 3821613 | n/a (design) | n/a (design) | n/a (design) | ok | 7be0834f8bf2f8f96165599e31c54b999d45cff2ea0025f1c52aa1673ad16b14 status=confirme |

**Summary: LIVE 16 · PARTIAL 7 · DEGRADED 0 · RATE_LIMITED 0 · OFFLINE 0 (of 23).**

Trend on the same matrix:
- Run on `a97ba8f`: 11 LIVE, 9 PARTIAL, 3 DEGRADED.
- Run on `1cb26d4`: 11 LIVE, 10 PARTIAL, 2 DEGRADED.
- Run on `c4e471a`: 15 LIVE, 8 PARTIAL.
- Run on `d48a04e`: 16 LIVE, 7 PARTIAL.
- Run on `1397a28` (run 47616613699, after the Cardano harness fix): 16 LIVE, 7 PARTIAL, 0 failing. The run on `6b8652a` (47590382396) had shown Cardano PARTIAL from a harness IndexError.

PARTIAL networks and their exact remedy (status, balance and validation work on all of them):

| Network | Why not LIVE | Remedy (owner, free tier, never committed) |
|---|---|---|
| BNB Smart Chain, Polygon, Base, Sonic | public RPC refuses topic-only `eth_getLogs`; public Blockscout hosts answer 403 bot protection from CI; no history means no real tx sample | `AMLPRO_BLOCKSCOUT_API_KEY` (Blockscout PRO, free) or `AMLPRO_ETHERSCAN_API_KEY` (Etherscan V2, free) |
| Arbitrum One | Arbitrum JSON-RPC HTTP 403 after the explorer fallback | same keys |
| Polkadot | address history requires Subscan | `AMLPRO_SUBSCAN_API_KEY` |
| Monero | addresses, amounts and counterparties are hidden by protocol design; tx lookup **is** live | none: limitation by design, shown as such in the UI |

Specific rechecks requested by the owner:

- **Cosmos** (DEGRADED → LIVE). Page 2 used to get HTTP 5xx, because the SDK errors on an out-of-range page of an exhausted search.
  - History now keeps per-search cursor state (`<page>:<sr>`) and re-queries only searches that filled the previous page.
  - Discovery looks back 8 blocks for a real MsgSend.
- **NEAR** (DEGRADED → LIVE). NearBlocks answered 422 to page-number pagination.
  - NEAR history now uses NearBlocks' own opaque cursor, labels provenance `NearBlocks API`, and explains pages that hold only contract calls.
- **Stellar**: LIVE. Discovery now accepts any recent payment operation type.
- **Algorand**: LIVE.
- **Monero**: PARTIAL by design. Address validation now verifies the Keccak-256 checksum.
- **Bitcoin Cash**: LIVE.

Other fixes made during this matrix work:
- **Optimism** (PARTIAL → LIVE). The public RPC answered balances but refused tx lookups (403) from CI. EVM tx lookup now falls back to the network's public Blockscout transaction API, labelled `source=Blockscout` with the RPC refusal recorded.
- **Avalanche**: one hash from Routescan history was not found on RPC; a second real hash verified.
- **Cardano**: discovery now prefers `addr1` payment addresses.
- **TON**: discovery now skips masterchain system accounts.
- **Solana**: discovery now uses a signer and signature from a finalized block.
- **EVM**: addresses now enforce EIP-55 when mixed case.

Caveat: on Solana, NEAR and Stellar the sampled history page held 0 value transfers (program or contract calls only), so the normalisation of transfers on those three was verified by unit tests, not by this live run.

## Phase status

| Phase | Status | Notes |
|---|---|---|
| 0 Audit | DONE (this file) | |
| 1 23-network engine | IN PROGRESS (16 LIVE / 7 PARTIAL, 0 failing) | Adapters exist for all 23. The strict 23-network matrix runs in CI (section above): 0 DEGRADED/OFFLINE. The remaining PARTIALs need free provider keys (6) or are limited by design (Monero). PR #146 (cursor pagination) is READY. |
| 2A Graph / multi-hop (#138) | PARTIAL in `main` | trace, fund-flow canvas, path finding, provenance exist; cross-chain needs bridge evidence |
| 2B Execution forensics (#137) | PARTIAL in `main` | bounded EVM callTracer (`app/intel/evm_execution.py`); simulation in draft PR #131 |
| 2C Inflow monitoring (#139) | READY (PR #151, stacked on #133) | polling monitor and alert workflow; freshness and concurrent idempotency (#133); bounded missed-page recovery and explicit `coverage_gap` alerts; tests for outages, replay, reorg and idempotency |
| 2D Evidence-first assistant (#140) | READY (PR #152) | rules engine labelled as not generative AI; an evidence register maps every finding to chain, tx, source, retrieval time and coverage; unsupported findings withheld; provider failure is explicit |
| 2E Explorer utilities (#141) | READY (PR #150) | offline call-data decoder (standard interfaces / pasted ABI, unknown selectors never guessed), validated explorer links, page; Chromium 1366/390 px fit |
| 2F Safe multisig monitoring (#142) | READY (PR #148) | read-only module, page, alerts; live: Safe Transaction Service reachable on 6/7 networks, Ethereum HTTP 429 without key |
| 3 Enterprise security | READY (PR #149; browser stored-XSS check added, one finding fixed) | `docs/SECURITY_TEST_MATRIX.md`; exhaustive 165-operation auth perimeter test; CORS test; secret scan in CI. Remaining: browser XSS test, exhaustive admin-RBAC test, external review |
| 4 Super Admin + free tier | READY (PR #133) | entitlements/metering + Super Admin quota UI on PR #133; `Commercial Entitlements Tests` green. Payment collection: none exists (disabled by absence) |
| 5 Workspace / website (#132) | READY (PR #133) | conflicts resolved (`04ebfcb`), 5/5 CI green. Mobile: every page of `main` overflows at 390px (1302px layout) — re-check after #133 merges |
| 6 CI/CD (#117, #143) | PARTIAL | 5 workflows exist; branch protection (#117) needs owner action |
| 7 QA | PENDING | |
| 8 Deployment | BLOCKED | no Railway access from this session; owner must merge + deploy, or grant access |
| 9 Public URL verification | BLOCKED | public URL unknown to the repo; sandbox cannot reach Railway hosts |

## Blockers (owner action required)

1. **Public URL**. Record the Railway public domain for `amlpro-trace-api` in this file (it is not secret). Without it the deployed site cannot be verified.
2. **Merges to `main` and the production deploy** are the owner's decision. The repository rule forbids the autonomous workflow from merging or deploying.
3. **Super Admin bootstrap**: the owner sets `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD` in the Railway variables.
4. **Branch protection (#117)** is a repository admin setting.
5. **Free provider keys** turn the last 6 key-dependent PARTIAL networks LIVE (see the matrix): `AMLPRO_BLOCKSCOUT_API_KEY` or `AMLPRO_ETHERSCAN_API_KEY` for BSC, Polygon, Arbitrum, Base and Sonic, and `AMLPRO_SUBSCAN_API_KEY` for Polkadot. Optional: `AMLPRO_SAFE_API_KEY`, because the Safe service rate-limited Ethereum. Set them as Railway variables and GitHub Actions secrets; never commit them.

## Recommended merge order (owner action — repository rule forbids autonomous merges)

Combined trial merge of all eight branches on `main` `4a68912`, in this order:
- no conflicts, and **502 backend tests pass**;
- the browser stored-XSS check is clean;
- in Chromium at 390px, the overview, wallet, transaction, utilities, Safe, watchlist, cases and labels pages have no page-level overflow.

1. **#147**: 23-network matrix, status file, Cosmos/NEAR pagination, EVM tx Blockscout fallback, EIP-55 and Monero checksums.
2. **#146**: wallet-history pagination (#136).
3. **#133**: investigator workspace, entitlements and mobile layout (#132).
4. **#151**: monitoring missed-page recovery (#139). It is stacked on #133: retarget it to `main` after #133 merges, then its CI runs.
5. **#149**: security test matrix, perimeter test, RBAC matrix and secret scan.
6. **#148**: Safe monitoring (#142).
7. **#150**: explorer utilities (#141).
8. **#152**: evidence-first assistant register (#140).
9. Then re-run the full suite on `main` and the live smoke workflow. Railway deploys from `main`.

## Next exact execution step

1. Owner: merge in the order above, or say which PRs to merge, and record the Railway public URL here.
2. Agent, after the merges:
   - rebase any remaining branch on `main`;
   - re-run the suite and the live 23-network matrix on `main`;
   - verify the public URL (`/ready`, `/dashboard/`, login, one live lookup per network family) from a GitHub-hosted runner, because the sandbox cannot reach Railway.
3. Open engineering items that need no owner input: the #137 and #138 gaps (execution-forensics capability matrix; cross-chain bridge evidence and counter-evidence) recorded in the phase table.

## Cycle log

| # | Cycle | Branch / PR | Commit | Result |
|---|---|---|---|---|
| 1 | Status file + per-network smoke evidence in CI log | `amlpro/master-execution-status` | `4fa60c4` | PR #147; CI all green; live smoke 8/12 core LIVE (table above) |
| 2 | PR #133: merge `main`, resolve conflict | `amlpro/modern-investigation-workspace` | `04ebfcb` | one doc conflict (backlog); 432 backend tests pass; `node --check` all frontend files pass. PR #133 + PR #146 trial merge: no conflicts, 443 pass |
| 3 | PR #146 review vs #136 acceptance | `amlpro/issue-136-wallet-history-pagination` | `ac6853a` | added truncation reason on provider failure (`provider_rate_limited`/`provider_error`), rate-limit test, first-page-failure test, API-level continuation / `invalid_cursor` 400 / bounds 422 / 429 test; 411 pass. Open #136 item: "no quota consumed on failure" lives in PR #133 entitlements (`test_entitlements.py`) — verify after both merge |
| 4 | Safe multisig monitoring (#142) | `amlpro/issue-142-safe-monitor`, PR #148 | `891187c` | 418 pass (21 new); CI 4/4 green; Chromium desktop+mobile run of the page; live Safe service 6/7 reachable (Ethereum 429) |
| 5 | Security test matrix + perimeter/CORS tests + secret scan | `amlpro/security-test-matrix`, PR #149 | `e501778` | 399 pass; found + fixed a leaking test route (FastAPI 0.165 wrapper); secret scan 0 findings |
| 6 | Mobile overflow on every page (#132) | PR #133 | `31c41f2` | `minmax(0,1fr)` shell/grid; Chromium 21/21 pages fit at 390 and 768px |
| 7 | 23-network matrix: Cosmos per-query cursor, NEAR NearBlocks cursor, discovery, multi-hash tx check | PR #147 | `aa4080c`, `1cb26d4` | 404 pass; live run 47587196823: 11 LIVE / 10 PARTIAL / 2 DEGRADED |
| 8 | Integration conflicts: Safe workflow step moved (#148), RBAC pins entitlement admin ops and tolerates branch order (#149) | PRs #148, #149 | `07bfc77`, `455af74` | five-branch trial merge clean, 477 pass |
| 9 | EVM tx Blockscout fallback, NEAR opaque cursor, Cosmos/Solana/NEAR/Stellar discovery | PR #147 | `c4e471a`, `d48a04e` | 407 pass; live run 47588010543: **16 LIVE / 7 PARTIAL / 0 DEGRADED** |
| 10 | Explorer utilities (#141) | `amlpro/issue-141-explorer-utilities`, PR #150 | `b2a4101`, `d2c43f0` | 404 pass (7 new); six-branch trial merge clean, 487 pass; Chromium 1366/390 px fit |
| 11 | Browser stored-XSS check plus a fix | PR #149 | `0d57385`, `94580ec` | **Finding:** label `source_url` accepted `javascript:` and was rendered as a link. CSP blocked execution. Now rejected on write and neutralised on read. New workflow `AMLPro Browser Security Check`; negative control reproduces the finding. 402 pass on the branch; six-branch trial merge 489 pass and XSS check clean |
| 12 | Monitoring missed-page recovery and coverage-gap alerts (#139) | `amlpro/issue-139-missed-page-recovery`, PR #151 (base #133) | `7256ac6` | 440 pass on #133 + change (8 new); seven-branch trial merge 497 pass |
| 13 | Evidence register for the assistant (#140) | `amlpro/issue-140-evidence-register`, PR #152 | `b3a318c` | 402 pass (5 new); eight-branch trial merge 502 pass; XSS check clean; 8 pages fit at 390px |
| 14 | Persistent resume checkpoint (this section at top) | PR #147 | this commit | all 8 PR heads CI-green; no uncommitted work |
| 15 | Execution forensics (#137): 23-network capability matrix, revert-aware trace, per-call logs, ERC-20 events, state diff, simulate 501 | `amlpro/issue-137-execution-forensics`, PR #153 | `d0b45f4` | 406 pass (9 new); CI 5/5; Playwright 1366/390 px fit, no console errors |
| 16 | Evidence-based completion audit | `docs/AMLPRO_COMPLETION_SCORECARD.md` (PR #147) | `937000a` | Development 82.0/100 (main only 67.3), production readiness 6.2/100; latest matrix 15 LIVE / 8 PARTIAL (Cardano harness IndexError) |
| 17 | Cardano matrix harness: empty tip block no longer crashes discovery | PR #147 | `1397a28` | run 47616613699: Cardano LIVE (pagination + real tx ok); matrix **16 LIVE / 7 PARTIAL / 0 failing** |
| 18 | #138 bridge evidence, counter-evidence, same-bridge rule | `amlpro/issue-138-bridge-evidence`, PR #154 | `0c0de30`, `0a07722`, `749baf6` | 426 pass (29 new); negative control fails 4; trial merge with #133 461 pass; Playwright 1366/390 fit, XSS inert; CI 5/5. Scorecard → dev 82.7, prod 6.2 |
