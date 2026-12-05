# Changelog

## 2026-12-05 — Bind Hyperlane confidence to exact mailbox attribution

- Require independently sourced verified bridge labels on the exact source and destination mailbox contracts that emitted the matching DispatchId/ProcessId events.
- Prevent unrelated bridge-labelled transaction parties from upgrading an arbitrary matching event signature to High confidence.
- Preserve exact message-ID matches as evidence while explicitly marking mailbox attribution unverified; add a regression test and ensure CI runs on the stacked fix branch.

## 2026-12-05 — Wallet-history provenance aggregation

- Aggregate completeness conservatively across every fetched history page; an earlier incomplete page, provider error or remaining cursor keeps the combined history partial.
- Preserve distinct coverage notes, provider/source names and per-page provenance instead of allowing the last page to overwrite earlier limitations.
- Add regression tests for mixed page completeness and pagination-limit behavior.


## 2026-12-05 — Hyperlane message-ID cross-chain correlation

- Decode Hyperlane Mailbox DispatchId and ProcessId receipt events into typed bridge-message evidence.
- Correlate source and destination transactions only on exact message-ID equality, and require independently sourced bridge labels before treating a match as strong evidence.
- Keep message IDs separate from asset movements; mismatches prevent amount/time-only escalation to high confidence.
- Add official Circle CCTP V2 MessageTransmitter/TokenMessenger labels for six EVM networks; amount/time-only CCTP candidates remain Medium at most because this release does not decode an exact CCTP message identifier.
- Tighten confidence so amount/time similarity plus bridge labels cannot produce High confidence without an exact Hyperlane message-ID match.
- Add transaction evidence indexing, UI match details, regression tests and documented limitations.


## 2026-12-05 — Balancer V2 pool history and registry evidence

- Added authenticated bounded pool history by explicit Vault address and pool ID, with a 2,000-block range and 500-log cap.
- Decoded Balancer V2 Swap, PoolBalanceChanged, PoolBalanceManaged, PoolRegistered, TokensRegistered and TokensDeregistered receipt events.
- Added sanctions/label screening, audit logging, UI controls, registry tables, tests and coverage/interpretation notes.
- Kept Vault/pool authenticity, current pool state, LP ownership, decimals and valuation unverified unless independently established.


## 2026-12-05 — Balancer V2 wallet protocol history

- Extended bounded EVM RPC wallet-history queries to find Balancer V2-compatible swaps and indexed PoolBalanceChanged / PoolBalanceManaged events.
- Added per-page and aggregated protocol-history coverage for Balancer swap, liquidity-provider, asset-manager and token-index matches.
- Documented that PoolBalanceChanged token arrays are non-indexed, so token-only wallet matches cannot be discovered by address-topic filtering.
- Preserved partial-history status, provider availability, log caps, block ranges and event-shape limitations.


## 2026-12-05 — Balancer V2 Vault liquidity evidence

- Added strict PoolBalanceChanged and PoolBalanceManaged receipt decoding, including ABI dynamic-array validation, signed raw token deltas, protocol fees and asset-manager accounting deltas.
- Added bounded decoding, transaction party screening, unified protocol evidence indexing, UI coverage, tests and interpretation documentation.
- Kept liquidity-provider, asset-manager and Vault roles distinct; no LP share ownership, token valuation or current pool balance is inferred.


## 2026-12-05 — Balancer V2 Vault swap evidence

- Added strict decoding for Balancer V2 Vault Swap events, preserving pool ID, Vault address, indexed tokenIn/tokenOut and raw amounts.
- Left sender and recipient unknown because they are not emitted in the event; avoided treating the Vault as the underlying pool contract or calling Uniswap pool getters.
- Added sanctions/label screening for observed token and Vault addresses, unified evidence rows, UI coverage, tests and protocol documentation.


## 2026-12-05 — Bounded Uniswap V4 pool history

