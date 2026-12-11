# Risk score calibration case register

**S7.4 status: IN PROGRESS.** The cases below are synthetic contract fixtures for the provisional `risk-0.1-provisional` implementation. They test arithmetic and safety invariants; they are not real wallets, incidents, sanctions determinations, or labeled ground truth. Their passing result does not establish that weights or bands are calibrated for operational use.

| Case | Expected contract | Limitation |
|---|---|---|
| Band boundaries | 0–24 Low, 25–59 Medium, 60–89 High, 90–100 Critical | Repeats configured thresholds; does not validate real-world predictive value. |
| Missing sanctions dataset | Insufficient data, no numeric score | Safety invariant only. |
| Confirmed-match override | Minimum 90 / Critical | Synthetic confirmation input; does not validate source matching. |
| Direct sanctioned-counterparty override | Minimum 60 / High | Synthetic exposure input; tracing and screening evidence are tested elsewhere. |
| Community label reliability | Scam category 85 × 0.5 = 42.5 attribution factor | Does not validate category or reliability weights. |
| Recency alone | Recency contributes zero absent another signal | Arithmetic invariant only. |
| Potential match plus partial history | Reproducible Medium score near 26.1 under current weights | Synthetic scenario; the classification is not an actual match finding. |

Run from `backend`:

```sh
python -m pytest tests/test_risk_calibration_cases.py -q
```

## What remains for actual calibration

The repository's recommended empirical calibration set is 30–50 independently sourced, analyst-reviewed cases with defined expected triage outcomes, explicit source reliability, dates, and limitations. No such reviewed set was present during this task audit. Do not infer wallet identity or culpability from incident proximity, and do not treat an official listing or a test fixture as a universal risk label. Obtain publicly verifiable source records and a qualified review of each expected outcome before changing weights or presenting performance metrics. Until then, the methodology remains provisional and S7.4 is not accepted.
