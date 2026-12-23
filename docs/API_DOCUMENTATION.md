# API Documentation

Base path: `/api/v1`. All investigation endpoints require an authenticated session (cookie + `X-CSRF-Token` for state changes, or `Authorization: Bearer`). Interactive docs at `/docs` outside production. Generated from the OpenAPI schema.


## Address intelligence

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/labels` | Search Labels |
| POST | `/api/v1/labels` | Create Label |
| POST | `/api/v1/labels/import` | Import Labels |
| DELETE | `/api/v1/labels/{label_id}` | Delete Label |
| GET | `/api/v1/labels/{network}/{address}` | Get Labels |

## Audit Trail

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/audit/checkpoints` | Create Audit Checkpoint |
| GET | `/api/v1/audit/checkpoints` | List Audit Checkpoints |
| GET | `/api/v1/audit/events` | List Audit Events |
| GET | `/api/v1/audit/verify` | Verify Audit Chain |

## Authentication

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/auth/login` | Login |
| POST | `/api/v1/auth/logout` | Logout |
| GET | `/api/v1/auth/me` | Me |
| POST | `/api/v1/auth/mfa/disable` | Disable Mfa |
| POST | `/api/v1/auth/mfa/enroll/confirm` | Confirm Mfa Enrollment |
| POST | `/api/v1/auth/mfa/enroll/start` | Start Mfa Enrollment |
| POST | `/api/v1/auth/mfa/recovery-codes` | Regenerate Recovery Codes |
| GET | `/api/v1/auth/mfa/status` | Mfa Status |
| POST | `/api/v1/auth/mfa/verify` | Verify Mfa |
| POST | `/api/v1/auth/password/change` | Change Password |
| POST | `/api/v1/auth/password/recovery/complete` | Complete Password Recovery |
| POST | `/api/v1/auth/password/recovery/request` | Request Password Recovery |
| GET | `/api/v1/auth/sessions` | List My Sessions |
| POST | `/api/v1/auth/sessions/revoke-others` | Revoke Other Sessions |
| DELETE | `/api/v1/auth/sessions/{session_id}` | Revoke My Session |
| POST | `/api/v1/auth/step-up` | Step Up |
| GET | `/api/v1/auth/users` | List Users |
| POST | `/api/v1/auth/users` | Create User |
| PATCH | `/api/v1/auth/users/{user_id}` | Update User |
| POST | `/api/v1/auth/users/{user_id}/mfa/reset` | Admin Reset Mfa |
| POST | `/api/v1/auth/users/{user_id}/sessions/revoke` | Admin Revoke User Sessions |

## Bitcoin Investigation

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/bitcoin/address/{address}/profile` | Get Bitcoin Address Profile |
| GET | `/api/v1/bitcoin/address/{address}/transactions` | Get Bitcoin Address Transactions |
| GET | `/api/v1/bitcoin/balance/{address}` | Get Bitcoin Balance |
| GET | `/api/v1/bitcoin/transaction/{tx_hash}` | Get Bitcoin Transaction |
| GET | `/api/v1/bitcoin/validate/{address}` | Validate Bitcoin Address |

## Blockchain Networks

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/networks/available` | List Configured Network Adapters |
| GET | `/api/v1/networks/catalog` | List Network Catalog |
| POST | `/api/v1/networks/detect` | Detect Network |
| GET | `/api/v1/networks/initial` | List Initial Networks |
| GET | `/api/v1/networks/planned` | List Planned Networks |

## Case Management

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/cases` | Create Case |
| GET | `/api/v1/cases` | List Cases |
| GET | `/api/v1/cases/{case_id}` | Get Case |
| PATCH | `/api/v1/cases/{case_id}` | Update Case |
| GET | `/api/v1/cases/{case_id}/events` | Get Case Events |
| POST | `/api/v1/cases/{case_id}/evidence` | Add Evidence |
| POST | `/api/v1/cases/{case_id}/notes` | Add Note |

