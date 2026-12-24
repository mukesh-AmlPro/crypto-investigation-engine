"""S6.16.03 customer-specific monitoring limits. All wallets and transfers are TEST FIXTURE data."""
import json

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import customer_limits, customers, monitoring
from app.intel.labels import norm
from app.main import app
from test_monitoring import INV, INV2, SUPER, W, FakeChain, alerts, as_user, watch  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401

client = TestClient(app)
OTHER = {**INV2, "id": "inv-x", "email": "x@example.test", "tenant_id": "tenant-2"}


def customer(name="Acme", address=W, tenant="default", by=INV):
    cid = f"CUS-{name}"
    with connect() as db:
        customers.ensure_schema(db)
        db.execute("INSERT INTO customers VALUES (?,?,?,'','',?,'2026','2026')", (cid, tenant, name, by["email"]))
        db.execute("INSERT INTO customer_addresses (id,customer_id,network,address,address_key) VALUES (?,?,'bitcoin',?,?)",
                   ("a-" + cid, cid, address, norm("bitcoin", address)))
    return cid


def put(cid, status=200, **body):
    r = client.put(f"/api/v1/customers/{cid}/monitoring-limits", json={"rationale": "Agreed with compliance", **body})
    assert r.status_code == status, r.text
    return r.json()


def rules(wid):
    r = client.get(f"/api/v1/monitoring/rules/{wid}").json()
    return r, {x["label"]: (x["value"], x["source"]) for x in r["limits"]}


def run(*rows):
    client.post("/api/v1/monitoring/run")
    for tx, amount, asset in rows:
        FakeChain.rows.append((tx, W, "tb1-old-peer", amount))
        FakeChain.extras[tx] = {"asset": asset}
    client.post("/api/v1/monitoring/run")
    return {a["tx_hash"]: a for a in alerts(client) if a["alert_type"] == "large_transaction"}


def test_customer_amounts_apply_per_asset_and_the_alert_names_their_source():
    as_user(INV)
    wid, cid = watch(client), customer()
    put(cid, large_amounts={"USDT": "100", "btc": "5"}, alerts={"alert_activity": True, "alert_new_counterparty": False})
    _, shown = rules(wid)
    assert shown["Large transfer, USDT"] == ("100", "customer") and shown["Every new transfer"] == (True, "customer")
    assert shown["Funds sent to a labelled exchange or bridge"] == (True, "default")
    large = run(("usdt-low", "50", "USDT"), ("btc-high", "7", "BTC"), ("other", "9999", "DOGE"))
    assert set(large) == {"btc-high"}
    assert large["btc-high"]["details"]["limit"] == {"source": "customer", "customer_id": cid, "customer": "Acme", "version": 1}
    types = {a["alert_type"] for a in alerts(client)}
    assert "activity" in types and "new_counterparty" not in types
    with connect() as db:   # the monitor never writes a customer's setting into the wallet's rule
        row = db.execute("SELECT * FROM monitor_rules WHERE watch_id=?", (wid,)).fetchone()
        assert (row["large_threshold"], row["alert_activity"], row["alert_new_counterparty"], row["own_fields"]) == (None, 0, 1, None)


def test_a_wallets_own_rule_wins_survives_customer_changes_and_can_be_released():
    as_user(INV)
    wid, cid = watch(client), customer()
    url = f"/api/v1/monitoring/rules/{wid}"
    client.put(url, json={"large_threshold": "50", "alert_activity": False, "inherit": ["alert_new_counterparty"]})
    put(cid, large_amounts={"BTC": "1"}, alerts={"alert_activity": True, "alert_new_counterparty": False})
    before, shown = rules(wid)
    assert shown["Large transfer, any asset"] == ("50", "wallet") and shown["Every new transfer"] == (False, "wallet")
    assert shown["New counterparty"] == (False, "customer") and before["own_fields"] == ["alert_activity", "large_threshold"]
    put(cid, large_amounts={"BTC": "2"})
    after, _ = rules(wid)
    assert {k: v for k, v in after.items() if k != "limits"} == {k: v for k, v in before.items() if k != "limits"}
    assert run(("t1", "10", "BTC")) == {}
    released = client.put(url, json={"large_threshold": "50", "alert_activity": True, "inherit": list(customer_limits.GOVERNED)}).json()
    assert released["large_threshold"] is None and released["own_fields"] == []
    assert set(run(("t2", "10", "BTC"))) == {"t2"}
    assert client.put(url, json={"inherit": ["alert_sanctions"]}).status_code == 422


def test_rules_saved_before_this_feature_stay_the_wallets_own():
    as_user(INV)
    wid, cid = watch(client), customer()
    client.put(f"/api/v1/monitoring/rules/{wid}", json={})
    with connect() as db:
        db.execute("ALTER TABLE monitor_rules DROP COLUMN own_fields")
    put(cid, large_amounts={"BTC": "1"}, alerts={"alert_new_counterparty": False})
    r, shown = rules(wid)
    assert r["own_fields"] == sorted(customer_limits.GOVERNED) and shown["Large transfer, any asset"] == (None, "wallet")
    assert next(x for x in r["limits"] if x["field"] == "large_threshold")["not_used"] == 1


