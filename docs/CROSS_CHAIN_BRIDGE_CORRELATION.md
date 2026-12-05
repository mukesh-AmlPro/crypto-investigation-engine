# Cross-Chain Bridge Correlation Evidence

## Scope

The cross-chain correlation workflow now builds bridge-label lookup parties from the full transaction evidence set:

- Transaction sender and recipient.
- Native and fungible transfer counterparties.
- ERC-721/ERC-1155 transfer counterparties and collection contracts.
- DEX swap sender, recipient and pool.
- Token approval owner, operator and contract.
- Lending event actors, pool contracts and emitted asset addresses.

This prevents bridge evidence from being missed when a bridge contract appears in NFT or protocol-event data rather than the ordinary transfer list.

## NFT movement candidates

When both transactions contain an NFT movement with the same token standard, token ID and raw quantity, AMLPro emits an **NFT movement similarity candidate** with the source and destination collection contracts.

This candidate does not raise correlation confidence. Token IDs are not globally unique across collections, and a wrapped collection may use a different contract address. Without a verified collection/bridge mapping or a bridge message identifier, matching IDs and quantities are not proof that the same NFT moved across chains.

## Confidence rules

- A documented, independently verified source bridge label remains mandatory.
- Amount and timestamp consistency can raise confidence only after source bridge evidence exists.
- Destination bridge evidence can raise confidence further.
- NFT token-ID similarity is informational only and never substitutes for bridge contract evidence.

## Limitations

- No cross-chain message ID decoding is claimed by this feature.
- No automatic token/collection mapping is inferred.
- The result is an analytical correlation, not proof of common beneficial ownership or the same underlying asset.
