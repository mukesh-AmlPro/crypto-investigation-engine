# Uniswap V4 Pool History Investigation

## API

Authenticated endpoint:

`GET /api/v1/intel/pool-history/{network}/{pool_manager}/{pool_id}?from_block={from}&to_block={to}`

The endpoint queries receipt logs using the supplied PoolManager contract address and indexed 32-byte pool ID. It decodes:

- `Swap` events: signed raw currency deltas, sender, price/tick/liquidity/fee fields.
- `ModifyLiquidity` events: sender, tick range, signed liquidity delta and salt.
- `Initialize` events: currency addresses, fee, tick spacing, hooks and initial price/tick fields.

If the queried range includes the matching `Initialize` event, its currency addresses are attached to V4 swap rows by exact pool ID. This is history evidence, not an inference from the pool ID.

## Safety bounds

- Block range is limited to 2,000 blocks per request.
- At most 500 logs are retained from the provider response.
- Each event decoder returns at most 250 rows.
- Truncation is reported when provider logs or decoder output reach a cap.
- Requests are read-only and are written to the tamper-evident audit log.

## Interpretation limits

- The PoolManager address is supplied by the analyst; an ABI-compatible event does not authenticate an official Uniswap deployment.
- Pool IDs remain opaque identifiers, not contract addresses.
- A `Swap` event does not contain a recipient; AMLPro does not invent one.
- A `ModifyLiquidity` sender is not assumed to be the beneficial position owner. Liquidity delta is not a token amount or position balance.
- `Initialize` currencies and hooks are reported only from the matching event. A zero currency address denotes native currency.
- Initial sqrt price and tick are historical initialization values, not a live quote or current pool state.
- The endpoint does not calculate token balances, current liquidity, LP ownership, prices or USD values.
- Provider pruning, rate limits, block-range limits and returned-log caps mean results may be partial.

## Screening

Observed nonzero PoolManager, sender, currency and hook addresses are screened against the configured blockchain-address sanctions dataset and analyst labels. No aggregate risk verdict is inferred solely from pool history.
