# AMLPro — architecture (current, concise)

This is the maintained summary. Longer background is in `ARCHITECTURE.md`, `TECH_STACK.md` and `DATA_SOURCES.md`.

## Runtime

- **Backend:** FastAPI (Python 3.12), started by `backend/app/main.py`. Storage is SQLite; its path is set by `AMLPRO_CASES_DB_PATH`.
- **Frontend:** vanilla JavaScript served by the backend, under a strict CSP with no inline script. It lives in `frontend/` (`app.js`, `flow.js`, `flowpro.js`, `history.js`, and others).
- **Deployment:** Railway runs a single service. Background monitoring runs in-process (`intel/monitoring.py` `background_loop`).
- **CI:** `.github/workflows/`
  - `backend-tests.yml` (Linux, every pull request and main)
  - `windows-regression.yml` (monthly on main, and on pull requests with Windows-specific changes)
  - `security.yml`
  - `frontend-syntax.yml`
  - `live-network-smoke.yml` (read-only live matrix, keyless and keyed; once a week, and by hand before a release that changes chain code)
  - `amlpro-free-manual-validation.yml`

## Backend modules

| Area | Modules |
|---|---|
| Auth, RBAC, MFA, sessions | `auth.py`, `roles.py`, `mfa.py`, `hardening.py`, `request_context.py` |
| Audit and evidence | `audit.py` (hash-chained, signed checkpoints), `evidence_vault.py`, `backup.py`, `rekey.py` |
| Cases | `case_management.py`, `case_report.py`, `sharing.py` |
| Chain adapters (primary) | `chains/` (see below) |
| Investigation intelligence | `intel/`: `profile`, `trace`, `crosschain`, `labels`, `risk`, `screening`, `sanctions`, `behaviour`, `clustering`, `approvals`, `evm_execution`, `monitoring`, `history_export`, `reports`, `canvas_export`, `scam_network`, `assistant`, `completeness`, `playbooks`, `workspace` |
| Admin | `control_centre.py`, `provider_config.py` (encrypted optional keys), `platform_settings.py` |
| Public site | `public_site.py` (networks with honest status, scam reports that stay unverified until reviewed) |

## Chain layer (`backend/app/chains/`)

- **`base.py`.** Defines `ChainAdapter.request()`, shared by all providers. It provides:
  - a TTL cache;
  - per-host pacing for free tiers;
  - retries with backoff and `Retry-After`;
  - typed errors (`SourceUnavailable`, `RateLimited`, `NotFound`, `NotConfigured`), whose messages name the source but never the URL or key;
  - a per-host circuit breaker (`breaker_state()`).
- **`evm_config.py`.** One table per EVM network: chain id, keyless RPC, history kind and URL. It also holds the `EVM_FALLBACK_RPCS` and `EVM_EXPLORER_TX` lists. Adding an EVM network means adding a row here and its id to `registry.ALL_NETWORKS`. Validation, catalog, detection, sanctions, labels and export derive from this table.
- **`evm.py`.** `EVMChain` provides:
  - JSON-RPC failover across free endpoints;
  - history sources in order: Blockscout PRO (only for Blockscout chains, with a free key), public Blockscout, Etherscan V2 (free key), Routescan (keyless), then an RPC log scan that is always marked partial;
  - a transaction fallback to an explorer or Routescan proxy when a pruned RPC does not index a transaction.
- **Other networks:**
  - `utxo.py`: Bitcoin, Litecoin, Dogecoin, Bitcoin Cash, Cardano;
  - `account.py`: TRON, Solana, XRP, TON, Stellar, Algorand, Cosmos, NEAR, Polkadot, Monero;
  - `move.py`: Sui, Aptos.
- **`registry.py`.** `ALL_NETWORKS` has 40 adapters. `AMLPRO_DISABLED_NETWORKS` removes networks from `ORDER` (the enabled list); the default is `base,polkadot,monero,sui`. `get_adapter()` refuses a disabled network unless `include_disabled=True`.
- **`health.py`.** Runs the stored network health checks, which the Super Admin triggers.

## Data integrity rules (enforced in code and tests)

- A transfer edge always carries a transaction hash. A counterparty is never guessed: on Move chains it is paired only when exactly one opposite change exists.
- An unavailable history source raises a clear error. It never returns an empty "complete" history.
- A network is LIVE only if the live matrix verified status, balance, history, pagination where available, and a real transaction.

## Known duplication / technical debt

- `app/blockchain/*` (the older per-chain routes and `evm_networks.py` with 8 EVM networks) predates `app/chains/*`. Both are mounted. The newer `chains` and `intel` layers are authoritative. The legacy `/evm/{network}/...` routes cover only the original 8 EVM networks.
- Simulation overlap between PR #131 and PR #153 is recorded in the scorecard.
