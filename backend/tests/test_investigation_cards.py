"""S3.13, S3.14, S4.14, S5.9, S5.10, S5.10.01: bounded investigation, wallets side by side, past balances, execution evidence, a transaction in order, lending, real-world assets.
TEST FIXTURE data only."""
import asyncio
import json
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.chains.base import NotFound, NotSupported, SourceUnavailable
from app.db import connect
from app.intel import execution_evidence as ev, historical_balance as hb, lending as le, one_click as oc, real_world_assets as rw, reconstruction as rc, wallet_compare as wc
from app.main import app
from app.report_signing import recompute_content_hash
from test_governance import adr, w
from test_monitoring import INV, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from test_protocol_checks import ALICE, BOB, CONTRACT, DOWN, HEAD, START, X, Y, Chain, _with, code_of, now, tx

run = asyncio.run
num = lambda n: "0x" + w(n)
S, A, B, C, D = ("seed", "aaa", "bbb", "ccc", "ddd")
E18 = 10 ** 18


# ---------------------------------------------------------------- S3.14
def edge(a, b, n, amount="1", day=1, **k):
    return {"from": a, "to": b, "tx_hash": f"t{n}", "amount": amount, "asset": "BTC", "timestamp": f"2026-01-{day:02d}T00:00:00Z", "hop": 1, **k}


def traced(edges, status="COMPLETE", labels=None, **summary):
    names = sorted({x for e in edges for x in (e["from"], e["to"])})
    return {"network": "bitcoin", "seed": S, "max_hops": 2, "nodes": [{"address": n, "labels": (labels or {}).get(n, [])} for n in names], "edges": edges, "exposures": [], "summary": {"addresses": len(names), "truncated": False, **summary},
            "data_coverage": {"status": status, "failed_histories": 0}}


ABOUT = {"coverage": {"pages_fetched": 1, "complete_history": True}, "first_funder": {"address": A, "scope": "first funder"}, "counterparties": [
    {"address": A, "in_count": 2, "out_count": 0, "assets": {"BTC": {"in": "2", "out": "0"}}, "labels": [], "sanctions": None}, {"address": B, "in_count": 0, "out_count": 1, "assets": {"BTC": {"in": "0", "out": "1"}}}],
    "risk": {"band": "Low", "factors": []}, "sanctions": {"dataset_available": True, "classification": "No match found"}, "labels": []}


def test_one_run_sorts_the_parts_and_keeps_possible_paths_only():
    bridge = [{"category": "bridge", "label": "Known bridge", "source": "s"}]
    d = oc.assemble("bitcoin", S, ABOUT, traced([edge(S, B, 1, "5", 2), edge(B, C, 2, "3", 3), edge(S, D, 3, "5", 9), edge(D, C, 4, "5", 1), edge(A, S, 5)], labels={B: bridge}))
    p = d["parts"]
    assert {k: v["state"] for k, v in p.items()} == dict.fromkeys(p, "read") and d["gaps"] == []
    assert [x["path"] for x in p["paths"]["out"]["paths"]] == [[S, B, C]] and p["paths"]["out"]["paths"][0]["amounts"][0]["at_most"] == "3"  # D passed it on before it got it
    assert [(b["tx_hash"], b["direction"]) for b in p["bridges"]["transfers"]] == [("t2", "out of the bridge"), ("t1", "into the bridge")]
    assert [s["address"] for s in p["sources_and_uses"]["sources"]] == [A] and p["sources_and_uses"]["uses"][0]["address"] == B and d["graph"]["edges"]


def test_what_failed_is_named_and_nothing_reads_as_clean():
    d = oc.assemble("bitcoin", S, ABOUT, SourceUnavailable("TEST FIXTURE down"))
    assert d["parts"]["paths"]["state"] == d["parts"]["bridges"]["state"] == "not read" and d["parts"]["risk"]["state"] == "partly read" and d["parts"]["risk"]["flagged_sources"] is None and "indirect exposure are unknown" in d["gaps"][0]
    d = oc.assemble("bitcoin", S, SourceUnavailable("TEST FIXTURE down"), traced([edge(S, B, 1)], status="PARTIAL", truncated=True))
    assert d["parts"]["funding"]["state"] == "not read" and d["parts"]["risk"]["sanctions"] == "not checked" and d["parts"]["paths"]["reason"] == "the trace reached a limit"
    about = {**ABOUT, "coverage": {"pages_fetched": 1, "complete_history": False}, "sanctions": {"dataset_available": False, "classification": "No match found"}, "first_funder": None}
    d = oc.assemble("bitcoin", S, about, traced([edge(S, B, 1)]))
    assert d["parts"]["risk"]["sanctions"] == "not checked" and len(d["gaps"]) == 3 and "first funder" in d["gaps"][1]


