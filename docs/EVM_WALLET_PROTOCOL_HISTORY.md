# EVM Wallet DEX and Lending Protocol History

## Scope

When explorer history is unavailable, the bounded EVM JSON-RPC wallet-history fallback also queries indexed receipt events for:

- Uniswap V2-compatible and V3-compatible `Swap` events.
- Aave V3-compatible `Supply`, `Withdraw`, `Borrow`, `Repay`, and `LiquidationCall` events.
- Compound V3-compatible supply, withdraw, collateral and absorption events supported by the transaction decoder.

Events are matched against the wallet address in indexed topic positions. The wallet profile returns these records separately in `protocol_events`, with transaction hash, block, log index, contract/pool, participants and raw event fields.

## Coverage limits

- The fallback scans the same bounded recent-block range as the wallet's RPC token/NFT history and caps protocol receipt logs at 1,000 per page.
- Only indexed participant fields can be used by `eth_getLogs` address-topic filters. In Aave Supply/Borrow, the `user` field is non-indexed; events where the wallet appears only in that non-indexed field may not be discovered.
- Custom protocol events, non-standard pool ABIs, unscanned blocks, provider-omitted logs and capped records are outside coverage.
- A matching event signature is not protocol authentication. The pool/reserve contract and participants are displayed as observed evidence.
- Raw values are not normalized across assets, added to token-transfer volumes, or converted to prices/USD.
- No current debt, collateral balance, yield, ownership or beneficial-control conclusion is inferred.

## Screening and UI

Decoded protocol event participants and pool/reserve contracts are included in wallet sanctions and label screening. They remain separate from transfer-volume statistics to avoid double-counting.

The wallet profile exposes `protocol_history_coverage` with DEX/lending event counts, malformed logs, scanned log count, block range, provider availability and truncation.

This fallback runs only when explorer history is unavailable. It is not a complete DeFi activity ledger.
