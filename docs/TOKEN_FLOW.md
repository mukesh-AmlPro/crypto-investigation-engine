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