# ---------------------------------------------------------------- S3.13
def side_by_side(monkeypatch, histories, labels=None, complete=True):
    class Node:
        validate = staticmethod(str)

    async def history(adapter, address, pages):
        items = histories[address]
        if items is None:
            return [], {"pages_fetched": 0, "history_error": "TEST FIXTURE down", "complete_history": None, "sources": []}
        return items, {"pages_fetched": 1, "history_error": None, "complete_history": complete, "sources": ["TEST FIXTURE"]}
    monkeypatch.setattr(wc, "get_adapter", lambda n: Node())
    monkeypatch.setattr(wc, "collect_history", history)
    monkeypatch.setattr(wc, "labels_for", lambda db, n, xs, t: {a: v for a, v in (labels or {}).items() if a in xs})
    return run(wc.compare("bitcoin", list(histories)))


def move(way, other, n, day=1):
    return {"direction": way, "from_address": other if way == "in" else "me", "to_address": "me" if way == "in" else other, "tx_hash": f"t{n}", "amount": "1", "asset": "BTC", "timestamp": f"2026-01-{day:02d}T00:00:00Z"}


def test_shared_things_and_the_stated_lead(monkeypatch):
    exchange = {C: [{"label": "Big Exchange", "category": "exchange"}]}
    d = side_by_side(monkeypatch, {A: [move("in", "f", 1), move("out", C, 2, 3)], B: [move("in", "f", 3, 2), move("out", C, 4, 3)], D: [move("out", C, 5, 9)]}, exchange)
    lead = {tuple(p["wallets"]): p for p in d["pairs"]}
    assert (lead[A, B]["lead"], lead[A, D]["lead"]) == ("strong lead", "no lead") and "the same first funder" in lead[A, B]["reasons"] and lead[A, B]["shared_days"] == 1 and lead[A, D]["same_period"] is False
    assert [(s["address"], s["service"], len(s["wallets"])) for s in d["shared"]] == [("f", False, 2), (C, True, 3)] and "one person controls" in d["notes"][0]


def test_an_incomplete_history_or_a_service_never_gives_a_strong_lead(monkeypatch):
    both = {A: [move("in", "f", 1)], B: [move("in", "f", 3)]}
    assert side_by_side(monkeypatch, both, complete=False)["pairs"][0]["lead"] == "weak lead"
    assert side_by_side(monkeypatch, both, {"f": [{"label": "X", "category": "exchange"}]})["pairs"][0]["lead"] == "no lead"
    assert side_by_side(monkeypatch, {A: [move("out", B, 1)], B: []}, {B: [{"label": "X", "category": "exchange"}]})["pairs"][0]["lead"] == "no lead"
    d = side_by_side(monkeypatch, {A: [move("out", B, 1)], B: [], D: None})
    assert [p["lead"] for p in d["pairs"]] == ["strong lead", "unknown", "unknown"] and d["not_read"][0]["address"] == D
    with pytest.raises(SourceUnavailable):
        side_by_side(monkeypatch, {A: [], B: None})
    with pytest.raises(ValueError, match="2 to 5"):
        run(wc.compare("bitcoin", [A, A]))


# ---------------------------------------------------------------- S4.14 past balance
USDC, USDT = (next(r["identifier"].lower() for r in hb.issuer_asset_records() if r["network"] == "ethereum" and r["symbol"] == s) for s in ("USDC", "USDT"))


class Archive(Chain):
    """Balance of the coin is the block number; states below ``oldest`` are gone."""
    oldest = 0

    async def rpc(self, method, params, cache=True):
        if method == "eth_getBalance":
            if int(params[1], 16) < self.oldest:
                raise SourceUnavailable("TEST FIXTURE archive needs a token")
            return hex(int(params[1], 16) * E18)
        return await super().rpc(method, params, cache)


