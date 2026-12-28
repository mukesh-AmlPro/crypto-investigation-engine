"""S4.11: who made a token, how old it is and signs of a copy. S7.15.06: facts that fit person-to-person trading. TEST FIXTURE data only."""
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from fastapi.testclient import TestClient

from app.chains.abi import function_selector
from app.chains.base import SourceUnavailable
from app.intel import p2p_indicators as p2p, token_identity as ti
from app.intel.asset_registry import issuer_asset_records
from app.main import app
from test_governance import adr, dyn, w
from test_monitoring import INV, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from test_protocol_checks import ALICE, BOB, DOWN, HEAD, USDC, Chain, _with, code_of

ETHER = "ethereum"
USDT_TRON = next(r["identifier"] for r in issuer_asset_records() if r["network"] == "tron" and r["symbol"] == "USDT")


# ---------------------------------------------------------------- S4.11
def test_the_address_of_a_new_contract_follows_from_its_maker():
    # The best known published example: the first contracts of this account (Ethereum documentation of CREATE).
    maker = "0x6ac7ea33f8831ea9dcc53393aaa88b25a785dbf0"
    assert [ti.made_address(maker, n) for n in (0, 1)] == ["0xcd234a471b72ba2f1ccf0a70fcaba648a5eecd8d", "0x343c43a37d37dff08ae8c4a11544c718abb4fcf8"]


@pytest.mark.parametrize("symbol, name, relation, field", [
    ("usdc", None, "the same", "symbol"), ("USDС", None, "look-alike", "symbol"), ("ՍЅⅮС", None, "look-alike", "symbol"), ("U S D\u200bC", None, "look-alike", "symbol"), ("$USDC", None, "look-alike", "symbol"),
    ("USDCC", None, "one letter apart", "symbol"), ("ABC", "USD Coin", "the same", "name"), ("ABC", "USD C0in", "look-alike", "name"), ("ETH", None, "the same", "symbol")])
def test_a_copied_name_or_symbol_is_a_sign(symbol, name, relation, field):
    found = ti.compare(ETHER, ALICE, symbol, name, "ETH")
    assert found["recognised"] is None and (found["similar"][0]["relation"], found["similar"][0]["field"]) == (relation, field)


@pytest.mark.parametrize("symbol, name", [("PEPE", "Pepe"), ("USDD", "Decentralized USD"), (None, None), ("", ""), ("USD", "Dollar"), ("ナカモト", "日本語")])
def test_other_names_are_no_sign(symbol, name):
    assert ti.compare(ETHER, ALICE, symbol, name, "ETH")["similar"] == [] and ti.signs([], symbol, name, 400) == []


def test_the_recognised_address_is_never_called_a_copy():
    found = ti.compare(ETHER, USDC, "USDC", "USD Coin", "ETH")
    assert found["recognised"]["symbol"] == "USDC" and found["similar"] == []


def test_a_copy_names_the_recognised_contract_and_every_sign_has_an_ordinary_explanation():
    rows = ti.signs(ti.compare(ETHER, ALICE, "USDС", "claim at usdc.example", "ETH")["similar"], "USDС", "claim at usdc.example", 3)
    assert USDC in rows[0]["sign"].lower() and len(rows) == 4 and all(r["ordinary"] for r in rows) and "3.0 days" in rows[-1]["sign"]


class Token(Chain):
    """A chain with blocks, a maker and an explorer that knows nothing."""
    whole, creation = {}, {"creator_address": None}

    async def rpc(self, method, params, cache=True):
        if method == "eth_getBlockByNumber" and params[1]:
            return {"timestamp": hex(1), "transactions": self.whole.get(int(params[0], 16), [])}
        if method == "eth_getLogs":
            q = params[0]
            return [log for log in self.logs if log["address"] == q["address"] and q["fromBlock"] == log["blockNumber"]]
        return await super().rpc(method, params, cache)

    async def creation_evidence(self, address):
        return self.creation