## EVM Network Investigation

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/evm/{network_id}/address/{address}/indexed-activity` | Get Indexed Evm Wallet Activity |
| GET | `/api/v1/evm/{network_id}/address/{address}/indexed-native-transfers` | Get Indexed Evm Native Transfers |
| GET | `/api/v1/evm/{network_id}/address/{address}/native-transfers` | Get Evm Address Native Transfers |
| GET | `/api/v1/evm/{network_id}/address/{address}/token-transfers` | Get Evm Address Token Transfers |
| GET | `/api/v1/evm/{network_id}/balance/{address}` | Get Evm Balance |
| POST | `/api/v1/evm/{network_id}/index/blocks` | Index Evm Native Transfers |
| POST | `/api/v1/evm/{network_id}/index/native-transfers` | Index Evm Native Transfers |
| POST | `/api/v1/evm/{network_id}/index/next` | Index Next Evm Activity |
| GET | `/api/v1/evm/{network_id}/index/status` | Get Evm Index Status |
| GET | `/api/v1/evm/{network_id}/index/transaction/{tx_hash}` | Get Indexed Evm Transaction |
| GET | `/api/v1/evm/{network_id}/transaction/{tx_hash}` | Get Evm Transaction |
| GET | `/api/v1/evm/{network_id}/verify` | Verify Evm Network |

## Ethereum Investigation

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/ethereum/balance/{address}` | Get Ethereum Balance |
| GET | `/api/v1/ethereum/transaction/{tx_hash}` | Get Ethereum Transaction |
| GET | `/api/v1/ethereum/validate/{address}` | Validate Ethereum Address |

## Commercial entitlements and usage

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/entitlements/me` | Current plan, monthly wallet/transaction usage and remaining allowance |
| GET | `/api/v1/admin/entitlements` | Super Admin: list plan limits and tenant assignments |
| PUT | `/api/v1/admin/entitlements/{plan}` | Super Admin: update monthly wallet/transaction limits (step-up required) |
| PUT | `/api/v1/admin/entitlements/users/{user_id}` | Super Admin: assign a plan to a tenant Investigator (step-up required) |

Search quota is enforced server-side. Batch address screening reserves one wallet search per distinct valid address; transaction screening reserves one transaction search; approval investigation reserves one wallet search; scam-network analysis reserves one wallet search per distinct valid victim. Failed provider calls and invalid requests release or do not create reservations. Paid checkout remains disabled.

## Evidence Vault

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/cases/{case_id}/evidence/files` | Upload Evidence File |
| GET | `/api/v1/cases/{case_id}/evidence/files` | List Evidence Files |
| DELETE | `/api/v1/cases/{case_id}/evidence/files/{file_id}` | Delete Evidence File |
| GET | `/api/v1/cases/{case_id}/evidence/files/{file_id}/download` | Download Evidence File |
| PATCH | `/api/v1/cases/{case_id}/evidence/files/{file_id}/legal-hold` | Set Legal Hold |
| GET | `/api/v1/cases/{case_id}/evidence/files/{file_id}/verify` | Verify Evidence File |
| POST | `/api/v1/cases/{case_id}/evidence/verify` | Verify Case Evidence |

