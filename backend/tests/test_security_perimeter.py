import pytest
from fastapi.testclient import TestClient

from app.auth import hash_password, initialize_auth_store
from app.main import app


@pytest.fixture()
def security_client(tmp_path, monkeypatch):
    db_path = tmp_path / "security.sqlite3"
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(db_path))
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.delenv("AMLPRO_BOOTSTRAP_ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD", raising=False)
    initialize_auth_store()
    salt, digest = hash_password("Security-Test-Password-2026!")
    import sqlite3
    with sqlite3.connect(db_path) as db:
        db.execute(
            "INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) VALUES ('security-admin','admin@example.test','Security Admin',?,?,'investigator',1,'2026-01-01','2026-01-01')",
            (salt, digest),
        )
    return TestClient(app)


@pytest.mark.parametrize("path", [
    "/api/v1/networks/catalog",
    "/api/v1/networks/initial",
    "/api/v1/bitcoin/validate/not-a-valid-address",
    "/api/v1/ethereum/validate/not-a-valid-address",
    "/api/v1/evm/ethereum/verify",
    "/api/v1/tron/validate/not-a-valid-address",
    "/api/v1/solana/validate/not-a-valid-address",
    "/api/v1/investigations/bitcoin/fund-flow",
])
def test_blockchain_api_requires_authentication(security_client, path):
    response = security_client.get(path) if path != "/api/v1/investigations/bitcoin/fund-flow" else security_client.post(path, json={})
    assert response.status_code == 401


def test_authenticated_user_can_access_read_only_validation(security_client):
    login = security_client.post("/api/v1/auth/login", json={
        "email": "admin@example.test",
        "password": "Security-Test-Password-2026!",
    })
    assert login.status_code == 200
    response = security_client.get("/api/v1/bitcoin/validate/not-a-valid-address")
    assert response.status_code in (200, 400, 502, 503)


# Every API operation that may be called without a session. Anything not listed here must
# answer 401 to an anonymous request. Adding a public endpoint requires updating this list
# deliberately (and reviewing it), so an endpoint can never become public by accident.
PUBLIC_OPERATIONS = {
    "GET /health", "GET /ready", "GET /api/v1/info", "GET /api/v1/status",
    "GET /api/v1/public/networks",
    "POST /api/v1/auth/login", "POST /api/v1/auth/mfa/verify",
    "POST /api/v1/auth/password/recovery/request", "POST /api/v1/auth/password/recovery/complete",
    # Self sign-up (email verification, then Super Admin approval; throttled and audited).
    "POST /api/v1/auth/signup", "POST /api/v1/auth/signup/verify", "POST /api/v1/auth/signup/resend",
    "POST /api/v1/public/share/view", "POST /api/v1/public/scam-reports", "POST /api/v1/public/attribution-corrections", "GET /api/v1/public/status", "GET /api/v1/public/victim-guidance", "GET /api/v1/public/report-keys", "GET /api/v1/public/quality", "GET /api/v1/public/plans", "GET /api/v1/public/guides", "GET /api/v1/public/guides/{slug}", "POST /api/v1/public/report-verify", "GET /api/v1/public/evidence-submissions", "POST /api/v1/public/evidence-submissions",
    # S8.19.14 report authenticity checker: stateless, recomputes a posted export's hash; stores nothing (5 MB cap).
    "POST /api/v1/public/report-verify-document",
    # S7.21.18: was a report with this number, or this exact file, issued by AMLPro? Answers with the product and the day, never with the subject or the result.
    "GET /api/v1/public/issued-report/{report_id}", "GET /api/v1/public/issued-file/{sha256}",
    # Report page totals: two counts of accepted contributions, no report content or contact details.
    "GET /api/v1/public/scam-reports/stats", "GET /api/v1/public/scam-reports/totals", "POST /api/v1/public/scam-reports/corrections",
    # Pages built from the bundled public lists (S13.2.01, S10.15.03): counts and fixed warning signs. A posted text is not stored.
    "GET /api/v1/public/scam-patterns", "GET /api/v1/public/recovery-scams", "POST /api/v1/public/recovery-check",
    # Public legal/contact page reads operator contact details that the owner configures for publication.
    "GET /api/v1/public/site-info",
    # Sign-in page: which sign-in methods are offered, and the emailed one-time-code login flow.
    "GET /api/v1/auth/options", "POST /api/v1/auth/login/code/request", "POST /api/v1/auth/login/code/verify",
}


def test_every_api_operation_requires_authentication_unless_explicitly_public(security_client):
    import re

    operations = [(method.upper(), path) for path, ops in app.openapi()["paths"].items() for method in ops]
    assert len(operations) > 100, "route enumeration is broken"
    leaked, unauthenticated_public = [], set()
    for method, path in operations:
        name = f"{method} {path}"
        status = security_client.request(method, re.sub(r"\{[^}]+\}", "x0", path), json={}).status_code
        if name in PUBLIC_OPERATIONS:
            unauthenticated_public.add(name)
            assert status != 500, f"{name} failed with a server error"
        elif status != 401:
            leaked.append(f"{name} -> {status}")
    assert leaked == [], f"operations reachable without authentication: {leaked}"
    assert unauthenticated_public == PUBLIC_OPERATIONS, f"stale allowlist: {PUBLIC_OPERATIONS - unauthenticated_public}"


def test_cross_origin_requests_are_not_granted_cors_access(security_client):
    """The dashboard is served from the API's own origin; no other origin may read API responses."""
    evil = {"Origin": "https://attacker.example"}
    simple = security_client.get("/api/v1/info", headers=evil)
    assert "access-control-allow-origin" not in simple.headers
    assert "access-control-allow-credentials" not in simple.headers
    assert simple.headers.get("cross-origin-resource-policy") == "same-origin"
    preflight = security_client.options("/api/v1/auth/login", headers={
        **evil, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    assert "access-control-allow-origin" not in preflight.headers
    assert preflight.status_code in (401, 403, 405)


def test_public_report_totals_disclose_only_accepted_counts(security_client):
    response = security_client.get("/api/v1/public/scam-reports/stats")
    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"accepted_scam_reports", "accepted_attribution_references"}
    assert all(type(value) is int and value >= 0 for value in data.values())
    assert security_client.get("/api/v1/admin/scam-reports").status_code == 401
