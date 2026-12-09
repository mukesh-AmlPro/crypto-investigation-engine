"""Super Admin data-provider configuration."""
import os
import sqlite3

import pytest

from fastapi.testclient import TestClient

from app import provider_config
from app.auth import get_current_user
from app.main import app

INV = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


def test_set_mask_apply_and_remove(monkeypatch):
    monkeypatch.setenv("AMLPRO_SUBSCAN_API_KEY", "env-file-subscan-key")
    provider_config._ENV_ORIGINAL.clear()
    monkeypatch.delenv("POLYGON_RPC_URL", raising=False)
    client = TestClient(app)
    items = {i["key"]: i for i in client.get("/api/v1/admin/providers").json()["items"]}
    assert items["AMLPRO_SUBSCAN_API_KEY"]["source"] == "server env file" and "env-file" not in str(items)
    r = client.put("/api/v1/admin/providers/AMLPRO_SUBSCAN_API_KEY", json={"value": "dashboard-secret-1234"})
    assert r.status_code == 200 and r.json()["hint"] == "••••1234"
    assert os.environ["AMLPRO_SUBSCAN_API_KEY"] == "dashboard-secret-1234"  # applied immediately
    with sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"]) as db:
        stored = db.execute("SELECT value_encrypted FROM provider_settings").fetchone()[0]
        audit = db.execute("SELECT details_json FROM audit_log WHERE action='provider.setting_set'").fetchone()[0]
    assert "dashboard-secret-1234" not in stored and "dashboard-secret" not in audit
    listed = {i["key"]: i for i in client.get("/api/v1/admin/providers").json()["items"]}["AMLPRO_SUBSCAN_API_KEY"]
    assert listed["source"] == "dashboard" and "dashboard-secret" not in str(listed)
    assert client.put("/api/v1/admin/providers/POLYGON_RPC_URL", json={"value": "https://polygon.example.test/rpc/secret-token/"}).json()["hint"] == "https://polygon.example.test/…"
    assert os.environ["POLYGON_RPC_URL"] == "https://polygon.example.test/rpc/secret-token"
    assert client.delete("/api/v1/admin/providers/AMLPRO_SUBSCAN_API_KEY").json()["now_using"] == "server env file value"
    assert os.environ["AMLPRO_SUBSCAN_API_KEY"] == "env-file-subscan-key"
    client.delete("/api/v1/admin/providers/POLYGON_RPC_URL")
    assert "POLYGON_RPC_URL" not in os.environ


def test_validation_and_access():
    client = TestClient(app)
    assert client.put("/api/v1/admin/providers/NOT_ALLOWED", json={"value": "abcdefgh"}).status_code == 404
    assert client.put("/api/v1/admin/providers/SOLANA_RPC_URL", json={"value": "http://insecure.example"}).status_code == 422
    assert client.put("/api/v1/admin/providers/TRON_API_KEY", json={"value": "your-key-here"}).status_code == 422
    assert client.put("/api/v1/admin/providers/TRON_API_KEY", json={"value": "bad key with spaces"}).status_code == 422
    app.dependency_overrides[get_current_user] = lambda: INV
    assert client.get("/api/v1/admin/providers").status_code == 403
    assert client.put("/api/v1/admin/providers/TRON_API_KEY", json={"value": "abcdefgh1234"}).status_code == 403


def test_adapters_pick_up_dashboard_values(monkeypatch):
    from app.chains.registry import get_adapter
    monkeypatch.delenv("AMLPRO_ETHERSCAN_API_KEY", raising=False)
    provider_config._ENV_ORIGINAL.clear()
    TestClient(app).put("/api/v1/admin/providers/AMLPRO_ETHERSCAN_API_KEY", json={"value": "ETHERSCANKEY123456"})
    assert get_adapter("bnb-smart-chain").etherscan_key == "ETHERSCANKEY123456"
    TestClient(app).delete("/api/v1/admin/providers/AMLPRO_ETHERSCAN_API_KEY")


@pytest.mark.parametrize("url", [
    "https://169.254.169.254/latest/meta-data", "https://localhost:8545", "https://127.0.0.1", "https://10.0.0.5:8545",
    "https://192.168.1.20", "https://[::1]:8545", "https://[::ffff:169.254.169.254]", "https://metadata.google.internal",
    "https://esplora", "https://node.local", "https://0.0.0.0", "https://100.64.0.1",
])
def test_dashboard_provider_urls_refuse_local_private_and_metadata_hosts(url, monkeypatch):
    monkeypatch.delenv("AMLPRO_ALLOW_PRIVATE_PROVIDER_URLS", raising=False)
    response = TestClient(app).put("/api/v1/admin/providers/SOLANA_RPC_URL", json={"value": url})
    assert response.status_code == 422 and "public host" in response.json()["detail"]


def test_provider_urls_refuse_embedded_credentials_and_allow_public_hosts(monkeypatch):
    client = TestClient(app)
    refused = client.put("/api/v1/admin/providers/SOLANA_RPC_URL", json={"value": "https://user:pass@rpc.example.com"})
    assert refused.status_code == 422 and "credentials" in refused.json()["detail"]
    assert client.put("/api/v1/admin/providers/SOLANA_RPC_URL", json={"value": "https://rpc.example.com/v1"}).status_code == 200
    assert client.put("/api/v1/admin/providers/SOLANA_RPC_URL", json={"value": "https://8.8.8.8"}).status_code == 200


def test_operator_can_allow_a_self_hosted_private_node(monkeypatch):
    monkeypatch.setenv("AMLPRO_ALLOW_PRIVATE_PROVIDER_URLS", "1")
    response = TestClient(app).put("/api/v1/admin/providers/AMLPRO_SOURCE_NEAR_RPC_URL", json={"value": "https://10.0.0.5:3030"})
    assert response.status_code == 200
