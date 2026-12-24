# Crime typology coverage (S7.17)

What AMLPro can indicate today, how, and what it cannot. Every indicator is a lead to check, **not proof** of crime.
Tests: `backend/tests/test_typology_matrix.py` (synthetic fixtures) plus the detector-specific tests named below.

| Typology | How AMLPro indicates it | Tests |
|---|---|---|
| Money mule / pass-through | Rapid movement, splitting, layering-like patterns in wallet behaviour; velocity and possible-structuring monitoring alerts | test_typology_matrix, test_behaviour_findings, test_monitor_behaviour |
| Address poisoning | Look-alike counterparty, zero-value and dust/look-alike token flags | test_typology_matrix, test_poisoning |
| Wallet drainer / malicious approval | New unlimited or high-risk token approval alerts on watched EVM wallets | test_watch_targets |
| Scam, ransomware, darknet, hack | Only from sourced labels (official lists, BitcoinHeist, GraphSense, analyst labels) and ThreatFox exact-address indicators | test_typology_matrix, test_bitcoinheist, test_graphsense, test_wallet_ioc |
| Mixer exposure | Mixer-category labels and exposure analysis | test_typology_matrix |
| Stablecoin freeze | Issuer freeze/unfreeze alerts on watched addresses | test_watch_targets |
| Sanctions | Exact address match on ingested OFAC and UK lists | test_uk_sanctions, test_sanctions_asof and the OFAC sanctions tests |

## Not implemented (not claimed)

- **Wash trading**: needs DEX trade data and counterparty clustering that AMLPro does not collect.
- **Rug pull**: needs liquidity-pool and token-supply history per token.
- **CoinJoin detection**: Bitcoin transaction-shape analysis is not implemented; only labelled CoinJoin services are recognised.

These are not shown to users as indicators until a detector with tests exists.

## Typology library (S7.12)

The dashboard page Investigation playbooks → Typology library has one entry per rule, with an invented example, ordinary
explanations and limits. Its text lives in `frontend/playbooks.js`. `backend/tests/test_typology_library.py` fails when
a rule has no entry or a stated threshold differs from the code.
