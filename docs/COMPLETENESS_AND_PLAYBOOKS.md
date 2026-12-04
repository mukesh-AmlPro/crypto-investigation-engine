# Incomplete investigation detection and playbooks

## Investigation gaps (master prompt §22) — methodology `completeness-0.1`
Every trace (**Auto trace**) now returns `completeness`: a list of gaps. Each gap has the addresses involved and a suggested next step. AMLPro **does not compute a completeness percentage**, because no validated methodology exists for one. An empty list only means none of these checks found a gap.

| Gap | When it is reported |
|---|---|
| `missing_source` | Forward-only trace: where the funds came from is not examined |
| `missing_destination` | Backward-only trace |
| `unresolved_intermediate` | Wallets inside the hop limit not expanded (address limit) or not retrievable |
| `insufficient_trace_depth` | Unlabelled wallets at the final hop (below 5 hops) |
| `unresolved_bridge` | Bridge-labelled address in the trace (follow with Cross-chain correlation) |
| `missing_approval_investigation` | EVM trace with token movements (AMLPro does not yet analyse approvals) |
| `incomplete_attribution` | Flagged wallets whose labels are only unverified / heuristic / community / user notes |
| `provider_history_limitations` | Expanded wallets where only the recent page was used, or the source reported incomplete history |
| `indexing_gaps` | History requests failed during the trace |
| `missing_transaction_evidence` | Exposures found: record them as case evidence |
| `sanctions_dataset` | No sanctions dataset loaded |

## Playbooks (master prompt §24)
**Workspace → Playbooks** holds 10 guides:
- approval phishing
- rug pull
- exchange hack
- bridge laundering
- mixer exposure
- dust and zero-transfer scams
- ransomware
- scam networks
- stolen funds
- suspicious exchange withdrawals

Each guide has an objective, required information, a workflow mapped to AMLPro tools, an evidence checklist, known limitations and a final findings section.

**Add checklist to case** stores the playbook as an attributed case note and records a `playbook_added` case event in the audit trail. The case's normal access rules apply: Investigators can only use cases they own or are assigned, and closed cases are refused.

API:
- `GET /api/v1/intel/playbooks`
- `GET /api/v1/intel/playbooks/{id}`
- `POST /api/v1/intel/playbooks/{id}/cases/{case_id}`
