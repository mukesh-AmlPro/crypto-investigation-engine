"""S6.13: unusually large moves of a watched bridge or entity, and NFT royalty and ERC-1155 mints. TEST FIXTURE chain reads only."""
import asyncio

import pytest

from app.chains.base import ChainError
from app.db import connect
from app.intel import big_moves as bm, contract_control as cc, watch_targets as wt
from app.intel.alert_triage import guidance_for
from app.intel.asset_registry import issuer_asset_records
from app.intel.labels import add_label
from test_contract_control import A, B, C, Chain as ControlChain, word
from test_monitoring import INV, alerts  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from test_watch_targets import ETH, _eth_watch

USDC = next(r["identifier"].lower() for r in issuer_asset_records() if r["network"] == "ethereum" and r["symbol"] == "USDC")
TOKEN = "0x" + "7" * 40


class Chain:
    symbol = "ETH"

    def __init__(self):
        self.block, self.logs, self.balances, self.held, self.fail, self.oldest, self.code, self.queries = 100_000, [], {}, {}, set(), 0, "0x6000", []

    async def _token_meta(self, token):
        return ("USDC", 6) if token == USDC else ("TKN", 0)

    async def rpc(self, method, params, cache=True):
        if method in self.fail:
            raise ChainError("TEST FIXTURE read failed")
        if method == "eth_blockNumber":
            return hex(self.block)
        if method == "eth_getCode":
            return self.code
        if method == "eth_getBlockByNumber":
            return {"timestamp": hex(1_900_000_000)}
        if method == "eth_getBalance":
            return hex(self.balances.get(params[0], 0))
        if method == "eth_call":
            value = self.held.get((params[0]["to"], "0x" + params[0]["data"][-40:]), 0)
            if value is None:
                raise ChainError("TEST FIXTURE read failed")
            return f"0x{value:064x}"
        q = params[0]
        first, last = int(q["fromBlock"], 16), int(q["toBlock"], 16)
        self.queries.append(q)
        assert last - first < 10_000
        if first < self.oldest:
            raise ChainError("Archive requests require a personal token")
        return [r for r in self.logs if first <= int(r["blockNumber"], 16) <= last and ("address" not in q or r["address"] in q["address"]) and all(t is None or r["topics"][i] in (t if isinstance(t, list) else [t]) for i, t in enumerate(q["topics"]))]


def sent(a, b, amount, block, n=0, token=TOKEN, extra=()):
    return {"address": token, "topics": [bm.TRANSFER, word(a), word(b), *extra], "data": f"0x{amount:064x}", "blockNumber": hex(block), "logIndex": hex(n), "transactionHash": f"0x{block * 1000 + n:064x}"}


def usual(address, count=40, amount=100, token=TOKEN, block=99_000):
    return [sent(address, B, amount, block + i, token=token) for i in range(count)]


@pytest.fixture
def watched(monkeypatch):
    chain = Chain()
    monkeypatch.setattr(bm, "get_adapter", lambda network: chain)
    client, wid = _eth_watch()

    def on(target):
        assert client.put(f"/api/v1/monitoring/watches/{wid}/targets", json={target: True}).status_code == 200

    def check():
        return asyncio.run(wt.check_targets(wid, force=True))

    def target(name):
        return client.get(f"/api/v1/monitoring/watches/{wid}/targets").json()["targets"][name]
    return chain, client, on, check, target


def kinds(client):
    return sorted(a["alert_type"] for a in alerts(client))


# ---------------------------------------------------------------- bridge
def test_a_bridge_gets_a_silent_baseline_and_then_alerts_on_what_is_unusual(watched):
    chain, client, on, check, target = watched
    on("bridge")
    chain.logs = usual(ETH) + [sent(ETH, B, 9_999, 99_500, 7)]
    chain.balances[ETH], chain.held[TOKEN, ETH] = 1000, 1000
    assert check() == 0 and "1 token(s) have enough" in target("bridge")["note"] and "no bridge label" in target("bridge")["note"]
    chain.block = 101_000
    chain.logs += [sent(ETH, C, 29_997, 100_200), sent(ETH, B, 29_996, 100_250), sent(B, ETH, 10 ** 9, 100_300), sent(ETH, B, 10 ** 9, 100_400, token="0x" + "8" * 40), sent(ETH, B, 10 ** 9, 100_500, extra=(word(A),))]
    chain.held[TOKEN, ETH] = 801
    assert check() == 1, "one that is no longer unusual, a direction or token without history, and an NFT raise nothing"
    d = next(a for a in alerts(client) if a["alert_type"] == "bridge_large_transfer")
    assert d["severity"] == "high" and (d["details"]["amount"], d["details"]["largest_before"], d["details"]["counterparty"], d["details"]["direction"]) == ("29997", "9999", C, "out") and not bm.unusual(29_996, [9_999] * 40)
    assert check() == 0
    chain.block, chain.held[TOKEN, ETH], chain.balances[ETH] = 102_000, 600, 700
    assert check() == 2
    fell = [a["details"] for a in alerts(client) if a["alert_type"] == "bridge_holdings_fell"]
    assert {(x["asset"], x["before"], x["now"]) for x in fell} == {("TKN", "801", "600"), ("ETH", "0.000000000000001", "0.0000000000000007")}
    assert guidance_for("bridge_large_transfer")["family"] == "big_moves"


