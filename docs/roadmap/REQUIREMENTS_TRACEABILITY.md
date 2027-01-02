# Requirement-to-task traceability matrix

Generated from `docs/requirements/master_requirements.json` and `docs/roadmap/roadmap.json` (updated 2027-01-02) by `scripts/requirements_trace.py`. Do not edit by hand.

Source: AMLPro_Combined_Global_Intelligence_IOC_Roadmap_2026-12-31.pdf (53 pages, SHA-256 `dd2e32e898a1aef5…`), extracted 2027-01-01. 195 requirements: the 80-row improvement register (MR-001 to MR-080), the IOC supplement rows (IOC-…) and programme requirements (PL-…). Each keeps the PDF's own row ID inside its traceability ID.

This matrix changes no status. A requirement is implemented only through its mapped tasks' status or a recorded code check; documentation never counts as implementation.

## Classification rules

1. Not Applicable, Duplicate and Deferred are set by hand with a reason (assessment) and leave the denominator of granular feature coverage.
2. A hand assessment from a code check (Partial or Missing) overrides the mapped task status: the task may be finished while this finer requirement is not.
3. No mapped task: Missing.
4. Every mapped task ACCEPTED and requirement-specific production evidence recorded: Accepted.
5. Every mapped task ACCEPTED, TESTING or CODE COMPLETE: Implemented but Unverified (task acceptance alone does not prove this finer requirement).
6. Every mapped task NOT STARTED: Planned. Every mapped task owner-deferred or BLOCKED: Deferred.
7. Any other mix (IN PROGRESS, BLOCKED or NOT STARTED next to finished tasks): Partial.

## Summary

| Classification | Requirements |
|---|---|
| Accepted | 4 |
| Implemented but Unverified | 158 |
| Partial | 27 |
| Planned | 0 |
| Missing | 2 |
| Duplicate | 0 |
| Deferred | 3 |
| Not Applicable | 1 |

Granular feature coverage: **84.82%** (162 of 191 applicable); accepted with requirement-level production evidence: 2.09%.

## Matrix

### Improvement register · TRACE

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| MR-001 | P1 | **Auto trace**: Rank top relevant evidence paths; cap expansion and show missing hops. | Known-path fixture, manual path comparison. | S3.14 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-002 | P1 | **Cross-chain**: Expand verified bridge messages and asset continuity. | Known bridge pairs; no amount- only certainty. | S3.5 (ACCEPTED); S3.17 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-003 | P1 | **Clustering**: Show grouping method, confidence and counter-evidence. | Independent cluster holdout; reject shared custody. | S3.6 (ACCEPTED); S3.16 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-004 | P1 | **Attribution**: Compare FIFO/LIFO/proportional only where meaningful, reconcile totals. | No double count, no negative implied balances. | S3.15 (ACCEPTED); S3.22 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-005 | P1 | **Graph scale**: Progressive graph loading, search, saved views, responsive layout. | Measured large graph p95, no browser hang. | S3.19 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| MR-006 | P1 | **Victim view**: Identify shared destination and recoverable/unknown exposure. | Known multi-victim example, no fabricated ownership. | S3.10 (TESTING); S3.20 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-007 | P1 | **Exchange IDs**: Separate deposit candidate from verified service wallet. | Verify seed provenance and reject customer wallets. | S3.6 (ACCEPTED); S3.16 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-008 | P1 | **Replay**: Timeline with time-specific entity state and history gaps. | Replay identical snapshot and evidence digest. | S3.18 (ACCEPTED); S3.19 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-009 | P1 | **Alternatives**: Compare distinct time-ordered routes side by side. | Verify paths against known transactions. | S3.7 (TESTING); S3.13 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-010 | P1 | **Independent**: Cross-check independent providers check | Show disagreement and unavailable where available. evidence. | S3.21 (ACCEPTED) | **Accepted** | 2026-12-31 production: 3 trace transfers re-read from a second operator, 3 CONFIRMED (S3.21). Disagreement display was not exercised. | — |

### Improvement register · EXPLORER

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| MR-011 | P1 | **Wallet profile**: One profile for first funding, token balances, peers, labels, risk/history. | Compare with source for a known wallet. | S4.10 (TESTING); S4.14 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-012 | P1 | **Decoder**: Readable English/Hinglish and raw event details. | Complex tx summaries map to event evidence. | S4.2 (ACCEPTED); S4.6 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-013 | P1 | **Simulation**: Pre-sign loss/approval/permission preview and uncertainty. | Known safe/unsafe fixture; no signing. | S4.3 (ACCEPTED); S4.12 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-014 | P1 | **NFT**: Mint/transfer timeline, permitted pricing and sale context. | Batch mint, ID zero, same symbol tests. | S4.8 (ACCEPTED); S4.11 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-015 | P1 | **Contract history**: Proxy, diamond facets, admin and upgrade timeline. | Known contract version and privilege checks. | S4.7 (TESTING); S4.15 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-016 | P1 | **Comparison**: Compare behaviour, counterparties and common inputs. | Case-sensitive addresses and asset isolation. | S4.10 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| MR-017 | P1 | **Historical**: Balance at date with verified history balance | Compare snapshot with completeness. independent chain data. | S4.14 (ACCEPTED); S2.15 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-018 | P1 | **Token authenticity**: Flag confusing names and mismatched contracts. | Impostor token cannot inflate native asset total. | S4.11 (TESTING); S2.13 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-019 | P1 | **Smart accounts**: Bundler/paymaster/beneficiary relations by op hash. | Nested calls and missing op match tests. | S4.13 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| MR-020 | P1 | **Before/after**: Display actual balance/state/permission changes. | Compare with known execution diff. | S4.4 (ACCEPTED); S4.9 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |

### Improvement register · DEFI

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| MR-021 | P1 | **Multisig**: Historical owners, thresholds, signer changes and proposals. | Compare published Safe state; signer ≠ owner. | S5.3 (ACCEPTED); S5.12 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-022 | P1 | **Approvals**: Permission amount, spender and potential exposure. | Exact allowance, revocation and expired state tests. | S5.2 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-023 | P1 | **Protocol map**: Dependencies, contract versions and risk evidence. | Verified registry and dependency trace. | S5.4 (ACCEPTED); S5.8 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-024 | P1 | **Liquidity**: Explain unusual withdrawals with baseline. | Verified pool event plus justified alert. | S5.9 (ACCEPTED); S5.11 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-025 | P1 | **Stablecoins**: Depeg/supply/bridge anomaly with source time. | Known historical event; partial coverage disclosed. | S5.11 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-026 | P1 | **DAO**: Proposal, voting, queued operation, execution and payment. | Timelock state verified against contract. | S5.12 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| MR-027 | P1 | **Flash loan**: Borrow, intermediate routes and repayment narrative. | Compare real event order, no duplicate amount. | S5.6 (ACCEPTED) | **Accepted** | 2027-01-01 production: Aave V3 flash-loan tx 0xd53b200f… decoded as flash_loan, borrow, swap and repay in event order with attribution levels (S5.6). | — |
| MR-028 | P1 | **DeFi position**: Lending, collateral, borrow and liquidation exposure. | Supported protocol reconciliation. | S5.10 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| MR-029 | P1 | **Incident history**: Evidence-linked exploit context, recovery status. | Original source and allegation status. | S5.7 (ACCEPTED); S5.9 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-030 | P1 | **Treasury**: Concentration and unusual beneficiary change alerts. | Known DAO payout; reject normal rebalancing. | S5.12 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |

