# Crime typology coverage (S7.17)

What AMLPro can indicate today, how, and what it cannot. Every indicator is a lead to check, **not proof** of crime.
Tests: `backend/tests/test_typology_matrix.py` (synthetic fixtures) plus the detector-specific tests named below.

| Typology | How AMLPro indicates it | Tests |
|---|---|---|
| Money mule / pass-through | Rapid movement, splitting, layering-like patterns in wallet behaviour; velocity and possible-structuring monitoring alerts | test_typology_matrix, test_behaviour_findings, test_monitor_behaviour |
| Circular flow | Monitoring alert when 90% to 110% of an amount comes back from the same address, or through up to two other addresses, within 24 hours in the same asset. Loops through others are looked for in at most three histories per check | test_monitor_behaviour |
| Copy of a known token | Same or look-alike name or symbol as a recognised asset at another address, hidden characters, contract age and maker; signs only | test_token_identity |
| Person-to-person trading (facts, not named so) | Many counterparties met once or twice, round similar USDT or USDC amounts, both directions, short stay; not calibrated | test_token_identity |
| Address poisoning | Look-alike counterparty, zero-value and dust/look-alike token flags | test_typology_matrix, test_poisoning |
| Wallet drainer / malicious approval | New unlimited or high-risk token approval alerts on watched EVM wallets | test_watch_targets |
| Scam, ransomware, darknet, hack | Only from sourced labels (official lists, BitcoinHeist, GraphSense, analyst labels) and ThreatFox exact-address indicators | test_typology_matrix, test_bitcoinheist, test_graphsense, test_wallet_ioc |
| Mixer exposure | Mixer-category labels and exposure analysis | test_typology_matrix |
| Stablecoin freeze | Issuer freeze/unfreeze alerts on watched addresses | test_watch_targets |
| Sanctions | Exact address match on ingested OFAC and UK lists | test_uk_sanctions, test_sanctions_asof and the OFAC sanctions tests |
| Wash trading (indicator only) | One NFT: returns to earlier owners, repeated pairs, short round trips. A Uniswap V2 or V3 pool: share of the newest trades signed by wallets that buy and sell again and again and keep almost nothing | test_contract_signals_and_nft, test_round_trades |
| Rug pull (fact, not named so) | Liquidity taken out of a Uniswap V2 or V3 pool: share of the reserves, signer, time since the pool was made | test_protocol_checks |
| CoinJoin shape | Bitcoin transactions with equal outputs from several inputs are recognised and never used to join addresses | test_cluster_corrections, test_typology_matrix |

## Limits that remain

- **Wash trading** by one person through many wallets that each trade one way is not found. Prices are not read. Arbitrage programs look the same.
- **Rug pull**: locked or burned pool shares, Uniswap V4, Balancer and Curve are not read, and moving liquidity looks the same as taking it.
- **CoinJoin**: unequal CoinJoins are missed, and ordinary payments with equal amounts can be caught.

- **Circular flow**: loops through more than two addresses, in another asset, or outside the read part of a history are not found.
- **Copied tokens**: copies of projects that are not on AMLPro's short lists, and copies of NFT collections, are not recognised.
- **Person-to-person trading**: exchanges, payment services and shops leave the same picture, and the limits were not tested against known traders.

## Typology library (S7.12)

The dashboard page Investigation playbooks → Typology library has one entry per rule, with an invented example, ordinary
explanations and limits. Its text lives in `frontend/playbooks.js`. `backend/tests/test_typology_library.py` fails when
a rule has no entry or a stated threshold differs from the code.
