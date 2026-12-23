"""S8.19.15 preservation queue. Synthetic case; labels are TEST FIXTURE."""
from app.auth import get_current_user
from app.db import connect
from app.intel.labels import add_label
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)
from test_case_preservation import OTHER, OWNER, _body

A, B, C, D = ("0x" + x * 20 for x in ("a1", "b2", "c3", "d4"))


def test_order_reasons_and_access(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    base = "/api/v1/cases/" + client.post("/api/v1/cases", json={"title": "Queue case"}).json()["id"]
    ids = {a: client.post(f"{base}/links", json={"kind": "wallet", "network": "ethereum", "reference": a, "note": ""}).json()["id"] for a in (A, B, C, D)}
    with connect() as db:
        for a, name, cat in ((A, "Exchange A", "exchange"), (B, "Exchange B", "exchange"), (C, "Custodian C", "custodian")):
            add_label(db, network="ethereum", address=a, label=name, category=cat, classification="PUBLICLY REPORTED", source="TEST FIXTURE")
    ex = client.post(f"{base}/exhibits", json={"kind": "wallet", "target_id": ids[A], "title": "Deposit wallet", "source": "client", "obtained_on": "2026-11-05"}).json()
    q = client.get(f"{base}/preservation-queue").json()
    assert [x["service"] for x in q["items"]] == ["Exchange A", "Exchange B", "Custodian C"] and q["wallets_without_service_label"] == 1
    assert q["items"][0]["next_step"] == "Draft a preservation request" and q["items"][1]["next_step"].startswith("Register the wallet")
    assert client.post(f"{base}/preservation-packets", json=_body([ex["id"]])).status_code == 201
    with connect() as db:
        for aid, owner, addr, at in (("x1", OWNER["id"], C, "2026-12-01"), ("x2", "someone-else", B, "2026-12-20")):
            db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,tx_hash,created_at,updated_at)
                          VALUES (?,'default',?,'w','ethereum',?,'activity','low','t',?,?,?)""", (aid, owner, addr, aid, at, at))
    items = client.get(f"{base}/preservation-queue").json()["items"]
    assert [x["service"] for x in items] == ["Custodian C", "Exchange B", "Exchange A"]
    assert "last monitored activity 2026-12-01" in items[0]["reasons"]
    assert items[1]["last_alert_at"] is None                                  # a colleague's private alert is not revealed
    assert items[2]["reasons"][0] == "already cited in request v1" and items[2]["next_step"] == "Follow up on the request"
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OTHER)
    assert client.get(f"{base}/preservation-queue").status_code == 404
