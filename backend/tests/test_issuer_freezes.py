"""S7.18.03: wallets that Tether froze, and the comparison with them. Addresses in the made-up histories are invented."""
import asyncio
import gzip
import hashlib
import json
from pathlib import Path

import pytest

from app.chains.validation import b58encode, validate
from app.db import connect
from app.intel import freeze_similarity as fs, issuer_freezes as f, labels, risk

DAY = 86_400_000
NOW = 1_798_000_000_000


def wallet(n: int) -> str:
    raw = b"\x41" + hashlib.sha256(f"w{n}".encode()).digest()[:20]
    return b58encode(raw + hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4])


def test_the_bundled_list_is_whole_and_valid():
    rows = [line.split("\t") for line in gzip.decompress(f.BUNDLE.read_bytes()).decode("ascii").splitlines()]
    assert len(rows) == len({r[0] for r in rows}) > 9000 and all(len(r) == len(f.COLUMNS) for r in rows)
    assert all(validate("tron", r[0]) == r[0] and len(r[2]) == 64 and int(r[1]) > 1_590_000_000_000 for r in rows)
    assert all(int(r[3]) >= int(r[1]) for r in rows if r[3]) and sum(bool(r[3]) for r in rows) > 900


def test_events_are_folded_in_order_and_reading_them_twice_changes_nothing():
    a, b = wallet(1), wallet(2)
    events = {"AddedBlackList": [[a, 100, "t1", None], [b, 110, "t2", None]], "RemovedBlackList": [[a, 200, "t3", None], [wallet(9), 5, "x", None]],
              "DestroyedBlackFunds": [[b, 300, "t4", "5000000"], [b, 310, "t5", "1000000"]]}
    rows = f.fold(events)
    assert rows[a]["released_at"] == 200 and rows[b]["destroyed_units"] == "6000000" and set(rows) == {a, b}
    assert f.fold({**events, "AddedBlackList": [*events["AddedBlackList"], [a, 250, "t6", None]]})[a]["released_at"] is None
    with connect() as db:
        assert f.apply(db, events) == {"added": 2, "changed": 3}
        assert f.apply(db, events) == {"added": 0, "changed": 0}
        assert db.execute("SELECT destroyed_units FROM issuer_freezes WHERE address=?", (b,)).fetchone()[0] == "6000000"
        assert f.apply(db, {"AddedBlackList": [[a, 400, "t7", None]]})["changed"] == 1
        assert f.lookup(db, "tron", [a])[a][0]["released_at"] is None and f.lookup(db, "tron", [a])[a][0]["frozen_at"] == 100


class Grid:
    base_url = "https://grid.test"

    def __init__(self, answers, fail=None):
        self.answers, self.fail, self.asked = answers, fail, []

    async def request(self, method, url, params=None, cache=True, **_k):
        self.asked.append((url, params))
        if self.fail and self.fail in url + str(params):
            raise ValueError("no answer")
        return self.answers(url, params or {})


def only_tron(monkeypatch):
    monkeypatch.setattr(f, "SOURCES", f.SOURCES[:1])


def tron_state(db):
    return next(x for x in f.status(db)["sources"] if x["network"] == "tron")


def test_a_failed_refresh_keeps_the_list_and_says_so(monkeypatch):
    new = wallet(3)

    def answers(url, params):
        rows = [{"block_timestamp": NOW, "transaction_id": "a" * 64, "result": {"_user": "0x" + hashlib.sha256(b"w3").digest()[:20].hex()}}] if params["event_name"] == "AddedBlackList" else []
        return {"data": rows, "meta": {}}
    from app.chains import registry
    only_tron(monkeypatch)
    monkeypatch.setattr(registry, "get_adapter", lambda _n: Grid(answers, fail="DestroyedBlackFunds"))
    out = asyncio.run(f.refresh())
    with connect() as db:
        assert "no answer" in out["errors"][0] and new not in f.lookup(db, "tron", [new])
        assert tron_state(db)["last_read"] is None and "no answer" in tron_state(db)["last_error"] and tron_state(db)["frozen"] > 9000
        assert len(f.due(db)) == 1  # tried again in the next round
    grid = Grid(answers)
    monkeypatch.setattr(registry, "get_adapter", lambda _n: grid)
    assert asyncio.run(f.refresh())["added"] == 1
    assert all(p["min_block_timestamp"] > 1_700_000_000_000 for _u, p in grid.asked)  # only newer events are asked for
    with connect() as db:
        assert tron_state(db)["last_error"] is None and tron_state(db)["last_read"] and f.due(db) == []


