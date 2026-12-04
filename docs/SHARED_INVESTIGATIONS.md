# Shared investigations (master prompt §29)

From **Saved investigations → Open → Share…** the owner creates a read-only link to a **frozen copy** of a saved investigation.

## What a viewer sees
- The title, network and subject address.
- The summary saved with the investigation (trace summary and exposures).
- A static graph snapshot.
- Tables of the addresses and transfers.
- Investigator notes, only if the owner ticked **Include my notes**.
- A watermark naming who shared it, the link ID, and the creation and expiry times, plus the content's SHA-256 hash.

Case IDs and case data are **never** included.

## Protection
- **Expiry**: 1 hour, 1 day, 7 days or 30 days. The Super Admin sets the maximum with `share_max_days` (default 30, 0 turns sharing off) under Users → Limits.
- **Optional password**: hashed with PBKDF2. After 5 wrong attempts the link is locked for 15 minutes.
- **Token**:
  - Shown once; only its SHA-256 hash is stored.
  - It sits in the URL fragment (`share.html#…`), which browsers never send to servers.
  - The viewer posts it in the request body, so it does not appear in access logs.
- Invalid, expired, revoked and deleted-investigation links all get the same answer, so links cannot be probed.
- **Revoke**: the owner can revoke their links; the Super Admin can revoke any link. Deleting the investigation also disables its links.
- **Audit**: `share.created`, `share.viewed` (IP and browser), `share.view_denied` and `share.revoked`. The share list shows view counts and when each link was last viewed.

API:
- `POST /api/v1/shares`, `GET /api/v1/shares`, `DELETE /api/v1/shares/{id}` (signed in).
- `POST /api/v1/public/share/view` (public, read-only).