- Added an authenticated read-only pool history endpoint filtered by PoolManager and indexed pool ID, decoding Swap, ModifyLiquidity and Initialize events across a maximum 2,000-block range.
- Capped returned logs and decoded rows, reported truncation, screened observed nonzero addresses, and audited each inspection.
- Added a wallet investigation UI for analyst-entered PoolManager, pool ID and block range; no current LP ownership, token balance or USD valuation is inferred.


## 2026-12-05 — Uniswap V4 pool initialization evidence

- Added strict decoding for PoolManager Initialize events, preserving pool ID, sorted currencies, fee, tick spacing, hook address and initial pool price/tick fields.
- Displayed zero currency as native currency, and included nonzero currency/hook addresses in transaction screening and unified evidence records.
- Added bounded decoder tests, UI coverage and documentation; initial sqrt price is explicitly not a live quote.


## 2026-12-05 — Uniswap V4 liquidity modification evidence

- Added strict decoding for PoolManager ModifyLiquidity events, preserving pool ID, sender, tick range, signed raw liquidity delta and salt.
- Distinguished positive, negative and zero deltas without inferring token amounts, beneficial position ownership, current liquidity or valuation.
- Added transaction sanctions/label screening, UI coverage, ABI-bound tests and documentation.


## 2026-12-05 — Uniswap V4 singleton swap evidence

- Added strict decoding for Uniswap V4-compatible PoolManager Swap events, preserving pool IDs, sender, signed raw currency deltas, tick, liquidity and fee.
- Kept the V4 recipient unknown because the event does not contain it; did not treat the singleton manager as a pool or infer currency addresses, decimals, prices or USD values.
- Added transaction sanctions/label screening for observed V4 senders and manager contract, UI coverage, ABI-bound tests and documentation.


## 2026-12-05 — Analyst incident intelligence library

- Added authenticated search over Super Admin-accepted community scam reports by network, address, transaction hash and incident type.
- Integrated reviewed incident matches into wallet profiles and transaction investigations; unverified/rejected submissions remain excluded.
- Excluded reporter contact, free-text narrative, claimed loss amounts and private review notes from the analyst search surface; added tests, UI and documentation.

## 2026-12-05 — DEX and lending wallet protocol history

- Extended bounded EVM RPC wallet history with indexed Uniswap V2/V3-compatible Swap and Aave/Compound V3-compatible lending receipt events.
- Kept protocol events separate from token transfer totals; added per-page coverage, transaction/block/log provenance and wallet participant sanctions/label screening.
- Added profile aggregation, UI, regression tests and documentation. Aave Supply/Borrow users present only in non-indexed event data remain undiscoverable by address-topic filters.

## 2026-12-05 — ERC-4626 wallet history fallback

- Added bounded RPC lookup for ERC-4626-compatible Deposit and Withdraw events in EVM wallet history when explorer history is unavailable.
- Kept vault events separate from fungible-token volume totals; exposed raw assets/shares, wallet-relative direction, event coverage and participant sanctions/label screening.
- Aggregated coverage across wallet pages and added regression tests and documentation. Custom vault events and unscanned blocks remain outside coverage.

## 2026-12-05 — Transaction-block ERC-4626 vault metadata

- Resolve ERC-4626 `asset()` and asset/share `decimals()` at the transaction block for up to five unique vaults.
- Display normalized amounts only when the relevant decimals are validated; preserve raw assets/shares and expose partial/unavailable/truncated metadata coverage.
- Added block-scoped enrichment tests, wallet-safe UI display and documentation; no symbols, prices, yield or USD values inferred.

## 2026-12-05 — ERC-4626 vault event intelligence

- Added strict decoding of canonical ERC-4626 Deposit and Withdraw receipt events, preserving sender, owner, receiver, raw assets/shares and log provenance.
- Added vault participants to sanctions screening and risk evidence, plus separate protocol-event coverage in the unified transaction evidence index and UI.
- Added bounded decoder tests and documentation. Asset/share units remain separate; no vault identity, underlying metadata, yield or valuation is inferred.

