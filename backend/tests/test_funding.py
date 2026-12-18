"""S3.22 first funder and exchange endpoint confidence (TEST FIXTURE transfers and labels)."""
from app.intel.funding import endpoint_confidence, exchange_endpoints, first_funder

A = "me"


def _t(d, cp, ts, h):
    return {"direction": d, "from_address": cp if d == "in" else A, "to_address": A if d == "in" else cp, "timestamp": ts,
            "tx_hash": h, "amount": "1", "asset": "ETH"}


ITEMS = [_t("in", "late", "2026-05-01T00:00:00Z", "h2"), _t("in", "early", "2026-01-01T00:00:00Z", "h1"),
         _t("out", "cex", "2026-06-01T00:00:00Z", "h3"), _t("out", "cex", "2026-06-02T00:00:00Z", "h4")]


def test_first_funder_scope_and_sanctions():
    f = first_funder(ITEMS, A, False, {}, {"early": {"classification": "Potential match"}})
    assert f["address"] == "early" and f["tx_hash"] == "h1" and f["sanctions_match"] and "not fully read" in f["scope"]
    assert first_funder(ITEMS, A, True, {}, {})["scope"].startswith("first funder (full")
    assert first_funder([_t("out", "x", "2026-01-01T00:00:00Z", "h")], A, True, {}, {}) is None


def test_exchange_endpoint_confidence():
    labels = {"cex": [{"category": "exchange", "label": "TEST FIXTURE Exchange hot wallet", "source": "s1", "confidence": "low",
                       "classification": "COMMUNITY LABEL"}]}
    e = exchange_endpoints(ITEMS, A, labels)
    assert e == [{"address": "cex", "exchange": ["TEST FIXTURE Exchange hot wallet"], "deposits_from_wallet": 2, "withdrawals_to_wallet": 0,
                  "assets": ["ETH"], "confidence": "low", "basis": "one low-confidence or unverified source"}]
    assert endpoint_confidence(labels["cex"] + [{"category": "exchange", "source": "s2"}])[0] == "high"
    assert endpoint_confidence([{"category": "exchange", "source": "s", "confidence": "medium"}])[0] == "medium"


def test_destination_priority_explains_points():
    from app.intel.funding import destination_priority
    items = ITEMS + [_t("out", "anon", "2026-03-01T00:00:00Z", "h5"), _t("out", "mix", "2026-02-01T00:00:00Z", "h6")]
    r = destination_priority(items, A, {"cex": [{"category": "exchange", "source": "s"}], "mix": [{"category": "mixer"}]}, {})
    order = [d["address"] for d in r["destinations"]]
    assert order[0] == "cex" and set(order) == {"cex", "anon", "mix"} and r["of"] == 3
    cex = r["destinations"][0]
    assert cex["points"] == 20 + 20 + 10 and any("exchange endpoint" in x for x in cex["reasons"])
    mix = next(d for d in r["destinations"] if d["address"] == "mix")
    assert any("high-risk label: mixer" in x for x in mix["reasons"]) and "not a risk score" in r["note"]
    assert destination_priority(ITEMS[:2], A, {}, {})["destinations"] == []