def test_a_failed_read_keeps_the_state_and_raises_nothing(watched):
    chain, client, on, check, target = watched
    on("bridge")
    chain.logs, chain.held[TOKEN, ETH] = usual(ETH), 1000
    check()
    chain.block, chain.fail = 101_000, {"eth_getLogs"}
    chain.logs.append(sent(ETH, C, 10 ** 6, 100_100))
    assert check() == 0 and "read failed" in target("bridge")["last_error"]
    chain.fail = set()
    assert check() == 1, "the missed blocks are read at the next check"
    chain.block, chain.held[TOKEN, ETH] = 102_000, None
    assert check() == 0 and "1 balance(s) of TKN were not read" in target("bridge")["note"]
    chain.block, chain.held[TOKEN, ETH] = 103_000, 100
    assert check() == 1, "the fall is measured against the last balance that was read"


def test_blocks_that_were_not_read_are_named(watched):
    chain, client, on, check, target = watched
    on("bridge")
    chain.logs = usual(ETH)
    check()
    chain.block, chain.oldest = 160_000, 145_000
    assert check() == 0 and "were not read" in target("bridge")["note"]


def test_a_wallet_is_no_bridge(watched):
    chain, client, on, check, target = watched
    on("bridge")
    chain.code = "0x"
    assert check() == 0 and "Not applicable" in target("bridge")["note"]


# ---------------------------------------------------------------- entity
def label(address, entity="Example Exchange", **extra):
    with connect() as db:
        return add_label(db, network="ethereum", address=address, label=f"{entity} wallet", category="exchange", classification="COMMUNITY LABEL", source="TEST FIXTURE", entity=entity, **extra)["id"]


def test_an_entity_is_all_its_labelled_addresses_and_moves_inside_it_do_not_count(watched):
    chain, client, on, check, target = watched
    on("entity")
    assert check() == 0 and "no approved label names the entity" in target("entity")["note"]
    label(ETH), label(A), label("0x" + "e" * 40, entity="Somebody else"), label("0x" + "f" * 40, review_status="pending")
    chain.logs = usual(A, token=USDC, amount=10 ** 8)
    chain.held = {(USDC, ETH): 5 * 10 ** 9, (USDC, A): 5 * 10 ** 9}
    assert check() == 0 and "2 labelled address(es) of Example Exchange are watched" in target("entity")["note"]
    assert set(chain.queries[-1]["address"]) >= {USDC} and set(chain.queries[-1]["topics"][2]) == {word(ETH), word(A)}
    chain.block = 101_000
    chain.logs += [sent(A, ETH, 10 ** 12, 100_100, token=USDC), sent(ETH, C, 10 ** 9, 100_200, token=USDC)]
    chain.held = {(USDC, ETH): 9 * 10 ** 9, (USDC, A): 0}
    assert check() == 1 and kinds(client) == ["entity_large_transfer"], "the total fell by 10% only"
    d = next(a["details"] for a in alerts(client))
    assert (d["amount"], d["address"], d["counterparty"]) == ("1000", ETH, C)


def test_a_changed_label_set_is_read_again_and_does_not_look_like_a_move(watched):
    chain, client, on, check, target = watched
    on("entity")
    label(ETH)
    gone = label(A)
    chain.held = {(USDC, ETH): 10 ** 9, (USDC, A): 10 ** 12}
    check()
    with connect() as db:
        db.execute("UPDATE address_labels SET active=0 WHERE id=?", (gone,))
    label(B)
    chain.block = 101_000
    assert check() == 1 and kinds(client) == ["entity_addresses_changed"], "the money of the address that left the list did not move"
    d = alerts(client)[0]["details"]
    assert (d["added"], d["removed"], d["addresses_now"]) == ([B], [A], 2) and "does not show" in d["note"]
    chain.block = 102_000
    assert check() == 0