def log(address, block, tx, *, indexed=False, units=None, index=0, topic="t"):
    word = "0" * 24 + address[2:]
    return {"address": "0xc", "topics": [topic, "0x" + word] if indexed else [topic], "data": "0x" if indexed else "0x" + word + (hex(units)[2:].rjust(64, "0") if units else ""),
            "blockNumber": hex(block), "timeStamp": hex(1_700_000_000 + block), "transactionHash": tx, "logIndex": hex(index) if index else "0x"}


class Explorer:
    """An Etherscan-style log search: ascending, at most ``size`` rows from a block on."""
    etherscan_key, chain_id, history_kind, history_url = "k", 1, "blockscout", "https://scout.test"

    def __init__(self, logs, size=1000, broken=()):
        self.logs, self.size, self.broken, self.asked = logs, size, broken, []

    async def rpc(self, method, _params, cache=True):
        assert method == "eth_blockNumber"
        return hex(5000)

    async def request(self, _method, url, params=None, source=None, **_k):
        self.asked.append((source, params["topic0"], params["fromBlock"]))
        if source in self.broken:
            return {"status": "0", "message": "NOTOK", "result": "Max rate limit reached"}
        rows = [x for x in self.logs if x["topics"][0] == params["topic0"] and int(x["blockNumber"], 16) >= params["fromBlock"] and params["address"] == x.get("contract", params["address"])]
        rows = sorted(rows, key=lambda x: int(x["blockNumber"], 16))[:self.size]
        return {"status": "1" if rows else "0", "message": "OK" if rows else "No records found", "result": rows}


