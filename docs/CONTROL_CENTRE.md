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
