"""S7.22.06 counterparty dossier (TEST FIXTURE history, no network)."""
from app.intel import routes
from app.intel.dossier import build
from test_case_management import client  # noqa: F401

ME, CP = "0x" + "1" * 40, "0x" + "2" * 40
H = [{"tx_hash": "h1", "direction": "out", "to_address": CP, "amount": "5", "asset": "USDT", "timestamp": "2026-01-02"},
     {"tx_hash": "h0", "direction": "in", "from_address": CP, "amount": "1", "asset": "ETH", "timestamp": "2026-01-01"},
     {"tx_hash": "h2", "direction": "out", "to_address": CP, "amount": "2.5", "asset": "USDT", "timestamp": "2026-01-03"},
     {"tx_hash": "hx", "direction": "out", "to_address": "0x" + "3" * 40, "amount": "9", "asset": "USDT", "timestamp": "2026-01-04"}]


def test_build_totals_and_timeline():
    d = build(H, ME, CP.upper().replace("0X", "0x"))
    assert d["transfers"] == 3 and d["first_contact"] == "2026-01-01" and d["last_contact"] == "2026-01-03"
    assert {(t["direction"], t["asset"], t["total"]) for t in d["totals"]} == {("sent to", "USDT", "7.5"), ("received from", "ETH", "1")}


def test_route(client, monkeypatch):
    async def fake(network, address, pages, tenant):
        return {"address": ME, "transfers": H}
    monkeypatch.setattr(routes, "build_profile", fake)
    r = client.get(f"/api/v1/intel/dossier/ethereum/{ME}", params={"counterparty": CP})
    assert r.status_code == 200 and r.json()["transfers"] == 3 and "sanctions" in r.json()["counterparty_facts"]
    assert client.get(f"/api/v1/intel/dossier/ethereum/{ME}", params={"counterparty": "bad"}).status_code == 422
