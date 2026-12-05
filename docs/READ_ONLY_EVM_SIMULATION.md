# Read-Only EVM Transaction Simulation

## Scope

The authenticated endpoint `POST /api/v1/intel/tx/{network}/{tx_hash}/simulate` performs a bounded, read-only preflight for an existing EVM transaction:

1. Fetch the transaction by hash.
2. Reconstruct the call envelope from sender, recipient, value and input bytes.
3. Pin `eth_call` and optional `eth_estimateGas` to the latest block number observed for the simulation.
4. Optionally request a Geth-compatible `debug_traceCall` callTracer at the same block.
5. Return success, revert or provider-unavailable status, output byte count, optional gas estimate and bounded call-frame evidence.

The response does not expose calldata or return data. When supported, callTracer output is flattened to at most 200 frames and depth 8; only addresses, call type, value, gas used, method ID and bounded error/revert text are retained. Contract-creation transactions and input over 128 KiB are not supported.

## Critical interpretation limits

- This is **not a historical replay**. It evaluates the original call envelope against the latest state at simulation time, which may differ from the transaction's original block.
- A latest-state revert does not prove the original transaction failed; the state may have changed.
- A latest-state success does not prove the original transaction would have succeeded at its original block.
- Gas estimation and debug tracing depend on provider support and estimation rules. Unsupported tracing does not fail the base read-only call preflight. No fee, price or USD value is inferred.
- It does not model pending mempool state, private order flow, MEV, bundle ordering, state overrides or a local fork. The optional call trace is provider-specific and not a consensus-level guarantee.
- No state changes are persisted. No transaction is signed, authorized, or broadcast.
- Provider errors are classified as unavailable unless an execution-revert signal is present.

## Security and audit

The endpoint requires an authenticated user. Each request records a standalone audit event with the actor, transaction, simulation status, block reference and gas-estimate status. Calldata and return data are not included in audit details.

## UI

The transaction panel exposes a **Simulate at latest state** action for EVM transactions and displays the state reference, simulation block, original block, call outcome and optional gas estimate.
