# AI Handover

**Repository:** mukesh-AmlPro/crypto-investigation-engine (private). GitHub `main` is the source of truth. Read PROJECT_STATUS.md and NEXT_ACTION.md first.

## Architecture in one minute
- `backend/app/chains/` — one normalised adapter per network (`utxo.py`, `evm.py`, `account.py`), validators (`validation.py`), registry, health checks, `/api/v1/chains` routes. Adapters never fabricate data; they raise typed errors (`base.py`).
- `backend/app/intel/` — labels, OFAC sanctions ingestion, wallet profile, behaviour rules, risk engine, tracing, cross-chain, workspace (watchlists/investigations), reports, `/api/v1/intel|labels|workspace` routes.
- `backend/app/` — auth/MFA/RBAC, audit hash chain, evidence vault, case management, hardening, backup.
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
