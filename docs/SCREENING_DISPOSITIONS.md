# Analyst screening dispositions (S7.10)

`POST /api/v1/intel/screen/dispositions` records an analyst's `confirm`, `reject`, or `escalate` decision for an address, transaction, or visible monitoring alert. Every decision requires a nonblank rationale. The record is tenant-scoped, append-only, and emits a hash-chained audit event. `GET /api/v1/intel/screen/dispositions` returns the authorized tenant's review history for one exact network, subject type, and subject ID.

A disposition is an analyst workflow record. It does not alter sanctions snapshots, source labels, monitoring alert facts, or risk scores. The decision labels describe the analyst's review outcome and must not be presented as a finding of criminal conduct.

Addresses are checked offline using the registered network adapter validator. Transaction identifiers use the established chain-route shape rule (8–160 characters from the accepted transaction identifier alphabet); the API does not call a blockchain provider or fetch a transaction just to record a disposition. Alert IDs are resolved through the existing alert visibility scope, and the submitted network must match the alert. History reads repeat the alert visibility check and hide dispositions for alerts the caller cannot access; case-linked history is returned only when the caller can view the case under its existing owner/assignee rules.

A supplied case ID must be accessible to the caller under existing case ownership/assignment rules. For an alert already linked to a case, its case is used and the same disposition is recorded in the case event log.

Current slice limitations: screening responses are transient, so address and transaction dispositions identify the exact subject rather than a persisted screening-run ID or frozen screening result. The API does not yet provide frontend controls, reviewer sign-off, or integration for non-screening alert surfaces. S7.10 remains IN PROGRESS until all roadmap acceptance, UI, regression, and production verification criteria are satisfied.
