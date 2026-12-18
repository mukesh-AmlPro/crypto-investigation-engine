"""S3.15.01 FIFO / LIFO / pro-rata attribution with value conservation (TEST FIXTURE history)."""
from test_case_management import client  # noqa: F401
from decimal import Decimal

import pytest

from app.intel.fund_models import UNCOVERED, attribute

A = "me"
H = [{"tx_hash": "i1", "direction": "in", "from_address": "victim", "amount": "60", "asset": "USDT", "timestamp": "2026-01-01T00:00:00Z"},
     {"tx_hash": "i2", "direction": "in", "from_address": "other", "amount": "40", "asset": "USDT", "timestamp": "2026-01-02T00:00:00Z"},
     {"tx_hash": "o1", "direction": "out", "to_address": "x", "amount": "50", "asset": "USDT", "timestamp": "2026-01-03T00:00:00Z"},
     {"tx_hash": "o2", "direction": "out", "to_address": "y", "amount": "70", "asset": "USDT", "timestamp": "2026-01-04T00:00:00Z"}]


def _m(r, name):
    return {p["source"]: p["amount"] for p in r["models"][name]}


def test_models_differ_and_conserve_value():
    r = attribute(H, A, "o1", "usdt")
    assert _m(r, "fifo") == {"victim": "50"} and _m(r, "lifo") == {"other": "40", "victim": "10"}
    assert _m(r, "pro_rata") == {"victim": "30", "other": "20"}
    r2 = attribute(H, A, "o2", "USDT")
    for name in ("fifo", "lifo", "pro_rata"):
        assert sum(Decimal(p["amount"]) for p in r2["models"][name]) == 70
        assert _m(r2, name)[UNCOVERED] == "20"
    assert _m(r2, "fifo") == {"other": "40", UNCOVERED: "20", "victim": "10"}


def test_missing_transfer():
    with pytest.raises(ValueError):
        attribute(H, A, "nope", "USDT")


def test_route(client, monkeypatch):
    from app.intel import routes

    async def fake(network, address, pages, tenant):
        return {"address": A, "transfers": H}
    monkeypatch.setattr(routes, "build_profile", fake)
    ok = client.get("/api/v1/intel/fund-models/ethereum/0x" + "1" * 40, params={"tx_hash": "o1xxxxxx", "asset": "USDT"})
    assert ok.status_code == 404
    H2 = [dict(t, tx_hash=t["tx_hash"] + "padding") for t in H]

    async def fake2(network, address, pages, tenant):
        return {"address": A, "transfers": H2}
    monkeypatch.setattr(routes, "build_profile", fake2)
    r = client.get("/api/v1/intel/fund-models/ethereum/0x" + "1" * 40, params={"tx_hash": "o1padding", "asset": "USDT"})
    assert r.status_code == 200 and r.json()["models"]["fifo"][0]["source"] == "victim"
