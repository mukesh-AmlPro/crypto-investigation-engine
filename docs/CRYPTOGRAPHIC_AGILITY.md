# Which cryptographic methods AMLPro uses, and how each can be replaced (S1.17.01)

Reviewed 2026-12-25. `backend/tests/test_crypto_inventory.py` fails when code outside these files starts to use a cryptographic method, so the list stays complete.
SHA-256 as a plain content hash is used in many files and is not listed one by one.

| Purpose | Method | File | How stored data names its method | How to replace it |
|---|---|---|---|---|
| Evidence files, MFA secrets, managed signing key | Fernet (AES-128-CBC, HMAC-SHA256) | `backend/app/crypto_utils.py` | Fernet version byte; several keys can decrypt | Keys: `python -m app.rekey`. Method: a new version byte is needed first |
| Database backups | AES-GCM in a stream | `backend/app/backup_crypto.py` | File starts with `AMLPRO-DB-AESGCM-STREAM-v1` | New header `v2`; keep reading `v1` |
| Report and bundle signatures | Ed25519 | `backend/app/report_signing.py` | `algorithm` and `key_id` in each signature | Rotate keys in the app; retired keys stay published. A second algorithm needs a new `algorithm` value |
| Audit log checkpoints | HMAC-SHA256 over a SHA-256 chain | `backend/app/audit.py` | `key_id` in each checkpoint | A new key starts new checkpoints; the old key is needed to check old ones |
| Passwords | PBKDF2-SHA256, 310,000 rounds | `backend/app/auth.py` | Plain hex means 310,000; `rounds$hex` is also accepted | See below |
| Sign-in codes | TOTP, HMAC-SHA1 (RFC 6238) | `backend/app/mfa.py` | Fixed by the authenticator apps | Passkeys (WebAuthn) are the stronger choice |
| Tokens and signed messages | HMAC-SHA256 | `backend/app/hardening.py`, `backend/app/signup.py`, `backend/app/intel/alert_channels.py` | Short-lived | Change the code; old tokens expire |
| Address checksums and one download check | BLAKE2b, SHA-512/256, MD5 | `backend/app/chains/`, `backend/app/intel/ransomwhere.py` | Fixed by the networks and the publisher | Not a protection of AMLPro data |

**Raising the password rounds.** This version can check `rounds$hex` but still writes the old form. That order is deliberate: if a new form were written at once and the
release then had to be taken back, nobody with a new hash could sign in. The next step is to write the higher count at sign-in; it is not done yet.

**Quantum computers.** Ed25519 signatures could be forged by a large quantum computer; none exists today. AES and SHA-256 are affected far less. A replacement signature
method is not chosen: the reports name their algorithm, so one can be added beside Ed25519 when the used library offers a standard one.