## 2026-12-05 — EVM wallet NFT history fallback

- Extended explorer-fallback wallet history to query standard ERC-721 and ERC-1155 receipt transfers over bounded recent block windows.
- Preserved token IDs (including zero), raw quantities, transaction/block/log provenance, and aggregated partial coverage across wallet history pages.
- Added explicit provider/log-cap coverage reporting, wallet UI disclosure, regression tests and documentation; native coin transfers remain outside the RPC log fallback.

## 2026-12-05 — Unified EVM transaction evidence index

- Added a single typed evidence index for native value, ERC-20, ERC-721 and ERC-1155 movements, plus approval, DEX and lending protocol events.
- Kept permission/protocol events separate from asset movements to prevent accidental double-counting; raw values, event indices, coverage, malformed counts and truncation remain visible.
- Added authenticated transaction API integration, analyst UI tables, tests and interpretation documentation. Optional execution traces remain separate provider-dependent evidence.

## 2026-12-04 — Cinematic public home page

- New hero, "See Beyond Transactions. Uncover the Hidden Flow.", with a lightweight rotating 3D dotted globe (canvas, no library). It is labelled as an illustration and respects reduced motion.
- Ecosystem sections A/B/C, animated illustrative trace, solutions, and network-coverage cards with real status and counters. Mobile menu, scroll reveals.
- The public networks API no longer reveals setting names (e.g. API-key variable names).
- Dependency: `opentelemetry-api` is capped below 1.46 because that release breaks FastAPI's telemetry. `set-key` now accepts a pasted URL and keeps only the key.

## 2026-12-04 — Canvas-first layout and new public home page

- Public home page redesigned: centred hero, network strip with live-check status, product illustration (clearly marked fictional), use-case cards, feature rows, professional-tools tabs, call-to-action band and a multi-column footer. Still no API or Pricing pages; no testimonials or partner logos (they would be invented).
- Workspace: compact top bar; Overview opens with a large centred search.
- Fund flow canvas: full-height canvas, sidebar auto-shrinks to icons, single toolbar row with Filters and Export menus.

## 2026-12-04 — Optional light theme

- ☀/☾ toggle in the top bar (dark stays the default; remembered per browser). Graph canvases stay dark for contrast. The transaction drawer no longer casts a shadow while closed.

## 2026-12-04 — Investigation workspace shell (master prompt §8)

- Collapsible sidebar, global search on every page (`/` to focus), workspace tabs for recently opened wallets, transactions and canvases, a transaction detail drawer that opens without leaving the page, and an offline banner.

## 2026-12-04 — Graph explorer: the rest of section 11

- Fund flow canvas: **minimap**, **multi-node selection** (Shift+click or box; move, colour or remove together), **collapse/expand branches**, **network** and **risk** filters, and **intelligent highlighting** (risk, top value, most frequent).
- **Ranked paths from root**: all paths up to a chosen hop limit, ranked, each step with transaction evidence and a relationship type (direct transfer, indirect exposure, shared counterparty, inferred relationship, plus verified attribution of the target).
- **PDF export** of the canvas with every address and transfer listed.
- Tests: 369 passing.

## 2026-12-04 — Data providers and API keys in the Control centre

- The Super Admin can set explorer and API keys and RPC URLs from the dashboard. Values are encrypted, never shown again (masked hint only), override the env file, apply immediately and are audited without the value.
- Tests: 367 passing.

## 2026-12-04 — EVM history fallback without an explorer key

- When no explorer API works for an EVM network (for example Polygon or Base without a working Blockscout or Etherscan plan), AMLPro reads **ERC-20 token transfers** for the address from the public RPC (`eth_getLogs`, recent blocks, newest first, more pages on request).
- The history is marked **partial**, and the page says exactly why: native coin transfers are not included, and only the scanned blocks are covered. `verify-networks` shows such networks as PARTIAL with `history=partial: …`. Set `AMLPRO_EVM_RPC_HISTORY=off` to disable the fallback.
- Tests: 364 passing.

