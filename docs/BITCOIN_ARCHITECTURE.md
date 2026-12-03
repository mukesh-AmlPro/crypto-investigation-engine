# AMLPro Trace — Bitcoin Investigation Architecture

## Request flow

```text
Analyst request
    |
    v
FastAPI Bitcoin route
    |
    +--> input validation and safe HTTP error mapping
    |
    v
BitcoinAdapter
    |
    +--> read-only RPC method allowlist
    +--> endpoint and timeout validation
    +--> Bitcoin Core JSON-RPC
    |
    +--> transaction normalizer
    |       +--> input references and available prevout values
    |       +--> output addresses and BTC values
    |       +--> fee only when inputs are fully known
    |       +--> block metadata and confirmations
    |
    +--> current UTXO balance scan
            +--> validateaddress
            +--> getdescriptorinfo
            +--> scantxoutset
```

## Normalization rules

- Bitcoin Core values are converted through `Decimal`, never binary floating-point arithmetic.
- Input and output values remain denominated in BTC.
- Coinbase inputs and inputs without previous-output metadata are retained with unknown address/value fields.
- Fee is calculated only when every input value is available; otherwise it is null.
- Block height and timestamp are populated from the block header when the transaction has a block hash.
- Unconfirmed transactions are represented explicitly.
- Missing data is not inferred.

## Security controls

- Only explicitly listed read-only RPC methods are callable.
- HTTP is restricted to loopback; remote RPC endpoints require HTTPS.
- RPC URL credentials, query strings, and fragments are rejected.
- Redirects are disabled.
- Normal RPC and UTXO scan timeouts are independently configurable.
- Credentials must be supplied through environment variables or a secret manager.

## Operational prerequisites

A live Bitcoin Core node and RPC credentials are required. Historical transaction lookup may require transaction indexing. Current UTXO scans can be resource-intensive. Automated tests use mocked RPC responses and do not prove live node connectivity.
