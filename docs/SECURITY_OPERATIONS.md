# AMLPro Security Operations Guide

Deployment, key management, backup and incident runbooks for the controls described in `ENTERPRISE_SECURITY_ARCHITECTURE.md`.

## 1. Required production configuration

The service **refuses to start** in production (`ENVIRONMENT=production`) if a required value is missing or invalid.

| Variable | Required | Purpose |
|---|---|---|
| `ENVIRONMENT` | yes | `production` enables Secure cookies, HSTS, docs off, fail-closed checks |
| `AMLPRO_CASES_DB_PATH` | yes | SQLite file on a persistent volume, e.g. `/var/lib/amlpro/amlpro_cases.sqlite3` |
| `AMLPRO_EVIDENCE_DIR` | yes | Private directory for encrypted evidence, e.g. `/var/lib/amlpro/evidence_vault` |
| `AMLPRO_ENCRYPTION_KEY` | yes | Fernet key encrypting MFA secrets and evidence files |
| `AMLPRO_AUDIT_SIGNING_KEY` | yes | ≥32-character secret for audit checkpoint HMACs (must differ from the encryption key) |
| `AMLPRO_AUDIT_CHECKPOINT_DIR` | strongly recommended | Append-only storage for signed checkpoints, separate from the database volume |
| `AMLPRO_ALLOWED_HOSTS` | recommended | Comma-separated host names, e.g. `amlpro.example.com` |
| `AMLPRO_MFA_REQUIRED_ROLES` | optional | The Super Admin always needs MFA. Set `investigator` to require it for Investigators too. |
| `AMLPRO_SESSION_HOURS` | optional | Session lifetime, default 8 |
| `AMLPRO_API_RATE_LIMIT_PER_MINUTE` | optional | Default 600 per client IP in production; `0` disables |
| `AMLPRO_RATE_LIMIT_SHARED` | optional | On automatically when `WEB_CONCURRENCY` is above 1: the API limit is shared by all workers through `amlpro_rate_limit.sqlite3` next to the case database (hashed client address and a count only). `1` forces it on, `0` off |
| `AMLPRO_PROVIDER_CALL_BUDGET_PER_REQUEST` | optional | Default 1000 (1–20000). Every outbound provider attempt in one API request, retries included, counts against it; when used up the request stops with 503 `provider_budget_exhausted`. Usage is in the `X-AMLPro-Provider-Calls` response header |
| `AMLPRO_MAX_CONCURRENT_HEAVY_REQUESTS` / `AMLPRO_HEAVY_QUEUE_SECONDS` | optional | Defaults 4 and 5 s. Traces, cross-chain checks, canvas expansions, history exports and reports beyond 4 at once per worker wait up to 5 s, then get 503 `server_busy` with Retry-After before any provider call or quota use. Light requests are never queued. Figures are in Control centre → Data |
| `AMLPRO_EVIDENCE_TENANT_MAX_BYTES` | optional | Default 1 GiB. Total live evidence per organisation; an upload that would exceed it is refused with 413 `evidence_storage_limit_reached` before anything is written, and the refusal is audited. Deleting evidence past retention frees space. Keep it below the free volume size |
| `AMLPRO_BACKUP_MAX_TOTAL_BYTES` | optional | Default 2 GiB. All kept backups together; after each backup the oldest are removed until they fit (the newest is always kept). If the last backup alone is larger, no new backup is written (507 `backup_space_limit_reached`, audited) and existing backups are kept |
| `AMLPRO_EVIDENCE_MAX_BYTES` | optional | Default 26214400 (25 MB) |
| `AMLPRO_EVIDENCE_RETENTION_DAYS` | optional | Default 2555 (~7 years) |
| `AMLPRO_AUDIT_CHECKPOINT_INTERVAL` | optional | Automatic checkpoint every N audit entries, default 100 |
| `AMLPRO_ENABLE_API_DOCS` | optional | `true` to expose `/docs` in production (not recommended publicly) |
| `AMLPRO_SESSION_IDLE_MINUTES` | optional | Revoke sessions idle this long, default 30 (`0` disables) |
| `AMLPRO_STEP_UP_MINUTES` | optional | Re-verification window for sensitive actions, default 10 |
| `AMLPRO_EVIDENCE_SCANNER` | strongly recommended | `clamd` to scan evidence with ClamAV (default `none`) |
| `AMLPRO_CLAMD_HOST` / `AMLPRO_CLAMD_PORT` | with clamd | ClamAV daemon address, default `127.0.0.1:3310` |
| `AMLPRO_EVIDENCE_SCAN_REQUIRED` | optional | Default `true` when a scanner is set: block uploads if the scanner is down |
| `AMLPRO_ENCRYPTION_KEYS_PREVIOUS` | rotation only | Comma-separated old Fernet keys still allowed to decrypt |
| `FORWARDED_ALLOW_IPS` | behind a proxy | IP(s) of your load balancer so client IPs in throttling/audit are real |
| SMTP: `AMLPRO_SMTP_HOST`, `AMLPRO_SMTP_PORT`, `AMLPRO_SMTP_FROM`, `AMLPRO_SMTP_USERNAME`, `AMLPRO_SMTP_PASSWORD`, `AMLPRO_PASSWORD_RESET_URL` | for password recovery | Recovery emails are not delivered without them |

