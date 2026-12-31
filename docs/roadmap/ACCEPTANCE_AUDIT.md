# Acceptance audit of CODE COMPLETE and TESTING entries

Generated from `docs/roadmap/roadmap.json` (updated 2026-12-26) by `scripts/acceptance_audit.py`. Do not edit by hand.

This audit changes no status. ACCEPTED still needs CI tests plus a dated production check with real data by the owner (tracker `status_meaning`). A production note in the evidence text is an observation to confirm, not an acceptance; a test that runs in CI shows the code path is exercised, not that every acceptance criterion is covered.

Audited entries: 471 (CODE COMPLETE 470, TESTING 1), parents and subtasks.

## Summary

| Check | Entries |
|---|---|
| Cited regression tests exist and run in hosted CI | 360 |
| No regression test named in the evidence | 111 |
| Cited test file missing | 0 |
| Cited tests not run by hosted CI | 0 |
| Production observation written down (owner to confirm) | 44 |
| No production observation written down | 427 |

## Next step by batch

| Batch | Entries |
|---|---|
| Permission, licence or outside source | 7 |
| Independent person or investigator review | 17 |
| Real labelled data or calibration | 43 |
| Owner production check | 345 |
| Engineering (no owner step named) | 59 |

## Consolidated owner acceptance checklist

Checks that need the owner's access, approval or outside parties, grouped so one session covers a whole tool. Record the date, account type, network, object checked and outcome in the entry's evidence.

### S1 Platform, security and access

**Permission, licence or outside source**

- [ ] S1.15.02 Transitive backend runtime SBOM and licence gate: Licence review by a person; refresh the lock when raising a requirement floor (command in its header).

**Real labelled data or calibration**

- [ ] S1.12.05 External report release permissions: Owner to confirm the list of downloads that are not covered (wallet, forensic, screening, breach, history, canvas and treasury files), then try the rule on a real case.

**Owner production check**

- [ ] S1.10 Retention controls for cases and reports (evidence vault already has retention and legal hold): Production check with a signed-in owner
- [ ] S1.11 Export audit: every PDF/JSON/CSV export logged with who, what and when: Owner production check: download a case report and an evidence file, then open the case and confirm both appear under Export history
- [ ] S1.12 Case-level permissions (share a case with named teammates only): Owner production checks of sharing, client view and submission links
- [ ] S1.12.01 Named case permissions: Owner production check: share a case with a second account
- [ ] S1.12.02 Client workspace access: Owner production check with a second account
- [ ] S1.12.03 Expiring evidence submission links: Owner production check: create a link and upload a test file from another browser
- [ ] S1.12.04 Evidence sharing expiry and revocation tests: Owner production check
- [ ] S1.13 Passkeys, session revocation and scoped API tokens: Owner check of a passkey on the production address in two browsers.
- [ ] S1.13.01 Suspicious account activity detection: Owner production check: sign in from a second browser and confirm the alert and the event list
- [ ] S1.14 Privacy minimisation, redaction and deletion: Production check on an invented case. PDF and picture evidence is not blacked out: it is left out of the copy.
- [ ] S1.14.01 Sensitive information detection before export: Owner production check: preview a test case containing a synthetic PAN and confirm the warning
- [ ] S1.15.01 Security threat model: Owner production check
- [ ] S1.16 Hard zero-spend quotas and abuse prevention: Owner: confirm a 429 after AMLPRO_API_RATE_LIMIT_PER_MINUTE requests (or accept the CI evidence) to move S1.16 to ACCEPTED
- [ ] S1.17.01 Cryptographic agility: After this version has run on production, write the higher password round count at sign-in.
- [ ] S1.18 Membership entitlements and commercially safe case access: Owner check on production with a Free account.
- [ ] S1.18.01 Plan entitlements: Owner production check
- [ ] S1.18.02 Organisation seats: Owner decides whether to set a number; seat billing is not built.
- [ ] S1.18.03 Cancellation and export: Owner review: account deletion by the person is not offered.
- [ ] S1.18.04 Upgrade downgrade lifecycle: Payment-driven changes only after an owner decision.
- [ ] S1.18.05 Usage limits: Owner production check
- [ ] S1.18.06 Per-case investigation quotas: Only searches started by the case, or made after choosing 'Count my searches towards this case', are counted. Owner to decide whether choosing a case should be required.

### S2 Data engine and networks

**Permission, licence or outside source**

- [ ] S2.15 Historical prices and balance reconstruction: Production check. A second price source is S2.15.03 (blocked by licences).

**Independent person or investigator review**

- [ ] S2.11 Independent accuracy test set: known traces, missing-data and deliberately ambiguous cases: Add documented Ethereum and TRON cases; review by a person outside the project. It is a small set of public cases, not an accuracy percentage.

**Owner production check**

- [ ] S2.7 Per-network capability matrix (address, balance, history, tokens, trace, call trace, decoding, cross-chain, monitoring) driven by tests: Production check with a signed-in owner
- [ ] S2.7.01 Cross-network address format and checksum validation: Owner-approved merge, then a production check
- [ ] S2.8 Data-quality and source-health centre: last successful sync, latest block, lag, provider errors, failed jobs: Production check with a signed-in owner
- [ ] S2.8.01 Evidence freshness indicator: Owner review.
- [ ] S2.9 OFAC last-successful-sync time and failed-sync warning in screening results and reports: Owner review.
- [ ] S2.10 Reorg and finality handling in history and monitoring (confirmations per network): Production check with a signed-in owner
- [ ] S2.12 Provider failover, deduplication and permitted caching: Twelve networks outside EVM, Bitcoin and TRON among them, have one history source. Results saved before the TRON fix are not corrected. Production check.
- [ ] S2.12.01 Incremental transaction synchronisation: Use the synced copy in wallet profiles and monitoring; owner production check
- [ ] S2.13 Asset, stablecoin and bridge registry: Production check of the bridge registry. Circle's USDC on Algorand, Aptos, NEAR, Stellar, Sui and XRPL is not in the list yet; Tether's page was not reviewed again.
- [ ] S2.14 Smart account, sponsored transaction and settlement normalisation: Production check. Aggregated bundles and contracts that pack signatures in their own format stay "not proven".
- [ ] S2.15.01 Historical price confidence: Owner production check: open a token transaction's USD panel and confirm the confidence column and lowest level
- [ ] S2.15.02 Historical versus current valuation toggle: Production check after the approved merge.
- [ ] S2.15.04 Consolidated wallet balance and volume snapshots: Check time and tokens of a busy wallet on production.
- [ ] S2.16 Provider schema regression and partial coverage confidence: Owner production check of provider agreement, completeness and token anomaly results
- [ ] S2.16.01 Independent provider disagreement: Owner production check on an EVM network after adding a free Blockscout PRO or Etherscan key
- [ ] S2.16.02 Historical data completeness calculator: Owner production check on a Bitcoin address with long history
- [ ] S2.16.03 Token decimal and denomination anomalies: Owner production check on a wallet that received an impostor USDT
- [ ] S2.17.01 Missing transaction reconciliation: Owner production check on an authorized real trace; keep the fetched-page scope (no full chain-history claim).
- [ ] S2.17.02 Duplicate fund accounting: Owner production check on an authorized real trace; keep the fetched-page scope (no full chain-history claim).
- [ ] S2.17.03 Source provenance: Owner review.

### S3 AMLPro Trace

**Independent person or investigator review**

- [ ] S3.7 Path-to-target search (does money from A reach B?): Review by a person outside the project. The history of the wallets was read in part, as the page says.

**Real labelled data or calibration**

- [ ] S3.9 Typed pattern findings: peel chain, fan-in, fan-out, dusting: Thresholds are not calibrated on labelled cases.
- [ ] S3.11.02 Path confidence propagation: The rule is documented, not calibrated on labelled cases. Production check after the approved merge.
- [ ] S3.18 Temporal graph and similarity analytics: No real similar pair seen yet; limits are not calibrated. Production check.

**Owner production check**

