# AI Handover

**Repository:** mukesh-AmlPro/crypto-investigation-engine (private). GitHub `main` is the source of truth. Read ROADMAP.md (status and %), docs/roadmap/ANALYSIS.md (plan and open decisions) and NEXT_ACTION.md first. Update `docs/roadmap/roadmap.json` and run `python scripts/roadmap.py` whenever an item changes status.

**Verified checkpoint sync:** after recording task-specific implementation evidence, create a checkpoint JSON and run `python scripts/record_roadmap_checkpoint.py <checkpoint.json>`. The command validates the full local commit SHA, successful local test exit codes and exact-head CI run URLs/SHAs, records the checkpoint under the existing task ID, then regenerates `docs/roadmap/roadmap.json` progress summary, `ROADMAP.md`, and `docs/AMLPRO_MASTER_PROGRESS.md` together. Use the same checkpoint ID to refresh queued/running CI results as they finish; terminal workflow results cannot be downgraded or replaced. It never changes task status or acceptance. Use CI `not_run` with a reason when hosted checks are unavailable; never label an unobserved result successful. Run `python scripts/roadmap.py --check` and the roadmap tests before publishing.

## Architecture in one minute
- `backend/app/chains/` — one normalised adapter per network (`utxo.py`, `evm.py`, `account.py`), validators (`validation.py`), registry, health checks, `/api/v1/chains` routes. Adapters never fabricate data; they raise typed errors (`base.py`).
- `backend/app/intel/` — labels, OFAC sanctions ingestion, wallet profile, behaviour rules, risk engine, tracing, cross-chain, workspace (watchlists/investigations), reports, `/api/v1/intel|labels|workspace` routes.
- `backend/app/` — auth/MFA/RBAC (exactly two roles: `super_admin` ×1, `investigator`; see docs/AUTHENTICATION_RBAC.md), audit hash chain, evidence vault, case management, hardening, backup.
- `backend/app/blockchain/` — earlier per-chain APIs (kept for compatibility; dashboard uses `chains` + `intel`).
- `frontend/` — `index.html` (pages), `app.js` (auth, cases, admin), `intel.js` (investigation pages). Strict CSP: no inline scripts or handlers.
- `start_amlpro.py` — owner-facing launcher (Docker + Cloudflare Tunnel).

## Rules that matter
- Never mark a network LIVE without a real check (`app.chains.health`).
- Unknown data is never Low risk; no match never means safe.
- Do not add exchange-style STR/maker-checker workflows (master plan §5).
- Tests: `cd backend && python -m pytest tests -q`. Fixture data must be labelled as test data.
- The build sandbox used so far had no internet to blockchain sources; live verification happens on the owner's machine.

## Session log
- 2026-12-03/04: security S4–S8, free hosting launcher, unified 23-network layer, intelligence modules, new dashboard, docs.
- 2026-12-04 (evening): two-role model (`app/roles.py`; `app/auth.py` `migrate_legacy_roles`, `USERS_TABLE_SQL`, unique index `uq_single_super_admin`); `app/recover_super_admin.py` + launcher `recover-admin`; permissions updated in cases, labels, evidence vault, sanctions, chains, audit; dashboard API docs link removed. Tests 289 passing. Next: owner pulls and restarts, confirms their account shows "Super Admin" and sets up MFA if asked.
- 2026-12-04 (evening): wallet history download (`app/intel/history_export.py`, `app/platform_settings.py`, `frontend/history.js`, docs/WALLET_HISTORY_DOWNLOAD.md). Tests 305.
- 2026-12-04 (evening): investigation assistant `app/intel/assistant.py` (in wallet profile as `assistant`), docs/INVESTIGATION_ASSISTANT.md. Tests 315.
- 2026-12-04 (evening): `app/intel/completeness.py` (trace['completeness']), `app/intel/playbooks.py` + `frontend/playbooks.js`, docs/COMPLETENESS_AND_PLAYBOOKS.md. Tests 324.
- 2026-12-04 (evening): monitoring `app/intel/monitoring.py` (background task in main.lifespan), `frontend/monitoring.js`, docs/MONITORING_ALERTS.md. Tests 331.
- 2026-12-04 (evening): sharing `app/sharing.py` (public viewer `frontend/share.html` + `share-view.js`, owner UI `sharing.js`), docs/SHARED_INVESTIGATIONS.md. Tests 338.
- 2026-12-04 (evening): control centre `app/control_centre.py` + `frontend/controlcentre.js`, error_events table (hardening middleware), backup audit event. Tests 343. Remaining from master prompt: §19 approval analysis (needs live explorer API keys to verify), §23 multi-victim scam-network comparison, live verification of everything on the owner's machine.
- 2026-12-04 (evening): PRs #38–#44 merged by Claude at owner's request. Scam network `app/intel/scam_network.py` + `frontend/scamnetwork.js`. Tests 346.
- 2026-12-04 (evening): PR #45 merged. Approvals `app/intel/approvals.py` + `frontend/approvals.js`, docs/APPROVALS.md. Tests 350. All master-prompt feature sections now have code; next = live verification on the owner's machine.
- 2026-12-04 (night): PRs #49–#52: screening, intelligence review workflow, case links/findings/decision/report, public website + scam reports. Tests 362. All master-prompt sections now have code; remaining work is live verification and provider keys (Polygon/Base history, Polkadot Subscan, Bitcoin Cash).