## Investigation intelligence

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/intel/approvals/{network}/{address}` | EVM approval, NFT operator and Permit2 investigation |
| POST | `/api/v1/intel/scam-network` | Multi-victim common-destination and payout analysis |
| POST | `/api/v1/intel/screen` | Batch blockchain-address sanctions screening |
| POST | `/api/v1/intel/screen/transaction` | Transaction participant sanctions screening |
| POST | `/api/v1/intel/crosschain` | Cross Chain |
| GET | `/api/v1/intel/data-sources` | Data Sources |
| POST | `/api/v1/intel/reports/wallet` | Wallet Report |
| GET | `/api/v1/intel/sanctions/changes` | Sanctions Changes |
| GET | `/api/v1/intel/sanctions/screen/{network}/{address}` | Sanctions Screen |
| GET | `/api/v1/intel/sanctions/status` | Sanctions Status |
| POST | `/api/v1/intel/sanctions/update` | Sanctions Update |
| POST | `/api/v1/intel/trace` | Trace Funds |
| GET | `/api/v1/intel/tx/{network}/{tx_hash}` | Transaction Investigation |
| GET | `/api/v1/intel/pending/{network}/{address}` | Unconfirmed transactions for an address (Bitcoin, Litecoin; Esplora mempool, max 50; counts as a wallet search) |
| GET | `/api/v1/intel/tx-lifecycle/{network}/{txid}?inputs=<txid>:<vout>,…` | CONFIRMED, UNCONFIRMED, REPLACED, NOT_FOUND or UNAVAILABLE with evidence; up to 10 watched inputs from an earlier observation detect a conflicting spend (counts as a transaction search, released when UNAVAILABLE) |
| GET | `/api/v1/intel/wallet/{network}/{address}` | Wallet Intelligence |
| GET | `/api/v1/intel/wallet/{network}/{address}/transfers.csv` | Wallet Csv |

## Investigations

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/investigations/bitcoin/fund-flow` | Trace Bitcoin Fund Flow |
| POST | `/api/v1/investigations/token/fund-flow` | Trace Account Based Token Flow |
| POST | `/api/v1/investigations/tron/indexed-fund-flow` | Trace Indexed Tron Fund Flow |

## Multi-chain investigation

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/chains` | List Networks |
| GET | `/api/v1/chains/detect/{address}` | Detect Networks |
| GET | `/api/v1/chains/health` | Network Health |
| POST | `/api/v1/chains/health/check` | Run Health Check |
| GET | `/api/v1/chains/{network}` | Network Info |
| GET | `/api/v1/chains/{network}/address/{address}/balance` | Address Balance |
| GET | `/api/v1/chains/{network}/address/{address}/history` | Address History |
| GET | `/api/v1/chains/{network}/tx/{tx_hash}` | Transaction |
| GET | `/api/v1/chains/{network}/block/{height}` | Provider-observed block summary with up to 25 transaction hashes where available |
| GET | `/api/v1/chains/{network}/validate/{address}` | Validate Address |

The authenticated block route accepts integer heights from 0 to `2^53 - 1`. The network registry exposes a `block` capability for enabled Esplora, EVM and TRON adapters. Responses include the observed height, hashes, timestamp, transaction count when available, source, retrieval time and coverage note. A missing block returns `404`, an unavailable capability returns `501`, and a mismatched provider height returns `502`. Explorer utilities exposes the same evidence and distinguishes missing metadata from zero. Finality and individual transactions require separate verification.

Provider contracts are documented by [Esplora](https://github.com/Blockstream/esplora/blob/master/API.md), [Ethereum JSON-RPC](https://ethereum.org/developers/docs/apis/json-rpc/#eth_getblockbynumber), and [TRON GetBlockByNum](https://developers.tron.network/reference/wallet-getblockbynum).

## Other

| Method | Path | Summary |
|---|---|---|
| GET | `/` | Root |
| GET | `/health` | Health Check |
| GET | `/ready` | Readiness Check |

## Personal workspace

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/workspace/investigations` | List Investigations |
| POST | `/api/v1/workspace/investigations` | Save Investigation |
| GET | `/api/v1/workspace/investigations/{iid}` | Get Investigation |
| PATCH | `/api/v1/workspace/investigations/{iid}` | Update Investigation |
| DELETE | `/api/v1/workspace/investigations/{iid}` | Delete Investigation |
| GET | `/api/v1/workspace/watchlist` | List Watchlist |
| POST | `/api/v1/workspace/watchlist` | Add Watch |
| POST | `/api/v1/workspace/watchlist/rescreen` | Rescreen Mine |
| DELETE | `/api/v1/workspace/watchlist/{item_id}` | Remove Watch |

