"""Mint and burn addresses are ends of a trace, never a bridge between strangers. Invented data only."""
import asyncio

from app.chains.base import transfer
from app.chains.evm import EVMChain
from app.intel import flagged_inflow, scam_network
from app.intel import trace as trace_module
from app.intel import trace_verification as tv
from app.intel.burn_addresses import is_burn

ZERO, SEED, OTHER, STRANGER = "0x" + "0" * 40, "0x" + "a" * 40, "0x" + "b" * 40, "0x" + "c" * 40
WETH, H = "0x" + "e" * 40, "0x" + "1" * 64


def row(a, b, viewer, tx=H, amount="1"):
    return transfer("ethereum", tx, from_address=a, to_address=b, amount=amount, asset="WETH", kind="token", contract=WETH, block=1,
                    timestamp="2030-01-01T00:00:00+00:00", source="TEST FIXTURE", address=viewer)


def fake(monkeypatch, asked):
    async def history(self, address, limit=50, cursor=None):
        asked.append(address)
        rows = {SEED: [row(SEED, ZERO, SEED), row(SEED, OTHER, SEED, "0x" + "2" * 64)], OTHER: [row(OTHER, ZERO, OTHER, "0x" + "3" * 64)],
                ZERO: [row(ZERO, STRANGER, ZERO, "0x" + "4" * 64)]}.get(address, [])
        return self.history_result(address, rows, complete=True, url="https://test.invalid")
    monkeypatch.setattr(EVMChain, "history", history)


def test_unwrapped_coins_do_not_lead_to_strangers(monkeypatch):
    asked = []
    fake(monkeypatch, asked)
    t = asyncio.run(trace_module.trace("ethereum", SEED, max_hops=3))
    assert ZERO not in asked and STRANGER not in {n["address"] for n in t["nodes"]}
    assert any(e["to"] == ZERO for e in t["edges"])  # the burn itself stays visible
    assert next(x for x in t["dead_ends"]["endpoints"] if x["address"] == ZERO)["reason"] == "mint_or_burn"


def test_two_victims_who_burned_tokens_do_not_share_a_destination(monkeypatch):
    collector = "0x" + "d" * 40

    async def history(self, address, limit=50, cursor=None):
        n = "5" if address == SEED else "6"
        rows = [row(address, ZERO, address, "0x" + n * 64), row(address, collector, address, "0x" + n * 63 + "7")] if address in (SEED, OTHER) else []
        return self.history_result(address, rows, complete=True, url="https://test.invalid")
    monkeypatch.setattr(EVMChain, "history", history)
    r = asyncio.run(scam_network.analyse(scam_network.ScamNetworkIn(network="ethereum", victims=[SEED, OTHER])))
    assert [c["address"] for c in r["common_destinations"]] == [collector]


def test_a_mint_is_not_a_sender_with_a_history(monkeypatch):
    asked = []
    fake(monkeypatch, asked)
    asyncio.run(flagged_inflow.sender_histories(EVMChain("ethereum"), [ZERO, OTHER]))
    assert asked == [OTHER]


def test_burn_addresses_belong_to_their_network():
    assert is_burn("base", "0x000000000000000000000000000000000000dEaD") and is_burn("tron", "T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb")
    assert not is_burn("bitcoin", ZERO) and not is_burn("ethereum", OTHER) and not is_burn("ethereum", None)


def test_wrapping_is_confirmed_by_the_contracts_own_event_only():
    event = {"event": "wrap", "account": SEED, "contract": WETH, "amount": "1.0"}
    edge = {"from": ZERO, "to": SEED, "contract": WETH, "amount": "1", "kind": "token"}
    state = lambda e, ev: tv.compare_account(e, {"status": "success", "transfers": [], "wrap_events": [ev]})[0]  # noqa: E731
    assert state(edge, event) == "CONFIRMED"
    for wrong in ({"account": OTHER}, {"contract": OTHER}, {"amount": "2"}, {"event": "unwrap"}):
        assert state(edge, {**event, **wrong}) == "DIFFERENT"
    assert state({**edge, "from": OTHER}, event) == "DIFFERENT"
    assert state({**edge, "from": SEED, "to": ZERO}, {**event, "event": "unwrap"}) == "CONFIRMED"