### Improvement register · MONITOR

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| MR-031 | P1 | **Real-time**: Per-network measured latency/health and freshness. | Measure block-to-alert p50/p95. | S6.5 (ACCEPTED); S6.12 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-032 | P1 | **Behaviour**: Multi-event deviations using bounded history. | Known anomalous and normal histories. | S6.14 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| MR-033 | P1 | **Prioritisation**: Rank amount, severity, evidence and urgency. | High severity not hidden or muted. | S6.9 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| MR-034 | P1 | **Dedup**: Group related campaign messages without losing records. | Duplicate and more-severe repeat tests. | S6.17 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| MR-035 | P1 | **Rescreen**: New labels/designations trigger relevant historical screening. | Updated list yields traceable alert. | S6.10 (TESTING); S6.11 (TESTING); S6.19 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| MR-036 | P1 | **Rule test**: Versioned historical backtest before activation. | Replay fixed evidence; record differences. | S6.16 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| MR-037 | P1 | **Feedback**: Measure confirmed/rejected alert dispositions. | False-positive delta and reviewer reason. | S6.16 (TESTING); S6.19 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| MR-038 | P1 | **Health**: Gap, retry, quota and last successful poll visibility. | Provider outage produces degraded state. | S6.8 (ACCEPTED); S6.15 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-039 | P1 | **Alert to case**: Draft case with related alert and evidence. | Permissions, dedup and case isolation. | S6.3 (ACCEPTED); S6.19 (TESTING); S8.1 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-040 | P1 | **Delivery**: Retry, acknowledge and track failed delivery. | Real authorised channel confirmation. | S6.18 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |

### Improvement register · RISK

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| MR-041 | P1 | **Wallet score**: Independently labelled cross-network calibration. | Held-out precision/recall and subgroup errors. | S7.4 (ACCEPTED); S7.18 (TESTING); S7.23 (IN PROGRESS) | **Partial** | Mapped task statuses: ACCEPTED, IN PROGRESS, TESTING. | required |
| MR-042 | P1 | **Tx score**: Explain transaction-specific vs wallet risk. | Same wallet, different transaction outcomes. | S7.23 (IN PROGRESS) | **Partial** | Mapped task statuses: IN PROGRESS. | required |
| MR-043 | P1 | **Exposure**: Trace value, distance and evidence strength. | No risk propagation on unsupported path. | S7.16 (TESTING); S3.8 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| MR-044 | P1 | **Historical risk**: As-of-date risk and label expiry. | Historical snapshot does not use future facts. | S7.11 (ACCEPTED); S7.19 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | required |
| MR-045 | P1 | **Explanation**: Factor weights, version and evidence. | Recalculate from displayed contributing facts. | S7.3 (ACCEPTED); S7.23 (IN PROGRESS) | **Partial** | Mapped task statuses: ACCEPTED, IN PROGRESS. | required |
| MR-046 | P1 | **Attribution**: Separate direct and inferred confidence. | Conflicts abstain or route for review. | S7.13 (TESTING); S7.14 (ACCEPTED); S7.22 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| MR-047 | P1 | **False positives**: Measure normal wallets by chain/category. | Comparable-recall FP reduction. | S7.10 (ACCEPTED); S7.18 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| MR-048 | P1 | **Rules by**: Controlled stricter risk settings for customer | Policy cannot weaken required permitted business types. protections. | S7.5 (ACCEPTED); S7.21 (TESTING); S11.5 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| MR-049 | P1 | **Source conflict**: Show both conflicting sources and dates. | Contradiction fixture, review outcome. | S7.14 (ACCEPTED) | **Accepted** | 2026-12-31 production: 0x098b716b… shown as CATEGORY_DIVERGENCE_REVIEW with all 8 sources side by side (S7.14). | required |
| MR-050 | P1 | **Governance**: Compare candidate model with running version. | Signed-off independent benchmark and rollback. | S7.23 (IN PROGRESS); S13.8 (IN PROGRESS) | **Partial** | Mapped task statuses: IN PROGRESS. | required |

### Improvement register · CASES

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| MR-051 | P1 | **Case lifecycle**: Intake, assignment, deadlines, review, disposition. | Case moves through authorised lifecycle. | S8.1 (ACCEPTED); S8.17 (TESTING); S8.19 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-052 | P1 | **Evidence**: Source, original record, hash, capture time, chain of custody. | Reverify evidence and access audit. | S8.6 (ACCEPTED); S8.12 (ACCEPTED); S8.13 (ACCEPTED); S8.14 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-053 | P1 | **Timeline**: On-chain and off-chain events plus analyst decisions. | Stable event order and time zones. | S8.7 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-054 | P1 | **Cross-case**: Common wallet, domain and incident links. | Cross-tenant data never mixed. | S8.11 (ACCEPTED); S10.15 (IN PROGRESS) | **Partial** | Mapped task statuses: ACCEPTED, IN PROGRESS. | — |
| MR-055 | P1 | **STR/SAR draft**: Editable, jurisdiction-aware facts with limitations. | Reviewer validates content; no automated filing. | S8.5 (ACCEPTED); S8.18 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-056 | P1 | **Collaboration**: Analyst, reviewer and approver with audit trail. | Role separation and access denial. | S8.8 (ACCEPTED); S8.17 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-057 | P1 | **Integrity**: Verify report digest; signed only if authorised configured. | Altered file fails verification. | S8.10 (ACCEPTED); S8.14 (ACCEPTED) | **Accepted** | 2026-12-31 production: report and manifest signatures verified valid, and invalid after the content hash was changed; an altered bundle file failed verify.py (S8.10, S8.14, S8.13.… | — |
| MR-058 | P1 | **Victim response**: Loss schedule, evidence, recovery status. | Amounts reconcile; no recovery guarantee. | S8.15 (TESTING); S8.19 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| MR-059 | P1 | **Handover**: Done, open questions, next evidence. | New analyst can reproduce case. | S8.17 (TESTING); S9.9 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-060 | P1 | **Quality gate**: Flag unsupported claims, missing exhibits and assumptions. | Review one realistic export. | S8.9 (TESTING); S8.17 (TESTING); S9.14 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |

### Improvement register · AI ASSISTANT

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| MR-061 | P1 | **Natural**: Query actual scoped data with parsed language | Compare against deterministic filters and coverage. query result. | S9.5 (ACCEPTED); S13.4 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-062 | P1 | **Hinglish**: Hindi/Hinglish commands mapped to clear structured intent. | Multilingual test; ask on ambiguous amount. | S9.5 (ACCEPTED); S12.15 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-063 | P1 | **Graph assistant**: Highlight evidence-backed relevant graph routes. | No invented path; bounded read- only tools. | S9.6 (TESTING); S9.10 (ACCEPTED); S3.14 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-064 | P1 | **Citation**: Each factual answer has usable evidence IDs. | Check cited evidence actually supports claim. | S9.3 (ACCEPTED); S9.6 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-065 | P1 | **Second review**: Find contradictions and plausible alternatives. | Independent labelled reports and errors. | S9.11 (ACCEPTED); S9.14 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-066 | P1 | **Next actions**: Suggest safe checks based on gaps. | No invented data or execution of sensitive actions. | S9.7 (ACCEPTED); S9.14 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-067 | P1 | **Narrative**: Draft evidence-grounded reports and handovers. | Reviewer and source verification. | S9.8 (ACCEPTED); S9.9 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| MR-068 | P1 | **Uncertainty**: Abstain when evidence missing or conflicts. | Unsupported question and injection tests. | S9.4 (ACCEPTED); S9.13 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-069 | P1 | **Local models**: Compare optional licensed Ollama/llama.cpp; LM Studio development evaluation only. | Memory, latency, quality and deterministic fallback. | S9.2 (ACCEPTED); S9.13 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| MR-070 | P1 | **Evaluation**: Held-out real-case grounding with citation accuracy. | Measure unsupported claims separately. | S9.4 (ACCEPTED); S9.13 (TESTING); S13.8 (IN PROGRESS) | **Partial** | Mapped task statuses: ACCEPTED, IN PROGRESS, TESTING. | — |

### Improvement register · OSINT

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| MR-071 | P1 | **Wallet-domain**: Link exact published payment address with source/time. | Website mention vs actual control distinction. | S10.2 (ACCEPTED); S10.7 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | required |
| MR-072 | P1 | **Company**: Legal entity context in case report. | Registration and wallet linkage cited separately. | S10.6 (TESTING); S10.15 (IN PROGRESS); S8.9 (TESTING) | **Partial** | Mapped task statuses: IN PROGRESS, TESTING. | required |
| MR-073 | P1 | **Adverse media**: Collapse copies, original report and allegation status. | Same syndicated news counts once. | S10.6 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | required |
| MR-074 | P1 | **Resolution**: Canonical company IDs, aliases, domains and relation types. | Similar names do not auto-merge. | S10.7 (ACCEPTED); S10.10 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | required |
| MR-075 | P1 | **Campaign**: Connect multiple wallets/domains from independent evidence. | Shared infrastructure is insufficient. | S10.11 (TESTING); S10.15 (IN PROGRESS) | **Partial** | Mapped task statuses: IN PROGRESS, TESTING. | required |
| MR-076 | P1 | **History**: Time-versioned domain, wallet and label changes. | Old record remains auditable. | S10.9 (CODE COMPLETE); S10.10 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, CODE COMPLETE); production acceptance is open. | required |
| MR-077 | P1 | **Multilingual**: Extract permitted multi-language organisation/incident facts. 78 Reliability verification date. 79 Expiry | Verify translations against source text. S10.1/11/S13.7 Licence, source tier, independence and Reject absent … | S10.6 (TESTING); S10.7 (ACCEPTED); S12.15 (TESTING); S10.1 (ACCEPTED); S10.11 (TESTING); S13.7 (IN PROGRESS); S10.12 (TESTING) | **Partial** | Mapped task statuses: ACCEPTED, IN PROGRESS, TESTING. | required |
| MR-078 | P1 | **Reliability**: Licence, source tier, independence and verification date. | Reject absent permission and weak labels. | S10.1 (ACCEPTED); S10.11 (TESTING); S13.7 (IN PROGRESS) | **Partial** | Mapped task statuses: ACCEPTED, IN PROGRESS, TESTING. | required |
| MR-079 | P1 | **Expiry**: Review stale/conflicting records and corrections. | Correction flows to related users/cases. | S7.19 (ACCEPTED); S10.12 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| MR-080 | P1 | **Knowledge graph**: Unified wallet-company-domain-contract-incident graph. | Each edge opens evidence; export reproduces it. | S10.10 (ACCEPTED); S10.11 (TESTING); S10.13 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |

