# Report signing key governance (S8.10)

AMLPro signs exported case reports with Ed25519 when `AMLPRO_REPORT_SIGNING_KEY` is set on the host. Without it,
reports are described as **hash-verifiable** only, and no signature is shown.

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
