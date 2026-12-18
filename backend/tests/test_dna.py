"""S7.15 behavioural profile of a synthetic TEST FIXTURE sample."""
from app.intel.dna import profile

A = "me"


def _t(h, d, amt, ts, cp):
    return {"tx_hash": h, "direction": d, "amount": str(amt), "asset": "USDT", "timestamp": ts,
            "from_address": cp if d == "in" else A, "to_address": A if d == "in" else cp}


def test_profile_describes_concentration_velocity_and_holding():
    rows = []
    for i in range(5):
        rows.append(_t(f"i{i}", "in", 100, f"2026-03-0{i+1}T02:00:00Z", "payer"))
        rows.append(_t(f"o{i}", "out", 99, f"2026-03-0{i+1}T02:20:00Z", "exit"))
    p = profile(rows, A)
    assert p["counterparties"] == 2 and p["counterparty_hhi"] == 0.5 and p["top3_counterparty_share"] == 1.0
    assert p["median_hours_before_next_out"] == 0.33 and p["night_share_utc_00_06"] == 1.0
    assert p["flow_by_asset"]["USDT"] == {"in": 500.0, "out": 495.0}
    assert any("within an hour" in o for o in p["observations"]) and "not a risk score" in p["note"]
    assert profile(rows[:2], A)["status"].startswith("not enough")