def test_the_last_block_of_a_day_is_found_and_unreadable_is_not_zero():
    chain = Archive({(USDC, "balanceOf(address)"): num(5_000_000), (USDT, "balanceOf(address)"): "0x", (X, "balanceOf(address)"): num(7)}, {X: CONTRACT})
    day = datetime.fromtimestamp(START, timezone.utc).date()
    d = run(hb.read("ethereum", ALICE, day=day, token=X, adapter=chain))
    end = int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp()) + 86400
    assert now(d["block"]) < end <= now(d["block"] + 1)
    rows = {b["asset"]: b for b in d["balances"]}
    assert rows["ETH"]["amount"] == str(d["block"]) and rows["USDC"]["amount"] == "5" and rows["USDT"]["state"] == "no contract yet" and rows["unnamed token"]["state"] == "not readable" and "raw amount is 7" in rows["unnamed token"]["reason"]
    chain.oldest = HEAD
    d = run(hb.read("ethereum", ALICE, block=5, adapter=chain))
    assert d["balances"][0]["state"] == "not readable" and d["balances"][0]["amount"] is None and d["unread"] == 1


def test_a_past_balance_needs_one_possible_moment():
    for given in ({}, {"block": 5, "day": date(2024, 1, 1)}, {"block": HEAD + 1}, {"day": date(1999, 1, 1)}, {"day": date(2200, 1, 1)}):
        with pytest.raises(ValueError):
            run(hb.read("ethereum", ALICE, adapter=Archive(), **given))


# ---------------------------------------------------------------- S4.14 evidence, S5.9
TOKEN = "0x" + "a7" * 20
LENDER = "0x" + "b8" * 20
H = tx(77)


def transfer(a, b, amount, index):
    return {"address": TOKEN, "topics": [rc.TRANSFER_TOPIC, "0x" + adr(a), "0x" + adr(b)], "data": num(amount), "logIndex": hex(index)}


def flash(index):
    from app.intel.defi import topic
    return {"address": LENDER, "topics": [topic("FlashLoan(address,address,uint256)"), "0x" + adr(X), "0x" + adr(TOKEN)], "data": num(50), "logIndex": hex(index)}


class TxChain(Chain):
    status, known = "0x1", True

    async def rpc(self, method, params, cache=True):
        if method == "eth_getTransactionByHash":
            return {"hash": H, "from": ALICE, "to": X, "value": hex(2 * E18), "blockNumber": hex(90_000)} if self.known else None
        if method == "eth_getTransactionReceipt":
            return {"transactionHash": H, "blockNumber": hex(90_000), "blockHash": "0xb1", "status": self.status, "logs": self.logs, "gasUsed": "0x1", "effectiveGasPrice": "0x1", "from": ALICE, "to": X} if self.known else None
        if method == "eth_getTransactionCount":
            return "0x3"
        if method == "eth_getBlockByNumber":
            return {"timestamp": hex(now(int(params[0], 16))), "number": params[0], "hash": "0xb1"}
        return await super().rpc(method, params, cache)


def tx_chain(**codes):
    chain = TxChain(codes={X: lambda b: CONTRACT if b >= 89_990 else "0x", LENDER: CONTRACT, **codes}, meta={TOKEN: ("GOLD", 0)}, logs=[transfer(LENDER, X, 50, 0), flash(1), transfer(X, ALICE, 20, 2), transfer(X, LENDER, 30, 3)])
    chain.balances[ALICE] = hex(E18)
    return chain


TRACE = {"truncated": False, "internal_transfers": [{"call_index": 2, "from_address": X, "to_address": BOB, "amount": "1"}], "logs": [], "token_transfers": [
    {"call_index": 1, "contract": TOKEN, "from_address": LENDER, "to_address": X, "raw_amount": "50"}, {"call_index": 3, "contract": TOKEN, "from_address": X, "to_address": ALICE, "raw_amount": "20"}],
    "calls": [{"type": "CALL", "from": ALICE, "to": X, "reverted": False}, {"type": "CREATE", "from": X, "to": Y, "reverted": False}, {"type": "CALL", "from": X, "to": LENDER, "reverted": False}]}