- [ ] S3.8 Exposure split: direct, indirect (n hops) and value-weighted exposure: Production check with a signed-in owner
- [ ] S3.10 Victim-to-cluster analysis (common destination of several victims): Production check with a case of the owner.
- [ ] S3.10.01 Multi-victim campaign graph: Owner review.
- [ ] S3.11 Every graph edge opens its evidence; unresolved hops drawn dashed: Production check with a signed-in owner
- [ ] S3.11.01 Observed inferred unverified edge evidence: Owner review.
- [ ] S3.12 Investigation snapshot: freeze graph plus evidence digest into a case: Production check with a signed-in owner
- [ ] S3.13 Compare several wallets or alternative paths side by side: Production check on Ethereum. Only the newest pages of each history are compared.
- [ ] S3.14 Bounded one-click forensic investigation: Production check on an Ethereum wallet and with a sanctions list. The other side of a bridge is not followed.
- [ ] S3.15 Advanced path filters and fund reconciliation: Owner production check
- [ ] S3.15.01 Alternative fund attribution models: Owner production check
- [ ] S3.15.02 Investigation dead-end classifier: Owner production check
- [ ] S3.15.03 Privacy-enhanced transaction visibility assessment: Owner production check
- [ ] S3.15.04 Exposure-to-fund-path drill-down: Owner production check
- [ ] S3.16 Bitcoin clustering and dynamic entity profiles: Production check with one real correction. Bitcoin only; more than 25 input addresses are left out.
- [ ] S3.17.01 L1/L2 settlement evidence: Check one pair on production.
- [ ] S3.19 Graph studio scalability and replay: Measure on a real phone (S12.20.04).
- [ ] S3.19.04 Offline graph workspace: Production check, and open it in Firefox and Safari. Draws at most 300 addresses.
- [ ] S3.19.05 Transaction split-view investigation: Owner check on production.
- [ ] S3.20 Stolen-fund response workflow: Owner production check
- [ ] S3.20.01 Case-linked Live Pursuit: Owner production check
- [ ] S3.22 Investigator source/use-of-funds productivity: Owner production check
- [ ] S3.22.01 First funder: Owner production check
- [ ] S3.22.02 Source of funds: Owner production check
- [ ] S3.22.03 Use of funds: Owner production check
- [ ] S3.22.04 Exchange endpoint confidence: Owner production check
- [ ] S3.22.05 Private wallet tags: Owner production check
- [ ] S3.22.06 Graph templates: Owner production check
- [ ] S3.22.07 Destination investigation priority: Owner production check

### S4 AMLPro Explorer

**Independent person or investigator review**

- [ ] S4.7.01 Contract source confidence: Review wording with investigators.
- [ ] S4.11.02 NFT collection risk profile: Review wording with investigators.

**Real labelled data or calibration**

- [ ] S4.11.01 Honeypot indicators with false-positive safeguards: Custom function names can be missed; not calibrated on labelled tokens.
- [ ] S4.11.05 NFT wash-trading indicators: Not calibrated on labelled cases; one token at a time.

**Owner production check**

- [ ] S4.6 Three views per transaction: plain-language summary, decoded technical view, raw provider response: Production check with a signed-in owner
- [ ] S4.8 NFT transfers (ERC-721/1155) in transaction and wallet views: Check a real ERC-721 and ERC-1155 transfer on production.
- [ ] S4.9 Transaction digital twin expansion: Owner production check: open an Ethereum transaction that called a proxy, press Trace execution and then Contract versions at this block
- [ ] S4.10 Advanced transaction search and comparison: Owner check on production.
- [ ] S4.10.01 Transaction replacement and cancellation history: Check a real EVM speed-up and cancellation.
- [ ] S4.10.02 Transaction evidence comparison report: Owner production check
- [ ] S4.10.03 Transaction preview without full screening: Owner decision: should a preview use the quota?
- [ ] S4.11 Token and NFT intelligence: Copies of NFT collections and of tokens outside the short lists are not recognised; holder balances below the first page are not read. Production check.
- [ ] S4.12 Pre-signing safety preview: Production check.
- [ ] S4.12.01 Permit and Permit2 risk: Production check after the approved merge.
- [ ] S4.12.02 Expected versus simulated balance changes: Production check. A signature request (EIP-712) cannot be simulated.
- [ ] S4.12.03 Hidden permission changes: Production check after the approved merge.
- [ ] S4.12.04 Intent mismatch detector: Production check after the approved merge.
- [ ] S4.13 Smart account and signature forensics: EntryPoint v0.8; production check.
- [ ] S4.13.01 EIP-7702 delegation history: The history covers one explorer page and says so; check it on production.
- [ ] S4.14 Historical portfolio and contract similarity: Production check. Old states depend on free nodes; past values in US dollars are not given.
- [ ] S4.15 Contract privilege and upgrade forensic workbench: Owner review of one contract.
- [ ] S4.15.01 ABI export: Check with a verified contract in production.
- [ ] S4.15.02 Proxy upgrade timeline: Check a full history in production.
- [ ] S4.15.06 Ownership history: Check a full history in production.

### S5 AMLPro DeFi

**Real labelled data or calibration**

- [ ] S5.9.01 Suspicious liquidity withdrawal evidence: Production check. No Uniswap V4, Balancer or Curve; LP locks not checked; the 10% limit is not calibrated; old blocks depend on public nodes.
- [ ] S5.10.05 NFT mint and privileged-control monitoring: The limit is fixed and not calibrated; ERC-1155 mints are not counted.
- [ ] S5.11.02 Stablecoin peg and supply anomalies: The supply comparison starts one day after the first reading. Limits are not calibrated.

**Owner production check**

- [ ] S5.4 Versioned protocol registry: address, chain, type, deployment source, verification method, last reviewed, confidence: Production check with a signed-in owner
- [ ] S5.5 DeFi activity narrative: technical events as a readable story with evidence references: Production check with a signed-in owner
- [ ] S5.6 Flash-loan and aggregator route explanation: Check a real flash loan on production.
- [ ] S5.7 Known exploit indicators (public exploit addresses and patterns): Production check with a signed-in owner
- [ ] S5.8 Protocol dependency and security observatory: Owner review of one protocol.
- [ ] S5.8.01 Protocol dependency graph: Production check. Roles, mappings and unusual getters are not found; large protocols reach the 40-address limit.
- [ ] S5.8.02 Protocol contagion indicators: Production check. Dependencies beyond the limits can be missed; amounts at risk are not measured.
- [ ] S5.8.04 Protocol counterparty risk dashboard: Production check with a sanctions list. At most 40 addresses and 6 feeds; control events of about 50,000 blocks.
- [ ] S5.10 Advanced protocol activity: Production check of the exact shares from the explorer.
- [ ] S5.10.01 Tokenised real-world asset intelligence: Production check. Compare the addresses with the issuers' documentation; other networks are not covered.
- [ ] S5.10.02 Restaking and liquid-staking exposure: Production check. Compare the address list with the issuers' documentation; no osETH or ezETH rate; no positions inside other protocols.
- [ ] S5.10.03 Token vesting and unlock analysis: Production check. Older TokenVesting and claim contracts are not read; Sablier gives no future amounts.
- [ ] S5.11 Protocol invariant and stablecoin monitoring: Production checks of the parts.
- [ ] S5.11.01 Oracle divergence: Production check. Uniswap V3 only; a pool is found automatically only for a network's own coin in USD. The Feed Registry address was not checked against the publisher's documentation.
- [ ] S5.11.03 Bridge reserve reconciliation: Production check. ETH, custom gateways and other bridges are not covered; the cause of a difference is not shown.
- [ ] S5.11.04 Protocol invariant testing: Production check. Five forms only; a broken rule was only tested with fixtures.
- [ ] S5.12 DAO governance and treasury investigation: Owner review of one DAO from proposal to payment.
- [ ] S5.12.02 Treasury flows: Safe and Aragon payments are not linked; check on production.
- [ ] S5.12.05 Voting concentration: Check on production.
- [ ] S5.12.06 Control alerts: No real alert has been seen on production yet.
- [ ] S5.12.07 Multisig threshold alerts: Review with a real Safe.
- [ ] S5.12.08 DAO treasury reconciliation report: Only Ethereum was tried; check on production.

### S6 AMLPro Monitor

**Real labelled data or calibration**

- [ ] S6.9.01 Dust suppression: Review with real alert volumes.
- [ ] S6.9.02 Poisoning suppression: Review with real alert volumes.
- [ ] S6.9.03 Analyst override: Review with real alert volumes.
- [ ] S6.14.09 Rolling transaction-window analysis: Limits are not calibrated.

**Owner production check**

