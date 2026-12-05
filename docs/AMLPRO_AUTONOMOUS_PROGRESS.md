# AMLPro Engineering Progress

## 2026-12-05 — Search quota coverage

- Extended server-side monthly quota reservations to the authenticated fund-flow endpoint (`GET /intel/flow/{network}/{address}`) and bounded multi-hop trace endpoint (`POST /intel/trace`), using the wallet-search allowance.
- Extended transaction-search metering to the optional EVM execution trace endpoint (`GET /intel/tx/{network}/{tx_hash}/execution`).
- Failed provider/validation operations release their reservation; successful operations consume it.
- Existing wallet profile, CSV export, wallet report, and transaction investigation metering remains in place.
- Validation: source-level review only in this session. Automated tests have not yet been run; do not treat this change as verified until CI completes.
- Remaining risks: audit other blockchain investigation routers for equivalent unmetered provider-backed search paths; add focused route tests for quota exhaustion and release behavior.
