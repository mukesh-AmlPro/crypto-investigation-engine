# Risk Methodology (risk-0.7-path-minimum)

**Status: provisional design assumptions, not a validated scientific or regulatory standard.** A score is a triage indicator, never proof of wrongdoing.

## Wallet risk factors

| Factor | Weight | How it is scored (0–100) |
|---|---:|---|
| Sanctions / confirmed illicit exposure | 25% | Confirmed match 100, potential match 70, historical (delisted) 40, none 0 |
| Direct / indirect fund exposure | 20% | Direct sanctioned counterparty 100; direct high-risk-labelled counterparty 60; explicit trace findings use the highest supported base signal multiplied by the most that can have gone the whole way (see risk-0.7 below) divided by sampled seed outflow for the same asset. Indirect scores require numeric comparable amounts. |
| Transaction behaviour | 15% | 20 per triggered behavioural indicator (+30 for possible layering), max 100; needs ≥5 dated transfers |
| Address attribution | 15% | Highest label category risk × classification reliability |
| Source reliability | 10% | 0 if complete history; 30 if ≥50 transfers sampled; 60 otherwise (uncertainty) |
| Wallet relationships | 10% | Share of counterparties with high-risk labels × 3, max 100 |
| Recency | 5% | Recent activity amplifies only when another risk factor is present |

Label category risk: sanctioned 100, ransomware 95, darknet/hack 90, scam 85, mixer 80, law-enforcement seizure 60, frozen by Tether or Circle 60 on the wallet itself (30 when it is a counterparty), gambling 30. Classification reliability: OFFICIALLY CONFIRMED 1.0, INDEPENDENTLY VERIFIED 0.9, PUBLICLY REPORTED 0.7, COMMUNITY LABEL 0.5, HEURISTIC 0.4, UNVERIFIED 0.25, USER-ADDED NOTE 0.

Score = Σ(factor score × weight) rescaled over the factors that have data.

### Trace-weighted indirect exposure (provisional)

The wallet profile runs an additional trace only when an investigator requests one. For a flagged indirect path, AMLPro divides the terminal sample amount by the seed wallet's sampled outgoing amount for the same asset, contract and token ID. Both samples count the largest eligible movement per transaction and instrument. Shares are capped at 100%. The exposure factor uses the strongest supported signal multiplied by its share. Direct exposure continues to take precedence. Signal scores remain 100 for a confirmed sanctions match, 70 for a potential match and 40 for historical exposure. Label signals use the category score multiplied by classification reliability.

Each hop needs a positive transfer of that instrument in the direction of the path. Known failed or unsettled movements, suspected spam and zero-value transfers are excluded. A missing leg, contradictory times or a verified shared service between the endpoints prevents weighting. When a timestamp is missing, the sample can still be weighted and the evidence identifies the unverified order. The finding includes transaction references for the path, terminal sample and seed outflows.

This bounded comparison cannot establish ownership, retained balances or how much of the terminal transfer came from the seed. It does not model mixing, UTXO coin selection, fees, swaps, price conversion or shared liquidity. Unavailable or incomplete history can hide other paths.

## Overrides
- Confirmed sanctions match → minimum 90 (Critical).
- Direct transfer with a sanctioned address → minimum 60 (High).

## Floors (added in risk-0.2 after golden-case calibration)
In risk-0.1, one strong signal was diluted by the weighted average of the other factors. For example, an officially confirmed hacker address scored 18.5 (Low). Each floor below is shown to the user as an override with its reason:
- Own label, category ≥ 80 (sanctioned, ransomware, hack, darknet, scam, mixer):
  - officially confirmed or independently verified → 75 (High);
  - publicly reported → 60 (High);
  - community or heuristic → 30 (Medium);
  - user notes → none.
- Own label, category 60–79 (law-enforcement seizure, frozen by Tether or Circle): official or verified → 60; community or heuristic → 25.
- Possible (unconfirmed) sanctions match → 40 (Medium) until reviewed.
- Direct transfer with a high-risk-labelled counterparty → 30 (Medium). Not for a counterparty whose only high-risk label is a freeze by Tether or Circle: that counts 30 of 100 in the exposure factor and sets no minimum (risk-0.6).
- Behavioural indicators: none since risk-0.5. See "Behaviour measured on ordinary wallets" below.
- High-risk-labelled counterparties (relationship score ≥ 60) → 30 (Medium).