- [ ] S6.7 In-app notification bell for every user (open alerts; sign-up requests for admins): Owner production check with the authorized test account; verify ordinary user alerts and Super Admin sign-up requests without exposing private case data.
- [ ] S6.8 Monitoring health centre: last and next check, missed runs, retries, measured alert delay: Production check with a signed-in owner
- [ ] S6.8.01 Monitoring outage impact assessment: Production check with a watch, an alert or a case of the owner.
- [ ] S6.9 Alert grouping and prioritisation (severity, evidence strength, exposure, freshness) with analyst override: Production check with a signed-in owner
- [ ] S6.10 Sanctions-change alert: a new designation matches a watched or previously screened address: Owner production check after the next OFAC update that adds an address
- [ ] S6.11 Risk-change alert when new evidence moves a watched wallet to a higher band: Owner production check on a watched wallet whose risk band rises
- [ ] S6.12 Measured alert latency per network (block time to alert time): Owner production check: Control centre → Data shows Alert delay once alerts exist
- [ ] S6.13 Expanded watch targets: Production check with a watch of the owner.
- [ ] S6.13.01 Supported pre-confirmation monitoring: Production check with a watch of the owner.
- [ ] S6.13.03 Governance proposal risk alerts: No scheduled alert has been seen on production.
- [ ] S6.13.04 Shared team watchlists: Owner production check
- [ ] S6.14 Behavioural and multi-event detection: Owner production check on an active watched wallet; tune thresholds from analyst feedback
- [ ] S6.14.01 Exchange endpoint alerts: Owner production check
- [ ] S6.14.02 Dormant wallet reactivation: Owner production check
- [ ] S6.14.03 Risky new counterparty: Owner production check
- [ ] S6.14.04 Velocity: Owner production check
- [ ] S6.14.05 Bridge alerts: Owner production check
- [ ] S6.14.08 Coordinated wallet activity: Owner production check
- [ ] S6.14.10 Transaction structuring indicators: Owner production check
- [ ] S6.14.11 Rapid pass-through indicators: Production check with a watch of the owner.
- [ ] S6.15 Adaptive quota-aware monitoring: Owner production check: run summary shows deferred counts once quiet watches exist
- [ ] S6.15.01 Incident-specific temporary monitoring: Owner production check
- [ ] S6.16 Rule versioning and backtesting: Owner production check: test a draft rule after some screenings; reviewed effectiveness from analyst dispositions
- [ ] S6.16.01 Configurable behavioural rule builder: Owner production check
- [ ] S6.16.02 AND/OR rule combinations: Owner production check
- [ ] S6.16.03 Customer-specific monitoring thresholds: Owner check on production.
- [ ] S6.17 Crime early warning network: Owner production check when a verified scam label is added for a known counterparty
- [ ] S6.17.01 Threat feed freshness: Owner production check
- [ ] S6.17.02 Campaign alert deduplication: Production check with a real campaign; repeats on the same wallet alone are still sent.
- [ ] S6.18 Response and delivery reliability: Owner production check with a real Slack, Discord, Telegram or webhook channel
- [ ] S6.18.01 Alert acknowledgement and escalation: Owner production check
- [ ] S6.18.02 Case-specific alert escalation: Owner check on production.
- [ ] S6.18.03 Microsoft Teams integration: Send one test alert to a real Teams channel; the owner has to make the link.
- [ ] S6.18.04 Monitoring evidence delivery history: Owner production check
- [ ] S6.19 KYT rescreening, low-noise alerts and evidence-first analyst loop: Owner production check of rescreening, digest, monitor-after-screening and reconciliation
- [ ] S6.19.01 KYT rescreening: Owner production check after the next OFAC update that adds an address
- [ ] S6.19.02 Missed transfer reconciliation: Owner production check on a busy watched address
- [ ] S6.19.03 Daily wallet digest: Owner production check once e-mail delivery is configured
- [ ] S6.19.04 Opt-in monitoring after screening: Owner production check: screen an address and start monitoring it

### S7 AMLPro Risk

**Permission, licence or outside source**

- [ ] S7.22.02 Exchange protocol directory: More names only from licensed or official lists; most entries are mining pools.

**Independent person or investigator review**

- [ ] S7.15.01 Risk factor evidence: Review wording with investigators.

**Real labelled data or calibration**

- [ ] S7.12 Typology library: documented rules for scam, ransomware, layering and structuring-like patterns: Thresholds are documented, not calibrated on labelled cases.
- [ ] S7.15.03 Authorised cross-case indicators: Check with several real cases.
- [ ] S7.15.09 Behavioural baseline profiling: On the four real wallets tried, none had enough history on the first pages for the comparison; limits are not calibrated.
- [ ] S7.17 Expanded crime typology tests: Production check of the round-trade card. The limits (3 trades each way, 5% kept) are not calibrated.

**Owner production check**

- [ ] S7.8 Sanctions result kept separate from the score: exact / normalised / possible match, basis, list date, review status: Production check with a signed-in owner
- [ ] S7.10 False-positive and disposition workflow: confirm, reject, escalate with reason (audited): Production check with a signed-in owner
- [ ] S7.11 Risk-change history: why and when a score changed: Production check with a signed-in owner
- [ ] S7.13 Attribution correction centre: report a wrong label, review queue, versioned labels, notify users who relied on it: Production check with a signed-in owner
- [ ] S7.13.01 Entity attribution dispute and appeal tracking: Check one real correction from report to rechecked wallets on production with the owner.
- [ ] S7.14 Source conflict detection: show both sources when they disagree: Production check with a signed-in owner
- [ ] S7.15 Financial Crime DNA behavioural profile: Owner production check
- [ ] S7.15.02 First funder risk: Owner production check
- [ ] S7.15.06 P2P behavioural indicators: The limits are untested because no known trader wallet was available. Production check.
- [ ] S7.15.08 New-wallet uncertainty: Owner production check
- [ ] S7.16 Advanced exposure and risk propagation safeguards: Production check. CCTP v2, LayerZero and withdrawals to Ethereum stay "unknown beyond the bridge".
- [ ] S7.16.01 Counterparty exposure categories: Owner production check
- [ ] S7.16.02 Risk percentages: Owner production check
- [ ] S7.16.03 Exchange context never automatically reduces risk: Owner production check
- [ ] S7.16.04 Custom risk-tier address lists: Owner production check
- [ ] S7.16.05 Custom-list counterparty exposure alerts: Owner production check
- [ ] S7.16.06 Incoming versus outgoing risk comparison: Owner production check
- [ ] S7.17.01 Configurable jurisdiction policy templates: Owner production check
- [ ] S7.18 Explainable anomaly models and calibration: Production check. Measure again when the practice of the issuer changes; other networks are not measured.
- [ ] S7.18.01 Concept drift monitoring: Read it on production after wallets were checked with risk-0.5.
- [ ] S7.18.02 Risk-score sensitivity analysis: Owner production check
- [ ] S7.19 Attribution expiry and historical risk reconstruction: Owner production checks; UI display of validity and as-of answers
- [ ] S7.19.01 Repeat screening comparison: Owner production check
- [ ] S7.19.02 Historical point-in-time sanctions assessment: Owner production check
- [ ] S7.19.03 Risk assessment expiry and validity: Owner production check
- [ ] S7.20 Public recipient and transaction safety assessment: Owner production check
- [ ] S7.20.01 Token impersonation: Owner production check
- [ ] S7.20.02 Recipient address-poisoning safety: Owner production check
- [ ] S7.21 Unified transaction and wallet KYT investigation workspace: Owner review with real screenings.
- [ ] S7.21.01 Wallet KYT: Owner production check: screen one active wallet with the exposure check on and compare the source and use shares with its wallet profile
- [ ] S7.21.02 Transaction KYT: Owner production check: screen one transaction twice, confirm the transaction result, the earlier screening listed and flagged participants in the Screening queue
- [ ] S7.21.03 Deposit screening: Owner production check: screen one known deposit transaction with your deposit address and confirm the senders, received amount and saved history
- [ ] S7.21.04 Withdrawal screening: Owner production check: screen one withdrawal destination and confirm the result, review answer and saved history
- [ ] S7.21.05 Unknown versus low risk: Owner production check: export a report and attach an incomplete screening to a case on a real address.
- [ ] S7.21.06 Case integration: Owner production check: screen an address and a transaction, add both to a case, open the case evidence and confirm source, screening time and limits
- [ ] S7.21.07 KYT report export: Owner production check: on a Pro account download a JSON and a CSV report of one address screening and one deposit screening and confirm the result, reviews and limits
- [ ] S7.21.08 Disposition: Owner production check: record a hold and a reject on a saved deposit screening and confirm the audit entries.
- [ ] S7.21.09 Analyst-approved risk decision record: Owner production check: accept risk on a finding with a second investigator approving; confirm the KYT report lists the approval.
- [ ] S7.21.10 Customer-specific risk policies: Owner production check: set a 7-day policy holding High-Risk Exposure on a test customer and confirm the outcome, window and version history.
- [ ] S7.21.11 Customer-level consolidated risk: Owner production check: open a customer with one sanctioned withdrawal screening and one unscreened address and confirm the consolidated result, drivers and coverage.
- [ ] S7.21.12 Bulk screening from CSV and authorised documents: Owner production check: read a Word or Excel file with test addresses, use them on one network and confirm the batch results and the remaining search allowance
- [ ] S7.21.13 Risk-ranked screening queue: Owner production check: screen several addresses, confirm the order, record a review and confirm the entry leaves the queue
- [ ] S7.22 Source-backed entity attribution and organisation intelligence: Owner check on production.
- [ ] S7.22.01 Entity dashboard: Owner production check
- [ ] S7.22.03 Private entity groups: Owner production check
- [ ] S7.22.04 Confidence history: Owner production check
- [ ] S7.22.06 Counterparty investigation dossier: Owner production check
- [ ] S7.22.07 Granular sub-entity exposure: Owner production check

