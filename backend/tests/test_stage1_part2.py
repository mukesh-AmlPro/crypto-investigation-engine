"""Second part of stage 1 of the roadmap of 2 January 2027: what was read, which token, where a trace ends. TEST DATA only."""
import asyncio

import pytest

from app.chains import validation
from app.chains.base import transfer
from app.db import connect
from app.intel import behaviour, fund_models, monitor_behaviour, monitoring, trace
from app.intel.exposure_breakdown import breakdown
from app.intel.labels import add_label, ensure_schema as labels_schema
from app.intel.profile import summarise
from test_exact_results import Dated
from test_trace_golden import GoldenAdapter

H = "ab" * 32


# ------------------------------------------------------------------ S2.7: the id that was asked for
@pytest.mark.parametrize("network,good,bad", [
    ("ethereum", "0x" + H, H), ("bitcoin", H, "0x" + H), ("bitcoin", H.upper(), H[:-1]), ("tron", H, H + "0"), ("xrp-ledger", H.upper(), "z" * 64), ("cosmos", H.upper(), "x"),
    ("solana", "5" * 88, "0" * 88), ("sui", "9" * 44, "0x" + H), ("near", "9" * 44, "a b"), ("aptos", "12345", "")])
def test_an_id_must_have_the_form_of_its_network(network, good, bad):
    assert validation.tx_hash_ok(network, good) and not validation.tx_hash_ok(network, bad)


def test_only_a_different_id_of_the_same_form_is_another_transaction():
    same = validation.same_transaction
    assert same("0x" + H.upper().replace("0X", ""), H) and same("5" * 88, "5" * 88) and same("12345", "0x" + H) and same(H, None)
    assert not same(H, "cd" * 32) and not same("5" * 88, "4" * 88)


# ------------------------------------------------------------------ S4.1: the record, and a payment that failed
A, B, NEW = ("0x" + c * 40 for c in "12a")


def _transaction(monkeypatch, tx, receipt):
    from app.chains.evm import EVMChain
    chain, h = EVMChain("ethereum"), "0x" + H
    answers = {"eth_getTransactionByHash": {"hash": h, "from": A, "blockNumber": "0x10", "nonce": "0x7", "type": "0x2", "gas": "0x5208", "transactionIndex": "0x3", "input": "0x", **tx},
               "eth_getTransactionReceipt": {"gasUsed": "0x5208", "effectiveGasPrice": "0x1", "logs": [], "blockHash": "0x" + "9" * 64, **receipt}, "eth_getBlockByNumber": {"timestamp": hex(1767225600)}}

    async def rpc(method, params, **_):
        return answers.get(method)
    monkeypatch.setattr(chain, "rpc", rpc)
    return asyncio.run(chain._rpc_transaction(h))


def test_a_failed_payment_is_an_attempt_and_moves_nothing(monkeypatch):
    sent = _transaction(monkeypatch, {"to": B, "value": hex(10 ** 18)}, {"status": "0x1"})
    assert sent["attempted_transfer"] is None and [t["amount"] for t in sent["transfers"]] == ["1"]
    assert sent["details"] == {"nonce": 7, "type": 2, "position": 3, "gas_limit": 21000, "gas_used": 21000, "input_bytes": 0, "block_hash": "0x" + "9" * 64, "log_count": 0}
    failed = _transaction(monkeypatch, {"to": B, "value": hex(10 ** 18)}, {"status": "0x0"})
    assert failed["transfers"] == [] and failed["status"] == "failed" and failed["attempted_transfer"] == {"from_address": A, "to_address": B, "amount": "1", "asset": "ETH"}


def test_money_sent_with_a_new_contract_goes_to_that_contract(monkeypatch):
    made = _transaction(monkeypatch, {"to": None, "value": hex(10 ** 18), "input": "0x6001"}, {"status": "0x1", "contractAddress": NEW})
    assert made["transfers"][0]["to_address"] == NEW and made["contract_created"] == NEW and made["details"]["input_bytes"] == 2


