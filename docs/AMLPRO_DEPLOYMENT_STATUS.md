# AMLPro — deployment status

| Environment | What is deployed | Verified how | Status |
|---|---|---|---|
| Production (Railway) | `2a29c3e` (owner-recorded, Railway deployment `d6ee4b58`). It is behind `main` `4a68912` and does not include this branch | Owner spot-check: dashboard and JS returned 200, unauthenticated `/api/v1/auth/me` returned 401 | Running; **no feature from PR #147 deployed** |
| Staging | none | — | Does not exist |
| CI (GitHub Actions) | Every push to this branch | Backend tests, security checks, frontend syntax, live network matrix | Green on `2746714` (runs 47631467540–47631467552) |

## Rules

- Merges to `main` and production deploys need the owner's explicit authorization.
- Production Railway variables and secrets are not changed by the agent.
- A deployment is recorded here only with the deployed SHA and a check that was actually run.

## Railway configuration notes

These variables are new on this branch, and all are optional:

| Variable | Default | Purpose |
|---|---|---|
| `AMLPRO_DISABLED_NETWORKS` | `base,polkadot,monero,sui` | Networks hidden in this deployment (adapter code is kept) |
| `AMLPRO_BREAKER_THRESHOLD` | `5` | Consecutive failures before a provider host is skipped |
| `AMLPRO_BREAKER_COOLDOWN_SECONDS` | `60` | How long a failing host is skipped |
| `AMLPRO_SOURCE_SUI_RPC_URL` | public endpoint | Override for the Sui source |
| `AMLPRO_SOURCE_APTOS_NODE_URL` | public endpoint | Override for the Aptos node API |
| `AMLPRO_SOURCE_APTOS_INDEXER_URL` | public endpoint | Override for the Aptos indexer |
| `<PREFIX>_RPC_URL` | public endpoint | Per-EVM-network RPC override, e.g. `SCROLL_RPC_URL` |

Optional free keys add capability but are never required:

- `AMLPRO_BLOCKSCOUT_API_KEY`
- `AMLPRO_ETHERSCAN_API_KEY`
- `AMLPRO_SUBSCAN_API_KEY`
- `AMLPRO_CHAINGATE_API_KEY` (PR #155)

The paid-plan alternatives were not added.

## Post-merge verification checklist

1. `GET /api/v1/chains` returns 36 networks and a `disabled` list (base, monero, polkadot, sui).
2. A Super Admin runs `POST /api/v1/chains/health/check`. Compare the per-network status with `AMLPRO_TEST_RESULTS.md`.
3. Run a wallet profile and a 2-hop trace on one keyless network (e.g. Scroll) and on Ethereum, and check that every edge has a transaction hash.
4. Record the deployed SHA and the results here.