## 2026-12-04 — Public website (master prompt §6)

- `/` is now a public website with exactly: Home, Investigate, Features, Networks, Resources, Docs, Report Scam, Login. There are no API or pricing pages or links.
- The Networks section shows all 23 networks with real check results. The search continues in the dashboard after sign-in.
- New public **Report Scam** form. Reports stay UNVERIFIED until the Super Admin accepts them (optionally creating an intelligence record) or rejects them. Honeypot and rate limit included.
- Tests: 362 passing.

## 2026-12-04 — Case links, typed findings, final decision and case report (master prompt §25, §27)

- Cases can link related wallets, transactions and saved investigations (graph snapshots).
- Findings are recorded as verified fact, automated finding, source-backed but unverified, hypothesis or investigator conclusion. The final analyst decision is recorded with its rationale.
- New **Case report** (PDF or JSON) built from the case's stored records. It covers wallets with sanctions and labels, transactions, fund-flow findings with graph drawings, findings by type, evidence with hashes, the decision, the timeline and limitations.
- Tests: 359 passing.

## 2026-12-04 — Intelligence database review workflow (master prompt §16)

- Intelligence records gain new fields: entity, verification status, first identified, effective and removal dates, direct or indirect relationship, analyst notes, and full review history.
- Investigators can now submit sourced records. These stay **pending** and are not used for risk until the Super Admin approves them (optionally correcting the classification) or rejects them in the new **Review queue**.
- Screening shows addresses with pending records as Suspicious / Under Review.
- Tests: 357 passing.

## 2026-12-04 — Address screening (master prompt §15)

- New **Screening** page for up to 25 addresses. Each address gets one of the six statuses from the master prompt (official sanctions match → insufficient data), with reasons, label provenance, direct and indirect exposure, data gaps and freshness. CSV download. "No direct match" is never shown as low risk.
- Tests: 354 passing.

## 2026-12-04 — Token approval investigation (master prompt §19)

- New **Token approvals** card on Wallet intelligence (EVM networks). It covers ERC-20 allowances (unlimited flag), NFT approvals and ApprovalForAll, and Permit2 approvals and permits. It shows active or revoked state from events, the live current allowance, spender labels, and transfers of approved tokens that were sent by someone other than the wallet, linked to the approval when the spender made them. An approval alone is never presented as theft.
- The investigation-gap check still lists approvals as a manual review step on traces.
- Tests: 350 passing.

## 2026-12-04 — Scam network analysis (master prompt §23)

- New **Scam network** page: trace forward from 2–10 victim wallets and list the wallets that received funds from several victims, with the transaction path from each victim, their position in the flow, confidence and alternative explanations. Repeated payout splits (profit sharing) are checked on those wallets. Common ownership is never claimed.
- Tests: 346 passing.

## 2026-12-04 — Super Admin control centre (master prompt §30)

- New **Control centre** page (Super Admin only). It shows accounts, 30-day usage, 7-day security events, networks, sanctions data, monitoring, backups and retention, server errors, configuration warnings and limits, all counted from AMLPro's own records.
- Unhandled server errors are recorded (type and path only), and backups are audited.
- Tests: 343 passing.

## 2026-12-04 — Shared investigations (master prompt §29)

- **Share…** on a saved investigation creates a read-only link to a frozen copy. Options: expiry (1 hour to 30 days), optional password, and whether to include notes. The viewer shows a watermark and a static graph snapshot. Case data is never shared.
- Revoke by the owner or the Super Admin; view counts; every view and refused view is audited. The Super Admin can set the maximum lifetime or turn sharing off (`share_max_days`).
- Tests: 338 passing.

