# Test Results

## Automated (CI on every PR)
- Backend: `python -m pytest tests -q` — 274 tests passing (2026-12-04). Covers address validation for all 23 networks, every adapter against documented response formats (labelled test fixtures), rate-limit/outage handling, sanctions ingestion/versioning/failures, risk (incl. insufficient data), behaviour rules, tracing/exposure/path finding, cross-chain evidence rule, labels permissions/import, watchlist re-screening, investigations integrity, PDF/CSV reports, security suite (auth, MFA, CSRF, audit chain, evidence vault, backup).
- Security workflow: pip-audit (no known vulnerabilities) + security tests + fail-closed config check.

## Browser checks (headless Chromium, test fixtures)
- Login → sanctions file upload → quick search → wallet intelligence (risk High 60 with direct sanctioned exposure) → watch → behaviour → trace with path to target (indirect exposure at hop 2) → node panel → network centre (23) → data transparency → watchlist. No page errors.

## Master-plan scenarios
| Scenario | Result |
|---|---|
| Valid / invalid wallet, unknown network | Automated: pass |
| Missing transaction, empty history, rate limit, RPC failure | Automated: pass (typed errors, nothing invented) |
| Token transfer, multiple hops, direct/indirect exposure | Automated: pass |
| Cross-chain correlation | Automated: pass (requires bridge evidence) |
| Sanctions match / no match / insufficient evidence / stale source | Automated: pass |
| Report generation | Automated: pass |
| **Real network data (BTC, ETH, TRON, tokens)** | **PENDING — run `verify-networks` and real investigations on the deployment** |
