"""How much of the traced money can have reached a destination, under stated rules (S3.13.01). Every ledger here is made up."""
import asyncio
import random
from decimal import Decimal

import pytest

from app.chains.base import ChainAdapter, transfer
from app.chains.utxo import Bitcoin, utxo_transfers
from app.intel import trace as trace_module
from app.intel.flow_hypotheses import RULES, build

USDT = "USDTcontract"


def move(tx, a, b, amount, minute, **extra):
    return {"tx_hash": tx, "from_address": a, "to_address": b, "amount": amount, "asset": "USDT", "contract": USDT, "kind": "token",
            "timestamp": f"2026-01-01T{minute // 60:02d}:{minute % 60:02d}:00Z", "block": None, "status": None, **extra}


def history(items, whole=True, pages=1, **extra):
    return {"items": items, "pages": [{}] * pages, "complete_history": whole, "next_page_available": not whole,
            "truncation_reasons": [] if whole else ["per_address_page_cap_exhausted"], "errors": [], "non_object_records": 0, "read_from": [None], **extra}


def run(moves, opened, network="tron", family="Account", labels=None, seed="S", partly=(), **trace):
    """partly: {wallet: first minute read}. Every other opened wallet was read in full."""
    partly, histories, edges = dict(partly), {}, []
    for w in opened:
        rows = [{**m, "direction": "out" if m["from_address"] == w else "in"} for m in moves if w in (m["from_address"], m["to_address"]) and m["from_address"] != m["to_address"]]
        if w in partly:
            rows = [r for r in rows if int(r["timestamp"][11:13]) * 60 + int(r["timestamp"][14:16]) >= partly[w]]
        histories[w] = history(rows, w not in partly)
        edges += [{"from": r["from_address"], "to": r["to_address"], "hop": 1, **{k: r[k] for k in ("tx_hash", "amount", "asset", "contract", "kind", "timestamp")}}
                  for r in rows if r["direction"] == "out"]
    names = dict.fromkeys([seed, *opened, *(e["to"] for e in edges)])
    nodes = [{"address": a, "hop": 1, "labels": [{"category": c, "label": c} for c in (labels or {}).get(a, [])]} for a in names]
    return build({"network": network, "seed": seed, "direction": "forward", "nodes": nodes, "edges": edges, "target": None, **trace}, histories, family)


def rows(result):
    entry = result["assets"][0]
    return {("kept " if r["kind"] == "kept" else "") + (r["address"] or r["kind"]): r for r in entry["destinations"]}


def figures(row):
    return [row["at_least"], *(row["rules"][x] for x in ("fifo", "lifo", "pro_rata")), row["at_most"]]


# A holds 10 of its own, receives 10 traced, then pays 5 to X and 10 to Y; 5 stay.
MIXED = [move("t0", "Q", "A", "10", 1), move("t1", "S", "A", "10", 2), move("t2", "A", "X", "5", 3), move("t3", "A", "Y", "10", 4)]


def test_hand_checked_mixed_wallet():
    found = rows(run(MIXED, ["S", "A"]))
    # first in first out: X gets 5 old; Y gets 5 old and 5 traced; 5 traced stay. Last in first out: X 5 traced; Y 5 traced and 5 old; 5 old stay.
    # pro rata: half of everything. X and Y can each be all old or as full of traced money as their size allows.
    assert figures(found["X"]) == ["0", "0", "5", "2.5", "5"]
    assert figures(found["Y"]) == ["0", "5", "5", "5", "10"]
    assert figures(found["kept A"]) == ["0", "5", "0", "2.5", "5"]
    assert "each rule answers that differently" in found["X"]["why"] and found["X"]["mixed_in"] == ["A"] and found["X"]["transactions"] == ["t2"]


