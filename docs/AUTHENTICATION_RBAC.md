# AMLPro Authentication and Role-Based Access

AMLPro now provides password authentication, server-managed opaque sessions and role-gated case/user management endpoints.

## Super Admin bootstrap

Set these server-side environment variables before starting the API for the first time:

```env
ENVIRONMENT=production
AMLPRO_CASES_DB_PATH=/var/lib/amlpro/amlpro_cases.sqlite3
AMLPRO_BOOTSTRAP_ADMIN_EMAIL=admin@example.com
AMLPRO_BOOTSTRAP_ADMIN_NAME=AMLPro Super Admin
AMLPRO_BOOTSTRAP_ADMIN_PASSWORD=use-a-unique-password-of-at-least-12-characters
AMLPRO_SESSION_HOURS=8
```

The Super Admin is created only when no Super Admin account exists (active or not); bootstrap never creates a second one. Remove the bootstrap password from the deployment environment after the initial account is created. Do not commit real secrets. If the Super Admin already exists, changing bootstrap environment values does not reset that account's password.

The database path must point to durable persistent storage. Keep the SQLite database and backups private to the backend host. SQLite storage is designed for one backend instance with a persistent local volume, not multiple horizontally scaled replicas.

## Login and session API

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/auth/login` | Authenticate email/password |
| GET | `/api/v1/auth/me` | Return current session identity |
| POST | `/api/v1/auth/logout` | Revoke current session |
| GET | `/api/v1/auth/users` | Super Admin: list users |
| POST | `/api/v1/auth/users` | Super Admin: create an Investigator |
| PATCH | `/api/v1/auth/users/{user_id}` | Super Admin: change name or deactivate an Investigator (roles cannot change) |

Successful login sets an HTTP-only, SameSite=Strict session cookie. The cookie is marked Secure in production. Sessions are opaque random tokens; only SHA-256 token hashes are stored in SQLite. Passwords are stored as PBKDF2-HMAC-SHA256 hashes with unique random salts (310,000 iterations). Login errors do not reveal whether an email exists.

For API clients that cannot use cookies, send the session token as `Authorization: Bearer <token>`. The browser dashboard uses the HTTP-only cookie and never stores the session token in localStorage.

## Roles — exactly two

AMLPro has exactly **two** roles (master prompt, section 4). There are no other roles.

| Capability | Super Admin | Investigator |
|---|:---:|:---:|
| Search wallets/transactions, graph, tracing, screening, reports, watchlists | Yes | Yes |
| Create cases; add notes and evidence | Yes | Yes |
| See and manage cases they own or are assigned (edit, close, reopen) | Yes | Yes |
| See and manage **all** cases; assign/reassign cases | Yes | No |
| Add **user notes** to addresses; remove their own notes | Yes | Yes |
| Add/import **sourced** address labels; remove any label | Yes | No |
| Update OFAC sanctions data; run network health checks | Yes | No |
| Evidence legal hold and deletion | Yes | No |
| Create Investigator accounts, deactivate them, reset their MFA, sign them out | Yes | No |
| Audit trail and audit-chain verification | Yes | No |

### The single Super Admin

- Exactly **one** Super Admin account can exist. This is enforced by the backend **and by the database**: the `users` table only accepts the roles `super_admin` and `investigator`, and a unique index allows only one `super_admin` row.
- The Super Admin is created once by the bootstrap settings below. It can never be created through the API or the dashboard; the API only creates Investigators.
- Roles cannot be changed through the API: there is no promotion (including self-promotion) to Super Admin, and the Super Admin cannot be demoted or deactivated.
- **MFA is always mandatory** for the Super Admin, in every environment. Until MFA is set up, the Super Admin's session can only complete MFA enrolment. `AMLPRO_MFA_REQUIRED_ROLES=investigator` can additionally require MFA for Investigators.
- **Forgotten password, no email set up — Super Admin (hosted):** set `AMLPRO_SUPER_ADMIN_RECOVERY_PASSWORD` (12+ characters, upper, lower, digit) in the deployment variables and redeploy. On start-up it sets that password, resets the Super Admin's MFA, clears its sign-in lockout and signs out every session, once per distinct value (a salted marker prevents re-applying after a later password change), and writes `user.super_admin_recovered_env` to the audit trail. If no Super Admin exists yet (for example `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD` was never set), it creates the Super Admin with `AMLPRO_BOOTSTRAP_ADMIN_EMAIL` and this password instead. Every outcome (created, recovered, already applied, rejected, missing email) is written to the deploy logs from `amlpro.auth`. Sign in, set up MFA, then remove the variable (production configuration warns while it is set).
- **Forgotten password, no email set up — Investigator:** the Super Admin uses *Temporary password* in User administration (`POST /api/v1/auth/users/{id}/password/reset`, step-up required). The Investigator is signed out everywhere, signs in with the temporary password and is asked to choose a new one.
- **Account recovery** (lost authenticator and recovery codes, or forgotten password without email configured): only on the server itself, with `py start_amlpro.py recover-admin` (or `python -m app.recover_super_admin [--password]` inside the container). It resets the Super Admin's MFA, optionally sets a new password, signs out every session and writes `user.super_admin_recovered_offline` to the audit trail. MFA must be set up again at the next sign-in. Nobody can reset the Super Admin's MFA through the website.

### Upgrading from the old three roles

Databases created before this change used `admin`, `senior_analyst` and `analyst`. At start-up AMLPro migrates them once, automatically:

- the oldest **active** `admin` (or the oldest `admin` if none is active) becomes the Super Admin;
- every other account — other admins, senior analysts, analysts — becomes an Investigator;
- passwords, MFA, sessions, cases and evidence are unchanged;
- the migration is recorded in the audit trail as `user.roles_migrated`, listing the Super Admin and every admin that became an Investigator.

The migration rebuilds the `users` table inside one transaction and aborts (changing nothing) if the row count or foreign-key check does not match. Take a backup first (`py start_amlpro.py backup`) as for any upgrade.

Case notes, evidence attribution and case activity events use the authenticated user's email, not the author name submitted by the browser.

Case access is tenant-scoped; Investigators can access only cases they own or are assigned (see ENTERPRISE_SECURITY_ARCHITECTURE.md).

## Password change and recovery

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/auth/password/change` | Change the signed-in user's password; revokes all active sessions |
| POST | `/api/v1/auth/password/recovery/request` | Request a one-time reset email; response does not disclose whether the account exists |
| POST | `/api/v1/auth/password/recovery/complete` | Complete reset using the emailed token; token is single-use and expires after `AMLPRO_PASSWORD_RESET_MINUTES` (default 20) |

