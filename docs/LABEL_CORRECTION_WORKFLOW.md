# Label attribution correction reports (S7.13 backend slice)

Authenticated users can submit a reasoned report against a visible address label. Super Admins receive a tenant-scoped queue and can record a review decision (`start_review`, `dismiss`, or `correction_required`). Every submission and decision is kept in an append-only event history and hash-chained audit log. Report URLs are limited to HTTP(S); intake is rate limited per reporter and tenant.

This workflow does not silently mutate labels, sanction facts, or risk scores. A `correction_required` state means a reviewer concluded that the existing label workflow must apply a correction; the current API records that decision and leaves the label untouched. Label changes must use the existing review mechanism, which keeps its own review history.

Known acceptance gaps: no frontend correction form/queue is included in this backend slice; no reliable per-label consumer ledger exists, so AMLPro cannot identify and notify users who previously relied on a label; accepted corrections do not yet create a new immutable label version or trigger dependent score re-evaluation. S7.13 remains IN PROGRESS. Public anonymous correction submission is not implemented; S12.11 remains a separate dependent public form task.