### S8 AMLPro Cases and workspace (AMLPro Cases and Workspace)

**Real labelled data or calibration**

- [ ] S8.7.01 Customer monitoring case timeline: Production check in a real case.
- [ ] S8.9 Forensic report builder: executive summary, methodology, limitations, transaction table, graph, appendix: Read a report of a real case with its investigator.
- [ ] S8.11 Cross-case intelligence: shared wallets and destinations across cases the user may see: Production check with several real cases.
- [ ] S8.11.01 Multi-victim campaign case linking: Check with several real cases; the same EVM address on two networks is not connected.
- [ ] S8.12 Chain of custody: who viewed, exported or changed each evidence item: Check the record of a real case on production. Opening a case is not recorded.
- [ ] S8.19 Professional client case intake, referral packets and report authenticity: Owner/production: run one real case through intake, triage, receipt extraction, loss schedule with on-chain check, exhibits and a referral draft; no automatic freeze or filing.
- [ ] S8.19.02 Case triage: Owner/production: triage one real case after its intake; then receipt extraction (S8.19.03).
- [ ] S8.19.05 Loss calculation: Owner/production: record a real case loss schedule; then exhibit register (S8.19.06).
- [ ] S8.19.06 Exhibit register: Owner/production: register exhibits on a real case; then exchange preservation packet (S8.19.07) citing exhibit numbers.
- [ ] S8.19.07 Exchange preservation packet: Owner/production: draft one packet on a real case and review the text before any manual sending; then police referral documentation (S8.19.08) and authority response tracking (S8.19.09).
- [ ] S8.19.08 Police referral documentation: Owner/production: draft one referral document on a real case and review the text before any manual filing; then report revisions (S8.19.10).
- [ ] S8.20.01 Authorised message importer: Check on production with a real case and its investigator.
- [ ] S8.20.03 Media provenance metadata: Check on production with a real case and its investigator.
- [ ] S8.20.04 Deepfake uncertainty assessment: Check on production with a real case. Sound and video are not read.
- [ ] S8.20.05 Message evidence revision history: Check on production with a real case and its investigator.
- [ ] S8.20.06 Message-level evidence fingerprinting: Check on production with a real case and its investigator.

**Owner production check**

- [ ] S8.6 Evidence ledger: ID, type, source, capture/retrieval/publication time, raw snapshot, hash, analyst, verification status, limitations, linked findings: Production check with a signed-in owner
- [ ] S8.7 Unified case timeline: chain events, alerts, OSINT, analyst actions and decisions: Production check with a signed-in owner
- [ ] S8.8 Decision log with disposition reasons and reviewer sign-off: Production check with a signed-in owner
- [ ] S8.8.01 Mandatory human review gate: Production check with a watch, an alert or a case of the owner.
- [ ] S8.8.02 Bulk alert assignment and disposition: Production check with a watch, an alert or a case of the owner.
- [ ] S8.9.01 Interactive forensic report: Owner review.
- [ ] S8.9.02 Risk policy breach report: Check on production.
- [ ] S8.10 Digitally signed reports (Ed25519, published verification key); until then reports are called hash-verifiable: Owner production check: export a case report as JSON and verify it at /verify-report
- [ ] S8.11.02 Alert-to-case automatic grouping: Owner production check
- [ ] S8.13 Reproducible evidence dependency graph: Owner production check
- [ ] S8.13.01 Independent report reproduction package: Check the signature page with a real bundle on production; the PowerShell command was not run.
- [ ] S8.14 Evidence manifest and selective disclosure: Owner production check
- [ ] S8.14.01 Evidence tampering and manifest verification: Owner production check
- [ ] S8.15 Incident and victim response workspace: Owner production check
- [ ] S8.15.01 Emergency incident checklist: Owner production check
- [ ] S8.15.02 Recovery outcome ledger: Owner production check
- [ ] S8.16 Forensic interoperability: Owner production check: open a downloaded GraphML in Gephi or yEd
- [ ] S8.16.01 Offline forensic case bundles: Owner review: viewers of a case may download it, as they may already download the report and the evidence.
- [ ] S8.17 Case collaboration and quality gates: Owner production checks of the S8.17 panels
- [ ] S8.17.01 Secure evidence requests: Owner production check
- [ ] S8.17.02 Client updates: Owner production check
- [ ] S8.17.03 Tasks and deadlines: Owner production check
- [ ] S8.17.04 Analyst time records: Owner production check
- [ ] S8.17.05 Evidence redaction preview: Owner production check
- [ ] S8.17.06 Investigation Kanban board: Owner production check
- [ ] S8.17.07 Legal deadline calendar: Owner production check
- [ ] S8.17.08 Client billing and invoice records: Owner production check
- [ ] S8.17.09 Client investigation progress portal: Owner production check
- [ ] S8.18 Jurisdiction-aware report templates: Compliance owner review of the jurisdiction notes against current official guidance
- [ ] S8.19.01 Client intake: Owner/production: record one real client intake on a case; then case triage (S8.19.02) built on the intake's missing details and checks.
- [ ] S8.19.03 Receipt extraction: Owner/production: read one real receipt on a case, prefill a loss entry and check it on-chain.
- [ ] S8.19.04 On-chain verification: Owner/production: check one real loss entry's transaction on Ethereum or TRON; then client intake (S8.19.01).
- [ ] S8.19.09 Authority response tracking: Owner/production: record a real referral and its updates; then police referral documentation (S8.19.08).
- [ ] S8.19.10 Report revisions: Owner production check
- [ ] S8.19.11 Investigation report comparison: Owner production check
- [ ] S8.19.12 Investigation scope and engagement record: Owner/production: record a real engagement scope and client acknowledgement; then counsel referral tracker (S8.19.16).
- [ ] S8.19.13 Confirmed estimated and unknown loss reconciliation: Owner/production check; include the schedule in the case report with S8.19.10 report revisions.
- [ ] S8.19.14 Public report authenticity checker: Owner/production: verify one real signed export at /verify-report; then remaining S8.19 subtasks.
- [ ] S8.19.15 Exchange preservation priority queue: Owner production check
- [ ] S8.19.16 Counsel referral tracker: Owner/production: record a real counsel referral; then client intake (S8.19.01).
- [ ] S8.20 Authorised message and screenshot evidence extraction: Production check.
- [ ] S8.20.02 Screenshot extraction: Production check with a real screenshot. Photos of screens, Hindi, Firefox, Safari and real phones are not checked.

### S9 AMLPro Assistant and LLM engine (AMLPro Assistant and LLM Engine)

**Permission, licence or outside source**

- [ ] S9.14.07 Counterparty due-diligence assistant: Wallet checks only: identity, ownership and licences are not checked. Check with real records.

**Independent person or investigator review**

