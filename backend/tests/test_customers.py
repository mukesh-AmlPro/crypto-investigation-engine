from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.intel import customers, screening
from app.main import app

BTC = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
ETH = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
INV = {"id": "inv-cu", "email": "inv-cu@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER_TENANT = {"id": "adm-b", "email": "adm-b@example.test", "role": "super_admin", "tenant_id": "tenant-b", "is_active": True}


def test_worst_status_wins():
    assert customers.worst(["No Direct Match Found", "High-Risk Exposure", None]) == "High-Risk Exposure"
    assert customers.worst([None]) is None


def test_customer_profile_screen_and_access(monkeypatch):
    client = TestClient(app)
    c = client.post("/api/v1/customers", json={"name": "Acme Trading", "reference": "KYC-77"}).json()
    cid = c["id"]
    assert client.post(f"/api/v1/customers/{cid}/addresses", json={"network": "bitcoin", "address": "nope"}).status_code == 422
    assert client.post(f"/api/v1/customers/{cid}/addresses", json={"network": "bitcoin", "address": BTC, "label": "Deposit"}).status_code == 201
    assert client.post(f"/api/v1/customers/{cid}/addresses", json={"network": "bitcoin", "address": BTC}).status_code == 409
    p = client.post(f"/api/v1/customers/{cid}/addresses", json={"network": "ethereum", "address": ETH}).json()
    assert p["networks"] == ["bitcoin", "ethereum"] and p["unscreened"] == 2 and p["overall_status"] is None

    async def fake_screen(payload, user):
        status = "High-Risk Exposure" if payload.network == "ethereum" else "No Direct Match Found"
        return {"results": [{"address": a, "status": status, "reasons": ["test"], "freshness": {"screened_at": "now"}}
                            for a in payload.addresses]}
    monkeypatch.setattr(customers, "screen", fake_screen)
    s = client.post(f"/api/v1/customers/{cid}/screen").json()
    assert s["overall_status"] == "High-Risk Exposure" and s["unscreened"] == 0
    assert s["status_counts"] == {"High-Risk Exposure": 1, "No Direct Match Found": 1}
    listed = client.get("/api/v1/customers").json()["items"][0]
    assert listed["address_count"] == 2 and listed["overall_status"] == "High-Risk Exposure"

    before = app.dependency_overrides.get(get_current_user)
    try:
        app.dependency_overrides[get_current_user] = lambda: INV
        assert client.get(f"/api/v1/customers/{cid}").json()["can_edit"] is False
        assert client.delete(f"/api/v1/customers/{cid}").status_code == 403
        app.dependency_overrides[get_current_user] = lambda: OTHER_TENANT
        assert client.get(f"/api/v1/customers/{cid}").status_code == 404
    finally:
        app.dependency_overrides[get_current_user] = before
    aid = s["addresses"][0]["id"]
    assert len(client.delete(f"/api/v1/customers/{cid}/addresses/{aid}").json()["addresses"]) == 1
    assert client.delete(f"/api/v1/customers/{cid}").status_code == 204
    assert client.get(f"/api/v1/customers/{cid}").status_code == 404
