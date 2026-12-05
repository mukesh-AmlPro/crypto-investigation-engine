# Balancer V2 Vault Liquidity Evidence

## Scope

The authenticated EVM transaction investigation response decodes two Balancer V2 Vault receipt event shapes:

- `PoolBalanceChanged(bytes32,address,address[],int256[],uint256[])`
- `PoolBalanceManaged(bytes32,address,address,int256,int256)`

For `PoolBalanceChanged`, the decoder validates the indexed pool ID and liquidity provider, ABI dynamic-array offsets, canonical token address words, equal token/delta/fee array lengths, non-overlapping array regions and bounded array sizes. It emits one typed row per token with the signed raw delta and protocol fee amount.

Positive token deltas are labelled deposits into the pool; negative deltas are labelled withdrawals. Zero deltas are retained.

For `PoolBalanceManaged`, the decoder preserves the indexed asset manager and token plus signed cash and managed-balance deltas. This is asset-manager accounting evidence, not a user deposit or withdrawal.

## Limits and interpretation

- At most 500 receipt logs, 250 decoded rows and 100 token entries per PoolBalanceChanged event are inspected/returned.
- Dynamic ABI payloads are capped at 32 KiB; malformed offsets, overlapping arrays, unequal array lengths, non-canonical addresses and out-of-bounds data are skipped and counted.
- The Vault contract is shown as the event emitter; the decoder does not claim it is the underlying pool contract.
- PoolBalanceChanged does not establish LP share balances, beneficial ownership, current pool balances, or a user's final position.
- PoolBalanceManaged does not represent a user liquidity deposit/withdrawal.
- Token amounts remain raw units. No token decimals, price, USD value, or profit/loss is inferred.
- Provider omissions, logs outside the receipt, and results beyond configured caps are not covered.

## Screening and evidence index

The transaction party screening includes the observed Vault, liquidity provider or asset manager, and token contracts. The explainable transaction-risk pairing uses the observed provider/manager and Vault; token contracts are screened as protocol context and are not treated as a transfer counterparty.

Events are added to the unified protocol evidence index and remain separate from native/ERC-20/NFT asset movement rows to prevent double counting.

## API

Fields are returned by the existing authenticated endpoint:

`GET /api/v1/intel/tx/{network}/{tx_hash}`

- `balancer_liquidity_events`
- `balancer_liquidity_flow`
- Unified `evidence_index.protocol_events` and coverage summary


## Wallet-history fallback

When explorer history is unavailable, the bounded EVM RPC wallet-history fallback can discover:
- PoolBalanceChanged events where the wallet is the indexed liquidityProvider.
- PoolBalanceManaged events where the wallet is the indexed assetManager or indexed token.
- Balancer V2-compatible Swap events where the wallet is indexed as tokenIn or tokenOut.

PoolBalanceChanged token arrays are non-indexed. The fallback therefore cannot discover a wallet solely because it appears as a token address in that event; it must be the indexed liquidityProvider. This limitation is surfaced in protocol-history coverage. Wallet history remains partial, block-window bounded and subject to provider log limits.


## Bounded pool history

The authenticated endpoint `GET /api/v1/intel/balancer-pool-history/{network}/{vault}/{pool_id}` accepts an EVM network, explicit Vault address, 32-byte pool ID and a block range no wider than 2,000 blocks. It queries at most 500 returned logs and decodes:

- Balancer V2 Vault `Swap` events for the selected pool ID.
- `PoolBalanceChanged` and `PoolBalanceManaged` events.
- `PoolRegistered`, `TokensRegistered` and `TokensDeregistered` registry events.

The response includes sanctions/label screening for observed pool, token, liquidity-provider and asset-manager addresses, plus an audit event recording the inspected range and truncation state. The caller-supplied Vault address and matching ABI shape are not proof of official deployment identity. Registry history is event-sourced and bounded; it is not guaranteed to represent current token registration or pool balances if earlier logs are outside the queried range.