## 2026-12-11 — S4.5 current checkpoint

- Base `main`: `721e7ef15e8313e76a4d413ec23043a0357e2d76`.
- Focused branch: `feat/s4-5-incident-examples`; no owner-modified local working files were changed.
- Existing overlap audited: main's incident intelligence API and open PR #103 cover accepted community reports and matching against wallet/transaction evidence. They are distinct from the new static famous-incident examples; existing transaction analysis is reused.
- Added `frontend/incident-examples.js`, its UI regression test, workflow step, provenance documentation and S4.5 roadmap/docs updates. The examples are one Euler transaction and two Ronin Ethereum withdrawals. Each has first-party incident documentation and exact-hash provenance; the Ronin date caveat is displayed.
- Focused verification: Node 22 test — 9 passed; `node --check` — passed. Local Python unavailable, so full backend tests and roadmap generator could not be run locally. PR CI is required for exact-head checks.
- S4.5 remains IN PROGRESS pending PR CI, owner review/merge and authorized production real-data verification. Project 4 could not be inspected/edited through the available GitHub connector. `FEATURE_REGISTER.md` and `NETWORK_STATUS.md` are not present at this `main` snapshot.
- Next eligible roadmap task after S4.5 PR verification: S2.5 network capability register. Recheck latest `main` and existing docs first.


## 2026-12-11 S7.4 checkpoint
- Branch `test/s7-4-risk-score-contract-cases` adds seven synthetic risk scoring contract tests and `docs/RISK_CALIBRATION_CASES.md`; no risk weights or production risk code changed. Local Python unavailable; exact-head CI pending. The tests are not empirical golden-case evidence. S7.4 remains IN PROGRESS until the 30–50 source-backed, analyst-reviewed outcome set is assembled and reviewed. Do not claim calibrated risk or tune weights from these fixtures.


## Current S2.5 checkpoint — 2026-12-11

- Current verified base: main `d27f119b775c91fcb3b9fa1eb323b148b11af347` (S6.5 event-assisted monitoring merged by owner as #332). Recheck main before next change.
- Branch `feat/s2-5-public-coverage-link`: adds public landing-page link to `docs/NETWORK_STATUS.md`, Node UI regression, frontend workflow step, and docs/status note. PR creation and exact-head CI pending.
- S2.5 status remains TESTING. The live all-registered matrix `48810871409` at `1876cfdec9641427dbd02ff286d0f84a773615e7` succeeded, but it predates this UI change and does not establish production website behavior.
- Superseded PRs #320 (manual root-level register) and #324 (Ethereum-only subscription) were closed with their branches retained after current-main reconciliation. No branch was deleted, and no merge or deployment was performed.
- 2026-12-17 (Claude, owner-authorised full access): production smoke fixed (#491; homepage marker). Backlog of 152 open PRs integrated or closed: #492 (51 clean PRs) and #493 (44 conflicting roadmap PRs, conflicts resolved, cross-PR fixes) merged; 54 early-December drafts (#14, #63–#145, #232) closed as superseded with branches kept; #426 closed as a duplicate of main's confirmation evidence. Open: #401 (owner decision on the 2029 V2 expansion) and #486 (Dependabot, rebase requested). Roadmap statuses reconciled to CODE COMPLETE where merged slices cover the item (67% overall). Checkpoint: main 7ebea22; backend 1476 passed, node UI 354 passed; production smoke green after the 7ebea22 deploy.
