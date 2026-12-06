# AMLPro — deployment status

| Environment | What is deployed | Verified how | Status |
|---|---|---|---|
| Production (Railway) | PR #147 merged into `main` by the owner on 2026-12-06 09:43 UTC (merge commit `049453d`). Railway service `amlpro-trace-api` (project "AMLPro Trace", environment production) deploys from `main`. Public URL: **https://amlpro-intelligence.up.railway.app** (free Railway subdomain chosen by the owner) | Owner screenshot of Railway (2026-12-06): deployment "Merge pull request #147 …" is ACTIVE with "Deployment successful", replacing `4a68912` (REMOVED). The deploy was triggered manually with "Deploy Latest Commit"; auto-deploy did not start on merge. Pending: an owner check of `/api/v1/public/networks` (the agent's environment cannot reach Railway hosts) | **Deployed, ACTIVE and serving (`049453d`)**. Owner browser screenshot of `GET /api/v1/public/networks` on https://amlpro-intelligence.up.railway.app shows the new network list (bitcoin … scroll, celo, mantle, zksync-era, unichain, ink, soneium, worldchain, rootstock, fuse, metis, flare, manta-pacific, boba, shape, solana … cardano). BSC and Sonic say "Needs an API key for history", and every `live_status` is "NOT CHECKED" until a Super Admin runs the health check |
| Staging | none | — | Does not exist |
| CI (GitHub Actions) | Every push to this branch | Backend tests, security checks, frontend syntax, live network matrix | Green on `2746714` (runs 47631467540–47631467552) |

Previous production record: `2a29c3e` (Railway deployment `d6ee4b58`), owner spot-check 200 / 401.

Update 2026-12-06: PR #156 (website network count and docs) was merged as `29063a2`. CI on `main` passed (backend tests, security, frontend syntax). The owner deployed it manually with "Deploy Latest Commit", and the owner's Railway screenshot shows it ACTIVE with "Deployment successful". **Production now runs `29063a2`.** Railway auto-deploy did not start for #147 or #156 (the service was not connected to the repository); fixed on 2026-12-06, see below.

Production incident and fix (2026-12-06): after the subdomain was renamed, the app returned "Invalid host header". The cause was `AMLPRO_ALLOWED_HOSTS` still listing the old hostname. The owner set it to `amlpro-intelligence.up.railway.app` and redeployed, and the API then responded.

Update 2026-12-06 (later): `main` advanced to `6a940f3` (PRs #151, #133, #148, #152, #153, #154, #150, #146, #155 merged by the agent on the owner's instruction). CI green. **Not yet deployed**: production still runs `29063a2` until the owner runs "Deploy Latest Commit".

Update 2026-12-06 11:09 UTC: the owner connected the Railway service to GitHub (Railway App installed on `mukesh-AmlPro/crypto-investigation-engine` only; branch `main`). **Auto deploy is ON** and **Wait for CI is ON** (owner screenshots), so every merge to `main` deploys only after its GitHub Actions pass. Railway's GitHub deployment record 8324957875 shows `35e7ef2` (PR #160: DeFi + mixer intelligence) as **success**, and `29063a2` is now inactive. Owner check of the live site (the "DeFi & mixer activity" card) is pending.

Cost note: the Railway workspace shows a trial credit ("29 days or $4.98 left"). The service stops when the credit ends unless the owner chooses a plan. The agent does not change billing.

## Rules

- Production deploys are done by the owner. The agent merges CI-green PRs under the owner's instruction of 2026-12-06.
- Production Railway variables and secrets are not changed by the agent.
- A deployment is recorded here only with the deployed SHA and a check that was actually run.

## Railway configuration notes

These variables are new on this branch, and all are optional:

| Variable | Default | Purpose |
|---|---|---|
| `AMLPRO_DISABLED_NETWORKS` | `base,polkadot,monero,sui` | Networks hidden in this deployment (adapter code is kept) |
| `AMLPRO_BREAKER_THRESHOLD` | `5` | Consecutive failures before a provider host is skipped |
| `AMLPRO_BREAKER_COOLDOWN_SECONDS` | `60` | How long a failing host is skipped |
| `AMLPRO_SOURCE_SUI_GRAPHQL_URL` | public GraphQL endpoint | Override for the Sui source (GraphQL; the old JSON-RPC variable is no longer used) |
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
