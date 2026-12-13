# AMLPro Expanded V2 — Future Crypto Crime Feature Coverage

**Canonical source:** [roadmap.json](roadmap.json) · **Live human-readable tracker:** [ROADMAP.md](../../ROADMAP.md#individual-feature-tracker) · **Branch:** `docs/expanded-v2-crime-prevention-2029`

This is a **coverage crosswalk**, not 100 new parent modules and not proof of code completion. The 60 future-crime proposals and 40 additional proposals from the December 2026 product research are each assigned exactly one primary existing granular ID. Shared dependencies remain in their existing parent sections. These rows are **not additional weighted work packages**. Actual status, PR, evidence and % must come from the canonical JSON and generated tracker; this research file must not be used to invent progress.

**Guardrails:** V2 only; eight existing product tools; 13 sections; zero additional spend; no paid APIs or fallbacks; no new repo; legal commercial data use; bounded computing; no automated custody, signing, enforcement, freeze, fund-recovery guarantees, personal-identity profiling or proprietary code duplication; no merge/deploy without owner authorisation.

**Feasibility key:** H = high feasibility using existing/local implementation and permitted data; C = conditional on network completeness, public feed, licence, performance or compute; R = research/prototype only. These are planning judgements, not verified delivery or licence approvals.

## A. 60 future-crime enhancements

| # | Proposed capability | Canonical feature ID | Parent section | Priority | Feasibility | Recorded status |
|---:|---|---|---|---|---|---|
| 1 | L1/L2 settlement evidence linking | [`S3.17.01`](../../ROADMAP.md#individual-feature-tracker) | S3 | P1 | C | NOT STARTED |
| 2 | Bridge message-ID verification | [`S3.17.02`](../../ROADMAP.md#individual-feature-tracker) | S3 | P1 | C | NOT STARTED |
| 3 | Multi-victim campaign graph | [`S3.10.01`](../../ROADMAP.md#individual-feature-tracker) | S3 | P1 | H | NOT STARTED |
| 4 | Path confidence propagation | [`S3.11.02`](../../ROADMAP.md#individual-feature-tracker) | S3 | P1 | H | NOT STARTED |
| 5 | Alternative fund-flow hypotheses | [`S3.13.01`](../../ROADMAP.md#individual-feature-tracker) | S3 | P1 | H | NOT STARTED |
| 6 | Time-aware wallet relationships | [`S3.18.01`](../../ROADMAP.md#individual-feature-tracker) | S3 | P1 | H | NOT STARTED |
| 7 | Cross-chain asset identity resolution | [`S3.17.03`](../../ROADMAP.md#individual-feature-tracker) | S3 | P1 | C | NOT STARTED |
| 8 | Offline graph workspace | [`S3.19.04`](../../ROADMAP.md#individual-feature-tracker) | S3 | P1 | H | NOT STARTED |
| 9 | EIP-7702 delegation history | [`S4.13.01`](../../ROADMAP.md#individual-feature-tracker) | S4 | P0 | H | NOT STARTED |
| 10 | ERC-4337 UserOperation analysis | [`S4.13.02`](../../ROADMAP.md#individual-feature-tracker) | S4 | P1 | C | NOT STARTED |
| 11 | Bundler, paymaster and beneficiary separation | [`S4.13.03`](../../ROADMAP.md#individual-feature-tracker) | S4 | P1 | C | NOT STARTED |
| 12 | EIP-712 signing intent decoding | [`S4.13.04`](../../ROADMAP.md#individual-feature-tracker) | S4 | P0 | H | NOT STARTED |
| 13 | Permit and Permit2 approval risk | [`S4.12.01`](../../ROADMAP.md#individual-feature-tracker) | S4 | P0 | H | NOT STARTED |
| 14 | Expected versus simulated balance changes | [`S4.12.02`](../../ROADMAP.md#individual-feature-tracker) | S4 | P1 | C | NOT STARTED |
| 15 | Hidden permission-change warnings | [`S4.12.03`](../../ROADMAP.md#individual-feature-tracker) | S4 | P0 | H | NOT STARTED |
| 16 | Transaction intent mismatch detector | [`S4.12.04`](../../ROADMAP.md#individual-feature-tracker) | S4 | P0 | C | NOT STARTED |
| 17 | Oracle price divergence detector | [`S5.11.01`](../../ROADMAP.md#individual-feature-tracker) | S5 | P1 | C | NOT STARTED |
| 18 | Protocol dependency graph | [`S5.8.01`](../../ROADMAP.md#individual-feature-tracker) | S5 | P1 | H | NOT STARTED |
| 19 | Protocol contagion indicators | [`S5.8.02`](../../ROADMAP.md#individual-feature-tracker) | S5 | P2 | R | NOT STARTED |
| 20 | Stablecoin peg and supply anomaly analysis | [`S5.11.02`](../../ROADMAP.md#individual-feature-tracker) | S5 | P1 | C | NOT STARTED |
| 21 | Governance voting concentration | [`S5.12.05`](../../ROADMAP.md#individual-feature-tracker) | S5 | P1 | H | NOT STARTED |
| 22 | Multisig threshold-change alerts | [`S5.12.07`](../../ROADMAP.md#individual-feature-tracker) | S5 | P1 | H | NOT STARTED |
| 23 | Bridge reserve reconciliation | [`S5.11.03`](../../ROADMAP.md#individual-feature-tracker) | S5 | P1 | C | NOT STARTED |
| 24 | Protocol security invariant testing | [`S5.11.04`](../../ROADMAP.md#individual-feature-tracker) | S5 | P1 | C | NOT STARTED |
| 25 | Supported pre-confirmation monitoring | [`S6.13.01`](../../ROADMAP.md#individual-feature-tracker) | S6 | P2 | C | NOT STARTED |
| 26 | Smart-account delegation alerts | [`S6.13.02`](../../ROADMAP.md#individual-feature-tracker) | S6 | P1 | C | NOT STARTED |
| 27 | Governance proposal risk alerts | [`S6.13.03`](../../ROADMAP.md#individual-feature-tracker) | S6 | P1 | H | NOT STARTED |
| 28 | Contract privilege-change correlation | [`S6.14.07`](../../ROADMAP.md#individual-feature-tracker) | S6 | P1 | H | NOT STARTED |
| 29 | Multi-wallet coordinated activity alerts | [`S6.14.08`](../../ROADMAP.md#individual-feature-tracker) | S6 | P1 | C | NOT STARTED |
| 30 | Threat intelligence freshness monitoring | [`S6.17.01`](../../ROADMAP.md#individual-feature-tracker) | S6 | P0 | H | NOT STARTED |
| 31 | Campaign-level alert deduplication | [`S6.17.02`](../../ROADMAP.md#individual-feature-tracker) | S6 | P1 | H | NOT STARTED |
| 32 | Early-warning lead-time measurement | [`S6.17.03`](../../ROADMAP.md#individual-feature-tracker) | S6 | P0 | H | NOT STARTED |
| 33 | Stablecoin-specific risk profiles | [`S7.15.05`](../../ROADMAP.md#individual-feature-tracker) | S7 | P0 | H | NOT STARTED |
| 34 | P2P behavioural risk indicators | [`S7.15.06`](../../ROADMAP.md#individual-feature-tracker) | S7 | P1 | C | NOT STARTED |
| 35 | Campaign Financial Crime DNA | [`S7.15.07`](../../ROADMAP.md#individual-feature-tracker) | S7 | P1 | H | NOT STARTED |
| 36 | New-wallet uncertainty model | [`S7.15.08`](../../ROADMAP.md#individual-feature-tracker) | S7 | P0 | H | NOT STARTED |
| 37 | Token impersonation detector | [`S7.20.01`](../../ROADMAP.md#individual-feature-tracker) | S7 | P0 | H | NOT STARTED |
| 38 | Recipient address-poisoning safety | [`S7.20.02`](../../ROADMAP.md#individual-feature-tracker) | S7 | P0 | H | NOT STARTED |
| 39 | Risk concept-drift monitoring | [`S7.18.01`](../../ROADMAP.md#individual-feature-tracker) | S7 | P1 | H | NOT STARTED |
| 40 | Independent sanctions and behaviour reconciliation | [`S7.8.01`](../../ROADMAP.md#individual-feature-tracker) | S7 | P0 | H | NOT STARTED |
| 41 | Media provenance metadata | [`S8.20.03`](../../ROADMAP.md#individual-feature-tracker) | S8 | P1 | H | NOT STARTED |
| 42 | Deepfake evidence uncertainty assessment | [`S8.20.04`](../../ROADMAP.md#individual-feature-tracker) | S8 | P2 | R | NOT STARTED |
| 43 | Offline forensic case bundles | [`S8.16.01`](../../ROADMAP.md#individual-feature-tracker) | S8 | P1 | H | NOT STARTED |
| 44 | Independent report reproduction package | [`S8.13.01`](../../ROADMAP.md#individual-feature-tracker) | S8 | P0 | H | NOT STARTED |
| 45 | Multi-victim campaign case linking | [`S8.11.01`](../../ROADMAP.md#individual-feature-tracker) | S8 | P1 | H | NOT STARTED |
| 46 | Evidence tampering and manifest verification | [`S8.14.01`](../../ROADMAP.md#individual-feature-tracker) | S8 | P0 | H | NOT STARTED |
| 47 | Emergency incident-response checklist | [`S8.15.01`](../../ROADMAP.md#individual-feature-tracker) | S8 | P0 | H | NOT STARTED |
| 48 | Local deterministic investigation agents | [`S9.10.01`](../../ROADMAP.md#individual-feature-tracker) | S9 | P1 | H | NOT STARTED |
| 49 | Evidence contradiction checker | [`S9.11.01`](../../ROADMAP.md#individual-feature-tracker) | S9 | P1 | H | NOT STARTED |
| 50 | Independent hypothesis reviewer | [`S9.11.02`](../../ROADMAP.md#individual-feature-tracker) | S9 | P1 | H | NOT STARTED |
| 51 | Imported intelligence prompt-injection safeguards | [`S9.13.01`](../../ROADMAP.md#individual-feature-tracker) | S9 | P0 | H | NOT STARTED |
| 52 | AI false-attribution detection | [`S9.13.02`](../../ROADMAP.md#individual-feature-tracker) | S9 | P1 | C | NOT STARTED |
| 53 | Investigation uncertainty explanations | [`S9.13.03`](../../ROADMAP.md#individual-feature-tracker) | S9 | P0 | H | NOT STARTED |
| 54 | Analyst feedback-based rule improvement | [`S9.13.04`](../../ROADMAP.md#individual-feature-tracker) | S9 | P1 | H | NOT STARTED |
| 55 | Passive infrastructure vulnerability intelligence | [`S10.15.04`](../../ROADMAP.md#individual-feature-tracker) | S10 | P1 | H | NOT STARTED |
| 56 | Scam certificate relationship graph | [`S10.15.05`](../../ROADMAP.md#individual-feature-tracker) | S10 | P1 | H | NOT STARTED |
| 57 | Public dependency vulnerability correlation | [`S10.15.06`](../../ROADMAP.md#individual-feature-tracker) | S10 | P1 | H | NOT STARTED |
| 58 | Campaign infrastructure timeline | [`S10.11.02`](../../ROADMAP.md#individual-feature-tracker) | S10 | P1 | C | NOT STARTED |
| 59 | Public fraud-as-a-service indicator correlation | [`S10.11.03`](../../ROADMAP.md#individual-feature-tracker) | S10 | P1 | C | NOT STARTED |
| 60 | Threat intelligence poisoning and source reliability | [`S10.12.01`](../../ROADMAP.md#individual-feature-tracker) | S10 | P0 | H | NOT STARTED |

## B. 40 additional engineering and forensic controls

| # | Proposed capability | Canonical feature ID | Parent section | Priority | Feasibility | Recorded status |
|---:|---|---|---|---|---|---|
| 1 | Suspicious account activity detection | [`S1.13.01`](../../ROADMAP.md#individual-feature-tracker) | S1 | P0 | H | NOT STARTED |
| 2 | Evidence access expiry/revocation verification | [`S1.12.04`](../../ROADMAP.md#individual-feature-tracker) | S1 | P0 | H | NOT STARTED |
| 3 | Cryptographic agility | [`S1.17.01`](../../ROADMAP.md#individual-feature-tracker) | S1 | P2 | R | NOT STARTED |
| 4 | Sensitive information detection before export | [`S1.14.01`](../../ROADMAP.md#individual-feature-tracker) | S1 | P0 | H | NOT STARTED |
| 5 | Independent provider disagreement | [`S2.16.01`](../../ROADMAP.md#individual-feature-tracker) | S2 | P0 | H | NOT STARTED |
| 6 | Cross-network address/checksum validation | [`S2.7.01`](../../ROADMAP.md#individual-feature-tracker) | S2 | P0 | H | NOT STARTED |
| 7 | Historical data completeness calculator | [`S2.16.02`](../../ROADMAP.md#individual-feature-tracker) | S2 | P0 | H | NOT STARTED |
| 8 | Token decimal/denomination anomalies | [`S2.16.03`](../../ROADMAP.md#individual-feature-tracker) | S2 | P0 | H | NOT STARTED |
| 9 | Alternative fund attribution models | [`S3.15.01`](../../ROADMAP.md#individual-feature-tracker) | S3 | P1 | H | NOT STARTED |
| 10 | Investigation dead-end classifier | [`S3.15.02`](../../ROADMAP.md#individual-feature-tracker) | S3 | P0 | H | NOT STARTED |
| 11 | Consolidated multichain portfolio investigation | [`S4.14.01`](../../ROADMAP.md#individual-feature-tracker) | S4 | P1 | C | NOT STARTED |
| 12 | Privacy-enhanced transaction visibility assessment | [`S3.15.03`](../../ROADMAP.md#individual-feature-tracker) | S3 | P1 | H | NOT STARTED |
| 13 | Transaction replacement/cancellation history | [`S4.10.01`](../../ROADMAP.md#individual-feature-tracker) | S4 | P1 | C | NOT STARTED |
| 14 | Contract bytecode fingerprint comparison | [`S4.14.02`](../../ROADMAP.md#individual-feature-tracker) | S4 | P1 | H | NOT STARTED |
| 15 | Human-readable transaction receipt | [`S4.6.01`](../../ROADMAP.md#individual-feature-tracker) | S4 | P0 | H | NOT STARTED |
| 16 | Tokenised real-world asset intelligence | [`S5.10.01`](../../ROADMAP.md#individual-feature-tracker) | S5 | P1 | C | NOT STARTED |
| 17 | Restaking/liquid staking exposure | [`S5.10.02`](../../ROADMAP.md#individual-feature-tracker) | S5 | P2 | C | NOT STARTED |
| 18 | Token vesting/unlock analysis | [`S5.10.03`](../../ROADMAP.md#individual-feature-tracker) | S5 | P1 | H | NOT STARTED |
| 19 | Stablecoin issuer control-event history | [`S5.10.04`](../../ROADMAP.md#individual-feature-tracker) | S5 | P1 | H | NOT STARTED |
| 20 | Alert acknowledgement/escalation | [`S6.18.01`](../../ROADMAP.md#individual-feature-tracker) | S6 | P0 | H | NOT STARTED |
| 21 | Monitoring outage impact assessment | [`S6.8.01`](../../ROADMAP.md#individual-feature-tracker) | S6 | P0 | H | NOT STARTED |
| 22 | Incident-specific temporary monitoring | [`S6.15.01`](../../ROADMAP.md#individual-feature-tracker) | S6 | P1 | H | NOT STARTED |
| 23 | Risk-score sensitivity analysis | [`S7.18.02`](../../ROADMAP.md#individual-feature-tracker) | S7 | P1 | H | NOT STARTED |
| 24 | Historical point-in-time sanctions assessment | [`S7.19.02`](../../ROADMAP.md#individual-feature-tracker) | S7 | P0 | C | NOT STARTED |
| 25 | Entity attribution dispute and appeal tracking | [`S7.13.01`](../../ROADMAP.md#individual-feature-tracker) | S7 | P0 | H | NOT STARTED |
| 26 | Risk assessment expiry/validity indicators | [`S7.19.03`](../../ROADMAP.md#individual-feature-tracker) | S7 | P0 | H | NOT STARTED |
| 27 | Investigation report comparison | [`S8.19.11`](../../ROADMAP.md#individual-feature-tracker) | S8 | P1 | H | NOT STARTED |
| 28 | Evidence redaction preview | [`S8.17.05`](../../ROADMAP.md#individual-feature-tracker) | S8 | P0 | H | NOT STARTED |
| 29 | Investigation scope and engagement record | [`S8.19.12`](../../ROADMAP.md#individual-feature-tracker) | S8 | P1 | H | NOT STARTED |
| 30 | Confirmed/estimated/unknown loss reconciliation | [`S8.19.13`](../../ROADMAP.md#individual-feature-tracker) | S8 | P0 | H | NOT STARTED |
| 31 | Investigation query cost estimator | [`S9.5.01`](../../ROADMAP.md#individual-feature-tracker) | S9 | P0 | H | NOT STARTED |
| 32 | Analyst-approved reusable playbooks | [`S9.14.05`](../../ROADMAP.md#individual-feature-tracker) | S9 | P1 | H | NOT STARTED |
| 33 | AI abstention on insufficient evidence | [`S9.14.06`](../../ROADMAP.md#individual-feature-tracker) | S9 | P0 | H | NOT STARTED |
| 34 | Public scam advertising intelligence | [`S10.14.01`](../../ROADMAP.md#individual-feature-tracker) | S10 | P1 | C | NOT STARTED |
| 35 | Official advisory change detection | [`S10.14.02`](../../ROADMAP.md#individual-feature-tracker) | S10 | P1 | H | NOT STARTED |
| 36 | Public-source disappearance warning | [`S10.14.03`](../../ROADMAP.md#individual-feature-tracker) | S10 | P1 | C | NOT STARTED |
| 37 | Free-tier stress tests/admission control | [`S11.7.02`](../../ROADMAP.md#individual-feature-tracker) | S11 | P0 | H | NOT STARTED |
| 38 | Public platform status/incident history | [`S12.12.01`](../../ROADMAP.md#individual-feature-tracker) | S12 | P0 | H | NOT STARTED |
| 39 | API documentation and safe integration sandbox | [`S12.12.02`](../../ROADMAP.md#individual-feature-tracker) | S12 | P1 | H | NOT STARTED |
| 40 | Adversarial forensic benchmark suite | [`S13.8.03`](../../ROADMAP.md#individual-feature-tracker) | S13 | P0 | H | NOT STARTED |

## C. Five integrated product concepts (not standalone tools)

| Concept | Existing canonical owners | Constraint |
|---|---|---|
| Transaction Safety Passport | S4.12, S4.13, S7.20, S10.14 | Read-only warnings; user never signs or transfers through AMLPro |
| Crime Campaign Intelligence | S3.10, S3.18, S7.15, S10.11, S8.11 | Evidence-supported links, not identity assertions |
| Evidence Passport | S8.10, S8.13, S8.14, S8.16 | Hash-verifiable until signed reports are genuinely available |
| Local Intelligence Mode | S3.19, S8.16, S9.10, S1.15 | Local/offline only where supported; source-licence and data controls |
| Threat Evolution Engine | S6.16, S6.17, S7.18, S9.13, S13.8 | Measured drift, controlled fixtures, human-reviewed rules |

## D. Research and governance artifacts — reuse existing equivalents first

| Intended register or evidence | Owning tracking IDs | Rule |
|---|---|---|
| Emerging threats and new typology register | S13.9.01, S7.12, S7.17 | Date, sources, threat mechanics, false-positive caveats |
| Competitor feature and membership comparison | S13.10.01–03 | Publicly verified claims and dated pricing only |
| Academic research methods and reproducibility | S13.9.02, S13.7 | Record relevant papers, limitations, licence and sample code |
| OSS and data licence/redistribution permissions | S13.7.01, S1.15 | No commercial use without rights review |
| Feature gap crosswalk | S13.9.03 | One feature-to-owner mapping; avoid duplicate tasks |
| Per-feature acceptance and review | S12.16.02, S13.8 | Tested code, evidence, dependencies and owner gates |
| Accuracy and false-positive evidence | S11.6.01, S13.8.01–03 | Publish sample size and limitations |
| Capacity and free-service guardrails | S11.6.02, S11.7.02 | Hard admission and zero-spend policies |
| Security threat model | S1.15.01, S1.17 | Explicit misuse, injection and tenant isolation tests |
| Release-readiness evidence | S12.16.01 | Approval before main merge or production deployment |
| Source provenance and report reproducibility | S2.17, S8.13, S8.14 | Reproducible within supported chain/data coverage |
| Service status and incident-history display | S12.12.01, S6.8 | Never claim unverified uptime or real-time performance |

## E. Verification and implementation rule

1. Before implementation, inspect current code, linked PRs and CI at exact head; the item may exist in code despite a child still marked NOT STARTED.
2. Give each feature a testable positive, negative, incomplete-data and security/permission acceptance case where relevant.
3. Child progress is separate from parent scores and must not be double counted. Preserve all existing accepted V1 evidence.
4. Each future research feature needs provider coverage, source permissions, cost/compute quota and evidence-strength disclosures before production claims.
5. Do not treat this crosswalk as independent validation of competitors, regulation or the future threat forecast.
