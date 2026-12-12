"""Scoped API token boundaries and evidence; all chain responses are TEST FIXTURE data."""

import hashlib
import json

from fastapi.testclient import TestClient

from app.db import connect
from app.intel import routes as intel_routes
from app.main import app


def _new_token(client, scopes=("wallet:read",)):
    response = client.post("/api/v1/tokens", json={
        "name": "CI scoped token",
        "scopes": list(scopes),
        "expires_in_days": 7,
    })
    assert response.status_code == 201, response.text
    return response.json()


def _fixture_profile(address):
    return {
        "network": "bitcoin",
        "address": address,
        "generated_at": "2026-01-01T00:00:00+00:00",
        "transfers": [{"tx_hash": "fixture-tx", "source": "TEST FIXTURE"}],
        "coverage": {"complete_history": False, "limitations": ["TEST FIXTURE only"]},
    }


def test_scoped_token_is_hash_only_and_reads_wallet_through_existing_service(monkeypatch):
    async def build_profile(network, address, pages, tenant_id):
        assert (network, address, tenant_id) == ("bitcoin", "tb1-token-fixture", "default")
        return _fixture_profile(address)

    monkeypatch.setattr(intel_routes, "build_profile", build_profile)
    monkeypatch.setattr(intel_routes, "reserve_search", lambda user, key: "fixture-reservation")
    monkeypatch.setattr(intel_routes, "finish_search", lambda reservation, succeeded: None)

    client = TestClient(app)
    created = _new_token(client)
    raw = created["token"]
    assert raw.startswith("amlpro_at_")

    response = client.get(
        "/api/v1/tokens/wallet/bitcoin/tb1-token-fixture",
        headers={"Authorization": f"Bearer {raw}"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["address"] == "tb1-token-fixture"

    listed = client.get("/api/v1/tokens")
    assert listed.status_code == 200
    summary = next(item for item in listed.json()["items"] if item["id"] == created["id"])
    assert summary["scopes"] == ["wallet:read"]
    assert summary["last_used_at"]
    assert "token" not in summary and "token_hash" not in summary

    with connect() as db:
        stored = db.execute("SELECT token_hash FROM api_tokens WHERE id=?", (created["id"],)).fetchone()
        events = db.execute(
            """SELECT action,details_json FROM audit_log
               WHERE action IN ('auth.api_token_created','auth.api_token_authenticated','auth.api_token_wallet_read')"""
        ).fetchall()
    assert stored["token_hash"] == hashlib.sha256(raw.encode()).hexdigest()
    assert raw not in stored["token_hash"]
    assert {row["action"] for row in events} == {"auth.api_token_created", "auth.api_token_authenticated", "auth.api_token_wallet_read"}
    assert all(raw not in row["details_json"] and "fixture-tx" not in row["details_json"] for row in events)


def test_scope_denial_is_audited_and_revocation_is_immediate():
    client = TestClient(app)
    created = _new_token(client, ("wallet:read",))
    raw = created["token"]

    denied = client.post(
        "/api/v1/tokens/trace",
        json={"network": "bitcoin", "seed": "tb1-token-fixture"},
        headers={"Authorization": f"Bearer {raw}"},
    )
    assert denied.status_code == 403
    assert denied.json()["detail"]["code"] == "api_token_scope_required"

    with connect() as db:
        event = db.execute(
            "SELECT outcome,details_json FROM audit_log WHERE action='auth.api_token_scope_denied'"
        ).fetchone()
    assert event and event["outcome"] == "denied"
    assert json.loads(event["details_json"])["required_scope"] == "trace:read"

    revoked = client.delete(f"/api/v1/tokens/{created['id']}")
    assert revoked.status_code == 200 and revoked.json()["status"] == "revoked"
    invalid = client.get(
        "/api/v1/tokens/wallet/bitcoin/tb1-token-fixture",
        headers={"Authorization": f"Bearer {raw}"},
    )
    assert invalid.status_code == 401
    listed = client.get("/api/v1/tokens").json()["items"]
    assert next(item for item in listed if item["id"] == created["id"])["revoked_at"]


def test_expired_token_and_cookie_only_requests_are_rejected():
    client = TestClient(app)
    created = _new_token(client)
    raw = created["token"]
    with connect() as db:
        db.execute("UPDATE api_tokens SET expires_at='2000-01-01T00:00:00+00:00' WHERE id=?", (created["id"],))

    expired = client.get(
        "/api/v1/tokens/wallet/bitcoin/tb1-token-fixture",
        headers={"Authorization": f"Bearer {raw}"},
    )
    assert expired.status_code == 401

    no_bearer = client.get(
        "/api/v1/tokens/wallet/bitcoin/tb1-token-fixture",
        cookies={"amlpro_session": "session-cookie-is-not-an-api-token"},
    )
    assert no_bearer.status_code == 401


def test_only_allowlisted_unique_scopes_are_accepted():
    client = TestClient(app)
    unsupported = client.post("/api/v1/tokens", json={
        "name": "Bad scope",
        "scopes": ["admin:write"],
    })
    duplicate = client.post("/api/v1/tokens", json={
        "name": "Duplicate scope",
        "scopes": ["wallet:read", "wallet:read"],
    })
    assert unsupported.status_code == 422
    assert duplicate.status_code == 422


def test_trace_read_scope_uses_existing_trace_service_and_audits_resource(monkeypatch):
    observed = {}

    async def trace_funds(payload, user):
        observed["seed"] = payload.seed
        observed["scope"] = user["api_token_scopes"]
        return {"kind": "trace", "evidence": "TEST FIXTURE"}

    monkeypatch.setattr(intel_routes, "trace_funds", trace_funds)
    client = TestClient(app)
    created = _new_token(client, ("trace:read",))
    response = client.post(
        "/api/v1/tokens/trace",
        json={"network": "bitcoin", "seed": "tb1-trace-fixture", "max_hops": 1},
        headers={"Authorization": f"Bearer {created['token']}"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["kind"] == "trace"
    assert observed == {"seed": "tb1-trace-fixture", "scope": ["trace:read"]}

    with connect() as db:
        event = db.execute(
            """SELECT target_type,target_id,details_json FROM audit_log
               WHERE action='auth.api_token_trace_read'"""
        ).fetchone()
    assert (event["target_type"], event["target_id"]) == ("address", "bitcoin:tb1-trace-fixture")
    details = json.loads(event["details_json"])
    assert details["scope"] == "trace:read" and details["api_token_id"] == created["id"]
    assert created["token"] not in event["details_json"]