## Service wallets (risk-0.3)
A wallet with an officially confirmed or independently verified label in the categories exchange, bridge, DeFi or custodian moves funds in bulk by design. For such a wallet the behaviour factor scores 0 and states why; the indicators are still listed. Sanctions, exposure and relationships are scored as for any wallet, so an exchange wallet that deals directly with a sanctioned address still reaches High.

## Missing data
- If the sanctions dataset is not loaded, or factors with data carry <50% of the weight, the band is **Insufficient data** — never Low.
- No match does not mean safe.

## Bands
0–24 Low · 25–59 Medium · 60–89 High · 90–100 Critical.

## Transaction risk
Version `tx-risk-0.6-issuer-freeze`. The strongest single finding sets the score; findings are not averaged, and each is listed with its source.

| Finding | Score |
|---|---|
| Sender or receiver confirmed on a sanctions list | 95 |
| Potential or historical sanctions result | 70 |
| A named public analysis documents this transaction as part of an attack (`documented_incidents.json`) | 75 |
| A reviewed incident report names this transaction / a sender or receiver | 60 / 30 |
| High-risk label on a sender or receiver | the wallet minimum for that category and label reliability (75, 60, 30 or 25) |

Without a finding the band is Low and the screen says "No risk finding", with the checks that ran and what was not checked. If the transfers could not be read, a party could not be screened, or no sanctions dataset is loaded, the result is **Insufficient data** unless there is a finding. These scores are design assumptions, like the wallet weights.

## Behavioural indicators (behaviour-0.1)
Rapid movement (≥90% out within 60 min, ≥2 times), splitting (≥5 recipients), consolidation (≥5 senders within 24 h before an outflow), peel-chain-like (UTXO, ≥3 two-output spends with one output <10%), dormant activation (≥180-day gap), unusual frequency (≥20 transfers/24 h), repeated counterparty (≥5 interactions), high relative value (≥10× median), possible layering (rapid + splitting). Each indicator shows triggering transactions, rule, calculation, period and limitations.

## Golden-case calibration (S7.4)
`backend/tests/golden/risk_cases.json` holds 15 synthetic investigation situations, each with the band an experienced investigator would expect. `tests/test_risk_golden.py` runs them on every change. Before the floors, 9 of 15 cases scored Low; now all 15 pass. Results on 2026-12-11:

| Case | Situation | Expected | risk-0.2 result |
|---|---|---|---|
| G01 | Address on the OFAC SDN list | Critical | Critical (90) |
| G02 | Busy clean wallet, full history, no labels | Low | Low (0.0) |
| G03 | Personal wallet, partial history, no labels | Low | Low (6.0) |
| G04 | Received directly from a sanctioned address | High, Critical | High (60) |
| G05 | Sent directly to an officially confirmed mixer | Medium, High | Medium (30) |
| G06 | Address publicly reported as a scam | High | High (60) |
| G07 | Officially confirmed hacker address | High, Critical | High (75) |
| G08 | Possible (not confirmed) sanctions match | Medium, High | Medium (40) |
| G09 | Layering pattern, no labels | Medium, since risk-0.5 Low | Medium (50) |
| G10 | Community-labelled gambling site | Low, Medium | Low (7.2) |
| G11 | One transfer seen, sanctions data unavailable | Insufficient data | Insufficient data (None) |
| G12 | A third of counterparties carry high-risk labels | Medium, High | Medium (30) |
| G13 | Only the investigator's own note label | Low | Low (0.0) |
| G14 | Heuristic scam label only | Medium | Medium (30) |
| G15 | Officially confirmed ransomware address, dormant 3 years | High, Critical | High (75) |

These cases test the method's internal consistency. They do not validate it against real outcomes. Real-case review (false positives and negatives) is still needed before a score is used for decisions.

## Behaviour measured on ordinary wallets (2026-12-25, risk-0.4 → risk-0.5)
The behaviour rules were run on 100 sanctioned and 100 ordinary active Bitcoin wallets in hash order (`docs/benchmarks/README.md`). The old minimum would have
made 46 of the sanctioned and 41 of the ordinary wallets Medium, so it did not tell them apart. By decision of the owner, behaviour no longer sets a minimum score. It
keeps its weight of 15, and every indicator is still listed with its transactions and with how common it is.

What gets lost: a wallet with a layering pattern and no other finding is now Low instead of Medium (golden cases G09 and G18). The unlabelled Bybit and Euler
exploiter addresses below were Medium only through this rule; they need a label, an incident record or an exposure to be marked. Low does not mean safe.

