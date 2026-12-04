"""Migration of pre-two-role databases (admin/senior_analyst/analyst)."""
import json
import os
import sqlite3

import pytest

from app.auth import hash_password, initialize_auth_store

LEGACY_USERS_SQL = """CREATE TABLE users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('admin','senior_analyst','analyst')),
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)"""


def _legacy_db(users):
    path = os.environ["AMLPRO_CASES_DB_PATH"]
    salt, digest = hash_password("Legacy-Password-2026!")
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute(LEGACY_USERS_SQL)
        db.execute("ALTER TABLE users ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default'")
        db.execute("""CREATE TABLE auth_sessions (token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
                      expires_at TEXT NOT NULL, created_at TEXT NOT NULL, revoked_at TEXT)""")
        for user_id, role, active, created in users:
            db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) "
                       "VALUES (?,?,?,?,?,?,?,?,?)",
                       (user_id, f"{user_id}@example.test", user_id, salt, digest, role, active, created, created))
            db.execute("INSERT INTO auth_sessions VALUES (?,?, '2099-01-01', ?, NULL)", (f"tok-{user_id}", user_id, created))
    return path


def test_legacy_roles_migrate_to_exactly_two_roles():
    path = _legacy_db([
        ("old-admin-disabled", "admin", 0, "2025-01-01"),
        ("first-admin", "admin", 1, "2026-01-01"),
        ("second-admin", "admin", 1, "2026-02-01"),
        ("senior", "senior_analyst", 1, "2026-03-01"),
        ("junior", "analyst", 1, "2026-04-01"),
    ])
    initialize_auth_store()
    with sqlite3.connect(path) as db:
        roles = dict(db.execute("SELECT id, role FROM users"))
        # The oldest ACTIVE admin keeps full control; everyone else becomes an Investigator.
        assert roles == {"old-admin-disabled": "investigator", "first-admin": "super_admin",
                         "second-admin": "investigator", "senior": "investigator", "junior": "investigator"}
        # Nothing else about the accounts changed.
        assert db.execute("SELECT is_active FROM users WHERE id='old-admin-disabled'").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM auth_sessions").fetchone()[0] == 5
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        # The database itself now enforces the rules.
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE users SET role='super_admin' WHERE id='junior'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE users SET role='analyst' WHERE id='junior'")
        event = db.execute("SELECT details_json FROM audit_log WHERE action='user.roles_migrated'").fetchone()
        details = json.loads(event[0])
        assert details["super_admin"] == "first-admin@example.test"
        assert sorted(details["admins_changed_to_investigator"]) == ["old-admin-disabled@example.test",
                                                                    "second-admin@example.test"]
    from app import audit
    assert audit.verify_chain()["valid"] is True
    # Running start-up again is a no-op.
    initialize_auth_store()
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='user.roles_migrated'").fetchone()[0] == 1


def test_legacy_database_without_admin_migrates_everyone_to_investigator():
    path = _legacy_db([("a", "analyst", 1, "2026-01-01"), ("b", "senior_analyst", 1, "2026-01-02")])
    initialize_auth_store()
    with sqlite3.connect(path) as db:
        assert {r[0] for r in db.execute("SELECT role FROM users")} == {"investigator"}
