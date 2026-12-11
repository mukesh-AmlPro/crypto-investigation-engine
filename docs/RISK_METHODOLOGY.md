# Risk Methodology (risk-0.1-provisional)

**Status: provisional design assumptions, not a validated scientific or regulatory standard.** A score is a triage indicator, never proof of wrongdoing.

## Wallet risk factors

| Factor | Weight | How it is scored (0–100) |
|---|---:|---|
| Sanctions / confirmed illicit exposure | 25% | Confirmed match 100, potential match 70, historical (delisted) 40, none 0 |
| Direct / indirect fund exposure | 20% | Direct transfer with sanctioned counterparty 100; with high-risk-labelled counterparty 60 |
| Transaction behaviour | 15% | 20 per triggered behavioural indicator (+30 for possible layering), max 100; needs ≥5 dated transfers |
| Address attribution | 15% | Highest label category risk × classification reliability |
| Source reliability | 10% | 0 if complete history; 30 if ≥50 transfers sampled; 60 otherwise (uncertainty) |
| Wallet relationships | 10% | Share of counterparties with high-risk labels × 3, max 100 |
| Recency | 5% | Recent activity amplifies only when another risk factor is present |

Label category risk: sanctioned 100, ransomware 95, darknet/hack 90, scam 85, mixer 80, law-enforcement seizure 60, gambling 30. Classification reliability: OFFICIALLY CONFIRMED 1.0, INDEPENDENTLY VERIFIED 0.9, PUBLICLY REPORTED 0.7, COMMUNITY LABEL 0.5, HEURISTIC 0.4, UNVERIFIED 0.25, USER-ADDED NOTE 0.

Score = Σ(factor score × weight) rescaled over the factors that have data.

## Overrides
- Confirmed sanctions match → minimum 90 (Critical).
- Direct transfer with a sanctioned address → minimum 60 (High).

## Missing data
- If the sanctions dataset is not loaded, or factors with data carry <50% of the weight, the band is **Insufficient data** — never Low.
- No match does not mean safe.

## Bands
0–24 Low · 25–59 Medium · 60–89 High · 90–100 Critical.

## Transaction risk
Every sender and receiver is screened. Confirmed sanctioned party → 95; potential/historical → 70; otherwise 0. Without a sanctions dataset → Insufficient data.

## Behavioural indicators (behaviour-0.1)
Rapid movement (≥90% out within 60 min, ≥2 times), splitting (≥5 recipients), consolidation (≥5 senders within 24 h before an outflow), peel-chain-like (UTXO, ≥3 two-output spends with one output <10%), dormant activation (≥180-day gap), unusual frequency (≥20 transfers/24 h), repeated counterparty (≥5 interactions), high relative value (≥10× median), possible layering (rapid + splitting). Each indicator shows triggering transactions, rule, calculation, period and limitations.

## Regression characterization
The synthetic scoring contract fixtures are documented in [Risk calibration case register](RISK_CALIBRATION_CASES.md) and tested in `backend/tests/test_risk_calibration_cases.py`. They are not real-world labels and do not validate predictive performance or justify weight changes.

## Before production use
Test known examples, review false positives and negatives, test indirect exposure, missing data and stale labels, record results in TEST_RESULTS.md and version any change to weights here.
