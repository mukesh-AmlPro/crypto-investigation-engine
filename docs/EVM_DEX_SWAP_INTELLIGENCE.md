# EVM DEX Swap Intelligence

## Scope

The authenticated EVM transaction investigation response decodes receipt events matching:

- Uniswap V2-compatible `Swap(address,uint256,uint256,uint256,uint256,address)`
- Uniswap V3-compatible `Swap(address,address,int256,int256,uint160,uint128,int24)`

The decoder validates the event topic, indexed sender/recipient address words, pool contract address and exact ABI data-word count. It preserves raw integer amounts and log index.

## Amount interpretation

For V2-compatible events, the decoder reports amount0/amount1 in, amount0/amount1 out, and pool-perspective net deltas (in minus out).

For V3-compatible events, the signed amount0 and amount1 values are preserved as pool-perspective deltas. Sqrt price, liquidity and tick are retained as raw or protocol-native values after ABI bounds validation.

The API does not infer token0/token1 symbols, decimals, trader direction, exchange rate, USD value, slippage, or profit/loss. Pool identity is the emitting contract address. A matching event shape does not independently prove that a contract is an authentic Uniswap deployment.

## Coverage and limits

- At most 500 receipt logs are inspected and 500 swap rows are returned.
- Malformed matching events are counted and skipped.
- Only the two named Swap event layouts are decoded; other DEXes and protocol-specific event formats are not covered.
- Receipt logs are transaction-scoped contract-emitted evidence, not a complete position, balance, or liquidity ledger.
- Counterparty screening includes observed swap sender and recipient addresses. Pool contracts are displayed as context and are not automatically treated as counterparties.
- No transaction is signed or broadcast.

## API

Swap evidence is included in the existing authenticated endpoint:

`GET /api/v1/intel/tx/{network}/{tx_hash}`

Fields: `dex_swaps` and `dex_flow`.