Recovery requests are rate-limited by hashed email and client IP. Defaults are 3 requests per 15-minute window (`AMLPRO_PASSWORD_RECOVERY_LIMIT`, `AMLPRO_PASSWORD_RECOVERY_WINDOW_MINUTES`). Throttle events are written to the audit trail without storing the raw email in the rate-limit key table.

Configure email delivery on the backend before enabling password recovery in production:

```env
AMLPRO_SMTP_HOST=smtp.example.com
AMLPRO_SMTP_PORT=587
AMLPRO_SMTP_FROM=security@example.com
AMLPRO_SMTP_USERNAME=...
AMLPRO_SMTP_PASSWORD=...
AMLPRO_SMTP_STARTTLS=true
AMLPRO_PASSWORD_RESET_URL=https://your-amlpro-domain.example/dashboard/
AMLPRO_PASSWORD_RESET_MINUTES=20
AMLPRO_PASSWORD_RECOVERY_LIMIT=3
AMLPRO_PASSWORD_RECOVERY_WINDOW_MINUTES=15
```

The reset URL must point to the deployed dashboard login page (currently `/dashboard/`), which reads the `token` query parameter and renders the reset form. If SMTP host/from or the reset-page URL is missing, recovery email delivery is unavailable. The API intentionally returns the same generic response to avoid account enumeration; that response does not mean an email was delivered. Production configuration validation warns when SMTP/reset URL settings are missing.

## Multi-factor authentication

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/auth/mfa/verify` | Second login step: `{mfa_token, code}` (TOTP or recovery code) |
| GET | `/api/v1/auth/mfa/status` | MFA state for the current user |
| POST | `/api/v1/auth/mfa/enroll/start` | Re-enter password, receive setup key + `otpauth://` URI |
| POST | `/api/v1/auth/mfa/enroll/confirm` | Confirm a code; returns 10 one-time recovery codes |
| POST | `/api/v1/auth/mfa/recovery-codes` | Regenerate recovery codes (requires a current TOTP code) |
| POST | `/api/v1/auth/mfa/disable` | Password + code; not allowed for roles where MFA is mandatory |
| POST | `/api/v1/auth/users/{id}/mfa/reset` | Super Admin: reset an Investigator's MFA and revoke their sessions |
| POST | `/api/v1/auth/step-up` | Re-verify identity (`code`, or `password` without MFA) for sensitive actions |
| GET | `/api/v1/auth/sessions` | List your active sessions |
| DELETE | `/api/v1/auth/sessions/{id}` | Revoke one of your sessions |
| POST | `/api/v1/auth/sessions/revoke-others` | Sign out every other session |
| POST | `/api/v1/auth/users/{id}/sessions/revoke` | Super Admin: sign a user out everywhere |

