# Blueprint v2: how the owner's proposal was turned into roadmap items

Source: the owner's AMLPro improvement proposal, shared on 2026-12-12. It contained a website audit, an eight-product feature blueprint, OSINT ideas and an engineering plan. Every suggestion was checked against the current code. Each one then went into one of three groups.

## 1. Added to the roadmap (61 items, wave "v2")

Each item sits in the section of the product it improves (S1–S12) and carries a priority (P0–P3). Its starting status reflects what already exists in code. Partly built work is IN PROGRESS, with the existing evidence named; new work is NOT STARTED. `ROADMAP.md` shows v1 and v2 progress, and the stage, for every section.

The P0 items, which make the biggest difference for compliance officers, should be built first:

- S2.7 per-network capability matrix · S2.8 source-health centre · S2.9 OFAC last-sync time · S2.11 accuracy test set
- S3.7 path to target · S3.8 direct/indirect exposure · S3.11 evidence on every graph edge
- S4.6 three views per transaction
- S6.7 notification bell · S6.8 monitoring health centre
- S7.8 sanctions match quality and review state · S7.10 false-positive / disposition workflow · S7.13 attribution correction centre
- S8.6 evidence ledger · S8.8 decision log
- S9.6 evidence-cited explanations
- S12.7 public claim accuracy · S12.8 methodology and data-source pages

## 2. Already done before v2 (no new item needed)

These are covered by accepted v1 items: multi-hop trace with gaps, the fund-flow canvas, cross-chain correlation, EVM clustering, call trace, state diff, simulation, explainable risk with a methodology version, custom rules, the case review workflow (pending_review and reviewer), tamper-evident audit, evidence vault retention with legal hold, MFA/RBAC, the evidence-grounded AI summary with prompt-injection tests, and the OSINT source registry.

## 3. Not adopted, and why

| Suggestion | Decision |
|---|---|
| Remove the "37 networks" number from the hero | Kept: every network has a live health check (S2.1). S2.7 adds per-capability depth so the number is backed by detail. |
| Change the brand palette to navy/teal | Not adopted: the owner approved the current amber design on 2026-12-12. Possible later as an owner decision. |
| Cytoscape.js / React / Neo4j / Kubernetes | Not needed: the existing canvas and SQLite meet current needs. Revisit only after measuring a real limit. |
| Person, email, phone and username OSINT | Stays deferred (S10.3) until the lawyer review. |
| "Crimes prevented" claims | Never made. Impact is measured as useful leads per investigation (S11.6). |

## Rules carried over from the proposal

- AMLPro gives leads and evidence. It never declares a person or a wallet criminal.
- A feature is ACCEPTED only after CI tests pass and it has been checked in production with real data.
- The website must never make a planned feature look live.
