"""S6.14.08 several watched wallets using one address. TEST FIXTURE transfers; no provider calls."""
from datetime import datetime, timedelta, timezone

import pytest

from app.db import connect
from app.intel import monitor_behaviour as b, monitoring
from app.intel.labels import add_label
from test_monitoring import INV, INV2
from test_monitoring import setup as monitoring_setup  # noqa: F401

# Noon of yesterday (UTC): every transfer below is at most 30 hours earlier and the checks that say "same day" stay on one
# calendar day whatever time the suite runs (it failed between 00:00 and about 01:00 UTC when NOW was the real time).
NOW = (datetime.now(timezone.utc) - timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0)


@pytest.fixture(autouse=True)
def plain_addresses(monkeypatch):
    monkeypatch.setattr("app.intel.labels.norm", lambda n, a: a)


def _watches(*names, owner=INV):
    with connect() as db:
        monitoring.ensure_schema(db)
        b.ensure_schema(db)
        for n in names:
            db.execute("INSERT INTO watchlist (id,tenant_id,owner_user_id,network,address,created_at) VALUES (?,'default',?,'bitcoin',?,'2026')", (n, owner["id"], "tb1-" + n))


def _send(name, to, hours_ago=0.0, direction="out", tx=None, amount="1"):
    """One check of one wallet that found one new transfer."""
    own, stamp = "tb1-" + name, (NOW - timedelta(hours=hours_ago)).isoformat()
    t = {"tx_hash": tx or f"{name}-{to}-{hours_ago}-{direction}", "direction": direction, "kind": "native", "asset": "BTC", "amount": amount, "timestamp": stamp,
         "from_address": own if direction == "out" else to, "to_address": to if direction == "out" else own}
    with connect() as db:
        b.analyse(db, db.execute("SELECT * FROM watchlist WHERE id=?", (name,)).fetchone(), [(t, {})], None, None, now=NOW)


def _found():
    with connect() as db:
        return [dict(r) for r in db.execute("SELECT * FROM monitor_alerts WHERE alert_type='coordinated_wallets'")]


def test_three_wallets_paying_one_address_raise_one_alert():
    import json
    _watches("w1", "w2", "w3", "w4")
    _send("w1", "tb1-hub", 20)
    _send("w2", "tb1-hub", 10)
    assert _found() == []
    _send("w3", "tb1-hub", 1)
    _send("w4", "tb1-hub", 0.5)                                            # same group, same day: no second alert
    [a] = _found()
    d = json.loads(a["details_json"])
    assert (a["severity"], d["wallet_count"], d["counterparty"], d["wallets"]) == ("medium", 3, "tb1-hub", ["tb1-w1", "tb1-w2", "tb1-w3"])
    assert "not evidence" in d["note"]


def test_time_direction_and_repeats_do_not_add_up():
    _watches("w1", "w2", "w3")
    _send("w1", "tb1-hub", 30)                                             # outside any 24-hour window with the last one
    _send("w2", "tb1-hub", 10)
    _send("w2", "tb1-hub", 9)                                              # the same wallet twice
    _send("w3", "tb1-hub", 8, direction="in")                              # the other direction
    _send("w3", "tb1-hub", 1)
    assert _found() == []


def test_late_arriving_older_transfers_can_complete_a_group():
    _watches("w1", "w2", "w3")
    _send("w1", "tb1-hub", 1)
    _send("w2", "tb1-hub", 12)
    _send("w3", "tb1-hub", 23)
    assert len(_found()) == 1


def test_services_own_wallets_other_people_and_spoofed_transfers_are_left_out():
    _watches("w1", "w2", "w3", "w4")
    _watches("x1", "x2", owner=INV2)
    with connect() as db:
        add_label(db, network="bitcoin", address="tb1-ex", label="Exchange", category="exchange", classification="PUBLICLY REPORTED", source="TEST FIXTURE")
    for w in ("w1", "w2", "w3"):
        _send(w, "tb1-ex")
        _send(w, "tb1-w4", tx="own-" + w)
        _send(w, "tb1-zero", amount="0", tx="zero-" + w)
    for w in ("w1", "x1", "x2"):
        _send(w, "tb1-mixed-owners", tx="mix-" + w)
    assert _found() == []
