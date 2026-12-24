"""S6.14.06-.07 and S5.10.04-.05: contract control alerts and issuer events. TEST FIXTURE chain reads only."""
import asyncio

import pytest

from app.chains.base import ChainError
from app.db import connect
from app.intel import contract_control as cc, monitoring, watch_targets as wt
from app.intel.alert_triage import guidance_for
from app.intel.mev_proxy import SLOTS
from test_monitoring import INV, alerts  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from test_watch_targets import ETH, _eth_watch

A, B, C = ("0x" + x * 40 for x in "abc")
ROLE = "0x" + "9" * 64
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
MINTED = cc.TRANSFER


def word(address):
    return "0x" + address[2:].rjust(64, "0")


def log(signature, block, args=(), data=(), index=0, address=ETH, tx=None):
    return {"address": address, "topics": [cc.topic(signature), *args], "data": "0x" + "".join(d[2:] for d in data),
            "blockNumber": hex(block), "logIndex": hex(index), "transactionHash": tx or "0x" + f"{block:064x}"}


class Chain:
    def __init__(self):
        self.block, self.owner, self.code, self.slots, self.logs, self.mints = 1000, A, "0x6000", {}, [], []
        self.fail, self.erc721, self.queries, self.oldest = set(), False, [], 0

    async def rpc(self, method, params, cache=True):
        if method in self.fail:
            raise ChainError("TEST FIXTURE read failed")
        if method == "eth_blockNumber":
            return hex(self.block)
        if method == "eth_getCode":
            return self.code
        if method == "eth_getStorageAt":
            return word(self.slots.get(params[1], "0x" + "0" * 40))
        if method == "eth_getBlockByNumber":
            return {"timestamp": hex(1_900_000_000 + int(params[0], 16) * 12)}
        if method == "eth_call":
            if params[0]["data"].startswith("0x01ffc9a7"):
                return "0x" + str(int(self.erc721)).rjust(64, "0")
            if self.owner is None:
                raise ChainError("execution reverted")
            return word(self.owner)
        query = params[0]
        first, last = int(query["fromBlock"], 16), int(query["toBlock"], 16)
        self.queries.append((first, last))
        assert last - first < 10_000
        if first < self.oldest:
            raise ChainError("Archive requests require a personal token")
        rows = self.mints if query["topics"][0] == MINTED else self.logs
        return [r for r in rows if not isinstance(r, dict) or first <= int(r["blockNumber"], 16) <= last]


@pytest.fixture
def watched(monkeypatch):
    chain = Chain()
    monkeypatch.setattr(cc, "get_adapter", lambda network: chain)
    client, wid = _eth_watch()
    assert client.put(f"/api/v1/monitoring/watches/{wid}/targets", json={"contract_control": True}).status_code == 200

    def check():
        return asyncio.run(wt.check_targets(wid, force=True))

    def target():
        return client.get(f"/api/v1/monitoring/watches/{wid}/targets").json()["targets"]["contract_control"]
    return chain, client, wid, check, target


def control(client):
    return [a for a in alerts(client) if a["alert_type"] == "contract_control_changed"]


def test_silent_baseline_then_each_kind_of_change_alerts_once(watched):
    chain, client, _, check, _ = watched
    chain.logs = [log("Paused(address)", 990, data=[word(B)])]  # before the baseline: history, not an alert
    assert check() == 0 and control(client) == []
    chain.block = 1100
    chain.owner = B
    for slot, value in (("eip1967_implementation", B), ("eip1967_admin", C)):
        chain.slots[SLOTS[slot]] = value
    chain.logs = [
        log("OwnershipTransferred(address,address)", 1010, [word(A), word(B)]),
        log("Upgraded(address)", 1011, [word(B)]),
        log("AdminChanged(address,address)", 1012, data=[word(A), word(C)]),
        log("Paused(address)", 1013, data=[word(B)]),
        log("Unpaused(address)", 1014, data=[word(B)]),
        log("RoleGranted(bytes32,address,address)", 1015, [ROLE, word(B), word(A)]),
        log("RoleRevoked(bytes32,address,address)", 1016, [ROLE, word(B), word(A)]),
    ]
    assert check() == 7
    assert check() == 0
    chain.block = 1200
    assert check() == 0
    got = control(client)
    assert len(got) == 7 and all(a["severity"] == "high" for a in got)
    owner = next(a["details"] for a in got if "owner()" in a["title"])
    assert (owner["from"], owner["to"], owner["block"]) == (A, B, 1010) and owner["log_coverage"] == "Blocks 1001-1100 were read."
    assert len(owner["nearby_changes"]) == 6 and "not proof" in owner["timing_note"]
    assert guidance_for("contract_control_changed")["family"] == "control"