def test_sanctions_alerts_cannot_be_reached_by_a_customer_limit(monkeypatch):
    as_user(INV)
    wid, cid = watch(client), customer()
    for field in ("alert_sanctions", "alert_high_risk", "alert_flagged_inflow", "enabled"):
        assert "cannot be turned off" in json.dumps(put(cid, 422, alerts={field: False}))
    put(cid, alerts=dict.fromkeys(customer_limits.ALERTS, False))
    monkeypatch.setattr(monitoring.sanctions, "screen_address", lambda db, n, a: {
        "classification": "Confirmed sanctions address match" if a == "tb1-bad" else "No match found", "confirmed": [{"address": a}]})
    client.post("/api/v1/monitoring/run")
    FakeChain.rows.append(("s1", "tb1-bad", W, "1"))
    client.post("/api/v1/monitoring/run")
    assert [a["alert_type"] for a in alerts(client)] == ["sanctions_match"] and rules(wid)[0]["alert_sanctions"] == 1


@pytest.mark.parametrize("amounts", [{"BTC": "0"}, {"BTC": "-1"}, {"BTC": "nan"}, {"BTC": "1e9"}, {"BTC": ""}, {"": "1"}, {"a b": "1"},
                                     {"BTC": "1", "btc": "2"}, {f"A{i}": "1" for i in range(21)}])
def test_unusable_amounts_are_refused(amounts):
    as_user(INV)
    put(customer(), 422, large_amounts=amounts)


def test_the_strictest_customer_wins_and_borrowed_symbols_do_not_match():
    as_user(INV)
    wid = watch(client)
    put(customer("A"), large_amounts={"BTC": "9"}, alerts={"alert_new_counterparty": False})
    put(customer("B"), large_amounts={"BTC": "3", "0xReal": "4"}, alerts={"alert_new_counterparty": True})
    r, shown = rules(wid)
    assert shown["Large transfer, BTC"][0] == "3" and shown["New counterparty"] == (True, "customer")
    pick = lambda **t: (customer_limits.amount_line(r["limits"], t) or {}).get("value")  # noqa: E731
    assert pick(asset="BTC") == "3" and pick(asset="x", contract="0xREAL") == "4" and pick(asset=None) is None
    assert pick(asset="BTC", contract="0xfake", flags=["unlisted_token_contract"]) is None


def test_access_audit_and_other_organisations():
    as_user(INV)
    wid, cid = watch(client), customer()
    foreign = customer("Foreign", tenant="tenant-2", by=OTHER)
    put(cid, large_amounts={"BTC": "5"})
    assert client.get(f"/api/v1/customers/{cid}/monitoring-limits").json()["your_watches"][0]["watch_id"] == wid
    as_user(INV2)      # a colleague can read the customer's limits, not change them, and sees no one else's wallet
    seen = client.get(f"/api/v1/customers/{cid}/monitoring-limits").json()
    assert seen["limits"]["version"] == 1 and not seen["can_edit"] and seen["your_watches"] == []
    put(cid, 403, large_amounts={})
    assert client.get(f"/api/v1/monitoring/rules/{wid}").status_code == 404
    as_user(OTHER)
    assert client.get(f"/api/v1/customers/{cid}/monitoring-limits").status_code == 404
    put(cid, 404)
    put(foreign, large_amounts={"BTC": "0.1"})
    as_user(INV)       # another organisation's customer with the same address changes nothing here
    assert rules(wid)[1]["Large transfer, BTC"] == ("5", "customer")
    as_user(SUPER)
    assert put(cid, large_amounts={"BTC": "6"})["limits"]["version"] == 2
    with connect() as db:
        rows = [json.loads(r[0]) for r in db.execute("SELECT details_json FROM audit_log WHERE action='customer.monitoring_limits_updated' AND target_id=? ORDER BY seq", (cid,))]
    assert [r["large_amounts"] for r in rows] == [{"before": {}, "after": {"BTC": "5"}}, {"before": {"BTC": "5"}, "after": {"BTC": "6"}}]
    client.delete(f"/api/v1/customers/{cid}")
    as_user(INV)
    assert rules(wid)[1]["Large transfer"] == (None, "default")


def test_limits_need_a_session():
    app.dependency_overrides.clear()
    assert client.get("/api/v1/customers/CUS-1/monitoring-limits").status_code == 401


def test_a_colleague_can_add_alerts_to_a_watch_but_not_take_them_away():
    as_user(INV)
    wid = watch(client)
    as_user(INV2)
    put(customer(by=INV2), large_amounts={"BTC": "1"}, alerts={"alert_activity": True, "alert_new_counterparty": False, "alert_destinations": False})
    as_user(INV)
    _, shown = rules(wid)
    assert shown["Every new transfer"] == (True, "customer") and shown["Large transfer, BTC"] == ("1", "customer")
    assert shown["New counterparty"] == (True, "default") and shown["Funds sent to a labelled exchange or bridge"] == (True, "default")
