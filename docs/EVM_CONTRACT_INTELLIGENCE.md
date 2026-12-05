# EVM Contract Intelligence

## Endpoint

Authenticated, read-only endpoint:

`GET /api/v1/intel/contract/{network}/{address}`

The endpoint is limited to EVM networks. It validates the address and reads the latest-state runtime bytecode and standardized proxy storage slots from the configured network RPC.

## Evidence returned

- Runtime bytecode length and SHA-256 fingerprint
- Whether non-empty runtime bytecode was returned
- EIP-1967 implementation, admin, and beacon slot values when populated
- Canonical EIP-1167 minimal-proxy runtime detection
- Implementation runtime bytecode length and SHA-256 fingerprint when an implementation address is resolved
- Optional ERC-20-like metadata calls: name, symbol, decimals, and raw totalSupply

A populated EIP-1967 beacon slot is followed with the standardized `implementation()` call selector. A failed optional metadata or beacon call is represented as unavailable, not as a negative finding.

## Interpretation boundaries

- SHA-256 is used as a reproducible bytecode fingerprint. It is not an Ethereum Keccak code hash, verified-source result, or security audit.
- EIP-1967 and canonical EIP-1167 detection cover common proxy patterns only. Custom, diamond, beacon variants, and other proxy schemes can be missed.
- The endpoint reads latest state. It does not reconstruct historical implementation/admin state at a transaction's block.
- Contract-returned name, symbol, decimals, and totalSupply are untrusted metadata. Names and symbols can be spoofed; raw supply is not a valuation.
- A positive proxy detection is structural evidence, not proof of malicious behavior. A negative result is not proof that the contract is not upgradeable.
- The endpoint does not verify source code, audit bytecode, establish ownership, score token risk, or make legal conclusions.

## Security and operations

- Endpoint requires an authenticated user and records a standalone audit event.
- Only read-only JSON-RPC calls are made. No transaction is signed, submitted, or broadcast.
- Provider support and availability determine the completeness of storage and bytecode evidence.
