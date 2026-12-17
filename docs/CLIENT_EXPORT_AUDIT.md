# Browser generated export audit (S1.11)

This increment complements PR #410, which audits server generated wallet transfer CSV output. S1.11 remains **IN PROGRESS** until the PRs are integrated and the documented release acceptance gates are met.

## Client event contract

The authenticated endpoint `POST /api/v1/audit/client-exports` records a client assertion that a locally generated file download was initiated. It records the authenticated actor, tenant, UTC request time/context, a fixed export kind, one of JSON/CSV/PNG, a content SHA-256 digest, byte count, and optional item count. A client event UUID makes retries idempotent; reusing that UUID with different metadata is rejected.

The endpoint rejects unauthenticated or CSRF-invalid requests, unrecognized fields and kinds, mismatched MIME/format pairs, malformed hashes, and exports over 50 MB. It does not accept a filename, wallet/address, transaction record, export body, endpoint URL, or source response. The audit record is append-only through the existing tamper-evident audit chain.

The browser computes the digest from the local Blob and submits the small audit event before creating the download URL and clicking the anchor. If audit recording fails, the browser does not initiate the local download and reports the failure.

A client-provided digest and event do not prove the browser saved or retained the file. They attest only that AMLPro's authenticated client prepared the represented bytes and requested a download.

## Coverage

- Wallet JSON snapshot.
- Investigation graph JSON and PNG.
- Saved investigation JSON.
- Fund-flow canvas JSON and PNG.
- Fund-flow transfer CSV.
- Scam analysis JSON.
- Screening result CSV.
- Other locally generated JSON, CSV, or PNG downloads through the shared download helper.

Server generated downloads remain attributed by their backend endpoints and are outside this client assertion route. In particular, case/evidence reports and files, history exports, wallet reports, wallet transfer CSV (PR #410), and canvas PDF use server-side audit records.

## Verification

Backend tests cover authenticated actor and request metadata, digest-only details, idempotent retries, identifier reuse conflict, format/type and size validation, and authentication enforcement. A Node regression test checks that the local download helper records before starting a download and that graph/canvas image exports do not bypass it. Frontend syntax CI covers the modified scripts.

No downloaded content is uploaded for audit. This event is not evidence that a download was completed or retained.
