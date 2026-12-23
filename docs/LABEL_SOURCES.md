# Label source registry

## Bitcoin mining pool payout addresses

- **Dataset:** `bitcoin-data/mining-pools`, generated `pools.json`, pinned at commit `c4fb3c1b7f04640fc26b0096cb4b6e983500877e` (2026-12-22).
- **License:** MIT; the upstream copyright and license notice is included in `backend/app/intel/label_packs/LICENSE_bitcoin_mining_pools.txt`.
- **Scope:** 221 listed Bitcoin coinbase payout addresses associated with 106 pool names in the pinned snapshot.
- **Evidence handling:** imported as `COMMUNITY LABEL`, medium confidence, and indirect relationship. The label describes a payout association; it does not assert address ownership or exclusive control.
- **Freshness:** static snapshot. Updating it requires reviewing the upstream change and pinning a new commit. The upstream project warns that the generated format may change.

The upstream repository: https://github.com/bitcoin-data/mining-pools  
Pinned dataset: https://github.com/bitcoin-data/mining-pools/blob/c4fb3c1b7f04640fc26b0096cb4b6e983500877e/pools.json  
License: https://github.com/bitcoin-data/mining-pools/blob/c4fb3c1b7f04640fc26b0096cb4b6e983500877e/LICENSE

## Community-reported Ethereum scam addresses

- **Dataset:** `MyEtherWallet/ethereum-lists`, `src/addresses/addresses-darklist.json`, pinned at commit `8f86cba9b58db79608ece8fa784775b3c41e2e26` (2026-07-15).
- **License:** MIT; notice in `backend/app/intel/label_packs/LICENSE_ethereum_lists.txt`.
- **Scope:** 443 addresses. 229 entries without a stated reason were left out, as were addresses on the project's own safe list.
- **Evidence handling:** `COMMUNITY LABEL`, low confidence, category `scam`. The list's own comment is kept as the evidence reference. Most reports date from 2017 and 2018.
- **Rebuild:** `python3 scripts/build_open_scam_lists.py <polkadot-js/phishing clone> <ethereum-lists clone>`.

## US forfeiture complaints and FBI 2023 list

- **`official_us_forfeiture.json`:** 46 addresses from seven civil forfeiture complaints filed by the US government between June 2025 and September 2026. US government works are in the public domain. Each entry links to its complaint.
- **Evidence handling:** `PUBLICLY REPORTED`, worded as an allegation. Seized wallets are high confidence and direct; other addresses in the money path are medium and indirect.
- **Left out:** a wallet controlled by the US Marshals Service, and addresses whose role the complaint does not describe.
- **Checks:** every address passes AMLPro's validator. Addresses printed in lower case have no checksum, so they were read twice and compared.
- **`official_fbi_dprk_2023.json`:** six Bitcoin addresses from the FBI press release of 22 August 2023, `OFFICIALLY CONFIRMED`.

## Ransomwhere

- **Dataset:** v1.1.0, Jack Cable, [doi:10.5281/zenodo.13999026](https://zenodo.org/records/13999026), CC BY 4.0. Credit is stored with every label.
- **Import:** Super Admin `POST /api/v1/admin/datasets/ransomwhere/import`. The file must match the publisher's MD5. Only address and family are kept; a re-import replaces earlier rows.
- **Evidence handling:** crowdsourced, so `COMMUNITY LABEL` with medium confidence.

OFAC SDN address ingestion remains separate and continues to use the current official OFAC export. Other labels are not inferred from names or address behavior.
