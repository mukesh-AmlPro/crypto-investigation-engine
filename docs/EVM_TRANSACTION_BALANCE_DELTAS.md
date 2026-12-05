# EVM Transaction-Level Native Balance Deltas

## Endpoint

`GET /api/v1/intel/tx/{network}/{tx_hash}/balance-delta`

Authenticated endpoint for registered EVM networks. It requests Geth-compatible:

```json
{
  "tracer": "prestateTracer",
  "tracerConfig": { "diffMode": true }
}
```

This is transaction-scoped state-diff evidence. It is deliberately not implemented by querying `eth_getBalance` at the containing block's beginning/end, because that would include unrelated transactions in the same block and could misattribute changes.

## Output

- Per-account pre/post native balance and signed delta, when both values can be established.
- Sender role where the transaction sender is known.
- Execution fee computed as receipt `gasUsed × effectiveGasPrice`.
- Sender delta excluding that execution fee, shown as a derived value only when both sender delta and fee are known.
- Provider provenance, retrieval time, account cap and truncation flag.

The default account cap is 200. Missing balance fields are reported as unknown rather than being treated as zero. A missing account on one side of the state diff is treated as an account creation/deletion boundary and represented as zero on that side.

## Coverage and interpretation

- Provider must support `debug_traceTransaction` with Geth `prestateTracer` diff mode. Public RPC providers often disable debug namespaces.
- Pending transactions or transactions without a receipt are not reported as having a balance delta.
- The sender's raw balance delta includes transaction execution fees. The API shows execution fee separately and provides an optional derived sender delta excluding that fee.
- Some L2 networks charge additional data/publication fees. The fee field is specifically execution gas (`gasUsed × effectiveGasPrice`); chain-specific fees may be additional.
- Only native-asset balance changes are included. ERC-20/NFT movements remain receipt-log evidence and are not represented as native balance deltas.
- If the provider omits a balance field for an account, the API leaves that account's delta unknown instead of guessing.
- Trace availability and completeness depend on provider implementation and historical state retention.
- Balance movements are transaction evidence, not proof of beneficial ownership, sanctions exposure, or wrongdoing.

This feature is read-only. It does not sign, submit, or broadcast transactions and never requests private keys.
