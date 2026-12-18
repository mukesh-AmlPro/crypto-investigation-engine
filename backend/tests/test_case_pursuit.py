"""S3.20 case-linked pursuit (TEST FIXTURE trace, no network)."""
from app.case_pursuit import choose
from app.intel import trace as trace_mod
from test_case_management import client  # noqa: F401

SEED = "0x" + "1" * 40
D = {f"d{i}": "0x" + str(i) * 40 for i in range(2, 7)}


def _dead_ends():
    eps = [("d2", "service"), ("d3", "not_moved_partial"), ("d4", "risk_endpoint"), ("d5", "hop_limit"), ("d6", "history_unavailable")]
    return {"endpoints": [{"address": D[k], "hop": 1, "reason": r, "next_step": "x", "labels": []} for k, r in eps]}


def test_choose_watches_movable_and_records_risky():
    watch, rec = choose(_dead_ends())
    assert [e["reason"] for e in watch] == ["service", "not_moved_partial", "hop_limit"]
    assert [e["reason"] for e in rec] == ["risk_endpoint"]
    assert len(choose(_dead_ends(), limit=1)[0]) == 1


def test_pursuit_adds_watches_links_case_and_lists_alerts(client, monkeypatch):
    async def fake_trace(network, seed, **kw):
        return {"dead_ends": _dead_ends(), "summary": {"addresses": 6, "transfers": 5, "truncated": False, "coverage_status": "PARTIAL"}}
    monkeypatch.setattr(trace_mod, "trace", fake_trace)
    cid = client.post("/api/v1/cases", json={"title": "TEST FIXTURE theft"}).json()["id"]
    assert client.post(f"/api/v1/cases/{cid}/pursuit", json={"network": "ethereum", "address": "nope"}).status_code == 422
    r = client.post(f"/api/v1/cases/{cid}/pursuit", json={"network": "ethereum", "address": SEED})
    assert r.status_code == 201, r.text
    dests = r.json()["destinations"]
    assert sum(d["watched"] for d in dests) == 3 and len(dests) == 4
    wl = {w["address"] for w in client.get("/api/v1/workspace/watchlist").json()["items"]}
    assert {D["d2"], D["d3"], D["d5"]} <= wl and D["d4"] not in wl
    st = client.get(f"/api/v1/cases/{cid}/pursuit").json()
    assert len(st["destinations"]) == 4 and st["alerts"] == []
    assert client.get("/api/v1/cases/NOPE/pursuit").status_code in (403, 404)
