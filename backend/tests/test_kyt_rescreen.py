"""S6.19.01 KYT rescreening after a sanctions update. All chain data is TEST FIXTURE data; no provider is called."""
import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import monitoring, sanctions
from test_monitoring import INV, W, FakeChain, alerts, as_user, watch  # noqa: F401  (reuses its fixtures' helpers)
from test_monitoring import setup as monitoring_setup  # noqa: F401  autouse fixture from the monitoring tests
from app.main import app


@pytest.fixture(autouse=True)
def designate(monkeypatch):
    monkeypatch.setattr(sanctions, "networks_for", lambda address, code: ["bitcoin"])

    def _designate(version_id, *addresses):
        with connect() as db:
            sanctions.ensure_schema(db)
            for a in addresses:
                db.execute("INSERT INTO sanctions_changes (version_id,change,address,currency_code,entity_name) "
                           "VALUES (?,?,?,?,?)", (version_id, "added", a, "XBT", "TEST FIXTURE designated entity"))
    return _designate


def _ready_watch():
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    client.post("/api/v1/monitoring/run")  # baseline: records tb1-old-peer as a known counterparty
    return client, wid


def test_new_designation_of_a_past_counterparty_raises_one_critical_alert(designate):
    client, _ = _ready_watch()
    designate("v-test-1", "tb1-old-peer")
    result = monitoring.rescreen_after_sanctions_update("v-test-1")
    assert result["alerts"] == {"sanctions_match": 0, "counterparty_designated": 1}
    a = [x for x in alerts(client) if x["alert_type"] == "counterparty_designated"]
    assert len(a) == 1 and a[0]["severity"] == "critical"
    assert a[0]["details"]["counterparty"] == "tb1-old-peer" and a[0]["details"]["sanctions_version"] == "v-test-1"
    # Running again (or a later version listing the same address) does not duplicate the alert.
    designate("v-test-2", "tb1-old-peer")
    assert monitoring.rescreen_after_sanctions_update("v-test-2")["alerts"]["counterparty_designated"] == 0


def test_designation_of_the_watched_wallet_itself_alerts_immediately(designate):
    client, _ = _ready_watch()
    designate("v-test-3", W)
    assert monitoring.rescreen_after_sanctions_update("v-test-3")["alerts"]["sanctions_match"] == 1
    assert any(x["alert_type"] == "sanctions_match" for x in alerts(client))


def test_unrelated_designations_and_disabled_rules_raise_nothing(designate):
    client, wid = _ready_watch()
    designate("v-test-4", "tb1-someone-else")
    assert monitoring.rescreen_after_sanctions_update("v-test-4")["alerts"] == {"sanctions_match": 0, "counterparty_designated": 0}
    client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_sanctions": False})
    designate("v-test-5", "tb1-old-peer")
    assert monitoring.rescreen_after_sanctions_update("v-test-5")["alerts"]["counterparty_designated"] == 0


def test_a_version_with_no_additions_is_a_no_op():
    assert monitoring.rescreen_after_sanctions_update("v-empty")["designations_checked"] == 0


def test_sanctions_ingest_runs_the_rescreen_only_when_addresses_were_added(monkeypatch):
    from test_intel import V1, sdn_xml
    calls = []
    monkeypatch.setattr(monitoring, "rescreen_after_sanctions_update", lambda v: calls.append(v) or {"version_id": v})
    first = sanctions.ingest(sdn_xml(V1))
    assert calls == [first["version_id"]] and first["kyt_rescreen"] == {"version_id": first["version_id"]}
    again = sanctions.ingest(sdn_xml(V1, "12/02/2026"))  # nothing new
    assert len(calls) == 1 and "kyt_rescreen" not in again


def test_cases_and_screening_history_learn_about_new_designations(designate):
    """S6.10: addresses handled without a watch (case subjects, linked wallets, earlier assessments)."""
    from app.intel import risk_history
    as_user(INV)
    client = TestClient(app)
    cid = client.post("/api/v1/cases", json={"title": "TEST FIXTURE", "subject_address": "tb1-case-subject",
                                             "network": "bitcoin"}).json()["id"]
    risk_history.record_assessment("bitcoin", "tb1-screened-once", "default", {"score": 10, "band": "Low"})
    designate("v-test-6", "tb1-case-subject", "tb1-screened-once", "tb1-unrelated")
    result = monitoring.rescreen_after_sanctions_update("v-test-6")
    assert (result["case_events"], result["assessment_notices"]) == (1, 1)
    timeline = client.get(f"/api/v1/cases/{cid}").json()
    events = [e for e in (timeline.get("events") or timeline.get("timeline") or []) if e.get("event_type") == "sanctions_designation_found"]
    assert len(events) == 1
    notices = client.get("/api/v1/monitoring/designation-notices").json()["items"]
    assert [n["address"] for n in notices] == ["tb1-screened-once"]
    # Idempotent: running the same version again adds nothing.
    again = monitoring.rescreen_after_sanctions_update("v-test-6")
    assert (again["case_events"], again["assessment_notices"]) == (0, 0)
    assert client.post(f"/api/v1/monitoring/designation-notices/{notices[0]['id']}/acknowledge").status_code == 200
    assert client.get("/api/v1/monitoring/designation-notices").json()["items"] == []
