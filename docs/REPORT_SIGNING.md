# Report signing key governance (S8.10)

AMLPro signs every exported case report with Ed25519.

**Default (no setup):** the server creates its own key the first time a report is exported. The private key is stored
only encrypted with the platform encryption key (`AMLPRO_ENCRYPTION_KEY`), is never shown to anyone and is included,
still encrypted, in database backups. Its public key is published at `/api/v1/public/report-keys`. A Super Admin
rotates it with `POST /api/v1/admin/report-signing/rotate` (`{"reason": "...", "compromised": false}`): the old key is
kept as "retired" so older reports still verify, or "revoked" when `compromised` is true so they stop verifying.
Set `AMLPRO_REPORT_SIGNING_AUTO=0` to turn signing off (reports are then hash-verifiable only).

**Optional:** a key held outside the database can be set as `AMLPRO_REPORT_SIGNING_KEY`; it then takes priority and
the steps below apply.

## Create a key (Super Admin, once)
1. On a trusted machine run `cd backend && python -m app.report_signing generate`.
2. Put the `AMLPRO_REPORT_SIGNING_KEY=...` value only in the Railway service variables. Never commit it, paste it in a
   ticket or chat, or put it in frontend code.
3. Note the public key and key id; they are published automatically at `/api/v1/public/report-keys` and `/verify-report`.

## Rotate (yearly, or when staff with host access leave)
1. Generate a new key as above.
2. Add the **old public key** to `AMLPRO_REPORT_VERIFY_KEYS_PREVIOUS` (comma separated) so older reports still verify
   as "retired".
3. Replace `AMLPRO_REPORT_SIGNING_KEY` with the new private key and redeploy.

## Suspected compromise
Replace the key at once, and do **not** add the compromised public key to the previous-keys list, so reports signed
with it no longer verify. Record the date and reason in the audit notes and tell recipients of recent reports.

## What a signature means
It proves the report id, content SHA-256 and generation time were signed by the holder of the key. It does not make
findings correct: risk scores and attributions remain investigative leads.
