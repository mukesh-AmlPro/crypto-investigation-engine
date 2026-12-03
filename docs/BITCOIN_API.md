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
