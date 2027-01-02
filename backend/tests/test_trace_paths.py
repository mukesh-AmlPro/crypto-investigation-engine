"""Where a trace starts, which path it shows and how it goes on (final roadmap, stage 1, W03 and W04). TEST FIXTURE data."""
import asyncio

import pytest

from app.chains.base import ChainAdapter, SourceUnavailable, transfer
from app.intel import path_search, trace, trace_start
from test_case_management import client  # noqa: F401

WALLETS = {n: "0x" + format(i, "040x") for i, n in enumerate("SABCDEFGT", 0x1000)}
S, A, B, C, D, E, F, G, T = (WALLETS[n] for n in "SABCDEFGT")
REAL, FAKE = "0xdac17f958d2ee523a2206206994597c13d831ec7", "0x" + "9" * 40


def at(day):
    return None if day is None else f"2026-01-{day:02d}T00:00:00+00:00"


class Chain(ChainAdapter):
    """moves: (hash, from, to, amount, day) and, if given, asset and contract."""
    id, name, symbol, decimals, family = "ethereum", "Fixture", "ETH", 18, "EVM"
    base_url = "https://fixture.test"

    def __init__(self, moves, cut=(), down=()):
        self.moves, self.cut, self.down, self.asked = moves, set(cut), set(down), []

    def validate(self, a):
        return trace.norm("ethereum", a) if a.startswith("0x") and len(a) == 42 else super().validate(a)

    def source_name(self):
        return "fixture"

    def rows(self, address=None):
        for h, a, b, amount, day, *token in self.moves:
            if address in (None, a, b):
                asset, contract = token or ("ETH", None)
                yield transfer("ethereum", "0x" + format(hash(h) % 2 ** 255, "064x") if not str(h).startswith("0x") else h, from_address=a, to_address=b, amount=str(amount), asset=asset, contract=contract,
                               kind="token" if contract else "native", timestamp=at(day), block=day, status="success", address=address)

    async def history(self, address, limit=50, cursor=None):
        self.asked.append(address)
        if address in self.down:
            raise SourceUnavailable("down")
        rows = [r for r in self.rows(address) if not (address in self.cut and r["direction"] == "out")]
        return self.history_result(address, rows, complete=address not in self.cut)

    async def transaction(self, tx_hash):
        rows = [r for r in self.rows() if r["tx_hash"] == tx_hash]
        return self.tx_result(tx_hash, timestamp=rows[0]["timestamp"] if rows else None, block=1, transfers=rows)


def run(monkeypatch, moves, chain=None, **settings):
    chain = chain or Chain(moves)
    for module in (trace, trace_start):
        monkeypatch.setattr(module, "get_adapter", lambda n: chain)
    settings = {"direction": "forward", "max_hops": 4, **settings}
    return asyncio.run(trace.trace("ethereum", S, **settings))


def graph(edges, seed="S", direction="both", labels=None):
    names = {x for e in edges for x in e[:2]}
    return {"seed": seed, "direction": direction, "filters": {}, "nodes": [{"address": n, "history_coverage": "COMPLETE", "labels": (labels or {}).get(n, [])} for n in names],
            "edges": [{"from": a, "to": b, "amount": amount, "timestamp": at(day), "asset": "ETH", "contract": None, "tx_hash": f"{a}{b}{day}", "status": "success"} for a, b, amount, day in edges]}


# ---------------------------------------------------------------- the best supported path (T01-07)
def test_the_shortest_way_loses_to_the_better_supported_one():
    """S→A→T is short, and A sends on more than came in (Low). S→B→C→T is longer and every step fits."""
    found, cut = path_search.best(graph([("S", "A", "1", 1), ("A", "T", "50", 2), ("S", "B", "9", 1), ("B", "C", "8", 2), ("C", "T", "7", 3)]), {"T"}, 5)
    assert not cut and found["T"]["path"] == ["S", "B", "C", "T"] and (found["T"]["cost"], found["T"]["weakest"]) == (0, 3)
    short, _ = path_search.best(graph([("S", "A", "1", 1), ("A", "T", "50", 2), ("S", "B", "9", 1), ("B", "C", "8", 2), ("C", "T", "7", 3)]), {"T"}, 2)
    assert short["T"]["path"] == ["S", "A", "T"] and (short["T"]["cost"], short["T"]["weakest"]) == (2, 1)


