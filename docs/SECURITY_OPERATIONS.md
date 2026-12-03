# AMLPro Security Operations Guide

Deployment, key management, backup and incident runbooks for the controls described in `ENTERPRISE_SECURITY_ARCHITECTURE.md`.

## 1. Required production configuration

The service **refuses to start** in production (`ENVIRONMENT=production`) if a required value is missing or invalid.

| Variable | Required | Purpose |
|---|---|---|
| `ENVIRONMENT` | yes | `production` enables Secure cookies, HSTS, admin MFA, docs off, fail-closed checks |
| `AMLPRO_CASES_DB_PATH` | yes | SQLite file on a persistent volume, e.g. `/var/lib/amlpro/amlpro_cases.sqlite3` |
| `AMLPRO_EVIDENCE_DIR` | yes | Private directory for encrypted evidence, e.g. `/var/lib/amlpro/evidence_vault` |
| `AMLPRO_ENCRYPTION_KEY` | yes | Fernet key encrypting MFA secrets and evidence files |
| `AMLPRO_AUDIT_SIGNING_KEY` | yes | ≥32-character secret for audit checkpoint HMACs (must differ from the encryption key) |
| `AMLPRO_AUDIT_CHECKPOINT_DIR` | strongly recommended | Append-only storage for signed checkpoints, separate from the database volume |
| `AMLPRO_ALLOWED_HOSTS` | recommended | Comma-separated host names, e.g. `amlpro.example.com` |
| `AMLPRO_MFA_REQUIRED_ROLES` | optional | Default `admin` in production. Example: `admin,senior_analyst,analyst` |
| `AMLPRO_SESSION_HOURS` | optional | Session lifetime, default 8 |
| `AMLPRO_API_RATE_LIMIT_PER_MINUTE` | optional | Default 600 per client IP in production; `0` disables |
| `AMLPRO_EVIDENCE_MAX_BYTES` | optional | Default 26214400 (25 MB) |
| `AMLPRO_EVIDENCE_RETENTION_DAYS` | optional | Default 2555 (~7 years) |
| `AMLPRO_AUDIT_CHECKPOINT_INTERVAL` | optional | Automatic checkpoint every N audit entries, default 100 |
| `AMLPRO_ENABLE_API_DOCS` | optional | `true` to expose `/docs` in production (not recommended publicly) |
| `AMLPRO_ENCRYPTION_KEYS_PREVIOUS` | rotation only | Comma-separated old Fernet keys still allowed to decrypt |
| `FORWARDED_ALLOW_IPS` | behind a proxy | IP(s) of your load balancer so client IPs in throttling/audit are real |
| SMTP: `AMLPRO_SMTP_HOST`, `AMLPRO_SMTP_PORT`, `AMLPRO_SMTP_FROM`, `AMLPRO_SMTP_USERNAME`, `AMLPRO_SMTP_PASSWORD`, `AMLPRO_PASSWORD_RESET_URL` | for password recovery | Recovery emails are not delivered without them |

First administrator (remove the password variable after first start):
`AMLPRO_BOOTSTRAP_ADMIN_EMAIL`, `AMLPRO_BOOTSTRAP_ADMIN_NAME`, `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD`.

### Generate keys

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"   # AMLPRO_ENCRYPTION_KEY
python -c "import secrets; print(secrets.token_urlsafe(48))"                                  # AMLPRO_AUDIT_SIGNING_KEY
```

Store both in your platform's secret manager. **Losing `AMLPRO_ENCRYPTION_KEY` makes all evidence files and MFA enrollments unrecoverable.** Keep an offline, access-controlled escrow copy.

### First sign-in

1. Deploy with the bootstrap variables and open `/dashboard/`.
2. Sign in as the administrator. Because MFA is mandatory for admins, the dashboard shows the MFA setup screen; the session cannot reach any other API until enrollment completes.
3. Add the setup key to an authenticator app, confirm a code, and store the 10 recovery codes offline.
4. Remove `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD` from the environment and redeploy.
5. Create analyst accounts from User administration.

## 2. Running the container

```bash
docker build -t amlpro .
docker run -d --name amlpro -p 8000:8000 \
  -v amlpro-data:/var/lib/amlpro \
  -v /mnt/worm/amlpro-checkpoints:/var/lib/amlpro-checkpoints \
  -e AMLPRO_AUDIT_CHECKPOINT_DIR=/var/lib/amlpro-checkpoints \
  --env-file /secure/amlpro.env amlpro