def test_ethereum_logs_are_read_whole_over_pages_or_not_at_all(monkeypatch):
    monkeypatch.setattr(f, "LOGS_PER_PAGE", 3)
    people = ["0x" + f"{i:040x}" for i in range(1, 9)]
    logs = [log(a, 10 + i // 2, f"0x{i}", index=i) for i, a in enumerate(people)]
    explorer = Explorer(logs, size=3)
    rows = asyncio.run(f.read_logs(explorer, "0xc", "t", 0))
    assert [r[0] for r in sorted(rows)] == people and explorer.asked[1][2] > 0
    second = Explorer(logs, size=3, broken=("Etherscan API V2",))
    assert len(asyncio.run(f.read_logs(second, "0xc", "t", 0))) == 8 and {a[0] for a in second.asked} == {"Etherscan API V2", "Blockscout"}
    for bad in (Explorer(logs, broken=("Etherscan API V2", "Blockscout")), Explorer([*logs, {**logs[0], "data": "0x12", "transactionHash": "0xz", "blockNumber": hex(99)}], size=3),
                Explorer([log(a, 10, f"0x{i}", index=i) for i, a in enumerate(people)], size=3)):  # refused; unreadable; more events in one block than one page holds
        with pytest.raises(ValueError):
            asyncio.run(f.read_logs(bad, "0xc", "t", 0))


def test_one_address_can_be_frozen_by_tether_and_circle(monkeypatch):
    from app.chains import registry
    from app.intel.safe_monitor import to_checksum
    who, topics = "0x" + "ab12" * 10, [x["topics"] for x in f.SOURCES[1:3]]
    logs = [{**log(who, 100, "0x" + "1" * 64, topic=topics[0]["AddedBlackList"]), "contract": f.SOURCES[1]["contract"]},
            {**log(who, 120, "0x" + "2" * 64, topic=topics[0]["DestroyedBlackFunds"], units=7_000_000), "contract": f.SOURCES[1]["contract"]},
            {**log(who, 110, "0x" + "3" * 64, indexed=True, topic=topics[1]["AddedBlackList"]), "contract": f.SOURCES[2]["contract"]},
            {**log(who, 130, "0x" + "4" * 64, indexed=True, topic=topics[1]["RemovedBlackList"]), "contract": f.SOURCES[2]["contract"]}]
    explorer = Explorer(logs)
    monkeypatch.setattr(f, "SOURCES", f.SOURCES[1:])
    monkeypatch.setattr(registry, "get_adapter", lambda _n: explorer)
    assert asyncio.run(f.refresh()) == {"added": 2, "changed": 2, "errors": []}
    with connect() as db:
        rows = labels.labels_for(db, "ethereum", [to_checksum(who)])[to_checksum(who)]
        assert f.due(db) == []
        db.execute("UPDATE issuer_freeze_reads SET read_at='2026-01-01T00:00:00+00:00'")
    assert [r["label"] for r in rows] == ["Frozen by Tether (USDT) on 2023-11-14, 7 USDT destroyed on 2023-11-14", "Frozen by Circle (USDC) on 2023-11-14, released on 2023-11-14"]
    assert [r["category"] for r in rows] == ["issuer-freeze", "other"] and rows[0]["source_url"] == "https://etherscan.io/tx/0x" + "1" * 64 and len({r["id"] for r in rows}) == 2
    explorer.asked.clear()
    assert asyncio.run(f.refresh())["added"] == 0 and all(a[2] == 4900 for a in explorer.asked)  # only the newest blocks the second time


def test_a_frozen_wallet_shows_as_a_label_with_its_transaction():
    a, b = wallet(4), wallet(5)
    with connect() as db:
        f.apply(db, {"AddedBlackList": [[a, NOW - 90 * DAY, "b" * 64, None], [b, NOW - 80 * DAY, "c" * 64, None]], "RemovedBlackList": [[b, NOW, "d" * 64, None]]})
        rows = labels.labels_for(db, "tron", [a, b])
        assert labels.labels_for(db, "bitcoin", [a]) == {}
    assert rows[a][0]["category"] == "issuer-freeze" and rows[a][0]["label"].startswith("Frozen by Tether (USDT) on ") and "b" * 64 in rows[a][0]["source_url"]
    assert rows[b][0]["category"] == "other" and "released on" in rows[b][0]["label"]
    assert set(rows[a][0]) >= {"id", "network", "address", "label", "category", "classification", "source", "source_url", "confidence", "origin", "tenant_id", "analyst_notes"}
    assert "issuer-freeze" in labels.CATEGORIES


FROZEN = {"label": "Frozen by Tether (USDT) on 2026-01-01", "category": "issuer-freeze", "classification": "INDEPENDENTLY VERIFIED", "source": "Events of the USDT contract"}


def score(own=(), counterparties=None, exposed=()):
    return risk.wallet_risk(sanctions={"classification": "No match found", "dataset_available": True}, exposure={"direct_sanctioned": [], "direct_high_risk": list(exposed)}, behaviour=None,
                            labels=list(own), counterparty_labels=counterparties or {}, coverage={"transfers": 80, "complete_history": True}, counterparties=["a", "b", "c"], last_seen=None)


def test_risk_06_a_frozen_wallet_is_high_and_dealing_with_one_only_adds_a_little():
    """Decision of the owner of 2026-12-25."""
    clean, own = score(), score([FROZEN])
    dealt = score(counterparties={"a": [FROZEN]}, exposed=[{"address": "a", "freeze_only": True}])
    mixed = score(counterparties={"a": [FROZEN]}, exposed=[{"address": "a", "freeze_only": True}, {"address": "b"}])
    assert own["band"] == "High" and own["score"] == 60 and "Frozen by Tether" in own["overrides"][0]
    assert clean["band"] == dealt["band"] == "Low" and 0 < dealt["score"] - clean["score"] < 15 and dealt["overrides"] == []
    assert "1 counterparties that Tether or Circle froze" in next(x for x in dealt["factors"] if x["factor"] == "exposure")["explanation"]
    assert mixed["band"] == "Medium"  # another high-risk counterparty keeps its minimum
    screened = {"a": {"classification": "No match found"}, "b": {"classification": "No match found"}}
    tx = risk.transaction_risk([{"from_address": "a", "to_address": "b"}], screened, labels={"b": [FROZEN]})
    assert tx["score"] == 30 and tx["band"] == "Medium"
    trace = {"seed": "s", "nodes": [{"address": "x", "labels": [FROZEN]}], "edges": [{"from": "s", "to": "m", "amount": "10", "asset": "USDT", "tx_hash": "1"}, {"from": "m", "to": "x", "amount": "10", "asset": "USDT", "tx_hash": "2"}],
             "exposures": [{"address": "x", "exposure": "Indirect exposure", "sanctions": "No match found", "path": ["s", "m", "x"], "hop": 2, "labels": []}]}
    assert risk.summarize_trace_exposure(trace)["value_weighted_score"] == 27.0


def test_screening_names_a_freeze_without_calling_it_illicit(monkeypatch):
    from app.intel import screening
    me, frozen = wallet(20), wallet(21)
    with connect() as db:
        f.apply(db, {"AddedBlackList": [[frozen, NOW - 90 * DAY, "9" * 64, None]]})
    monkeypatch.setattr(screening.sanctions, "snapshot_state", lambda _db: {"last_successful_update": {"id": "v"}, "stale": False, "last_failed_update": None})

    class Chain:
        async def history(self, address, _limit):
            return {"items": [{"tx_hash": "t1", "direction": "out", "from_address": address, "to_address": frozen, "amount": "5", "asset": "USDT", "kind": "token"}], "complete_history": True, "next_cursor": None}
    own = asyncio.run(screening.screen_one("tron", frozen, Chain(), check_exposure=False))
    dealt = asyncio.run(screening.screen_one("tron", me, Chain()))
    assert own["status"] == "High-Risk Exposure" and "no court finding" in " ".join(own["reasons"])
    assert dealt["status"] == "Suspicious / Under Review" and "Dealt with 1 address(es) that Tether or Circle froze." in dealt["reasons"]
    assert dealt["frozen_interactions"][0]["address"] == frozen and dealt["frozen_interactions"][0]["transactions"] == ["t1"]


def history(address, payments, created=NOW - 10 * DAY, contract=False):
    def answers(url, _params):
        if url.endswith("/transactions/trc20"):
            return {"data": [{"type": "Transfer", "block_timestamp": NOW - age, "from": address if out else other, "to": other if out else address, "value": str(int(usdt * 1e6)),
                              "token_info": {"address": f.CONTRACT}} for other, usdt, out, age in payments]}
        if url.endswith("/transactions"):
            return {"data": []}
        return {"data": [{"create_time": created, "type": "Contract" if contract else "Normal"}]}
    return Grid(answers)


def test_the_comparison_shows_reasons_both_ways_and_refuses_what_was_not_measured():
    me, frozen, other = wallet(10), wallet(11), wallet(12)
    with connect() as db:
        f.apply(db, {"AddedBlackList": [[frozen, NOW - 60 * DAY, "e" * 64, None]]})
    marked = asyncio.run(fs.assess(history(me, [(frozen, 5000, False, 3 * DAY), (other, 100, False, 5 * DAY), (other, 90, False, 6 * DAY)]), me, NOW))
    assert marked["state"] == "marked" and marked["points"] >= marked["limit"] and marked["frozen_counterparty_count"] == 1
    assert marked["frozen_counterparties"][0]["received_from"] == 5000 and "Tether has frozen" in marked["for"][0]["signal"]
    assert marked["for"] and marked["against"] and "not a finding" in marked["note"] and "not part of the risk score" in marked["note"]
    # A freeze that came after the payments were read must not count: that would be knowledge of the future.
    late = {"frozen": NOW + DAY}
    w = asyncio.run(fs.read_wallet(lambda p, **k: history(me, [(frozen, 5000, False, 3 * DAY)] * 3).request("GET", p, k), me, NOW))
    assert fs.signals(w, {frozen: late["frozen"]})["paid_or_was_paid_by_a_wallet_already_frozen"] is False
    few = asyncio.run(fs.assess(history(me, [(frozen, 5000, False, DAY)]), me, NOW))
    small = asyncio.run(fs.assess(history(me, [(other, 10, False, DAY)] * 4), me, NOW))
    code = asyncio.run(fs.assess(history(me, [(other, 1000, False, DAY)] * 4, contract=True), me, NOW))
    assert [x["state"] for x in (few, small, code)] == ["not_comparable"] * 3 and few["frozen_counterparty_count"] == 1 and "points" not in few
    own = asyncio.run(fs.assess(history(frozen, []), frozen, NOW))
    assert own["state"] == "already_frozen" and own["own_freeze"]["frozen"]
    with pytest.raises(ValueError):
        asyncio.run(fs.assess(Grid(lambda *_a: {"error": "x"}), me, NOW))


def test_the_shown_figures_are_the_measured_ones():
    root = Path(__file__).resolve().parents[2]
    bench, model = json.loads((root / "docs/benchmarks/frozen_wallets.json").read_text()), fs.model()
    assert model["points"] == bench["weights"] and model["limit"] == bench["limit"] and set(model["points"]) == set(fs.NAMES)
    for name, shown in model["measured"].items():
        assert shown == {k: bench["results"][name][k] for k in shown}
    text = (root / "docs/benchmarks/README.md").read_text(encoding="utf-8")
    final, older = model["measured"]["final_half"], model["measured"]["one_year_older"]
    assert f"{final['frozen_marked']} of {final['frozen']}" in text and f"{older['ordinary_marked']} of {older['ordinary']}" in text
