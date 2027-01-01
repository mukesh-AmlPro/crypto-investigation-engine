# Launch readiness and the four completion metrics

Generated from the tracker of 2027-01-01 by `scripts/requirements_trace.py`. Do not edit by hand.

**Launch-ready: NO.** AMLPro is not declared launch-ready until every critical gate below passes.

| Metric | Value | Numerator / denominator | Definition |
|---|---|---|---|
| Canonical roadmap completion | 86.85% | weighted over 213 parents | Tracker weighted parent score: ACCEPTED 100, TESTING 80, CODE COMPLETE 60, IN PROGRESS 30, others 0, over every parent. |
| Granular feature coverage | 82.2% | 157 / 191 requirements | Requirements from the 31 Dec 2026 roadmap PDF that are accepted or implemented but unverified, over all requirements except duplicates, deferred and not applicable ones. |
| Production acceptance | 38.13% | 212 / 556 entries (parents only: 53.52%) | Tracker entries (parents and subtasks) ACCEPTED after CI and a dated production check with real data. |
| Commercial launch readiness | 13.33% | 2 / 15 critical gates | Critical security, legal, licensing, production and operational gates passed. Launch-ready only when all pass. |

## History and denominators

Baseline 2026-12-31: canonical 69.3% over 213 parents, 554 task IDs. Now: 86.85% over 213 parents, 556 task IDs. The canonical denominator stays 213 parents. Task IDs went from 554 to 556 because genuine gaps found in this audit became subtasks; subtasks never enter the canonical score.

## Critical launch gates

| Gate | Passed | State now | Evidence needed |
|---|---|---|---|
| LG-01 External security review | **no** | S1.9 is DEFERRED | An independent reviewer's report with findings closed or accepted by the owner. |
| LG-02 Lawyer review of legal text | **no** | S12.4 is DEFERRED | Written legal review; AMLPRO_LEGAL_APPROVED=true set by the owner. |
| LG-03 Operator identity and grievance officer published | **no** | S12.5 is DEFERRED; S12.12 is IN PROGRESS | Registered operator details live on production. |
| LG-04 Dependency, SBOM and licence gate | **no** | S1.15 is IN PROGRESS | A person's licence review of the SBOM findings. |
| LG-05 Data permissions for every published label source | **no** | S13.7 is IN PROGRESS; S13.12 is IN PROGRESS | Written permission or licence per dataset in the register. |
| LG-06 Price data licence | **no** | S2.15 is CODE COMPLETE | Written permission from the price provider, or a source whose terms allow use in a paid product. |
| LG-07 Public service legal and capacity gate | **no** | S12.16 is IN PROGRESS | Terms, privacy, fair use, notices and capacity accepted. |
| LG-08 Privacy minimisation, redaction and deletion | **no** | S1.14 is TESTING | Production check on an invented case. |
| LG-09 Security disclosure and AI boundaries | **no** | S1.17 is TESTING | One check with a real free model before AI is switched on. |
| LG-10 Accessibility, performance and browser quality | **no** | S12.20 is IN PROGRESS | Screen-reader pass, real phone, Safari. |
| LG-11 Independent accuracy benchmark | **no** | S13.8 is IN PROGRESS; S2.11 is TESTING | Held-out real trace set with independent review. |
| LG-12 Risk model calibration and owner decision record | **no** | S7.23 is IN PROGRESS | Calibration on real labelled cases and a signed decision record. |
| LG-13 Core security controls | yes | S1.1 is ACCEPTED; S1.4 is ACCEPTED; S1.5 is ACCEPTED; S1.6 is ACCEPTED; S1.7 is ACCEPTED | MFA, RBAC and tenant isolation, secrets, branch protection, backup and restore drill. |
| LG-14 All eight tools production-accepted | **no** | S3: 15 of 22 parents ACCEPTED; S4: 10 of 15 parents ACCEPTED; S5: 9 of 12 parents ACCEPTED; S6: 7 of 19 parents ACCEPTED; S7: 12 of 23 parents ACCEPTED; S8: 10 of 20 parents ACCEPTED; S9: 9 of 14 parents ACCEPTED; S10: … | Every parent of the eight tool sections ACCEPTED, or owner-deferred with a reason. |
| LG-15 No person or PEP screening enabled | yes | S10.3 is DEFERRED | S10.3 stays deferred until lawful review. |

## Founder checklist (PDF §51)

- [ ] Can I find the wallet?
- [ ] Can I see which records were actually read?
- [ ] Can I explain every arrow and risk?
- [ ] Do unknowns stay unknown?
- [ ] Can I reproduce the report and share it securely?

If any answer is no, do not offer the professional investigation service yet.
