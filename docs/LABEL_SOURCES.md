# Label source registry

## Bitcoin mining pool payout addresses

- **Dataset:** `bitcoin-data/mining-pools`, generated `pools.json`, pinned at commit `0158b59ac47ac1b6f1df2704c98f2576f6d5391d` (2026-06-30).
- **License:** MIT; the upstream copyright and license notice is included in `backend/app/intel/label_packs/LICENSE_bitcoin_mining_pools.txt`.
- **Scope:** 201 listed Bitcoin coinbase payout addresses associated with 98 pool names in the pinned snapshot.
- **Evidence handling:** imported as `COMMUNITY LABEL`, medium confidence, and indirect relationship. The label describes a payout association; it does not assert address ownership or exclusive control.
- **Freshness:** static snapshot. Updating it requires reviewing the upstream change and pinning a new commit. The upstream project warns that the generated format may change.

The upstream repository: https://github.com/bitcoin-data/mining-pools  
Pinned dataset: https://github.com/bitcoin-data/mining-pools/blob/0158b59ac47ac1b6f1df2704c98f2576f6d5391d/pools.json  
License: https://github.com/bitcoin-data/mining-pools/blob/0158b59ac47ac1b6f1df2704c98f2576f6d5391d/LICENSE

OFAC SDN address ingestion remains separate and continues to use the current official OFAC export. Other labels are not inferred from names or address behavior.