def rebuild(monkeypatch, chain, trace=TRACE, items=(), read=1):
    async def calls(network, h):
        if isinstance(trace, Exception):
            raise trace
        return trace

    async def history(adapter, address, pages):
        return list(items), {"pages_fetched": read, "complete_history": bool(read), "history_error": None if read else "TEST FIXTURE down"}
    monkeypatch.setattr(rc.evm_execution, "trace_evm_execution", calls)
    monkeypatch.setattr(rc, "collect_history", history)
    return run(rc.reconstruct("ethereum", H, adapter=chain))


def test_a_transaction_in_order_with_loan_new_contracts_and_funding(monkeypatch):
    first = {"direction": "in", "from_address": BOB, "to_address": ALICE, "timestamp": "2023-11-14T22:13:21+00:00", "amount": "3", "asset": "ETH", "tx_hash": "f"}
    d = rebuild(monkeypatch, tx_chain(), items=[first, {**first, "from_address": Y, "timestamp": "2030-01-01T00:00:00+00:00"}])
    assert [(m["from"], m["to"], m["amount"], m["symbol"]) for m in d["moves"]] == [(ALICE, X, "2", "ETH"), (LENDER, X, "50", "GOLD"), (X, BOB, "1", "ETH"), (X, ALICE, "20", "GOLD"), (X, LENDER, "30", "GOLD")]
    assert d["flash_loans"][0]["lender"] == LENDER and d["flash_loans"][0]["amount"] == "50" and d["contracts_made"] == [{"address": Y, "by": X}]
    assert [(c["address"], c["new"], c["blocks_before"]) for c in d["called_contracts"]] == [(X, True, 10), (LENDER, False, None)]
    assert d["sender"]["first_funder"]["address"] == BOB and d["sender"]["transactions_before"] == 3 and d["sender"]["balance_before"] == "1"
    assert {n["address"]: [x["amount"] for x in n["received"]] for n in d["net_receivers"]} == {X: ["1"], BOB: ["1"], ALICE: ["20"]} and d["net_complete"] and d["gaps"] == []
    assert not any(word in json.dumps(d).lower() for word in ("attacker", "stolen", "hacker"))


def test_missing_calls_and_history_are_gaps_and_a_failed_transaction_moves_nothing(monkeypatch):
    d = rebuild(monkeypatch, tx_chain(**{LENDER: DOWN}), trace=NotSupported("TEST FIXTURE has no tracer"), read=0)
    text = " ".join(d["gaps"])
    assert "call trace could not be read" in text and "funded it is unknown" in text and len(d["moves"]) == 4 and not d["net_complete"] and d["called_contracts"] == [{**d["called_contracts"][0]}]
    chain = tx_chain()
    chain.status = "0x0"
    d = rebuild(monkeypatch, chain)
    assert d["moves"] == [] and d["net_receivers"] == [] and "failed" in d["status"]
    chain.known = False
    with pytest.raises(NotFound):
        rebuild(monkeypatch, chain)


def evidence(monkeypatch, chain, fail=False):
    async def good(*a, **k):
        if fail:
            raise NotSupported("TEST FIXTURE has no tracer")
        return {"logs": [{"reverted": False}] * 4, "truncated": False}
    for name in ("trace_evm_execution", "state_diff"):
        monkeypatch.setattr(ev.evm_execution, name, good)
    return run(ev.collect("ethereum", H, chain))


def test_evidence_holds_every_part_or_says_why_not(monkeypatch):
    d = evidence(monkeypatch, tx_chain())
    assert d["not_read"] == [] and [c["result"] for c in d["checks"]] == ["agrees", "agrees"] and d["parts"]["receipt"]["data"]["logs"] and d["parts"]["balance_changes"]["data"]["accounts"]
    versions = d["parts"]["contract_versions"]["data"]
    assert d["report_version"] == "execution-evidence-2" and versions["read_at_block"] == 89_999 and versions["contracts"][0]["address"] == X and versions["contracts"][0]["roles"] == ["called"]
    d = evidence(monkeypatch, tx_chain(), fail=True)
    assert [x.split(":")[0] for x in d["not_read"]] == ["calls", "state changes"] and d["parts"]["calls"]["data"] is None
    chain = tx_chain()
    chain.known = False
    with pytest.raises(NotFound):
        evidence(monkeypatch, chain)


