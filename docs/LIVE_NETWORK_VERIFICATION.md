# Live Network Verification

AMLPro's scheduled/manual GitHub Actions workflow checks the default public data sources for every registered network. For Bitcoin Cash only, it also configures the documented public Blockbook endpoint (`https://blockbook.bch.zelcore.io`) as a fallback when Blockchair rate-limits. It is read-only and uses no owner API keys, private RPC URLs, or production database.

## Run it

1. Open the repository's **Actions** tab.
2. Select **AMLPro Live Network Smoke Checks**.
3. Choose **Run workflow**.

The workflow also runs daily and on pull requests targeting `main`.

## What it verifies

For each network, the existing health checker attempts the configured public status endpoint and, when supported, a small balance and history request. The run summary records the network status, latest block, and balance/history capability results. A JSON artifact named `amlpro-live-network-health` is retained for 14 days.

## Interpretation

- **LIVE** means the checked public source answered the tested capabilities at that time. It does not mean complete history, archive access, full token/NFT coverage, or production capacity.
- **PARTIAL** means a capability is limited, unsupported, or needs a provider key.
- **DEGRADED** means a source/capability failed or was rate-limited.
- **OFFLINE** means the latest status-source check could not establish reachability (when the health-status contract update is integrated).
- Public providers can rate-limit GitHub-hosted runners. A single run is a point-in-time observation, not an SLA.

This workflow intentionally does not fail just because a public provider is PARTIAL, DEGRADED, or OFFLINE. Those outcomes are operational evidence to investigate, not reasons to falsify the result or hide the network. A successful workflow means the bounded verification process completed and published its observations.