def test_a_change_without_an_event_alerts_once_and_a_beacon_change_is_seen(watched):
    chain, client, _, check, _ = watched
    check()
    chain.block, chain.owner = 1100, C
    chain.slots[SLOTS["eip1967_beacon"]] = B
    assert check() == 3  # owner, beacon, and the implementation the beacon now reports
    chain.block = 1200
    assert check() == 0
    titles = sorted(a["title"] for a in control(client))
    assert titles == ["Contract owner() changed", "Contract proxy beacon changed", "Contract proxy implementation changed"]
    assert all("between the last two checks" in a["details"]["time_note"] for a in control(client))


def test_two_changes_close_together_and_large_outgoing_transfers_are_listed(watched):
    chain, client, wid, check, _ = watched
    check()
    chain.block = 1100
    chain.logs = [log("Paused(address)", 1010, data=[word(B)])]
    stamp = "2030-03-17T21:00:00Z"  # inside 24 hours of block 1010's TEST FIXTURE time
    with connect() as db:
        row = db.execute("SELECT * FROM watchlist WHERE id=?", (wid,)).fetchone()
        for direction, tx, at in (("out", "0x1", stamp), ("in", "0x2", stamp), ("out", "0x3", "2029-01-01T00:00:00Z")):
            monitoring._raise_alert(db, row, "large_transaction", "Large", {"direction": direction, "amount": "5", "asset": "ETH",
                                                                            "timestamp": at}, tx)
    check()
    chain.block = 1300
    chain.logs = [log("Unpaused(address)", 1200, data=[word(B)])]
    check()
    second = next(a["details"] for a in control(client) if "Unpaused" in a["title"])
    assert [c["what"] for c in second["nearby_changes"]] == ["Contract event: Paused"]
    assert [t["tx_hash"] for t in second["nearby_large_outgoing"]] == ["0x1"]


def test_a_failed_read_raises_nothing_and_keeps_the_state(watched):
    chain, client, _, check, target = watched
    check()
    chain.block, chain.owner = 1100, B
    for method in ("eth_blockNumber", "eth_getCode", "eth_getStorageAt", "eth_getLogs"):
        chain.fail = {method}
        assert check() == 0 and "failed" in target()["last_error"]
    chain.fail, chain.code = set(), "0x"
    assert check() == 0 and "earlier reading is kept" in target()["last_error"]
    chain.code = "0x6000"
    chain.owner = None  # owner() unreadable: unknown, the earlier owner is kept
    assert check() == 0
    chain.block, chain.owner = 1200, B
    assert check() == 1 and control(client)[0]["details"]["from"] == A


@pytest.mark.parametrize("code", ["0x", "0xef0100" + "a" * 40])
def test_a_wallet_is_explained_as_not_applicable(watched, code):
    chain, client, _, check, target = watched
    chain.code = code
    assert check() == 0 and control(client) == []
    assert "Not applicable" in target()["note"]


def test_malformed_and_hostile_logs_raise_no_alert_and_are_reported(watched):
    chain, client, _, check, target = watched
    check()
    chain.block = 1100
    good = log("Paused(address)", 1010, data=[word(B)])
    chain.logs = [{**good, "address": C}, {**good, "transactionHash": "<img src=x>"}, {**good, "topics": "x"},
                  {**good, "data": "0x" + "<" * 64}, {**good, "removed": True}, {**good, "blockNumber": "0x410", "topics": [None]},
                  log("RoleGranted(bytes32,address,address)", 1011, [ROLE])]
    assert check() == 0 and "malformed" in target()["note"]
    chain.block = 1200
    chain.logs = [log("Paused(address)", 1150, data=[word(B)])] * 3
    assert check() == 1