### IOC supplement · Temporal intelligence: wallet activity workbench

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-T01 | P0 | **Hour/day view**: Hour/day view — On the already fetched canonical transfer sample, Fixed fixture has exactly S3.18.01 bucket UTC hour 0–23 and weekday 0–6; show 7x24 expected b… | As written in the requirement (method and acceptance columns of the PDF row). | S3.18.01 (ACCEPTED); S3.18.02 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-T02 | P0 | **Timeline**: Timeline — S3.18.01 Group by UTC day, week or month, count and value Empty periods shown separately; include missing-history periods as gaps. only if coverage … | As written in the requirement (method and acceptance columns of the PDF row). | S3.18.01 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-T03 | P0 | **Gap stats**: Gap stats — S7.15.09 Sort valid timestamps; nonnegative consecutive gaps. Even sample median and Min/max/mean/median and P90; first/last activity. repeated tim… | As written in the requirement (method and acceptance columns of the PDF row). | S7.15.09 (ACCEPTED); S3.18.02 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-T04 | P0 | **Direction**: Direction — S3.18 Separate incoming/outgoing/self/unknown; no double Multi-log and self count from duplicated event, same tx with several transfer fixtures rec… | As written in the requirement (method and acceptance columns of the PDF row). | S3.18 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-T05 | P0 | **Comparison**: Comparison — Compare two approved wallets using normalised time Unrelated wallets with S3.18/13 distributions, shared observation window, sample similar hours … | As written in the requirement (method and acceptance columns of the PDF row). | S3.18 (ACCEPTED); S3.13 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-T06 | P0 | **Export**: Export — S3.12/19 Freeze chart settings, coverage, source, raw evidence Independent reproduction IDs; export CSV/JSON/PDF with exact dates and gives identical … | As written in the requirement (method and acceptance columns of the PDF row). | S3.12 (ACCEPTED); S3.19 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |

### IOC supplement · Temporal intelligence: behaviour and comparison

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-T07 | P1 | **Baseline shift**: Baseline shift — Use sufficient covered history and compare equal- Low-sample and missing- S7.15.09 length windows with robust median/IQR; expose days case abs… | As written in the requirement (method and acceptance columns of the PDF row). | S7.15.09 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-T08 | P1 | **Burst/dormancy**: Burst/dormancy — Use rule config, sample coverage and event evidence; Partial history suppresses S6.14, S7.15 distinguish no observed activity from a known dor… | As written in the requirement (method and acceptance columns of the PDF row). | S6.14 (TESTING); S7.15 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| IOC-T09 | P1 | **Sequence similarity**: Sequence similarity Extend existing step_similarity.py with Negative controls reject — S3.18 asset/direction/amount buckets and waiting interval coincidental s… | As written in the requirement (method and acceptance columns of the PDF row). | S3.18 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-T10 | P1 | **Shared timing**: Shared timing — Show overlap of activity windows across wallets, Same exchange schedules S3.18 paired with verified independent evidence, not a direct yield ca… | As written in the requirement (method and acceptance columns of the PDF row). | S3.18 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-T11 | P1 | **Event study**: Event study — Compare activity around an externally sourced public Fixture verifies dates and S10.14/S6.17 event with before/after UTC windows; note activity n… | As written in the requirement (method and acceptance columns of the PDF row). | S10.14 (IN PROGRESS); S6.17 (TESTING) | **Partial** | Mapped task statuses: IN PROGRESS, TESTING. | — |
| IOC-T12 | P1 | **Alert integration**: Alert integration — Allow authorised analyst to use a reviewed Re-run historical S6.16/19 behavioural rule; version thresholds, record reason, synthetic data; … | As written in the requirement (method and acceptance columns of the PDF row). | S6.16 (TESTING); S6.19 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |

### IOC supplement · Instant exchange intelligence and endpoint hypotheses

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-E01 | P1 | **Service role**: Service role — S7.22/ Use verified official service labels and dated source Unlabelled transfer into S3.22.04 registry. Distinguish user, deposit infrastructur… | As written in the requirement (method and acceptance columns of the PDF row). | S3.22.04 (ACCEPTED); S7.22 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| IOC-E02 | P1 | **Transfer**: Transfer Canonical network, event ID, asset contract, integer Token decimal and normalization — S3.15/ units, decimals, UTC, source and coverage; historical mi… | As written in the requirement (method and acceptance columns of the PDF row). | S3.15 (ACCEPTED); S4.6 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | required |
| IOC-E03 | P1 | **Endpoint hypothesis**: Endpoint hypothesis Keep observed movement to known service separate Several possible outputs — S3.13/15.02 from candidate continuation. Rank hypotheses only r… | As written in the requirement (method and acceptance columns of the PDF row). | S3.13 (ACCEPTED); S3.15.02 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | required |
| IOC-E04 | P1 | **Verification**: Verification — S3.21 Allow only authorised reference/receipt or official Coincidental timing/value bridge message evidence to confirm link; otherwise alone nev… | As written in the requirement (method and acceptance columns of the PDF row). | S3.21 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | required |
| IOC-E05 | P1 | **Case record**: Case record — Record known service, tx refs, chain, amounts, time, Report reproduces S8.19.07 data gaps and authorised referral requirement. observations; no u… | As written in the requirement (method and acceptance columns of the PDF row). | S8.19.07 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | required |

