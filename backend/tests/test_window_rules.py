"""Own rules with time windows, severities and a trial run (final roadmap M01-02, M02-01 to M02-05, M02-08, M02-10). TEST FIXTURE transfers; no provider calls."""
import itertools
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import custom_rules, customer_limits, monitoring
from app.intel.custom_rules import Flow
from app.intel.labels import add_label
from app.main import app
from test_monitoring import INV, W, FakeChain, alerts, as_user, watch  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401

def start_of_test():
    return datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=25)   # inside the grace for late-indexed transfers of a new watch


NOW = start_of_test()


@pytest.fixture(autouse=True)
def _clock():
    """The start is taken again for each test: a full run takes longer than what is left of the grace."""
    global NOW
    NOW = start_of_test()


def window(measure, value, hours=24, direction="any", **more):
    return custom_rules.Window(field="window", measure=measure, value=str(value), hours=hours, direction=direction, **more).model_dump()


def row(i, minutes, amount="1", other=None, direction="in", asset="BTC"):
    return {"key": f"k{i:03}", "tx_hash": f"t{i}", "at": NOW + timedelta(minutes=minutes), "amount": Decimal(amount), "counterparty": other or f"p{i}", "direction": direction,
            "asset_key": json.dumps(["native", asset, None])}


def fired(condition, rows, categories=lambda _a: set()):
    """The transfers that raise the rule when they arrive in the given order."""
    return [r["tx_hash"] for i, r in enumerate(rows) if Flow(rows[:i + 1], categories).crosses(condition, r)]


# ------------------------------------------------------------------ windows
def test_a_window_raises_once_when_it_is_crossed_and_again_after_it_fell():
    rows = [row(i, m) for i, m in enumerate((0, 10, 20, 30, 40, 24 * 60 + 41, 24 * 60 + 42, 24 * 60 + 43))]
    assert fired(window("count", 3), rows) == ["t2", "t7"]                         # 4 and 5 stay over it; a day later it starts anew
    assert fired(window("count", 3, hours=720), rows) == ["t2"]


def test_the_window_ends_exactly_after_its_hours():
    assert fired(window("count", 2, hours=1), [row(0, 0), row(1, 59)]) == ["t1"] and fired(window("count", 2, hours=1), [row(0, 0), row(1, 60)]) == []


def test_a_transfer_that_is_found_late_counts_where_it_belongs():
    late = [row(0, 0), row(1, 50), row(2, 20)]                                     # the third arrives last but happened between the others
    assert fired(window("count", 3, hours=1), late) == ["t2"]
    assert fired(window("count", 3, hours=1), [row(0, 0), row(1, 200), row(2, 20)]) == []


def test_amounts_are_added_per_asset_and_to_the_smallest_unit():
    rows = [row(0, 0, "0.5"), row(1, 1, "9", asset="USDT"), row(2, 2, "0.49999999"), row(3, 3, "0.00000001")]
    assert fired(window("total", 1, asset="btc"), rows) == ["t3"] and fired(window("total", 1, asset="BTC", direction="out"), rows) == []


def test_different_addresses_and_directions():
    rows = [row(0, 0, other="a"), row(1, 1, other="a"), row(2, 2, other="b", direction="out"), row(3, 3, other="b"), row(4, 4, other="c")]
    assert fired(window("distinct", 2, direction="in"), rows) == ["t3"] and fired(window("distinct", 3), rows) == ["t4"]


def test_a_share_needs_enough_transfers():
    mixed = lambda a: {"mixer"} if a == "m" else set()  # noqa: E731
    few = [row(0, 0, "10", other="m"), row(1, 1, other="a"), row(2, 2, other="b"), row(3, 3, other="c")]
    assert fired(window("share", 50, category="mixer"), few, mixed) == []                                       # four transfers are not enough to speak of a share
    assert fired(window("share", 50, category="mixer"), [*few, row(4, 4, other="d")], mixed) == ["t4"]
    assert fired(window("share", 80, category="mixer"), [*few, row(4, 4, other="d")], mixed) == []
    assert fired(window("top_share", 70), [*few, row(4, 4, other="d")]) == ["t4"]
    assert fired(window("top_share", 70), [row(i, i, other="m" if i else "a") for i in range(8)]) == []         # two addresses are not enough


@pytest.mark.parametrize("bad", [{"measure": "total", "value": "5"}, {"measure": "share", "value": "5"}, {"measure": "count", "value": "1.5"}, {"measure": "top_share", "value": "101"}, {"measure": "count", "value": "0"},
                                 {"measure": "count", "value": "3", "hours": 721}, {"measure": "count", "value": "3", "category": "mixer"}, {"measure": "share", "value": "5", "category": "made-up"}])
def test_an_incomplete_window_is_refused(bad):
    with pytest.raises(ValueError):
        custom_rules.Window(**{"field": "window", "hours": 24, **bad})


def test_windows_read_as_plain_words():
    assert custom_rules.describe(window("count", 5, direction="out")) == "at least 5 outgoing transfers within 1 day"
    assert custom_rules.describe(window("total", "2.50", hours=5, asset="ETH")) == "at least 2.5 ETH moved in all within 5 hours"
    assert custom_rules.describe(window("share", 30, hours=168, direction="in", category="mixer")) == "at least 30% of the incoming amount with addresses labelled mixer within 7 days"


