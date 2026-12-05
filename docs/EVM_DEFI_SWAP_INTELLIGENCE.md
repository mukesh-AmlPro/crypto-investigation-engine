# EVM DEX Swap Event Intelligence

## Scope

The authenticated EVM transaction response decodes canonical receipt-log ABI shapes for:

- Uniswap V2-compatible `Swap(address,uint256,uint256,uint256,uint256,address)` events.
- Uniswap V3-compatible `Swap(address,address,int256,int256,uint160,uint128,int24)` events.
- Uniswap V4-compatible singleton PoolManager `Swap(bytes32,address,int128,int128,uint160,uint128,int24,uint24)` events.
- Balancer V2 Vault `Swap(bytes32,address,address,uint256,uint256)` events.

The feature preserves pool contract, event sender and recipient, log index, and raw token-side amounts. V3 additionally exposes raw `sqrtPriceX96`, raw liquidity and signed tick. V2 exposes the four raw in/out amount fields. V4 exposes the indexed pool ID, PoolManager address, sender, signed raw currency deltas, raw `sqrtPriceX96`, liquidity, tick and fee. V4's Swap event does not contain a recipient; AMLPro leaves it null rather than inferring it. Balancer V2 emits the Vault address, pool ID, tokenIn/tokenOut and raw amounts, but does not emit sender/recipient in this event; AMLPro leaves both unknown and does not treat the Vault as the pool contract.

The transaction response and unified transaction evidence index also include V4 `ModifyLiquidity(bytes32,address,int24,int24,int256,bytes32)` events and `Initialize(bytes32,address,address,uint24,int24,address,uint160,int24)` events. Initialize evidence preserves the pool ID, sorted currency addresses, fee, tick spacing, hooks address, initial sqrt price and tick. A zero currency address is shown as native currency; it is not treated as an ERC-20 contract. It preserves the opaque pool ID, manager, sender, tick range, raw signed liquidity delta and salt. Positive/negative/zero deltas are labelled as add/remove/zero-delta evidence only; they are not token amounts. For at most five unique pools, AMLPro optionally calls `token0()`, `token1()` and ERC-20 `decimals()` at the transaction's block tag. Normalized amounts are added only when both decimals values are valid.

## Interpretation limits

- A matching event topic and ABI shape establish only a compatible event signature. They do not prove that a contract is an official Uniswap deployment or identify a protocol brand. V4 uses a singleton PoolManager; the pool ID is not a pool contract address.
- Pool token0/token1 addresses and decimals are fetched from the configured RPC at the transaction block where archive state is available. These calls are optional and may be unavailable.
- Token symbols, prices and USD values are not inferred. If decimals are missing or invalid, only raw amounts are shown.
- Raw amounts are not directly comparable across tokens and must not be interpreted as human-readable units without verified metadata.
- Swap events are receipt evidence, not a full pool state history or proof of beneficial ownership.
- Other DEX protocols and non-standard pool event formats are outside coverage.
- At most 500 receipt logs and 250 decoded swap rows are processed; malformed events are counted and skipped.
- V4 pool IDs are preserved as opaque identifiers; token currencies are not resolved from the event alone.
- Sender, recipient and pool contract are added to the transaction party set. The sender/recipient pair is included in sanctions-aware transaction risk calculation.

## API

Included in the existing authenticated endpoint:

`GET /api/v1/intel/tx/{network}/{tx_hash}`

Fields: `defi_swaps`, `defi_swap_flow` and `defi_swap_metadata`. This feature is read-only and does not sign, route, simulate, or broadcast transactions.


## Protocol reference

The V4 event field layout follows the official Uniswap v4-core `IPoolManager` interface:
https://github.com/Uniswap/v4-core/blob/main/src/interfaces/IPoolManager.sol

The event topic is the Keccak-256 signature for `Swap(bytes32,address,int128,int128,uint160,uint128,int24,uint24)`. The decoder validates the indexed pool ID/sender and ABI word widths before returning evidence.


The V4 liquidity event layout follows the official Uniswap v4-core `IPoolManager` interface:
https://github.com/Uniswap/v4-core/blob/main/src/interfaces/IPoolManager.sol


The Balancer V2 Swap field layout follows the official `IVault` interface:
https://github.com/balancer/balancer-v2-monorepo/blob/master/pkg/interfaces/contracts/vault/IVault.sol
