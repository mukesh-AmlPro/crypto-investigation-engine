# Network Status and Feature Register

S2.5 is tracked under the AMLPro master tracker [#144](https://github.com/mukesh-AmlPro/crypto-investigation-engine/issues/144). This register distinguishes registered adapter support, deployment defaults, and dated observations against public providers. A provider result is a snapshot, not a permanent service guarantee.

## Scope and result definitions

- Registry count: **40 networks**. Default enabled: **37**. Default disabled: **Base, Polkadot and Monero**; the adapters remain registered and can be enabled through the documented deployment configuration.
- Latest all-registered public-source matrix used for this snapshot: [GitHub Actions run 48810871409](https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/48810871409), head `1876cfdec9641427dbd02ff286d0f84a773615e7`, recorded 2026-12-11 UTC. The job set `AMLPRO_DISABLED_NETWORKS=""` and used public sources without configured provider credentials.
- Result: **32 LIVE, 5 PARTIAL, 3 RATE_LIMITED of 40**.
- In this matrix, LIVE means address validation, network status/latest block, balance, a first history page and a real transaction lookup were verified. It does **not** prove full historical coverage, provider uptime, or all token standards. Pagination is listed separately: a missing second-page sample remains unverified.
- PARTIAL identifies a missing/configuration-dependent capability or a documented protocol limit. RATE_LIMITED records transient HTTP 429 behavior during the run; it is not evidence that the chain is offline.
- Adapter implementation and token-family details are described in [Network Coverage](docs/NETWORK_COVERAGE.md). Public endpoint names, terms and limitations are recorded in [Data Sources](docs/DATA_SOURCES.md).

## Per-network capability register

`Core` refers to validation, status, balance, initial history and real-transaction checks above. Specific check results and pagination caveats are preserved per row.

| Network | Family | Default | Core result | Pagination / material limitation |
|---|---|---:|---|---|
| Bitcoin | UTXO | Yes | LIVE | Second page verified. |
| Ethereum | EVM | Yes | LIVE | Second page verified. |
| TRON | Account | Yes | LIVE | Second page verified. |
| BNB Smart Chain | EVM | Yes | RATE_LIMITED | Public RPC history returned HTTP 429; history should be retried or checked with a configured free explorer key. |
| Polygon | EVM | Yes | PARTIAL | Status and balance passed; history sources required a key or rejected requests (HTTP 401/403); no transaction hash could be verified from the returned sample. |
| Arbitrum One | EVM | Yes | PARTIAL | Public Blockscout rejected history requests (HTTP 403); fallback history was partial and the sample had no transaction hash; pagination unverified. |
| Optimism | EVM | Yes | LIVE | Second page verified. |
| Avalanche C-Chain | EVM | Yes | LIVE | Second page verified. |
| Base | EVM | No | RATE_LIMITED | Default-disabled; public RPC history returned HTTP 429 in this run. |
| Sonic | EVM | Yes | PARTIAL | History used a partial public-RPC token-event fallback; pagination had no transfer sample. |
| Scroll | EVM | Yes | LIVE | Second page verified. |
| Celo | EVM | Yes | LIVE | Pagination had no second-page transfer sample. |
| Mantle | EVM | Yes | LIVE | Pagination had no second-page transfer sample. |
| zkSync Era | EVM | Yes | LIVE | Second page verified. |
| Unichain | EVM | Yes | LIVE | Second page verified. |
| Ink | EVM | Yes | LIVE | Pagination had no second-page transfer sample. |
| Soneium | EVM | Yes | LIVE | Second page verified. |
| World Chain | EVM | Yes | LIVE | Second page verified. |
| Rootstock | EVM | Yes | LIVE | Pagination had no second-page transfer sample. |
| Fuse | EVM | Yes | LIVE | Second page verified. |
| Metis | EVM | Yes | LIVE | Pagination had no second-page transfer sample. |
| Flare | EVM | Yes | LIVE | Pagination had no second-page transfer sample. |
| Manta Pacific | EVM | Yes | LIVE | No history sample was available for pagination; transaction lookup was verified independently from recent chain activity. |
| Boba | EVM | Yes | LIVE | Pagination had no second-page transfer sample. |
| Shape | EVM | Yes | LIVE | Pagination had no second-page transfer sample. |
| Solana | Account | Yes | RATE_LIMITED | Status, balance, first history page and transaction lookup passed; pagination hit HTTP 429. Address format has no checksum. |
| Litecoin | UTXO | Yes | LIVE | Second page verified. |
| Bitcoin Cash | UTXO | Yes | LIVE | Second page verified through available public source/fallback. |
| Dogecoin | UTXO | Yes | LIVE | Pagination had overlapping transfer evidence; page 2 is not considered cleanly verified. |
| XRP Ledger | Ledger | Yes | LIVE | Pagination had no second-page transfer sample. |
| Cardano | UTXO | Yes | LIVE | Second page verified. |
| TON | Account | Yes | LIVE | Pagination had overlapping transfer evidence; page 2 is not considered cleanly verified. |
| Polkadot | Substrate | No | PARTIAL | Status and balance passed; history and transaction lookup require a free Subscan API key. |
| Cosmos Hub | Cosmos | Yes | LIVE | Second page verified. |
| NEAR | Account | Yes | LIVE | Pagination had no second-page transfer sample. |
| Stellar | Ledger | Yes | LIVE | Pagination had no second-page transfer sample. |
| Algorand | Account | Yes | LIVE | Second page verified. |
| Sui | Move | Yes | LIVE | Second page verified. |
| Aptos | Move | Yes | LIVE | Pagination had no second-page transfer sample. |
| Monero | Privacy | No | PARTIAL | By design, address balance and history are not supported; public checks cover validation, status and transaction existence/metadata only. |

## Capability notes

- EVM adapters share a normalized JSON-RPC plus explorer/provider interface. Native balances and transaction receipts use RPC; address history depends on each chain's public indexer, key availability, provider limits and fallback coverage.
- EVM token events include ERC-20, ERC-721 and ERC-1155 receipt/history shapes where the source supports them. Public RPC log history is bounded and can be partial. Internal native transfers are not present in ordinary EVM address history.
- Other network-specific asset support and privacy limits remain as described in [Network Coverage](docs/NETWORK_COVERAGE.md). This live matrix does not certify every token type on every network.
- Validation is tested with known-valid and altered vectors. For formats without checksums, a changed string may still be syntactically valid; those cases are documented by the matrix rather than represented as checksum protection.

## Verification and refresh

Run the all-registered check from `backend`:

```sh
PYTHONPATH=. AMLPRO_DISABLED_NETWORKS= AMLPRO_MATRIX_OUT=all-registered-network-matrix.json python scripts/network_matrix.py
```

```powershell
$env:PYTHONPATH = '.'
$env:AMLPRO_DISABLED_NETWORKS = ''
$env:AMLPRO_MATRIX_OUT = 'all-registered-network-matrix.json'
python scripts/network_matrix.py
```

For each refresh, preserve the timestamp, exact commit, workflow URL, result counts and capability-specific limitations. Never turn a historical LIVE result into a permanent status without another real check. The GitHub Actions artifact for run 48810871409 is retained for 14 days; this document is a human-readable summary, not a substitute for the raw evidence.