## 2026-12-04 — Monitoring and alerts (master prompt §28)

- Watched addresses get **monitoring rules**: exact sanctions match, high-risk counterparty, large transfer threshold, new counterparty, every transfer; direction and asset filters.
- A background job polls every 15 minutes (`AMLPRO_MONITOR_INTERVAL_MINUTES`), and **Check now** runs on demand. The first check sets a baseline. Coverage and latency are shown in the dashboard; this is not real-time monitoring.
- Alerts can be acknowledged, assigned, resolved, reopened or turned into a **case**. There are notification preferences (in-app always; email when SMTP is configured).
- Tests: 331 passing.

## 2026-12-04 — Investigation gaps and playbooks (master prompt §22, §24)

- Every Auto trace now lists **investigation gaps**, with addresses and a suggested next step. There are 11 checks, including untraced source or destination, unexpanded wallets, bridges not followed, weak attribution, approvals not reviewed, history limits and source errors. There is no completeness percentage (no validated methodology).
- New **Playbooks** page with 10 investigation guides. **Add checklist to case** stores the checklist as an audited case note.
- Tests: 324 passing.

## 2026-12-04 — Investigation assistant: dust, fake tokens, phishing, leads (master prompt §20, §21, §23)

- New **Investigation assistant** card on Wallet intelligence. It runs 10 documented checks:
  - zero-value transfers and look-alike (address-poisoning) addresses;
  - dust deposits;
  - token symbol vs the issuer's official contract;
  - unknown tokens received and never moved;
  - labelled exchange deposits and mixer interaction;
  - repeated identical transfers;
  - repeated payout split ratios (profit sharing);
  - possible laundering path.
- Each lead shows why it was flagged, the rule, the supporting transactions, the evidence, the confidence and its basis, alternative explanations and data gaps. See docs/INVESTIGATION_ASSISTANT.md.
- Tests: 315 passing.

## 2026-12-04 — Wallet history download with quotas (master prompt §14, §30)

- New **History download** page: one network, many wallets (one per line), date/direction/asset filters, preview, then download **CSV**, **Excel** (summary sheet + one sheet per wallet) or a **PDF** summary.
- Partial or failed history is marked per wallet. USD values are never estimated. Every file is hashed and audited.
- Backend quotas, changeable by the Super Admin under **Users → Limits and download quotas**: 3 downloads/month per Investigator, 5 wallets per request, 10 pages per wallet (defaults). Parallel and duplicate requests cannot bypass the quota. Failed downloads do not count.
- New dependency: `openpyxl` (MIT) for Excel files.
- Tests: 305 passing.

## 2026-12-04 — Exactly two roles: Super Admin and Investigator (master prompt §4)

- Roles are now **Super Admin** (exactly one) and **Investigator** (everyone else). The old `admin` / `senior_analyst` / `analyst` roles are gone.
- Database enforcement: the `users` table only accepts the two roles, and a unique index allows only one Super Admin row.
- Existing installations migrate automatically and once at start-up: the oldest active admin becomes the Super Admin, every other account becomes an Investigator. Recorded in the audit trail as `user.roles_migrated`. Passwords, MFA, sessions, cases and evidence are untouched.
- The API can only create Investigators. Roles cannot be changed (no promotion or self-promotion); the Super Admin cannot be deactivated. Bootstrap never creates a second Super Admin.
- MFA is always mandatory for the Super Admin (not only in production).
- Offline Super Admin recovery on the server: `py start_amlpro.py recover-admin` resets MFA (and optionally the password), signs out all sessions and is audited.
- Investigators can now fully manage (edit, close, reopen) cases they own or are assigned; only the Super Admin sees all cases and assigns/reassigns them.
- Super Admin only: sourced address labels and label import, OFAC update, network health checks, evidence legal hold/deletion, users, audit trail.
- Dashboard: removed the public **API docs** link; role names shown as Super Admin / Investigator; user form creates Investigators only.
- Tests: 289 passing (new: role migration, single Super Admin at database level, no promotion, mandatory MFA, offline recovery).