Super Admin (remove the password variable after first start):
`AMLPRO_BOOTSTRAP_ADMIN_EMAIL`, `AMLPRO_BOOTSTRAP_ADMIN_NAME`, `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD`.

### Generate keys

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"   # AMLPRO_ENCRYPTION_KEY
python -c "import secrets; print(secrets.token_urlsafe(48))"                                  # AMLPRO_AUDIT_SIGNING_KEY
```

Store both in your platform's secret manager. **Losing `AMLPRO_ENCRYPTION_KEY` makes all evidence files and MFA enrollments unrecoverable.** Keep an offline, access-controlled escrow copy.

### First sign-in

1. Deploy with the bootstrap variables and open `/dashboard/`.
2. Sign in as the Super Admin. Because MFA is always mandatory for the Super Admin, the dashboard shows the MFA setup screen; the session cannot reach any other API until enrollment completes.
3. Add the setup key to an authenticator app, confirm a code, and store the 10 recovery codes offline.
4. Remove `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD` from the environment and redeploy.
5. Create Investigator accounts from User administration.

## 2. Running the container

```bash
docker build -t amlpro .
docker run -d --name amlpro -p 8000:8000 \
  -v amlpro-data:/var/lib/amlpro \
  -v /mnt/worm/amlpro-checkpoints:/var/lib/amlpro-checkpoints \
  -e AMLPRO_AUDIT_CHECKPOINT_DIR=/var/lib/amlpro-checkpoints \
  --env-file /secure/amlpro.env amlpro
```

`docker-compose.yml` runs AMLPro together with a ClamAV daemon (`docker compose up -d`; put secrets in `amlpro.env`). ClamAV needs several minutes and ~1.5 GB RAM to load signatures on first start; uploads return 503 until it is ready.

Run exactly **one** instance (SQLite and the rate limiter are process-local). The image starts one uvicorn worker. Sign-in throttling and lockouts are stored in the database and shared by every worker, but the per-client API rate limit is kept in each worker's memory; in production a `WEB_CONCURRENCY` above 1 raises a configuration warning because the effective API limit multiplies by the worker count. Terminate TLS at a reverse proxy and set `FORWARDED_ALLOW_IPS` to that proxy's address.

Provider URLs entered in the dashboard (Super Admin, step-up) must be `https://` on a public host: loopback, private, link-local (including cloud metadata such as `169.254.169.254`), reserved, CGNAT and single-label or `.local`/`.internal` host names are refused, as are URLs with embedded credentials. To use a self-hosted node on a private address, the operator sets `AMLPRO_ALLOW_PRIVATE_PROVIDER_URLS=1` in the environment; URLs set directly as environment variables are operator-controlled and not filtered. The check is on the URL as written; it does not resolve DNS, so a public name that resolves to a private address is not detected.