- [ ] S9.5.02 Natural-language rule drafting: English only. Time windows, counts, money values and named addresses cannot be drafted, because the rules do not support them. Try with sentences from real investigators.
- [ ] S9.14.06 AI abstention on insufficient evidence: Review with investigators.

**Real labelled data or calibration**

- [ ] S9.9.01 Investigation handover checklist: Production check in a real case.
- [ ] S9.10.01 Local deterministic investigation agents: Try one checklist on a real case.
- [ ] S9.14.04 Client-friendly explanation: Read by an investigator and a client on a real case. English only.
- [ ] S9.14.05 Analyst-approved reusable playbooks: Use one checklist on a real case.

**Owner production check**

- [ ] S9.5 Natural-language query to structured investigation ("transfers over 10 ETH to exchanges after 1 March"): Owner production check; querying live transfers ('over 10 ETH to exchanges') needs a transaction index and is future scope
- [ ] S9.6 Explain a wallet, transaction or selected graph path with evidence IDs: Production check with a signed-in owner
- [ ] S9.6.02 Behavioural alert explanation: Production check with a watch, an alert or a case of the owner.
- [ ] S9.7 Next-step suggestions from evidence gaps: Production check with a signed-in owner
- [ ] S9.7.01 Missing path detection: Production check.
- [ ] S9.8 Report narrative drafting with citations into the STR draft: Owner production check
- [ ] S9.9 Analyst handover summary (done, open questions, next steps): Production check with a signed-in owner
- [ ] S9.10 Bounded read-only investigation copilot: Owner production check
- [ ] S9.11 Multi-perspective evidence review: Owner production check
- [ ] S9.11.01 Evidence contradiction checker: Owner production check
- [ ] S9.11.02 Independent hypothesis reviewer: Check with a second-source result on production.
- [ ] S9.12 Alert triage and victim guidance: Owner review of the checklist wording; production check of the triage button and /report guidance
- [ ] S9.13 AI governance and deterministic fallback: Owner production check with a configured free-tier model (or confirm AI stays off and the handover is used)
- [ ] S9.13.01 Imported intelligence prompt-injection safeguards: Owner production check with a hosted free-tier model, once one is configured
- [ ] S9.13.02 False attribution detection: Owner production check with a hosted free-tier model, once one is configured
- [ ] S9.13.03 Uncertainty explanation: Owner production check: open a case handover and confirm the section
- [ ] S9.13.04 Analyst feedback rule improvement: Owner production check: rate one check and see it in the admin summary
- [ ] S9.14 Guided investigator workflow and report quality review: Owner production check
- [ ] S9.14.01 Investigation checklist: Owner production check
- [ ] S9.14.02 Alternative hypotheses: Owner production check
- [ ] S9.14.03 Report quality review: Owner production check

### S10 OSINT engine (AMLPro OSINT Engine)

**Permission, licence or outside source**

- [ ] S10.8.01 Public advisory wallet matching: Threat reports need the free abuse.ch key.

**Real labelled data or calibration**

- [ ] S10.6.03 Counterparty compliance-policy dossier: Owner check on a real case.
- [ ] S10.15.07 Authorised message-to-wallet graph: Check on production with a real case and its investigator.
- [ ] S10.15.08 Business counterparty risk comparison: Covers counterparties that are saved as customers. Check with real records.

**Owner production check**

- [ ] S10.5 IP and ASN context (public, rate-limited): Owner production check with a public IP
- [ ] S10.6 Company registry and adverse media from public sources (dated, with corrections): Owner check with live news. Company records are not yet in the case report.
- [ ] S10.6.01 Public company due-diligence dossier: Owner production check
- [ ] S10.6.02 Crypto business licence evidence register: Owner production check
- [ ] S10.7 Entity resolution workbench: possible wallet-domain-company links with confidence and analyst review: Owner production check
- [ ] S10.8 IOC-to-wallet pivots only where a source states the link (e.g. ThreatFox wallet IOCs): Owner: add the free abuse.ch Auth-Key in Control centre → Data providers, then production check
- [ ] S10.9 OSINT monitoring: alert when a watched domain changes (DNS, certificates): Owner production check: watch a test domain; a UI panel for the watch list is a follow-up
- [ ] S10.10 Independent crypto crime knowledge graph: Check on production labels.
- [ ] S10.10.01 Indicator expiry: Owner production check
- [ ] S10.11 Intelligence fusion and campaign correlation: Owner production check; campaign-level correlation across addresses is future scope
- [ ] S10.11.01 Scam infrastructure graph: Owner production check
- [ ] S10.11.02 Campaign infrastructure timeline: Owner production check
- [ ] S10.11.03 Public fraud-as-a-service indicator correlation: Short recordings are refused by the upload rule against web pages, which stays. A real pair of scam sites.
- [ ] S10.12 Intelligence Commons moderation: Owner production check
- [ ] S10.12.01 Threat intelligence poisoning and source reliability: Owner production check
- [ ] S10.13 Threat sharing interoperability: Owner production check; aggregate crime trends stay in Analytics
- [ ] S10.13.01 Approved sharing groups: Owner production check
- [ ] S10.14.03 Public-source disappearance warning: Owner production check
- [ ] S10.14.04 Public intelligence source change history: Read it on production after the second release with this record.
- [ ] S10.15.01 Versioned attribution packs: Owner production check
- [ ] S10.15.02 Domain change timeline: Owner production check
- [ ] S10.15.05 Certificate relationship graph: Read one real pair when the log answers.
- [ ] S10.15.06 Public dependency vulnerability correlation: Same upload limit. Production check.

### S11 Admin control centre

**Owner production check**

- [ ] S11.5 Investigator command centre: global search (wallet, tx, case ID, domain), my tasks, priority alerts, source health, quick actions: Check the stored source-health history on production.
- [ ] S11.5.01 Investigator workload: Owner production check
- [ ] S11.5.02 Organisation risk-policy management: Owner review on production.
- [ ] S11.6 Quality metrics: time to first finding, trace accuracy, alert latency, false-positive rate, monitoring reliability: Owner production check of the Control centre quality tables once real alerts have outcomes
- [ ] S11.6.01 Accuracy and false-positive registers: Owner production check after real alerts have outcomes
- [ ] S11.6.02 Capacity limits register: Owner production check in the Control centre
- [ ] S11.6.03 Rule effectiveness dashboard: Owner production check in the Control centre
- [ ] S11.7 Operational cost and licence command centre: Owner review.
- [ ] S11.7.01 Provider quota exhaustion alerts: Owner production check: Control centre → Data shows the Provider limits section
- [ ] S11.7.02 Free-tier capacity stress testing and admission control: Owner production check: Control centre → Data shows Heavy request capacity
- [ ] S11.8 Independent quality and impact dashboard: Owner production check; add trace accuracy once S13.8 benchmark exists
- [ ] S11.9 Investigator home, membership and operational analytics: Owner production check
- [ ] S11.9.01 Membership consumption: Owner production check
- [ ] S11.9.03 Saved investigations: Owner production check
- [ ] S11.9.04 Monthly customer value statement: Check one month against production.
- [ ] S11.9.05 Agency productivity analytics: Check the figures against production cases.

### S12 Website, design and legal

**Permission, licence or outside source**

- [ ] S12.16.01 Release readiness register: Owner reads it on production. Registration and legal deferrals stay.
- [ ] S12.19 Membership discovery, onboarding and transparent product limits: Owner production check; billing and cancellation terms only when a paid launch is approved

**Independent person or investigator review**

- [ ] S12.10.01 Interactive synthetic investigation demo: Feedback from first-time users.
- [ ] S12.15 Accessible multilingual professional workspace: English only by owner decision of 2026-12-17. A person with a screen reader.
- [ ] S12.15.01 Loading skeleton states: Check with a screen reader and on a slow connection.
- [ ] S12.18.07 Keyboard shortcuts: Owner review; production check with a signed-in account and a screen reader.
- [ ] S12.20.03 WCAG 2.2 AA target: A person with a screen reader.

**Real labelled data or calibration**

- [ ] S12.20.06 Visual regression: Pages with real case data and the public pages are not covered by this script.
- [ ] S12.21.06 AMLPro Cases: feature-level visual transformation (all rows of this tool in the matrix): Picture of the live page with a real case; owner review.
- [ ] S12.21.07 AMLPro Assistant: feature-level visual transformation (all rows of this tool in the matrix): Picture of the live page with a real case; owner review.

