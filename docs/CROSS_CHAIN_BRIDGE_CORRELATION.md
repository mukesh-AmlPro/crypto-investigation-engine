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

- Only Hyperlane `DispatchId` / `ProcessId` message IDs are decoded. Other bridge protocols and message formats are not covered by this decoder.
- No automatic token/collection mapping is inferred. Hyperlane message IDs do not independently prove the underlying asset movement or beneficial ownership.
- The result is an analytical correlation, not proof of common beneficial ownership or the same underlying asset.


## Hyperlane message-ID evidence

For EVM receipt logs, AMLPro decodes the Hyperlane Mailbox `DispatchId(bytes32)` and `ProcessId(bytes32)` events. An exact source `DispatchId` and destination `ProcessId` message-ID match is included as cross-chain evidence.

The match strengthens confidence only when the source and destination mailbox contracts have approved bridge labels classified OFFICIALLY CONFIRMED or INDEPENDENTLY VERIFIED and carrying a source URL. User notes, unverified labels, and labels without source URLs do not satisfy this gate. Event signatures are public and can be emitted by arbitrary contracts; a matching topic/message ID without verified contract attribution is insufficient. The labels must belong to the exact `mailbox_contract` addresses on the matching source `DispatchId` and destination `ProcessId` events; a different bridge-labelled transaction party does not satisfy mailbox attribution. An exact message-ID match with either mailbox unverified is retained as evidence but cannot produce High confidence.

Official interface reference: https://github.com/hyperlane-xyz/hyperlane-monorepo/blob/main/solidity/contracts/Mailbox.sol

The bundled official bridge label pack now includes the Hyperlane Mailbox deployments for Ethereum, Base, Arbitrum One, OP Mainnet and Polygon PoS, sourced from the corresponding official Hyperlane Registry `addresses.yaml` files. Loading the bundled pack creates OFFICIALLY CONFIRMED, source-linked bridge labels for these mailbox contracts.

The bundled official bridge pack also includes Circle CCTP V2 MessageTransmitter and TokenMessenger contracts on Ethereum, Avalanche C-Chain, OP Mainnet, Arbitrum One, Base and Polygon PoS, sourced from Circle's contract-address registry. These labels support attribution and candidate filtering only: this release does not decode an exact CCTP source/destination message identifier. Amount/time similarity remains Medium at most without an exact message-ID match.