def test_hand_checked_lower_bound_above_zero_and_no_mixing():
    # 1 old coin can hide only 1 of the 10 traced: of the 11 paid out to X at least 10 are traced.
    found = rows(run([move("a", "Q", "A", "1", 1), move("b", "S", "A", "10", 2), move("c", "A", "X", "9", 3)], ["S", "A"]))
    assert figures(found["X"]) == ["8", "8", "9", "8.18181818", "9"]
    alone = rows(run([move("b", "S", "A", "10", 2), move("c", "A", "X", "9.5", 3)], ["S", "A"]))
    assert figures(alone["X"]) == ["9.5"] * 5 and figures(alone["kept A"]) == ["0.5"] * 5
    assert "one way to read" in alone["X"]["why"]


def test_two_bounds_that_only_a_joint_view_gives():
    # B can get up to 6 from A and C up to 6, but both feed D: D gets 10 at most, and all 10 in fact, because nothing else is there.
    found = rows(run([move("1", "S", "A", "10", 1), move("2", "A", "B", "6", 2), move("3", "A", "C", "4", 2), move("4", "B", "D", "6", 3), move("5", "C", "D", "4", 3)],
                     ["S", "A", "B", "C"]))
    assert figures(found["D"]) == ["10"] * 5 and set(found) == {"D"}


def test_money_that_left_before_the_traced_money_came_cannot_carry_it():
    found = rows(run([move("0", "Q", "A", "5", 1), move("1", "A", "X", "5", 2), move("2", "S", "A", "3", 3)], ["S", "A"]))
    assert set(found) == {"kept A"} and figures(found["kept A"]) == ["3"] * 5


def test_another_asset_and_a_copy_of_the_symbol_are_left_alone():
    fake = [move("9", "Q", "A", "500", 1, contract="fake"), move("8", "A", "X", "500", 5, contract="fake")]
    found = rows(run([*fake, move("1", "S", "A", "3", 2), move("2", "A", "X", "3", 3)], ["S", "A"]))
    assert figures(found["X"]) == ["3"] * 5


@pytest.mark.parametrize("category", ["exchange", "mixer", "bridge"])
def test_a_service_ends_the_calculation(category):
    result = run([move("1", "S", "A", "3", 1), move("2", "A", "X", "3", 2)], ["S", "A"], labels={"A": [category]})
    found = rows(result)
    assert set(found) == {"A"} and found["A"]["end"] == "service" and found["A"]["kind"] == "arrived"


def test_older_history_not_read_leaves_only_last_in_first_out():
    found = rows(run(MIXED, ["S", "A"], partly={"A": 1}))
    # The minute-1 row is the edge of what was read, so older money of unknown size may lie below it.
    assert figures(found["X"]) == ["0", None, "5", None, "5"] and found["X"]["not_given_because"] == {"fifo": ["A"], "pro_rata": ["A"]}
    assert figures(found["Y"]) == ["0", None, "5", None, "10"]
    assert "not read in full" in found["X"]["why"]


def test_the_lower_bound_allows_for_unread_money():
    moves = [move("b", "S", "A", "10", 2), move("c", "A", "X", "10", 3)]
    assert rows(run(moves, ["S", "A"]))["X"]["at_least"] == "10"
    assert rows(run([move("z", "Q", "A", "0.1", 1), *moves], ["S", "A"], partly={"A": 1}))["X"]["at_least"] == "0"


def test_money_that_arrived_before_the_part_that_was_read_follows_no_rule():
    result = run(MIXED, ["S", "A"], partly={"A": 3})
    found = rows(result)
    assert figures(found["X"]) == ["0", None, None, None, "5"]
    assert result["assets"][0]["totals"] == {r: {"given": "0", "not_given": "10"} for r in RULES}
    assert result["assets"][0]["limited_wallets"][0]["state"] == "open"


def test_a_history_that_pays_out_more_than_came_in_is_not_called_complete():
    found = run([move("1", "S", "A", "3", 1), move("2", "A", "X", "8", 2)], ["S", "A"])
    assert figures(rows(found)["X"]) == ["0", None, None, None, "3"]
    assert found["assets"][0]["limited_wallets"][0]["state"] == "gap"


