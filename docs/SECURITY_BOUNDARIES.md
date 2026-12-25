# Security boundaries and deployment topology (Phase B A21)

This is the policy record for issue #143. Each section says what the code does today, where it is enforced and which test protects it. Anything that is a recommendation rather than current behaviour is marked **Owner decision**.

## Outbound requests (egress)

- The server contacts only public blockchain data providers, explorers, OFAC sanctions endpoints, DefiLlama's price API (USD value at transaction time), Safe Transaction Service, ChainGate and the GitHub API (development progress page). The reviewed list of every external host the backend code contacts or links to is `docs/EGRESS_HOSTS.txt`.
- `backend/tests/test_security_boundaries.py` fails when backend code references a host that is not on the list, and when the list keeps a host the code no longer uses. Adding a provider is therefore a reviewed change: record the provider, terms and purpose in `docs/DATA_SOURCES.md` and add the host.
- Provider URLs entered by a Super Admin (`/api/v1/admin/providers`) must be `https://`, must not contain credentials, and must not point at loopback, private, link-local (cloud metadata), multicast, reserved or local-only host names (`app/provider_config.py`, `private_url_host`). A self-hosted node on a private address needs the operator opt-in `AMLPRO_ALLOW_PRIVATE_PROVIDER_URLS=1`.
- The network layer itself is not restricted: Railway gives the service open outbound internet. **Owner decision:** if the hosting plan later supports an egress allowlist or proxy, use `docs/EGRESS_HOSTS.txt` as its source.

## User-supplied URLs

- Evidence URLs in public scam reports are stored as text, never fetched by the server. The incident library returns only `http(s)` URLs without whitespace, quotes or angle brackets, at most 10 per report, and the UI opens them with `rel="noopener noreferrer nofollow"`.
- Notes, case narratives, labels and imported canvases are stored and rendered as escaped text. The stored-XSS check runs in CI against the real API in Chromium.
- Uploaded evidence files are encrypted at rest and checked by SHA-256 on download; they are never executed or served inline.
- The password-reset link base (`AMLPRO_PASSWORD_RESET_URL`) is operator configuration, not user input.
- Alert channels (`app/intel/alert_channels.py`): Slack, Discord and Telegram targets must be on the provider's own host (`hooks.slack.com`, `discord.com`/`discordapp.com`, `api.telegram.org`). A Microsoft Teams target must be a Workflows link below `logic.azure.com` or `api.powerplatform.com`, and its host must resolve to a public address when an alert is sent. A generic webhook must be `https` on port 443 without credentials; its host is refused if it is, or at send time resolves to, a private, loopback, link-local or reserved address, and redirects are not followed. Targets are stored encrypted, shown only as a hint, and never logged or audited. Webhook bodies are signed (HMAC-SHA256, `X-AMLPro-Signature`).

- OSINT domain lookups (`app/intel/osint.py`): input must be a public domain (IPs and local names refused); outbound requests and redirects are limited to https on public hosts (max 3 redirects); 30 lookups per user per hour; registrant contacts are never read.

## Tenancy

- Every user has a `tenant_id`. A Super Admin manages users, audit records and cases of their own tenant only.
- Tenant-scoped records: users, cases (and their notes, evidence, links, assistant runs and reviews through `case_id`), audit log, private labels, watchlist and Safe watches, saved investigations and shares, monitoring alerts, history downloads and entitlements.
- Case access goes through `ensure_case`: a different tenant, or a user who is not owner, assignee, reviewer or Super Admin, gets the same 404 as a missing case, and the denial is written to the audit log.
- Saved investigations are owner-only in the workspace. Linking one to a case requires the same tenant; since this change a Super Admin of another tenant cannot link (and so cannot read through the case report) another tenant's investigation.
- Shared data, the same for all tenants: sanctions dataset, official label packs, accepted public scam reports, network health, provider and platform settings (Super Admin only).
- Protected by: `test_security_boundaries.py` (cross-tenant Super Admin), `test_case_management.py`, `test_audit.py` and the RBAC matrix tests.

## Roles and sessions

- Two roles: `super_admin` and `investigator` (`app/roles.py`). Every API operation needs a session except a reviewed public allowlist (security test matrix: anonymous calls answer 401).
- Session cookie `amlpro_session`: HttpOnly, SameSite=Strict, Secure in production, idle timeout `AMLPRO_SESSION_IDLE_MINUTES` (default 30). State-changing requests need the `X-CSRF-Token` header that matches the `amlpro_csrf` cookie.
- MFA (TOTP) is always required for Super Admins, and for the roles in `AMLPRO_MFA_REQUIRED_ROLES`; provider settings and other sensitive admin actions also need a recent sign-in (step-up).
- Sign-in throttling is stored in the database (`auth_rate_limits`), so it is shared by all workers.

## Rate limiting across workers

- The general API limit is kept in each worker's memory and, when `WEB_CONCURRENCY` is above 1 (or `AMLPRO_RATE_LIMIT_SHARED=1`), also counted in a shared SQLite file in one-minute windows, so spreading requests across workers does not multiply the limit (`app/shared_rate_limit.py`). The file stores only a hash of the client address. Turning sharing off with `AMLPRO_RATE_LIMIT_SHARED=0` brings back the start-up warning.
- Production runs one worker today. **Owner decision:** before scaling out, move the API limiter to a shared store (database or Redis).

## Alert deduplication

- Monitoring alerts are unique per `(watch_id, alert_type, tx_hash)` in the database and inserted with `INSERT OR IGNORE`, so two workers or two overlapping runs cannot create the same alert twice (`app/intel/monitoring.py`).

## Enterprise identity

- Today: email and password, TOTP MFA, recovery codes, Super Admin temporary passwords and a one-time environment recovery. Email sign-in codes and reset emails work once SMTP is configured.
- **Owner decision:** SAML/OIDC single sign-on, SCIM provisioning and per-tenant identity providers are not built. They are needed only when a customer requires them; record the requirement before work starts.
