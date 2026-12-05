# EVM Execution Gas Profiler

## Scope

The authenticated execution trace endpoint now returns a bounded gas profile alongside the Geth-compatible callTracer tree:

- Top ten call frames ranked by provider-reported `gasUsed`.
- Frame index, parent, depth, call type, destination, method selector, gas used and frame gas limit.
- Receipt-level transaction gas used and fee when `eth_getTransactionReceipt` supplies both `gasUsed` and `effectiveGasPrice`.
- Transaction fee is calculated as `receipt.gasUsed × receipt.effectiveGasPrice`, normalized to the network's native asset.

## Interpretation limits

- Frame `gasUsed` values can include nested child execution. They are ranked individually and must not be summed to calculate total transaction gas.
- Receipt-level gas used is authoritative for total transaction gas when the provider returns a valid receipt field.
- Effective gas price is reported only when supplied by the receipt; otherwise transaction fee remains unavailable.
- Trace availability and completeness depend on the RPC provider and archive/debug configuration.
- This is execution evidence, not a prediction, simulation, or proof of wrongdoing.
- At most 200 call frames and depth 8 are normalized; the top ten are shown in the gas profile.

## API

`GET /api/v1/intel/tx/{network}/{tx_hash}/execution`

The response includes `gas_profile`, `gas_profile_note`, `receipt_gas_used`, `effective_gas_price_wei`, `transaction_fee_native`, and `fee_calculation`. The endpoint remains read-only.