## Solana Investigation

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/solana/address/{address}/transactions` | Get Solana Address Transactions |
| GET | `/api/v1/solana/balance/{address}` | Get Solana Balance |
| GET | `/api/v1/solana/transaction/{signature}` | Get Solana Transaction |
| GET | `/api/v1/solana/validate/{address}` | Validate Solana Address |
| GET | `/api/v1/solana/verify` | Verify Solana Network |

## System

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/status` | Get Status |

## TRON Investigation

| Method | Path | Summary |
|---|---|---|
| GET | `/api/v1/tron/address/{address}/history` | Get Tron Address History |
| GET | `/api/v1/tron/address/{address}/indexed-activity` | Get Indexed Tron Wallet Activity |
| GET | `/api/v1/tron/balance/{address}` | Get Tron Balance |
| POST | `/api/v1/tron/index/blocks` | Index Tron Blocks |
| POST | `/api/v1/tron/index/next` | Index Next Tron Blocks |
| GET | `/api/v1/tron/index/status` | Get Tron Index Status |
| GET | `/api/v1/tron/transaction/{tx_hash}` | Get Tron Transaction |
| GET | `/api/v1/tron/validate/{address}` | Validate Tron Address |


## Fund flow canvas

`GET /api/v1/intel/flow/{network}/{address}?cursor=` — one page (up to 50) of the address's normalised transfers, the counterparties in that page with labels and sanctions classification, `node_info` (labels/sanctions per address), `next_cursor`, `complete_history`, `coverage_note` and `source`. Without an ingested sanctions dataset every classification is `Insufficient data`. Audited like other investigation endpoints.

Canvas graphs are saved through `POST/PATCH /api/v1/workspace/investigations` with `graph.kind = "canvas"` (`nodes`, `transfers`, `network`, `seed`).


### EVM contract inspection

`GET /api/v1/intel/contract/{network}/{address}` retrieves provider-reported verified-contract ABI metadata from the configured Blockscout public or PRO API source. The response is capped at 500 ABI entries and 20 proxy implementation records. Function entries include canonical signatures and Keccak-256 selectors. The endpoint reports the provider's verification flag and source URL; AMLPro does not independently audit the contract source. If the provider has no ABI, is unavailable, or the network has no Blockscout source, the endpoint returns an explicit not-found, source-unavailable, or not-configured error. It does not execute contract methods or send transactions.

### Monitoring: pending (mempool) alerts

`PUT /api/v1/monitoring/rules/{watch_id}` accepts `alert_pending` (default `false`). When enabled on a Bitcoin or Litecoin watch, each check also reads the provider's mempool snapshot and raises one `pending_transaction` alert (severity medium, `tx_hash` = `pending:<txid>`) per new unconfirmed transfer, honouring the rule's direction. The alert details include the spent inputs for a later `/api/v1/intel/tx-lifecycle` check. A failed snapshot is reported in the run result and never fails the confirmed-history check; other networks report `not_supported`.

`PUT /api/v1/monitoring/rules/{watch_id}` also accepts `alert_flagged_inflow` (default `true`) and `alert_flagged_hop` (default `false`). A new incoming transfer from a **flagged** address raises `flagged_inflow` (high); funds sent to one raise `flagged_outflow` (high). Flagged means the organisation's blacklist, an accepted public incident report, or the subject address of an open case in the same organisation. With `alert_flagged_hop`, a sender that itself received from a flagged address in its latest history page raises `flagged_inflow_indirect` (medium). That costs one history read per sender, for at most 5 senders per check, and the alert states that it shows exposure, not proof that the same coins arrived. Case titles and ids appear only to the case owner or assignee. `alert_destinations` (default `true`) raises `exchange_deposit` or `bridge_deposit` (medium) when the watched wallet sends funds to an address with a sourced exchange or bridge label. It is skipped for noise transfers and when the watched address is itself a labelled exchange or bridge. `GET` and `PUT /api/v1/monitoring/watches/{watch_id}/custom-rules` read and replace the investigator's own rules (at most 10). Each rule has `groups`: conditions inside a group are joined by AND, groups by OR. A match raises one `custom_rule` alert (medium) per transfer.

