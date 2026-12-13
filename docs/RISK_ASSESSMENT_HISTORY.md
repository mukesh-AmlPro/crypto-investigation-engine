# Wallet risk assessment history (S7.11 backend slice)

Each wallet profile calculation appends an immutable assessment record scoped to the caller's tenant. Records include the exact methodology version, score/band (including explicit insufficient-data results), explanatory factors, overrides, floors, and timestamp. A hash-chained audit event is written with the record. The GET history endpoint validates the network/address offline, applies tenant scoping, and returns a bounded chronological diff view between the saved factor values. It performs no provider calls and does not recalculate historical scores.

History is only available for wallet profile assessments completed while this feature is present. It does not represent every transaction-screening or case-report score. A `risk_history.status` value of `unavailable` means the risk result was computed but could not be persisted; the failure is logged without breaking the profile response.

These records show score changes under recorded methodology and evidence-derived factors; they are not proof of identity, criminal conduct, or source completeness. S7.11 remains IN PROGRESS pending UI timeline, retention review, integration, exact-head CI, and production validation.