def test_a_transfer_only_the_other_side_shows_and_one_without_an_amount_make_a_gap():
    base = [move("1", "S", "A", "3", 1), move("2", "A", "X", "3", 2)]
    assert figures(rows(run([*base, move("3", "Q", "A", None, 3)], ["S", "A"]))["X"])[1:4] == [None] * 3
    trace = {"network": "tron", "seed": "S", "direction": "forward", "nodes": [{"address": a} for a in "SAX"], "target": None,
             "edges": [{"from": "S", "to": "A", "hop": 1, **{k: base[0][k] for k in ("tx_hash", "amount", "asset", "contract", "kind")}}]}
    found = build(trace, {"S": history([{**base[0], "direction": "out"}]), "A": history([{**base[1], "direction": "out"}])}, "Account")
    assert figures(rows(found)["X"])[1:4] == [None] * 3


def test_a_coin_whose_history_the_source_does_not_list_whole_gets_no_rule():
    coin = dict(asset="TRX", contract=None, kind="native")
    found = run([move("1", "S", "A", "3", 1, **coin), move("2", "A", "X", "3", 2, **coin)], ["S", "A"])
    assert figures(rows(found)["X"]) == ["0", None, None, None, "3"] and found["assets"][0]["fees_not_taken_off"]


def test_a_network_that_says_how_far_it_read():
    def evm(token, internal=0):
        moves = [{**move("1", "0xs", "0xa", "3", 1), "block": 10}, {**move("2", "0xa", "0xx", "3", 2), "block": 20}]
        base = [{**m, "direction": "out" if i else "in"} for i, m in enumerate(moves)]
        trace = {"network": "ethereum", "seed": "0xs", "direction": "forward", "target": None, "nodes": [{"address": a} for a in ("0xs", "0xa", "0xx")],
                 "edges": [{"from": "0xs", "to": "0xa", "hop": 1, **{k: moves[0][k] for k in ("tx_hash", "amount", "asset", "contract", "kind")}}]}
        reads = [{"native": 5, "token": token, "internal": internal}]
        return figures(rows(build(trace, {"0xs": history([{**moves[0], "direction": "out"}]), "0xa": history(base, False, read_from=reads)}, "EVM"))["0xx"])
    assert evm(0) == ["3"] * 5                              # the list of tokens ended, although other lists have more
    assert evm(9) == ["0", None, "3", None, "3"]
    assert evm(10) == ["0", None, None, None, "3"]          # the block of the edge may be cut
    assert evm(None) == ["0", None, None, None, "3"]


def test_backward_and_empty_traces_say_why():
    assert run(MIXED, ["S", "A"], direction="backward")["available"] is False
    assert run([MIXED[0]], ["S", "A"])["available"] is False


def test_huge_token_amounts_stay_exact():
    big = "123456789012345678901234567890123456789.000000000000000001"
    found = rows(run([move("1", "S", "A", big, 1), move("2", "A", "X", big, 2)], ["S", "A"]))
    assert figures(found["X"]) == [big] * 5


def test_a_destination_that_was_opened_itself_gets_what_reached_it():
    moves = [move("1", "S", "A", "10", 1), move("2", "A", "B", "7", 2), move("3", "B", "C", "6", 3)]
    entry = run(moves, ["S", "A", "B"], target="B")["assets"][0]
    assert [(r["address"], r["kind"], figures(r)) for r in entry["passed"]] == [("B", "passed", ["7"] * 5)]


def test_many_ends_share_one_row_and_the_sum_stays_whole():
    moves = [move("0", "S", "A", "100", 1), *(move(f"p{i}", "A", f"X{i:03d}", "1", 2 + i) for i in range(60))]
    found = rows(run(moves, ["S", "A"]))
    assert len(found) == 40 and found["rest"]["count"] == 22 and figures(found["rest"]) == ["22"] * 5
    assert sum(Decimal(r["rules"]["fifo"]) for r in found.values()) == 100


