# Public Reference Capability Matrix

**Review date:** 2026-12-04  
**Purpose:** Translate publicly documented blockchain analytics workflows into independent AMLPro requirements. This is not a claim of parity with any vendor.

## Status definitions

- **Implemented — needs live verification:** source code and tests are documented; representative live cases still required.
- **Partial:** some capability exists but important data or workflow limitations remain.
- **Gap:** not evidenced in the current repository baseline.
- **Research required:** public documentation and permitted data sources must be reviewed before design.

## Capability matrix

| Capability | AMLPro baseline | Next acceptance evidence |
|---|---|---|
| Wallet/address investigation | Implemented — needs live verification | Repeatable BTC, ETH, TRON cases with source and pagination evidence |
| Transaction investigation | Implemented | Known tx fixtures plus live transaction comparisons |
| Forward/backward/multi-hop tracing | Implemented, 1–5 hops in project status | Deterministic path tests, bounded query budgets and partial-data warnings |
| Interactive fund-flow graph | Implemented | Browser regression suite for expand, collapse, filters, timeline, save/import/export |
| Transaction hash as investigation entry | Implemented per project status | Verify each supported network and unsupported-hash errors |
| Token/amount/date/direction filters | Implemented per project status | Boundary tests, decimals and timezone correctness |
| Entity/address labels | Implemented with provenance workflow; large proprietary label coverage absent | Source, confidence, reviewer, valid-from/to and version history |
| Sanctions address screening | OFAC structured-address ingestion implemented; broader list coverage limited | Ingestion freshness, exact match, network ambiguity and insufficient-data tests |
| Explainable wallet risk | Implemented but provisional | Labelled holdout, calibration, false-positive analysis and model governance |
| Behavioural typology indicators | Rule-based indicators implemented | Each rule documented with evidence, limitations and regression fixtures |
| Cross-chain bridge tracing | Partial; requires documented bridge contract evidence | Per-bridge mapping, token mapping, source/destination tx linkage and negative tests |
| Address clustering | Gap / not established in current status | Separate UTXO heuristic design; confidence and false-link controls |
| Monitoring and alerts | Polling implemented, not real-time | Missed-event tests, lag/coverage display and retry/backoff evidence |
| Shared investigations | Implemented | Access expiry, revoke, password lockout, watermark and audit tests |
| Cases and evidence | Implemented | End-to-end report reproducibility and evidence hash verification |
| Wallet history export | Implemented | Export completeness flags and per-network pagination tests |
| USD valuation | Gap | Licensed price source, historical price timestamp and stale-price handling |
| NFT/DeFi portfolio analytics | Not established | Define scope and data-provider requirements before implementation |
| AI narrative assistant | Optional/not started as an AI feature; current assistant is rule-based | Evidence-grounded summaries with human approval, privacy and no hallucinated facts |
| Large-scale entity attribution | Gap | Licence-reviewed public tagpacks, provenance and update process |

## Public reference categories to study

1. Multi-hop flow analysis and graph interaction.
2. Entity labels, risk indicators and attribution confidence.
3. Cross-chain bridge movement and token mapping.
4. Investigation sharing, cases, notes and evidence exports.
5. Alerting, monitoring and historical transaction coverage.

## Clean-room implementation rules

- Use public documentation, public product pages and lawfully accessible public workflows.
- Implement AMLPro's own data model, algorithms and interface.
- Review open-source licenses before reuse or adaptation.
- Do not copy proprietary source code, private API schemas, protected datasets or non-public design assets.
- Do not bypass authentication, rate limits or access controls.
- Every attribution and risk statement must be traceable to a source or clearly marked as a heuristic.
