# EVM NFT and Multi-Token Transfer Evidence

## Scope

EVM transaction investigations now decode bounded receipt-log evidence for:

- ERC-721 `Transfer(address,address,uint256)` events, distinguished from ERC-20 by the indexed token ID topic and empty data.
- ERC-1155 `TransferSingle(address,address,address,uint256,uint256)` events.
- ERC-1155 `TransferBatch(address,address,address,uint256[],uint256[])` events.

The decoder preserves token IDs and quantities as decimal strings (raw integer units), contract address, from/to parties, operator where applicable, log index, and batch item order. ERC-721 is represented as one NFT unit per transfer event; ERC-1155 is explicitly labelled multi-token because token IDs can represent fungible, semi-fungible, or non-fungible units.

## Safety bounds

- At most 500 receipt logs are inspected.
- At most 100 entries are decoded from one ERC-1155 batch event.
- At most 500 decoded rows are returned.
- Malformed matching events are counted and skipped.
- Any log or decoded-item cap is surfaced in the summary as truncation.

## Interpretation limits

- These are receipt event records emitted by contracts, not a complete ownership or balance ledger.
- ERC-1155 token IDs are not automatically labelled NFTs: the standard permits fungible, semi-fungible, and non-fungible uses.
- Non-standard transfer events, historical logs outside the transaction receipt, missing provider logs, and events beyond configured caps are not covered.
- A transfer event alone does not prove beneficial ownership, authenticity, market value, or wrongdoing.
- Mint and burn are represented by the zero address in the from/to fields; no additional legal or risk inference is made.

## Screening

The transaction investigation party set includes counterparties observed in decoded NFT and multi-token movements so they appear in the transaction's address screening table.

## API

NFT and multi-token movements are included in the existing authenticated transaction response:

`GET /api/v1/intel/tx/{network}/{tx_hash}`

They are returned in `nft_transfers` with coverage metadata in `nft_flow`. No transaction signing or broadcast is performed.


## Wallet history RPC fallback

When an EVM explorer history source is unavailable, the bounded JSON-RPC fallback also queries indexed ERC-721 and ERC-1155 receipt transfer events for the wallet address. It scans the configured recent block windows, caps decoded NFT rows/logs, preserves token IDs (including zero), raw ERC-1155 quantities, transaction hashes, block numbers and log indices, and reports per-page coverage. Wallet profile collection aggregates those counts and truncation flags across fetched pages.

This remains partial history: native coin transfers, non-standard token events, unscanned blocks, provider-omitted logs and activity beyond configured caps are not included. A zero result does not prove that a wallet has no NFT or multi-token activity.