**Owner production check**

- [ ] S12.8 Public methodology, data-source and limitations pages, plus "How to read AMLPro findings" panel: Production check with a signed-in owner
- [ ] S12.9 Homepage consolidation: one resources block, one legend, tour shows all 8 modules: Review signed-in owner experience and remaining public information architecture.
- [ ] S12.10 Demo clarity: 2D default, click node/edge for details, "Timeline replay" instead of "4D", illustrative label beside the graph: Production check with a signed-in owner
- [ ] S12.11 Public "Report incorrect attribution" form feeding the correction centre (S7.13): Owner production check: submit a test report at /correction and review it
- [ ] S12.12.01 Public platform status and incident history: Owner production check: open /status
- [ ] S12.12.02 API documentation and safe integration sandbox: Owner production check: call the sandbox with a token
- [ ] S12.13 Simpler navigation with three entry paths: Investigate, Screen, Build a case: Check signed-in destination, global search and retained context for all three paths.
- [ ] S12.13.01 Explorer Trace Risk Cases handoff: Owner check on live data. A transaction cannot be watched.
- [ ] S12.13.02 Unified screening, monitoring and case workspace: Owner check on live data.
- [ ] S12.14 Public safety portal using existing eight tools: Owner reads the page.
- [ ] S12.16.02 Individual feature acceptance matrix: The owner's decisions per feature.
- [ ] S12.17.01 Premium landing: Owner review.
- [ ] S12.17.02 Interactive blockchain background: Owner review.
- [ ] S12.17.03 KYT page: Owner reads the page.
- [ ] S12.17.04 Entity subsection: Owner reads the page.
- [ ] S12.17.05 Customer solution pages: Owner reads the six pages.
- [ ] S12.17.06 Sample report library: Owner reads both samples; rebuild when the report layout changes.
- [ ] S12.17.07 Trust centre: Owner review of the wording.
- [ ] S12.18.01 Dark light themes: Owner review.
- [ ] S12.18.02 Automatic system theme: Owner review; production check in a browser set to light and to dark.
- [ ] S12.18.03 Typography: Owner review of the larger small labels and of 12 px main text on phones; production check after the merge.
- [ ] S12.18.05 2D optional 3D: Check 3D on a phone without strong graphics.
- [ ] S12.18.06 Empty error states: Production check after the approved merge.
- [ ] S12.19.01 Membership comparison: Owner production check
- [ ] S12.19.02 Onboarding: Owner production check
- [ ] S12.20.01 Mobile: Owner review.
- [ ] S12.20.02 Tablet: Owner review.
- [ ] S12.20.05 Reduced motion: Production check in a browser set to reduce motion after the approved merge; manual check of the 3D views on a phone.
- [ ] S12.20.07 Eight-tool UI acceptance tests: Owner review.
- [ ] S12.21.00 Design system: black, gold and charcoal tokens, typography, cards, KPI tiles, tabs, advanced tables, chart palette, focus states: Owner review of the look.
- [ ] S12.21.01 AMLPro Trace: feature-level visual transformation (all rows of this tool in the matrix): Picture of the live page with real data; owner review.
- [ ] S12.21.02 AMLPro Explorer: feature-level visual transformation (all rows of this tool in the matrix): Picture of the live page with real data; owner review.
- [ ] S12.21.03 AMLPro DeFi: feature-level visual transformation (all rows of this tool in the matrix): Picture of the live page with real data; owner review.
- [ ] S12.21.04 AMLPro Monitor: feature-level visual transformation (all rows of this tool in the matrix): Picture of the live page with a watched wallet; owner review.
- [ ] S12.21.05 AMLPro Risk: feature-level visual transformation (all rows of this tool in the matrix): Picture of the live page with real data; owner review.
- [ ] S12.21.08 AMLPro OSINT: feature-level visual transformation (all rows of this tool in the matrix): Picture of the live page with real data; owner review.
- [ ] S12.21.09 Platform pages: Overview, Central intelligence, Control centre, Network centre, Data transparency, Account security, Audit trail, Users, Analytics, public website, login: Production screenshots against the reference pictures; owner review.
- [ ] S12.21.10 Unified Super Admin command centre (one entry point to central intelligence, users, plans, backups, datasets and platform health): Owner check with production backups and network checks; compare with docs/design/references/02-command-centre.jpg.

### S13 Knowledge and research programme

**Independent person or investigator review**

- [ ] S13.6 Global 50-candidate competitor and academic register: Review by a person; read Dune's pricing in a browser; read prices again before quoting them.
- [ ] S13.8.01 Reproducible test library: Review by a person outside the project.
- [ ] S13.8.03 Adversarial forensic benchmark suite: Review by a person outside the project.
- [ ] S13.8.04 Automated public benchmark regression: Review by a person outside the project.
- [ ] S13.11.01 Investigator productivity benchmark: A trial with consenting investigators is S13.11.

**Owner production check**

- [ ] S13.1 Financial-crime knowledge base: typologies, investigation guides and lessons, kept separate from case evidence: Owner/compliance review of guide wording; add guides as new typologies are needed
- [ ] S13.2.01 Public scam pattern reports: Lists have fixed dates from 2024-11-01 to 2026-12-23. Check the page and its source links after deployment.
- [ ] S13.3 Scenario builder: compare hypotheses with facts, plausible explanations and open questions kept apart: Owner production check; status changes from the UI are a follow-up (API supports them)
- [ ] S13.4 Advanced search and query builder across wallets, transactions, entities, dates and indicators: Owner production check; transaction and entity search remain future scope
- [ ] S13.5 Community contribution: verified scam reports and attribution references through quarantine and review: Owner reads the wording on /report.
- [ ] S13.8.05 Behavioural detection benchmark: Check the new score on production.
- [ ] S13.13 Central Intelligence Database (Super Admin workspace and shared lookup layer): Owner review.

## Engineering follow-ups (no owner step named)

Automatable work or evidence gaps that an agent can close; these do not need the owner.

