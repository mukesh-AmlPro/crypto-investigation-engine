# Network capability matrix

The public network cards show adapter-declared capability names. The authenticated Network centre expands those declarations into a consistent matrix for address validation, balance, history, transaction lookup, token activity, tracing, call trace, decoding, cross-chain correlation, and monitoring.

The matrix separates two kinds of evidence:

- **Declared** means the network adapter reports that capability in its metadata.
- **Passed at latest live source check** means the latest live health check exercised that specific check. In the current health checker, balance and history are checked where supported and configured.

**Not declared** and **Not checked** are intentionally distinct from “unsupported.” They do not establish that a feature is absent. Provider-dependent or module-level functionality may be available outside the adapter declaration. This first UI slice does not claim that every capability has a dedicated CI test for every network. S2.7 remains in progress until test-derived coverage is generated and shown for all networks.


## Live verifier classification safeguards (S2.7, partial)

The live network verifier reports LIVE only when balance, history and transaction lookups return with source provenance, the history sample contains transfers with transaction identifiers and provenance, and both pages of any tested pagination sample have source provenance with no detected overlap or cursor failure. Empty or unattributable history, missing provenance, and incomplete pagination remain PARTIAL. This is a bounded sample check, not a claim of complete chain history or support for every capability in the UI matrix.

## Offline adapter contract evidence

The all-registered-network CI job also runs `backend/scripts/capability_contracts.py` and uploads `all-registered-capability-contracts.json` with the live matrix artifact. Its unit contract is exercised by `backend/tests/test_capability_contracts.py` across the complete 40-network registry, including the three default-disabled adapters.

A per-capability `PASS` means only that a mapped declaration has a callable adapter method (and non-validation methods override the generic `ChainAdapter` stub). A declaration without a checker mapping is `UNVERIFIED`; it is not evidence that the adapter is broken. The network/matrix status is `PARTIAL` when declarations remain unmapped, `FAIL` only for a mapped contract or registry-integrity failure, and `PASS` only when every declared capability is verified. It does not prove provider availability or successful end-to-end behavior. Live balance, history, and transaction observations remain in the separate network matrix; block, tokens, tracing, call trace, decoding, cross-chain correlation, and monitoring are not promoted to live-verified by this artifact.

## Public adapter-contract API (S2.7 partial)

`GET /api/v1/chains/capability-contracts` returns a fixed, bounded matrix for the registered networks, including default-disabled adapters. It calls the same pure adapter-inspection function used by the CI artifact generator; it constructs adapters and inspects declared capability names and callable method overrides without invoking adapter methods or making provider requests.

The response labels this evidence `adapter_contract` and omits implementation module names, source/provider metadata, endpoint URLs, configuration names, raw errors, and secret values. The structural projection is cached once per backend process and refreshed on process restart/deployment; repeated reads do not reconstruct the 40 adapters. It is a runtime structural inspection, not a CI test result or a live-provider result. Use `GET /api/v1/chains/health` for separately stored live check observations; those may be absent or stale. Advanced UI capabilities are not verified by this endpoint.

