# AMLPro Trace accuracy goldens (S2.11 partial)

The synthetic regression corpus contains four trace fixtures and four clustering fixtures. Trace cases exercise explicit expected hop counts in the forward and backward directions, incomplete provider history, and equal-hop ambiguous paths. Clustering cases cover a shared EOA native funder, missing funder history, multiple plausible peers, and exclusion of failed/token/contract transfers.

- Trace fixtures run the production trace function against a deterministic fixture adapter and assert expected direction, path, hop count, target-found state, source label and coverage.
- Clustering fixtures run the production common-funder function and assert candidate identities, low heuristic confidence, evidence counts, and incomplete-history status.
- All addresses, transactions, histories and source labels in this corpus are synthetic test data. A shared funder is not proof of ownership or criminal conduct.

The current fixture denominator is eight deterministic synthetic scenarios. This is a regression count, not a statistical or independently sourced real-world accuracy score, and it says nothing about provider correctness, full-chain coverage, attribution, or production performance. Exact-head Linux/Windows CI for this extension is pending. S2.11 remains IN PROGRESS; production and held-out real-data validation are still required.