# ------------------------------------------------------------------ Bitcoin: several addresses pay together
def btc(tx, inputs, outputs, height, address):
    return utxo_transfers(Bitcoin(), tx, inputs, outputs, address, timestamp=f"2026-01-01T00:{height % 60:02d}:00Z", block=height, status="confirmed",
                          fee=format(Decimal(sum(v for _, v in inputs) - sum(v for _, v in outputs)) / 10**8, "f"))


def run_btc(txs, opened, seed="S", partly=()):
    histories = {w: history([r for tx in txs for r in btc(*tx, w) if r["direction"] in ("in", "out", "self")], w not in partly) for w in opened}
    edges = [{"from": w, "to": r["to_address"], "hop": 1, **{k: r[k] for k in ("tx_hash", "amount", "asset", "contract", "kind")}}
             for w in opened for r in histories[w]["items"] if r["direction"] == "out"]
    names = dict.fromkeys([*opened, *(e["to"] for e in edges)])
    return build({"network": "bitcoin", "seed": seed, "direction": "forward", "nodes": [{"address": a} for a in names], "edges": edges, "target": None}, histories, "UTXO")


M = 10**8


def test_bitcoin_change_fee_and_a_joint_payment():
    txs = [("t1", [("S", 5 * M)], [("A", 4 * M), ("S", M)], 1),                          # 4 traced, no fee
           ("t2", [("A", 4 * M), ("P", 6 * M)], [("X", 7 * M), ("A", M), ("P", M)], 2)]  # A puts in 4 and gets 1 back: 3 of its own. P: 6. Fee 1.
    found = rows(run_btc(txs, ["S", "A"]))
    # 9 went in (3 traced, 6 other) and 9 went out: 7 to X, 1 back to P, 1 fee.
    assert figures(found["X"])[0] == "1" and found["X"]["at_most"] == "3"
    assert found["X"]["rules"]["pro_rata"] == "2.33333333" and figures(found["kept A"]) == ["1"] * 5
    assert "paid by several addresses together" in found["X"]["why"]
    assert figures(found["fees"])[-1] == "1"


def test_bitcoin_start_wallet_counts_only_its_own_share():
    result = run_btc([("t1", [("S", 2 * M), ("P", 8 * M)], [("X", 10 * M)], 1)], ["S"])
    assert result["assets"][0]["traced"] == "2" and figures(rows(result)["X"]) == ["2"] * 5


def test_bitcoin_blocks_order_transfers_when_block_times_run_backwards():
    late, early = btc("t1", [("S", M)], [("A", M)], 100, "A"), btc("t2", [("A", M)], [("X", M)], 101, "A")
    for r in late:
        r["timestamp"] = "2026-01-01T09:00:00Z"
    histories = {"S": history(btc("t1", [("S", M)], [("A", M)], 100, "S")), "A": history([*early, *late])}
    trace = {"network": "bitcoin", "seed": "S", "direction": "forward", "nodes": [{"address": a} for a in "SAX"], "target": None,
             "edges": [{"from": "S", "to": "A", "hop": 1, "tx_hash": "t1", "amount": "1", "asset": "BTC", "contract": None}]}
    assert figures(rows(build(trace, histories, "UTXO"))["X"]) == ["1"] * 5


def test_the_same_bitcoin_payment_seen_from_both_sides_counts_once():
    result = run_btc([("t1", [("S", 3 * M)], [("A", 3 * M)], 1), ("t2", [("A", 3 * M), ("B", M)], [("X", 4 * M)], 2)], ["S", "A", "B"])
    assert figures(rows(result)["X"]) == ["3"] * 5


# ------------------------------------------------------------------ random small ledgers
def check(result):
    """lower <= each rule <= upper; what a rule gives plus what it cannot give is the traced amount."""
    entry = result["assets"][0]
    traced = Decimal(entry["traced"])
    for rule in RULES:
        given = Decimal(0)
        for r in entry["destinations"]:
            value = r["rules"][rule]
            assert (value is None) == (rule in r["not_given_because"])
            if value is not None:
                assert Decimal(r["at_least"]) <= Decimal(value) <= Decimal(r["at_most"]), (rule, r)
                given += Decimal(value)
        assert given == Decimal(entry["totals"][rule]["given"])
        assert given + Decimal(entry["totals"][rule]["not_given"]) == traced
    assert sum(Decimal(r["at_least"]) for r in entry["destinations"]) <= traced <= sum(Decimal(r["at_most"]) for r in entry["destinations"])


