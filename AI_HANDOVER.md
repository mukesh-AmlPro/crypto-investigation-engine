# AI Handover

**Repository:** mukesh-AmlPro/crypto-investigation-engine (private). GitHub `main` is the source of truth. Read ROADMAP.md (status and %), docs/roadmap/ANALYSIS.md (plan and open decisions) and NEXT_ACTION.md first. Update `docs/roadmap/roadmap.json` and run `python scripts/roadmap.py` whenever an item changes status.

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


## Active checkpoint — S4.4 storage slot diff

- Verified main base: `721e7ef15e8313e76a4d413ec23043a0357e2d76`. Do not reset the dirty local Windows workspace; it contains pre-existing owner edits and is not the source for this branch.
- Branch: `feat/s4-4-storage-slot-diffs`; currently adds capped raw storage before/after values, the transaction-page view, backend/UI tests, and roadmap/docs updates. PR creation and exact-head CI are pending.
- Main baseline run `48806707900`: backend Linux and Windows jobs both succeeded with 1,042 passed each. This predates the changes and is not evidence for the new code.
- S7.4 latest correction branch commit `72afff64ee17d2a5f7debb4d619888b643feeab9`; backend and live runs pending. J10 PR #322 Windows JARVIS run `48819630547` remains in progress; Linux and other required checks passed. S6.5 PR #324 exact head `88fc92af880c4a337b7d601fc4b26f1cb209b52a` has frontend, security, browser and JARVIS passed; backend and live subscription smoke pending.
- No merge, production deployment, or owner-local install performed.
