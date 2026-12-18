"""S7.16.04 workspace risk-tier lists: private, audited, raise-only (TEST FIXTURE addresses)."""
from app.db import connect
from app.intel.exposure_breakdown import breakdown
from app.intel.risk_tiers import tiers_for
from test_case_management import client  # noqa: F401

ADDR = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"


def test_tier_lifecycle_and_validation(client):
    c = client
    assert c.post("/api/v1/intel/risk-tiers", json={"network": "bitcoin", "address": ADDR, "tier": "trusted", "reason": "nope nope"}).status_code == 400
    assert c.post("/api/v1/intel/risk-tiers", json={"network": "bitcoin", "address": "bad", "tier": "high", "reason": "test fixture"}).status_code == 400
    r = c.post("/api/v1/intel/risk-tiers", json={"network": "bitcoin", "address": ADDR, "tier": "high", "reason": "TEST FIXTURE case 1"})
    assert r.status_code == 201
    c.post("/api/v1/intel/risk-tiers", json={"network": "bitcoin", "address": ADDR, "tier": "watch", "reason": "TEST FIXTURE replaced"})
    entries = c.get("/api/v1/intel/risk-tiers").json()["entries"]
    assert [e["tier"] for e in entries if e["address"] == ADDR] == ["watch"]
    with connect() as db:
        assert tiers_for(db, "default", "bitcoin", [ADDR])[ADDR]["tier"] == "watch"
        assert tiers_for(db, "other-tenant", "bitcoin", [ADDR]) == {}
    assert c.delete(f"/api/v1/intel/risk-tiers/{entries[0]['id']}").json()["status"] == "removed"
    assert c.delete(f"/api/v1/intel/risk-tiers/{entries[0]['id']}").status_code == 404


def test_tier_never_overrides_stronger_category():
    items = [{"direction": "in", "amount": "10", "asset": "BTC", "from_address": "x", "to_address": "me"},
             {"direction": "in", "amount": "10", "asset": "BTC", "from_address": "y", "to_address": "me"}]
    b = breakdown(items, "me", {"x": [{"category": "mixer"}], "y": [{"category": "exchange"}]}, {},
                  {"x": {"tier": "watch"}, "y": {"tier": "high"}})
    cats = b["source_of_funds"]["BTC"]["by_category"]
    assert set(cats) == {"mixer", "workspace-high"}