# ------------------------------------------------------------------ every combination of two conditions in two groups
def test_the_truth_table_of_and_and_or():
    conditions = [{"field": "amount", "op": "at_least", "value": "5"}, {"field": "asset", "value": "BTC"}, {"field": "direction", "value": "out"}, {"field": "new_counterparty", "value": True}]
    rule = [{"id": "r", "name": "r", "enabled": True, "severity": "high", "groups": [conditions[:2], conditions[2:]]}]
    for a, b, c, d in itertools.product((True, False), repeat=4):
        transfer = {"amount": "5" if a else "4.99999999", "asset": "BTC" if b else "ETH", "direction": "out" if c else "in"}
        assert bool(custom_rules.matches(rule, transfer, [], d)) is ((a and b) or (c and d)), (a, b, c, d)


@pytest.mark.parametrize("asset,limit,unit", [("BTC", "1", "0.00000001"), ("USDT", "2500.5", "0.000001"), ("ETH", "3", "0.000000000000000001")])
def test_a_limit_is_exact_to_one_base_unit(asset, limit, unit):
    at_limit, one = Decimal(limit), Decimal(unit)
    rule = [{"id": "r", "name": "r", "enabled": True, "groups": [[{"field": "amount", "op": "at_least", "value": limit}]]}]
    line = customer_limits.amount_line([{"field": customer_limits.AMOUNT, "value": limit}], {"asset": asset})
    for amount, hit in ((at_limit - one, False), (at_limit, True), (at_limit + one, True)):
        assert bool(custom_rules.matches(rule, {"amount": format(amount, "f")}, [], False)) is hit and (amount >= Decimal(line["value"])) is hit


# ------------------------------------------------------------------ in the running check
def start(rules):
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    url = f"/api/v1/monitoring/watches/{wid}/custom-rules"
    saved = client.put(url, json={"rules": rules})
    assert saved.status_code == 200, saved.text
    client.post("/api/v1/monitoring/run")
    return client, url


def feed(client, *rows):
    for tx, sender, receiver, amount, minutes in rows:
        FakeChain.rows.append((tx, sender, receiver, amount))
        FakeChain.stamps[tx] = (NOW + timedelta(minutes=minutes)).isoformat()
    client.post("/api/v1/monitoring/run")


def hits(client):
    return sorted((a["tx_hash"], a["severity"], [r["name"] for r in a["details"]["rules"]]) for a in alerts(client, limit=100) if a["alert_type"] == "custom_rule")


def test_a_window_goes_over_several_checks_and_sets_the_severity():
    client, url = start([{"name": "Three in a day", "severity": "high", "groups": [[window("count", 3, direction="in")]]}, {"name": "Any incoming", "groups": [[{"field": "direction", "value": "in"}]]}])
    feed(client, ("a1", "tb1-x", W, "1", 0), ("a2", "tb1-y", W, "1", 5))
    assert hits(client) == [("a1", "medium", ["Any incoming"]), ("a2", "medium", ["Any incoming"])]
    feed(client, ("a3", "tb1-z", W, "1", 10), ("a4", "tb1-z", W, "1", 11))
    assert hits(client)[2:] == [("a3", "high", ["Three in a day", "Any incoming"]), ("a4", "medium", ["Any incoming"])]
    by = {a["tx_hash"]: a["id"] for a in alerts(client, limit=100) if a["alert_type"] == "custom_rule"}
    again = {tx: client.get(f"/api/v1/monitoring/alerts/{i}/record").json()["decision_repeated"] for tx, i in by.items()}
    assert again["a4"]["same"] is True and again["a3"]["same"] is None and "earlier transfers" in again["a3"]["reason"]


def test_a_trial_run_counts_without_saving():
    client, url = start([])
    with connect() as db:
        add_label(db, network="bitcoin", address="tb1-mix", label="Test", category="mixer", classification="PUBLICLY REPORTED", source="TEST FIXTURE")
    feed(client, ("a1", "tb1-mix", W, "6", 0), *((f"b{i}", f"tb1-{i}", W, "1", i) for i in range(1, 5)))
    rules = [{"name": "Mixer share", "groups": [[window("share", 50, hours=168, direction="in", category="mixer")]]}, {"name": "New senders", "enabled": False, "groups": [[{"field": "new_counterparty", "value": True}]]},
             {"name": "From the mixer", "groups": [[{"field": "label", "value": "mixer"}]]}]
    p = client.post(url + "/preview", json={"rules": rules}).json()
    assert (p["transfers"], p["alerts"]) == (5, 2) and {r["name"]: r["transactions"] for r in p["rules"]} == {"Mixer share": ["b4"], "New senders": [], "From the mixer": ["a1"]}
    assert client.get(url).json()["rules"] == [] and hits(client) == [] and "Nothing" not in p["note"]
    assert client.post(url + "/preview", json={"rules": [{"name": "x", "groups": [[OUT]]}]}).status_code == 422


OUT = {"field": "direction", "value": "out"}


@pytest.mark.parametrize("network,address", [("bitcoin", "1BoatSLRHtKNngkdXEeobR76b53LETtpyX"), ("ethereum", "0x" + "g" * 40), ("tron", "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6u"), ("solana", "0OIl"), ("xrp-ledger", "rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTx"),
                                             ("made-up-chain", "0x" + "a" * 40)])
def test_a_wrong_address_is_never_watched(monkeypatch, network, address):
    from app.chains.validation import validate
    monkeypatch.setattr("app.intel.workspace.validate", validate)
    as_user(INV)
    client = TestClient(app)
    answer = client.post("/api/v1/workspace/watchlist", json={"network": network, "address": address, "kind": "watch"})
    assert answer.status_code in (404, 422), answer.text
    with connect() as db:
        monitoring.ensure_schema(db)
        assert db.execute("SELECT COUNT(*) FROM watchlist WHERE address=?", (address,)).fetchone()[0] == 0
