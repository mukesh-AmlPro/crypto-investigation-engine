# Explorer incident examples

S4.5 is tracked under [#144](https://github.com/mukesh-AmlPro/crypto-investigation-engine/issues/144). This small static collection gives investigators example transactions to open in AMLPro's existing Ethereum transaction workflow. It does not add a second transaction detail or incident-report system.

## Curated examples

| Incident | Transaction | Why it is included | Incident source | Transaction hash reference |
| --- | --- | --- | --- | --- |
| Euler Finance V1 exploit | [Ethereum transaction](https://etherscan.io/tx/0xc310a0affe2169d1f6feec1c63dbc7f7c62a887fa48795d327d4d2da2d6b111d) | Euler Labs identifies this as the first exploit transaction, which removed about $8.8 million in assets. | [Euler Labs retrospective](https://euler.finance/blog/war-peace-behind-the-scenes-of-eulers-240m-exploit-recovery) | Same primary source; it links the exact transaction. |
| Ronin Bridge security incident | [Ethereum ETH withdrawal](https://etherscan.io/tx/0xc28fad5e8d5e0ce6a2eaf67b6687be5d58113e16be590824d6cfa1a94467d0b7) | Review the first bridge withdrawal alongside the USDC withdrawal below. | [Ronin Bridge recovery update](https://blog.roninchain.com/p/the-ronin-bridge-is-open-) | [SharkTeam incident analysis](https://www.sharkteam.org/report/analysis/20220330001A_en.pdf) |
| Ronin Bridge security incident | [Ethereum USDC withdrawal](https://etherscan.io/tx/0xed2c72ef1a552ddaec6dd1f5cddf0b59a8f37f82bdda5257d9c7c37db7bb9b08) | Compare the token-specific bridge call and transfer evidence with the ETH withdrawal. | [Ronin Bridge recovery update](https://blog.roninchain.com/p/the-ronin-bridge-is-open-) | [SharkTeam incident analysis](https://www.sharkteam.org/report/analysis/20220330001A_en.pdf) |

The Ronin transaction timestamps are March 23, 2022. Ronin's June recovery update describes the funds as drained on March 29, 2022; the UI preserves this distinction and identifies the displayed date as the transaction date. No real-world identity or attribution is asserted for any transaction.

## Evidence and interpretation

The data is a repository-maintained, static educational list. Each item includes an incident source, a distinct hash reference, a public transaction URL, a brief description, investigation relevance and limitations. The frontend validates required metadata and HTTPS link schemes before enabling the existing Explorer action. It does not add sanctions labels, risk scores or identity claims. Transaction risk and other evidence shown after an investigator opens a hash come from the existing live Explorer workflow, not from the curated list.

The current collection supports Ethereum only because these examples are all Ethereum transactions. Unsupported networks and malformed hashes are rejected before navigation. If a cited incident source is unavailable, review the separately linked transaction/hash source and record that limitation; do not silently replace it with an unverified source.

The separate [Analyst Incident Intelligence Library](INCIDENT_INTELLIGENCE_LIBRARY.md) remains a user-submitted, Super Admin-reviewed report search feature. It is not the source of these curated examples.

## Verification

Run:

```sh
node --test scripts/tests/test_incident_examples_ui.cjs
node --check frontend/incident-examples.js
node --check frontend/app.js
```

The test covers hash and metadata validation, HTTPS sources, unsupported networks, absence of fabricated risk/attribution, and dispatch into `investigateTx`. Automated CI and production verification are tracked separately; this work must not be marked accepted until both repository CI and authorized production real-data verification satisfy the roadmap definition.
