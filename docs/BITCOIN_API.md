# AMLPro Trace — Bitcoin API Documentation

## Overview

The Bitcoin integration is a read-only Bitcoin Core RPC adapter. It returns normalized transaction data for investigation and current UTXO balance information. It does not establish wallet ownership or criminal activity.

## Base path

`/api/v1/bitcoin`

## Transaction lookup

`GET /api/v1/bitcoin/transaction/{tx_hash}`

The transaction hash must contain exactly 64 hexadecimal characters.

The response includes:
- `network`, `tx_hash`, `status`, and `confirmations`
- `block_hash`, `block_height`, and UTC `timestamp` when confirmed block metadata is available
- normalized `inputs` and `outputs`
- `fee` only when Bitcoin Core supplies enough previous-output data to calculate it reliably
- transaction `size`, `virtual_size`, and `weight` when available

Input addresses and values can be unavailable for older transactions or when the node does not return previous-output details. The adapter does not guess missing values.

Bitcoin Core may require transaction indexing or a block hash to retrieve older transactions. A missing previous-output value means the fee is omitted, not estimated.

## Current UTXO balance

`GET /api/v1/bitcoin/balance/{address}`

The adapter first validates the address, obtains a descriptor, and scans the current UTXO set.

Response fields:
- `network`, `address`, `asset`
- `balance` in BTC
- `scan_height`
- `balance_type: current_utxo_balance`

This is a current UTXO balance, not historical balance or total lifetime transaction volume. UTXO scanning can be resource-intensive and uses a separate configurable timeout.

## Address validation

`GET /api/v1/bitcoin/validate/{address}`

Returns the network, submitted address, and Bitcoin Core's `isvalid` result. Validation does not prove control or ownership of the address.

## RPC configuration and security

Configure:
- `BITCOIN_RPC_URL`
- `BITCOIN_RPC_USER`
- `BITCOIN_RPC_PASSWORD`
- `BITCOIN_RPC_TIMEOUT_SECONDS` (default 30; maximum 120)
- `BITCOIN_SCAN_TIMEOUT_SECONDS` (default 300; maximum 600)

Plain HTTP is accepted only for loopback endpoints such as `127.0.0.1` or `localhost`. Remote RPC endpoints must use HTTPS. Do not place credentials in the URL or commit real secrets. The adapter uses an explicit read-only RPC method allowlist and does not follow redirects.

## Error responses

| HTTP status | Meaning |
|---|---|
| 400 | Invalid transaction hash, address, or request |
| 502 | RPC, node, or response failure |
| 503 | Missing or invalid RPC configuration |

## Operational limitations

- Live integration requires a reachable Bitcoin Core node and valid RPC credentials.
- Historical transaction retrieval depends on node indexing and available previous-output data.
- Current UTXO scans may be expensive.
- Address validation does not establish ownership.
- Blockchain indicators are investigative leads, not proof of criminal conduct.

## Offline UTXO fund-flow trace

`POST /api/v1/investigations/bitcoin/fund-flow`

This endpoint traces forward spending relationships or backward funding paths across a supplied set of normalized transactions. Set `direction` to `forward` (default) or `backward`. It follows exact Bitcoin outpoints: an input's `prev_tx_hash` and `output_index` must match an output in another supplied transaction.

Example request:

```json
{
  "seed_tx_hash": "<64-character-transaction-id>",
  "direction": "forward",
  "output_index": 0,
  "max_hops": 3,
  "max_nodes": 100,
  "transactions": [
    {
      "network": "bitcoin",
      "tx_hash": "<64-character-transaction-id>",
      "status": "confirmed",
      "outputs": [
        {"output_index": 0, "amount": "1.0", "asset": "BTC"}
      ]
    }
  ]
}
```

The example is a schema illustration; real tracing requires the seed and relevant spending transactions with their input outpoint references.

The response contains:
- `nodes`: unique transactions and hop distance from the seed
- `edges`: exact outpoint spend links and the known BTC amount
- `truncated`: whether the node cap prevented additional transactions from being included
- `unresolved_spends`: inputs whose referenced previous output is absent from the supplied dataset or whose outpoint reference is incomplete

Backward tracing starts at the seed transaction and follows its input outpoints to earlier transactions. The seed `output_index` filter is only valid for forward tracing. Bounds are enforced: at most 5,000 input transactions, 10 hops, and 500 graph nodes per request. Duplicate transaction IDs and missing seed transactions are rejected.

This is a graph-analysis primitive, not a blockchain history provider. It does not query Bitcoin Core for wallet history, infer common ownership, cluster addresses, or claim that funds are attributable to a person. Results are only as complete as the transaction dataset supplied by the caller.

## Address transaction history

`GET /api/v1/bitcoin/address/{address}/transactions?limit=50`

This endpoint retrieves address transaction history from a separately configured Esplora-compatible provider and normalizes satoshi values to BTC using `Decimal`.

Configuration:
- `BITCOIN_ESPLORA_BASE_URL` (required to enable this endpoint)
- `BITCOIN_ESPLORA_TIMEOUT_SECONDS` (default 30; maximum 120)

The limit must be between 1 and 500. The client follows Esplora's 25-transaction pagination cursor and returns at most the requested number of transactions.

**Privacy:** The queried address is sent to the configured Esplora provider. Use a self-hosted provider for confidential investigations. No public provider is selected automatically.

**Coverage:** The returned history is limited to the provider's indexed address history and the requested result limit. It is not a complete wallet ownership analysis, does not identify the controller of an address, and does not infer address clusters. A provider's confirmation status and block metadata are reported as supplied; confirmation counts are not fabricated.

## Bitcoin address profile

`GET /api/v1/bitcoin/address/{address}/profile?limit=100`

Builds a descriptive profile from the configured Esplora address-history result. The response includes:
- Incoming and outgoing transaction counts
- Gross observed incoming and outgoing BTC amounts
- Net observed flow (incoming minus outgoing)
- Unique counterparties when address data is present
- Count of relevant transactions without counterparty address data
- First and last observed timestamps
- A flag indicating the returned history may have reached the requested limit

The profile does not calculate historical wallet balance, attribute transaction fees to an address, infer common ownership, or identify a real-world controller. Incoming and outgoing totals are gross observed transaction input/output amounts from the provider's returned dataset.
