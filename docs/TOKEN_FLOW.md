# AMLPro Trace — Account-Based Token Flow API

## Endpoint

`POST /api/v1/investigations/token/fund-flow`

This endpoint traces supplied ERC-20 or TRC-20 token transfer records through an address graph.

Required request fields:
- `network`: `ethereum` or `tron`
- `seed_address`
- `contract_address`: one token contract, required to prevent accidental mixing of different assets
- `transactions`: normalized transaction records containing `token_transfers`

Optional controls:
- `direction`: `forward` (default) or `backward`
- `max_hops`: 1–10 (default 3)
- `max_nodes`: 2–500 (default 100)

The response contains address nodes with hop distances and transfer edges with transaction hash, token contract, raw amount, optional decimals, optional display amount, optional symbol, and event index.

## Data and interpretation limits

- Only token transfers already present in the supplied transaction dataset are traced.
- Ethereum standard Transfer receipt logs are decoded by the Ethereum adapter.
- TRON standard `transfer` and `transferFrom` calldata calls are decoded by the TRON adapter. Internal TRC-20 transfers emitted by other contract calls are not yet indexed.
- TRON token values are raw integer units until token decimals metadata is implemented. Do not interpret them as TRX or human-readable token amounts.
- The caller must filter by one contract address; different token contracts are never combined in one trace.
- The graph follows explicit token transfer endpoints only. It does not infer common ownership, beneficial ownership, or real-world identity.
- It does not fetch wallet history or provide a complete chain index. Trace completeness depends on the supplied dataset.
- Results are investigative leads, not proof of wrongdoing.


## Trace directly from the persistent TRON index

`POST /api/v1/investigations/tron/indexed-fund-flow` runs the same address-graph tracing logic against locally indexed TRC-20 transfer events. Unlike the supplied-dataset endpoint above, the caller does not need to upload transaction records.

Example request:

```json
{
  "seed_address": "T...",
  "contract_address": "T...",
  "direction": "forward",
  "max_hops": 3,
  "max_nodes": 100,
  "max_transactions": 5000
}
```

The endpoint validates both Base58Check addresses, loads only transfer events for the exact requested token contract, groups them by transaction, and runs forward or backward tracing. The response includes a `trace` object and `dataset` metadata identifying the local index source, scanned transaction count and whether the selected dataset was truncated.

The index can contain multiple token contracts; every trace query is constrained to one exact contract address. Raw token integer amounts are preserved. Since the indexer does not yet enrich receipt logs with token decimals or symbols, human-readable `amount` and `symbol` values remain null. Do not infer token quantity from raw units.

The trace covers only indexed standard TRC-20 `Transfer` event logs. Missing blocks, receipt-budget limits, index start height, reorgs, and the 5,000-transaction request cap can limit coverage. Check `GET /api/v1/tron/index/status` and the response's `dataset.truncated` flag before interpreting graph completeness. It does not include native TRX transfers or internal traces in this token-only graph.
