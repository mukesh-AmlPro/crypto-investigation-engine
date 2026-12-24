"""S6.17.02: repeated alerts are shown together. TEST FIXTURE alerts."""
from datetime import datetime, timedelta, timezone

from app.db import connect
from app.intel import alert_campaigns
from test_monitoring_groups import client, insert_alert, user  # noqa: F401

OTHER, TX = "0x" + "ab" * 20, "0x" + "cd" * 32
URL = "/api/v1/monitoring/alert-campaigns"


def _set(**changes):
    """Give the newest alert another wallet."""
    with connect() as db:
        db.execute("UPDATE monitor_alerts SET address=? WHERE rowid=(SELECT MAX(rowid) FROM monitor_alerts)", (changes["address"],))


def add(actor, wallet, **kw):
    insert_alert(actor["id"], **kw)
    _set(address="0x" + wallet * 40)


def test_same_outside_address_groups_wallets_and_can_be_acknowledged_together(client):  # noqa: F811
    api, actor = client
    add(actor, "1", severity="medium", details={"counterparty": OTHER})
    add(actor, "2", severity="high", details={"counterparty": OTHER.upper().replace("0X", "0x")})
    add(actor, "2", details={"counterparty": "0x" + "ee" * 20})  # one wallet only: not a group
    d = api.get(URL).json()
    assert d["group_count"] == 1 and not d["partial"]
    g = d["items"][0]
    assert (g["kind"], g["value"], g["alert_count"], g["wallet_count"], g["highest_severity"], g["open_count"]) == ("address", OTHER, 2, 2, "high", 2)
    done = api.post("/api/v1/monitoring/alerts/bulk", json={"alerts": g["alerts"], "changes": {"status": "acknowledged"}})
    assert done.status_code == 200, done.text
    again = api.get(URL).json()["items"][0]
    assert again["alert_count"] == 2 and again["open_count"] == 0 and again["alerts"] == []  # still shown, nothing removed


def test_same_transaction_groups_rules_but_markers_and_repeats_of_a_group_do_not(client):  # noqa: F811
    api, actor = client
    for kind in ("large_transaction", "new_counterparty"):
        add(actor, "1", alert_type=kind, tx_hash=TX, watch_id="w1", details={})
    for w in ("w1", "w2"):
        add(actor, "3", tx_hash="gap:initial", watch_id=w, details={})
    items = api.get(URL).json()["items"]
    assert [(g["kind"], g["value"], g["alert_types"]) for g in items] == [("transaction", TX, ["large_transaction", "new_counterparty"])]
    for wallet, w in (("4", "w4"), ("5", "w5")):
        add(actor, wallet, tx_hash="0x" + "ef" * 32, watch_id=w, details={"counterparty": OTHER})
    assert sorted(g["kind"] for g in api.get(URL).json()["items"]) == ["address", "transaction"]


def test_services_other_people_old_and_resolved_alerts_are_left_out(client, monkeypatch):  # noqa: F811
    api, actor = client
    stranger = user()
    for wallet in "12":
        insert_alert(stranger["id"], watch_id=wallet, details={"counterparty": OTHER})
        add(actor, wallet, status="resolved", watch_id="r" + wallet, details={"counterparty": OTHER})
        add(actor, wallet, watch_id="o" + wallet, details={"counterparty": OTHER},
            created_at=(datetime.now(timezone.utc) - timedelta(days=8)).isoformat())
    assert api.get(URL).json()["items"] == []
    for wallet in "12":
        add(actor, wallet, watch_id="n" + wallet, details={"counterparty": OTHER})
    assert api.get(URL).json()["group_count"] == 1
    monkeypatch.setattr(alert_campaigns, "labels_for", lambda db, n, addresses, t: {a: [{"category": "exchange"}] for a in addresses})
    d = api.get(URL).json()
    assert d["items"] == [] and d["services_left_out"] == 1


def test_a_cut_list_says_so(client, monkeypatch):  # noqa: F811
    api, actor = client
    monkeypatch.setattr(alert_campaigns, "MAX_ALERTS", 1)
    for wallet in "12":
        add(actor, wallet, watch_id=wallet, details={"counterparty": OTHER})
    d = api.get(URL).json()
    assert d["partial"] and d["alerts_read"] == 1 and d["items"] == []
