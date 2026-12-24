# Wallet history download

Dashboard page: **History download**. API: `/api/v1/intel/history/*` (signed-in users only).

## How it works
1. Pick one network and paste one or more wallet addresses (one per line; commas also work).
2. Optional filters: date range (UTC dates), direction (in / out / self), assets or token contracts.
3. **Preview** reads the first history page of every wallet and shows up to 25 rows each. Previews do **not** use the quota.
4. **Download** retrieves up to `history_max_pages_per_address` pages (about 50 transfers per page) for each wallet and returns one of these formats:
   - **CSV**: every row.
   - **Excel (.xlsx)**: a *Summary* sheet plus one sheet per wallet. The summary holds the extraction time, user, network, date range, filters, data sources, the USD note, and per-wallet status and coverage limitations.
   - **PDF**: an investigation summary with up to 200 latest rows per wallet. Use CSV or Excel to get every row.

Columns: network, wallet_address, tx_hash, timestamp, sender, receiver, direction, asset, token_contract, amount, usd_value, fee, status, block, explorer_url, data_source.

## Honesty rules
- Only data returned by the network's source is exported. Nothing is invented.
- `usd_value` is always empty, because the export holds chain records only. The transaction page shows estimated market values with their source and time.
- Each wallet gets a status: `complete`, `partial` (more history exists, or the source says its history is incomplete, or an error happened part-way), `empty`, or `error`. The `X-AMLPro-Partial` response header is `true` when any wallet is partial or errored.
- When a date filter is used, transfers without a timestamp are excluded, and the summary says so.
- Explorer URLs are public block-explorer links, given for reference only.
- Every file carries a SHA-256 hash (`X-Content-SHA256`) recorded in the audit trail (`history.exported`).

## Quotas (Super Admin → Users → *Limits and download quotas*)
| Setting | Default | Meaning |
|---|---|---|
| `history_downloads_per_month` | 3 | Successful downloads per Investigator per calendar month (UTC). The Super Admin is not limited. |
| `history_max_addresses_per_request` | 5 | Unique addresses per preview or download. |
| `history_max_pages_per_address` | 10 | History pages fetched per address for a download. |

Enforcement is on the backend:
- A download slot is reserved inside a database write lock before any data is fetched, so parallel requests cannot exceed the quota.
- The same download cannot run twice at the same time (HTTP 409).
- Failed downloads (no address could be retrieved) give the slot back.
- Quotas are per account.
- Investigators see only their own download history; the Super Admin sees everyone's.

Changing settings needs a recent identity check (step-up) and is recorded in the audit trail (`settings.updated`).

AMLPro has no anonymous access: every page needs sign-in. So the master prompt's "anonymous users" quota does not apply.
