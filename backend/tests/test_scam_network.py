"""Scam network analysis (section 23). All transfers are TEST FIXTURE data."""
import pytest
from fastapi.testclient import TestClient

from app.chains.base import ChainAdapter, transfer
from app.chains.validation import InvalidAddress
from app.intel import scam_network, trace
from app.main import app

V1, V2, V3, C, OP, CO, X, EXCH = "v1", "v2", "v3", "collector", "operator", "collab", "elsewhere", "exchange"


def rows():
    r = [("a1", V1, C, "5", "2026-01-01T00:00:00+00:00"), ("a2", V2, C, "3", "2026-01-01T01:00:00+00:00"),
         ("a3", V3, C, "8", "2026-01-01T02:00:00+00:00"), ("a4", V1, X, "1", "2026-01-01T03:00:00+00:00"),
         ("e1", V2, EXCH, "1", "2026-01-01T04:00:00+00:00"), ("e2", V3, EXCH, "1", "2026-01-01T05:00:00+00:00")]
    for i, total in enumerate([10, 5, 20]):
        r += [(f"op{i}", C, OP, str(total * 0.8), f"2026-01-0{i + 2}T00:00:00+00:00"),
              (f"co{i}", C, CO, str(total * 0.2), f"2026-01-0{i + 2}T00:03:00+00:00")]
    return r


class Fake(ChainAdapter):
    id, name, symbol, decimals, family = "bitcoin", "Bitcoin", "BTC", 8, "UTXO"
    sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": "test"}]

    def validate(self, a):
        if a.startswith("bad"):
            raise InvalidAddress("Not a valid Bitcoin address")
        return a

    async def history(self, address, limit=50, cursor=None):
        items = [transfer("bitcoin", h, from_address=f, to_address=t, amount=a, asset="BTC", timestamp=ts, source="TEST FIXTURE",
                          address=address) for h, f, t, a, ts in rows() if address in (f, t)]
        return self.history_result(address, items, complete=True)


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    monkeypatch.setattr(scam_network, "get_adapter", lambda n: Fake())
    monkeypatch.setattr(trace, "get_adapter", lambda n: Fake())


def run(**kw):
    return TestClient(app).post("/api/v1/intel/scam-network", json={"network": "bitcoin", "victims": [V1, V2, V3], **kw})


def test_common_destinations_with_evidence_and_profit_sharing():
    from app.db import connect
    r = run(max_hops=2)
    assert r.status_code == 200, r.text
    d = r.json()
    with connect() as db:
        rows = [tuple(x) for x in db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1' ORDER BY id"
        )]
    assert rows == [("wallet_searches", "consumed")] * 3
    common = {c["address"]: c for c in d["common_destinations"]}
    assert common[C]["victims_reaching"] == 3 and common[C]["position_in_flow"].startswith("first-hop collector")
    assert common[C]["confidence"] == "Medium"
    assert {e[0]["tx_hash"] for e in common[C]["evidence"].values()} == {"a1", "a2", "a3"}
    assert X not in common  # reached by one victim only
    assert OP in common and common[OP]["position_in_flow"].startswith("downstream")
    payout = next(p for p in d["profit_sharing"] if p["address"] == C)
    assert payout["splits"] == ["80/20"] and payout["recipients"] == {OP: 3, CO: 3}
    assert "not prove" in d["disclaimer"]


def test_infrastructure_graph_preserves_shared_paths_once():
    graph = run(max_hops=2).json()["infrastructure_graph"]
    nodes = {n["address"]: n for n in graph["nodes"]}
    assert set(nodes) == {V1, V2, V3, C, OP, CO, EXCH}
    assert nodes[V1]["role"] == "victim"
    assert nodes[C] == {"address": C, "role": "common_destination", "confidence": "Medium"}
    edges = graph["edges"]
    assert len(edges) == 7
    assert {(e["from"], e["to"], e["tx_hash"]) for e in edges if e["to"] == C} == {
        (V1, C, "a1"), (V2, C, "a2"), (V3, C, "a3")}
    downstream = [e for e in edges if e["to"] == OP]
    assert len(downstream) == 1
    assert downstream[0]["from"] == C and downstream[0]["victims"] == [V1, V2, V3]


def test_no_shared_paths_yields_empty_graph():
    result = run(victims=[V1, X], max_hops=1).json()
    assert result["infrastructure_graph"] == {"nodes": [], "edges": []}


def test_labelled_services_get_low_confidence():
    from app.db import connect
    from app.intel.labels import add_label
    with connect() as db:
        add_label(db, network="bitcoin", address=EXCH, label="Exchange (test)", category="exchange",
                  classification="PUBLICLY REPORTED", source="TEST FIXTURE", source_url="https://example.test", tenant_id="default")
    c = {x["address"]: x for x in run(max_hops=1).json()["common_destinations"]}
    assert c[EXCH]["confidence"] == "Low" and "service" in c[EXCH]["alternative_explanations"][0]


def test_validation():
    client = TestClient(app)
    assert client.post("/api/v1/intel/scam-network", json={"network": "bitcoin", "victims": [V1]}).status_code == 422
    assert client.post("/api/v1/intel/scam-network", json={"network": "bitcoin", "victims": [V1, V1]}).status_code == 422
    bad = client.post("/api/v1/intel/scam-network", json={"network": "bitcoin", "victims": [V1, "bad-addr"]})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "invalid_addresses"
    assert client.post("/api/v1/intel/scam-network", json={"network": "nope", "victims": [V1, V2]}).status_code == 404
    from app.db import connect
    from app.entitlements import ensure_schema
    with connect() as db:
        ensure_schema(db)
        assert db.execute("SELECT COUNT(*) FROM search_usage WHERE user_id='admin-1'").fetchone()[0] == 0


def test_failed_victim_traces_release_all_wallet_reservations(monkeypatch):
    from app.chains.base import ChainError
    from app.db import connect

    async def fail_trace(*args, **kwargs):
        raise ChainError("TEST FIXTURE trace provider unavailable")

    monkeypatch.setattr(scam_network, "run_trace", fail_trace)
    response = run(max_hops=2)
    assert response.status_code == 200
    assert response.json()["infrastructure_graph"] == {"nodes": [], "edges": []}
    assert len(response.json()["data_gaps"]) == 3
    with connect() as db:
        rows = [tuple(x) for x in db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1' ORDER BY id"
        )]
    assert rows == [("wallet_searches", "released")] * 3