def token_chain(address, born=HEAD - 40, symbol="ABC", name="A B C"):
    chain = Token(codes={address: lambda block: code_of("transfer(address,uint256)") if block >= born else "0x"})
    text = lambda v: "0x" + w(32) + dyn(v.encode())
    return _with(chain, {(address, "name()"): text(name), (address, "symbol()"): text(symbol), (address, "decimals()"): "0x" + w(6), (address, "totalSupply()"): "0x" + w(10 ** 9)})


def test_maker_and_age_come_from_the_block_of_creation(monitoring_setup):
    made = ti.made_address(BOB, 7)
    chain = token_chain(made, symbol="USDC")
    chain.whole = {HEAD - 40: [{"from": ALICE, "to": BOB, "nonce": "0x7", "hash": "0x1"}, {"from": BOB, "to": None, "nonce": "0x7", "hash": "0x2"}]}
    d = asyncio.run(ti.identify(ETHER, made, adapter=chain))
    assert (d["created"]["block"], d["maker"]["address"], d["maker"]["tx_hash"], d["maker"]["transactions_before"]) == (HEAD - 40, BOB, "0x2", 7)
    assert d["standard"] == "ERC-20 token" and "symbol is the same as USDC" in d["signs"][0]["sign"] and d["not_read"] == []


def test_a_contract_made_through_another_contract_names_only_the_signer(monitoring_setup):
    token = "0x" + "9" * 40
    chain = token_chain(token)
    chain.whole = {HEAD - 40: [{"from": BOB, "to": ALICE, "nonce": "0x3", "hash": "0xAB"}]}
    chain.logs = [{"address": token, "blockNumber": hex(HEAD - 40), "logIndex": "0x1", "transactionHash": "0xab", "topics": []}]
    d = asyncio.run(ti.identify(ETHER, token, adapter=chain))
    assert d["maker"]["address"] == BOB and "through another contract" in d["maker"]["how"]


def test_what_cannot_be_read_is_unknown_and_never_a_clean_result(monitoring_setup):
    token = "0x" + "9" * 40
    chain = token_chain(token)
    chain.codes[token] = lambda block: code_of("transfer(address,uint256)") if block == HEAD else DOWN  # no old states
    chain.calls[(token, function_selector("symbol()"))] = DOWN
    d = asyncio.run(ti.identify(ETHER, token, adapter=chain))
    assert d["created"] == {"block": None, "time": None, "days": None} and d["maker"] is None and d["symbol"] is None
    assert any("symbol" in m for m in d["not_read"]) and any("age and maker" in m for m in d["not_read"])
    assert any("does not mean that the token is genuine" in n for n in d["notes"])


def test_the_explorers_maker_is_used_when_the_block_names_nobody(monitoring_setup):
    token = "0x" + "9" * 40
    chain = token_chain(token)
    assert "maker" in asyncio.run(ti.identify(ETHER, token, adapter=chain))["not_read"]
    chain.creation = {"creator_address": ALICE, "creation_transaction_hash": "0x5", "source": "explorer"}
    d = asyncio.run(ti.identify(ETHER, token, adapter=chain))
    assert d["maker"]["address"] == ALICE and "explorer" in d["maker"]["how"]


# ---------------------------------------------------------------- S7.15.06
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def move(i, way="in", amount="100", other=None, contract=USDT_TRON, hours=None, **extra):
    other = other or f"T{i}"
    return {"direction": way, "amount": amount, "asset": "USDT", "contract": contract, "timestamp": (T0 + timedelta(hours=i if hours is None else hours)).isoformat(), "tx_hash": f"h{i}",
            "from_address": other if way == "in" else "ME", "to_address": "ME" if way == "in" else other, **extra}


