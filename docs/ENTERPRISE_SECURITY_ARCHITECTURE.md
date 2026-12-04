# AMLPro Enterprise Security & Investigation Controls

## Objective

Establish a defensible security boundary for AMLPro's read-only blockchain investigation APIs and its investigation records. Security controls must be enforced server-side, tested at the API boundary, and observable through audit events. Hiding a UI action is never authorization.

## Current status (S1–S7 implemented in source)

| Control | Status | Enforced in |
|---|---|---|
| Blockchain API authentication (S1) | Implemented | `app/main.py` router dependencies |
| Tenant + case-level authorization (S2) | Implemented | `app/case_management.py` `ensure_case` |
| Password change/recovery, login throttling (S3) | Implemented | `app/auth.py` |
| TOTP MFA, recovery codes, mandatory admin MFA (S4) | Implemented | `app/auth.py`, `app/mfa.py` |
| Hash-chained audit trail + signed checkpoints (S5) | Implemented | `app/audit.py`, `app/audit_routes.py` |
| Encrypted evidence vault + SHA-256 verification (S6) | Implemented | `app/evidence_vault.py` |
| CSRF, security headers, config fail-closed, readiness, logging, backup/restore (S7) | Implemented | `app/hardening.py`, `app/backup.py`, `Dockerfile` |
| Idle timeout, session management, step-up re-authentication, malware scanning, key re-encryption (S8) | Implemented | `app/auth.py`, `app/malware.py`, `app/rekey.py` |

"Implemented" means server-side enforcement with negative tests in `backend/tests`. It does not mean the live deployment is configured, penetration-tested or certified. See "Known limitations" below.

## Implemented controls

### API perimeter

All blockchain routers mounted under the configured API prefix are registered with a shared `get_current_user` dependency:

- Network catalog and address-network detection
- Bitcoin
- Ethereum
- EVM networks and indexer operations
- TRON and TRON indexer operations
- Solana
- Fund-flow and token investigation endpoints

The authentication endpoints remain independently available for login/session lifecycle. This is an API-level enforcement point, so direct HTTP calls cannot bypass a hidden frontend control.

### API and case authorization verification

- Unauthenticated calls to representative blockchain endpoints return HTTP 401.
- Case authorization is tenant-scoped; Investigators can see only cases they own or are assigned.
- Case detail, notes, evidence and events authorize the parent case before access.
- The Super Admin can manage every case in the tenant and is the only role that can assign or reassign cases. Investigators manage (edit, close, reopen) the cases they own or are assigned.

### Tenant and case-level authorization

- User and case rows have tenant identifiers; case rows record owner and resolved assignee user IDs.
- New cases default to the authenticated creator as owner.
- Assignment requires an active same-tenant user; unresolved legacy free-text assignments do not grant access.
- Investigator access is limited to owned or assigned cases; Super Admin access is tenant-wide.
- Existing rows migrate additively with the legacy tenant value `default`. Back up the SQLite database before deployment and verify migrated ownership/assignment records before granting Investigator access.

### Password lifecycle and recovery

- Authenticated password change requires the current password, enforces a 12-character minimum plus uppercase/lowercase/numeric characters, rejects reuse of the current password and revokes all active sessions.
- Recovery uses random single-use tokens stored only as SHA-256 hashes, expires after a configurable 20 minutes by default, and revokes all sessions after successful reset.
- Recovery request responses are generic for existing and non-existing accounts.
- Email delivery requires configured SMTP and an HTTPS reset-page URL. If SMTP is not configured or delivery fails, the API deliberately does not disclose account existence; operators must configure and monitor email delivery before enabling recovery in production.
- Reset tokens are never returned in API responses.

### Login attempt protection

- Failed logins are counted persistently using hashes of the normalized account identifier and source IP.
- Default policy: five failures within a 15-minute window trigger a temporary 15-minute lock; values are configurable.
- Successful login clears the corresponding counters.
- The service uses the direct ASGI client address and does not trust arbitrary forwarded headers. Deploy behind a correctly configured trusted proxy if source-IP attribution is required.

### Multi-factor authentication (S4)

- TOTP (RFC 6238, SHA-1, 6 digits, 30 s, ±1 step drift) compatible with standard authenticator apps.
- TOTP secrets are encrypted at rest with `AMLPRO_ENCRYPTION_KEY` (Fernet: AES-128-CBC + HMAC-SHA256); key rotation is supported through `AMLPRO_ENCRYPTION_KEYS_PREVIOUS`.
- Ten single-use recovery codes per enrollment, stored only as SHA-256 hashes and shown once.
- A TOTP time-step can be used once per user (replay protection).
- Login with MFA is two-step: password → short-lived (5 min) single-use challenge token → `POST /api/v1/auth/mfa/verify`. No session cookie is issued until the second factor succeeds. MFA failures count toward the same account/IP lockout as password failures and each challenge allows at most 5 attempts.
- Roles listed in `AMLPRO_MFA_REQUIRED_ROLES` (default `admin` in production) must enroll. A user in such a role without MFA receives a restricted 30-minute *enrollment session* that can only call `/auth/me`, `/auth/mfa/*` and `/auth/logout`; every other API returns 403. This prevents lock-out while ensuring no administrator works without MFA.
- Enabling or disabling MFA revokes the user's other sessions. Mandatory-role users cannot disable MFA. Disabling requires password + current code. Regenerating recovery codes requires a current TOTP code (step-up).
- Administrators can reset another user's MFA (never their own); the target's sessions are revoked and the action is audited.

