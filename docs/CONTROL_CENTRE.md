# Super Admin control centre (master prompt §30)

**Platform → Control centre**: visible only to the Super Admin and enforced on the backend (`GET /api/v1/admin/overview`, HTTP 403 for Investigators). It is a read-only overview. Changes are made on the linked pages (Users and limits, Network centre, Sanctions data, Audit trail).

| Section | What it shows (counted from AMLPro's own records) |
|---|---|
| Accounts | Investigators, active and suspended accounts, active sessions, Super Admin MFA, single Super Admin enforcement |
| Usage (30 days) | Wallet and transaction lookups, traces, canvas expansions, cross-chain checks, history downloads and previews, PDF reports, shares and share views, alerts, cases; most active users |
| Security events (7 days) | Failed and denied sign-ins, MFA failures, permission denials, CSRF rejections, refused share views, recoveries |
| Data and networks | Network status counts and last check; sanctions dataset size, freshness and staleness; audit entries and last checkpoint |
| Backups and retention | Backups found in the backup folder (`AMLPRO_BACKUP_DIR`, otherwise `/var/lib/amlpro/backups`), with integrity and audit-chain results from each manifest; a warning if there is no backup in 7 days; evidence retention, session lifetimes, audit and error-log retention |
| Errors (7 days) | Unhandled server errors. Only the time, request ID, path and error type are stored, never error messages or request data. The last 5,000 are kept |
| Configuration and limits | Environment, runtime configuration errors and warnings, and current quotas and limits |

Backups now write a `backup.created` audit event.

## Data providers and API keys
The **Data providers and API keys** card in the Control centre (`/api/v1/admin/providers`, Super Admin with step-up) sets explorer and API keys and RPC URLs without editing the server's env file:
- Only listed settings can be set: explorer keys (Etherscan, Blockscout, Subscan, Blockchair, TronGrid, TON Center, NearBlocks, Koios, BlockCypher) and RPC or Blockbook URLs (https only).
- Values are stored **encrypted** and never shown again; only a masked hint is displayed (last 4 characters, or the URL host).
- A dashboard value overrides the env file. **Remove** returns to the env-file value or the built-in default.
- Changes apply immediately and are audited without the value (`provider.setting_set`, `provider.setting_removed`).
- After a change, run a live check in Network centre.
