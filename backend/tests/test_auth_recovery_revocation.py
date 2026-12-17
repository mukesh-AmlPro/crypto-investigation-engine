"""S1.13: account recovery and administrator lock-out end every way back in: sessions and scoped API tokens."""
import hashlib
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user, require_recent_authentication
from app.db import connect
from app.main import app

PW = "StrongPassword123!"
ADMIN = {"id": "admin-1", "email": "admin@example.test", "display_name": "Test Admin", "role": "super_admin",
         "tenant_id": "default", "is_active": True, "created_at": "2026-01-01T00:00:00+00:00"}


@pytest.fixture()
def analyst(make_user):
    from app.api_tokens import ensure_schema
    user = make_user("analyst-tok", "analyst-tok@example.test", PW)
    with connect() as db:
        ensure_schema(db)
    return user | {"display_name": "Analyst", "is_active": True, "created_at": "2026-01-01T00:00:00+00:00"}


def _token_for(user, scopes=("wallet:read",)) -> str:
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_recent_authentication] = lambda: True
    try:
        created = TestClient(app).post("/api/v1/tokens", json={"name": "takeover check", "scopes": list(scopes),
                                                                "expires_in_days": 7})
        assert created.status_code == 201, created.text
        return created.json()["token"]
    finally:
        app.dependency_overrides[get_current_user] = lambda: ADMIN


def _token_works(raw: str) -> bool:
    app.dependency_overrides.pop(get_current_user, None)
    try:
        response = TestClient(app).get("/api/v1/tokens/wallet/bitcoin/tb1-recovery-fixture",
                                       headers={"Authorization": f"Bearer {raw}"})
        return response.status_code != 401
    finally:
        app.dependency_overrides[get_current_user] = lambda: ADMIN


@pytest.fixture(autouse=True)
def _no_chain_calls(monkeypatch):
    from app.intel import routes as intel_routes

    async def fixture_profile(network, address, pages=1, trace_hops=0, user=None, **_):
        return {"network": network, "address": address, "transfers": [], "coverage": {"limitations": ["TEST FIXTURE"]}}
    monkeypatch.setattr(intel_routes, "wallet_intelligence", fixture_profile)


def test_password_recovery_revokes_api_tokens_as_well_as_sessions(analyst):
    raw = _token_for(analyst)
    assert _token_works(raw)
    reset = "recovery-token-fixture-" + "x" * 20
    now = datetime.now(timezone.utc)
    with connect() as db:
        db.execute("INSERT INTO password_reset_tokens VALUES (?,?,?,?,NULL)",
                   (hashlib.sha256(reset.encode()).hexdigest(), analyst["id"],
                    (now + timedelta(minutes=30)).isoformat(), now.isoformat()))
    done = TestClient(app).post("/api/v1/auth/password/recovery/complete",
                                json={"token": reset, "new_password": "AnotherStrongPass456!"})
    assert done.status_code == 200, done.text
    assert done.json()["api_tokens_revoked"] == 1
    assert not _token_works(raw)
    with connect() as db:
        details = db.execute("SELECT details_json FROM audit_log WHERE action='auth.password_reset_completed' "
                             "ORDER BY seq DESC").fetchone()[0]
    assert '"api_tokens_revoked": 1' in details


def test_admin_revoke_all_access_also_revokes_api_tokens(analyst):
    raw = _token_for(analyst)
    response = TestClient(app).post(f"/api/v1/auth/users/{analyst['id']}/sessions/revoke")
    assert response.status_code == 200, response.text
    assert response.json()["api_tokens_revoked"] == 1
    assert not _token_works(raw)


def test_admin_mfa_reset_revokes_api_tokens(analyst):
    raw = _token_for(analyst)
    response = TestClient(app).post(f"/api/v1/auth/users/{analyst['id']}/mfa/reset")
    assert response.status_code == 200, response.text
    assert response.json()["api_tokens_revoked"] == 1
    assert not _token_works(raw)


def test_deactivated_user_token_stops_working_immediately(analyst):
    raw = _token_for(analyst)
    with connect() as db:
        db.execute("UPDATE users SET is_active=0 WHERE id=?", (analyst["id"],))
    assert not _token_works(raw)


def test_other_users_tokens_are_untouched(analyst, make_user):
    other = make_user("analyst-two", "analyst-two@example.test", PW) | {"display_name": "Two", "is_active": True,
                                                                       "created_at": "2026-01-01T00:00:00+00:00"}
    mine, theirs = _token_for(analyst), _token_for(other)
    assert TestClient(app).post(f"/api/v1/auth/users/{analyst['id']}/sessions/revoke").status_code == 200
    assert not _token_works(mine) and _token_works(theirs)
