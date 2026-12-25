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
        assert f.lookup(db, "tron", [a])[a]["released_at"] is None and f.lookup(db, "tron", [a])[a]["frozen_at"] == 100


class Grid:
    base_url = "https://grid.test"

    def __init__(self, answers, fail=None):
        self.answers, self.fail, self.asked = answers, fail, []

    async def request(self, method, url, params=None, cache=True, **_k):
        self.asked.append((url, params))
        if self.fail and self.fail in url + str(params):
            raise ValueError("no answer")
        return self.answers(url, params or {})


def test_a_failed_refresh_keeps_the_list_and_says_so(monkeypatch):
    new = wallet(3)

    def answers(url, params):
        rows = [{"block_timestamp": NOW, "transaction_id": "a" * 64, "result": {"_user": "0x" + hashlib.sha256(b"w3").digest()[:20].hex()}}] if params["event_name"] == "AddedBlackList" else []
        return {"data": rows, "meta": {}}
    from app.chains import registry
    monkeypatch.setattr(registry, "get_adapter", lambda _n: Grid(answers, fail="DestroyedBlackFunds"))
    out = asyncio.run(f.refresh())
    with connect() as db:
        assert "no answer" in out["error"] and new not in f.lookup(db, "tron", [new])
        assert f.status(db)["last_read"] is None and "no answer" in f.status(db)["last_error"] and f.status(db)["frozen"] > 9000
    grid = Grid(answers)
    monkeypatch.setattr(registry, "get_adapter", lambda _n: grid)
    assert asyncio.run(f.refresh())["added"] == 1
    assert all(p["min_block_timestamp"] > 1_700_000_000_000 for _u, p in grid.asked)  # only newer events are asked for
    with connect() as db:
        assert f.status(db)["last_error"] is None and f.status(db)["last_read"]


def test_a_frozen_wallet_shows_as_a_label_but_not_in_the_score():
    a, b = wallet(4), wallet(5)
    with connect() as db:
        f.apply(db, {"AddedBlackList": [[a, NOW - 90 * DAY, "b" * 64, None], [b, NOW - 80 * DAY, "c" * 64, None]], "RemovedBlackList": [[b, NOW, "d" * 64, None]]})
        rows = labels.labels_for(db, "tron", [a, b])
        assert labels.labels_for(db, "bitcoin", [a]) == {}
    assert rows[a][0]["category"] == "issuer-freeze" and rows[a][0]["label"].startswith("Frozen by Tether on ") and "b" * 64 in rows[a][0]["source_url"]
    assert rows[b][0]["category"] == "other" and "released on" in rows[b][0]["label"]
    assert set(rows[a][0]) >= {"id", "network", "address", "label", "category", "classification", "source", "source_url", "confidence", "origin", "tenant_id", "analyst_notes"}
    assert "issuer-freeze" in labels.CATEGORIES and "issuer-freeze" not in risk.HIGH_RISK_CATEGORIES  # the owner decides about the score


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
