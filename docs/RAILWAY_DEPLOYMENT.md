# Railway deployment (production preparation)

AMLPro Trace uses the repository Dockerfile. Railway deployment is intentionally gated on a persistent volume and production secrets; do not deploy with development defaults.

## 1. Create the Railway service

1. Connect the GitHub repository `mukesh-AmlPro/crypto-investigation-engine`.
2. Create a service from the repository and select branch `main` after the deployment-readiness PR has been reviewed and merged.
3. Railway should detect `railway.json` and build the root `Dockerfile`.
4. Add a Railway Volume mounted at `/var/lib/amlpro`. Do not launch a production service without it: SQLite state, encrypted evidence and audit checkpoints must survive restarts.
5. Generate a Railway public domain, then add a custom domain when ready.

The container listens on Railway's injected `PORT` (default 8000 for local Docker). It runs one Uvicorn worker because the current SQLite-backed state and in-process abuse controls are not designed for multiple workers/replicas.

## 2. Required production variables

Generate secrets on a trusted local machine or password manager. Never commit them, paste them into GitHub issues/PRs, or send them in chat.

Generate the Fernet encryption key:
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Generate the independent audit signing key:
```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Set these variables in Railway's service Variables:

| Variable | Value |
|---|---|
| `ENVIRONMENT` | `production` |
| `AMLPRO_CASES_DB_PATH` | `/var/lib/amlpro/amlpro_cases.sqlite3` |
| `AMLPRO_EVIDENCE_DIR` | `/var/lib/amlpro/evidence_vault` |
| `AMLPRO_AUDIT_CHECKPOINT_DIR` | `/var/lib/amlpro/audit-checkpoints` |
| `AMLPRO_ENCRYPTION_KEY` | Generated Fernet key |
| `AMLPRO_AUDIT_SIGNING_KEY` | Separate generated signing key |
| `AMLPRO_BOOTSTRAP_ADMIN_EMAIL` | Your administrator email |
| `AMLPRO_BOOTSTRAP_ADMIN_NAME` | Administrator display name |
| `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD` | Unique temporary password (12+ characters) |
| `AMLPRO_MFA_REQUIRED_ROLES` | `admin,super_admin` |
| `AMLPRO_ENABLE_API_DOCS` | `false` |
| `AMLPRO_ALLOWED_HOSTS` | Exact Railway hostname and/or custom domain |
| `AMLPRO_EVIDENCE_SCANNER` | `clamd` for evidence intake |
| `AMLPRO_EVIDENCE_SCAN_REQUIRED` | `true` to block uploads when the scanner cannot verify a file |
| `AMLPRO_CLAMD_HOST` / `AMLPRO_CLAMD_PORT` | Private DNS name of the trusted scanner and TCP port (default `3310`) |
| `AMLPRO_CLAMD_TIMEOUT_SECONDS` | Positive timeout in seconds (default `30`) |
| `AMLPRO_PASSWORD_RESET_URL` | HTTPS dashboard URL after the domain exists |

Railway sets `PORT` automatically. Do not override it unless you have a specific reason.

## 3. Security gates before public launch

- Keep the bootstrap administrator password only for the first login. After creating the administrator, remove `AMLPRO_BOOTSTRAP_ADMIN_PASSWORD` from Railway Variables and redeploy.
- Complete MFA enrollment and store recovery codes offline.
- Configure SMTP and `AMLPRO_PASSWORD_RESET_URL` before enabling password recovery.
- Keep required scanning enabled during outages. The API image has no local scanner. A loopback address points back to the API container. Use an existing trusted private ClamAV endpoint and keep the [clamd TCP interface](https://docs.clamav.net/manual/Usage/Scanning.html) off the public internet.
- If evidence intake returns HTTP 503, check private DNS, port, network access and scanner availability. Check startup configuration warnings privately. The Cases indicator at `/api/v1/public/status` may cache a [PING reply](https://docs.clamav.net/manual/Usage/ClamdProtocol.html) for 60 seconds. A successful PING confirms reachability only. Verify an approved synthetic file receives a clean INSTREAM result in an isolated test environment before declaring intake restored. Never use case material for a probe.
- Back up the Railway volume and encryption key independently. Losing the encryption key makes encrypted evidence and MFA secrets unrecoverable.
- Configure a separate append-only/WORM destination for audit checkpoints for high-assurance production.
- Configure blockchain RPC/API provider credentials through Railway Variables only. Use per-network endpoints and verify chain identity; do not assume all 23 networks are fully covered.
- Restrict who can read/change Railway Variables and deployment logs.

## 4. Verify after deployment

The Railway health check calls `/ready`. After deployment, verify:

- `https://YOUR-DOMAIN/health` reports healthy.
- `https://YOUR-DOMAIN/ready` reports ready.
- `https://YOUR-DOMAIN/dashboard/` displays the sign-in page.
- Unauthenticated case and investigation APIs return 401.
- Administrator login and MFA enrollment work.
- Evidence upload scanning is enabled and tested before accepting real evidence.
- Persistent data survives a controlled redeploy/restore test.
- Live network verification is rerun from the deployed service and provider limitations are documented.

A successful container deploy or health check is not sufficient by itself to declare AMLPro Trace production-ready. Complete the security, backup/restore, provider, and browser acceptance checks above first.
