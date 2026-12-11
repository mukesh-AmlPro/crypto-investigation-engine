from app.intel.destinations import summarise

SEED = "seed"


def trace():
    nodes = [{"address": SEED, "hop": 0, "labels": [], "expanded": True},
             {"address": "mid", "hop": 1, "labels": [], "expanded": True},
             {"address": "binance-dep", "hop": 2, "labels": [{"label": "Binance deposit", "category": "exchange", "source": "pack"}], "expanded": False},
             {"address": "kucoin-dep", "hop": 2, "labels": [{"label": "KuCoin", "category": "exchange", "source": "pack"}], "expanded": False},
             {"address": "tc", "hop": 1, "labels": [{"label": "Tornado Cash", "category": "mixer", "source": "pack"}], "expanded": True},
             {"address": "loose", "hop": 2, "labels": [], "expanded": False}]
    edges = [{"from": SEED, "to": "mid", "amount": "10", "asset": "ETH", "hop": 1, "tx_hash": "t1"},
             {"from": SEED, "to": "tc", "amount": "2", "asset": "ETH", "hop": 1, "tx_hash": "t2"},
             {"from": "mid", "to": "binance-dep", "amount": "6", "asset": "ETH", "hop": 2, "tx_hash": "t3", "timestamp": "2"},
             {"from": "mid", "to": "binance-dep", "amount": "1.5", "asset": "ETH", "hop": 2, "tx_hash": "t4", "timestamp": "1"},
             {"from": "mid", "to": "kucoin-dep", "amount": "1", "asset": "ETH", "hop": 2, "tx_hash": "t5"},
             {"from": "mid", "to": "loose", "amount": "0.5", "asset": "ETH", "hop": 2, "tx_hash": "t6"},
             {"from": "mid", "to": "x", "amount": "bad", "asset": "ETH", "hop": 2}]
    return {"seed": SEED, "direction": "forward", "nodes": nodes, "edges": edges}


def test_groups_by_category_and_entity_with_share_of_sent():
    d = summarise(trace())
    assert d["available"] and d["seed_sent"] == [{"asset": "ETH", "amount": "12"}]
    cats = {c["category"]: c for c in d["categories"]}
    assert cats["exchange"]["received"] == [{"asset": "ETH", "amount": "8.5", "share_of_sent": 70.8}]
    assert [e["entity"] for e in cats["exchange"]["entities"]] == ["Binance deposit", "KuCoin"]
    binance = cats["exchange"]["entities"][0]
    assert binance["received"][0]["amount"] == "7.5"
    assert [x["tx_hash"] for x in binance["addresses"][0]["deposits"]] == ["t4", "t3"]
    assert cats["mixer"]["received"][0]["share_of_sent"] == 16.7
    assert d["categories"][0]["category"] == "exchange"
    assert d["unlabelled_endpoints"] == 1
    assert "Not taint-adjusted" in d["note"]


def test_backward_trace_is_not_summarised():
    t = trace()
    t["direction"] = "backward"
    assert summarise(t)["available"] is False