def test_p2p_uses_chain_specific_contract_identity():
    assert len(p2p._rows("tron", [move(1)])) == 1
    assert not p2p._rows("tron", [move(1, contract=USDT_TRON.lower())])
    eth = next(r["identifier"] for r in issuer_asset_records() if r["network"] == ETHER and r["symbol"] == "USDT")
    assert p2p._rows(ETHER, [move(1, contract=eth.upper())])[0]["coin"] == "USDT"


def test_p2p_does_not_count_failed_or_pending_stablecoin_transfers():
    items = [move(i, status=s) for i, s in enumerate(("error", " Failed ", "pending", "reverted", "success"))]
    assert [r["other"] for r in p2p._rows("tron", items)] == ["T4"]


def trader(n=30):
    return [move(i, "in" if i % 2 == 0 else "out") for i in range(n)]


def fits(items, service=()):
    d = p2p.measure(p2p._rows("tron", items), set(service))
    return [f["fits"] for f in d["facts"]]


def test_the_picture_of_person_to_person_trading():
    assert fits(trader()) == [True] * 4


@pytest.mark.parametrize("items, expected", [
    ([move(i, "in" if i % 2 == 0 else "out", other="Tone") for i in range(30)], [False, True, True, True]),  # one partner
    ([move(i, "in" if i % 2 == 0 else "out", amount=f"{137 * (i + 1)}.31") for i in range(30)], [True, False, True, True]),  # odd amounts
    ([move(i, "in") for i in range(30)], [True, True, False, None]),  # a shop: nothing left again, so the stay is unknown and not short
    ([move(i, "in" if i < 15 else "out", hours=i if i < 15 else 1000 + i) for i in range(30)], [True, True, True, False])])
def test_each_fact_can_fail_alone(items, expected):
    assert fits(items) == expected


def test_known_services_unlisted_tokens_and_permissions_do_not_count():
    assert fits(trader(), service={f"T{i}" for i in range(15)}) == []  # 15 left: too few
    assert p2p._rows("tron", [move(1, contract="Tfake"), move(2, amount="0"), move(3, amount=str(2 ** 256)), move(4, amount=None), move(5, timestamp=None), move(6, "self")]) == []


def test_the_stay_is_first_in_first_out():
    rows = p2p._rows("tron", [move(0, amount="100"), move(10, amount="300"), move(12, "out", "200")])
    assert p2p._stay(rows) == (2.0, Decimal(200))
    assert p2p._stay(rows[:2]) == (None, 0)


def test_answer_states_its_limits_and_too_few_is_no_result(monitoring_setup, monkeypatch):
    async def history(adapter, address, pages):
        return history.items, {"pages_fetched": history.pages, "complete_history": False, "history_error": None, "sources": ["TEST FIXTURE"]}
    monkeypatch.setattr(p2p, "collect_history", history)
    history.items, history.pages = trader(), 1
    me = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
    d = asyncio.run(p2p.indicators("tron", me))
    assert d["fitting"] == 4 and "not a finding" in d["statement"] and d["also_explained_by"] and "not tested" in d["notes"][0] and d["whole_history"] is False
    history.items = trader(5)
    d = asyncio.run(p2p.indicators("tron", me))
    assert d["fitting"] is None and d["facts"] == [] and "Too few" in d["statement"]
    history.pages = 0
    with pytest.raises(SourceUnavailable):
        asyncio.run(p2p.indicators("tron", me))
    with pytest.raises(ValueError):
        asyncio.run(p2p.indicators("bitcoin", "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"))


@pytest.mark.parametrize("path", ["token-identity/ethereum/" + ALICE, "p2p-indicators/tron/TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"])
def test_the_routes_need_a_sign_in(monitoring_setup, path):
    app.dependency_overrides.clear()
    assert TestClient(app).get("/api/v1/intel/" + path).status_code == 401


def test_the_routes_refuse_bad_input(monitoring_setup):
    as_user(INV)
    client = TestClient(app)
    assert client.get("/api/v1/intel/token-identity/ethereum/0x12").status_code == 422
    assert client.get("/api/v1/intel/p2p-indicators/nowhere/TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t").status_code == 404