### Tamper-evident audit trail (S5)

- Central `audit_log` table records authentication (success, failure, lockout, MFA), authorization denials, CSRF rejections, user lifecycle, MFA changes, password lifecycle, every case action, case access denials, every blockchain investigation API call, evidence upload/download/verification/integrity failure/legal hold/deletion, and audit verification itself.
- Each entry stores actor ID/email/role, tenant, action, outcome, target, request ID, client IP, user agent, method, path and allow-listed details. Credential-like keys (`password`, `token`, `code`, `secret`, …) are redacted.
- Hash chain: `entry_hash = SHA256(prev_hash | canonical_json(fields))`. The write lock is taken before reading the chain head, and `prev_hash` is UNIQUE, so concurrent writers cannot fork the chain.
- SQLite triggers reject UPDATE/DELETE on `audit_log` and `audit_checkpoints` (defence in depth).
- Signed checkpoints: HMAC-SHA256 over `(seq, entry_hash, created_at)` with `AMLPRO_AUDIT_SIGNING_KEY`, written automatically every `AMLPRO_AUDIT_CHECKPOINT_INTERVAL` entries (default 100) and on demand. On-demand checkpoints are also appended (fsync) to `AMLPRO_AUDIT_CHECKPOINT_DIR/audit_checkpoints.jsonl`, which must be mounted on storage the application host cannot rewrite (WORM bucket sync, separate volume with append-only permissions).
- `GET /api/v1/audit/verify` detects modified entries, removed/reordered entries, sequence gaps, forged checkpoint signatures and tail truncation (against DB and external checkpoints).
- Admin API: `GET /api/v1/audit/events` (tenant-scoped filters), `GET /api/v1/audit/verify`, `GET|POST /api/v1/audit/checkpoints`.

Limitations: the chain is global (one chain for all tenants) rather than per-tenant; an attacker with database write access *and* the signing key can rebuild the chain — keep the signing key in a secrets manager inaccessible to database operators, and keep external checkpoints out of the application host's write reach.

### Evidence vault (S6)

- `POST /api/v1/cases/{case_id}/evidence/files` (multipart). Files are streamed with a size limit (`AMLPRO_EVIDENCE_MAX_BYTES`, default 25 MB), SHA-256 hashed, encrypted with `AMLPRO_ENCRYPTION_KEY`, written atomically with mode 0600 under `AMLPRO_EVIDENCE_DIR` (never web-served) using random storage keys. Filenames are sanitized and are not used as storage paths.
- Each file creates a linked case evidence record (`reference = sha256:<digest>`) and a case event.
- Every download decrypts, recomputes SHA-256 and compares size; on mismatch, ciphertext authentication failure or a missing file the content is **not released** (HTTP 409) and an `evidence.integrity_failure` audit event is written. Downloads are served as `application/octet-stream` attachments with `nosniff`.
- `GET …/files/{id}/verify` and `POST /api/v1/cases/{case_id}/evidence/verify` re-verify one or all files and record the result.
- Access inherits the parent case policy (tenant boundary, Investigator ownership/assignment). Closed cases reject new evidence.
- Retention: `retention_until` = upload + `AMLPRO_EVIDENCE_RETENTION_DAYS` (default 2555 ≈ 7 years). Legal hold (Super Admin) blocks deletion. Deletion (Super Admin only, after retention, no hold) removes the ciphertext but keeps metadata and hash.

Limitations: local-disk storage (mount durable, backed-up storage); no malware scanning; files are encrypted with the platform key, not per-tenant keys.

### Production hardening (S7)