| ID | Status | Title | Next | Gaps |
|---|---|---|---|---|
| S1.17 | CODE COMPLETE | Security disclosure and AI permission boundaries | One check with a real free model before AI is switched on. Look-alike letters of other alphabets are not recognised. | no production observation written down |
| S2.17 | CODE COMPLETE | Historical value, complete fund-flow accounting and source provenance | Values on past days depend on one free price source (S2.15.03). | no regression test named in the evidence; no production observation written down |
| S3.13.01 | CODE COMPLETE | Alternative fund-flow hypotheses | Give the rules on Ethereum where more history can be read. | no regression test named in the evidence |
| S3.17 | CODE COMPLETE | Cross-chain and multi-asset continuity expansion | More issuer lists; bridges without a readable message ID stay a correlation. | no regression test named in the evidence |
| S3.17.02 | CODE COMPLETE | Bridge message-ID verification | LayerZero v1 and other Wormhole applications stay a correlation. | no production observation written down |
| S3.17.03 | CODE COMPLETE | Cross-chain asset identity resolution | More issuer lists in the registry. | no regression test named in the evidence; no production observation written down |
| S3.18.01 | CODE COMPLETE | Time-aware wallet relationships | The 30 day limit is a design choice. | — |
| S3.19.01 | CODE COMPLETE | Bounded intelligent graph expansion | Spam tokens with ordinary names can still rank, because amounts are not priced. | no production observation written down |
| S3.19.02 | CODE COMPLETE | Saved views | Several named views of one canvas are not offered. | no production observation written down |
| S3.19.03 | CODE COMPLETE | Replay and export | Open one export in Gephi or yEd. | no production observation written down |
| S3.21 | CODE COMPLETE | Independent trace verification | Networks without a node that searches by receiver stay without the received check, and the page says so. | — |
| S4.6.01 | CODE COMPLETE | Human-readable transaction receipt | Receipt wording for transactions with many transfers. | — |
| S4.7 | CODE COMPLETE | Contract inspection: proxy implementation, owner/admin roles, verification status, creation transaction | Diamond proxies and holders of roles. | no regression test named in the evidence |
| S4.11.03 | CODE COMPLETE | NFT buyer/seller transaction patterns | Sales and prices need marketplace data. | no regression test named in the evidence; no production observation written down |
| S4.11.04 | CODE COMPLETE | NFT ownership and transfer timeline | Collections with batch minting. | no regression test named in the evidence; no production observation written down |
| S4.13.02 | CODE COMPLETE | ERC-4337 UserOperation analysis | EntryPoint v0.8 is shown as not verified. | no production observation written down |
| S4.13.03 | CODE COMPLETE | Bundler paymaster beneficiary separation | Only direct handleOps calls show the beneficiary. | no regression test named in the evidence; no production observation written down |
| S4.13.04 | CODE COMPLETE | EIP-712 intent decoding | Marketplace orders are reported as not decoded. | no regression test named in the evidence; no production observation written down |
| S4.14.01 | CODE COMPLETE | Consolidated multi-chain portfolio investigation | Other tokens and non-EVM networks are not included. | — |
| S4.14.02 | CODE COMPLETE | Contract bytecode fingerprint comparison | Finding copies of a contract without a second address needs an index of all contracts, which has no free source. | — |
| S4.15.03 | CODE COMPLETE | Privileged functions | Diamond proxies and role holders are not analysed. | no regression test named in the evidence; no production observation written down |
| S4.15.04 | CODE COMPLETE | Mint pause blacklist controls | Custom function names can be missed. | no regression test named in the evidence; no production observation written down |
| S4.15.05 | CODE COMPLETE | Deployer funding | Transfers inside contract calls and tokens are not covered. | no regression test named in the evidence |
| S5.8.03 | CODE COMPLETE | NFT collection contract security checklist | It lists capabilities; it is not a code audit. | no regression test named in the evidence; no production observation written down |
| S5.9 | CODE COMPLETE | Exploit and economic anomaly intelligence | Related transactions are chosen by the investigator, one network per run. | no production observation written down |
| S5.10.04 | CODE COMPLETE | Stablecoin issuer control-event history | A full history needs an explorer. | no regression test named in the evidence |
| S5.10.06 | CODE COMPLETE | Collection holder concentration analysis | None beyond S4.11. | no regression test named in the evidence; no production observation written down |
| S5.12.01 | CODE COMPLETE | DAO proposals | A public node gives about two weeks per read; no Governor outside Ethereum was found to try. | — |
| S5.12.03 | CODE COMPLETE | Multisig signer history | Without an explorer a node gives about two weeks on Ethereum. | no production observation written down |
| S5.12.04 | CODE COMPLETE | Timelock execution | A list of all waiting operations of one timelock. | — |
| S6.9.04 | CODE COMPLETE | Alert suppression and exception expiry | Merkle Science benchmark: verify overlap and implementation; test and review with permitted data, human oversight, hard quotas and zero additional spending. No payment processing or unauthorised collection. | no production observation written down |
| S6.13.02 | CODE COMPLETE | Smart-account delegation alerts | A change that is undone between two checks is not seen. | no production observation written down |
| S6.14.06 | CODE COMPLETE | Privileged role alerts | Fast networks can need more than the 10 windows read per check. | — |
| S6.14.07 | CODE COMPLETE | Privilege-change correlation | Transfers need a large-amount limit on the watch. | no regression test named in the evidence; no production observation written down |
| S6.14.12 | CODE COMPLETE | Circular fund-flow detection | A real loop through other addresses. | no production observation written down |
| S6.17.03 | CODE COMPLETE | Early-warning lead time | Needs real listings before any figure exists. A High sign is not a prediction of sanctions. | no production observation written down |
| S7.8.01 | CODE COMPLETE | Independent sanctions and behavioural risk reconciliation | Check with an active rule of an organisation. | — |
| S7.15.04 | CODE COMPLETE | Data completeness | None beyond S7.15. | no production observation written down |
| S7.15.05 | CODE COMPLETE | Stablecoin-specific risk | These are shown next to the score; they do not change it. | no production observation written down |
| S7.15.07 | CODE COMPLETE | Campaign Financial Crime DNA | Check with real connected cases. | no production observation written down |
| S7.18.03 | CODE COMPLETE | Behaviour deviation score | Measure again when the practice of the issuer changes; other networks are not measured. | no production observation written down |
| S7.18.04 | CODE COMPLETE | Risk policy impact simulator | The sample is bounded; it is not a full history. | no production observation written down |
| S7.22.05 | CODE COMPLETE | Dated public regulatory references | Add new texts when the lists are updated. | no production observation written down |
| S9.5.01 | CODE COMPLETE | Investigation query cost estimator | Check after live traces; earlier use is recorded only from deployment on. | no production observation written down |
| S9.6.01 | CODE COMPLETE | KYT factor explanation | Review by an investigator. | — |
| S10.14.02 | CODE COMPLETE | Official advisory change detection | No scheduled check: it would have to fetch the pages. | no production observation written down |
| S10.15.03 | CODE COMPLETE | Recovery scam intelligence | English only. No bundled list is specific to recovery scams, so most offers are on no list. | no production observation written down |
| S11.9.02 | CODE COMPLETE | Support tracking | No attachments and no notice of a new answer. Secret detection is pattern-based and can miss one. | no production observation written down |
| S12.18 | CODE COMPLETE | Professional frontend design system and investigation UX | Manual screen-reader pass. | — |
| S12.18.04 | CODE COMPLETE | Colour system | light.css and styles inside pages, if wanted. | no production observation written down |
| S13.2 | CODE COMPLETE | Public case-study walkthroughs from official sources (for example the FBI Bybit 2025 advisory) | Further cases from official sources. | no regression test named in the evidence; no production observation written down |
| S13.9.01 | CODE COMPLETE | Emerging threat register | Next review by the end of March 2027. | no production observation written down |
| S13.9.02 | CODE COMPLETE | Academic research register | Next review by the end of March 2027. | no production observation written down |
| S13.9.03 | CODE COMPLETE | Feature gap register | Next review by the end of March 2027. | no production observation written down |
| S13.9.04 | CODE COMPLETE | Regulatory and behavioural rule register | Next review by the end of March 2027. | no production observation written down |
| S13.10 | CODE COMPLETE | Competitor feature parity and commercial permission register | Public statements only, no hands-on test. Read prices again before use. | no regression test named in the evidence; no production observation written down |
| S13.10.01 | CODE COMPLETE | Independent competitor comparison | Statements of the makers, not a test of their products. | no regression test named in the evidence; no production observation written down |
| S13.10.02 | CODE COMPLETE | Membership pricing comparison | Read prices again before use. | no regression test named in the evidence; no production observation written down |
| S13.10.03 | CODE COMPLETE | Competitor matrix | Repeat when a product changes. | no regression test named in the evidence; no production observation written down |

## Entries without a named regression test

The evidence names no test file. Either the evidence needs the test reference, or a regression test is missing.

