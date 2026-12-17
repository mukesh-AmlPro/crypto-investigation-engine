# Historical transaction USD estimates

The existing `GET /api/v1/intel/usd/tx/{network}/{tx_hash}` endpoint estimates the USD value of observed transfers at the transaction timestamp. It does not reconstruct wallet balances, prove value received by a party, establish asset liquidity, or provide an accounting valuation.

## Quote validation

- The transaction timestamp is interpreted as UTC when the chain adapter returns a naive ISO timestamp.
- AMLPro requests the official DefiLlama historical coins endpoint with a six-hour search width.
- AMLPro accepts a quote only when its returned timestamp is within six hours of the transaction time and its price is finite and positive.
- Quotes outside that interval or malformed quotes remain unpriced, with a per-transfer `price_unavailable_reason`.
- Each priced transfer reports the quoted price timestamp, its signed delta from transaction time, source confidence, and a rounded USD estimate.
- `total_is_partial` is true when priced and unpriced transfers coexist. The sum includes only transfers with accepted quotes; it is not a transaction-wide total in that case.
- Missing prices, unsupported assets, invalid amounts, and provider errors are surfaced; AMLPro does not substitute current prices or infer a quote.

## Source and use constraints

The source is the [DefiLlama coins API documentation](https://api-docs.defillama.com/) and the public endpoint at `https://coins.llama.fi`. The free host is rate limited; AMLPro uses bounded asset batches and does not add aggressive retries or paid fallback.

The current [DefiLlama Terms of Use](https://enterprise.defillama.com/terms) describe restrictions on copying, republication and commercial use. A commercial/public-service deployment must receive owner legal review and any required written permission before relying on or redistributing these results. This implementation does not establish a data licence or permission. Until that review is complete, the endpoint remains subject to this blocker.

## Testing boundary

The tests use fixed synthetic provider responses and never contact the network. They verify UTC timestamp normalization, the six-hour acceptance boundary, malformed/stale quote handling, partial-total labeling and existing endpoint behavior. They do not validate provider quote accuracy or complete historical market coverage.
