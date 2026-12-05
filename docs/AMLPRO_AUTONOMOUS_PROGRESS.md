# AMLPro Engineering Progress

## 2026-12-05 — Search quota coverage

- Extended server-side monthly quota reservations to the authenticated fund-flow endpoint (`GET /intel/flow/{network}/{address}`) and bounded multi-hop trace endpoint (`POST /intel/trace`), using the wallet-search allowance.
- Extended transaction-search metering to the optional EVM execution trace endpoint (`GET /intel/tx/{network}/{tx_hash}/execution`).
- Failed provider/validation operations release their reservation; successful operations consume it.
- Existing wallet profile, CSV export, wallet report, and transaction investigation metering remains in place.
- Validation: source-level review only in this session. Automated tests have not yet been run; do not treat this change as verified until CI completes.
- Remaining risks: audit other blockchain investigation routers for equivalent unmetered provider-backed search paths; add focused route tests for quota exhaustion and release behavior.

## 2026-12-05 — Regression diagnosis and test fixture repair

- CI initially exposed a test-fixture mismatch: the authenticated API test dependency returned a synthetic `admin-1` principal that was not persisted in the isolated database, while usage reservations correctly enforce a foreign key to real users.
- Updated the shared API test fixture to seed that test-only principal in the isolated test database before overriding authentication. This preserves the production foreign-key integrity instead of weakening the schema.
- The wallet intelligence, flow, report and trace failures in that run were downstream of the same reservation foreign-key error; the sanctions-field assertions were not evidence of a missing production response field.
- Validation: a new CI run is required after this fixture repair. Do not mark the regression suite complete until the new run passes.