Sessions are revoked after `AMLPRO_SESSION_IDLE_MINUTES` (default 30) of inactivity. Sensitive actions return 403 `step_up_required` unless identity was verified within `AMLPRO_STEP_UP_MINUTES` (default 10).

When a user has MFA, `POST /api/v1/auth/login` returns `{"mfa_required": true, "mfa_token": …}` and no session cookie. When the user's role requires MFA but it is not enrolled, login returns `mfa_enrollment_required: true` with a restricted session that can only complete enrollment.

## CSRF

Browser sessions receive an `amlpro_csrf` cookie. Every cookie-authenticated `POST/PUT/PATCH/DELETE` under `/api/` must send the same value in the `X-CSRF-Token` header (the dashboard does this automatically). Bearer-token API clients are exempt.

## Security and deployment requirements

- Use HTTPS in production. Cookies are Secure only when `ENVIRONMENT=production` or `prod`.
- Production requires `AMLPRO_ENCRYPTION_KEY`, `AMLPRO_AUDIT_SIGNING_KEY`, `AMLPRO_EVIDENCE_DIR` and `AMLPRO_CASES_DB_PATH`; see `SECURITY_OPERATIONS.md`.
- Keep bootstrap credentials and database files out of source control; remove the bootstrap password after the Super Admin is created.
- Deactivation, password change/reset and MFA changes revoke sessions.
- Authentication, authorization denials and all case/evidence/investigation actions are written to the hash-chained audit trail (`/api/v1/audit/*`).
- Not included: SSO/SAML/OIDC, WebAuthn/passkeys.

## Local development

For the local Super Admin, set `AMLPRO_BOOTSTRAP_ADMIN_EMAIL` and `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD` before starting the backend. Use a password of at least 12 characters. Open `/dashboard/` and sign in. In development the cookie is not marked Secure; never use development settings on a public production deployment.

## Turning on email sign-in codes and password-reset emails

Both work only when the server can send email. Check `GET /api/v1/auth/options`: `email_code` and `password_reset_email` must be `true`. Set these deployment variables (any SMTP provider; free tiers such as Brevo, or a Gmail account with an app password, are enough for a small team):

```
AMLPRO_SMTP_HOST=smtp-relay.brevo.com      # or smtp.gmail.com
AMLPRO_SMTP_PORT=587
AMLPRO_SMTP_STARTTLS=true
AMLPRO_SMTP_USERNAME=<SMTP login>
AMLPRO_SMTP_PASSWORD=<SMTP key or app password>
AMLPRO_SMTP_FROM=AMLPro <alerts@your-domain>
AMLPRO_PASSWORD_RESET_URL=https://<your AMLPro host>/dashboard/
```

After a redeploy, the sign-in page offers "Email me a sign-in code" and "Forgot password?", for the Super Admin and every Investigator. MFA, where enrolled, is still required after an email code.

## Email delivery over HTTPS (Brevo)

Some hosts block outbound SMTP ports; Railway's Free, Trial and Hobby plans do (SMTP needs Railway Pro). AMLPro can send sign-in codes and reset links through Brevo's HTTPS API instead:

| Variable | Value |
|---|---|
| `AMLPRO_SMTP_FROM` | A sender address verified in Brevo (Senders, domains & dedicated IPs → Senders) |
| `AMLPRO_BREVO_API_KEY` | A Brevo API key (SMTP & API → API keys). Secret: set it only in the host's variables |
| `AMLPRO_PASSWORD_RESET_URL` | `https://<your-domain>/dashboard/` |
| `AMLPRO_EMAIL_SENDER_NAME` | Optional display name, default `AMLPro` |

When `AMLPRO_BREVO_API_KEY` is set it is used and SMTP settings are ignored. A failed delivery is logged by the `amlpro.auth` logger with the provider's reason (never the key, the recipient or the code).

## Self sign-up with Super Admin approval

When email works (`/api/v1/auth/options` → `signup: true`), the sign-in page shows **Create account**:

1. The visitor enters name, email, optional organisation and a password (12+, upper, lower, digit).
2. A 6-digit code is emailed (15 minutes, 5 attempts). Entering it verifies the email; the account is then **pending**.
3. The Super Admin gets an email and sees the request under **Users → Sign-up requests**: Approve (active Investigator, person emailed) or Reject (optional reason, person emailed).

Responses never reveal whether an email already has an account (the existing owner gets a warning email). Requests are throttled per email and IP. Pending, unverified and rejected accounts cannot sign in; with the right password they are told why. Turn sign-up off with `AMLPRO_SELF_SIGNUP=0`.

API: `POST /api/v1/auth/signup`, `/signup/verify`, `/signup/resend` (public); `GET /api/v1/auth/signups`, `POST /api/v1/auth/signups/{id}/approve|reject` (Super Admin, recent sign-in).
