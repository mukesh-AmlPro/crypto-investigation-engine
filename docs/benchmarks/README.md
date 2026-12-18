# Forensic benchmark (S13.8)

`cd backend && python -m app.benchmark > ../docs/benchmarks/latest.json` runs AMLPro's detectors on synthetic,
seeded fixtures whose answers are known in advance. `backend/tests/test_benchmark.py` runs the same suite in CI and
fails if any detector misses a positive or raises a false positive on these fixtures.

| Benchmark | Fixture | Result (2026-12-18) |
|---|---|---|
| Exact sanctions screening | 40 listed and 200 unlisted addresses, OFAC-format fixture | precision 1.0, recall 1.0 |
| Address poisoning | 30 poisoned and 30 clean wallets | precision 1.0, recall 1.0 |
| Pass-through (layering) | 20 mule-like and 20 ordinary wallets | precision 1.0, recall 1.0 |

These figures describe the detectors on these synthetic fixtures only. They are not a measure of real-world accuracy,
which needs labelled real cases (trace accuracy is not benchmarked yet). The suite runs only from the command line or
CI, never from the web application.
