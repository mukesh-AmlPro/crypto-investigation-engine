# AMLPro Trace accuracy (S2.11)

The synthetic regression corpus contains four trace fixtures and four clustering fixtures. Trace cases exercise explicit expected hop counts in the forward and backward directions, incomplete provider history, and equal-hop ambiguous paths. Clustering cases cover a shared EOA native funder, missing funder history, multiple plausible peers, and exclusion of failed/token/contract transfers.

- Trace fixtures run the production trace function against a deterministic fixture adapter and assert expected direction, path, hop count, target-found state, source label and coverage.
- Clustering fixtures run the production common-funder function and assert candidate identities, low heuristic confidence, evidence counts, and incomplete-history status.
- All addresses, transactions, histories and source labels in this corpus are synthetic test data. A shared funder is not proof of ownership or criminal conduct.

The fixture denominator is eight deterministic synthetic scenarios. This is a regression count, not a statistical or independently sourced real-world accuracy score, and it says nothing about provider correctness, full-chain coverage, attribution, or production performance.

## Paths that official documents describe

`cd backend && PYTHONPATH=. python scripts/documented_traces.py --out ../docs/benchmarks/documented_traces.json`

The answer does not come from AMLPro. A court paper or an authority names the addresses, the amount or the day; the trace gets only the start and its
limits. On 2026-12-25 it found 4 of 4 documented Bitcoin cases:

| Case | What the document says | What the trace found |
|---|---|---|
| Colonial Pipeline ransom, 2021 | about 63.7 of 75 bitcoin followed over several transfers to one address and seized | the same end after 4 transfers, with 63.7 bitcoin on the path; nothing else was needed than the first address |
| Silk Road theft, 2013 (two starting addresses) | on about 9 April 2013 both sent 69,471.082201 bitcoin to 1HQ3Go3… | the same amount, day and receiver, from both |
| Silk Road seizure, 2020 | about 69,370 bitcoin taken on 3 November 2020 | 69,369.1662802 bitcoin leave on that day |

For the ransom the public affidavit hides most addresses; the start and the end were named by a blockchain analysis company. These are a few well-known cases that anybody
can check, not an accuracy percentage. They are Bitcoin only: on this machine the free Ethereum histories were refused. Transfers of other traces are compared with a
second operator in `docs/benchmarks/trace_verification.json` and `trace_verification_tron.json`.
