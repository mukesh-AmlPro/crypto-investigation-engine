# EVM Provider Capability Verification

## Purpose

A network can be reachable for balances/history while its RPC provider lacks optional advanced methods. The advanced health probe reports those capabilities separately from the base network status.

## API

Super-admin only:

`POST /api/v1/chains/health/check?network=ethereum&advanced=true`

Omit `network` to probe every configured network. Set `advanced=true` to run EVM-only read probes. The default remains `false` to avoid extra RPC load. Super-admins can also select an EVM network and run **Probe EVM capabilities** from the Network Centre UI.

## EVM capability probes

The advanced result is stored under `checks.advanced` and reports:

- `contract_code`: `eth_getCode`
- `storage_read`: `eth_getStorageAt`
- `logs`: latest-block `eth_getLogs`
- `eth_call`
- `gas_estimate`: `eth_estimateGas`
- `debug_traceCall`: Geth-compatible callTracer
- `debug_traceTransaction`: callTracer against one transaction in the latest block, when available

Each probe is read-only. Unsupported, unavailable, malformed and rate-limited advanced methods are recorded independently.

## Status semantics

Advanced provider gaps do **not** downgrade the base network status. Base `LIVE` continues to mean the configured source passed the standard status, balance and history checks. Advanced capabilities are reported separately so operators do not confuse base connectivity with trace/debug support.

The probe uses a small sample address and latest-block reads. It does not prove archive-history coverage, historical trace retention, every endpoint's reliability, or live behavior for all transactions. Run it in the target deployment environment with that installation's provider configuration.
