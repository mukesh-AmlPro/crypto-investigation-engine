# EVM Execution Gas Profiler

## Scope

The authenticated execution trace endpoint returns a bounded gas profile alongside the Geth-compatible callTracer tree:

- Up to ten call frames ranked by provider-reported \`gasUsed\`.
- Frame index, parent, depth, call type, destination, method selector, gas used and frame gas limit.
- Receipt-level transaction gas and fee only when the provider supplies valid \`gasUsed\` and \`effectiveGasPrice\`.
- Transaction fee is calculated from the receipt fields and normalized to the network's native asset.

## Interpretation limits

- Parent and child frame gas values can overlap. They are ranked individually and must not be summed as transaction gas.
- Receipt-level gas is kept separate as the transaction total.
- Missing or malformed receipt fields, or a receipt provider failure, leave the fee unavailable.
- Trace availability and completeness depend on the RPC provider and its debug/archive configuration.
- This is evidence from an executed transaction, not a prediction, simulation, or proof of wrongdoing.
- At most 200 call frames and depth 8 are normalized; only ten frames are shown in the gas profile.

## API

\`GET /api/v1/intel/tx/{network}/{tx_hash}/execution\`

The response includes \`gas_profile\`, \`gas_profile_note\`, \`receipt_gas_used\`, \`effective_gas_price_wei\`, \`transaction_fee_native\`, \`fee_asset\`, and \`fee_calculation\`. The endpoint remains read-only.