### IOC supplement · Observed mixer activity and privacy boundaries

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-M01 | P1 | **Registry**: Registry — S5.4/ Use existing official_mixers.json; verify chain, A contract with similar S3.15.03 address, source, contract version and event ABI. event signa… | As written in the requirement (method and acceptance columns of the PDF row). | S3.15.03 (ACCEPTED); S5.4 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | required |
| IOC-M02 | P1 | **Observed activity**: Observed activity — Bounded query of public logs from supported, Known public/synthetic S5.1/ S4.6 permitted provider; normalise confirmed withdrawal event mat… | As written in the requirement (method and acceptance columns of the PDF row). | S4.6 (ACCEPTED); S5.1 (ACCEPTED) | **Missing** | 2027-01-01 code check: no bounded observed-pool-activity query was found; the mixer registry (official_mixers.json) and privacy visibility exist. | required |
| IOC-M03 | P1 | **Aggregates**: Aggregates — S5.5 Aggregate observed counts and totals for selected Per-pool sums reconcile; pool and time range. Show coverage, verified event partial coverag… | As written in the requirement (method and acceptance columns of the PDF row). | S5.5 (ACCEPTED) | **Missing** | 2027-01-01 code check: no per-pool observed aggregates were found. Parent S5.5 is ACCEPTED, so the owner chooses where this new scope goes. | required |
| IOC-M04 | P1 | **Privacy boundary**: Privacy boundary — Use privacy_visibility.py: explain public observation UI draws no inferred S3.15.03 ends at privacy boundary; no source-to-recipient deposit… | As written in the requirement (method and acceptance columns of the PDF row). | S3.15.03 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | required |
| IOC-M05 | P1 | **Reporting**: Reporting — S7.12/ Mention observed interaction, amount and context; Reviewer verifies S8.9 lawful use is possible, no criminal label merely language, no guilt… | As written in the requirement (method and acceptance columns of the PDF row). | S7.12 (ACCEPTED); S8.9 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| IOC-M06 | P1 | **Export**: Export — S8.14 Case-scoped aggregate and authorised evidence Access test, hashed export; restrict publication, retention and tenant manifest and no isolation. … | As written in the requirement (method and acceptance columns of the PDF row). | S8.14 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | required |

### IOC supplement · Wallet Mentions: permitted public-source index

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-W01 | P0 | **Query**: Query — S10.8/15 Accept only validated chain-address pair; search Invalid chain/address locally stored approved datasets, official advisories, rejected; same s… | As written in the requirement (method and acceptance columns of the PDF row). | S10.8 (TESTING); S10.15 (IN PROGRESS); S10.8.02 (TESTING) | **Implemented but Unverified** | #903. A validated network and address scope local approved datasets. A separate document comparison needs consent. Signed-in production verification is pending. | required |
| IOC-W02 | P0 | **Match**: Match — S10.8 Exact canonical address plus source-stated chain Near-match and when available; ambiguous mention marked ambiguous chain tests; ambiguous. No fuz… | As written in the requirement (method and acceptance columns of the PDF row). | S10.8 (TESTING); S10.8.02 (TESTING) | **Implemented but Unverified** | #903. Canonical matches retain the source network. Unknown network mentions stay ambiguous and cannot identify a person. Signed-in production verification is pending. | required |
| IOC-W03 | P0 | **Evidence record**: Evidence record — Store source ID, original URL, publication/retrieval Every returned result S10.14.04 date, permitted excerpt, evidence digest, licence, opens… | As written in the requirement (method and acceptance columns of the PDF row). | S10.14.04 (ACCEPTED); S10.8.02 (TESTING) | **Implemented but Unverified** | #903. Original links, record hashes, known dates and citation checks preserve attribution. Missing dates remain unknown. Signed-in production verification is pending. | required |
| IOC-W04 | P0 | **Dedup**: Dedup — S10.12 Group mirrored sources by origin/hash; distinguish Ten copies of one independent corroboration from repeats; retain advisory count as one confli… | As written in the requirement (method and acceptance columns of the PDF row). | S10.12 (TESTING); S10.8.02 (TESTING) | **Implemented but Unverified** | #903. Ten mirrors count once in tests. Corrections and contradictory claims are preserved. Signed-in production verification is pending. | required |
| IOC-W05 | P0 | **Search UI**: Search UI — S10.7 Search result cards with source class, date and No result means no match entity/role claim scope; filters and direct citation to in queried s… | As written in the requirement (method and acceptance columns of the PDF row). | S10.7 (ACCEPTED); S10.8.02 (TESTING) | **Implemented but Unverified** | #903. The OSINT desk shows searched sources, limitations and empty results. Case references require the correct network and access. Signed-in production verification is pending. | required |
| IOC-W06 | P0 | **Optional AI**: Optional AI — S9.13 Local approved model summarises retrieved evidence Unsupported statement only, cites IDs; deterministic list always available, blocked; pro… | As written in the requirement (method and acceptance columns of the PDF row). | S9.13 (TESTING) | **Deferred** | Optional AI summary of mentions: needs the index (IOC-W01) and an approved local model (S9.13); AI stays off until S1.17 is checked. | required |

### IOC supplement · Passive website and organisation intelligence

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-O01 | P1 | **Domain profile**: Domain profile — Combine domain normalization, RDAP Known fixture returns S10.2 registration/expiry/status, DNS record types and actual source IDs; certificate… | As written in the requirement (method and acceptance columns of the PDF row). | S10.2 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | required |
| IOC-O02 | P1 | **Passive infrastructure Compare dated DN…**: Passive infrastructure Compare dated DNS/certificate snapshots from Shared hosting does not — S10.15.02/05 approved sources, display organisation/domain imply … | As written in the requirement (method and acceptance columns of the PDF row). | S10.15.02 (TESTING); S10.15.05 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| IOC-O03 | P1 | **Approved advisory**: Approved advisory Import machine-readable permitted official advisories Corrections persist; stale — S10.14 or user-approved source evidence; check freshness r… | As written in the requirement (method and acceptance columns of the PDF row). | S10.14 (IN PROGRESS) | **Partial** | Mapped task statuses: IN PROGRESS. | required |
| IOC-O04 | P1 | **Offline capture**: Offline capture — User supplies lawful screenshot/PDF/HTML/CSV; Stored XSS, malicious S8.20 sandbox, file type/size, text extraction, hashes, attachment and cr… | As written in the requirement (method and acceptance columns of the PDF row). | S8.20 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | required |
| IOC-O05 | P1 | **Company context**: Company context — Search approved company/LEI/regulatory references Common names do not S10.6 with legal entity ID, jurisdiction and source date. No auto-merge… | As written in the requirement (method and acceptance columns of the PDF row). | S10.6 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | required |
| IOC-O06 | P1 | **Link evidence**: Link evidence — Only explicit source-stated wallet-domain-company A domain shared by S10.7/11 linkage or independent corroboration; observed, many sites cannot… | As written in the requirement (method and acceptance columns of the PDF row). | S10.7 (ACCEPTED); S10.11 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |

### IOC supplement · Evidence-backed labels and wallet research

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-L01 | P0 | **Record key**: Record key — Chain namespace and canonical address, entity ID or Same-chain duplicates S2/S13.12 role, status, validity dates, observed evidence, claim collaps… | As written in the requirement (method and acceptance columns of the PDF row). | S13.12 (IN PROGRESS) | **Partial** | Mapped task statuses: IN PROGRESS. | required |
| IOC-L02 | P0 | **Source hierarchy**: Source hierarchy — Official owner publication or verifiable entity/contract No unlicensed MBAL S7.22 registry as high-quality seed; independent sources import;… | As written in the requirement (method and acceptance columns of the PDF row). | S7.22 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | required |
| IOC-L03 | P0 | **Role vs ownership**: Role vs ownership — Deposit, service infrastructure, customer and Shared exchange/bridge S3.6/16 unknown kept distinct; cluster candidates do not never merges … | As written in the requirement (method and acceptance columns of the PDF row). | S3.6 (ACCEPTED); S3.16 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | required |
| IOC-L04 | P0 | **Dispute/retraction**: Dispute/retraction — Version changes, contradictory evidence, impact list, Correction propagates to S7.13/14 reviewer decision and appeal workflow; refresh tim… | As written in the requirement (method and acceptance columns of the PDF row). | S7.13 (TESTING); S7.14 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| IOC-L05 | P0 | **Count dashboard**: Count dashboard — Observed, role-labelled, named entity, eligible, Recount matches SQL S11/13.12 disputed, expired and quarantined counts per exact distinct ke… | As written in the requirement (method and acceptance columns of the PDF row). | S13.12 (IN PROGRESS); S13.13 (TESTING) | **Partial** | Mapped task statuses: IN PROGRESS, TESTING. | required |
| IOC-L06 | P0 | **Quality**: Quality — S11.8 Blinded entity/cluster-disjoint holdout, 99.99% only if precision/recall by label class, UNKNOWN rate and independent confidence intervals. rep… | As written in the requirement (method and acceptance columns of the PDF row). | S11.8 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | required |

### IOC supplement · Case Management: public utility versus our platform

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-C01 | P0 | **Case intake**: Case intake — Case ID, requestor authority, allegation narrative, Unknowns explicit; reject S8.19.01/12 transaction refs, network, loss currency, consent/scope… | As written in the requirement (method and acceptance columns of the PDF row). | S8.19.01 (TESTING); S8.12 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-C02 | P0 | **Triage**: Triage — S8.19.02 Use case_triage.py evidence gaps, urgency Rule decisions recommendation and analyst disposition; free explainable; no assessment bounded by a… | As written in the requirement (method and acceptance columns of the PDF row). | S8.19.02 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| IOC-C03 | P0 | **Case folder/export**: Case folder/export — Original own ZIP with JSON manifest, Markdown Portable offline bundle S8.16 narrative, CSV transaction table and graph/evidence validates … | As written in the requirement (method and acceptance columns of the PDF row). | S8.16 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| IOC-C04 | P0 | **Status/payment**: Status/payment — Use existing billing and client progress records; show Fee ledger can be manual; S8.17.08/09 offered scope and estimated turnaround, not payme… | As written in the requirement (method and acceptance columns of the PDF row). | S8.17.08 (ACCEPTED); S8.17.09 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-C05 | P0 | **Report generation**: Report generation — Deterministic template then optional local AI edit On/off AI outputs S8.9/S9.8 with human approval; separate fact, hypothesis and preserve … | As written in the requirement (method and acceptance columns of the PDF row). | S8.9 (TESTING); S9.8 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-C06 | P0 | **Case review**: Case review — Audit event, reviewer role, version, scope, task Cross-tenant access S8.8/12 deadline and reproducibility. denied; no unlogged evidence removal. | As written in the requirement (method and acceptance columns of the PDF row). | S8.8 (ACCEPTED); S8.12 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |

### IOC supplement · BlockSec and AЯMRD: safe defensive equivalents

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-B01 | P1 | **Contract review**: Contract review — Show verified source status, ABI, privileges, upgrade Fixture with missing S4.7/15 history and public audit-report references. Local static s… | As written in the requirement (method and acceptance columns of the PDF row). | S4.7 (TESTING); S4.15 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-B02 | P1 | **Safe simulation**: Safe simulation — Run read-only supported simulation or local synthetic No real transaction sent; S4.3/9/12 test; visualise expected balance/state changes and … | As written in the requirement (method and acceptance columns of the PDF row). | S4.3 (ACCEPTED); S4.9 (ACCEPTED); S4.12 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-B03 | P1 | **Protocol observatory**: Protocol observatory Compare already supported dependency, oracle, peg, Known-event replay and — S5.8/9/11 reserves and privilege signals; link evidence. benig… | As written in the requirement (method and acceptance columns of the PDF row). | S5.8 (TESTING); S5.9 (ACCEPTED); S5.11 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-B04 | P1 | **Incident alerts**: Incident alerts — Confirmed-event alerts and pre-confirmation only Replay matches events; S6.13/14/17 where a permitted provider genuinely supports it; outage … | As written in the requirement (method and acceptance columns of the PDF row). | S6.13 (TESTING); S6.14 (TESTING); S6.17 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| IOC-B05 | P1 | **Response playbook**: Response playbook Create evidence packet, human decision and approved No on-chain action, no — S8.15/S9.12 contacts for project/authority; no automated action.… | As written in the requirement (method and acceptance columns of the PDF row). | S8.15 (TESTING); S9.12 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-B06 | P1 | **Forensic paths**: Forensic paths — Retain existing bridge message evidence, alternate Verify public permitted S3.5/17 fund routes and constraints. fixture, unsupported path stay… | As written in the requirement (method and acceptance columns of the PDF row). | S3.5 (ACCEPTED); S3.17 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |

### IOC supplement · Eight-tool execution register: TRACE

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-TR01 | P1 | **Endpoint panel**: Endpoint panel — Combine known dated service role, candidate reason, Known service, S3.22.04 endpoint type, exact evidence, and unknown/stop unlabelled address… | As written in the requirement (method and acceptance columns of the PDF row). | S3.22.04 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-TR02 | P1 | **Cross-chain**: Cross-chain — Show bridge source and destination message-ID Actual matching S3.5/17 evidence, asset and fee continuity; use independently message; unrelated ch… | As written in the requirement (method and acceptance columns of the PDF row). | S3.5 (ACCEPTED); S3.17 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-TR03 | P1 | **Alternative paths**: Alternative paths — Use current flow_hypotheses.py: alternative No impossible attribution S3.13/15 accounting assumptions, constraints and unresolved or double… | As written in the requirement (method and acceptance columns of the PDF row). | S3.13 (ACCEPTED); S3.15 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-TR04 | P1 | **Temporal sidebar**: Temporal sidebar — Show selected edge/wallet activity and candidate Counts linked to same S3.18 comparison from same cached snapshot. history window and source. | As written in the requirement (method and acceptance columns of the PDF row). | S3.18 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-TR05 | P1 | **Multi-victim**: Multi-victim — Use scam_network.py for authorised victim seeds, Shared exchange does not S3.10/20 shared destination, path evidence and separate establish comm… | As written in the requirement (method and acceptance columns of the PDF row). | S3.10 (TESTING); S3.20 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-TR06 | P0 | **Trace export**: Trace export — Graph, transaction table, evidence digest, coverage Reopen reproduces exact S3.12/19/21 and assumptions in Cases; accessible timeline/Sankey gra… | As written in the requirement (method and acceptance columns of the PDF row). | S3.12 (ACCEPTED); S3.19 (TESTING); S3.21 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |

