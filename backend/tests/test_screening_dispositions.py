"""Tenant-scoped analyst dispositions; facts and risk outputs remain untouched."""
import sqlite3

from fastapi.testclient import TestClient

from app import audit
from app.case_management import initialize_case_store
from app.db import connect
from app.intel import monitoring
from app.main import app

client = TestClient(app)


def _case():
    initialize_case_store()
    response = client.post("/api/v1/cases", json={"title": "Disposition review"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _alert(alert_id, tenant_id="default", case_id=None):
    with connect() as db:
        monitoring.ensure_schema(db)
        db.execute(
            """INSERT INTO monitor_alerts
               (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,
                details_json,tx_hash,status,assigned_user_id,case_id,created_at,updated_at,resolved_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (alert_id, tenant_id, "admin-1", f"watch-{alert_id}", "bitcoin", "tb1-fixture",
             "sanctions_match", "high", "Fixture alert", "{}", "tx-fixture", "open",
             None, case_id, "2026-12-13T00:00:00+00:00", "2026-12-13T00:00:00+00:00", None),
        )


def test_address_disposition_is_append_only_audited_and_feeds_case_events():
    case_id = _case()
    payload = {"network": "ethereum", "subject_type": "address",
               "subject_id": "0x0000000000000000000000000000000000000001",
               "decision": "reject", "rationale": "Reviewed source record; this address is not the listed address.",
               "case_id": case_id}
    first = client.post("/api/v1/intel/screen/dispositions", json=payload)
    second = client.post("/api/v1/intel/screen/dispositions", json={**payload, "decision": "escalate",
        "rationale": "A second analyst requested independent review."})
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json()["meaning"].startswith("Analyst review only")
    history = client.get("/api/v1/intel/screen/dispositions", params={
        "network": "ethereum", "subject_type": "address", "subject_id": payload["subject_id"]})
    assert history.status_code == 200
    assert [item["decision"] for item in history.json()["items"]] == ["escalate", "reject"]
    assert len({item["id"] for item in history.json()["items"]}) == 2

    events = client.get(f"/api/v1/cases/{case_id}/events")
    assert events.status_code == 200, events.text
    event = next(item for item in events.json() if item["event_type"] == "screening_disposition_recorded")
    assert event["details"]["disposition_id"] == first.json()["id"]
    assert event["details"]["rationale"] == payload["rationale"]

    with connect() as db:
        row = db.execute("SELECT COUNT(*) FROM screening_dispositions").fetchone()[0]
        assert row == 2
        assert audit.verify_chain(db)["valid"] is True
        try:
            db.execute("UPDATE screening_dispositions SET decision='confirm' WHERE id=?", (first.json()["id"],))
        except sqlite3.IntegrityError as exc:
            assert "append-only" in str(exc)
        else:
            raise AssertionError("disposition update was not rejected")
        try:
            db.execute("DELETE FROM screening_dispositions WHERE id=?", (first.json()["id"],))
        except sqlite3.IntegrityError as exc:
            assert "append-only" in str(exc)
        else:
            raise AssertionError("disposition deletion was not rejected")


def test_alert_disposition_uses_existing_alert_authorization_and_links_case():
    case_id = _case()
    _alert("visible-alert", case_id=case_id)
    response = client.post("/api/v1/intel/screen/dispositions", json={
        "network": "bitcoin", "subject_type": "alert", "subject_id": "visible-alert",
        "decision": "confirm", "rationale": "Alert reviewed against the referenced evidence."
    })
    assert response.status_code == 201, response.text
    assert response.json()["case_id"] == case_id
    assert response.json()["decision"] == "confirm"
    event = client.get(f"/api/v1/cases/{case_id}/events").json()
    assert any(e["event_type"] == "screening_disposition_recorded"
               and e["details"]["subject_type"] == "alert" for e in event)


def test_alert_disposition_cannot_cross_tenant_or_claim_another_network():
    _alert("other-tenant-alert", tenant_id="tenant-other")
    hidden = client.post("/api/v1/intel/screen/dispositions", json={
        "network": "bitcoin", "subject_type": "alert", "subject_id": "other-tenant-alert",
        "decision": "escalate", "rationale": "Cross-tenant access must be denied."
    })
    assert hidden.status_code == 404
    _alert("network-alert")
    mismatch = client.post("/api/v1/intel/screen/dispositions", json={
        "network": "ethereum", "subject_type": "alert", "subject_id": "network-alert",
        "decision": "confirm", "rationale": "The supplied network must match the alert."
    })
    assert mismatch.status_code == 422


def test_disposition_validates_address_hash_and_required_rationale():
    blank = client.post("/api/v1/intel/screen/dispositions", json={
        "network": "ethereum", "subject_type": "address", "subject_id": "0x0000000000000000000000000000000000000001",
        "decision": "reject", "rationale": "   "
    })
    assert blank.status_code == 422
    invalid_address = client.post("/api/v1/intel/screen/dispositions", json={
        "network": "ethereum", "subject_type": "address", "subject_id": "not-an-address",
        "decision": "reject", "rationale": "Invalid network-specific address."
    })
    assert invalid_address.status_code == 422
    invalid_hash = client.post("/api/v1/intel/screen/dispositions", json={
        "network": "ethereum", "subject_type": "transaction", "subject_id": "bad hash",
        "decision": "escalate", "rationale": "Invalid transaction hash characters."
    })
    assert invalid_hash.status_code == 422
    unsupported = client.post("/api/v1/intel/screen/dispositions", json={
        "network": "unknown-chain", "subject_type": "address", "subject_id": "addr",
        "decision": "confirm", "rationale": "Reviewed with a recorded reason."
    })
    assert unsupported.status_code == 404


def test_transaction_disposition_uses_established_hash_shape_without_provider_lookup():
    tx_hash = "0x" + "a" * 64
    response = client.post("/api/v1/intel/screen/dispositions", json={
        "network": "ethereum", "subject_type": "transaction", "subject_id": tx_hash,
        "decision": "escalate", "rationale": "Review is required; no blockchain fetch is performed."
    })
    assert response.status_code == 201, response.text
    assert response.json()["subject_id"] == tx_hash
    history = client.get("/api/v1/intel/screen/dispositions", params={
        "network": "ethereum", "subject_type": "transaction", "subject_id": tx_hash})
    assert history.status_code == 200
    assert history.json()["items"][0]["decision"] == "escalate"


def test_disposition_history_is_scoped_to_the_callers_tenant(make_user):
    from app.auth import get_current_user
    from app.db import connect

    subject = "0x0000000000000000000000000000000000000002"
    body = {"network": "ethereum", "subject_type": "address", "subject_id": subject,
            "decision": "reject", "rationale": "Recorded only in the analyst tenant."}
    own = client.post("/api/v1/intel/screen/dispositions", json=body)
    assert own.status_code == 201, own.text

    other = make_user("analyst-other", "other@example.test", "A-Strong-Password-2026", tenant_id="tenant-other")
    app.dependency_overrides[get_current_user] = lambda: other
    try:
        hidden = client.get("/api/v1/intel/screen/dispositions", params={
            "network": "ethereum", "subject_type": "address", "subject_id": subject})
        assert hidden.status_code == 200
        assert hidden.json()["items"] == []
        create = client.post("/api/v1/intel/screen/dispositions", json=body)
        assert create.status_code == 201, create.text
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    with connect() as db:
        rows = db.execute("SELECT tenant_id, COUNT(*) AS n FROM screening_dispositions "
                          "WHERE subject_id=? GROUP BY tenant_id ORDER BY tenant_id", (subject,)).fetchall()
    assert {row["tenant_id"]: row["n"] for row in rows} == {"default": 1, "tenant-other": 1}


def test_default_disabled_registered_networks_remain_eligible_for_subject_disposition():
    examples = [
        {"network": "base", "subject_type": "address",
         "subject_id": "0x0000000000000000000000000000000000000001"},
        {"network": "polkadot", "subject_type": "transaction", "subject_id": "polkadot_tx_123"},
        {"network": "monero", "subject_type": "transaction", "subject_id": "monero_tx_123"},
    ]
    for item in examples:
        response = client.post("/api/v1/intel/screen/dispositions", json={
            **item, "decision": "escalate",
            "rationale": "Registered network retained; this subject needs manual review."
        })
        assert response.status_code == 201, f"{item['network']}: {response.text}"
        assert response.json()["network"] == item["network"]


def test_history_hides_same_tenant_alert_and_case_outside_caller_visibility(make_user):
    from app.auth import get_current_user

    case_id = _case()
    _alert("unassigned-private-alert")
    alert_decision = client.post("/api/v1/intel/screen/dispositions", json={
        "network": "bitcoin", "subject_type": "alert", "subject_id": "unassigned-private-alert",
        "decision": "escalate", "rationale": "Private alert subject review."
    })
    assert alert_decision.status_code == 201, alert_decision.text

    address = "0x0000000000000000000000000000000000000003"
    case_decision = client.post("/api/v1/intel/screen/dispositions", json={
        "network": "ethereum", "subject_type": "address", "subject_id": address,
        "decision": "reject", "rationale": "Case-linked review must honor case access.",
        "case_id": case_id
    })
    assert case_decision.status_code == 201, case_decision.text

    analyst = make_user("same-tenant-analyst", "same-tenant@example.test",
                        "A-Strong-Password-2026", tenant_id="default")
    app.dependency_overrides[get_current_user] = lambda: analyst
    try:
        alert_history = client.get("/api/v1/intel/screen/dispositions", params={
            "network": "bitcoin", "subject_type": "alert", "subject_id": "unassigned-private-alert"})
        case_history = client.get("/api/v1/intel/screen/dispositions", params={
            "network": "ethereum", "subject_type": "address", "subject_id": address})
        assert alert_history.status_code == 200 and alert_history.json()["items"] == []
        assert case_history.status_code == 200 and case_history.json()["items"] == []
    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_private_case_rows_do_not_use_up_the_visible_history_limit(make_user):
    from app.auth import get_current_user

    case_id = _case()
    endpoint = "/api/v1/intel/screen/dispositions"
    subject = {"network": "ethereum", "subject_type": "address",
               "subject_id": "0x0000000000000000000000000000000000000004"}
    body = {**subject, "decision": "confirm", "rationale": "Visible tenant review."}
    visible = client.post(endpoint, json=body)
    hidden = client.post(endpoint, json={**body, "case_id": case_id, "rationale": "Private review."})
    assert visible.status_code == hidden.status_code == 201
    assert client.get(endpoint, params={**subject, "limit": 1}).json()["items"][0]["id"] == hidden.json()["id"]

    analyst = make_user("limited-history", "limited@example.test",
                        "A-Strong-Password-2026", tenant_id="default")
    app.dependency_overrides[get_current_user] = lambda: analyst
    try:
        response = client.get(endpoint, params={**subject, "limit": 1})
        assert response.status_code == 200
        assert [item["id"] for item in response.json()["items"]] == [visible.json()["id"]]
        assert "Private review" not in response.text
        assert "owner_user_id" not in response.text
    finally:
        app.dependency_overrides.pop(get_current_user, None)