# ---------------------------------------------------------------- S5.10
POOL = next(m["address"] for m in le._markets() if m["network"] == "ethereum" and m["label"] == "Aave V3 Pool")
COMETS = [m["address"] for m in le._markets() if m["network"] == "ethereum" and m["label"] != "Aave V3 Pool"]
PROVIDER, ORACLE, HAVE, OWE = ("0x" + c * 20 for c in ("c1", "c2", "c3", "c4"))


def lender(collateral=200, debt=100, health=16 * 10 ** 17, config=0b1001, **k):
    calls = {(POOL, "getUserAccountData(address)"): "0x" + w(collateral * 10 ** 8) + w(debt * 10 ** 8) + w(10 ** 8) + w(8000) + w(7500) + w(health), (POOL, "getUserConfiguration(address)"): num(config), (POOL, "ADDRESSES_PROVIDER()"): "0x" + adr(PROVIDER),
             (PROVIDER, "getPriceOracle()"): "0x" + adr(ORACLE), (ORACLE, "BASE_CURRENCY_UNIT()"): num(10 ** 8), (POOL, "getReservesList()"): "0x" + w(32) + w(2) + adr(X) + adr(Y),
             (POOL, "getReserveData(address)"): "0x" + w(0) * 8 + adr(HAVE) + w(0) + adr(OWE), (HAVE, "balanceOf(address)"): num(3), (OWE, "balanceOf(address)"): num(4)}
    for c in COMETS:
        calls |= {(c, "balanceOf(address)"): num(0), (c, "borrowBalanceOf(address)"): num(0), (c, "numAssets()"): num(1), (c, "baseToken()"): "0x" + adr(X), (c, "getAssetInfo(uint8)"): "0x" + w(0) + adr(Y) + w(0) * 6, (c, "userCollateral(address,address)"): "0x" + w(0) * 2}
    return Chain(calls | k.pop("calls", {}), {}, {X: ("GOLD", 0), Y: ("OIL", 0)}, **k)


loan = lambda chain: run(le.positions("ethereum", ALICE, chain))


def test_aave_position_health_and_assets():
    d = loan(lender())
    p = d["positions"][0]
    assert (p["collateral_usd"], p["debt_usd"], p["health"], p["state"], p["liquidation_threshold_percent"]) == ("200", "100", "1.6", "covered", "80")
    assert [(a["symbol"], a["used_as_collateral"], a["is_borrowed"]) for a in p["assets"]] == [("GOLD", False, True), ("OIL", True, False)] and len(d["positions"]) == 1 and d["not_read"] == []
    assert loan(lender(health=9 * 10 ** 17))["positions"][0]["state"] == "can be liquidated"
    p = loan(lender(debt=0, health=(1 << 256) - 1))["positions"][0]
    assert p["health"] is None and p["state"] == "no debt"
    assert loan(lender(collateral=0, debt=0, config=0))["positions"] == []


def test_compound_position_and_unread_markets():
    c = COMETS[0]
    borrowed = {(c, "borrowBalanceOf(address)"): num(9), (c, "userCollateral(address,address)"): "0x" + w(7) + w(0), (c, "isLiquidatable(address)"): num(1)}
    p = loan(lender(0, 0, 0, 0, calls=borrowed))["positions"][0]
    assert p["state"] == "can be liquidated" and [(a["symbol"], a["supplied"], a["borrowed"]) for a in p["assets"]] == [("GOLD", "0", "9"), ("OIL", "7", None)]
    d = loan(lender(calls={(c, "balanceOf(address)"): DOWN}))
    assert len(d["not_read"]) == 1 and d["markets_read"] == len(COMETS)
    with pytest.raises(SourceUnavailable):
        loan(lender(calls={(POOL, "getUserAccountData(address)"): DOWN} | {(c, "balanceOf(address)"): DOWN for c in COMETS}))
    with pytest.raises(ValueError, match="official list"):
        run(le.positions("fuse", ALICE))