def test_a_range_that_cannot_all_be_read_is_said_in_the_alert(watched):
    chain, client, _, check, target = watched
    check()
    chain.block, chain.owner, chain.queries = 201_000, B, []
    assert check() == 1
    details = control(client)[0]["details"]
    assert len(chain.queries) == cc.MAX_WINDOWS and details["log_coverage"].startswith("Incomplete. Blocks 1001-")
    assert "were not read" in target()["note"]
    # A node that refuses older ranges: the newest window is still used and the rest is reported.
    chain.block, chain.owner, chain.oldest = 231_000, C, 215_000
    assert check() == 1
    assert control(client)[0]["details"]["log_coverage"].startswith("Incomplete.")


def test_mint_count_alerts_only_when_it_can_be_read_completely(watched):
    chain, client, _, check, target = watched
    chain.erc721 = True
    check()

    def mint(i, block):
        return log("Transfer(address,address,uint256)", block, ["0x" + "0" * 64, word(B), "0x" + f"{i:064x}"], index=i)
    spikes = lambda: [a for a in alerts(client) if a["alert_type"] == "contract_mint_spike"]
    chain.block, chain.mints = 1100, [mint(i, 1050) for i in range(cc.MINT_LIMIT)]
    assert check() == 0
    chain.block, chain.mints = 1200, [mint(i, 1150) for i in range(cc.MINT_LIMIT + 1)]
    assert check() == 1 and spikes()[0]["details"]["mints"] == cc.MINT_LIMIT + 1
    chain.block, chain.mints = 200_000, [mint(i, 199_999) for i in range(500)]
    assert check() == 0 and "Mints since the last check: unknown." in target()["note"] and len(spikes()) == 1


def test_issuer_events_newest_first_bounded_and_incomplete():
    chain = Chain()
    chain.block = 100_000
    at = lambda *a, **k: log(*a, address=USDC, **k)
    chain.logs = [at("Blacklisted(address)", 99_000, [word(B)]),
                  at("Mint(address,address,uint256)", 99_500, [word(A), word(C)], data=["0x" + f"{2_500_000:064x}"]),
                  at("Burn(address,uint256)", 99_600, [word(A)], data=["0x"])]  # malformed: no amount
    chain.logs += [at("Burn(address,uint256)", 90_000 + i, [word(A)], data=["0x" + f"{i:064x}"]) for i in range(30)]
    out = asyncio.run(cc.issuer_events(chain, USDC, "USDC"))
    assert out["state"] == "incomplete" and out["from_block"] == 100_000 - 5 * 9_999 + 1 and out["to_block"] == 100_000
    assert [e["event"] for e in out["events"][:2]] == ["Mint", "Blacklisted"]
    assert out["events"][0]["amount"] == "2.5" and out["events"][0]["address"] == C and out["events"][1]["address"] == B
    assert len(out["events"]) == 2 + cc.ISSUER_PER_EVENT and out["omitted"] == 20 and "malformed" in out["note"]
    chain.oldest = 90_000
    short = asyncio.run(cc.issuer_events(chain, USDC, "USDC"))
    assert short["from_block"] == 90_002 and "could not be read" in short["note"]
    chain.fail = {"eth_getLogs"}
    assert asyncio.run(cc.issuer_events(chain, USDC, "USDC"))["state"] == "unavailable"


def test_only_issuer_listed_ethereum_coins_get_issuer_events():
    assert cc.issuer_symbol("ethereum", "0xdAC17F958D2ee523a2206206994597C13D831ec7") == "USDT"
    assert cc.issuer_symbol("ethereum", USDC) == "USDC"
    assert cc.issuer_symbol("ethereum", A) is None and cc.issuer_symbol("polygon", USDC) is None
