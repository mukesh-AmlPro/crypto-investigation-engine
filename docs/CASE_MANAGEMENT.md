# AMLPro Case Management

The case-management API stores investigation records in SQLite and is served by the same FastAPI application as AMLPro Trace.

## API

All endpoints are under `/api/v1/cases`.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/cases` | Create a case |
| GET | `/api/v1/cases` | List/filter cases |
| GET | `/api/v1/cases/{case_id}` | Case detail, notes, evidence and events |
| PATCH | `/api/v1/cases/{case_id}` | Update case fields/status |
| POST | `/api/v1/cases/{case_id}/notes` | Add analyst note |
| POST | `/api/v1/cases/{case_id}/evidence` | Register evidence reference |
| GET | `/api/v1/cases/{case_id}/events` | Read case activity events |

Supported statuses: `open`, `in_progress`, `pending_review`, `closed`.

Supported priorities: `low`, `medium`, `high`, `critical`.

Example:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/cases \
  -H "Content-Type: application/json" \
  -d '{"title":"TRON wallet review","network":"tron","subject_address":"T...","priority":"high"}'
```

## Storage

By default the database is created at `backend/data/amlpro_cases.sqlite3`. Override the location with `AMLPRO_CASES_DB_PATH`. The database directory is created automatically.

Use a persistent mounted disk/volume for production. Back up the SQLite database regularly. Do not rely on ephemeral serverless filesystems for durable case records. SQLite is intended for a single application instance with a local durable volume; use a managed PostgreSQL deployment and migration plan before scaling horizontally.

## Access control

- In development, case endpoints are available locally without a key.
- In production (`ENVIRONMENT=production` or `prod`), endpoints fail closed with HTTP 503 unless `AMLPRO_CASES_API_KEY` is configured.
- When a key is configured in any environment, clients must send it in the `X-AMLPro-API-Key` header.
- Keep this key in server-side secrets. Never embed a shared API key in public dashboard JavaScript.
- This API key is a deployment-level gate, not user authentication. It does not provide individual analyst identity, roles, sessions, MFA, or per-case authorization. A proper identity provider/RBAC layer is required before exposing multi-user case data publicly.

## Audit and evidence limitations

Case creation, updates, notes and evidence registration generate case event records. The API exposes these events as an append-only application workflow; however, a database administrator or someone with direct write access can alter SQLite files. This is **not** a cryptographically tamper-evident audit log, signed evidence store, chain-of-custody system, or immutable retention vault.

Evidence entries store references and descriptions only. They do not upload, hash, preserve, validate, or independently authenticate the referenced evidence. Do not store secrets or sensitive personal data in notes/evidence references without an approved data-protection and access-control design.

## Dashboard

The dashboard at `/dashboard/` includes case creation, case listing, status changes, notes, evidence references and case event history. See [Dashboard setup](DASHBOARD.md) for local startup instructions.

## Related items, findings, decision and case report (master prompt §25, §27)

- **Links**: related wallets (validated per network), transactions, and saved investigations (graph snapshots) are linked to a case (`POST/GET/DELETE /api/v1/cases/{id}/links`). A linked investigation gets the case ID.
- **Findings** (`POST /api/v1/cases/{id}/findings`) have a type: *verified fact*, *automated finding*, *source-backed but unverified*, *hypothesis* or *investigator conclusion*. Plain notes remain *analyst notes*.
- **Final analyst decision** (`POST /api/v1/cases/{id}/decision`) is one of: no further action, monitor, escalate internally, refer to an authority, file a regulatory report, or insufficient information. It is recorded with a rationale.
- **Case report** (`GET /api/v1/cases/{id}/report?format=pdf|json|html`; the HTML file can be searched and sorted without the internet):
  - It contains the report ID, case ID, dates, investigator, subject wallet and network, wallets with sanctions screening and labels (with source), transactions, fund-flow findings and graph drawings from linked investigations, findings kept apart by type, evidence references and files (SHA-256), the final decision, the timeline, and limitations.
  - It is built only from stored records (no live lookups) and carries a content SHA-256.
  - Generating a report is recorded on the case timeline and in the audit trail.
- Closed cases cannot be changed, but reports can still be generated. All endpoints follow the case's access rules.
- **Offline bundle** (`GET /api/v1/cases/{id}/bundle?files=true|false`): one ZIP with the report, evidence register, decision log, cited transactions, a signed file list with SHA-256 and a checking script that works without AMLPro. Evidence files are included only when asked. The full snapshot of a saved investigation is included only for the person who saved it (or the Super Admin); other readers of the case get the summary from the case report. The limit is 50 MB before compression; the server setting `AMLPRO_CASE_BUNDLE_MAX_BYTES` changes it.
