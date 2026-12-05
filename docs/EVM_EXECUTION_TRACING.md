# AMLPro Trace — EVM Execution Call Tracing

## Endpoint

`GET /api/v1/intel/tx/{network}/{tx_hash}/execution`

The authenticated endpoint requests a Geth-compatible `debug_traceTransaction` call trace using `callTracer`.

Supported networks are the EVM networks registered by AMLPro Trace (Ethereum, BNB Smart Chain, Polygon, Arbitrum One, Optimism, Avalanche C-Chain, Base and Sonic). The configured RPC provider must expose the debug tracing namespace. Many public RPC endpoints deliberately disable it; in that case the API returns a `not_supported` response rather than silently substituting incomplete data.

## Response

- `calls`: flattened call tree with parent index, depth, call type, from/to, native value, gas, gas used, four-byte method selector, and revert/error metadata.
- `internal_transfers`: non-root call frames with a positive native value and both endpoints.
- `truncated`: true if the provider trace exceeded the configured depth or call count.
- `source` and `retrieved_at`: provider provenance.

The default limits are 8 nested levels and 200 call frames. Raw calldata and return data are not returned. Token transfer evidence remains sourced from receipt logs in the normal transaction endpoint and is not duplicated in the internal native-transfer list.

## Important limitations

- Execution traces are provider-dependent and are not available from every public RPC endpoint.
- A missing trace is not evidence that a transaction had no internal calls.
- The call tree represents execution frames returned by the provider, not a complete historical account-balance diff.
- This feature does not reconstruct exact pre/post balances, account storage changes, or all protocol-specific state changes.
- Native value movements are listed only when represented in a returned call frame with a positive value.
- Token movements continue to rely on receipt logs; token-specific internal accounting may require contract-specific decoding.
- Trace results are investigative evidence, not proof of beneficial ownership, sanctions exposure, or wrongdoing.

The feature is read-only. It does not sign, submit, or broadcast transactions and never requests private keys.
