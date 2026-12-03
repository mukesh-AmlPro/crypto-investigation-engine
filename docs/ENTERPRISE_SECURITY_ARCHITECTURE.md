# AMLPro Enterprise Security & Investigation Controls

## Objective

Establish a defensible security boundary for AMLPro's read-only blockchain investigation APIs and its investigation records. Security controls must be enforced server-side, tested at the API boundary, and observable through audit events. Hiding a UI action is never authorization.

## Current baseline (verified in source)

- Password authentication uses PBKDF2-HMAC-SHA256 with per-password random salts and 310,000 iterations.
- Opaque random sessions are stored as SHA-256 token hashes, with expiry and revocation.
- Browser sessions use an HttpOnly, SameSite=Strict cookie; Secure is enabled for production environment settings.
- Roles currently are admin, senior_analyst and analyst.
- Case routes require authentication; case update operations are role-gated.
- Case notes, evidence references and case events record the authenticated actor.
- Existing case visibility is organization-wide: there is no enforced case ownership or tenant boundary.
- Before this security perimeter change, blockchain routers were not consistently protected by authentication.
- Case event rows are application-level append-only through current routes; the SQLite database itself is not tamper-evident.
- Evidence records currently store references and metadata, not immutable binary evidence objects with verified integrity.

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
- Case authorization is tenant-scoped; analysts can see only cases they own or are assigned.
- Case detail, notes, evidence and events authorize the parent case before access.
- Admins and senior analysts can manage cases within their own tenant. Analysts cannot reassign or close cases.

### Tenant and case-level authorization

- User and case rows have tenant identifiers; case rows record owner and resolved assignee user IDs.
- New cases default to the authenticated creator as owner.
- Assignment requires an active same-tenant user; unresolved legacy free-text assignments do not grant access.
- Analyst access is limited to owned or assigned cases; admin/senior access is tenant-wide.
- Analyst updates are limited to description/status and analysts cannot close cases.
- Existing rows migrate additively with the legacy tenant value `default`. Back up the SQLite database before deployment and verify migrated ownership/assignment records before granting analyst access.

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

### Remaining MFA

Add TOTP enrollment with a one-time recovery-code set. Store TOTP secrets encrypted at rest using a deployment-managed key; store recovery-code hashes only. Require MFA for administrators and support policy-based enforcement for other roles. Require step-up authentication for sensitive actions. Never claim MFA is enabled until enrollment and verification are enforced at login.

### 2. Audit trail

Create a centralized audit event service for authentication, authorization denials, user lifecycle, case lifecycle, investigation queries, exports, evidence operations and security settings. Include actor ID, tenant ID, event type, timestamp, request/correlation ID, target object, outcome and carefully allow-listed metadata. Exclude credentials, session tokens, secrets and unnecessary personal data.

For tamper evidence, use canonical event serialization and a per-tenant hash chain (sequence, previous hash, event hash), with periodic signed checkpoints exported to independently controlled append-only/WORM storage. A hash chain in the same writable SQLite database alone is not a tamper-proof vault. Define retention, clock synchronization, backup, verification and incident procedures.

### 3. Evidence integrity and storage

Separate evidence blobs from application metadata. Store blobs in private object storage with encryption at rest, strict tenant/case authorization, versioning and retention controls. On ingest, compute SHA-256, record byte length, media type, uploader, timestamp and source metadata; verify the digest on retrieval/export. Preserve original bytes; derived previews/redactions must be separate linked artifacts. Use short-lived signed download URLs only after authorization. Scan uploads, restrict file types/size, and prevent path traversal and public bucket access.

### 4. Operational controls

- HTTPS only in production; secure cookie and explicit trusted-host/CORS policy.
- CSRF protection for cookie-authenticated state-changing requests.
- Security headers and request size/time limits.
- Secrets manager and key rotation; no secrets in source or logs.
- Database backups, restore drills, encryption and least-privilege host access.
- Dependency and static analysis, secret scanning, SBOM and vulnerability response.
- Centralized structured logs, alerting and incident runbooks.
- Independent penetration test before production security claims.

## Delivery sequence

| Stage | Deliverable | Exit criteria |
|---|---|---|
| S1 | Blockchain API perimeter | All blockchain routers protected; unauthenticated integration tests pass |
| S2 | Tenant and case ownership | Cross-tenant and unassigned-case tests deny access; nested resources inherit policy |
| S3 | Password lifecycle and login protection | Implemented on feature branch; CI validation and merge pending |
| S4 | MFA | Admin MFA enforced; recovery and step-up flows tested |
| S5 | Audit integrity | Events cover critical actions; chain verification and signed checkpoint tests pass |
| S6 | Evidence vault | Private blob storage, digest verification, access and retention tests pass |
| S7 | Production hardening | Restore, monitoring, security review and penetration-test remediation complete |

## Security status language

A feature is **implemented** only when its server-side enforcement, persistence/migration behavior, negative tests and operational configuration are present. A successful unit test is not proof of production deployment. Do not describe AMLPro as certified, breach-proof, tamper-proof or production-ready without independent evidence.
