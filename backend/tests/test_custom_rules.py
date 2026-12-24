"""S6.16 rule builder and AND/OR combinations. TEST FIXTURE transfers; no provider calls."""
import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import custom_rules
from app.intel.labels import add_label
from app.main import app
from test_monitoring import INV, INV2, W, FakeChain, alerts, as_user, watch  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401

OUT, IN = {"field": "direction", "value": "out"}, {"field": "direction", "value": "in"}
NEW = {"field": "new_counterparty", "value": True}


def amount(v, op="at_least"):
    return {"field": "amount", "op": op, "value": v}


def _start(rules):
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    url = f"/api/v1/monitoring/watches/{wid}/custom-rules"
    r = client.put(url, json={"rules": rules})
    assert r.status_code == 200, r.text
    client.post("/api/v1/monitoring/run")
    return client, url


def _hits(client):
    return {a["tx_hash"]: a["details"]["rules"] for a in alerts(client, limit=100) if a["alert_type"] == "custom_rule"}


def test_and_or_groups_match_the_right_transfers_in_one_alert():
    with connect() as db:
        for addr, cls in (("tb1-ex", "PUBLICLY REPORTED"), ("tb1-note", "USER-ADDED NOTE")):
            add_label(db, network="bitcoin", address=addr, label="Test", category="exchange", classification=cls, source="TEST FIXTURE")
    client, _ = _start([
        {"name": "Big or exchange", "groups": [[OUT, amount("5")], [{"field": "label", "value": "exchange"}]]},
        {"name": "New sender", "groups": [[IN, NEW]]},
        {"name": "Switched off", "enabled": False, "groups": [[amount("0.001")]]}])
    FakeChain.rows += [("t1", W, "tb1-a", "5"), ("t2", W, "tb1-b", "4.99"), ("t3", W, "tb1-ex", "0.1"), ("t4", "tb1-c", W, "9"),
                       ("t5", W, "tb1-note", "1"), ("t6", "tb1-old-peer", W, "9")]
    client.post("/api/v1/monitoring/run")
    client.post("/api/v1/monitoring/run")
    hits = _hits(client)
    assert {k: [r["name"] for r in v] for k, v in hits.items()} == {"t1": ["Big or exchange"], "t3": ["Big or exchange"], "t4": ["New sender"]}
    assert hits["t1"][0]["matched"] == ["outgoing", "amount at least 5"] and hits["t3"][0]["matched"] == ["other address labelled exchange"]


def test_missing_amounts_never_match_a_limit_and_assets_match_symbol_or_contract():
    def rule(*c):
        return [{"id": "1", "name": "r", "enabled": True, "groups": [list(c)]}]
    for value in (None, "", "NaN", "Infinity", "n/a"):
        for op in ("at_least", "at_most"):
            assert custom_rules.matches(rule(amount("1", op)), {"amount": value}, [], False) == []
    usdt = {"field": "asset", "value": "0xAB"}
    assert custom_rules.matches(rule(usdt), {"asset": "USDT", "contract": "0xab"}, [], False)
    assert not custom_rules.matches(rule(usdt), {"asset": "USDT", "contract": None}, [], False)


def test_saving_replaces_the_set_keeps_ids_and_is_audited():
    client, url = _start([{"name": "One", "groups": [[OUT]]}, {"name": "Two", "groups": [[IN]]}])
    first = {r["name"]: r["id"] for r in client.get(url).json()["rules"]}
    after = client.put(url, json={"rules": [{"name": " Two ", "groups": [[IN, amount("1.50")]]}]}).json()["rules"]
    assert [(r["name"], r["id"]) for r in after] == [("Two", first["Two"])] and after[0]["groups"][0][1]["value"] == "1.5"
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='monitoring.custom_rules_saved'").fetchone()[0] == 2


@pytest.mark.parametrize("rules", [
    [{"name": "x", "groups": [[OUT]]}], [{"name": "None", "groups": []}], [{"name": "Empty", "groups": [[]]}], [{"name": "Bad", "groups": [[amount("-1")]]}],
    [{"name": "Bad", "groups": [[amount("NaN")]]}], [{"name": "Bad", "groups": [[{"field": "label", "value": "nonsense"}]]}],
    [{"name": "Bad", "groups": [[{"field": "script", "value": "1"}]]}], [{"name": "Bad", "groups": [[OUT] * 7]}],
    [{"name": "Same", "groups": [[OUT]]}, {"name": "same", "groups": [[IN]]}], [{"name": f"Rule {i}", "groups": [[OUT]]} for i in range(11)]])
def test_invalid_rules_are_refused_and_change_nothing(rules):
    client, url = _start([{"name": "Keep me", "groups": [[OUT]]}])
    assert client.put(url, json={"rules": rules}).status_code == 422
    assert [r["name"] for r in client.get(url).json()["rules"]] == ["Keep me"]


def test_another_user_cannot_read_or_change_the_rules():
    client, url = _start([{"name": "Private", "groups": [[OUT]]}])
    as_user(INV2)
    assert client.get(url).status_code == 404 and client.put(url, json={"rules": []}).status_code == 404