Health endpoints: `/health` (process alive), `/ready` (database, evidence storage and configuration OK; 503 otherwise).

## 3. Key rotation

1. Generate a new Fernet key.
2. Set `AMLPRO_ENCRYPTION_KEY=<new>` and `AMLPRO_ENCRYPTION_KEYS_PREVIOUS=<old>`; restart. New data uses the new key; existing data still decrypts.
3. Re-encrypt existing data: `python -m app.rekey --dry-run`, then `python -m app.rekey`. Each evidence file is decrypted, its SHA-256 checked, re-encrypted, verified again and atomically replaced; MFA secrets are rotated in the database.
4. When the report shows `"failed": 0`, take a backup, remove the old key from `AMLPRO_ENCRYPTION_KEYS_PREVIOUS` and restart. Keep an offline escrow copy of the old key until the next verified backup cycle.

Rotating `AMLPRO_AUDIT_SIGNING_KEY`: create a checkpoint with the old key, switch keys, create a new checkpoint. Checkpoints signed with an unknown key are reported as unverifiable rather than valid; retain the old key offline for historical verification.

## 4. Audit trail operations

- Verify integrity daily: `GET /api/v1/audit/verify` (dashboard: *Security audit trail → Verify integrity*). Alert on `"valid": false`.
- Create an external checkpoint at least daily (`POST /api/v1/audit/checkpoints`) so tail truncation is detectable; schedule it from your job runner with a Super Admin bearer session or via `python -c "from app.audit import create_checkpoint; print(create_checkpoint('scheduler'))"` on the host.
- Ship stdout JSON logs (access + audit lines) to your log platform. Suggested alerts: repeated `auth.login` failures/denials, `auth.mfa_verify` failures, `authz.denied`, `case.access_denied`, `security.csrf_rejected`, `evidence.integrity_failure`, any `audit.chain_verified` with outcome `failure`.

## 5. Backup and restore

```bash
cd backend
python -m app.backup create --output /backups          # consistent online backup + manifest
python -m app.backup verify /backups/amlpro-backup-…    # SHA-256 manifest + SQLite integrity check
python -m app.backup restore /backups/amlpro-backup-… --force   # service stopped; old data moved aside
```

- Backups contain the database, encrypted evidence and configured external checkpoint file, **never keys**. Restoring requires the same `AMLPRO_ENCRYPTION_KEY` and `AMLPRO_AUDIT_SIGNING_KEY`; escrow both independently from the backup location.
- The manifest records each payload file's SHA-256 and byte size. Verification rejects missing/extra files, path traversal, symbolic links, size/hash mismatches, unsupported manifest versions and failed SQLite integrity checks. These checks detect corruption and accidental tampering; they do not make a writable backup repository immutable or cryptographically authenticate a manifest rewritten by an attacker.
- Encrypt backups at the storage layer and keep them in a separate account/bucket with versioning or object-lock/WORM retention. Restrict backup write/delete permissions separately from application operators.
- Stop the application before restore. Restore first verifies the backup and stages the database, evidence and any included checkpoint beside their destinations. It then moves current data aside and installs the staged files; if installation fails, it removes partial replacements and attempts to roll the previous data back. If the backup has no external checkpoint file, any target-only checkpoint is moved aside rather than mixed with the restored database. Keep the service stopped and inspect the data/rollback result after any restore error.
- A successful CLI restore is not a completed disaster-recovery drill: start the restored service in an isolated staging environment, run `/ready`, `GET /api/v1/audit/verify` and `POST /api/v1/cases/{id}/evidence/verify` on sample cases, then test a representative evidence download.
- Perform and record a restore drill at least quarterly, including measured recovery time and the newest successfully restored backup timestamp.

### Windows storage access checks

Provision the database, evidence vault, backup output and external checkpoint beneath directories with NTFS access rules appropriate to each role. Assign the service identity only the access it requires and keep operator, checkpoint and backup permissions separate. Configure and verify these rules before copying evidence or keys onto the host.

