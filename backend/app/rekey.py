"""Re-encrypt stored secrets and evidence with the current primary key.

Run after rotating ``AMLPRO_ENCRYPTION_KEY`` (new key primary, old key listed in
``AMLPRO_ENCRYPTION_KEYS_PREVIOUS``). When the report shows ``failed: 0`` the
old key can be removed from the environment.

    python -m app.rekey --dry-run
    python -m app.rekey
"""
import argparse
import hashlib
import json
import os
import sys
import uuid

from app import audit
from app.crypto_utils import decrypt_bytes, get_cipher, primary_cipher
from app.db import connect
from app.evidence_vault import _storage_path, ensure_vault_schema
from app.mfa import ensure_mfa_schema


def _primary_can_decrypt(token: bytes) -> bool:
    try:
        primary_cipher().decrypt(token)
        return True
    except Exception:
        return False


def rekey(dry_run: bool = False) -> dict:
    cipher = get_cipher()
    report = {"dry_run": dry_run, "evidence_rotated": 0, "evidence_current": 0,
              "mfa_secrets_rotated": 0, "mfa_secrets_current": 0, "failed": 0, "failures": []}
    with connect() as db:
        ensure_vault_schema(db)
        ensure_mfa_schema(db)
        rows = db.execute("SELECT * FROM evidence_files WHERE deleted_at IS NULL").fetchall()
        for row in rows:
            path = _storage_path(row["storage_key"])
            try:
                token = path.read_bytes()
                if _primary_can_decrypt(token):
                    report["evidence_current"] += 1
                    continue
                plaintext = decrypt_bytes(token)
                if hashlib.sha256(plaintext).hexdigest() != row["sha256"]:
                    raise ValueError("hash mismatch before rotation")
                if not dry_run:
                    rotated = cipher.rotate(token)
                    tmp = path.with_suffix(".tmp-" + uuid.uuid4().hex)
                    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(fd, "wb") as handle:
                        handle.write(rotated)
                        handle.flush()
                        os.fsync(handle.fileno())
                    if hashlib.sha256(primary_cipher().decrypt(tmp.read_bytes())).hexdigest() != row["sha256"]:
                        tmp.unlink(missing_ok=True)
                        raise ValueError("verification after rotation failed")
                    os.replace(tmp, path)
                report["evidence_rotated"] += 1
            except Exception as exc:
                report["failed"] += 1
                report["failures"].append({"evidence_file": row["id"], "error": str(exc)[:200]})

        for row in db.execute("SELECT * FROM user_mfa").fetchall():
            updates = {}
            for column in ("secret_encrypted", "pending_secret_encrypted"):
                value = row[column]
                if not value:
                    continue
                try:
                    if _primary_can_decrypt(value.encode()):
                        report["mfa_secrets_current"] += 1
                        continue
                    updates[column] = cipher.rotate(value.encode()).decode()
                    report["mfa_secrets_rotated"] += 1
                except Exception as exc:
                    report["failed"] += 1
                    report["failures"].append({"user_mfa": row["user_id"], "column": column, "error": str(exc)[:200]})
            if updates and not dry_run:
                assignments = ", ".join(f"{k}=?" for k in updates)
                db.execute(f"UPDATE user_mfa SET {assignments} WHERE user_id=?", (*updates.values(), row["user_id"]))
        if not dry_run:
            audit.record(db, "security.encryption_key_rotation", actor={"email": "system:rekey"},
                         outcome="success" if report["failed"] == 0 else "failure",
                         details={k: v for k, v in report.items() if k != "failures"})
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Re-encrypt AMLPro data with the primary key")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    report = rekey(args.dry_run)
    print(json.dumps(report, indent=2))
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
