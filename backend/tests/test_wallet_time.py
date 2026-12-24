"""S3.18.01, S7.15.09: relationships over time and a wallet against its own past. TEST FIXTURE transfers."""
from datetime import datetime, timedelta, timezone

from app.intel.wallet_time import view

T0 = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)


def tx(day, other, direction="in", amount="1", asset="BTC", **extra):
    return {"timestamp": (T0 + timedelta(days=day)).isoformat(), "direction": direction, "amount": amount, "asset": asset,
            "from_address": other if direction == "in" else "me", "to_address": "me" if direction == "in" else other, "tx_hash": f"{day}{other}", **extra}


def phases(v):
    return {r["address"]: r["phase"] for r in v["relationships"]["items"]}


def test_phases_count_from_the_newest_transfer():
    v = view([tx(0, "old"), tx(20, "old", "out"), tx(5, "always"), tx(95, "always"), tx(80, "fresh"), tx(90, "fresh"), tx(50, "once"), tx(100, "last")], "me", True)
    assert phases(v) == {"old": "ended", "always": "current", "fresh": "new", "once": "single contact", "last": "single contact"}
    old = next(r for r in v["relationships"]["items"] if r["address"] == "old")
    assert (old["started_with"], old["in_count"], old["out_count"], old["days"], old["longest_pause_days"]) == ("received", 1, 1, 20, 20)
    assert v["relationships"]["warning"] is None and "earlier or later" in view([tx(0, "a")], "me", False)["relationships"]["warning"]


def test_a_short_history_has_no_new_contacts():
    v = view([tx(d / 10, "a") for d in range(30)], "me", False)
    assert phases(v) == {"a": "current"} and not v["baseline"]["available"] and "Read: 30 and 0" in v["baseline"]["reason"]


def test_spam_undated_and_failed_rows_are_left_out():
    v = view([tx(1, "a"), tx(2, "spam", flags=["advert_token"]), {**tx(3, "x"), "timestamp": None}, {**tx(4, "y"), "direction": "failed"}, tx(5, "coinbase")], "me", True)
    assert phases(v) == {"a": "single contact"} and v["transfers"] == 2
    assert view([], "me", True)["available"] is False


def test_clear_changes_are_named_and_steady_wallets_have_none():
    steady = [tx(d, f"p{d % 4}") for d in range(0, 60)]
    v = view(steady, "me", True)["baseline"]
    assert v["available"] and v["changes"] == [] and v["now"]["new_address_share"] == 0
    burst = steady[:30] + [tx(30 + d / 8, f"new{d}", "out", "50") for d in range(1, 240)]
    changes = {c["what"]: c for c in view(burst, "me", True)["baseline"]["changes"]}
    assert changes["transfers a day"]["direction"] == "higher" and changes["addresses not seen before"]["now"] == "100%"
    amount = changes["usual (median) amount"]
    assert (amount["before"], amount["now"], amount["unit"], amount["times"]) == ("1", "50", "BTC", "50.0")


def test_same_symbol_of_two_contracts_is_not_compared():
    rows = [tx(d, "a", contract="0xA" if d < 30 else "0xB", amount="1" if d < 30 else "900", asset="USDT") for d in range(60)]
    assert not [c for c in view(rows, "me", True)["baseline"]["changes"] if "amount" in c["what"]]
    assert view([tx(d, "a", amount="nan") for d in range(60)], "me", True)["baseline"]["available"]