def random_moves(rng, count, whole=False):
    """Payments among S, A, B, C and strangers that no wallet pays without having the money."""
    held, moves = {"A": 0, "B": 0, "C": 0}, []
    for i in range(count):
        a = rng.choice(["S", "S", "Q", *held])
        b = rng.choice([x for x in ("A", "B", "C", "X", "Y", "S") if x != a])
        units = rng.randint(1, 4 if whole else 900)
        if a in held:
            if not held[a]:
                continue
            units = min(units, held[a])
            held[a] -= units
        if b in held:
            held[b] += units
        moves.append(move(f"t{i}", a, b, str(units) if whole else str(Decimal(units) / 100), i if rng.random() < 0.8 else max(0, i - 1)))
    return sorted(moves, key=lambda m: m["timestamp"])


def test_random_ledgers_keep_the_bounds_and_the_sum():
    rng, seen = random.Random(7), 0
    for _ in range(400):
        moves = random_moves(rng, rng.randint(3, 22))
        if not any(m["from_address"] == "S" for m in moves):
            continue
        partly = {w: rng.randint(0, 15) for w in "ABC" if rng.random() < 0.3}
        opened = ["S", *(w for w in "ABC" if rng.random() < 0.85)]
        check(run(moves, opened, partly=partly, labels={"C": ["exchange"]} if rng.random() < 0.2 else None))
        seen += 1
    assert seen > 350


def test_the_shared_row_of_small_ends_keeps_the_sum_when_a_rule_is_missing_for_part_of_it():
    moves = [move("0", "S", "A", "60", 1), move("1", "S", "B", "50", 1), *(move(f"a{i}", "A", f"X{i:03d}", "1", 5 + i) for i in range(30)),
             *(move(f"b{i}", "B", f"Y{i:03d}", "1", 5 + i) for i in range(30))]
    result = run(moves, ["S", "A", "B"], partly={"B": 4})
    check(result)
    assert rows(result)["rest"]["rules"]["fifo"] is None and result["assets"][0]["totals"]["fifo"]["given"] not in ("0", "110")


def test_random_joint_bitcoin_payments_keep_the_bounds_and_the_sum():
    rng, seen = random.Random(11), 0
    for _ in range(300):
        held, txs = {"S": 40, "A": 0, "B": 0, "P": 40}, []
        for i in range(rng.randint(2, 10)):
            payers = [a for a in rng.sample(list(held), rng.randint(1, 3)) if held[a]]
            inputs = [(a, rng.randint(1, held[a])) for a in payers]
            if not inputs:
                continue
            left, outputs = sum(v for _, v in inputs), []
            for to in rng.sample(["S", "A", "B", "P", "X", "Y"], rng.randint(1, 3)):
                part = rng.randint(0, left)
                left -= part
                if part:
                    outputs.append((to, part))
            for a, v in inputs:
                held[a] -= v
            for a, v in outputs:
                if a in held:
                    held[a] += v
            txs.append((f"t{i}", inputs, outputs, i + 1))
        # What S and P had at the start came from outside; A and B begin empty, so their history is whole.
        result = run_btc(txs, ["S", *(w for w in "AB" if rng.random() < 0.9)])
        if result["available"] and "traced" in result["assets"][0]:
            check(result)
            seen += 1
    assert seen > 200


