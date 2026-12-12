# AMLPro Trace accuracy goldens (S2.11 partial)

The synthetic accuracy corpus contains three trace fixtures and four clustering fixtures. They exercise a known two-hop path, incomplete provider history, equal-hop ambiguous paths, a shared EOA native funder, missing funder history, multiple plausible peers, and exclusion of failed/token/contract transfers.

- Trace fixtures run the production trace function against a deterministic fixture adapter and assert expected paths, target-found state, and coverage.
- Clustering fixtures run the production common-funder function and assert candidate identities, low heuristic confidence, evidence counts, and incomplete-history status.
- All addresses, transactions, histories and source labels in this corpus are synthetic test data. A shared funder is not proof of ownership or criminal conduct.

The current fixture denominator is seven deterministic scenarios. This is not a statistical or independently sourced real-world accuracy score, and it says nothing about provider correctness, full-chain coverage, attribution, or production performance. Exact-head Linux/Windows CI results are pending for the clustering extension. S2.11 remains IN PROGRESS; production and held-out real-data validation are still required.
