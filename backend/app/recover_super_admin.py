"""Offline account recovery for the single Super Admin.

There is only one Super Admin, so nobody else can reset its MFA through the
website. Recovery therefore needs access to the server itself (the computer
running AMLPro), which proves ownership far better than an email link.

    python -m app.recover_super_admin             # reset MFA, sign out everywhere
    python -m app.recover_super_admin --password  # also choose a new password

Owner shortcut: ``py start_amlpro.py recover-admin``.
After recovery the Super Admin must enrol MFA again at the next sign-in.
Every recovery is written to the tamper-evident audit trail.
"""
import argparse
import getpass
import hashlib
import sys

from app import audit, mfa
from app.auth import (_revoke_api_tokens, _revoke_sessions, db_connect, hash_password, initialize_auth_store, now,
                      public_user, validate_new_password)
from app.roles import SUPER_ADMIN


def recover(new_password: str | None = None) -> dict:
    initialize_auth_store()
    with db_connect() as db:
        row = db.execute("SELECT * FROM users WHERE role=?", (SUPER_ADMIN,)).fetchone()
        if row is None:
            raise SystemExit("No Super Admin account exists yet. Start AMLPro with the bootstrap settings first.")
        mfa.ensure_mfa_schema(db)
        timestamp = now().isoformat()
        if new_password is not None:
            validate_new_password(new_password)
            salt, digest = hash_password(new_password)
            db.execute("UPDATE users SET password_salt=?, password_hash=?, updated_at=? WHERE id=?",
                       (salt, digest, timestamp, row["id"]))
        db.execute("UPDATE users SET is_active=1, updated_at=? WHERE id=?", (timestamp, row["id"]))
        db.execute("DELETE FROM user_mfa WHERE user_id=?", (row["id"],))
        db.execute("DELETE FROM mfa_recovery_codes WHERE user_id=?", (row["id"],))
        db.execute("DELETE FROM mfa_challenges WHERE user_id=?", (row["id"],))
        email_key = hashlib.sha256(("email:" + row["email"].lower()).encode()).hexdigest()
        db.execute("DELETE FROM auth_rate_limits WHERE key_hash=?", (email_key,))
        _revoke_sessions(db, row["id"])
        tokens_revoked = _revoke_api_tokens(db, row["id"])
        audit.record(db, "user.super_admin_recovered_offline", actor={"email": "server-console", "role": "system"},
                     target_type="user", target_id=row["id"],
                     details={"email": row["email"], "password_changed": new_password is not None,
                              "mfa_reset": True, "sessions_revoked": "all", "api_tokens_revoked": tokens_revoked})
        return public_user(row)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Recover the AMLPro Super Admin account (server console only).")
    parser.add_argument("--password", action="store_true", help="also set a new password (asked securely)")
    args = parser.parse_args(argv)
    password = None
    if args.password:
        password = getpass.getpass("New Super Admin password (12+ chars, upper, lower, digit): ")
        if password != getpass.getpass("Repeat the new password: "):
            print("Passwords do not match. Nothing was changed.")
            return 1
    try:
        user = recover(password)
    except Exception as exc:  # show a plain message to the owner
        detail = getattr(exc, "detail", None) or str(exc)
        print(f"Recovery failed: {detail}. Nothing was changed.")
        return 1
    print(f"Super Admin {user['email']} recovered. MFA was reset and all sessions were signed out.")
    print("Sign in now; AMLPro will ask you to set up MFA again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
