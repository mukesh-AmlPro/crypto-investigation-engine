# Blueprint v2: how the owner's proposal was turned into roadmap items

Source: the owner's AMLPro improvement proposal, shared on 2026-12-12. It contained a website audit, an eight-product feature blueprint, OSINT ideas and an engineering plan. Every suggestion was checked against the current code. Each one then went into one of three groups.

## 1. Added to the roadmap (67 items, wave "v2")

Each item sits in the section of the product it improves (S1–S12; research and knowledge work in the new S13) and carries a priority (P0–P3). Its starting status reflects what already exists in code. Partly built work is IN PROGRESS, with the existing evidence named; new work is NOT STARTED. `ROADMAP.md` shows v1 and v2 progress, and the stage, for every section.

The P0 items, which make the biggest difference for compliance officers, should be built first:

- S2.7 per-network capability matrix · S2.8 source-health centre · S2.9 OFAC last-sync time · S2.11 accuracy test set
- S3.7 path to target · S3.8 direct/indirect exposure · S3.11 evidence on every graph edge
- S4.6 three views per transaction
- S6.7 notification bell · S6.8 monitoring health centre
- S7.8 sanctions match quality and review state · S7.10 false-positive / disposition workflow · S7.13 attribution correction centre
- S8.6 evidence ledger · S8.8 decision log
- S9.6 evidence-cited explanations
- S12.7 public claim accuracy · S12.8 methodology and data-source pages

## How much better will AMLPro be?

There is no honest "x times better" figure without real users, so AMLPro uses a measurable proxy: how much of the
full roadmap (v1 + v2 + deferred items) is delivered, weighted by how much a compliance officer or crypto analyst
depends on each capability (P0 = 3, P1 = 2, P2/P3 = 1, v1 and deferred items = 2). Each item counts at its status
weight (IN PROGRESS = 30%). Recompute with the snippet below whenever statuses change.

| Point in time | Weighted coverage |
|---|---|
| Today (2026-12-12) | about **58%** |
| After the v2 P0 items | about **71%** |
| After all v2 items | about **96%** (the rest is deferred legal work) |

So v2 adds about **38 points, roughly 1.7 times today's coverage**. The largest gains are in trust (evidence
ledger, dispositions, correction centre, capability matrix) and analyst speed (exposure split, three
transaction views, cited explanations). This is a planning estimate; S11.6 will replace it with measured
usefulness metrics once investigators use the product.

```python
import json
d = json.load(open("docs/roadmap/roadmap.json")); w = d["status_weights"]; W = {"P0": 3, "P1": 2, "P2": 1, "P3": 1}
items = [i for s in d["sections"] for i in s["items"]]; wt = lambda i: W.get(i.get("priority"), 2)
total = sum(map(wt, items)) + 2 * len(d["deferred"])
print(round(100 * sum(wt(i) * w[i["status"]] / 100 for i in items) / total), "% delivered")
```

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
