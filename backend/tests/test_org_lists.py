import asyncio

from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains.base import ChainAdapter, transfer
from app.db import connect
from app.intel import org_lists, screening
from app.main import app

BTC = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
BTC2 = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
INV = {"id": "inv-ol", "email": "inv-ol@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


class Fake(ChainAdapter):
    id, name, symbol, decimals, family = "bitcoin", "Bitcoin", "BTC", 8, "UTXO"
    sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": "test"}]

    def validate(self, a):
        return a

    async def history(self, address, limit=50, cursor=None):
        rows = [("h1", "tb1-bad-peer", address, "1")] if address == "tb1-customer" else []
        return self.history_result(address, [transfer("bitcoin", h, from_address=f, to_address=t, amount=a, asset="BTC",
                                                      timestamp="2026-01-01T00:00:00+00:00", source="TEST FIXTURE", address=address)
                                             for h, f, t, a in rows], complete=True)


def put(list_name, address, reason="", tenant="default"):
    with connect() as db:
        org_lists.ensure_schema(db)
        db.execute("INSERT INTO org_lists (id,tenant_id,list,network,address,address_key,reason,added_by,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                   (address + tenant, tenant, list_name, "bitcoin", address, address, reason, "t", "now"))


def run(address):
    return asyncio.run(screening.screen_one("bitcoin", address, Fake(), check_exposure=True))


def test_blacklisted_address_and_counterparty_are_suspicious():
    put("blacklist", "tb1-listed", "Chargeback fraud ring")
    put("blacklist", "tb1-bad-peer", "Known mule")
    r = run("tb1-listed")
    assert r["status"] == "Suspicious / Under Review"
    assert "Chargeback fraud ring" in " ".join(r["reasons"]) and r["organisation_list"]["list"] == "blacklist"
    r = run("tb1-customer")
    assert r["status"] == "Suspicious / Under Review"
    assert r["blacklist_interactions"][0]["address"] == "tb1-bad-peer"
    assert r["blacklist_interactions"][0]["transactions"] == ["h1"]


def test_whitelist_is_informational_and_tenant_scoped():
    put("whitelist", "tb1-treasury", "Our cold wallet")
    put("blacklist", "tb1-other-tenant", "x", tenant="tenant-b")
    r = run("tb1-treasury")
    assert r["status"] in ("No Direct Match Found", "Insufficient Data")
    assert any("whitelist" in x for x in r["reasons"])
    assert run("tb1-other-tenant")["organisation_list"] is None


def test_admin_manages_lists_investigator_reads():
    client = TestClient(app)
    r = client.post("/api/v1/org-lists", json={"list": "blacklist", "network": "bitcoin", "address": BTC, "reason": "Fraud"})
    assert r.status_code == 201, r.text
    entry = r.json()
    assert client.post("/api/v1/org-lists", json={"list": "blacklist", "network": "bitcoin", "address": "nope"}).status_code == 422
    bulk = client.post("/api/v1/org-lists/bulk", json={"list": "whitelist", "network": "bitcoin", "text": f"# header\n{BTC2},Genesis\nbad-address\n"})
    assert bulk.json()["added"] == 1 and bulk.json()["invalid"] == ["bad-address"]
    listed = client.get("/api/v1/org-lists").json()
    assert listed["counts"] == {"blacklist": 1, "whitelist": 1} and listed["can_edit"] is True
    # Re-adding moves the address to the other list instead of duplicating it.
    client.post("/api/v1/org-lists", json={"list": "whitelist", "network": "bitcoin", "address": BTC})
    assert client.get("/api/v1/org-lists").json()["counts"] == {"blacklist": 0, "whitelist": 2}
    before = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: INV
    try:
        assert client.get("/api/v1/org-lists").json()["can_edit"] is False
        assert client.delete(f"/api/v1/org-lists/{entry['id']}").status_code == 403
    finally:
        app.dependency_overrides[get_current_user] = before
    assert client.delete(f"/api/v1/org-lists/{entry['id']}").status_code == 204
