"""Super Admin control centre (section 30)."""
import base64
import json
import secrets

import pytest

from fastapi.testclient import TestClient

from app import audit
from app.auth import get_current_user
from app.backup_crypto import BACKUP_KEY_ENV
from app.control_centre import backup_status, record_error
from app.db import connect
from app.main import app

INV = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


@pytest.fixture(autouse=True)
def backup_encryption_key(monkeypatch):
    # Test-only key for backup operations; production keys stay in a secret manager.
    monkeypatch.setenv(BACKUP_KEY_ENV, base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii"))


def setup_stores():
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()


def test_overview_counts_real_records_only():
    setup_stores()
    with connect() as db:
        db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) "
                   "VALUES ('inv-1','inv@example.test','Inv','x','x','investigator',1,'2026','2026')")
        db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) "
                   "VALUES ('inv-2','inv2@example.test','Inv2','x','x','investigator',0,'2026','2026')")
        from app.entitlements import ensure_schema, period_key
        ensure_schema(db)
        period = period_key()
        db.execute("INSERT INTO search_usage(user_id,tenant_id,period,metric,reservation_id,status,created_at) "
                   "VALUES ('inv-1','default',?,'wallet_searches','quota-consumed','consumed','2026-01-01')", (period,))
        db.execute("INSERT INTO search_usage(user_id,tenant_id,period,metric,reservation_id,status,created_at) "
                   "VALUES ('inv-1','default',?,'transaction_searches','quota-reserved','reserved','2026-01-01')", (period,))
        db.execute("INSERT INTO search_usage(user_id,tenant_id,period,metric,reservation_id,status,created_at) "
                   "VALUES ('inv-1','default',?,'wallet_searches','quota-released','released','2026-01-01')", (period,))
        audit.record(db, "investigation.api_access", actor=INV, target_type="api", target_id="api:/api/v1/intel/wallet/bitcoin/x")
        audit.record(db, "investigation.api_access", actor=INV, target_type="api", target_id="api:/api/v1/intel/trace")
        audit.record(db, "history.exported", actor=INV, target_type="network", target_id="bitcoin")
        audit.record(db, "auth.login", outcome="failure", target_type="account", target_id="x@example.test")
        audit.record(db, "authz.denied", actor=INV, outcome="denied")
    record_error("req-1", "GET", "/api/v1/intel/wallet/x", "RuntimeError")
    from app.auth import get_current_user
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "root-test", "email": "root@example.test", "role": "super_admin",
        "tenant_id": "default", "is_active": True,
    }
    try:
        response = TestClient(app).get("/api/v1/admin/overview")
    finally:
        app.dependency_overrides.pop(get_current_user, None)
    assert response.status_code == 200, response.text
    d = response.json()
    assert d["accounts"]["users"] == 2 and d["accounts"]["suspended"] == 1 and d["accounts"]["single_super_admin_enforced"]
    assert d["usage_last_30_days"]["wallet_lookups"] == 1 and d["usage_last_30_days"]["traces"] == 1
    assert d["usage_last_30_days"]["history_downloads"] == 1
    assert d["monthly_quota_usage"]["metrics"]["wallet_searches"] == {"consumed": 1, "reserved": 0}
    assert d["monthly_quota_usage"]["metrics"]["transaction_searches"] == {"consumed": 0, "reserved": 1}
    assert d["top_users_last_30_days"][0] == {"email": "inv@example.test", "requests": 2}
    counts = {(c["action"], c["outcome"]): c["n"] for c in d["security_last_7_days"]["counts"]}
    assert counts[("auth.login", "failure")] == 1 and counts[("authz.denied", "denied")] == 1
    assert d["errors_last_7_days"]["count"] == 1 and d["errors_last_7_days"]["recent"][0]["error_type"] == "RuntimeError"
    assert d["networks"]["total"] == 37
    assert {s["key"] for s in d["quotas_and_limits"]} >= {"history_downloads_per_month", "share_max_days"}
    assert d["retention"]["evidence_retention_days"] == 2555
    assert "No estimates" in d["statement"]


def test_backup_status_reads_manifests(tmp_path, monkeypatch):
    monkeypatch.setenv("AMLPRO_BACKUP_DIR", str(tmp_path))
    assert backup_status()["warning"].startswith("No backup")
    folder = tmp_path / "amlpro-backup-20991231T000000000000Z"
    folder.mkdir()
    from datetime import datetime, timezone
    (folder / "manifest.json").write_text(json.dumps({"created_at": datetime.now(timezone.utc).isoformat(),
                                                      "sqlite_integrity_check": "ok", "audit_chain": {"valid": True},
                                                      "files": {"a": {}}}))
    s = backup_status()
    assert s["found"] == 1 and s["latest"]["integrity"] == "ok" and s["warning"] is None


def test_backup_creation_is_audited(tmp_path):
    setup_stores()
    from app.backup import create_backup
    create_backup(tmp_path / "out")
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='backup.created'").fetchone()[0] == 1


def test_unhandled_errors_are_recorded_by_middleware():
    from fastapi import APIRouter
    setup_stores()
    r = APIRouter()

    @r.get("/api/v1/test-boom")
    def boom():
        raise RuntimeError("secret detail that must not be stored")

    original_routes = list(app.router.routes)
    app.include_router(r)
    try:
        resp = TestClient(app, raise_server_exceptions=False).get("/api/v1/test-boom")
        assert resp.status_code == 500
        assert "secret" not in resp.text and "Traceback" not in resp.text
        with connect() as db:
            row = db.execute("SELECT * FROM error_events ORDER BY id DESC LIMIT 1").fetchone()
        assert row["error_type"] == "RuntimeError" and row["path"] == "/api/v1/test-boom"
        assert "secret" not in json.dumps(dict(row))
    finally:
        # Restore the exact route list: newer FastAPI wraps included routers, so filtering by path misses them.
        app.router.routes[:] = original_routes
        app.openapi_schema = None


def test_investigators_cannot_open_the_control_centre():
    app.dependency_overrides[get_current_user] = lambda: INV
    assert TestClient(app).get("/api/v1/admin/overview").status_code == 403
