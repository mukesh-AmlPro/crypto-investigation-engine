# Unified EVM Transaction Evidence Index

## Purpose

The authenticated transaction investigation response includes an `evidence_index` that presents decoded transaction records in one consistent structure while preserving their original evidence classes.

It contains:

- `asset_movements`: transaction native value, ERC-20 transfers, ERC-721 transfers, and ERC-1155 multi-token movements.
- `protocol_events`: approval/approval-for-all events, DEX swap events, and Aave/Compound-compatible lending or liquidation events.
- `coverage`: per-decoder counts, malformed event counts, scanned receipt-log counts, configured limits, truncation flags, and decoder coverage notes.
- `summary`: counts by evidence class.

## Evidence distinctions

- Native value comes from the transaction's `value` field.
- ERC-20, ERC-721, ERC-1155, approval, DEX, and lending rows are decoded from transaction receipt logs.
- DEX swap and lending events remain protocol evidence. They are not duplicated as token movements in the unified index.
- Approval events remain permission evidence, not asset movements.
- Optional execution traces and state-diff endpoints remain separate provider-dependent evidence requests and are not silently folded into receipt evidence.

## Interpretation and limits

- The index does not sum amounts across different tokens, standards, or protocols.
- A decoded event does not prove protocol identity, beneficial ownership, authenticity, current allowance, current debt, collateral balance, or market value.
- Receipt logs are not a complete historical balance or ownership ledger.
- A zero decoded count means no matching event was decoded from the returned receipt data; it does not prove that no related activity occurred.
- Malformed events are skipped and counted by the underlying decoder. Any configured cap is exposed as truncation.
- Raw source-specific records remain available in the transaction response and raw evidence view.

## API

`GET /api/v1/intel/tx/{network}/{tx_hash}`

For EVM networks, the response adds:

- `evidence_index.asset_movements[]`
- `evidence_index.protocol_events[]`
- `evidence_index.coverage[]`
- `evidence_index.summary`

The endpoint remains authenticated and read-only.