def test_the_weakest_step_counts_before_the_sum():
    """One step without any support (cost 3) is worse than two steps that are only mixed (cost 1 each)."""
    edges = [("S", "A", "5", 1), ("A", "T", "4", None), ("S", "B", "5", 1), ("X", "B", "1", 1), ("B", "C", "4", 2), ("Y", "C", "1", 1), ("C", "T", "3", 3)]
    found = path_search.best(graph(edges), {"T"}, 5)[0]["T"]
    assert found["path"] == ["S", "B", "C", "T"] and (found["cost"], found["weakest"]) == (2, 2)


def test_money_can_come_back_to_the_start_and_an_impossible_order_is_no_path():
    back = path_search.best(graph([("T", "A", "5", 1), ("A", "S", "4", 2)]), {"T"}, 3)[0]["T"]
    assert back["path"] == ["S", "A", "T"] and back["flow"] == "to_seed"
    wrong = graph([("S", "A", "5", 9), ("A", "T", "4", 2)])
    assert path_search.best(wrong, {"T"}, 3)[0] == {} and path_search.why_none(wrong, ["S", "A", "T"]) == path_search.WRONG_ORDER
    shared = graph([("S", "A", "5", 1), ("T", "A", "4", 2)])
    assert path_search.best(shared, {"T"}, 3)[0] == {} and path_search.why_none(shared, ["S", "A", "T"]) == path_search.NO_WAY


def test_every_answer_agrees_with_trying_all_paths():
    import itertools
    import random

    from app.intel.path_confidence import HIGH
    for number in range(60):
        rng = random.Random(number)
        names = "SABCT"
        edges = [(a, b, str(rng.randint(1, 9)), rng.choice([None, *range(1, 9)])) for a, b in itertools.permutations(names, 2) if rng.random() < 0.55]
        edges = [e for i, e in enumerate(edges) if f"{e[0]}{e[1]}{e[3]}" not in {f"{x[0]}{x[1]}{x[3]}" for x in edges[:i]}]
        if not any("T" in e[:2] for e in edges) or not any("S" in e[:2] for e in edges):
            continue
        g = path_search._Graph(graph(edges))
        ranks = []
        for way in itertools.chain.from_iterable(itertools.permutations("ABC", n) for n in range(4)):
            for path in (("S", *way, "T"), ("T", *way, "S")):
                legs = [[i for i, r in enumerate(g.rows) if (r[0]["from"], r[0]["to"]) == pair] for pair in zip(path, path[1:])]
                for chain in itertools.product(*legs):
                    costs = [0, *(g.link(a, b) for a, b in zip(chain, chain[1:]))]
                    if None not in costs:
                        ranks.append((max(costs), sum(costs), len(path)))
        found = path_search.best(graph(edges), {"T"}, 4)[0].get("T")
        assert (None if not ranks else min(ranks)) == (found and (HIGH - found["weakest"], found["cost"], len(found["path"]))), edges


def test_a_search_that_is_too_large_says_so(monkeypatch):
    monkeypatch.setattr(path_search, "MAX_LINKS", 1)
    result = {**graph([("S", "A", "5", 1), ("A", "B", "4", 2), ("B", "T", "3", 3)]), "target": "T", "exposures": [], "limitations": []}
    path_search.apply(result, {"T": ["S", "A", "B", "T"]}, 4)
    assert result["path_to_target"] == ["S", "A", "B", "T"] and "too many transfers" in result["limitations"][0]


# ---------------------------------------------------------------- both ends (T01-08)
def test_a_payment_on_an_unread_page_of_a_busy_wallet_is_found_from_the_target(monkeypatch):
    moves = [("1", S, A, 5, 1), ("2", A, T, 4, 2)]
    chain = Chain(moves, cut=[A])  # A's own history does not show what it sent
    r = run(monkeypatch, moves, chain, target=T)
    assert r["target_found"] and r["path_to_target"] == [S, A, T] and T in chain.asked
    assert r["target_history"]["address"] == T and r["record_reconciliation"]["complete"]
    assert [e["hop"] for e in r["edges"]] == [1, 2] and not r["summary"]["truncated"]