def test_only_the_first_addresses_of_a_large_entity_are_watched_and_it_says_so(watched, monkeypatch):
    chain, client, on, check, target = watched
    monkeypatch.setattr(bm, "MAX_ADDRESSES", 2)
    on("entity")
    label(ETH), label(A), label(B)
    check()
    assert "1 more labelled addresses are above the limit of 2 and are not watched" in target("entity")["note"] and word(ETH) in chain.queries[-1]["topics"][2]


def test_a_label_of_another_organisation_is_not_used(watched):
    chain, client, on, check, target = watched
    label(ETH, tenant_id="other")
    on("entity")
    assert check() == 0 and "Not applicable" in target("entity")["note"]


# ---------------------------------------------------------------- NFT collections and roles
class Nft(ControlChain):
    def __init__(self):
        super().__init__()
        self.kind, self.royalty = cc.ERC1155, (A, 500)

    async def rpc(self, method, params, cache=True):
        if method == "eth_call" and params[0]["data"].startswith("0x01ffc9a7"):
            return "0x" + str(int(params[0]["data"][10:18] == self.kind)).rjust(64, "0")
        if method == "eth_call" and params[0]["data"].startswith("0x2a55205a"):
            if self.royalty is None:
                raise ChainError("execution reverted")
            return word(self.royalty[0]) + f"{self.royalty[1]:064x}"
        if method == "eth_getLogs" and params[0]["topics"][0] == cc.MINTS_1155:
            assert params[0]["topics"][1:] == [None, "0x" + "0" * 64]
            return [r for r in self.mints if int(params[0]["fromBlock"], 16) <= int(r["blockNumber"], 16) <= int(params[0]["toBlock"], 16)]
        return await super().rpc(method, params, cache)


@pytest.fixture
def collection(monkeypatch):
    chain = Nft()
    monkeypatch.setattr(cc, "get_adapter", lambda network: chain)
    client, wid = _eth_watch()
    client.put(f"/api/v1/monitoring/watches/{wid}/targets", json={"contract_control": True})
    return chain, client, lambda: asyncio.run(wt.check_targets(wid, force=True))


def mint(block, n):
    return {"address": ETH, "topics": [cc.MINTS_1155[0], word(A), "0x" + "0" * 64, word(B)], "data": "0x" + "0" * 128, "blockNumber": hex(block), "logIndex": hex(n), "transactionHash": f"0x{n:064x}"}


def test_a_royalty_change_and_many_erc1155_mints_alert(collection):
    chain, client, check = collection
    assert check() == 0
    chain.block, chain.royalty = 1100, (B, 1000)
    assert check() == 1
    d = alerts(client)[0]
    assert d["title"] == "Contract NFT royalty changed" and (d["details"]["from"], d["details"]["to"]) == (f"{A} at 5%", f"{B} at 10%") and d["details"]["mints_since_last_check"] == 0
    chain.block, chain.royalty = 1200, None
    assert check() == 0, "an answer that is missing once is no change"
    chain.block, chain.mints = 1300, [mint(1250, n) for n in range(1, 102)]
    chain.royalty = (B, 1000)
    assert check() == 1
    spike = next(a for a in alerts(client) if a["alert_type"] == "contract_mint_spike")
    assert spike["details"]["mints"] == 101 and spike["details"]["standard"].startswith("ERC-1155 (events")


@pytest.mark.parametrize("answer", ["0x", word(A), word(A) + f"{10_001:064x}", "0x" + "f" * 128])
def test_an_odd_royalty_answer_is_unknown(answer):
    class Odd:
        async def rpc(self, *a, **k):
            return answer
    assert asyncio.run(cc._royalty(Odd(), ETH)) is None


def test_a_known_role_is_named(collection):
    chain, client, check = collection
    check()
    from test_contract_control import log
    minter = next(k for k, v in cc.ROLES.items() if v == "MINTER_ROLE")
    chain.block, chain.logs = 1100, [log("RoleGranted(bytes32,address,address)", 1015, [minter, word(B), word(A)])]
    assert check() == 1 and alerts(client)[0]["title"] == "Contract event: RoleGranted (MINTER_ROLE)"
