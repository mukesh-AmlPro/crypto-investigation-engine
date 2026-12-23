"""S6.6: flagged funds reaching a watched address. All chain data here is TEST FIXTURE data."""
import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains.base import ChainAdapter, transfer
from app.db import connect
from app.intel import flagged_inflow, monitoring, org_lists
from app.main import app

W = "tb1-watched"
INV = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


class Chain(ChainAdapter):
    id, name, symbol, decimals, family = "bitcoin", "Bitcoin", "BTC", 8, "UTXO"
    sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": "test data"}]
    rows: dict = {}
    reads: list = []

    def validate(self, a):
        return a

    async def history(self, address, limit=50, cursor=None):
        Chain.reads.append(address)
        items = [transfer("bitcoin", h, from_address=f, to_address=t, amount=a, asset="BTC",
                          timestamp=datetime.now(timezone.utc).isoformat(), source="TEST FIXTURE", address=address)
                 for h, f, t, a in Chain.rows.get(address, [])]
        return self.history_result(address, items, complete=None)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()
    monkeypatch.setattr(monitoring, "get_adapter", lambda n: Chain())
    monkeypatch.setattr("app.intel.workspace.validate", lambda n, a: a)
    monkeypatch.setattr("app.intel.org_lists.norm", lambda n, a: a)
    monkeypatch.setattr("app.intel.flagged_inflow.norm", lambda n, a: a)
    Chain.rows = {W: [("old1", "tb1-old-peer", W, "1")]}
    Chain.reads = []
    with connect() as db:
        db.execute("INSERT OR IGNORE INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) "
                   "VALUES (?,?,?,'x','x','investigator',1,'2026','2026')", (INV["id"], INV["email"], INV["id"]))
    app.dependency_overrides[get_current_user] = lambda: INV
    yield
    app.dependency_overrides.pop(get_current_user, None)


def blacklist(address, reason="Hacker wallet"):
    with connect() as db:
        org_lists.ensure_schema(db)
        db.execute("INSERT INTO org_lists (id,tenant_id,list,network,address,address_key,reason,added_by,created_at) "
                   "VALUES (?,?,?,?,?,?,?,?,?)", (address, "default", "blacklist", "bitcoin", address, address, reason, "admin", "2026"))


def start(client, **rules):
    r = client.post("/api/v1/workspace/watchlist", json={"network": "bitcoin", "address": W, "kind": "watch"})
    wid = r.json()["id"]
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_new_counterparty": False, **rules}).status_code == 200
    assert client.post("/api/v1/monitoring/run").json()["results"][0]["status"] == "baseline"
    return wid


def alerts(client):
    return client.get("/api/v1/monitoring/alerts").json()["items"]


def test_direct_inflow_from_blacklisted_address():
    client = TestClient(app)
    start(client)
    blacklist("tb1-hacker")
    Chain.rows[W].insert(0, ("in1", "tb1-hacker", W, "2"))
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 1
    [a] = alerts(client)
    assert a["alert_type"] == "flagged_inflow" and a["severity"] == "high" and a["tx_hash"] == "in1"
    details = a["details"] if "details" in a else json.loads(a["details_json"])
    assert details["flagged"][0] == {"source": "Organisation blacklist", "reason": "Hacker wallet"} and details["hops"] == 1
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 0  # no duplicates


def test_rule_can_be_switched_off():
    client = TestClient(app)
    start(client, alert_flagged_inflow=False)
    blacklist("tb1-hacker")
    Chain.rows[W].insert(0, ("in1", "tb1-hacker", W, "2"))
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 0


def test_one_hop_is_opt_in_and_bounded():
    client = TestClient(app)
    wid = start(client)
    blacklist("tb1-hacker")
    Chain.rows["tb1-mule"] = [("h0", "tb1-hacker", "tb1-mule", "5")]
    Chain.rows[W].insert(0, ("in2", "tb1-mule", W, "4"))
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 0 and "tb1-mule" not in Chain.reads  # off by default
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_new_counterparty": False, "alert_flagged_hop": True}).status_code == 200
    Chain.rows[W].insert(0, ("in3", "tb1-mule", W, "1"))
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 1
    [a] = alerts(client)
    details = a["details"] if "details" in a else json.loads(a["details_json"])
    assert a["alert_type"] == "flagged_inflow_indirect" and a["severity"] == "medium" and details["hops"] == 2
    assert details["exposure"]["flagged_source"] == "tb1-hacker" and "does not prove" in details["exposure"]["note"]