### IOC supplement · Eight-tool execution register: EXPLORER

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-EX01 | P1 | **Wallet timeline**: Wallet timeline — Use T01–T04 charts; show first/last verified transfer, Reconciliation with S4.10/14 peers, source coverage, balance and risk link. fetched sa… | As written in the requirement (method and acceptance columns of the PDF row). | S4.10 (TESTING); S4.14 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-EX02 | P1 | **Temporal compare**: Temporal compare Side-by-side wallet activity, date/chain selectors and Comparable windows; — S4.10/S3.18 event counts; compare only authorised case inputs. ti… | As written in the requirement (method and acceptance columns of the PDF row). | S3.18 (ACCEPTED); S4.10 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-EX03 | P1 | **Transaction forensic Human-readable, te…**: Transaction forensic Human-readable, technical and raw view; timestamp, Decode synthetic failure, — S4.1/6 fees, assets, logs, status, exact units and report l… | As written in the requirement (method and acceptance columns of the PDF row). | S4.1 (ACCEPTED); S4.6 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-EX04 | P1 | **Valuation**: Valuation — Use licensed dated price reference if available; value No assumed stablecoin S3.15/S4.10 basis and currency, exact atomic units. Missing parity; mi… | As written in the requirement (method and acceptance columns of the PDF row). | S3.15 (ACCEPTED); S4.10 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-EX05 | P1 | **Service verification Label, evidence, c…**: Service verification Label, evidence, contract source and privileged- Registry provenance and — S4.7/15 control context; click through to case and entity. unsu… | As written in the requirement (method and acceptance columns of the PDF row). | S4.7 (TESTING); S4.15 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-EX06 | P1 | **Export**: Export — S4.10.02 Export transaction/wallet facts, coverage, chart data CSV/JSON and evidence and evidence IDs without raw third-party content hash reconcile w… | As written in the requirement (method and acceptance columns of the PDF row). | S4.10.02 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |

### IOC supplement · Eight-tool execution register: DEFI and MONITOR

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-DF01 | P1 | **Pool activity**: Pool activity — Read known verified protocol/mixer events; protocol Event aggregate S5.1/4/5 registry, chronological facts and explicit privacy reconciles, mis… | As written in the requirement (method and acceptance columns of the PDF row). | S5.1 (ACCEPTED); S5.4 (ACCEPTED); S5.5 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-DF02 | P1 | **Health indicators**: Health indicators — Use documented protocol dependencies, observable Synthetic benign vs S5.8/9/11 peg/reserve or control events, evidence and public anomaly c… | As written in the requirement (method and acceptance columns of the PDF row). | S5.8 (TESTING); S5.9 (ACCEPTED); S5.11 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-DF03 | P1 | **Contract context**: Contract context — Expose treasury/multisig, proposals, timelock and Versioned history, no S5.12/S4.15 privilege evidence where observable. signing or change a… | As written in the requirement (method and acceptance columns of the PDF row). | S4.15 (ACCEPTED); S5.12 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-MO01 | P1 | **Stolen funds watch Authorised case-spec…**: Stolen funds watch Authorised case-specific watch, supported networks, Dedup, stop when case — S6.13/14/15 expiry, endpoint and rule evidence. closed, gaps vis… | As written in the requirement (method and acceptance columns of the PDF row). | S6.13 (TESTING); S6.14 (TESTING); S6.15 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| IOC-MO02 | P1 | **Behaviour alert**: Behaviour alert — T07–T12 with bounded windows, configurable Replay same events; S6.14/16 thresholds and reviewer disposition. legitimate high-volume activity … | As written in the requirement (method and acceptance columns of the PDF row). | S6.14 (TESTING); S6.16 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| IOC-MO03 | P1 | **Incident response**: Incident response Human acknowledgement, escalation, retry, evidence Channels tested on — S6.18/S8.15 snapshot, alert latency and outage report. permitted fixt… | As written in the requirement (method and acceptance columns of the PDF row). | S6.18 (TESTING); S8.15 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |

### IOC supplement · Eight-tool execution register: RISK

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-RK01 | P1 | **Entity context**: Entity context — Combine approved named/role labels, validity, Exchange customer and S7.22 confidence, source and contradictory evidence. shared service remain… | As written in the requirement (method and acceptance columns of the PDF row). | S7.22 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | required |
| IOC-RK02 | P1 | **KYT workflow**: KYT workflow — Single and batch wallet/transaction checks; route to Unknown versus low S7.21 Cases with rationale, analyst disposition and data risk; same poli… | As written in the requirement (method and acceptance columns of the PDF row). | S7.21 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | required |
| IOC-RK03 | P1 | **Sanctions**: Sanctions — S7.8/9 Exact chain-address match against official published Negative and stale lists, source date and list-version history independent fixtures; da… | As written in the requirement (method and acceptance columns of the PDF row). | S7.8 (ACCEPTED); S7.9 (IN PROGRESS) | **Partial** | Mapped task statuses: ACCEPTED, IN PROGRESS. | required |
| IOC-RK04 | P1 | **Behaviour**: Behaviour — Temporal/graph signals are descriptive and calibrated; Benign exchange bot case S7.12/15/18 comparable recall target and reviewed false positives. … | As written in the requirement (method and acceptance columns of the PDF row). | S7.12 (ACCEPTED); S7.15 (TESTING); S7.18 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| IOC-RK05 | P1 | **Correct label**: Correct label — Report dispute, source conflict, correction review, Retracted claim excluded S7.13/14 version history, expiry and notifications where from curr… | As written in the requirement (method and acceptance columns of the PDF row). | S7.13 (TESTING); S7.14 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| IOC-RK06 | P1 | **Disclosure**: Disclosure — Separate evidence, confidence, exposure grade, risk No unvalidated score S7.19/23 band, coverage and unresolved hypotheses in report. inflation; i… | As written in the requirement (method and acceptance columns of the PDF row). | S7.19 (ACCEPTED); S7.23 (IN PROGRESS) | **Partial** | Mapped task statuses: ACCEPTED, IN PROGRESS. | required |

### IOC supplement · Eight-tool execution register: CASES and AI

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-CA01 | P1 | **Client service flow**: Client service flow Intake, authority/scope, triage, loss schedule, Synthetic full case; — S8.17/19 evidence, deliverables, report and review; free duplicate i… | As written in the requirement (method and acceptance columns of the PDF row). | S8.17 (TESTING); S8.19 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| IOC-CA02 | P1 | **Evidence packet**: Evidence packet — Custody log, verified transaction references, manifest, Hash verify and access- S8.12/14/19 redaction and export to authorised reviewer. cont… | As written in the requirement (method and acceptance columns of the PDF row). | S8.12 (ACCEPTED); S8.14 (ACCEPTED); S8.19 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-CA03 | P1 | **Professional report**: Professional report Executive summary, chronology, asset table, map, Values and citations — S8.9/18 confirmed/inferred/unknown, methodology and independently l… | As written in the requirement (method and acceptance columns of the PDF row). | S8.9 (TESTING); S8.18 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| IOC-AI01 | P1 | **Local summary**: Local summary — Use existing deterministic assistant; optional licence- Offline fallback; no paid S9.2/3/8 approved local model via existing abstraction if ser… | As written in the requirement (method and acceptance columns of the PDF row). | S9.2 (ACCEPTED); S9.3 (ACCEPTED); S9.8 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| IOC-AI02 | P1 | **Evidence review**: Evidence review — Evidence contradiction, unsupported claim check, Injected text, missing S9.11/13/14 next step and competing hypothesis; final human sources a… | As written in the requirement (method and acceptance columns of the PDF row). | S9.11 (ACCEPTED); S9.13 (TESTING); S9.14 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-AI03 | P1 | **Export / explanation Explain findings i…**: Export / explanation Explain findings in easy English/Hinglish, cite Compare with approved — S9.14 original exhibits; never guarantee recovery or claim report;… | As written in the requirement (method and acceptance columns of the PDF row). | S9.14 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |

### IOC supplement · Eight-tool execution register: OSINT

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-OS01 | P1 | **Wallet mentions**: Wallet mentions — W01–W06 using permitted official source index and No personal lookup; S10.8/14/15 case documents. Search by chain-address and exact explicit … | As written in the requirement (method and acceptance columns of the PDF row). | S10.8 (TESTING); S10.14 (IN PROGRESS); S10.15 (IN PROGRESS) | **Partial** | Mapped task statuses: IN PROGRESS, TESTING. | required |
| IOC-OS02 | P1 | **Website context**: Website context — Passive O01–O06 domain, DNS and certificate SSRF, XSS, private target S10.2/15 chronology. User-uploaded authorised exhibits rejection and no… | As written in the requirement (method and acceptance columns of the PDF row). | S10.2 (ACCEPTED); S10.15 (IN PROGRESS) | **Partial** | Mapped task statuses: ACCEPTED, IN PROGRESS. | required |
| IOC-OS03 | P1 | **Company dossier**: Company dossier — Approved official company/licence references, source Ambiguous legal entities S10.6/7 dates, legal entity identifiers and evidence-linked rem… | As written in the requirement (method and acceptance columns of the PDF row). | S10.6 (TESTING); S10.7 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| IOC-OS04 | P0 | **Campaign graph**: Campaign graph — Evidence graph connecting permitted wallet, Conflicting sources S10.10/11 organisation, service and domain references; edges by retained; no i… | As written in the requirement (method and acceptance columns of the PDF row). | S10.10 (ACCEPTED); S10.11 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| IOC-OS05 | P1 | **Source change**: Source change — Permitted feed refresh, hash/version diff, evidence Source failure shows last S10.14/15 expiry and disappearance warning. known date, not curre… | As written in the requirement (method and acceptance columns of the PDF row). | S10.14 (IN PROGRESS); S10.15 (IN PROGRESS) | **Partial** | Mapped task statuses: IN PROGRESS. | required |
| IOC-OS06 | P0 | **Evidence to case**: Evidence to case — Report source, usage permission, raw allowed exhibit, Evidence redaction, S8.20/S10.12 review and case links. tenant-safe export and review. | As written in the requirement (method and acceptance columns of the PDF row). | S10.12 (TESTING); S8.20 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | required |

### IOC supplement · Advanced shared-counterparty and graph workbench

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| IOC-G01 | P1 | **Multi-seed import**: Multi-seed import — Validate authorised chain-address pairs in a case; start Duplicate and invalid S3.10/19 small bounded seed count, dedup and show rejected s… | As written in the requirement (method and acceptance columns of the PDF row). | S3.10 (TESTING); S3.19 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| IOC-G02 | P1 | **Event families**: Event families — Adapter-specific normal/internal/token/NFT events Multi-asset event counts S4.1/8/11 only where supported. Avoid equating ERC-721 correct; uns… | As written in the requirement (method and acceptance columns of the PDF row). | S4.1 (ACCEPTED); S4.8 (ACCEPTED); S4.11 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-G03 | P1 | **Shared counterparties Count common obse…**: Shared counterparties Count common observed peers per seed and direction; Two independent — S3.10/18 require evidence IDs. Shared exchange/bridge/service custo… | As written in the requirement (method and acceptance columns of the PDF row). | S3.10 (TESTING); S3.18 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-G04 | P1 | **Graph metrics**: Graph metrics — Use existing graph_analytics.py degree and Known small graph S3.18/19 betweenness; expose expanded-node sample bias and metrics match hand grap… | As written in the requirement (method and acceptance columns of the PDF row). | S3.18 (ACCEPTED); S3.19 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| IOC-G05 | P1 | **Local export**: Local export — Original graph note bundle or JSON/GraphML, Round-trip edge count, S8.16 data/evidence manifest and accessible table; optional direction, asset … | As written in the requirement (method and acceptance columns of the PDF row). | S8.16 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |
| IOC-G06 | P1 | **Quota budget**: Quota budget — Estimate bounded seeds x history page requests; fetch Quota exhaustion test S2/S6.15 once, cache and stop at limit. Show incomplete seed ensures… | As written in the requirement (method and acceptance columns of the PDF row). | S6.15 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (TESTING); production acceptance is open. | — |

### Programme and platform

