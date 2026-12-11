"""S11.4: module switches are enforced on the server, per organisation, audited, and overridable by the server."""
import pytest
from fastapi.testclient import TestClient

from app import features
from app.auth import get_current_user, require_recent_authentication
from app.db import connect
from app.main import app

SUPER = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True}
INV = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER = {"id": "inv-9", "email": "x@other.test", "role": "investigator", "tenant_id": "other", "is_active": True}


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    from app.auth import initialize_auth_store
    initialize_auth_store()
    monkeypatch.delenv("AMLPRO_DISABLED_MODULES", raising=False)
    with connect() as db:
        features.ensure_schema(db)
        db.execute("DELETE FROM feature_flags")
    app.dependency_overrides[require_recent_authentication] = lambda: True
    yield
    app.dependency_overrides.pop(require_recent_authentication, None)
    app.dependency_overrides.pop(get_current_user, None)


def as_user(u):
    app.dependency_overrides[get_current_user] = lambda: u
    return TestClient(app)


def test_all_modules_on_by_default_and_investigators_see_a_short_list():
    mods = as_user(INV).get("/api/v1/features").json()["modules"]
    assert len(mods) == len(features.MODULES) and all(m["enabled"] for m in mods)
    assert set(mods[0]) == {"key", "name", "page", "enabled"}


def test_turning_a_module_off_blocks_its_routes_for_that_organisation_only():
    admin = as_user(SUPER)
    r = admin.put("/api/v1/admin/features/osint", json={"enabled": False, "reason": "Under legal review"})
    assert r.status_code == 200 and r.json()["enabled"] is False and r.json()["updated_by"] == SUPER["email"]
    blocked = as_user(INV).get("/api/v1/osint/domain", params={"domain": "example.com"})
    assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "module_disabled"
    assert as_user(OTHER).get("/api/v1/features").json()["modules"][0]["enabled"] is True  # other organisation unaffected
    assert as_user(SUPER).put("/api/v1/admin/features/osint", json={"enabled": True}).status_code == 200
    assert as_user(INV).get("/api/v1/osint/domain", params={"domain": "example.com"}).status_code != 403


def test_only_the_super_admin_can_switch_and_changes_are_audited():
    assert as_user(INV).put("/api/v1/admin/features/osint", json={"enabled": False}).status_code == 403
    assert as_user(SUPER).put("/api/v1/admin/features/nope", json={"enabled": False}).status_code == 404
    assert as_user(SUPER).put("/api/v1/admin/features/osint", json={"enabled": False, "extra": 1}).status_code == 422
    as_user(SUPER).put("/api/v1/admin/features/customers", json={"enabled": False, "reason": "not used"})
    with connect() as db:
        row = db.execute("SELECT details_json FROM audit_log WHERE action='features.updated' ORDER BY rowid DESC LIMIT 1").fetchone()
    assert row and "not used" in row[0]


def test_server_configuration_wins(monkeypatch):
    monkeypatch.setenv("AMLPRO_DISABLED_MODULES", "analytics, not-a-module")
    mods = {m["key"]: m for m in as_user(SUPER).get("/api/v1/features").json()["modules"]}
    assert mods["analytics"]["enabled"] is False and mods["analytics"]["server_disabled"] is True and mods["analytics"]["setting"] is True
    assert as_user(INV).get("/api/v1/analytics").status_code == 403


def test_risk_rules_and_alert_channels_respect_the_switch():
    from app.intel import alert_channels
    as_user(SUPER).put("/api/v1/admin/features/alert_channels", json={"enabled": False})
    with connect() as db:
        assert alert_channels.deliver(db, INV["id"], {"tenant_id": "default", "severity": "critical"}) == 0
        assert features.is_enabled(db, "default", "risk_rules") is True


PROBES = {  # one real route per module
    "osint": ("GET", "/api/v1/osint/sources"), "customers": ("GET", "/api/v1/customers"),
    "analytics": ("GET", "/api/v1/analytics"), "case_ai": ("GET", "/api/v1/case-ai/status"),
    "risk_rules": ("GET", "/api/v1/risk-rules"), "alert_channels": ("GET", "/api/v1/monitoring/channels"),
    "safe_monitor": ("GET", "/api/v1/intel/safe/networks"), "scam_network": ("POST", "/api/v1/intel/scam-network"),
    "playbooks": ("GET", "/api/v1/intel/playbooks"), "defi": ("GET", "/api/v1/intel/defi/ethereum/tx/0x00"),
    "canvas_export": ("POST", "/api/v1/intel/canvas/pdf"),
}


def test_every_module_switch_blocks_a_real_route():
    """A switch that protects no route would do nothing: each module's route must answer module_disabled."""
    assert set(PROBES) == set(features.MODULES)
    admin = as_user(SUPER)
    for m in features.MODULES:
        assert admin.put(f"/api/v1/admin/features/{m}", json={"enabled": False}).status_code == 200
    inv = as_user(INV)
    for m, (method, path) in PROBES.items():
        r = inv.request(method, path, json={})
        assert r.status_code == 403 and r.json()["detail"]["module"] == m, (m, r.status_code, r.text[:200])
