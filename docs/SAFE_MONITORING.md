# Safe multisig monitoring (read-only)

Issue #142. Module: `backend/app/intel/safe_monitor.py`. Page: Dashboard → **Safe monitor** (`frontend/safe.js`).

## What it does
- Reads a Safe's owners, threshold, nonce, version, singleton, modules, guard and fallback handler.
- Reads the multisig transaction queue/history and classifies each transaction:
  `proposed` → `awaiting_execution` (enough confirmations) → `executed_success` / `executed_failed`,
  or `replaced` (unexecuted, and its nonce was already used by another transaction).
- Decodes calldata with AMLPro's own selector table (independent of the provider's `dataDecoded`, which is
  returned separately as `provider_decoded`): owner/threshold/module/guard/fallback/singleton changes,
  ERC-20 `approve`/`transfer`/`transferFrom`, `setApprovalForAll`, and `multiSend` batches (max 50 calls,
  128 KiB calldata). Unknown selectors are reported as `unknown_function`, never guessed. Malformed data is
  reported as `malformed` with the reason.
- Review points with evidence: `delegatecall`, `delegatecall_multisend`, `governance_*`, `token_approval(_unlimited)`,
  `nft_approval_for_all`, `malformed_calldata`, `sanctions_counterparty` (OFAC dataset, exact match, when loaded),
  plus configuration points (`single_signer_threshold`, `modules_enabled`, `guard_set`).
- **Proposal review before signing**: `POST /api/v1/intel/safe/{network}/decode` decodes pasted proposal fields
  without contacting any provider.
- **Monitoring**: watched Safes are polled with the normal monitoring run (`AMLPRO_MONITOR_INTERVAL_MINUTES`,
  default 15) or on demand. The first check records a baseline and does not alert on older activity.
  Alerts go into the existing alert lifecycle (acknowledge, assign, resolve, open case), deduplicated per
  Safe transaction hash: `safe_pending_high_risk`, `safe_pending_transaction`, `safe_executed`,
  `safe_execution_failed`, `safe_config_changed`, `safe_sanctions_counterparty`.

## What it never does
No signing, confirming, proposing, rejecting, executing or simulating. No keys are held. The client issues
only HTTP GET requests (enforced by a test). No parity claim with any commercial Safe monitor.

## Data source and configuration
Safe Transaction Service (public read API) for Ethereum, BNB Smart Chain, Polygon, Arbitrum One, Optimism,
Avalanche C-Chain and Base.

| Variable | Effect |
|---|---|
| (none) | legacy per-network hosts `https://safe-transaction-<chain>.safe.global` |
| `AMLPRO_SAFE_API_KEY` | uses `https://api.safe.global/tx-service/<shortName>` with `Authorization: Bearer` |
| `AMLPRO_SAFE_TX_SERVICE_URL_<NETWORK>` | explicit base URL per network, e.g. `AMLPRO_SAFE_TX_SERVICE_URL_ETHEREUM` |

Live reachability is checked by the `Check Safe Transaction Service reachability (informational)` step of the
`AMLPro Live Network Smoke Checks` workflow (`backend/scripts/live_safe_smoke.py`, GET `/api/v1/about/` only).

## Limitations
- Only proposals submitted through the Safe Transaction Service are visible before execution.
- Polling, not real-time. One page of 50 transactions per check.
- Not a simulation: review points describe the call, not its on-chain effect.
- Sanctions screening needs the OFAC dataset loaded (Sanctions data → Update from OFAC).

## API
| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/intel/safe/networks` | supported networks and service URLs |
| GET | `/api/v1/intel/safe/{network}/{address}?limit=1..50&offset=` | configuration, transactions, findings, provenance |
| POST | `/api/v1/intel/safe/{network}/decode` | `{safe, to, value, data, operation}`; offline |
| GET/POST | `/api/v1/intel/safe/watches` | list / add (409 if already watched) |
| DELETE | `/api/v1/intel/safe/watches/{id}` | stop monitoring |
| POST | `/api/v1/intel/safe/watches/{id}/check` | check now |

Investigators see and manage only their own watches; the Super Admin sees the tenant's.