# ------------------------------------------------------------------ S2.15.04, S4.4: what is counted
def test_one_transaction_with_four_transfers_counts_once():
    rows = [transfer("ethereum", "0x" + H, from_address=A, to_address="0x" + str(i) * 40, amount="1", asset="USDT", contract=B, kind="token", timestamp="2026-01-01T00:00:00+00:00", address=A) for i in range(3, 7)]
    s = summarise(rows, A)
    assert (s["transaction_count_in_sample"], s["transfers_in_sample"], len(s["counterparties"])) == (1, 4, 4)


def test_a_later_transaction_of_the_same_block_does_not_enter_the_change():
    from app.intel.balance_changes import compute_changes
    receipt = {"status": "0x1", "gasUsed": "0x0", "effectiveGasPrice": "0x0", "logs": [], "blockNumber": "0x10"}
    first, second = (compute_changes({"from": A, "to": B, "value": hex(v)}, receipt) for v in (10, 7))
    assert [sorted(v for (who, _), v in c["deltas"].items() if who == A) for c in (first, second)] == [[-10], [-7]]


# ------------------------------------------------------------------ S7.16, S2.16.03: which token, which transfers
def test_a_fake_token_has_its_own_row_and_each_share_names_its_transfers():
    real, fake = "0xdac17f958d2ee523a2206206994597c13d831ec7", "0x" + "9" * 40

    def t(cp, amount, contract, tx):
        return {"direction": "in", "from_address": cp, "to_address": "me", "asset": "USDT", "contract": contract, "amount": amount, "tx_hash": tx}
    b = breakdown([t("bad", "200", real, "t1"), t("anon", "800", real, "t2"), t("liar", "1000000", fake, "t3")], "me", {"bad": [{"category": "scam"}]}, {})
    rows = b["source_of_funds"]
    mine = rows["USDT (0xdac17f…1ec7)"]
    assert len(rows) == 2 and mine["total_exact"] == "1000" and mine["contract"] == real
    assert mine["by_category"]["scam"] == {"value": 200.0, "value_exact": "200", "transfers": 1, "transactions": ["t1"], "share_pct": 20.0}
    big = breakdown([t("bad", "123456789012345678.123456789012345678", real, "t1")], "me", {}, {})["source_of_funds"]["USDT"]
    assert big["total_exact"] == "123456789012345678.123456789012345678"


# ------------------------------------------------------------------ S3.13, S3.15: contact is not a share, and rules have a version
def test_contact_is_named_without_a_share():
    def t(kind, who, amount, day, tx):
        ends = {"from_address": who, "to_address": "me"} if kind == "in" else {"from_address": "me", "to_address": who}
        return {"direction": kind, **ends, "asset": "ETH", "kind": "native", "amount": amount, "tx_hash": tx, "timestamp": f"2026-01-0{day}T00:00:00+00:00"}
    r = fund_models.attribute([t("in", "clean", "80", 1, "a"), t("in", "flagged", "20", 2, "b"), t("out", "x", "50", 3, "c"), t("in", "later", "9", 4, "d")], "me", "c", "ETH")
    assert [(x["source"], x["received_before"]) for x in r["any_contact"]] == [("clean", "80"), ("flagged", "20")]
    assert "flagged" not in {x["source"] for x in r["models"]["fifo"]} and "contact only" in r["any_contact_note"]
    assert r["methodology"] == fund_models.METHODOLOGY


def test_the_fund_range_names_its_rules(monkeypatch):
    monkeypatch.setattr(trace, "get_adapter", lambda _n: Dated([("t1", "A", "B", 1, None), ("t2", "B", "C", 2, None)]))
    r = asyncio.run(trace.trace("bitcoin", "A", hypotheses=True))
    assert r["fund_flow"]["methodology"].startswith("fund-range-")


