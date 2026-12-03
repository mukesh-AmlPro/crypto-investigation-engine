# AMLPro Authentication and Role-Based Access

AMLPro now provides password authentication, server-managed opaque sessions and role-gated case/user management endpoints.

## First administrator bootstrap

Set these server-side environment variables before starting the API for the first time:

```env
ENVIRONMENT=production
AMLPRO_CASES_DB_PATH=/var/lib/amlpro/amlpro_cases.sqlite3
AMLPRO_BOOTSTRAP_ADMIN_EMAIL=admin@example.com
AMLPRO_BOOTSTRAP_ADMIN_NAME=AMLPro Administrator
AMLPRO_BOOTSTRAP_ADMIN_PASSWORD=use-a-unique-password-of-at-least-12-characters
AMLPRO_SESSION_HOURS=8
```

The first administrator is created only when the user table has no active administrator. Remove the bootstrap password from the deployment environment after the initial account is created. Do not commit real secrets. If an administrator account already exists, changing bootstrap environment values does not reset that account's password.

The database path must point to durable persistent storage. Keep the SQLite database and backups private to the backend host. SQLite storage is designed for one backend instance with a persistent local volume, not multiple horizontally scaled replicas.

## Login and session API

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/auth/login` | Authenticate email/password |
| GET | `/api/v1/auth/me` | Return current session identity |
| POST | `/api/v1/auth/logout` | Revoke current session |
| GET | `/api/v1/auth/users` | Admin: list users |
| POST | `/api/v1/auth/users` | Admin: create a user |
| PATCH | `/api/v1/auth/users/{user_id}` | Admin: change role/name or deactivate |

Successful login sets an HTTP-only, SameSite=Strict session cookie. The cookie is marked Secure in production. Sessions are opaque random tokens; only SHA-256 token hashes are stored in SQLite. Passwords are stored as PBKDF2-HMAC-SHA256 hashes with unique random salts (310,000 iterations). Login errors do not reveal whether an email exists.

For API clients that cannot use cookies, send the session token as `Authorization: Bearer <token>`. The browser dashboard uses the HTTP-only cookie and never stores the session token in localStorage.

## Roles

| Capability | Admin | Senior Analyst | Analyst |
|---|---:|---:|---:|
| View cases | Yes | Yes | Yes |
| Create cases | Yes | Yes | Yes |
| Add notes/evidence references | Yes | Yes | Yes |
| Update case fields/status | Yes | Yes | No |
| List/create/update users | Yes | No | No |

Case notes, evidence attribution and case activity events use the authenticated user's email, not the author name submitted by the browser. Admin accounts cannot be disabled/demoted if that would leave no active administrator; an administrator cannot disable their own account.

Case access is tenant-scoped; analysts can access only cases they own or are assigned (see ENTERPRISE_SECURITY_ARCHITECTURE.md).

## Multi-factor authentication

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/auth/mfa/verify` | Second login step: `{mfa_token, code}` (TOTP or recovery code) |
| GET | `/api/v1/auth/mfa/status` | MFA state for the current user |
| POST | `/api/v1/auth/mfa/enroll/start` | Re-enter password, receive setup key + `otpauth://` URI |
| POST | `/api/v1/auth/mfa/enroll/confirm` | Confirm a code; returns 10 one-time recovery codes |
| POST | `/api/v1/auth/mfa/recovery-codes` | Regenerate recovery codes (requires a current TOTP code) |
| POST | `/api/v1/auth/mfa/disable` | Password + code; not allowed for roles where MFA is mandatory |
| POST | `/api/v1/auth/users/{id}/mfa/reset` | Admin: reset another user's MFA and revoke their sessions |
| POST | `/api/v1/auth/step-up` | Re-verify identity (`code`, or `password` without MFA) for sensitive actions |
| GET | `/api/v1/auth/sessions` | List your active sessions |
| DELETE | `/api/v1/auth/sessions/{id}` | Revoke one of your sessions |
| POST | `/api/v1/auth/sessions/revoke-others` | Sign out every other session |
| POST | `/api/v1/auth/users/{id}/sessions/revoke` | Admin: sign a user out everywhere |

Sessions are revoked after `AMLPRO_SESSION_IDLE_MINUTES` (default 30) of inactivity. Sensitive actions return 403 `step_up_required` unless identity was verified within `AMLPRO_STEP_UP_MINUTES` (default 10).

When a user has MFA, `POST /api/v1/auth/login` returns `{"mfa_required": true, "mfa_token": …}` and no session cookie. When the user's role requires MFA but it is not enrolled, login returns `mfa_enrollment_required: true` with a restricted session that can only complete enrollment.

## CSRF

Browser sessions receive an `amlpro_csrf` cookie. Every cookie-authenticated `POST/PUT/PATCH/DELETE` under `/api/` must send the same value in the `X-CSRF-Token` header (the dashboard does this automatically). Bearer-token API clients are exempt.

## Security and deployment requirements

- Use HTTPS in production. Cookies are Secure only when `ENVIRONMENT=production` or `prod`.
- Production requires `AMLPRO_ENCRYPTION_KEY`, `AMLPRO_AUDIT_SIGNING_KEY`, `AMLPRO_EVIDENCE_DIR` and `AMLPRO_CASES_DB_PATH`; see `SECURITY_OPERATIONS.md`.
- Keep bootstrap credentials and database files out of source control; remove the bootstrap password after first admin creation.
- Deactivation, role changes, password change/reset and MFA changes revoke sessions.
- Authentication, authorization denials and all case/evidence/investigation actions are written to the hash-chained audit trail (`/api/v1/audit/*`).
- Not included: SSO/SAML/OIDC, WebAuthn/passkeys.

## Local development

For a local first administrator, set `AMLPRO_BOOTSTRAP_ADMIN_EMAIL` and `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD` before starting the backend. Use a password of at least 12 characters. Open `/dashboard/` and sign in. In development the cookie is not marked Secure; never use development settings on a public production deployment.