| ID | Priority | Requirement | Acceptance | Tasks (status) | Classification | Basis | Provenance |
|---|---|---|---|---|---|---|---|
| PL-01 | P0 | **Label inventory counters**: Report observed, category-labelled, named-entity, directly verified, validated inferred and quarantined chain-address pairs separately; observed never counts. | Measured value with sample, date and limits; target and measured kept apart. | S13.12 (IN PROGRESS); S13.13 (TESTING) | **Partial** | Mapped task statuses: IN PROGRESS, TESTING. | required |
| PL-02 | P1 | **25 crore accepted labels (L1–L8 milesto…**: 250,000,000 distinct eligible chain-address pairs with accepted evidence-backed labels; fresh recount before any milestone. | Measured value with sample, date and limits; target and measured kept apart. | S13.12 (IN PROGRESS) | **Partial** | Mapped task statuses: IN PROGRESS. | required |
| PL-03 | P0 | **Source manifest and licence gate**: Every source has ID, exact version, licence and permitted uses, checksum, original reference, acquisition time, cadence and retention; no permission means no p… | Measured value with sample, date and limits; target and measured kept apart. | S13.7 (IN PROGRESS); S1.15 (IN PROGRESS) | **Partial** | Mapped task statuses: IN PROGRESS. | required |
| PL-04 | P1 | **Transparent correlation model (25 param…**: Exact, entity, source-specific, corroboration and conflict parameters with confidence classes kept separate from risk. | Measured value with sample, date and limits; target and measured kept apart. | S7.22 (TESTING); S3.16 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| PL-05 | P0 | **Chain-specific clustering safeguards**: UTXO co-spend with CoinJoin rejection; EVM/TRON deposit sweeps without hub/router merging; Solana authority; bridge IDs only. | Measured value with sample, date and limits; target and measured kept apart. | S3.6 (ACCEPTED); S3.16 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | required |
| PL-06 | P0 | **Measured 100k then 1m label pilot**: Run permitted labels through the real importer and record unique labels, duplicates, bytes/row, RAM, throughput, p50/p95 lookup and restore. | Measured value with sample, date and limits; target and measured kept apart. | S13.12 (IN PROGRESS) | **Partial** | Mapped task statuses: IN PROGRESS. | required |
| PL-07 | P0 | **99.99% high-confidence attribution prec…**: Independent, stratified, entity/cluster-disjoint holdout (about 29,956 correct assignments for a 0.01% bound); never from CI. | Measured value with sample, date and limits; target and measured kept apart. | S13.8 (IN PROGRESS) | **Partial** | Mapped task statuses: IN PROGRESS. | required |
| PL-08 | P1 | **Fund-path precision 95%+**: Per supported trace benchmark, reconciled amounts and unresolved paths. | Measured value with sample, date and limits; target and measured kept apart. | S13.8 (IN PROGRESS); S2.11 (TESTING) | **Partial** | Mapped task statuses: IN PROGRESS, TESTING. | — |
| PL-09 | P1 | **30% fewer false positives at comparable…**: Against a frozen baseline, per category, network and confidence tier. | Measured value with sample, date and limits; target and measured kept apart. | S7.18 (TESTING); S13.8 (IN PROGRESS) | **Partial** | Mapped task statuses: IN PROGRESS, TESTING. | — |
| PL-10 | P0 | **Sanctions fixtures 100% exact match**: Supported official address lists, fresh and stale handling. | Measured value with sample, date and limits; target and measured kept apart. | S2.6 (ACCEPTED); S7.8 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | required |
| PL-11 | P0 | **Evidence and correction traceability 10…**: Every published label linked to evidence and method; corrections propagate. | Measured value with sample, date and limits; target and measured kept apart. | S7.13 (TESTING); S7.19 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| PL-12 | P0 | **Zero cross-tenant leakage**: Security fixtures for tenant, session and case isolation. | Measured value with sample, date and limits; target and measured kept apart. | S1.4 (ACCEPTED); S1.12 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| PL-13 | P1 | **Super Admin data-quality counters**: Live counts with drill-down by chain, category and source with date; target and measured values apart. | Measured value with sample, date and limits; target and measured kept apart. | S13.13 (TESTING); S2.8 (TESTING); S11.6 (TESTING); S11.8 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| PL-14 | P0 | **Network scope and capability truth**: Maximum 40 networks; actual capability, freshness, reorg, failover and limits per chain. | Measured value with sample, date and limits; target and measured kept apart. | S2.7 (ACCEPTED); S2.10 (ACCEPTED); S2.12 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are ACCEPTED; no production evidence for this finer requirement is recorded. | — |
| PL-15 | P0 | **Four evidence-based completion metrics**: Canonical roadmap, granular feature coverage, production acceptance and commercial launch readiness, on the Super Admin dashboard. | Measured value with sample, date and limits; target and measured kept apart. | S12.16 (IN PROGRESS); S11.8 (ACCEPTED) | **Partial** | Implemented in this change (scripts/requirements_trace.py, Super Admin release register); production view still to be checked. | — |
| PL-16 | P1 | **Shared evidence data contract**: Transfer event, coverage, evidence claim, analysis run, review/alert/export and quota records as in PDF §46. | Measured value with sample, date and limits; target and measured kept apart. | S2.16 (ACCEPTED); S2.17 (TESTING) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | required |
| PL-17 | P1 | **Golden synthetic QA cases**: EVM, UTXO, non-EVM, bridge match/non-match, ambiguous service, pool-only, truncated history, duplicate logs, UTC boundary, conflicting label, stale source, no … | Measured value with sample, date and limits; target and measured kept apart. | S2.11 (TESTING); S2.16 (ACCEPTED) | **Implemented but Unverified** | Mapped tasks are built (ACCEPTED, TESTING); production acceptance is open. | — |
| PL-18 | P1 | **Founder learning plan**: Daily reading plan outside the software; not an integrated Academy. | Measured value with sample, date and limits; target and measured kept apart. | none | **Not Applicable** | Personal learning plan outside the product (PDF §18); no Academy by AGENTS.md scope. | — |
| PL-19 | P1 | **Pricing and paid services**: Illustrative prices and IOC-style paid investigations; not activated. | Measured value with sample, date and limits; target and measured kept apart. | none | **Deferred** | Commercial offers wait for production, legal, privacy and security gates and the owner's decision (PDF §21, §47). | — |
| PL-20 | P1 | **Owner-funded domain and server**: The only authorised new cost categories; no other purchase. | Measured value with sample, date and limits; target and measured kept apart. | none | **Deferred** | An owner purchase decision; no code work. | — |

## Deduplicated backlog

Only Missing, Partial and Planned requirements. Rows that share a mapped task or gap task are one piece of work; new subtasks exist only where a code check showed a genuine gap.

| Work item | Requirements | Priority | What is open |
|---|---|---|---|
| S12.16, S11.8 | PL-15 | P0 | Partial 1 |
| S13.12 | IOC-L01, PL-02, PL-06 | P0 | Partial 3 |
| S13.12, S13.13 | IOC-L05, PL-01 | P0 | Partial 2 |
| S13.7, S1.15 | PL-03 | P0 | Partial 1 |
| S13.8 | PL-07 | P0 | Partial 1 |
| S10.1, S10.11, S13.7 | MR-078 | P1 | Partial 1 |
| S10.11, S10.15 | MR-075 | P1 | Partial 1 |
| S10.14 | IOC-O03 | P1 | Partial 1 |
| S10.14, S10.15 | IOC-OS05 | P1 | Partial 1 |
| S10.14, S6.17 | IOC-T11 | P1 | Partial 1 |
| S10.2, S10.15 | IOC-OS02 | P1 | Partial 1 |
| S10.6, S10.15, S8.9 | MR-072 | P1 | Partial 1 |
| S10.6, S10.7, S12.15, S10.1, S10.11, S13.7, S10.12 | MR-077 | P1 | Partial 1 |
| S10.8, S10.14, S10.15 | IOC-OS01 | P1 | Partial 1 |
| S13.8, S2.11 | PL-08 | P1 | Partial 1 |
| S4.6, S5.1 | IOC-M02 | P1 | Missing 1 |
| S5.5 | IOC-M03 | P1 | Missing 1 |
| S7.18, S13.8 | PL-09 | P1 | Partial 1 |
| S7.19, S7.23 | IOC-RK06 | P1 | Partial 1 |
| S7.23 | MR-042 | P1 | Partial 1 |
| S7.23, S13.8 | MR-050 | P1 | Partial 1 |
| S7.3, S7.23 | MR-045 | P1 | Partial 1 |
| S7.4, S7.18, S7.23 | MR-041 | P1 | Partial 1 |
| S7.8, S7.9 | IOC-RK03 | P1 | Partial 1 |
| S8.11, S10.15 | MR-054 | P1 | Partial 1 |
| S9.4, S9.13, S13.8 | MR-070 | P1 | Partial 1 |

## Competitor research reconciliation

Research already in the repository is reconciled by reference, never re-scored: public vendor pages describe vendor-reported capabilities, not tested parity.

| Vendor or source | Mentions in docs/COMPETITOR_REGISTER.md | Mentions in the tracker |
|---|---|---|
| Crystal | 1 | 4 |
| TRAQINTEL | 4 | 0 |
| Chainalysis | 5 | 5 |
| TRM | 5 | 3 |
| Elliptic | 3 | 3 |
| BlockSec | 5 | 3 |
| Cloudburst | 0 | 2 |
| IOC | 0 | 7 |

Crystal Intelligence review items recorded item by item in task Next fields: 23 of 40. Not recorded item by item: 4, 6, 7, 11, 12, 13, 14, 24, 25, 27, 29, 31, 32, 33, 34, 36, 38 (the PDF keeps all 40; the originals of these numbers were not available).

| Crystal item | Topic | Task |
|---|---|---|
| 1/40 | Shortest path | S3.7 |
| 2/40 | Alternative paths | S3.7 |
| 3/40 | Cross-graph links | S3.19 |
| 5/40 | Mixer hypotheses | S3.17 |
| 8/40 | Interaction history | S4.10 |
| 9/40 | Transaction checks | S4.10 |
| 10/40 | Pending activity | S4.10 |
| 15/40 | Protocol exposure | S5.8 |
| 16/40 | Withdrawal pre-check | S6.19 |
| 17/40 | Rule builder | S6.16 |
| 18/40 | Hop monitoring | S6.16 |
| 19/40 | VASP watchlist | S6.13 |
| 20/40 | Alert priority | S6.9 |
| 21/40 | Risk profiles | S7.23 |
| 22/40 | Counterparty risk | S7.21 |
| 23/40 | Direct and indirect exposure | S7.16 |
| 26/40 | Cross-case links | S8.11 |
| 28/40 | Custom graph exports | S8.9 |
| 30/40 | Decision trail | S8.17 |
| 35/40 | Evidence verification | S9.13 |
| 37/40 | Attribution panel | S10.15 |
| 39/40 | Scam directory | S10.14 |
| 40/40 | Attribution corrections | S10.15 |