- **CSRF**: double-submit token. Login sets `amlpro_csrf` (readable) alongside the HttpOnly session cookie; cookie-authenticated POST/PUT/PATCH/DELETE under `/api/` must send a matching `X-CSRF-Token` header. Bearer-token clients are exempt (not CSRF-exposed). Session cookies remain `SameSite=Strict`.
- **Security headers**: strict Content-Security-Policy (`script-src 'self'`, the dashboard script was moved out of inline HTML), `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: no-referrer`, Permissions-Policy, COOP/CORP, HSTS in production, `Cache-Control: no-store` for API responses.
- **Fail-closed configuration**: in production the service refuses to start without `AMLPRO_CASES_DB_PATH`, `AMLPRO_EVIDENCE_DIR`, a valid `AMLPRO_ENCRYPTION_KEY` and a ≥32-character `AMLPRO_AUDIT_SIGNING_KEY` (distinct keys). Warnings are logged for missing checkpoint storage, host allow-list, SMTP and a lingering bootstrap password.
- **API docs** (`/docs`, `/openapi.json`) are disabled in production unless `AMLPRO_ENABLE_API_DOCS=true`.
- **Host validation** with `AMLPRO_ALLOWED_HOSTS`.
- **API rate limit**: per-client sliding window (`AMLPRO_API_RATE_LIMIT_PER_MINUTE`, default 600 in production, per process).
- **Observability**: JSON logs to stdout with request IDs (`X-Request-ID` accepted or generated and echoed), access logs with status and duration, audit log lines. `/health` (liveness) and `/ready` (database, evidence storage, configuration) for orchestrators.
- **Backup/restore**: `python -m app.backup create|verify|restore` — consistent SQLite online backup, encrypted evidence and checkpoints, SHA-256 manifest, integrity check, refuses tampered backups, never includes keys.
- **Container**: non-root `Dockerfile` with health check, single worker, `--proxy-headers` for correct client IPs behind a trusted proxy.
- **CI**: `security.yml` runs `pip-audit` (also weekly), the security test suite and a fail-closed configuration check.

See `docs/SECURITY_OPERATIONS.md` for deployment and runbooks.

### Sessions, step-up and intake scanning (S8)

- **Idle timeout**: sessions unused for `AMLPRO_SESSION_IDLE_MINUTES` (default 30) are revoked and audited (`auth.session_idle_timeout`). Activity is recorded at most once per minute per session.
- **Session management**: users list their active sessions (IP, client, sign-in and last-activity time, MFA method), revoke a single session or all other sessions. Administrators can revoke every session of a user in their tenant.
- **Step-up re-authentication**: sensitive actions — creating/updating users, resetting MFA, revoking another user's sessions, changing evidence legal hold and deleting evidence — require the session to have verified identity within `AMLPRO_STEP_UP_MINUTES` (default 10). A fresh sign-in counts. Otherwise the API returns 403 `{"code": "step_up_required"}` and the client calls `POST /api/v1/auth/step-up` with a TOTP/recovery code (password only for users without MFA). Failures count toward lockout; all attempts are audited. The dashboard prompts automatically and retries.
- **Malware scanning**: evidence uploads are streamed to ClamAV (`clamd` INSTREAM) when `AMLPRO_EVIDENCE_SCANNER=clamd`. Infected files are rejected (422) before anything is written and audited as `evidence.malware_rejected`. If the scanner is unreachable, uploads are blocked (503) unless `AMLPRO_EVIDENCE_SCAN_REQUIRED=false`. The scan result is stored per file and shown in the dashboard.
- **Key re-encryption**: `python -m app.rekey [--dry-run]` re-encrypts evidence files and MFA secrets with the primary key after rotation, verifying each file's SHA-256 before replacing it, so the previous key can be retired.

## Known limitations (do not overstate)

- SQLite + in-process rate limiting require a single application instance with a persistent volume.
- No SSO/SAML/OIDC or WebAuthn/passkeys yet.
- Malware scanning depends on an operator-run ClamAV daemon; signature-based scanning does not detect every threat.
- Evidence vault uses local disk rather than object storage with versioning.
- Audit chain is global, not per tenant; checkpoints are HMAC (symmetric), not asymmetric signatures or an external timestamping authority.
- No independent penetration test has been performed. Do not describe AMLPro as certified, breach-proof or tamper-proof.

## Delivery sequence

| Stage | Deliverable | Exit criteria |
|---|---|---|
| S1 | Blockchain API perimeter | All blockchain routers protected; unauthenticated integration tests pass |
| S2 | Tenant and case ownership | Cross-tenant and unassigned-case tests deny access; nested resources inherit policy |
| S3 | Password lifecycle and login protection | Done (PR #23) |
| S4 | MFA | Done — admin MFA enforced, recovery codes, replay and brute-force tests |
| S5 | Audit integrity | Done — modification, deletion, truncation and forged-checkpoint tests |
| S6 | Evidence vault | Done — encryption, tamper/substitution/missing-file, access and retention tests |
| S8 | Sessions, step-up, scanning, re-key | Done — idle timeout, session revocation, step-up, clamd scanning and rotation tests |
| S7 | Production hardening | Done in code — CSRF, headers, fail-closed config, readiness, backup/restore tests. Live deployment configuration and an external penetration test remain operator tasks |

## Security status language

A feature is **implemented** only when its server-side enforcement, persistence/migration behavior, negative tests and operational configuration are present. A successful unit test is not proof of production deployment. Do not describe AMLPro as certified, breach-proof, tamper-proof or production-ready without independent evidence.
