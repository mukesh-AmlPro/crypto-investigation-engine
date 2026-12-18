"""S12.12.02 API documentation page and safe integration sandbox (synthetic data only)."""
from fastapi.testclient import TestClient

from app.chains import base
from app.main import app
from test_api_tokens import _new_token


def test_sandbox_needs_wallet_scope_and_never_calls_providers(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("sandbox must not call a provider")
    monkeypatch.setattr(base, "get_json", boom, raising=False)
    client = TestClient(app)
    assert client.get("/api/v1/sandbox/wallet/bitcoin/test-addr").status_code == 401
    trace_only = _new_token(client, ("trace:read",))["token"]
    assert client.get("/api/v1/sandbox/wallet/bitcoin/test-addr", headers={"Authorization": f"Bearer {trace_only}"}).status_code == 403
    raw = _new_token(client)["token"]
    h = {"Authorization": f"Bearer {raw}"}
    a = client.get("/api/v1/sandbox/wallet/bitcoin/test-addr", headers=h).json()
    b = client.get("/api/v1/sandbox/wallet/bitcoin/test-addr", headers=h).json()
    assert a == b and a["sandbox"] is True and a["synthetic"] is True and len(a["transactions"]) == 5
    assert all(t["tx_hash"].startswith("sandbox-") for t in a["transactions"])
    assert a["risk"]["band"] in ("Low", "Medium", "High", "Critical")


def test_developers_page_documents_sandbox_and_scopes():
    r = TestClient(app).get("/developers")
    assert r.status_code == 200
    for text in ("API documentation", "/api/v1/sandbox/wallet/", "wallet:read", "trace:read", "api_token_scope_required"):
        assert text in r.text
