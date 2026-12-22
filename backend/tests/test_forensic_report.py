"""Forensic evidence report. Every address, hash and amount here is a synthetic TEST FIXTURE."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app import entitlements, report_signing
from app.auth import get_current_user
from app.chains.base import SourceUnavailable
from app.db import connect
from app.intel import forensic_report as fr
from app.intel import routes
from app.main import app

SEED = "SEED"


def edge(tx, a, b, amount="1", hour=1, asset="ETH", contract=None, block=None, **extra):
    stamp = None if hour is None else f"2026-01-01T{hour:02d}:00:00+00:00"
    return {"tx_hash": tx, "from": a, "to": b, "amount": amount, "asset": asset, "contract": contract, "timestamp": stamp,
            "block": block, "status": "success", "source": "FIXTURE", "retrieved_at": "2026-01-02T00:00:00+00:00", **extra}


def traced(edges, flagged=(), hops=2, expanded=(), dataset=True):
    return {"network": "ethereum", "seed": SEED, "max_hops": hops, "edges": edges,
            "nodes": [{"address": SEED, "expanded": True}] + [{"address": a, "expanded": True} for a in expanded],
            "exposures": [{"address": a, "sanctions": "Confirmed sanctions address match", "labels": [], "exposure": "x"} for a in flagged],
            "summary": {"sanctions_dataset": dataset, "truncated": False, "addresses": 3, "transfers": len(edges)},
            "data_coverage": {"status": "COMPLETE", "failed_histories": 0, "unique_sources": []}}


def paths(edges, flagged=("BAD",), **kw):
    t = traced(edges, flagged, **kw)
    return fr.exposure_paths(t, fr.usable_edges(t))


def test_indirect_source_is_bounded_by_the_smallest_leg_and_cites_every_transaction():
    r = paths([edge("t1", "BAD", "MID", "10", 1), edge("t2", "MID", SEED, "4", 2), edge("t3", "OTHER", SEED, "6", 3)])
    assert r["use_of_funds"] == []
    row = r["source_of_funds"][0]
    assert row["address"] == "BAD" and row["nearest_hop"] == 2
    assert row["amounts"] == [{"asset": "ETH", "contract": None, "at_most": "4", "sampled_total": "10", "at_most_pct": "40"}]
    assert row["paths"][0]["path"] == ["BAD", "MID", SEED]
    assert [leg["transfers"][0]["tx_hash"] for leg in row["paths"][0]["legs"]] == ["t1", "t2"]


def test_all_contributing_paths_are_listed_and_the_sum_never_exceeds_what_arrived():
    r = paths([edge("a", "BAD", SEED, "3", 5), edge("b", "BAD", "M", "9", 1), edge("c", "M", SEED, "2", 2)])
    row = r["source_of_funds"][0]
    assert [p["path"] for p in row["paths"]] == [["BAD", SEED], ["BAD", "M", SEED]]
    assert row["amounts"][0]["at_most"] == "5" == row["amounts"][0]["sampled_total"]


def test_impossible_time_order_gives_no_amount():
    row = paths([edge("late", "BAD", "M", "9", 9), edge("early", "M", SEED, "2", 2)])["source_of_funds"][0]
    assert row["paths"][0]["status"] == "TIME_ORDER_CONTRADICTED" and row["amounts"] == []


def test_only_transfers_in_a_possible_order_are_counted():
    row = paths([edge("b1", "BAD", "M", "1", 3), edge("x", "M", SEED, "50", 1), edge("y", "M", SEED, "7", 4),
                 edge("b2", "BAD", "M", "90", 8)])["source_of_funds"][0]
    assert row["amounts"][0]["at_most"] == "1"
    assert [[t["tx_hash"] for t in leg["transfers"]] for leg in row["paths"][0]["legs"]] == [["b1"], ["y"]]


def test_same_symbol_from_another_contract_is_not_the_same_asset():
    row = paths([edge("a", "BAD", "M", "5", 1, "USDT", "0xreal"), edge("b", "M", SEED, "5", 2, "USDT", "0xfake")])["source_of_funds"][0]
    assert row["paths"][0]["status"] == "ASSET_CHANGED" and row["amounts"] == []


def test_undated_transfers_are_kept_and_marked():
    row = paths([edge("a", "BAD", "M", "5", None), edge("b", "M", SEED, "3", 2)])["source_of_funds"][0]
    assert row["amounts"][0]["at_most"] == "3" and row["paths"][0]["time_order_unverified"] is True


def test_forward_path_and_unusable_records():
    r = paths([edge("ok", SEED, "BAD", "2"), edge("spam", "BAD", SEED, "2", flags=["zero_value"]),
               edge("fail", "BAD", SEED, "2") | {"status": "failed"}, edge(None, "BAD", SEED, "2"),
               edge("wait", "BAD", SEED, "2") | {"status": "pending"}])
    assert r["source_of_funds"] == [] and r["use_of_funds"][0]["paths"][0]["path"] == [SEED, "BAD"]


def test_dense_graph_stops_at_a_reported_limit():
    names = [f"N{i}" for i in range(60)]
    dense = [edge(f"{a}{b}", a, b) for a in names for b in names if a != b] + [edge(f"s{a}", a, SEED) for a in names]
    r = paths(dense + [edge("z", "BAD", a) for a in names], hops=3)
    assert r["paths_truncated"] is True and len(r["source_of_funds"][0]["paths"]) <= fr.MAX_PATHS


def test_narrative_is_dated_cited_and_bounded():
    t = traced([edge("t2", "MID", SEED, "4", 2), edge("t1", "BAD", "MID", "10", 1), edge("t3", SEED, "OUT", "1", None)], ("BAD",))
    edges = fr.usable_edges(t)
    steps = fr.narrative(t, edges, fr.exposure_paths(t, edges))
    assert [s["tx_hash"] for s in steps] == ["t1", "t2", "t3"]
    assert all(s["tx_hash"] for s in steps) and steps[2]["text"].startswith("Time unavailable")
    many = traced([edge(f"m{i}", f"A{i}", SEED, "1", 1, f"T{i}") for i in range(80)])
    assert len(fr.narrative(many, many["edges"], fr.exposure_paths(many, many["edges"]))) <= fr.MAX_NARRATIVE


def test_deviation_compares_only_the_seed_in_time_order(monkeypatch):
    monkeypatch.setattr(fr, "get_adapter", lambda _n: Blocks())
    early = [edge(f"a{i}", SEED, "A", hour=1) for i in range(5)]
    late = [edge(f"b{i}", "B", SEED, hour=2, asset="BTC") for i in range(5)]
    rows = late + [edge("other", "B", "A")] + early
    d = asyncio.run(fr.build(traced(rows)))["behaviour_deviation"]
    assert d["score"] == 100 and d["earlier"] == d["later"] == 5
    assert d["components"] == {"counterparties": 100, "asset_mix": 100, "direction": 100}
    assert fr.behaviour_deviation(SEED, rows[::-1]) == d
    stable = early + [edge(f"s{i}", SEED, "A", hour=2) for i in range(5)]
    assert fr.behaviour_deviation(SEED, stable)["score"] == 0
    stable[-1]["contract"] = "different"
    assert fr.behaviour_deviation(SEED, stable)["score"] == 7


@pytest.mark.parametrize("change", [{"timestamp": None}, {"asset": None}, {"status": "failed"}, {"timestamp": "bad"}])
def test_deviation_needs_two_distinct_usable_windows(change):
    rows = [edge(str(i), SEED, "A") for i in range(10)]
    assert fr.behaviour_deviation(SEED, rows)["score"] is None
    for row in rows[5:]:
        row["timestamp"] = "2026-01-02T00:00:00Z"
    rows[-1].update(change)
    d = fr.behaviour_deviation(SEED, fr.usable_edges(traced(rows)))
    assert d["status"] == "INSUFFICIENT_DATA" and d["score"] is None


def test_behaviour_similarity_explains_its_score_and_needs_enough_data():
    twin = [edge("f1", "FUND", SEED, "1", 0), edge("f2", "FUND", "TWIN", "1", 0)]
    twin += [edge(f"{w}{i}", w, f"C{i}", "1", 3) for w in (SEED, "TWIN") for i in range(5)]
    t = traced(twin, expanded=("TWIN", "QUIET"))
    r = fr.behaviour_similarity(t, twin)
    assert r["status"] == "COMPARED" and [w["address"] for w in r["wallets"]] == ["TWIN"]
    assert r["wallets"][0]["score"] == 100 and r["wallets"][0]["common_first_funder_in_sample"] == "FUND"
    assert "does not establish common control" in " ".join(r["note"].split())
    assert fr.behaviour_similarity(traced(twin[:3], expanded=("TWIN",)), twin[:3])["status"] == "INSUFFICIENT_DATA"


class Blocks:
    async def block(self, height):
        if height == 7:
            raise SourceUnavailable("down")
        return {"height": height, "block_hash": "0x" + "a" * 64, "previous_hash": None, "source": "FIXTURE",
                "timestamp": "2026-01-01T01:00:00+00:00", "retrieved_at": "2026-01-02T00:00:00+00:00"}


def test_block_anchors_report_mismatch_failure_and_limit(monkeypatch):
    monkeypatch.setattr(fr, "get_adapter", lambda _n: Blocks())
    step = lambda n, hour=1: {"tx_hash": f"t{n}", "block": n, "timestamp": f"2026-01-01T{hour:02d}:00:00+00:00", "selected_because": "x"}  # noqa: E731
    r = asyncio.run(fr.block_anchors("ethereum", [step(1), step(2, 5), step(7), step(8), step(9), step(10), {**step(1), "block": None}]))
    assert {a["height"]: a["time_matches_transfer"] for a in r["anchors"]} == {1: True, 2: False, 8: True, 9: True}
    assert [f["height"] for f in r["failed"]] == [7] and r["blocks_not_read"] == 1


def test_conclusion_never_claims_safety(monkeypatch):
    monkeypatch.setattr(fr, "get_adapter", lambda _n: Blocks())
    assert "does not show the wallet is safe" in asyncio.run(fr.build(traced([edge("a", "X", SEED)])))["conclusion"]
    assert "unknown" in asyncio.run(fr.build(traced([edge("a", "X", SEED)], dataset=False)))["conclusion"]


@pytest.fixture()
def client(monkeypatch):
    entitlements.initialize_entitlements()
    user = {"id": "fr-1", "email": "fr@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True}
    app.dependency_overrides[get_current_user] = lambda: user
    monkeypatch.setattr(fr, "get_adapter", lambda _n: Blocks())
    outcomes = []
    monkeypatch.setattr(routes, "reserve_search", lambda _u, metric: metric)
    monkeypatch.setattr(routes, "finish_search", lambda _r, ok: outcomes.append(ok))
    yield TestClient(app), outcomes, user
    app.dependency_overrides.pop(get_current_user, None)


def test_endpoint_signs_a_report_that_survives_a_json_round_trip(client, monkeypatch):
    c, outcomes, _ = client

    async def fake(network, seed, **kw):
        assert kw["direction"] == "both" and kw["tenant_id"] == "default"
        return traced([edge("t1", "BAD", SEED, "4", block=1)], ("BAD",))
    monkeypatch.setattr(routes, "run_trace", fake)
    r = c.post("/api/v1/intel/forensic-report", json={"network": "ethereum", "seed": SEED})
    assert r.status_code == 200, r.text
    assert outcomes == [True]
    report = json.loads(r.text)
    public = "/api/v1/public/report-verify-document"
    checked = c.post(public, content=json.dumps(report, indent=2), headers={"Content-Type": "application/json"}).json()
    assert checked["content_matches"] is True
    assert checked["verdict"] == ("authentic" if report["signature"]["status"] == "signed" else "unsigned_consistent"), checked
    report["narrative"][0]["text"] = "changed"
    assert c.post(public, json=report).json()["verdict"] == "altered"
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='forensic_report.created'").fetchone()[0] >= 1


def test_endpoint_refuses_free_plan_bad_bounds_and_empty_reads(client, monkeypatch):
    c, outcomes, user = client

    async def failed(*_a, **_k):
        return traced([]) | {"data_coverage": {"status": "ERROR"}}
    monkeypatch.setattr(routes, "run_trace", failed)
    body = {"network": "ethereum", "seed": SEED}
    assert c.post("/api/v1/intel/forensic-report", json={**body, "max_hops": 4}).status_code == 422
    assert c.post("/api/v1/intel/forensic-report", json=body).status_code == 502 and outcomes == [False]
    monkeypatch.delenv("AMLPRO_TEST_ALLOW_FREE_DOWNLOADS", raising=False)
    user["role"] = "investigator"
    assert c.post("/api/v1/intel/forensic-report", json=body).status_code == 402 and outcomes == [False]


def test_labelled_wallets_do_not_block_the_first_signature(client, monkeypatch):
    """Production failure on 2026-12-23: recording label use held the write lock while the signing key was created."""
    from app.intel.labels import add_label, labels_for
    c, outcomes, _ = client
    with connect() as db:
        report_signing._ensure_key_table(db)
        db.execute("DELETE FROM report_signing_keys")
        add_label(db, network="ethereum", address="BAD", label="Fixture", category="scam", classification="PUBLICLY REPORTED",
                  source="TEST FIXTURE", source_url="https://example.test", created_by="test", tenant_id="default")
        labels = labels_for(db, "ethereum", ["BAD"], "default")["BAD"]
    assert labels

    async def fake(*_a, **_k):
        t = traced([edge("t1", "BAD", SEED, "4", block=1)], ("BAD",))
        t["nodes"].append({"address": "BAD", "expanded": True, "labels": labels})
        return t
    monkeypatch.setattr(routes, "run_trace", fake)
    r = c.post("/api/v1/intel/forensic-report", json={"network": "ethereum", "seed": SEED})
    assert r.status_code == 200, r.text
    assert outcomes == [True]
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM label_consumer_usage WHERE surface='trace' AND user_id='fr-1'").fetchone()[0] == 1


def _hex(n):
    return "0x" + f"{n:040x}".replace("0", "a")


def _checksum(address):
    from app.chains.abi import keccak256
    digest = keccak256(address[2:].encode("ascii")).hex()
    return "0x" + "".join(ch.upper() if ch.isalpha() and int(digest[i], 16) >= 8 else ch for i, ch in enumerate(address[2:]))


@pytest.fixture()
def mixed_case(monkeypatch):
    """A provider that answers in checksum case, as Blockscout does. The seed is entered in checksum case too."""
    from app.chains.base import transfer
    from app.chains.evm import EVMChain
    from app.intel import trace as tr
    wallet, middle, bad = _hex(0x111), _hex(0x222), _hex(0x333)
    moves = [("0x1", bad, middle, "9", 1), ("0x2", middle, wallet, "4", 2)]

    class Mixed(EVMChain):
        async def history(self, address, limit=50, cursor=None):
            rows = [transfer("ethereum", h, from_address=_checksum(a), to_address=_checksum(b), amount=v, asset="ETH", block=n,
                             timestamp=f"2026-01-01T0{n}:00:00+00:00", status="success", source="FIXTURE", address=address)
                    for h, a, b, v, n in moves if address.lower() in (a, b)]
            return self.history_result(address, rows, complete=True)
    monkeypatch.setattr(tr, "get_adapter", lambda _n: Mixed("ethereum"))
    monkeypatch.setattr(fr, "get_adapter", lambda _n: Blocks())
    return tr.trace, wallet, middle, bad


def test_checksum_and_lower_case_are_one_wallet_in_trace_paths_and_reports(mixed_case):
    """Production finding on 2026-12-23: 583 transfers were read but none were linked to the wallet."""
    from app.intel.labels import add_label
    run, wallet, middle, bad = mixed_case
    with connect() as db:
        add_label(db, network="ethereum", address=bad, label="Fixture", category="scam", classification="PUBLICLY REPORTED",
                  source="TEST FIXTURE", source_url="https://example.test", created_by="test", tenant_id="default")
    result = asyncio.run(run("ethereum", _checksum(wallet), direction="both", max_hops=2, target=_checksum(bad)))
    assert sorted(n["address"] for n in result["nodes"]) == sorted([wallet, middle, bad])
    assert result["path_to_target"] == [wallet, middle, bad]
    assert len(result["edges"]) == 2
    report = asyncio.run(fr.build(result))
    source = report["inverse_exposure"]["source_of_funds"]
    assert [(r["address"], r["amounts"][0]["at_most"]) for r in source] == [(bad, "4")]
    assert [s["tx_hash"] for s in report["narrative"]] == ["0x1", "0x2"]


def test_excluded_address_works_in_any_case(mixed_case):
    run, wallet, middle, _bad = mixed_case
    result = asyncio.run(run("ethereum", wallet, direction="backward", max_hops=2, exclude=[_checksum(middle)]))
    assert [n["address"] for n in result["nodes"]] == [wallet]


def test_a_flagged_seed_leads_the_conclusion(monkeypatch):
    monkeypatch.setattr(fr, "get_adapter", lambda _n: Blocks())
    t = traced([edge("a", "X", SEED)])
    t["nodes"][0] |= {"flagged": True, "sanctions": "Confirmed sanctions address match", "labels": []}
    report = asyncio.run(fr.build(t))
    assert report["conclusion"].startswith("This wallet itself is flagged: Confirmed sanctions address match.")
    assert report["seed_screening"]["flagged"] is True


def test_no_transfer_of_the_wallet_is_stated(monkeypatch):
    monkeypatch.setattr(fr, "get_adapter", lambda _n: Blocks())
    assert "movements were not assessed" in asyncio.run(fr.build(traced([])))["conclusion"]


def loops(edges, hops=2, labels=()):
    t = traced(edges, hops=hops)
    t["nodes"] += [{"address": a, "labels": [{"category": "exchange"}]} for a in labels]
    return fr.circular_flows(t, fr.usable_edges(t))


def test_money_returning_through_other_wallets_is_a_loop():
    r = loops([edge("1", SEED, "A", "10", 1), edge("2", "A", "B", "8", 2), edge("3", "B", SEED, "7", 3), edge("4", SEED, "Z", "10", 1)])
    assert r["found"] == 1 and r["loops"][0]["path"] == [SEED, "A", "B", SEED]
    assert r["loops"][0]["amounts"] == [{"asset": "ETH", "contract": None, "at_most": "7", "at_most_pct": "35"}]
    assert [leg["transfers"][0]["tx_hash"] for leg in r["loops"][0]["legs"]] == ["1", "2", "3"]


def test_loops_need_time_order_and_one_asset():
    assert loops([edge("1", SEED, "A", "10", 5), edge("2", "A", SEED, "10", 1)]) | {"note": ""} == {
        "loops": [], "found": 0, "rejected": 1, "search_truncated": False, "note": ""}
    assert loops([edge("1", SEED, "A", "10", 1, "ETH"), edge("2", "A", SEED, "10", 2, "USDC", "0xc")])["found"] == 0


def test_loops_through_services_are_marked_and_listed_last():
    r = loops([edge("1", SEED, "EX", "5", 1), edge("2", "EX", SEED, "5", 2), edge("3", SEED, "A", "5", 1), edge("4", "A", "B", "5", 2),
               edge("5", "B", SEED, "5", 3)], labels=("EX",))
    assert [x["through_service"] for x in r["loops"]] == [[], ["EX"]]


def test_loop_list_is_bounded():
    many = [e for i in range(30) for e in (edge(f"o{i}", SEED, f"W{i}", "1", 1), edge(f"b{i}", f"W{i}", SEED, "1", 2))]
    r = loops(many)
    assert len(r["loops"]) == fr.MAX_LOOPS and r["found"] == 30


def test_narrative_leaves_out_tokens_the_wallet_only_received():
    rows = [edge("spam", "X", SEED, "1000000", 1, "CASH", "0xspam"), edge("coin", "X", SEED, "2", 1),
            edge("usd-in", "X", SEED, "50", 2, "USDC", "0xusdc"), edge("usd-out", SEED, "Y", "20", 3, "USDC", "0xusdc")]
    t = traced(rows)
    assert {s["tx_hash"] for s in fr.narrative(t, rows, fr.exposure_paths(t, rows))} == {"coin", "usd-in", "usd-out"}


USDT = "0xdac17f958d2ee523a2206206994597c13d831ec7"


def _story(rows):
    t = traced(rows)
    return fr.narrative(t, rows, fr.exposure_paths(t, rows))


def test_narrative_shows_several_large_transfers_of_known_assets():
    rows = [edge(f"r{i}", "X", SEED, str(i), i) for i in range(1, 7)] + [edge(f"s{i}", SEED, "Y", str(i), i + 8) for i in range(1, 7)]
    assert [s["tx_hash"] for s in _story(rows)] == ["r4", "r5", "r6", "s4", "s5", "s6"]


def test_unlisted_tokens_are_marked_limited_and_never_crowd_out_known_assets():
    fake = [edge(f"{d}{n}-{i}", *(("X", SEED) if d == "in" else (SEED, "X")), "999999", 1, f"FAKE{n}", f"0xfake{n}")
            for n in range(4) for i in range(3) for d in ("in", "out")]
    story = _story(fake + [edge("real", SEED, "Y", "5", 2, "USDT", USDT), edge("eth", SEED, "Y", "1", 3)])
    marked = [s for s in story if s["unlisted_token"]]
    assert len(marked) == 2 * fr.MAX_UNLISTED_TOKENS and {"real", "eth"} <= {s["tx_hash"] for s in story}
    assert not [s for s in story if s["tx_hash"] in ("real", "eth") and s["unlisted_token"]]


def test_missing_block_numbers_are_read_from_the_transaction_within_the_limit(monkeypatch):
    asked = []

    class NoBlocks(Blocks):
        async def transaction(self, tx_hash):
            asked.append(tx_hash)
            if tx_hash == "t2":
                raise SourceUnavailable("down")
            return {"block": 40 + int(tx_hash[1:])}
    monkeypatch.setattr(fr, "get_adapter", lambda _n: NoBlocks())
    steps = [{"tx_hash": f"t{i}", "block": 100 + i if i < 3 and i != 2 else None, "timestamp": None, "selected_because": "x"} for i in range(8)]
    r = asyncio.run(fr.block_anchors("tron", steps))
    assert asked == ["t2", "t3", "t4"]
    assert [a["height"] for a in r["anchors"]] == [43, 44, 100, 101]
    assert r["transactions_without_block"] == 4 and steps[3]["block"] == 43


def test_block_lookups_stop_at_the_time_budget(monkeypatch):
    asked = []

    class Slow(Blocks):
        async def transaction(self, tx_hash):
            asked.append(tx_hash)
            await asyncio.sleep(5)
    monkeypatch.setattr(fr, "BLOCK_LOOKUP_BUDGET_SECONDS", 0.05)
    monkeypatch.setattr(fr, "get_adapter", lambda _n: Slow())
    steps = [{"tx_hash": f"t{i}", "block": None, "timestamp": None, "selected_because": "x"} for i in range(5)]
    assert asyncio.run(fr.block_anchors("tron", steps))["transactions_without_block"] == 5
    assert asked == ["t0"]
