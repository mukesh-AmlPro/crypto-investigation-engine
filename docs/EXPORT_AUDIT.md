# Downloadable export audit coverage

S1.11 is **IN PROGRESS**. Export audit records are tamper-evident entries in the shared append-only audit chain. A record includes the authenticated actor, tenant, UTC event time, request context, action, outcome, target, and bounded details. Export records should identify the output format and its content digest without copying the exported evidence into the audit log.

## Server-generated exports checked on the current branch

| Export | Route | Audit evidence |
| --- | --- | --- |
| Wallet transfer CSV | `GET /api/v1/intel/wallet/{network}/{address}/transfers.csv` | `wallet.transfers_csv_exported`; actor, address target, format, row count, and SHA-256 digest |
| Case report PDF, JSON, STR facts | `GET /api/v1/cases/{case_id}/report?format=...` | `report.generated` in the global audit chain and `report_generated` in case history |
| Wallet investigation PDF | `POST /api/v1/intel/reports/wallet` | `report.generated` |
| Wallet history CSV, XLSX, PDF | `POST /api/v1/intel/history/export` | `history.exported` |
| Fund-flow canvas PDF | `POST /api/v1/intel/canvas/pdf` | `canvas.exported_pdf` |
| Fund-flow canvas GraphML | `POST /api/v1/intel/canvas/graphml` | `canvas.exported_graphml` |
| Evidence file download | `GET /api/v1/cases/{case_id}/evidence/files/{file_id}/download` | Existing integrity verification/download audit event |

The wallet CSV event stores its SHA-256 digest and row count, not transaction rows or source payloads. Failed wallet-profile retrieval does not reach the export/audit step.

## Known coverage gap

This inventory covers server-generated downloads visible in the reviewed backend routes. Browser-generated downloads (for example, a graph or table serialized locally to JSON/CSV) cannot be truthfully attributed by the server unless the client submits an authenticated export event. Those client-side paths still need inventory and an explicit audit contract before S1.11 can be accepted. The audit trail does not itself prove that a user retained or opened a downloaded file.