### DeFi: bounded Uniswap V4 pool history

`GET /api/v1/intel/defi/{network}/v4-pool/{pool_id}?blocks=5000` (1,000–10,000 blocks; counts as a wallet search) returns the pool's Initialize, ModifyLiquidity, Donate and Swap events from the official PoolManager in the bundled pack, newest first, read in 1,000-block windows. A failed window stops the scan and the result says `complete_for_range: false` with the error; at most 200 events are returned (`truncated`). Amounts are raw pool deltas. Networks without an official PoolManager answer 422.

`GET /api/v1/intel/defi/{network}/balancer-pool/{pool_id}?blocks=5000` works the same way for Balancer V2 pools: `Swap` events from the official Balancer V2 Vault (7 networks in the bundled pack) for the exact pool id.

### Case intake

| Method | Path | Summary |
|---|---|---|
| POST | `/api/v1/case-intake/preview` | `{text}` (≤20,000 chars) → address and transaction-hash candidates found by format, each with the supported networks that accept it (max 50, offline). Text claims are never findings. |
| POST | `/api/v1/case-intake/case` | `{title, text, priority, selections[]}` → opens a case, stores the text as an unverified analyst note and links the selected references after server-side validation. |

### Read-only EVM simulation

`POST /api/v1/intel/execution/{network}/simulate` with `{from, to, value?, data?, block?, gas?}` predicts a call against the chosen block's state (`latest`, `safe`, `finalized` or a 0x block number): outcome (`success` or `reverted` with a decoded standard reason), `eth_estimateGas`, and — where the provider exposes `debug_traceCall` — the predicted call tree and ERC-20 Transfer movements (raw amounts). Nothing is signed or broadcast; calldata is not echoed back (size and method id only). Counts as a transaction search; audited as `transaction.simulated`. Non-EVM networks answer 501.

## Case assistant review (Phase B A18)

Rules-based assistant findings enter a case only after an analyst reviews them. The engine is deterministic rules over retrieved public blockchain data; no generative AI is used.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/cases/{case_id}/assistant/runs` | Body `{network, address, pages?}`. The wallet must be the case subject or a linked wallet. Builds the wallet profile and stores the assistant output as a proposal with its SHA-256. A provider failure is stored with `status: provider_failure` and no findings. |
| GET | `/api/v1/cases/{case_id}/assistant/runs` | The 20 most recent runs with each finding's review decision. Case owner, assignee, reviewer or Super Admin. |
| POST | `/api/v1/cases/{case_id}/assistant/runs/{run_id}/review` | Body `{accept: [finding id], reject: [{id, reason}]}`. Only findings stored in that run can be reviewed, each once. Accepting adds an "Automated finding" note citing evidence IDs, transactions, sources and retrieval time, and adds the cited transactions to the evidence register (no duplicates). Rejecting needs a reason of 5+ characters. |

The case report (`GET /api/v1/cases/{id}/report`) has an `assistant_reviews` section listing every run, its hash, and each finding as accepted, rejected or not reviewed. `content_sha256` now leaves out `report_generated` events, so two exports of an unchanged case have the same hash.

## Module switches (S11.4)

`GET /api/v1/features` lists the optional modules and whether each is on for the caller's organisation. `PUT /api/v1/admin/features/{module}` (Super Admin, recent sign-in, audited) takes `{"enabled": bool, "reason": "..."}`. While a module is off, every route of that module answers 403 with `{"detail": {"code": "module_disabled", "module": ..., "message": ...}}`. Turning off `risk_rules` also stops custom rules from being applied in screening. Turning off `alert_channels` stops external alert delivery; in-app alerts remain. The server variable `AMLPRO_DISABLED_MODULES` (comma-separated keys) turns modules off for everyone, and that cannot be overridden from the dashboard. Core investigation, screening, sanctions and cases cannot be switched off.