def test_the_target_side_respects_the_hops_and_the_time_order(monkeypatch):
    moves = [("1", S, A, 5, 5), ("2", A, T, 4, 2)]
    r = run(monkeypatch, moves, Chain(moves, cut=[A]), target=T)
    assert not r["target_found"] and r["path_to_target"] is None and r["record_reconciliation"]["time_order_records"] == 1
    far = [("1", S, A, 5, 1), ("2", A, B, 5, 2), ("3", B, T, 4, 3)]
    r = run(monkeypatch, far, Chain(far, cut=[B]), target=T, max_hops=2)
    assert not r["target_found"] and r["record_reconciliation"]["target_side_records"] == 1 and r["record_reconciliation"]["complete"]


def test_two_wallets_that_paid_the_same_third_one_are_connected_and_no_path(monkeypatch):
    moves = [("1", S, A, 5, 1), ("2", T, A, 4, 2)]
    r = run(monkeypatch, moves, target=T, direction="both")
    assert not r["target_found"] and r["target_connection"] == {"path": [S, A, T], "reason": path_search.NO_WAY}
    assert r["target_confidence"] is None


def test_a_flagged_wallet_that_is_only_connected_is_no_indirect_exposure(monkeypatch):
    def labels(db, network, addresses, tenant_id="default", **more):
        return {a: [{"label": "TEST FIXTURE", "category": "hack", "classification": "OFFICIALLY CONFIRMED"}] for a in addresses if a in (T, D)}
    monkeypatch.setattr(trace, "labels_for", labels)
    moves = [("1", S, A, 5, 1), ("2", T, A, 4, 2), ("3", A, D, 3, 3)]
    found = {x["address"]: x for x in run(monkeypatch, moves, direction="both", max_hops=2)["exposures"]}
    assert found[T]["exposure"] == "Connection only" and found[T]["connection_note"] == path_search.NO_WAY
    assert found[D]["exposure"] == "Indirect exposure" and found[D]["flow"] == "from_seed" and found[D]["path"] == [S, A, D]


# ---------------------------------------------------------------- the start (T01-01)
TX = "0x" + "7" * 64


def start(monkeypatch, moves, direction="forward", value=TX):
    monkeypatch.setattr(trace_start, "get_adapter", lambda n: Chain(moves))
    return asyncio.run(trace_start.from_transaction("ethereum", value, direction))


def test_a_transaction_is_a_start_and_sets_the_time(monkeypatch):
    found = start(monkeypatch, [(TX, S, A, 5, 3)])
    assert (found["seed"], found["date_from"], found["transaction"]["tx_hash"]) == (A, at(3), TX) and "date_to" not in found
    back = start(monkeypatch, [(TX, S, A, 5, 3)], "backward")
    assert (back["seed"], back["date_to"]) == (S, at(3))
    assert start(monkeypatch, [], value=S) is None


def test_a_transaction_with_several_receivers_asks(monkeypatch):
    with pytest.raises(trace_start.ChoiceNeeded) as asked:
        start(monkeypatch, [(TX, S, A, 5, 3), (TX, S, B, 6, 3)])
    detail = asked.value.detail()
    assert detail["code"] == "choose_seed" and [c["address"] for c in detail["choices"]] == [A, B] and detail["date_from"] == at(3)
    with pytest.raises(Exception, match="nothing to follow"):
        start(monkeypatch, [(TX, S, A, 5, None)])
    with pytest.raises(ValueError):
        start(monkeypatch, [], value="0x1234")


# ---------------------------------------------------------------- the token (T01-01)
def test_a_listed_symbol_means_the_listed_contract_only(monkeypatch):
    moves = [("1", S, A, 5, 1, "USDT", REAL), ("2", S, B, 900, 1, "USDT", FAKE), ("3", S, C, 1, 1)]
    r = run(monkeypatch, moves, asset="USDT", max_hops=1)
    assert [e["to"] for e in r["edges"]] == [A] and r["filters"]["asset_contracts"]["contracts"] == [REAL]
    assert [e["to"] for e in run(monkeypatch, moves, asset=FAKE, max_hops=1)["edges"]] == [B], "a contract that is named is followed, whatever it is"
    assert [e["to"] for e in run(monkeypatch, moves, asset="eth", max_hops=1)["edges"]] == [C]