# ------------------------------------------------------------------ S3.15.02: a one-way trace ends at a shared wallet
def test_a_trace_ends_at_a_labelled_exchange_unless_asked_to_go_on(monkeypatch):
    with connect() as db:
        labels_schema(db)
        add_label(db, network="bitcoin", address="EX", label="Test exchange", category="exchange", classification="VERIFIED PUBLIC ATTRIBUTION", source="TEST FIXTURE")
    monkeypatch.setattr(trace, "get_adapter", lambda _n: Dated([("t1", "A", "EX", 1, None), ("t2", "EX", "C", 2, None), ("t3", "A", "B", 1, None), ("t4", "B", "D", 2, None)]))

    def run(**options):
        return asyncio.run(trace.trace("bitcoin", "A", max_hops=3, **options))
    r = run()
    assert sorted(e["tx_hash"] for e in r["edges"]) == ["t1", "t3", "t4"]
    assert {e["address"]: e["reason"] for e in r["dead_ends"]["endpoints"]}["EX"] == "service"
    assert any("ends at 1 labelled service" in x for x in r["limitations"]) and r["filters"]["through_services"] is False
    assert "unresolved_intermediate" not in {g["id"] for g in r["completeness"]["gaps"]}
    assert sorted(e["tx_hash"] for e in run(through_services=True)["edges"]) == ["t1", "t2", "t3", "t4"]
    assert "t2" in {e["tx_hash"] for e in run(direction="both")["edges"]}  # contact in both ways is another question
    from_exchange = asyncio.run(trace.trace("bitcoin", "EX", max_hops=1))
    assert [e["tx_hash"] for e in from_exchange["edges"]] == ["t2"]


# ------------------------------------------------------------------ S7.15.08, S6.14.02, S6.8.01: a gap is not a quiet time
@pytest.mark.parametrize("days,complete,text,unknown", [
    ((1,), True, "unknown: fewer than two dated transfers", True), ((1, 2), None, "unknown: only a part", True), ((1, 2), False, "unknown: only a part", True), ((1, 2), True, "0 dormancy gaps", None)])
def test_dormancy_is_unknown_without_the_whole_history(days, complete, text, unknown):
    rows = [transfer("bitcoin", f"t{d}", from_address="x", to_address="me", amount="1", asset="BTC", timestamp=f"2026-01-0{d}T00:00:00+00:00", address="me") for d in days]
    found = next(i for i in behaviour.analyse(rows, "me", "UTXO", "bitcoin", complete=complete)["indicators"] if i["id"] == "dormant_activation")
    assert found["calculation"].startswith(text) and found.get("unknown") is unknown and not found["triggered"]


def test_no_dormancy_alert_while_a_gap_is_open():
    watch = {"id": "w-gap", "owner_user_id": "u", "tenant_id": "default", "network": "bitcoin", "address": "me"}
    event = ({"tx_hash": "t9", "timestamp": "2026-12-01T00:00:00+00:00", "direction": "in", "from_address": "x", "to_address": "me", "amount": "1", "asset": "BTC"}, {"direction": "in"})

    def raised(gap=False):
        with connect() as db:
            monitoring.ensure_schema(db)
            db.execute("DELETE FROM monitor_alerts WHERE watch_id='w-gap' AND alert_type='dormant_reactivated'")
            monitor_behaviour.analyse(db, watch, [event], "2026-01-01T00:00:00+00:00", lambda _t: None, gap=gap)
            return db.execute("SELECT COUNT(*) FROM monitor_alerts WHERE watch_id='w-gap' AND alert_type='dormant_reactivated'").fetchone()[0]
    assert raised() == 1 and raised(gap=True) == 0
    with connect() as db:
        monitoring._raise_alert(db, watch, "coverage_gap", "gap", {}, "gap:1")
    assert raised() == 0
    with connect() as db:
        db.execute("UPDATE monitor_alerts SET status='resolved' WHERE watch_id='w-gap' AND alert_type='coverage_gap'")
    assert raised() == 1


def test_every_alert_of_an_incomplete_check_says_so():
    import json
    watch = {"id": "w-lim", "owner_user_id": "u", "tenant_id": "default", "network": "bitcoin", "address": "me"}
    token = monitoring.CHECK_LIMIT.set("This check could not read every transfer")
    try:
        with connect() as db:
            monitoring.ensure_schema(db)
            monitoring._raise_alert(db, watch, "activity", "x", {}, "t1")
            monitoring._raise_alert(db, watch, "coverage_gap", "x", {}, "g1")
    finally:
        monitoring.CHECK_LIMIT.reset(token)
    with connect() as db:
        monitoring._raise_alert(db, watch, "activity", "x", {}, "t2")
        got = {r["tx_hash"]: json.loads(r["details_json"]).get("check_limit") for r in db.execute("SELECT tx_hash, details_json FROM monitor_alerts WHERE watch_id='w-lim'")}
    assert got == {"t1": "This check could not read every transfer", "g1": None, "t2": None}