## 2026-12-04 — Canvas features from competitor review (MetaSleuth, Breadcrumbs, Arkham, Chainalysis, GraphSense, MistTrack)

- Start a canvas from a **transaction hash** as well as an address.
- **Analyze options** (MetaSleuth "advanced analyze" style): direction, counterparties per side, token, date window; applied on start and on Expand.
- **PathFinder**: highlight the path from the root to any canvas address, or search the blockchain for a path to a target address (up to 4 hops, forward then backward) and add it to the canvas.
- **Timeline** view (storyline): canvas transfers in chronological order grouped by day, including bridge links.
- **Find on canvas** by address, label, custom name or note; Esc clears highlights.
- **Batch add** several addresses at once.

## 2026-12-04 — Multi-chain canvas and official bridge labels

- Fund flow canvas now holds addresses from several networks. Bridge-labelled addresses show a **Follow funds across this bridge** box: pick the source transfer, enter the destination network and transaction; AMLPro runs the cross-chain evidence checks and, only when bridge evidence is present, adds the destination recipient(s) with a dashed bridge link showing the correlation confidence and every check.
- Bundled label pack `official_bridges.json`: 31 canonical bridge contracts for Arbitrum One, OP Mainnet, Base and Polygon PoS (Ethereum side and L2 side), each copied from the operator's own documentation with the page URL, classification OFFICIALLY CONFIRMED. Loaded automatically at start-up (idempotent).
- Canvas files are version 2 (`links`, per-node `net`); version 1 canvases still open.

## 2026-12-04 — Fund flow canvas (MetaSleuth-style)

- New **Fund flow canvas** page: interactive, investigator-driven fund-flow workspace. Sources of funds on the left, destinations on the right, address cards with labels, sanctions and custom colour/name/note; edges labelled with amount, asset and transfer count, thickness by count.
- Click an address to list its retrieved transfers (incoming/outgoing), tick transfers to add, or Expand in / Expand out by top-N counterparties; Load more history pages.
- Drag nodes, pan, zoom, auto layout, fit, undo (Ctrl+Z), delete (Del); asset, minimum amount and date filters; transfers table.
- Save to / reopen from saved investigations, JSON export/import, PNG export with provenance footer; open from Wallet intelligence ("Open in canvas") or from an Auto trace result.
- New API `GET /api/v1/intel/flow/{network}/{address}` (one history page plus labels and sanctions screening for every counterparty).
- Rate limits: per-host pacing for free tiers, 429 retries, RATE_LIMITED health status; `set-key NAME` prompts for the value and rejects placeholder values.

## 0.9.0 — 2026-12-04
- 23-network unified chain layer (12 new: Litecoin, Bitcoin Cash, Dogecoin, Cardano, XRP Ledger, TON, Stellar, Algorand, Cosmos Hub, NEAR, Polkadot, Monero-limited) with free default sources and live health checks.
- Wallet intelligence, transaction investigation, multi-hop tracing, interactive graph, cross-chain correlation.
- Address labels, OFAC SDN sanctions ingestion with change detection, watchlists with re-screening, saved investigations.
- Explainable provisional risk engine and behavioural indicators.
- PDF/CSV/JSON reports with evidence hashes; Network centre; Data transparency centre.
- New dashboard (page navigation, filters, pagination, graph tools).
- Free hosting launcher (`start_amlpro.py`) with Cloudflare Tunnel; Windows encoding fix.
- Security S4–S8: MFA, tamper-evident audit, encrypted evidence vault, CSRF/headers/hardening, idle timeout, step-up, malware scanning, key rotation.

## Earlier
- Authentication/RBAC, case management, tenant isolation, password recovery, multi-chain adapters for BTC/ETH/EVM/TRON/Solana (PR #1–#23).
