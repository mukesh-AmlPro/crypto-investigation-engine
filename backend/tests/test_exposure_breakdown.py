"""S7.16 direct exposure percentages on a synthetic TEST FIXTURE sample."""
from app.intel.exposure_breakdown import breakdown, category

A = "me"


def _t(d, cp, amt, asset="USDT"):
    return {"direction": d, "amount": str(amt), "asset": asset, "timestamp": "2026-03-01T00:00:00Z",
            "from_address": cp if d == "in" else A, "to_address": A if d == "in" else cp}


def test_each_transfer_counted_once_with_denominators():
    items = [_t("in", "mix", 30), _t("in", "cex", 50), _t("in", "anon", 20), _t("out", "sdn", 10), _t("out", "anon", 30), _t("in", "anon", 1, "ETH")]
    labels = {"mix": [{"category": "mixer"}, {"category": "exchange"}], "cex": [{"category": "exchange"}]}
    screens = {"sdn": {"classification": "Confirmed sanctions address match"}}
    b = breakdown(items, A, labels, screens)
    src = b["source_of_funds"]["USDT"]
    assert src["total"] == 100 and src["by_category"]["mixer"]["share_pct"] == 30  # exchange label does not dilute the mixer
    assert src["by_category"]["service"]["share_pct"] == 50 and src["unknown_share_pct"] == 20
    assert sum(c["share_pct"] for c in src["by_category"].values()) == 100
    use = b["use_of_funds"]["USDT"]
    assert use["by_category"]["sanctioned"]["share_pct"] == 25 and use["unknown_share_pct"] == 75
    assert b["source_of_funds"]["ETH"]["total"] == 1 and b["exchange_reduces_risk"] is False


def test_category_priority():
    assert category([{"category": "exchange"}], "Potential match") == "sanctioned"
    assert category([{"category": "gambling"}, {"category": "ransomware"}], None) == "ransomware"
    assert category([{"category": "note"}], None) == "other-labelled" and category([], None) == "unknown"


def test_time_windows_exclude_old_and_undated():
    from datetime import datetime, timezone
    now = datetime(2026, 12, 18, tzinfo=timezone.utc)
    items = [{**_t("in", "mix", 40), "timestamp": "2026-12-10T00:00:00Z"}, {**_t("in", "anon", 60), "timestamp": "2026-12-01T00:00:00Z"},
             {**_t("in", "mix", 100), "timestamp": "2026-03-01T00:00:00Z"}, {**_t("in", "anon", 5), "timestamp": None}]
    w = {x["days"]: x for x in breakdown(items, A, {"mix": [{"category": "mixer"}]}, {}, now=now)["windows"]}
    assert w[30]["by_direction_asset"][0] == {"direction": "in", "asset": "USDT", "transfers": 2, "total": 100.0,
                                              "sanctioned_or_high_risk_pct": 40.0, "unknown_pct": 60.0}
    assert w[365]["by_direction_asset"][0]["sanctioned_or_high_risk_pct"] == 70.0 and w[30]["undated_transfers_excluded"] == 1
    assert w[90]["by_direction_asset"][0]["transfers"] == 2


def test_sub_entity_shares_within_a_category():
    items = [_t("out", "b1", 60), _t("out", "b2", 30), _t("out", "o1", 10)]
    labels = {"b1": [{"category": "exchange", "entity": "TEST FIXTURE ExA"}], "b2": [{"category": "exchange", "entity": "TEST FIXTURE ExA"}],
              "o1": [{"category": "exchange", "label": "TEST FIXTURE ExB hot wallet"}]}
    svc = breakdown(items, A, labels, {})["use_of_funds"]["USDT"]["by_category"]["service"]
    assert list(svc["by_entity"]) == ["TEST FIXTURE ExA", "TEST FIXTURE ExB hot wallet"]
    assert svc["by_entity"]["TEST FIXTURE ExA"]["share_pct"] == 90.0


def _reading(inn, out):  # S7.16.06; each side is a list of (counterparty, amount)
    from app.intel.exposure_breakdown import breakdown
    labels = {"BAD": [{"category": "scam"}], "OK": [{"category": "exchange"}]}
    items = [{"direction": "in", "from_address": c, "to_address": "me", "amount": a, "asset": "X"} for c, a in inn]
    items += [{"direction": "out", "from_address": "me", "to_address": c, "amount": a, "asset": "X"} for c, a in out]
    rows = breakdown(items, "me", labels, {})["in_out_comparison"]
    return (rows[0]["gap_points"], rows[0]["reading"]) if rows else None


def test_incoming_and_outgoing_are_compared_only_when_the_data_allows_it():
    ok, bad = [("OK", 1)] * 10, [("BAD", 1)] * 5 + [("OK", 1)] * 5
    assert _reading(ok, bad) == (50.0, "higher on the outgoing side")
    assert _reading(bad, ok) == (-50.0, "higher on the incoming side")
    assert _reading(bad, bad) == (0.0, "similar on both sides")
    assert _reading(ok, [("BAD", 1)] * 4) == (100.0, "too few transfers to compare")
    assert _reading([("who", 1)] * 6 + [("OK", 1)] * 4, bad) == (50.0, "not conclusive: most value on one or both sides is unlabelled")
    assert _reading(ok, []) == (None, "only incoming transfers were sampled")
    assert _reading([], ok) == (None, "only outgoing transfers were sampled")
    assert _reading([("OK", 0)] * 6, bad) == (None, "no value to compare")
    assert _reading([], []) is None