def test_an_unlisted_symbol_with_two_contracts_asks_and_with_one_is_kept(monkeypatch):
    one, two = "0x" + "5" * 40, "0x" + "6" * 40
    with pytest.raises(trace_start.ChoiceNeeded) as asked:
        run(monkeypatch, [("1", S, A, 5, 1, "ABC", one), ("2", S, B, 5, 1, "ABC", two)], asset="ABC")
    assert {c["contract"] for c in asked.value.choices} == {one, two}
    r = run(monkeypatch, [("1", S, A, 5, 1, "ABC", one), ("2", A, B, 4, 2, "ABC", two), ("3", A, C, 4, 2, "ABC", one)], asset="ABC")
    assert [e["to"] for e in r["edges"]] == [A, C]


# ---------------------------------------------------------------- going on (T07-03)
LINE = [("1", S, A, 9, 1), ("2", A, B, 8, 2), ("3", B, C, 7, 3), ("4", C, D, 6, 4)]


def test_a_trace_goes_on_without_reading_twice_and_gives_the_whole_result(monkeypatch):
    chain, kept = Chain(LINE), {}
    first = run(monkeypatch, LINE, chain, max_addresses=2, kept=kept)
    assert first["summary"]["truncated"] and trace_start.unopened(first) == 1 and set(kept) == {S, A}
    second = run(monkeypatch, LINE, chain, max_addresses=2, kept=kept)
    whole = run(monkeypatch, LINE, Chain(LINE))
    assert chain.asked == [S, A, B, C] and [e["tx_hash"] for e in second["edges"]] == [e["tx_hash"] for e in whole["edges"]]
    assert second["summary"]["expanded"] == 4 and not second["summary"]["truncated"] and trace_start.unopened(second) == 0


def test_only_the_same_person_with_the_same_settings_can_go_on_and_errors_are_read_again():
    keeper, good = trace_start._Kept(), {"errors": [], "truncation_reasons": [], "items": [1]}
    histories = {"a": good, "b": {**good, "errors": [1]}, "c": {**good, "truncation_reasons": ["address_time_budget_exhausted"]}}
    me, settings = {"id": "u1", "tenant_id": "t"}, {"seed": "a"}
    key = keeper.put(me, settings, histories)["id"]
    assert keeper.take(key, {"id": "u2", "tenant_id": "t"}, settings) is None and keeper.take(key, {"id": "u1", "tenant_id": "x"}, settings) is None
    with pytest.raises(ValueError, match="settings changed"):
        keeper.take(key, me, {"seed": "b"})
    assert set(keeper.take(key, me, settings)) == {"a"} and keeper.take(key, me, settings) is None
    for _ in range(trace_start.KEEP_TRACES + 5):
        keeper.put(me, settings, histories)
    assert len(keeper.items) == trace_start.KEEP_TRACES
    for item in keeper.items.values():
        item["at"] -= trace_start.KEEP_SECONDS + 1
    keeper.put(me, settings, histories)
    assert len(keeper.items) == 1


def test_the_route_offers_choices_and_goes_on(client, monkeypatch):  # noqa: F811
    from app.auth import get_current_user
    from app.main import app
    from test_trace_cost import OWNER
    moves = [*LINE, (TX, E, F, 1, 1), (TX, E, G, 1, 1)]
    chain = Chain(moves)
    for module in (trace, trace_start):
        monkeypatch.setattr(module, "get_adapter", lambda n: chain)
    app.dependency_overrides[get_current_user] = lambda: OWNER
    url, body = "/api/v1/intel/trace", {"network": "ethereum", "seed": S, "max_hops": 4, "max_addresses": 2}
    first = client.post(url, json=body).json()
    assert first["resume"]["unopened"] == 1
    assert client.post(url, json={**body, "max_hops": 3, "resume": first["resume"]["id"]}).status_code == 422
    second = client.post(url, json={**body, "resume": first["resume"]["id"]}).json()
    assert second["resume"] is None and second["summary"]["expanded"] == 4
    assert client.post(url, json={**body, "resume": first["resume"]["id"]}).status_code == 410
    asked = client.post(url, json={**body, "seed": TX})
    assert asked.status_code == 409 and [c["address"] for c in asked.json()["detail"]["choices"]] == [F, G]
    only = client.post(url, json={**body, "seed": TX, "direction": "backward"}).json()
    assert only["started_from"]["tx_hash"] == TX and only["seed"] == E