Check the effective inherited and explicit entries with `Get-Acl -LiteralPath <directory>` or `icacls <directory>`. Verify with the intended service and operator identities that required access succeeds and that an unrelated standard account cannot list, read, modify or delete protected material. Repeat the checks on a newly generated backup and on restored paths before returning a service to use. Record the result and identities by role in the restricted release record.

On the isolated Windows backup test paths, the backup root and copied evidence directory inherited their access rules. A mode change to `0700` on a separate test directory also left its inherited rules in place. Provisioned NTFS permissions and identity-based checks are the release evidence for Windows. POSIX mode tests cover Linux.

### Isolated restore drill checklist

1. Record the approved target, release commit, backup timestamp, and drill start time. Use a separate database, vault, and checkpoint path.
2. Have an authorized operator recover the original audit signing key and current encryption key from independent escrow. Retrieve any previous encryption keys required by evidence in the backup and configure them through `AMLPRO_ENCRYPTION_KEYS_PREVIOUS`. Record key versions and recovery results only.
3. Verify the backup manifest and SQLite integrity before restoring. Stop the target service. Run the restore command and record the location of the pre-restore data if an existing target was replaced.
4. Start a fresh application process. Check readiness and audit integrity. Verify and download representative evidence, including a file encrypted before key rotation where applicable. Check its content hash against the recorded evidence hash.
5. If validation fails, stop the target service and retain the failed restore separately for investigation. Use the preserved pre-restore data to recover the prior target, then repeat readiness, audit and evidence verification.
6. Record drill end time, elapsed recovery time, newest successfully recovered backup, and evidence links. Keep the operator record restricted. A fixture or hosted regression verifies the tested scenario. A release drill additionally requires the authorized staging environment and its escrow procedure.

## 6. Incident runbooks

**Suspected account compromise** — Deactivate the user (`PATCH /api/v1/auth/users/{id}` `{"is_active": false}`), which revokes sessions. If the second factor may be compromised, reset MFA (`POST /api/v1/auth/users/{id}/mfa/reset`). Review the user's actions with `GET /api/v1/audit/events?actor_user_id=…`.

**Lost or stolen device** — The user (or the Super Admin) revokes the device's session from *Account security → Active sessions* or `POST /api/v1/auth/users/{id}/sessions/revoke`.

**Malware detected at intake** — The upload is rejected and nothing is stored. Review `evidence.malware_rejected` audit events, inform the uploader and obtain the material through a safe channel if it is still needed as evidence (e.g. an isolated forensic workstation).

**Lost authenticator** — The user signs in with a recovery code, then generates new codes. If no codes remain, the Super Admin resets an Investigator's MFA after out-of-band identity verification. The Super Admin's own MFA can only be reset on the server with `py start_amlpro.py recover-admin`.

**Evidence integrity failure** — The file is automatically withheld. Preserve the vault directory as-is, restore the file from the most recent verified backup into a staging environment, compare hashes, and record findings in the case notes. Investigate host access logs.

**Audit chain verification failure** — Treat as a security incident. Snapshot the database and checkpoint storage immediately, do not "repair" the chain, compare with the latest verified backup and external checkpoints to bound the affected range.

## 7. Pre-production checklist

- [ ] All required variables set from a secret manager; `/ready` returns 200
- [ ] HTTPS only, `AMLPRO_ALLOWED_HOSTS` set, `FORWARDED_ALLOW_IPS` set to the proxy
- [ ] Admin MFA enrolled; bootstrap password removed
- [ ] Checkpoint directory on separate append-only storage; daily checkpoint + verification scheduled
- [ ] Backups scheduled and one restore drill completed
- [ ] Log shipping and the alerts in §4 configured
- [ ] ClamAV running and `AMLPRO_EVIDENCE_SCANNER=clamd`; test upload of the EICAR test file is rejected
- [ ] SMTP configured and a password-recovery email tested
- [ ] Independent penetration test performed and findings remediated