```

Run exactly **one** instance (SQLite and the rate limiter are process-local). Terminate TLS at a reverse proxy and set `FORWARDED_ALLOW_IPS` to that proxy's address.

Health endpoints: `/health` (process alive), `/ready` (database, evidence storage and configuration OK; 503 otherwise).

## 3. Key rotation

1. Generate a new Fernet key.
2. Set `AMLPRO_ENCRYPTION_KEY=<new>` and `AMLPRO_ENCRYPTION_KEYS_PREVIOUS=<old>`; restart. New data uses the new key; existing data still decrypts.
3. Keep the old key in `…_PREVIOUS` until all evidence has been re-encrypted (a re-encryption job is a planned follow-up) — do not remove it before then.

Rotating `AMLPRO_AUDIT_SIGNING_KEY`: create a checkpoint with the old key, switch keys, create a new checkpoint. Checkpoints signed with an unknown key are reported as unverifiable rather than valid; retain the old key offline for historical verification.

## 4. Audit trail operations

- Verify integrity daily: `GET /api/v1/audit/verify` (dashboard: *Security audit trail → Verify integrity*). Alert on `"valid": false`.
- Create an external checkpoint at least daily (`POST /api/v1/audit/checkpoints`) so tail truncation is detectable; schedule it from your job runner with an admin bearer session or via `python -c "from app.audit import create_checkpoint; print(create_checkpoint('scheduler'))"` on the host.
- Ship stdout JSON logs (access + audit lines) to your log platform. Suggested alerts: repeated `auth.login` failures/denials, `auth.mfa_verify` failures, `authz.denied`, `case.access_denied`, `security.csrf_rejected`, `evidence.integrity_failure`, any `audit.chain_verified` with outcome `failure`.

## 5. Backup and restore

```bash
cd backend
python -m app.backup create --output /backups          # consistent online backup + manifest
python -m app.backup verify /backups/amlpro-backup-…    # SHA-256 manifest + SQLite integrity check
python -m app.backup restore /backups/amlpro-backup-… --force   # service stopped; old data moved aside
```

- Backups contain the database, encrypted evidence and checkpoint file, **never keys**. Restoring requires the same `AMLPRO_ENCRYPTION_KEY` and `AMLPRO_AUDIT_SIGNING_KEY`.
- Encrypt backups at the storage layer and keep them in a separate account/bucket.
- Perform a restore drill at least quarterly: restore into a staging environment, run `/ready`, `GET /api/v1/audit/verify` and `POST /api/v1/cases/{id}/evidence/verify` on sample cases.

## 6. Incident runbooks

**Suspected account compromise** — Deactivate the user (`PATCH /api/v1/auth/users/{id}` `{"is_active": false}`), which revokes sessions. If the second factor may be compromised, reset MFA (`POST /api/v1/auth/users/{id}/mfa/reset`). Review the user's actions with `GET /api/v1/audit/events?actor_user_id=…`.

**Lost authenticator** — The user signs in with a recovery code, then generates new codes. If no codes remain, another administrator resets their MFA after out-of-band identity verification.

**Evidence integrity failure** — The file is automatically withheld. Preserve the vault directory as-is, restore the file from the most recent verified backup into a staging environment, compare hashes, and record findings in the case notes. Investigate host access logs.

**Audit chain verification failure** — Treat as a security incident. Snapshot the database and checkpoint storage immediately, do not "repair" the chain, compare with the latest verified backup and external checkpoints to bound the affected range.

## 7. Pre-production checklist

- [ ] All required variables set from a secret manager; `/ready` returns 200
- [ ] HTTPS only, `AMLPRO_ALLOWED_HOSTS` set, `FORWARDED_ALLOW_IPS` set to the proxy
- [ ] Admin MFA enrolled; bootstrap password removed
- [ ] Checkpoint directory on separate append-only storage; daily checkpoint + verification scheduled
- [ ] Backups scheduled and one restore drill completed
- [ ] Log shipping and the alerts in §4 configured
- [ ] SMTP configured and a password-recovery email tested
- [ ] Independent penetration test performed and findings remediated