## Real-case review on production (2026-12-12, risk-0.2 → risk-0.3)
Ten real addresses were scored on production with risk-0.2:

| Address | Expected | risk-0.2 result | Finding |
|---|---|---|---|
| Ronin exploiter, Lazarus (OFAC SDN) | Critical | Critical (90) | correct |
| Garantex (OFAC SDN) | Critical | Critical (90) | correct |
| Tornado Cash router | High | High (75) | correct: OFAC delisted Tornado Cash in March 2025, so the mixer label drives the score, not sanctions |
| Bybit exploiter (Feb 2025) | High | Medium (55) | false negative: no hack labels in production. Fixed by the FBI IC3 PSA pack (51 TraderTraitor addresses) |
| Euler exploiter (2023, funds later returned) | Medium–High | Medium (55) | acceptable |
| Binance hot wallet (Ethereum) | Low | Medium (55) | false positive from the behaviour floor |
| Binance TRON hot wallet | Low | Medium (40) | false positive from the behaviour floor |
| Binance BTC cold wallet | Low | Medium (40) | false positive from the behaviour floor |
| Bitfinex cold wallet | Low | Medium (55) | false positive from the behaviour floor |
| vitalik.eth | Low | Medium (40) | false positive: busy private wallets trigger two or three indicators |

Changes in risk-0.3:
- Service wallets: the behaviour factor is not scored.
- The behaviour floor needs a layering pattern or four or more indicators.
- Golden cases G16–G19 pin both changes, and confirm that exchange wallets still reach High on direct sanctioned exposure.

After deploying risk-0.3, the same addresses were scored again on production on 2026-12-12, together with one FBI-listed Bybit address:

| Address | risk-0.3 result |
|---|---|
| Ronin exploiter / Lazarus | Critical (90) |
| Garantex | Critical (90) |
| Tornado Cash router | High (75) |
| FBI-listed Bybit address | High (75) |
| Bybit exploiter (unlabelled) | Medium (55) |
| Euler exploiter | Medium (55) |
| Binance hot wallet (Ethereum) | Low (3) |
| Bitfinex cold wallet | Low (3) |
| vitalik.eth | Low (9) |
| Binance TRON hot wallet | Low (3) |
| Binance BTC cold wallet | Low (3) |

All 11 addresses fall within their expected bands. The Bybit exploiter is not on the FBI list and carries no label, so it stays Medium. Its counterparties lead to High-labelled addresses.

## Regression characterization
The synthetic scoring contract fixtures are documented in [Risk calibration case register](RISK_CALIBRATION_CASES.md) and tested in `backend/tests/test_risk_calibration_cases.py`. They are not real-world labels and do not validate predictive performance or justify weight changes.

## Before production use
Test known examples, review false positives and negatives, test indirect exposure, missing data and stale labels, record results in TEST_RESULTS.md and version any change to weights here.

## Wallets frozen by Tether or Circle (2026-12-25, risk-0.5 → risk-0.6)
Decision of the owner. The issuers write every freeze into the events of their own contracts, so the fact, its date and its transaction can be checked. What a freeze means is less certain: it is a decision
of the issuer, often after a request of an authority, it is no court finding, and about one in ten freezes by Tether on TRON was lifted again (1,024 of 9,792). A wallet that was released is not counted.
- The wallet itself is frozen → at least 60 (High).
- It dealt with a frozen wallet → 30 of 100 in the exposure factor, no minimum. In the measurement of the same day 68 of 240 wallets that were frozen later had done so before, and 1 of 240 ordinary ones.
- One transaction with a frozen wallet → 30 (Medium).
- Screening: a frozen wallet is "High-Risk Exposure" with the reason in words, not "Verified Illicit Attribution"; dealing with one is "Suspicious / Under Review".

## Indirect exposure bounded by its path (2027-01-02, risk-0.6 → risk-0.7)
Before, the share was the amount of the last step: when a wallet on the way sent its own large sum to a flagged address, the whole sum counted for someone who had paid it very little. Now each step counts only the
transfers that fit between the first possible arrival and the last possible departure, and the smallest step is the share. So the factor can only become lower than before, never higher.
- A flagged wallet that is connected without a possible chain of payments (both only dealt with the same third wallet, or one transfer leaves before the one before it arrived) is listed as "Connection only". It is no exposure and gets no score.
- The same rule applies to address screening with two hops (screening-0.2). The connection is named among the data gaps.
- Direct exposure, labels, sanctions and every minimum are unchanged. This is a rule of time and amounts, not a measurement against real cases.
