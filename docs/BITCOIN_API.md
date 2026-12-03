
# AMLPro Trace — Bitcoin API Documentation

## 1. Overview

AMLPro Trace is an independent, read-only blockchain investigation platform.

The Bitcoin integration uses Bitcoin Core RPC to retrieve publicly available blockchain information.

The API supports:

- Bitcoin transaction lookup
- Bitcoin address balance lookup
- Bitcoin address validation

Current status: Source code created. Live RPC integration and testing are pending.

## 2. Base API URL

`/api/v1/bitcoin`

## 3. Transaction Lookup

**Endpoint:**

`GET /api/v1/bitcoin/transaction/{tx_hash}`

**Purpose:**

Retrieve Bitcoin transaction details using Bitcoin Core RPC.

**Input:**

- tx_hash: Bitcoin transaction ID.

**Expected information may include:**

- Transaction ID
- Block information
- Confirmations
- Transaction inputs
- Transaction outputs
- Fee information, where available

**Limitation:**

Older transactions may require Bitcoin Core transaction indexing or an appropriate block hash.

## 4. Wallet Balance Lookup

**Endpoint:**

`GET /api/v1/bitcoin/balance/{address}`

**Purpose:**

Retrieve the current unspent transaction output (UTXO) balance associated with a Bitcoin address.

**Response fields:**

- Network
- Address
- Asset
- Balance
- Scan height
- Balance type

**Limitations:**

- Uses Bitcoin Core `scantxoutset` RPC.
- Reports current UTXO balance, not historical wallet balance.
- UTXO scanning may require significant node resources.
- Does not independently establish wallet ownership.

## 5. Address Validation

**Endpoint:**

`GET /api/v1/bitcoin/validate/{address}`

**Purpose:**

Validate a Bitcoin address using Bitcoin Core `validateaddress` RPC.

**Example response:**

```json
{
  "network": "bitcoin",
  "address": "example_address",
  "valid": true
}
```

This is an illustrative example, not a live RPC result.

## 6. Technical Dependencies

- Python
- FastAPI
- HTTPX
- Bitcoin Core RPC
- Pydantic

## 7. Security Principles

AMLPro Trace follows a read-only investigation model.

The Bitcoin integration does not:

- Collect wallet private keys.
- Sign blockchain transactions.
- Transfer cryptocurrency.
- Control user wallets.
- Bypass authentication or access restrictions.

RPC credentials must remain private and must never be committed to the repository.

## 8. Error Handling

| HTTP Status | Meaning |
|---|---|
| 400 | Invalid or missing input |
| 502 | Bitcoin RPC or retrieval error |
| 503 | Bitcoin RPC configuration unavailable |

## 9. Current Development Status

| Component | Status |
|---|---|
| Bitcoin adapter | Source created |
| Adapter registry | Source updated |
| Transaction endpoint | Source created |
| Balance endpoint | Source created |
| Address validation | Source updated |
| Unit tests | Source created |
| Live Bitcoin RPC | Pending |
| Automated test execution | Pending |

## 10. Future Development

Planned improvements:

- Standardized transaction data models
- Transaction input/output normalization
- Historical transaction analysis
- Address activity analysis
- Transaction flow tracing
- Investigation case management
- Evidence and audit reporting

## 11. Legal and Usage Disclaimer

AMLPro Trace is intended for lawful blockchain research, compliance analysis and financial crime investigations.

Blockchain risk indicators and transaction patterns are analytical signals, not proof of criminal activity.

Address attribution must be supported by reliable evidence and independent verification.
