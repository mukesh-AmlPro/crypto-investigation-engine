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

This is a role-level policy, not per-case assignment isolation: authenticated users can view all cases. Case ownership/tenant isolation is a future control.

## Security and deployment requirements

- Use HTTPS in production. The session cookie is Secure only when `ENVIRONMENT=production` or `prod`.
- Keep bootstrap credentials and database files out of source control.
- Remove the bootstrap password environment variable after first admin creation.
- Use a persistent mounted volume and encrypted backups with access controls.
- Do not expose SQLite to the public internet.
- No self-service registration, password reset/change flow, MFA, SSO, account recovery, per-case access isolation, or login rate-limiting is included in this milestone.
- Case-management endpoints require a valid session. Existing blockchain read/investigation endpoints are not all protected by this RBAC layer yet; do not treat the current dashboard login as a complete API perimeter for every endpoint.
- User disablement revokes that user's active sessions. Password changes and forced credential rotation need a dedicated account recovery workflow.
- Audit event records are application-level records, not a cryptographically tamper-evident audit vault.

## Local development

For a local first administrator, set `AMLPRO_BOOTSTRAP_ADMIN_EMAIL` and `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD` before starting the backend. Use a password of at least 12 characters. Open `/dashboard/` and sign in. In development the cookie is not marked Secure; never use development settings on a public production deployment.
