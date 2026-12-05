# EVM DEX Swap Event Intelligence

## Scope

The authenticated EVM transaction response decodes canonical receipt-log ABI shapes for:

- Uniswap V2-compatible `Swap(address,uint256,uint256,uint256,uint256,address)` events.
- Uniswap V3-compatible `Swap(address,address,int256,int256,uint160,uint128,int24)` events.

The feature preserves pool contract, event sender and recipient, log index, and raw token-side amounts. V3 additionally exposes raw `sqrtPriceX96`, raw liquidity and signed tick. V2 exposes the four raw in/out amount fields. For at most five unique pools, AMLPro optionally calls `token0()`, `token1()` and ERC-20 `decimals()` at the transaction's block tag. Normalized amounts are added only when both decimals values are valid.

## Interpretation limits

- A matching event topic and ABI shape establish only a compatible event signature. They do not prove that a contract is an official Uniswap deployment or identify a protocol brand.
- Pool token0/token1 addresses and decimals are fetched from the configured RPC at the transaction block where archive state is available. These calls are optional and may be unavailable.
- Token symbols, prices and USD values are not inferred. If decimals are missing or invalid, only raw amounts are shown.
- Raw amounts are not directly comparable across tokens and must not be interpreted as human-readable units without verified metadata.
- Swap events are receipt evidence, not a full pool state history or proof of beneficial ownership.
- Other DEX protocols and non-standard pool event formats are outside coverage.
- At most 500 receipt logs and 250 decoded swap rows are processed; malformed events are counted and skipped.
- Sender, recipient and pool contract are added to the transaction party set. The sender/recipient pair is included in sanctions-aware transaction risk calculation.

## API

Included in the existing authenticated endpoint:

`GET /api/v1/intel/tx/{network}/{tx_hash}`

Fields: `defi_swaps`, `defi_swap_flow` and `defi_swap_metadata`. This feature is read-only and does not sign, route, simulate, or broadcast transactions.