def test_liquidations_name_the_blocks_that_were_read():
    hit = {"address": POOL, "topics": [le.AAVE_LIQUIDATION, "0x" + adr(X), "0x" + adr(Y), "0x" + adr(ALICE)], "data": "0x" + w(5) + w(6) + adr(BOB) + w(0), "blockNumber": hex(HEAD - 5), "logIndex": "0x1", "transactionHash": tx(3)}

    class Logs(Chain):
        async def rpc(self, method, params, cache=True):
            if method != "eth_getLogs":
                return await super().rpc(method, params, cache)
            q = params[0]
            if int(q["fromBlock"], 16) < 85_000:
                raise SourceUnavailable("TEST FIXTURE refuses old blocks")
            return [hit] if q["topics"][0] == le.AAVE_LIQUIDATION and int(q["toBlock"], 16) == HEAD else []
    chain = lender()
    chain.__class__ = Logs
    past = loan(chain)["liquidations"]
    assert [(e["debt_repaid"], e["debt_asset"], e["collateral_taken"], e["collateral_asset"], e["by"]) for e in past["events"]] == [("5", "OIL", "6", "GOLD", BOB)] and past["from_block"] > 85_000 and "refuses" in past["problem"]


# ---------------------------------------------------------------- S5.10.01
def test_issuer_controls_come_from_the_code_and_stay_unknown_when_it_is_elsewhere():
    paxg, buidl = (next(a for a, v in rw.ASSETS.items() if v[0] == s) for s in ("PAXG", "BUIDL"))
    many = [f"f{i}()" for i in range(10)]
    codes = {a: code_of(*many) for a in rw.ASSETS} | {paxg: code_of("pause()", "freeze(address)", "wipeFrozenAddress(address)", *many), buidl: code_of("owner()")}
    chain = Chain({(a, "totalSupply()"): num(100) for a in rw.ASSETS} | {(paxg, "paused()"): num(1), (paxg, "isFrozen(address)"): num(1), (paxg, "balanceOf(address)"): num(4), (buidl, "balanceOf(address)"): DOWN}, codes, {a: (v[0], 0) for a, v in rw.ASSETS.items()})
    got = {a["symbol"]: a for a in run(rw.read("ethereum", ALICE, chain))["assets"]}
    p = got["PAXG"]
    assert p["paused"] is True and p["held"] == "4" and p["holder_status"] == {"question": "frozen", "answer": True, "read_from": "isFrozen(address)"} and {"pause", "blacklist", "seize"} <= set(p["controls"]["powers"])
    b = got["BUIDL"]
    assert b["controls"]["state"] == "unknown" and b["held"] is None and "holding" in b["not_read"] and b["paused"] is None
    with pytest.raises(ValueError, match="Choose Ethereum"):
        run(rw.read("polygon"))


# ---------------------------------------------------------------- routes
def test_routes_need_a_sign_in_and_a_file_is_signed_and_audited(monkeypatch):
    client, base = TestClient(app), "/api/v1/intel"
    gets = [f"/historical-balance/ethereum/{ALICE}?block=5", f"/execution-evidence/ethereum/{H}", f"/execution-evidence/ethereum/{H}/export", f"/reconstruction/ethereum/{H}", f"/defi/ethereum/lending/{ALICE}", "/defi/ethereum/real-world-assets"]
    app.dependency_overrides.clear()
    assert all(client.get(base + p).status_code == 401 for p in gets) and client.post(base + "/investigate", json={}).status_code in (401, 403) and client.post(base + "/wallet-compare", json={}).status_code in (401, 403)
    as_user(INV)

    async def report(network, h):
        return {"report_id": "r1", "generated_at": "now", "network": network, "tx_hash": h, "parts": {"calls": {"state": "read", "reason": None, "data": {"x": 1}}}, "not_read": []}
    monkeypatch.setattr(ev, "collect", report)
    assert "data" not in client.get(base + gets[1]).json()["parts"]["calls"]
    r = client.get(base + gets[2])
    body = r.json()
    assert r.status_code == 200 and body["parts"]["calls"]["data"] == {"x": 1} and recompute_content_hash(body) == body["content_sha256"] == r.headers["x-content-sha256"]
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='execution_evidence.exported'").fetchone()[0] == 1

    async def fail(*a, **k):
        raise SourceUnavailable("TEST FIXTURE down")
    monkeypatch.setattr(oc, "investigate", fail)
    monkeypatch.setattr(wc, "compare", fail)
    assert client.post(base + "/investigate", json={"network": "bitcoin", "address": "abc"}).status_code == 503
    assert client.post(base + "/wallet-compare", json={"network": "bitcoin", "addresses": ["a", "b"]}).status_code == 503 and client.post(base + "/wallet-compare", json={"network": "bitcoin", "addresses": ["a"]}).status_code == 422
    assert client.get(base + "/reconstruction/ethereum/0x12").status_code == 422
