# AMLPro Trace — EVM Execution Forensics (#137)

Read-only, provider-backed execution evidence for EVM transactions. AMLPro never signs, submits, broadcasts or
simulates transactions and never requests private keys.

## Endpoints (all authenticated)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/intel/tx/{network}/{tx_hash}/execution` | Call trace (`debug_traceTransaction`, `callTracer` with `withLog`) |
| GET | `/api/v1/intel/execution/capabilities` | Declared capability matrix for all 23 networks |
| GET | `/api/v1/intel/execution/capabilities/{network}` | Capability matrix for one network (404 if unknown) |
| GET | `/api/v1/intel/execution/{network}/{tx_hash}/state-diff` | Native balance changes and bounded raw slot before/after values (`prestateTracer`, `diffMode`); audited as `transaction.state_diff` |
| POST | `/api/v1/intel/execution/{network}/simulate` | Always `501 not_supported` — simulation is deliberately not offered |

Errors are typed: `422` for invalid input, `501 not_supported` when the network is non-EVM or the configured RPC
does not expose the debug namespace, `502`/`429`/`503` for provider failure, rate limiting or missing
configuration. A refusal is never replaced with partial or fabricated data.

## Capability matrix

Each EVM network reports eight capabilities with a status of `supported`, `provider_dependent` or `not_supported`
and the basis for it:

| Capability | Status | Method |
|---|---|---|
| `call_trace` | provider_dependent | `debug_traceTransaction` (callTracer, withLog) |
| `logs` | supported | `eth_getTransactionReceipt` |
| `balance_changes` | provider_dependent | `debug_traceTransaction` (prestateTracer, diffMode) |
| `state_diff` | provider_dependent | same as above; at most 500 raw changed slots per response |
| `simulation` | not_supported | — |
| `verified_source` | supported where a Blockscout source is configured | Blockscout smart-contract API |
| `storage_reads` | not_supported | raw values are not interpreted without verified layouts |
| `gas_detail` | supported | receipt gasUsed / effective gas price; per-call gas with call_trace |

The 15 non-EVM networks report every capability as `not_supported`. `provider_dependent` means the standard method
exists but many free public RPC nodes refuse it; the answer is then a typed not-supported state at request time.

## Call trace response

- `calls`: flattened call tree (parent index, depth, type, from/to, value, gas, gas used, four-byte selector,
  error, `reverted` — true for a frame that reverted or sits inside a reverted subtree, `log_count`).
- `status` (`success`/`reverted`), `revert_reason` (decoded `Error(string)` and `Panic(uint256)` only),
  `reverted_call_count`.
- `internal_transfers`: positive native value movements in non-reverted, non-root frames (effective).
- `reverted_internal_transfers`: value movements that were attempted but did not take effect.
- `logs` (call index, emitting address, topic0, reverted) and `token_transfers`: ERC-20 `Transfer` events from
  non-reverted frames with the raw amount (no decimals are assumed).
- `log_correlation`: states whether per-call logs were returned by the provider; without them logs are not
  attributed to calls.
- `malformed_nodes`: provider frames that could not be parsed and were skipped (counted, not guessed).
- `truncated`: true when depth (8), call (200) or log (500) caps were reached.
- `source`, `retrieved_at`: provenance. Raw calldata and return data are not returned.

## State diff response

Per account (cap 200): `balance_before`, `balance_after`, `native_delta`, `storage_slots_changed`,
`storage_changes` (slot key, raw 32-byte before/after values, and inserted/updated/cleared classification),
`code_changed`, `created`, and `destroyed`. Storage output is capped at 500 changes across the response;
when capped, `truncated` and `storage_changes_truncated` indicate omitted data. Missing pre-state slot values are
shown as zero for insertion; missing post-state values are shown as zero for clears. This follows Geth's documented
prestateTracer diffMode semantics. Slot values are not decoded into names, balances, permissions, or contract intent.
An account absent from the post-state is treated as destroyed.

## Limitations

- Geth prestateTracer records only its reported transaction state changes; it is not an independent state proof. See the [Geth built-in tracer documentation](https://geth.ethereum.org/docs/developers/evm-tracing/built-in-tracers).

- Traces and state diffs are provider-dependent; a missing trace is not evidence of no internal calls.
- No source-level debugger, storage interpretation or simulation parity is claimed.
- Token movements are raw ERC-20 `Transfer` events; protocol-specific accounting may need contract decoding.
- Results are investigative evidence, not proof of beneficial ownership, sanctions exposure or wrongdoing.

## Tests

`backend/tests/test_evm_execution.py`, `backend/tests/test_execution_forensics.py` (revert decoding, reverted
subtrees, malformed payloads, log cap, raw state-slot insert/update/clear, output caps, typed not-supported,
23-network matrix, simulate 501). `scripts/tests/test_state_diff_ui.cjs` covers display, empty output and escaping.
The UI was checked with Playwright at 1366px and 390px (no console errors, no horizontal overflow).
