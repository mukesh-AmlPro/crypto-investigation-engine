import json
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.intel import monitoring
from app.intel.monitoring_groups import priority_for_group
from app.main import app


def user(role="investigator", tenant="default"):
    uid = str(uuid.uuid4())
    return {"id": uid, "email": f"{uid}@example.test", "role": role,
            "tenant_id": tenant, "is_active": True}


@pytest.fixture
def client():
    previous = app.dependency_overrides.get(get_current_user)
    current = user()
    app.dependency_overrides[get_current_user] = lambda: current
    with connect() as db:
        monitoring.ensure_schema(db)
    try:
        yield TestClient(app), current
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous


def insert_alert(owner_id, *, watch_id="watch-a", alert_type="large_transaction",
                 severity="high", status="open", tx_hash=None,
                 details=None, created_at=None, tenant_id="default"):
    now = created_at or datetime.now(timezone.utc).isoformat()
    if tx_hash is None:
        tx_hash = "0x" + uuid.uuid4().hex * 2
    with connect() as db:
        monitoring.ensure_schema(db)
        db.execute(
            """INSERT INTO monitor_alerts
               (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,details_json,tx_hash,
                status,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (str(uuid.uuid4()), tenant_id, owner_id, watch_id, "ethereum",
             "0x" + "11" * 20, alert_type, severity, "fixture alert",
             json.dumps(details or {}), tx_hash, status, now, now),
        )


def test_priority_score_explains_severity_evidence_exposure_freshness_and_recurrence():
    now = datetime(2026, 12, 13, tzinfo=timezone.utc)
    result = priority_for_group({
        "highest_severity": "critical",
        "transaction_linked_alert_count": 2,
        "details_json": json.dumps({"amount": "3.2", "asset": "ETH", "source": "TEST FIXTURE"}),
        "latest_created_at": now.isoformat(),
        "alert_count": 3,
    }, now=now)
    assert result["score"] == 94
    assert result["priority"] == "critical"
    assert result["components"]["exposure"]["amount_and_asset_present"] is True
    assert "not valued or compared across assets" in result["components"]["exposure"]["note"]
    assert "not a risk score" in result["limitations"]


def test_groups_are_scoped_by_watch_and_rule_and_have_separate_priority(client):
    client, actor = client
    insert_alert(actor["id"], watch_id="watch-a", alert_type="large_transaction",
                 severity="high", details={"amount": "2.5", "asset": "ETH", "source": "TEST FIXTURE"})
    insert_alert(actor["id"], watch_id="watch-a", alert_type="large_transaction",
                 severity="critical", status="acknowledged", details={"amount": "1.0", "asset": "ETH", "source": "TEST FIXTURE"})
    insert_alert(actor["id"], watch_id="watch-a", alert_type="new_counterparty",
                 severity="medium", details={"source": "TEST FIXTURE"})
    insert_alert(actor["id"], watch_id="watch-b", alert_type="large_transaction",
                 severity="low", details={})

    response = client.get("/api/v1/monitoring/alert-groups")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["group_count"] == 3
    by_key = {(row["watch_id"], row["rule"]): row for row in body["items"]}
    group = by_key[("watch-a", "large_transaction")]
    assert group["alert_count"] == 2
    assert group["status_counts"] == {"open": 1, "acknowledged": 1, "resolved": 0}
    assert group["highest_severity"] == "critical"
    assert group["suggested_priority"] == "critical"
    assert group["priority_score"] == 92
    assert group["effective_priority"] == group["suggested_priority"]
    assert "risk score" in group["priority_limitations"].lower()


def test_group_list_uses_bounded_offset_pagination(client):
    client, actor = client
    insert_alert(actor["id"], watch_id="watch-a", alert_type="large_transaction")
    insert_alert(actor["id"], watch_id="watch-b", alert_type="new_counterparty")

    first = client.get("/api/v1/monitoring/alert-groups?limit=1&offset=0").json()
    second = client.get("/api/v1/monitoring/alert-groups?limit=1&offset=1").json()
    assert first["group_count"] == second["group_count"] == 2
    assert first["has_more"] is True and first["next_offset"] == 1
    assert second["has_more"] is False and second["next_offset"] is None
    assert first["items"][0]["group_id"] != second["items"][0]["group_id"]


def test_analyst_priority_override_is_rationale_required_and_append_only(client):
    client, actor = client
    insert_alert(actor["id"], watch_id="watch-a", alert_type="new_counterparty",
                 severity="medium", details={"source": "TEST FIXTURE"})
    groups = client.get("/api/v1/monitoring/alert-groups").json()["items"]
    group = groups[0]
    url = f"/api/v1/monitoring/alert-groups/{group['group_id']}/priority-override"

    blank = client.post(url, json={"priority": "high", "rationale": "   "})
    assert blank.status_code == 422
    first = client.post(url, json={"priority": "high", "rationale": "Escalated after analyst review."})
    assert first.status_code == 201, first.text
    second = client.post(url, json={"priority": "low", "rationale": "Reviewed; supporting evidence is limited."})
    assert second.status_code == 201, second.text

    current = client.get("/api/v1/monitoring/alert-groups").json()["items"][0]
    assert current["effective_priority"] == "low"
    assert current["analyst_override"]["rationale"] == "Reviewed; supporting evidence is limited."
    with connect() as db:
        rows = db.execute(
            "SELECT action,target_type,target_id,details_json FROM audit_log "
            "WHERE action='monitoring.alert_priority_overridden' AND actor_user_id=? ORDER BY seq",
            (actor["id"],),
        ).fetchall()
        assert len(rows) == 2
        assert all(row["target_type"] == "monitor_alert_group" for row in rows)
        assert rows[0]["target_id"] == group["group_id"]
        assert json.loads(rows[0]["details_json"])["rationale"] == "Escalated after analyst review."
        with pytest.raises(Exception, match="append-only"):
            db.execute("UPDATE audit_log SET outcome='denied' WHERE action='monitoring.alert_priority_overridden'")


def test_group_priority_override_does_not_cross_visibility_or_tenant(client):
    client, actor = client
    insert_alert(actor["id"], watch_id="shared-watch", alert_type="activity")
    insert_alert("other-owner", watch_id="shared-watch", alert_type="activity")

    own_group = client.get("/api/v1/monitoring/alert-groups").json()["items"][0]
    response = client.post(
        f"/api/v1/monitoring/alert-groups/{own_group['group_id']}/priority-override",
        json={"priority": "critical", "rationale": "Escalate for investigation."},
    )
    assert response.status_code == 404

    prior = app.dependency_overrides.get(get_current_user)
    other = user(tenant="other-tenant")
    app.dependency_overrides[get_current_user] = lambda: other
    try:
        hidden = client.post(
            f"/api/v1/monitoring/alert-groups/{own_group['group_id']}/priority-override",
            json={"priority": "critical", "rationale": "Should not resolve hidden groups."},
        )
    finally:
        app.dependency_overrides[get_current_user] = lambda: actor
    assert hidden.status_code == 404