def test_open_case_subject_and_accepted_report_count_as_flagged():
    from app.public_site import ensure_schema
    with connect() as db:
        ensure_schema(db)
        db.execute("INSERT INTO public_scam_reports (id,network,address,scam_type,description,client_hash,status,created_at) "
                   "VALUES ('r1','bitcoin','tb1-scammer','Investment scam','x','h','accepted','2026')")
        db.execute("INSERT INTO public_scam_reports (id,network,address,scam_type,description,client_hash,status,created_at) "
                   "VALUES ('r2','bitcoin','tb1-unverified','Investment scam','x','h','unverified','2026')")
        for cid, owner, status in (("c1", "inv-1", "open"), ("c2", "other", "in_progress"), ("c3", "inv-1", "closed")):
            db.execute("INSERT INTO cases (id,title,subject_address,network,status,created_at,updated_at,tenant_id,owner_user_id) "
                       "VALUES (?,?,?,?,?,?,?,?,?)", (cid, f"Case {cid}", f"tb1-subject-{cid}", "bitcoin", status, "2026", "2026", "default", owner))
        got = flagged_inflow.flagged(db, "default", "bitcoin",
                                     ["tb1-scammer", "tb1-unverified", "tb1-subject-c1", "tb1-subject-c2", "tb1-subject-c3"], "inv-1")
    assert got["tb1-scammer"][0]["source"] == "Accepted incident report"
    assert "tb1-unverified" not in got and "tb1-subject-c3" not in got  # unverified reports and closed cases do not count
    assert got["tb1-subject-c1"][0] == {"source": "Open case", "case_id": "c1", "reason": "Subject of open case: Case c1"}
    # someone else's case: no title or id leaks
    assert got["tb1-subject-c2"][0] == {"source": "Open case", "case_id": None, "reason": "Subject of an open case in your organisation"}


def test_other_tenants_lists_do_not_count():
    blacklist("tb1-hacker")
    with connect() as db:
        assert flagged_inflow.flagged(db, "other-tenant", "bitcoin", ["tb1-hacker"], "x") == {}


def test_funds_sent_to_a_flagged_address_raise_one_alert_under_the_same_switch(monkeypatch):  # S7.16.05
    client = TestClient(app)
    wid = start(client)
    blacklist("tb1-hacker")
    Chain.rows[W][:0] = [("out1", W, "tb1-hacker", "1"), ("out2", W, "tb1-shop", "1")]
    client.post("/api/v1/monitoring/run")
    client.post("/api/v1/monitoring/run")
    [a] = alerts(client)
    assert (a["alert_type"], a["severity"], a["tx_hash"]) == ("flagged_outflow", "high", "out1")
    details = a["details"] if "details" in a else json.loads(a["details_json"])
    assert details["direction"] == "out" and details["flagged"][0]["reason"] == "Hacker wallet"
    # a spoofed zero-value transfer (address poisoning) moved nothing
    real = Chain.history

    async def spoofed(self, address, limit=50, cursor=None):
        page = await real(self, address, limit, cursor)
        for t in page["items"]:
            if t["tx_hash"] == "spoof":
                t["flags"] = ["zero_value"]
        return page
    monkeypatch.setattr(Chain, "history", spoofed)
    Chain.rows[W].insert(0, ("spoof", W, "tb1-hacker", "0"))
    client.post("/api/v1/monitoring/run")
    assert [x["tx_hash"] for x in alerts(client)] == ["out1"]
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_new_counterparty": False, "alert_flagged_inflow": False}).status_code == 200
    Chain.rows[W].insert(0, ("out3", W, "tb1-hacker", "1"))
    client.post("/api/v1/monitoring/run")
    assert [x["tx_hash"] for x in alerts(client)] == ["out1"]
