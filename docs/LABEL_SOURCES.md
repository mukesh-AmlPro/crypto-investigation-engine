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

## Community-reported Ethereum scam addresses

- **Dataset:** `MyEtherWallet/ethereum-lists`, `src/addresses/addresses-darklist.json`, pinned at commit `8f86cba9b58db79608ece8fa784775b3c41e2e26` (2026-07-15).
- **License:** MIT; notice in `backend/app/intel/label_packs/LICENSE_ethereum_lists.txt`.
- **Scope:** 443 addresses. 229 entries without a stated reason were left out, as were addresses on the project's own safe list.
- **Evidence handling:** `COMMUNITY LABEL`, low confidence, category `scam`. The list's own comment is kept as the evidence reference. Most reports date from 2017 and 2018.
- **Rebuild:** `python3 scripts/build_open_scam_lists.py <polkadot-js/phishing clone> <ethereum-lists clone>`.

OFAC SDN address ingestion remains separate and continues to use the current official OFAC export. Other labels are not inferred from names or address behavior.
