# Wallet, transaction and case-linked risk assessment history (S7.11 backend slice)

Each wallet profile calculation and transaction investigation appends an immutable, tenant-scoped assessment when its contents differ from the preceding saved snapshot for that subject. Records include the methodology version, score/band (including explicit insufficient-data results), explanatory factors or transaction screening details, and timestamp. A hash-chained audit event is written with each new record. Identical consecutive snapshots are not duplicated. The GET history endpoint validates wallet addresses or transaction IDs offline, applies tenant scoping, and returns a bounded chronological change view. It performs no provider calls and does not recalculate historical scores.

The case-linked history endpoint returns saved assessments for wallet and transaction records attached to a case, subject to the existing case access policy. It does not calculate or imply a composite case risk score. Investigation graph links are not converted into risk assessments.

A `risk_history.status` value of `unavailable` means the risk result was computed but could not be persisted; the failure is logged without breaking the wallet or transaction response. Assessment rows remain append-only. No automated retention or deletion period is configured yet; a documented retention policy and owner/legal review remain open before acceptance.

These records show score and explanation changes under recorded methodology; they are not proof of identity, criminal conduct, causal attribution, or source completeness. S7.11 remains IN PROGRESS pending review, retention policy, CI on the dependent UI candidate, integration and authorized production validation.
