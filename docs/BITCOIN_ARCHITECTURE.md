
# AMLPro Trace — Bitcoin Investigation Architecture

## 1. Architecture Overview

AMLPro Trace uses a modular, read-only architecture for Bitcoin blockchain investigation.

The application communicates with a Bitcoin Core node through its JSON-RPC interface.

## 2. Architecture Flow

```text
Investigation Dashboard
         |
         v
    FastAPI Backend
         |
         v
    Bitcoin API Routes
         |
         v
    Bitcoin Adapter
         |
         v
    Bitcoin RPC Client
         |
         v
    Bitcoin Core Node
         |
         v
    Public Blockchain Data
```

## 3. Core Components

### API Layer

File:
`backend/app/blockchain/adapters/bitcoin_routes.py`

Responsibilities:
- Accept investigation requests.
- Validate basic request inputs.
- Return API responses.
- Handle service errors.

### Adapter Layer

File:
`backend/app/blockchain/adapters/bitcoin.py`

Responsibilities:
- Communicate with Bitcoin Core RPC.
- Retrieve transaction information.
- Retrieve current address UTXO balance.
- Validate Bitcoin addresses.

### Registry Layer

File:
`backend/app/blockchain/registry.py`

Responsibilities:
- Register blockchain adapters.
- Retrieve adapters by network.
- Manage supported adapter instances.

### Base Interface

File:
`backend/app/blockchain/base.py`

Responsibilities:
- Define common blockchain adapter methods.
- Provide a consistent interface for future networks.

## 4. Bitcoin Core RPC Methods

| RPC Method | Purpose |
|---|---|
| getrawtransaction | Retrieve transaction details |
| getdescriptorinfo | Generate descriptor information |
| scantxoutset | Scan current UTXO set |
| validateaddress | Validate Bitcoin address |

## 5. Security Architecture

The Bitcoin integration follows read-only principles.

- No private key access.
- No transaction signing.
- No fund transfers.
- No wallet control.
- RPC credentials stored outside source code.
- API errors should not expose internal credentials.

## 6. Data Limitations

- Current UTXO balance is not historical balance.
- Transaction retrieval may require transaction indexing.
- Address validation does not prove ownership.
- Blockchain analysis alone cannot establish criminal intent.
- Attribution requires independent evidence.

## 7. Future Architecture Enhancements

- Transaction normalization layer.
- Address activity analysis.
- Multi-hop fund-flow tracing.
- Transaction graph visualization.
- Investigation case management.
- Risk indicator engine.
- Evidence and audit trail.
- Additional blockchain adapters.

## 8. Development Status

Bitcoin adapter and API source code have been created.

Live node integration, runtime verification and automated test execution remain pending.