| ID | Status | Title |
|---|---|---|
| S1.10 | CODE COMPLETE | Retention controls for cases and reports (evidence vault already has retention and legal hold) |
| S1.12 | CODE COMPLETE | Case-level permissions (share a case with named teammates only) |
| S2.7 | CODE COMPLETE | Per-network capability matrix (address, balance, history, tokens, trace, call trace, decoding, cross-chain, monitoring) driven by tests |
| S2.8 | CODE COMPLETE | Data-quality and source-health centre: last successful sync, latest block, lag, provider errors, failed jobs |
| S2.8.01 | CODE COMPLETE | Evidence freshness indicator |
| S2.10 | CODE COMPLETE | Reorg and finality handling in history and monitoring (confirmations per network) |
| S2.15 | CODE COMPLETE | Historical prices and balance reconstruction |
| S2.15.02 | CODE COMPLETE | Historical versus current valuation toggle |
| S2.17 | CODE COMPLETE | Historical value, complete fund-flow accounting and source provenance |
| S2.17.01 | CODE COMPLETE | Missing transaction reconciliation |
| S2.17.02 | CODE COMPLETE | Duplicate fund accounting |
| S3.11 | CODE COMPLETE | Every graph edge opens its evidence; unresolved hops drawn dashed |
| S3.12 | CODE COMPLETE | Investigation snapshot: freeze graph plus evidence digest into a case |
| S3.13.01 | CODE COMPLETE | Alternative fund-flow hypotheses |
| S3.15.04 | CODE COMPLETE | Exposure-to-fund-path drill-down |
| S3.17 | CODE COMPLETE | Cross-chain and multi-asset continuity expansion |
| S3.17.01 | CODE COMPLETE | L1/L2 settlement evidence |
| S3.17.03 | CODE COMPLETE | Cross-chain asset identity resolution |
| S3.22.02 | CODE COMPLETE | Source of funds |
| S3.22.03 | CODE COMPLETE | Use of funds |
| S3.22.05 | CODE COMPLETE | Private wallet tags |
| S3.22.07 | CODE COMPLETE | Destination investigation priority |
| S4.6 | CODE COMPLETE | Three views per transaction: plain-language summary, decoded technical view, raw provider response |
| S4.7 | CODE COMPLETE | Contract inspection: proxy implementation, owner/admin roles, verification status, creation transaction |
| S4.10.03 | CODE COMPLETE | Transaction preview without full screening |
| S4.11.01 | CODE COMPLETE | Honeypot indicators with false-positive safeguards |
| S4.11.02 | CODE COMPLETE | NFT collection risk profile |
| S4.11.03 | CODE COMPLETE | NFT buyer/seller transaction patterns |
| S4.11.04 | CODE COMPLETE | NFT ownership and transfer timeline |
| S4.11.05 | CODE COMPLETE | NFT wash-trading indicators |
| S4.12.01 | CODE COMPLETE | Permit and Permit2 risk |
| S4.12.03 | CODE COMPLETE | Hidden permission changes |
| S4.12.04 | CODE COMPLETE | Intent mismatch detector |
| S4.13 | CODE COMPLETE | Smart account and signature forensics |
| S4.13.03 | CODE COMPLETE | Bundler paymaster beneficiary separation |
| S4.13.04 | CODE COMPLETE | EIP-712 intent decoding |
| S4.15 | CODE COMPLETE | Contract privilege and upgrade forensic workbench |
| S4.15.01 | CODE COMPLETE | ABI export |
| S4.15.02 | CODE COMPLETE | Proxy upgrade timeline |
| S4.15.03 | CODE COMPLETE | Privileged functions |
| S4.15.04 | CODE COMPLETE | Mint pause blacklist controls |
| S4.15.05 | CODE COMPLETE | Deployer funding |
| S4.15.06 | CODE COMPLETE | Ownership history |
| S5.4 | CODE COMPLETE | Versioned protocol registry: address, chain, type, deployment source, verification method, last reviewed, confidence |
| S5.5 | CODE COMPLETE | DeFi activity narrative: technical events as a readable story with evidence references |
| S5.7 | CODE COMPLETE | Known exploit indicators (public exploit addresses and patterns) |
| S5.8 | CODE COMPLETE | Protocol dependency and security observatory |
| S5.8.03 | CODE COMPLETE | NFT collection contract security checklist |
| S5.10.04 | CODE COMPLETE | Stablecoin issuer control-event history |
| S5.10.05 | CODE COMPLETE | NFT mint and privileged-control monitoring |
| S5.10.06 | CODE COMPLETE | Collection holder concentration analysis |
| S5.11 | CODE COMPLETE | Protocol invariant and stablecoin monitoring |
| S5.12 | CODE COMPLETE | DAO governance and treasury investigation |
| S5.12.05 | CODE COMPLETE | Voting concentration |
| S5.12.06 | CODE COMPLETE | Control alerts |
| S5.12.08 | CODE COMPLETE | DAO treasury reconciliation report |
| S6.8 | CODE COMPLETE | Monitoring health centre: last and next check, missed runs, retries, measured alert delay |
| S6.8.01 | CODE COMPLETE | Monitoring outage impact assessment |
| S6.9 | CODE COMPLETE | Alert grouping and prioritisation (severity, evidence strength, exposure, freshness) with analyst override |
| S6.13.03 | CODE COMPLETE | Governance proposal risk alerts |
| S6.14.07 | CODE COMPLETE | Privilege-change correlation |
| S6.19 | CODE COMPLETE | KYT rescreening, low-noise alerts and evidence-first analyst loop |
| S7.8 | CODE COMPLETE | Sanctions result kept separate from the score: exact / normalised / possible match, basis, list date, review status |
| S7.10 | CODE COMPLETE | False-positive and disposition workflow: confirm, reject, escalate with reason (audited) |
| S7.11 | CODE COMPLETE | Risk-change history: why and when a score changed |
| S7.13 | CODE COMPLETE | Attribution correction centre: report a wrong label, review queue, versioned labels, notify users who relied on it |
| S7.14 | CODE COMPLETE | Source conflict detection: show both sources when they disagree |
| S7.15.03 | CODE COMPLETE | Authorised cross-case indicators |
| S7.15.06 | CODE COMPLETE | P2P behavioural indicators |
| S7.18 | CODE COMPLETE | Explainable anomaly models and calibration |
| S7.19 | CODE COMPLETE | Attribution expiry and historical risk reconstruction |
| S7.20.01 | CODE COMPLETE | Token impersonation |
| S7.22.01 | CODE COMPLETE | Entity dashboard |
| S7.22.04 | CODE COMPLETE | Confidence history |
| S7.22.07 | CODE COMPLETE | Granular sub-entity exposure |
| S8.7 | CODE COMPLETE | Unified case timeline: chain events, alerts, OSINT, analyst actions and decisions |
| S8.8 | CODE COMPLETE | Decision log with disposition reasons and reviewer sign-off |
| S8.8.01 | CODE COMPLETE | Mandatory human review gate |
| S8.16.01 | CODE COMPLETE | Offline forensic case bundles |
| S8.17 | CODE COMPLETE | Case collaboration and quality gates |
| S8.17.06 | CODE COMPLETE | Investigation Kanban board |
| S8.19 | CODE COMPLETE | Professional client case intake, referral packets and report authenticity |
| S9.7 | CODE COMPLETE | Next-step suggestions from evidence gaps |
| S9.9 | CODE COMPLETE | Analyst handover summary (done, open questions, next steps) |
| S9.11.02 | CODE COMPLETE | Independent hypothesis reviewer |
| S9.13 | CODE COMPLETE | AI governance and deterministic fallback |
| S10.11.03 | CODE COMPLETE | Public fraud-as-a-service indicator correlation |
| S10.14.03 | CODE COMPLETE | Public-source disappearance warning |
| S10.15.06 | CODE COMPLETE | Public dependency vulnerability correlation |
| S11.5 | CODE COMPLETE | Investigator command centre: global search (wallet, tx, case ID, domain), my tasks, priority alerts, source health, quick actions |
| S11.6 | CODE COMPLETE | Quality metrics: time to first finding, trace accuracy, alert latency, false-positive rate, monitoring reliability |
| S11.7 | CODE COMPLETE | Operational cost and licence command centre |
| S12.8 | CODE COMPLETE | Public methodology, data-source and limitations pages, plus "How to read AMLPro findings" panel |
| S12.9 | CODE COMPLETE | Homepage consolidation: one resources block, one legend, tour shows all 8 modules |
| S12.10 | CODE COMPLETE | Demo clarity: 2D default, click node/edge for details, "Timeline replay" instead of "4D", illustrative label beside the graph |
| S12.13 | CODE COMPLETE | Simpler navigation with three entry paths: Investigate, Screen, Build a case |
| S12.15 | CODE COMPLETE | Accessible multilingual professional workspace |
| S12.16.02 | CODE COMPLETE | Individual feature acceptance matrix |
| S12.17.01 | CODE COMPLETE | Premium landing |
| S12.17.02 | CODE COMPLETE | Interactive blockchain background |
| S12.17.07 | CODE COMPLETE | Trust centre |
| S12.18.01 | CODE COMPLETE | Dark light themes |
| S12.19 | CODE COMPLETE | Membership discovery, onboarding and transparent product limits |
| S12.20.03 | CODE COMPLETE | WCAG 2.2 AA target |
| S13.2 | CODE COMPLETE | Public case-study walkthroughs from official sources (for example the FBI Bybit 2025 advisory) |
| S13.8.01 | CODE COMPLETE | Reproducible test library |
| S13.8.05 | CODE COMPLETE | Behavioural detection benchmark |
| S13.10 | CODE COMPLETE | Competitor feature parity and commercial permission register |
| S13.10.01 | CODE COMPLETE | Independent competitor comparison |
| S13.10.02 | CODE COMPLETE | Membership pricing comparison |
| S13.10.03 | CODE COMPLETE | Competitor matrix |
