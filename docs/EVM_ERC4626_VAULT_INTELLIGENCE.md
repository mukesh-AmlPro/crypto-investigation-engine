# EVM ERC-4626 Vault Event Intelligence

## Scope

Authenticated EVM transaction investigations decode bounded receipt events matching the canonical ERC-4626 event ABI:

- `Deposit(address indexed sender,address indexed owner,uint256 assets,uint256 shares)`
- `Withdraw(address indexed sender,address indexed receiver,address indexed owner,uint256 assets,uint256 shares)`

The decoder preserves the vault contract, sender, owner, receiver, raw asset amount, raw share amount, transaction hash, block number and log index.

## Interpretation

The event semantics follow [EIP-4626](https://eips.ethereum.org/EIPS/eip-4626). A matching topic and ABI shape establish only an ERC-4626-compatible event record. They do not independently verify that a contract implements the full standard or is a trusted vault.

Assets and shares are separate token units. AMLPro does not compare or sum them, infer underlying token identity, assume decimals, calculate yield, or assign market value in this event decoder.

## Coverage and limits

- At most 500 receipt logs are inspected and at most 250 vault events are returned.
- Malformed matching events are counted and skipped.
- The decoder covers only canonical Deposit and Withdraw event shapes; custom vault events are outside coverage.
- Receipt events are historical event evidence, not current vault balances, share ownership, underlying holdings, or proof of beneficial ownership.
- The emitting contract may be arbitrary; ABI compatibility is not protocol authentication.

## Screening and API

Vault contract, sender, owner and receiver addresses are included in transaction party screening and transaction risk evidence.

`GET /api/v1/intel/tx/{network}/{tx_hash}`

Fields: `vault_events`, `vault_flow`, and unified `evidence_index.protocol_events[]`.
