"""S3.15.02 trace dead-end classifier (TEST FIXTURE trace)."""
from app.intel.dead_ends import classify


def test_each_endpoint_gets_one_reason():
    n = lambda a, hop, expanded=True, labels=(), flagged=False: {"address": a, "hop": hop, "expanded": expanded,
                                                                 "labels": [{"category": c, "label": c} for c in labels], "flagged": flagged}
    trace = {"seed": "S", "direction": "forward", "max_hops": 2,
             "nodes": [n("S", 0), n("A", 1), n("cex", 1, labels=["exchange"]), n("mix", 1, labels=["mixer"]), n("bad", 1, flagged=True),
                       n("err", 1), n("held", 1), n("part", 1), n("far", 2, expanded=False), n("cut", 1, expanded=False)],
             "edges": [{"from": "S", "to": x} for x in ("A", "cex", "mix", "bad", "err", "held", "part", "cut")] + [{"from": "A", "to": "far"}],
             "errors": [{"address": "err"}],
             "data_coverage": {"per_address": [{"address": "held", "complete_history": True, "next_page_available": False, "truncation_reasons": []},
                                               {"address": "part", "complete_history": False}]}}
    r = classify(trace)
    got = {e["address"]: e["reason"] for e in r["endpoints"]}
    assert got == {"cex": "service", "mix": "mixer", "bad": "risk_endpoint", "err": "history_unavailable", "held": "not_moved_complete",
                   "part": "not_moved_partial", "far": "hop_limit", "cut": "budget"}
    assert r["artificial_endpoints"] == 4 and "does not show where the funds finally are" in r["note"]


def test_path_evidence_lists_each_hop():
    from app.intel.dead_ends import path_evidence
    t = {"edges": [{"from": "S", "to": "A", "tx_hash": "h1", "amount": "5", "asset": "ETH", "timestamp": "2"},
                   {"from": "S", "to": "A", "tx_hash": "h0", "amount": "1", "asset": "ETH", "timestamp": "1"},
                   {"from": "A", "to": "X", "tx_hash": "h2", "amount": "4", "asset": "ETH", "timestamp": "3"}],
         "exposures": [{"address": "X", "path": ["S", "A", "X"]}]}
    path_evidence(t, max_edges_per_hop=1)
    steps = t["exposures"][0]["path_evidence"]
    assert [s["transfers"][0]["tx_hash"] for s in steps] == ["h0", "h2"] and steps[0]["more"] == 1
