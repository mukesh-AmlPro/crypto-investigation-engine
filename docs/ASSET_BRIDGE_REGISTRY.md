# Asset, Stablecoin and Bridge Registry

AMLPro exposes a read-only, authenticated source registry at `GET /api/v1/assets/registry`. It provides chain-specific issuer-listed asset identifiers, source-listed bridge deployments, and Hyperlane message event metadata.

## Data and provenance

The list holds 23 identifiers (USDC, EURC, USDT) published by Circle or Tether on networks AMLPro already registers; the eleven added on 2026-12-25 were read on their own networks (symbol, decimals, supply). Circle also lists USDC on Algorand, Aptos, NEAR, Stellar, Sui and the XRP Ledger; they are not in the list yet because their identifiers have another form. Each record includes the issuer, repository network ID, a chain identifier, the token contract or mint, standard, canonical issuer documentation URL, review date, and an uncertainty statement.

Bridge deployments are projected from the existing `backend/app/intel/label_packs/official_bridges.json` source pack. The registry carries the pack version as its review date and preserves each deployment's source URL and entity label. It does not copy or independently expand that bridge list.

The Hyperlane protocol entry names the `DispatchId` and `ProcessId` event topics already decoded by AMLPro. The source is the [Hyperlane Mailbox interface](https://docs.hyperlane.xyz/docs/protocol/core/mailbox), which documents a bytes32 indexed message identifier.

## Interpretation limits

- Asset IDs include the chain identifier and token identifier. The same symbol on different chains is not treated as the same contract or as a proven bridge relationship.
- The registry lists issuer-published contracts only. It does not claim complete market coverage, current liquidity, reserves, current contract state, holder identity, or transfer attribution.
- Bridged and wrapped variants are not automatically merged with issuer-listed assets.
- A bridge source label documents a deployment, not that an observed transaction used it or which deployment is the counterpart.
- Matching Hyperlane event topics alone is insufficient evidence: arbitrary contracts can emit the same event signature. AMLPro retains the existing requirement for source-listed mailbox deployments and transaction-level message evidence.
- `last_reviewed` records the registry data review version; it is not a live contract health check.

## Primary sources

- [Circle EURC contract addresses](https://developers.circle.com/stablecoins/eurc-contract-addresses)
- [Circle USDC contract addresses](https://developers.circle.com/stablecoins/usdc-contract-addresses)
- [Tether supported protocols and integration guidance](https://tether.to/en/supported-protocols/)
- [Hyperlane Mailbox interface](https://docs.hyperlane.xyz/docs/protocol/core/mailbox)
- Individual bridge source URLs are returned with the records from the official bridge source pack.