def every_split(moves, inner):
    """Lowest and highest traced amount per end over every whole-number split, found by trying all of them."""
    states = {(tuple((w, 0, 0) for w in inner), ()): None}
    for m in moves:
        following = {}
        for wallets, ends in states:
            held, arrived = {w: (t, o) for w, t, o in wallets}, dict(ends)
            a, b, units = m["from_address"], m["to_address"], int(m["amount"])
            parts = [units] if a == "S" else range(units + 1) if a in held else [0]
            for part in parts:
                now, got = dict(held), dict(arrived)
                if a in held:
                    t, o = now[a]
                    if part > t or units - part > o:
                        continue
                    now[a] = (t - part, o - units + part)
                if b in now:
                    now[b] = (now[b][0] + part, now[b][1] + units - part)
                elif part:
                    got[b] = got.get(b, 0) + part
                following[(tuple((w, *now[w]) for w in inner), tuple(sorted(got.items())))] = None
        states = following
    out = {}
    for wallets, ends in states:
        found = {**dict(ends), **{f"kept {w}": t for w, t, _ in wallets}}
        for name in ("X", "Y", "S", *(f"kept {w}" for w in inner)):
            low, high = out.get(name, (10**9, 0))
            out[name] = min(low, found.get(name, 0)), max(high, found.get(name, 0))
    return out


def test_the_range_is_exact_on_small_ledgers():
    rng, seen = random.Random(3), 0
    while seen < 120:
        moves = random_moves(rng, rng.randint(3, 9), whole=True)
        for i, m in enumerate(moves):
            m["timestamp"] = f"2026-01-01T00:{i:02d}:00Z"  # one order only
        if not any(m["from_address"] == "S" for m in moves):
            continue
        found, expected = rows(run(moves, ["S", "A", "B", "C"])), every_split(moves, ["A", "B", "C"])
        for name, (low, high) in expected.items():
            row = found.get(name)
            assert (row is None and high == 0) or (int(Decimal(row["at_least"])), int(Decimal(row["at_most"]))) == (low, high), (name, moves)
        seen += 1


# ------------------------------------------------------------------ through the trace itself
def test_the_trace_uses_both_directions_of_the_histories_it_read(monkeypatch):
    class Fixture(ChainAdapter):
        id, name, symbol, decimals, family = "tron", "Fixture", "TRX", 6, "Account"
        history_note, base_url, sources = "made up", "fixture://", [{"name": "FIXTURE"}]

        def validate(self, address):
            return address

        async def balance(self, address):
            return self.balance_result(address, "0")

        async def history(self, address, limit=50, cursor=None):
            items = [transfer("tron", m["tx_hash"], from_address=m["from_address"], to_address=m["to_address"], amount=m["amount"], asset="USDT", contract=USDT,
                              kind="token", timestamp=m["timestamp"], address=address) for m in MIXED if address in (m["from_address"], m["to_address"])]
            return self.history_result(address, items, complete=True)
    monkeypatch.setattr(trace_module, "get_adapter", lambda _network: Fixture())
    result = asyncio.run(trace_module.trace("tron", "S", max_hops=2, hypotheses=True))
    assert figures(rows(result["fund_flow"])["X"]) == ["0", "0", "5", "2.5", "5"]
    assert "fund_flow" not in asyncio.run(trace_module.trace("tron", "S", max_hops=2))


def test_the_pdf_report_lists_the_range_and_says_which_rules_cannot_be_given(monkeypatch):
    from app.intel import reports
    said, paragraph = [], reports._p
    monkeypatch.setattr(reports, "_p", lambda text, style: said.append(str(text)) or paragraph(text, style))
    trace = {"direction": "forward", "max_hops": 2, "summary": {"addresses": 4, "transfers": 3, "truncated": False}, "edges": [],
             "fund_flow": run(MIXED, ["S", "A"], partly={"A": 1})}
    profile = {"network": "tron", "address": "S", "risk": {}, "balance": {}, "summary": {}}
    pdf, _ = reports.build_pdf(profile, trace=trace)
    assert pdf[:4] == b"%PDF" and "Where the 10 USDT sent by the start wallet can have gone" in said
    assert "Reached X" in said and "cannot be given" in said and any("not read in full" in x for x in said)
