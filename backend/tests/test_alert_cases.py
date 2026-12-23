"""S8.11.02 grouping related alerts into one case. TEST FIXTURE records."""
import json

import pytest
from fastapi.testclient import TestClient

from app.case_report import ensure_schema as ensure_links
from app.db import connect
from app.intel import monitoring
from app.main import app
from test_monitoring import INV, INV2, W, as_user
from test_monitoring import setup as monitoring_setup  # noqa: F401

BASE = "/api/v1/monitoring/alerts"


@pytest.fixture(autouse=True)
def records(monitoring_setup, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.intel.alert_cases.norm", lambda n, a: a)
    with connect() as db:
        monitoring.ensure_schema(db)
        ensure_links(db)
        for cid, subject, status, owner, tenant in (
                ("AML-mine", W, "open", INV["id"], "default"), ("AML-linked", "", "open", INV["id"], "default"), ("AML-closed", W, "closed", INV["id"], "default"),
                ("AML-theirs", W, "open", INV2["id"], "default"), ("AML-foreign", W, "open", INV["id"], "other"), ("AML-else", "tb1-else", "open", INV["id"], "default")):
            db.execute("INSERT INTO cases (id,title,subject_address,network,status,created_at,updated_at,tenant_id,owner_user_id) VALUES (?,?,?,'bitcoin',?,'2026','2026',?,?)",
                       (cid, "Title " + cid, subject, status, tenant, owner))
        db.execute("INSERT INTO case_links (id,case_id,kind,network,reference,note,added_by,added_at) VALUES ('l1','AML-linked','transaction','bitcoin','T1','','x','x')")
        for aid, owner, addr, tx, status, net in (
                ("a1", INV, W, "t1", "open", "bitcoin"), ("a2", INV, W, "t2", "open", "bitcoin"), ("a3", INV, "tb1-far", "t1", "acknowledged", "bitcoin"), ("a4", INV, W, "t4", "resolved", "bitcoin"),
                ("a5", INV2, W, "t1", "open", "bitcoin"), ("a6", INV, "tb1-far", "t9", "open", "bitcoin"), ("a7", INV, W, "t1", "open", "litecoin"),
                ("g1", INV, "tb1-gap", "self", "open", "bitcoin"), ("g2", INV, "tb1-gap2", "self", "open", "bitcoin")):
            db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,details_json,tx_hash,status,created_at,updated_at)
                          VALUES (?,'default',?,'w',?,?,?,'high',?,'{}',?,?,'2026','2026')""", (aid, owner["id"], net, addr, "type-" + aid, "Alert " + aid, tx, status))


def client(user=INV):
    as_user(user)
    return TestClient(app)


def test_suggestions_state_reasons_and_hide_what_the_user_cannot_edit():
    d = client().get(f"{BASE}/a1/related").json()
    assert {c["id"]: c["reasons"] for c in d["cases"]} == {"AML-mine": ["the case is about this wallet"], "AML-linked": ["this transaction is linked to the case"]}
    assert {a["id"]: a["reason"] for a in d["alerts"]} == {"a2": "same wallet", "a3": "same transaction"}
    assert "theirs" not in json.dumps(d) and "foreign" not in json.dumps(d)
    assert client().get(f"{BASE}/a5/related").status_code == 404
    assert client().get(f"{BASE}/g1/related").json()["alerts"] == []    # 'self' is a marker, not a shared transaction


def test_grouping_records_every_alert_in_the_case_once():
    c = client()
    r = c.post(f"{BASE}/a1/group", json={"case_id": "AML-mine", "alert_ids": ["a2", "a2", "a1", "a3"]})
    assert r.status_code == 201 and r.json() == {"case_id": "AML-mine", "added": 3}
    with connect() as db:
        assert {tuple(x) for x in db.execute("SELECT id,status FROM monitor_alerts WHERE case_id='AML-mine'")} == {("a1", "acknowledged"), ("a2", "acknowledged"), ("a3", "acknowledged")}
        assert db.execute("SELECT COUNT(*) FROM case_notes WHERE case_id='AML-mine'").fetchone()[0] == 3
        assert db.execute("SELECT COUNT(*) FROM case_events WHERE case_id='AML-mine' AND event_type='alerts_added'").fetchone()[0] == 1
    assert c.post(f"{BASE}/a1/group", json={"case_id": "AML-linked"}).status_code == 409


@pytest.mark.parametrize("alert,case,others,code", [
    ("a1", "AML-closed", [], 409), ("a1", "AML-theirs", [], 404), ("a1", "AML-foreign", [], 404), ("a1", "AML-none", [], 404),
    ("a1", "AML-mine", ["a6"], 422), ("a1", "AML-mine", ["a7"], 422), ("a1", "AML-mine", ["a4"], 422), ("a1", "AML-mine", ["a5"], 404), ("a5", "AML-mine", [], 404)])
def test_refused_groupings_change_nothing(alert, case, others, code):
    assert client().post(f"{BASE}/{alert}/group", json={"case_id": case, "alert_ids": others}).status_code == code
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM monitor_alerts WHERE case_id IS NOT NULL").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM case_notes").fetchone()[0] == 0
