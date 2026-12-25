"""S5.11.01 price feed check, S5.9.01 liquidity removals, S5.8.01 protocol dependencies. TEST FIXTURE chain reads only."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.chains.abi import function_selector
from app.chains.base import SourceUnavailable
from app.intel import dependencies as dep, liquidity as liq, mev_proxy, oracle_check as orc
from app.intel.asset_registry import issuer_asset_records
from app.intel.defi import _official_pool_manager as official
from app.main import app
from test_governance import adr, dyn, w
from test_monitoring import INV, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401

HEAD, START = 100_000, 1_700_000_000
FEED, POOL, ALICE, BOB, X, Y = ("0x" + c * 40 for c in "abcdef")
WETH = "0x" + "12" * 20
USDC = next(r["identifier"].lower() for r in issuer_asset_records() if r["network"] == "ethereum" and r["symbol"] == "USDC")
FACTORY3, FACTORY2, MANAGER = (official("ethereum", "Uniswap " + n)["address"] for n in ("V3 Factory", "V2 Factory", "V3 NonfungiblePositionManager"))
DOWN = object()
CONTRACT = "0x60016001"
now = lambda block: START + block * 12
text = lambda s: "0x" + w(32) + dyn(s.encode())
tx = lambda n: "0x" + w(n)


class Chain:
    """TEST FIXTURE node. ``calls``: (contract, signature or full data) -> hex, DOWN, or a function of (data, block)."""
    id, name, symbol, family = "ethereum", "TEST FIXTURE", "ETH", "EVM"

    def __init__(self, calls=None, codes=None, meta=None, logs=(), receipts=None, slots=None, refuse_logs_below=None):
        self.calls = {(a, s if s.startswith("0x") else function_selector(s)): v for (a, s), v in (calls or {}).items()}
        self.codes, self.meta, self.logs, self.receipts, self.slots, self.refuse = codes or {}, meta or {}, list(logs), receipts or {}, slots or {}, refuse_logs_below
        self.balances = {}
        self.rpc_endpoints = [{"name": "node one", "url": "https://one.test", "params": None}]

    def source_name(self):
        return "TEST FIXTURE"

    async def _token_meta(self, contract):
        return self.meta.get(contract, (None, None))

    async def rpc(self, method, params, cache=True):
        if method == "eth_blockNumber":
            return hex(HEAD)
        if method == "eth_getBlockByNumber":
            return {"timestamp": hex(now(int(params[0], 16)))}
        if method == "eth_getCode":
            code = self.codes.get(params[0], "0x")
            code = code(HEAD if params[1] == "latest" else int(params[1], 16)) if callable(code) else code
            if code is DOWN:
                raise SourceUnavailable("TEST FIXTURE down")
            return code
        if method == "eth_getBalance":
            return self.balances.get(params[0], "0x0")
        if method == "eth_getStorageAt":
            return self.slots.get((params[0], params[1]), "0x" + w(0))
        if method == "eth_getTransactionReceipt":
            return self.receipts.get(params[0])
        if method == "eth_getLogs":
            q = params[0]
            start, end = int(q["fromBlock"], 16), int(q["toBlock"], 16)
            if self.refuse and start < self.refuse:
                raise SourceUnavailable("TEST FIXTURE refuses old blocks")
            return [log for log in self.logs if log["address"] in ([q["address"]] if isinstance(q["address"], str) else q["address"]) and start <= int(log["blockNumber"], 16) <= end and log["topics"][0] in q["topics"][0]]
        to, data = params[0]["to"], params[0]["data"]
        value = self.calls.get((to, data), self.calls.get((to, data[:10])))
        value = value(data, params[1]) if callable(value) else value
        if value is DOWN:
            raise SourceUnavailable("TEST FIXTURE down")
        if value is None:
            raise SourceUnavailable("TEST FIXTURE RPC error: execution reverted")
        return value

    async def request(self, method, url, *, json, **_):
        return {"result": await self.rpc(json["method"], json["params"])}


# ---------------------------------------------------------------- S5.11.01
def feed_chain(answer=2000 * 10 ** 8, age=600, description="ETH / USD", tick=None, pool_tokens=(USDC, WETH), meta=None, observe=None, factory=FACTORY3, **extra):
    """An ETH / USD feed and a USDC-WETH pool. Tick 200311 is about 2,000 USDC per WETH (token0 USDC, 6 decimals; token1 WETH, 18)."""
    head = now(HEAD - orc.BEHIND)
    tick = 200311 if tick is None else tick
    round_of = lambda n, stamp: "0x" + w(n) + w(answer % (1 << 256)) + w(stamp) + w(stamp) + w(n)
    base = (1 << 64) + 50

    def observed(data, block):
        first, last = int(data[10 + 128:10 + 192], 16), int(data[10 + 192:10 + 256], 16)
        return "0x" + w(64) + w(160) + w(2) + w((-first * tick) % (1 << 256)) + w((-last * tick) % (1 << 256)) + w(2) + w(0) + w(0)
    calls = {(FEED, "latestRoundData()"): round_of(base, head - age), (FEED, "decimals()"): "0x" + w(8), (FEED, "description()"): text(description),
             (FEED, "getRoundData(uint80)"): lambda data, _: round_of(int(data[10:], 16), head - age - (base - int(data[10:], 16)) * 3600),
             (FEED, "aggregator()"): "0x" + adr(X), (orc.REGISTRY["ethereum"], "isFeedEnabled(address)"): "0x" + w(1), (MANAGER, "WETH9()"): "0x" + adr(WETH),
             (POOL, "token0()"): "0x" + adr(pool_tokens[0]), (POOL, "token1()"): "0x" + adr(pool_tokens[1]), (POOL, "fee()"): "0x" + w(500), (POOL, "factory()"): "0x" + adr(factory),
             (POOL, "slot0()"): "0x" + w(int(1.0001 ** (tick / 2) * 2 ** 96)) + w(0) * 2 + w(100) + w(100) + w(0) + w(1), (POOL, "liquidity()"): "0x" + w(5),
             (POOL, "observe(uint32[])"): observe or observed, (FACTORY3, "getPool(address,address,uint24)"): lambda data, _: "0x" + adr(POOL) if data.endswith(w(500)) and USDC[2:] in data else "0x" + w(0),
             (USDC, "balanceOf(address)"): "0x" + w(7 * 10 ** 6), (WETH, "balanceOf(address)"): "0x" + w(3 * 10 ** 18), **extra}
    return Chain(calls, {FEED: CONTRACT}, meta or {USDC: ("USDC", 6), WETH: ("WETH", 18)})


compare = lambda chain, pool=POOL: asyncio.run(orc.compare("ethereum", FEED, pool, adapter=chain))


def test_feed_and_pool_average_are_compared_with_unit_age_and_block():
    d = compare(feed_chain())
    assert d["state"] == "COMPARED" and d["unit"] == "USD per ETH" and d["block"] == HEAD - orc.BEHIND
    assert abs(float(d["twap"]) - 2000) < 2 and abs(float(d["difference_percent"])) < 0.1 and d["feed"]["price"] == "2000"
    assert d["feed"]["age_seconds"] == 600 and d["feed"]["past_gaps_seconds"] == [3600] * 6 and d["pool"]["official"] and d["pool"]["window_seconds"] == 1800
    assert "1 USDC is counted as 1 US dollar" in d["assumptions"][0] and len(d["assumptions"]) == 1
    assert "not proof" in d["notes"][0]


def test_a_real_difference_has_its_sign_and_the_pool_order_does_not_matter():
    assert 9.9 < float(compare(feed_chain(answer=2200 * 10 ** 8))["difference_percent"]) < 10.1
    d = compare(feed_chain(tick=-200311, pool_tokens=(WETH, USDC)))
    assert d["state"] == "COMPARED" and abs(float(d["twap"]) - 2000) < 2


def test_the_pool_is_found_for_the_networks_own_coin_only():
    d = compare(feed_chain(), None)
    assert d["pool"]["address"] == POOL and "Chosen by AMLPro" in d["how_chosen"]
    d = compare(feed_chain(description="LINK / USD"), None)
    assert d["state"] == "NOT_COMPARED" and d["pool"] is None and "Enter the address" in d["reason"] and d["difference_percent"] is None


def test_another_pair_or_unit_gives_no_difference():
    d = compare(feed_chain(description="LINK / USD"))
    assert d["state"] == "NOT_COMPARED" and "not the same pair" in d["reason"] and d["difference_percent"] is None and d["twap"] is None
    assert compare(feed_chain(description="total supply"))["reason"].startswith("The feed does not say which pair")
    assert "no unit" in compare(feed_chain(meta={USDC: ("USDC", None), WETH: ("WETH", 18)}))["reason"]


def test_a_copied_token_name_and_an_unofficial_pool_are_named():
    d = compare(feed_chain(pool_tokens=(X, WETH), meta={X: ("USDC", 6), WETH: ("WETH", 18)}, factory=Y))
    assert d["pool"]["official"] is False and any("may be made up" in n for n in d["notes"]) and any(X in n and "only by the name" in n for n in d["notes"])


def test_too_little_pool_history_is_unknown_and_a_short_window_is_said():
    d = compare(feed_chain(observe=lambda data, block: None))
    assert d["state"] == "NOT_COMPARED" and d["twap"] is None and "too little price history" in d["reason"] and d["pool_price_now"]
    full = feed_chain()
    real = full.calls[POOL, function_selector("observe(uint32[])")]
    d = compare(feed_chain(observe=lambda data, block: real(data, block) if int(data[138:202], 16) <= 300 else None))
    assert d["pool"]["window_seconds"] == 300 and d["twap_at_update"] is None and any("easier to move" in n for n in d["notes"])
    assert any("last update is unknown" in n for n in d["notes"])


def test_unusable_feed_answers_are_never_a_price():
    for bad in (0, -5):
        d = compare(feed_chain(answer=bad))
        assert d["state"] == "NOT_COMPARED" and d["feed"]["price"] is None and d["difference_percent"] is None
    assert compare(feed_chain(age=-50))["feed"]["age_seconds"] is None  # an update after the block's own time
    with pytest.raises(ValueError, match="does not answer like a Chainlink"):
        compare(Chain({}, {FEED: CONTRACT}))
    with pytest.raises(SourceUnavailable):
        compare(Chain({(FEED, "latestRoundData()"): DOWN, (FEED, "decimals()"): DOWN}, {FEED: CONTRACT}))


# ---------------------------------------------------------------- S5.9.01
def event(kind, action, block, index, n, a0, a1, owner=ALICE, ticks=(1, 2)):
    topics = {("v2", "add"): [liq.V2["add"], "0x" + adr(X)], ("v2", "remove"): [liq.V2["remove"], "0x" + adr(X), "0x" + adr(BOB)],
              ("v3", "add"): [liq.V3["add"], "0x" + adr(owner), *("0x" + w(t) for t in ticks)], ("v3", "remove"): [liq.V3["remove"], "0x" + adr(owner), *("0x" + w(t) for t in ticks)]}[kind, action]
    data = {("v3", "add"): adr(X) + w(9), ("v3", "remove"): w(9)}.get((kind, action), "") + w(a0) + w(a1)
    return {"address": POOL, "topics": topics, "data": "0x" + data, "blockNumber": hex(block), "logIndex": hex(index), "transactionHash": tx(n)}


def receipt(n, sender=ALICE, sync=None, index=0):
    logs = [{"address": POOL, "topics": [liq.SYNC], "data": "0x" + w(sync[0]) + w(sync[1]), "logIndex": hex(index)}] if sync else []
    return {"transactionHash": tx(n), "from": sender, "logs": logs}


def pool_chain(kind="v2", logs=(), receipts=None, born=60_000, held=None, creator=ALICE, **extra):
    calls = {(POOL, "token0()"): "0x" + adr(X), (POOL, "token1()"): "0x" + adr(Y), (POOL, "factory()"): "0x" + adr(FACTORY2 if kind == "v2" else FACTORY3)}
    calls |= {(POOL, "getReserves()"): "0x" + w(100) + w(200) + w(0)} if kind == "v2" else {(POOL, "slot0()"): "0x" + w(1) * 7, (POOL, "fee()"): "0x" + w(500)}
    calls |= {(X, "balanceOf(address)"): held, (Y, "balanceOf(address)"): held}
    made = {"address": FACTORY2 if kind == "v2" else FACTORY3, "topics": [liq.CREATED[kind], "0x" + adr(X), "0x" + adr(Y)], "data": "0x" + adr(POOL) + w(1), "blockNumber": hex(born),
            "logIndex": "0x0", "transactionHash": tx(999)}
    return Chain(calls, {POOL: lambda block: CONTRACT if block >= born else "0x"}, {X: ("SCAM", 0), Y: ("WETH", 0)}, [made, *logs],
                 {tx(999): receipt(999, creator), **(receipts or {})}, **extra)


removals = lambda chain, before=None: asyncio.run(liq.removals("ethereum", POOL, before=before, adapter=chain))


def test_a_v2_removal_has_its_exact_share_signer_and_time_since_creation():
    d = removals(pool_chain(logs=[event("v2", "add", 60_000, 5, 1, 1000, 2000), event("v2", "remove", 60_600, 9, 2, 999, 1998)], receipts={tx(2): receipt(2, sync=(1, 2), index=8)}))
    r = d["removals"][0]
    assert (r["share_percent"], r["large"], r["signer"], r["by_creator"], r["paid_to"]) == ("99.9000", True, ALICE, True, BOB)
    assert (r["seconds_after_creation"], r["blocks_after_creation"], r["amounts"]) == (7200, 600, ["999", "1998"])
    assert d["created"]["block"] == 60_000 and d["created"]["by"] == ALICE and d["read"] == {"from_block": 60_000, "to_block": HEAD, "whole_life": True}
    assert (d["removals_total"], d["additions_total"], d["large_total"], d["older_before"]) == (1, 1, 1, None) and d["signers"][0]["is_creator"]
    assert "rug" not in str(d).lower() and any("not proof of fraud" in n for n in d["notes"])


def test_liquidity_that_comes_and_leaves_at_once_is_not_a_removal():
    d = removals(pool_chain(logs=[event("v2", "add", 70_000, 1, 1, 1000, 2000), event("v2", "remove", 70_000, 2, 1, 1000, 1999)]))
    assert (d["removals_total"], d["passing_total"], d["removals"]) == (0, 1, []) and d["tokens"][0]["removed"] == "0"
    # V3: two transactions of one owner and range in one block
    d = removals(pool_chain("v3", [event("v3", "add", 70_000, 1, 1, 1000, 0), event("v3", "remove", 70_000, 3, 2, 1000, 0)]))
    assert (d["removals_total"], d["passing_total"]) == (0, 1)
    # another owner in that block stays a removal
    d = removals(pool_chain("v3", [event("v3", "add", 70_000, 1, 1, 1000, 0, BOB), event("v3", "remove", 70_000, 3, 2, 1000, 0)], receipts={tx(2): receipt(2)}))
    assert (d["removals_total"], d["passing_total"], d["removals"][0]["share_percent"]) == (1, 0, None) and "others added" in d["removals"][0]["share_unknown"]


def test_a_partly_replaced_removal_counts_net():
    d = removals(pool_chain(logs=[event("v2", "add", 70_000, 1, 1, 100, 200), event("v2", "remove", 70_000, 9, 1, 500, 1000)], receipts={tx(1): receipt(1, sync=(400, 800), index=8)}))
    assert d["removals"][0]["amounts"] == ["400", "800"] and d["removals"][0]["share_percent"] == "50.0000"


def test_a_v3_share_comes_from_the_block_before_and_is_unknown_without_old_states():
    logs = [event("v3", "remove", 70_000, 3, 2, 25, 0), event("v3", "remove", 70_100, 3, 3, 0, 0)]
    asked = []
    d = removals(pool_chain("v3", logs, {tx(2): receipt(2, BOB)}, held=lambda data, block: asked.append(block) or "0x" + w(100)))
    assert d["removals"][0]["shares"] == ["25.0000", "0.0000"] and hex(69_999) in asked and d["removals"][0]["by_creator"] is False
    assert d["removals_total"] == 1  # a removal of nothing only collects fees
    d = removals(pool_chain("v3", logs, {tx(2): receipt(2)}, held=DOWN))
    assert d["removals"][0]["share_percent"] is None and d["removals"][0]["large"] is None and d["share_unknown_total"] == 1


def test_blocks_that_were_not_read_are_named_and_never_mean_no_removal():
    d = removals(pool_chain(refuse_logs_below=85_000))
    assert d["removals_total"] == 0 and not d["read"]["whole_life"] and d["older_before"] == d["read"]["from_block"] - 1
    assert any("is unknown" in n and "were not read" in n for n in d["notes"])
    with pytest.raises(SourceUnavailable, match="unknown"):
        removals(pool_chain(refuse_logs_below=HEAD + 1))


def test_an_unknown_creation_and_a_missing_receipt_stay_unknown():
    chain = pool_chain(logs=[event("v2", "remove", 99_000, 9, 2, 5, 5)])
    chain.codes[POOL] = lambda block: CONTRACT if block == HEAD else DOWN
    d = removals(chain)
    r = d["removals"][0]
    assert d["created"]["block"] is None and r["seconds_after_creation"] is None and r["by_creator"] is None and r["signer"] is None and "receipt" in r["share_unknown"]
    assert any(n.startswith("Creation:") for n in d["notes"])


def test_a_pool_that_no_factory_event_confirms_is_read_down_to_the_first_block():
    chain = pool_chain(born=95_000)
    chain.logs = []  # without the event the block of creation could be a node's mistake, so older blocks are read as well
    d = removals(chain)
    assert d["created"]["block"] == 95_000 and d["created"]["by"] is None and "was not found" in d["created"]["reason"] and d["read"]["from_block"] == 0


def test_unreadable_events_and_other_contracts():
    broken = {**event("v2", "remove", 70_000, 2, 1, 5, 5), "data": "0x12"}
    assert any("could not be read and are not counted" in n for n in removals(pool_chain(logs=[broken]))["notes"])
    with pytest.raises(ValueError, match="does not answer like a Uniswap"):
        removals(Chain({}, {POOL: CONTRACT}))


# ---------------------------------------------------------------- S5.8.01
def code_of(*signatures, constants=()):
    return "0x" + "".join("63" + function_selector(s)[2:] for s in signatures) + "".join("73" + c[2:] for c in constants) + "00"


VAULT, ADMIN, IMPL, TOKEN, OTHER = ("0x" + s * 5 for s in ("a1b2c3d4", "b2c3d4e5", "c3d4e5f6", "d4e5f6a7", "e5f6a7b8"))
graph = lambda chain, **k: asyncio.run(dep.graph("ethereum", VAULT, adapter=chain, **k))
node = lambda d, a: next(n for n in d["nodes"] if n["address"] == a)
edge = lambda d, a, b: next((x for x in d["edges"] if (x["from"], x["to"]) == (a, b)), None)


def vault_chain(**extra):
    return Chain({(VAULT, "owner()"): "0x" + adr(ADMIN), (VAULT, "oracle()"): "0x" + adr(FEED), (VAULT, "token()"): "0x" + adr(TOKEN), (VAULT, "factory()"): "0x" + w(7),
                  (ADMIN, "getMinDelay()"): "0x" + w(86400), (ADMIN, "admin()"): "0x" + adr(ALICE), (FEED, "latestRoundData()"): "0x" + w(1) * 5, (FEED, "description()"): text("ETH / USD"),
                  (TOKEN, "symbol()"): text("GOLD"), (TOKEN, "decimals()"): "0x" + w(18), **extra},
                 {VAULT: "0x6001", IMPL: code_of("owner()", "oracle()", "token()", "factory()", constants=(OTHER, BOB[:6] + "9" * 36)), ADMIN: code_of("getMinDelay()", "admin()", "owner()", "delay()"),
                  FEED: code_of("latestRoundData()", "owner()", "description()", "aggregator()"), TOKEN: code_of("symbol()", "decimals()", "owner()", "name()"), OTHER: CONTRACT},
                 slots={(VAULT, mev_proxy.SLOTS["eip1967_implementation"]): "0x" + adr(IMPL)})


def test_code_admins_timelock_feed_token_and_constants_are_found():
    d = graph(vault_chain())
    assert (node(d, ADMIN)["type"], node(d, ADMIN)["detail"]) == ("timelock", "minimum wait 86400 seconds")
    assert (node(d, FEED)["type"], node(d, FEED)["detail"], node(d, TOKEN)["type"], node(d, TOKEN)["detail"]) == ("price feed", "ETH / USD", "token", "GOLD")
    assert node(d, IMPL)["type"] == "code used by another contract" and edge(d, VAULT, IMPL)["relation"] == "code" and edge(d, VAULT, ADMIN)["how"] == ["owner()"]
    assert edge(d, VAULT, OTHER)["how"] == ["written in the code"] and node(d, ALICE)["type"] == "wallet" and node(d, ALICE)["step"] == 2 and edge(d, ADMIN, ALICE)["relation"] == "control"
    assert len(d["nodes"]) == 7 and d["complete"] is False  # the small number in factory() and the constant without code are not contracts
    assert "never" not in d["notes"][0] and any("can depend on more" in n for n in d["notes"])


def test_depth_is_bounded_and_what_lies_beyond_is_said():
    d = graph(vault_chain(), depth=1)
    assert ALICE not in {n["address"] for n in d["nodes"]} and node(d, ADMIN)["links_not_followed"] == 1 and any("name 1 more" in n for n in d["notes"])


def test_the_address_limit_keeps_control_first_and_leaves_the_rest_unknown(monkeypatch):
    monkeypatch.setattr(dep, "MAX_NODES", 2)
    d = graph(vault_chain())
    assert node(d, ADMIN)["type"] == "timelock" and node(d, TOKEN)["type"] == "unknown" and "only 2" in node(d, TOKEN)["not_read"] and d["unknown_total"] == 5
    assert any("not looked at" in n for n in d["notes"])


def test_a_node_that_does_not_answer_leaves_the_type_unknown():
    d = graph(_with(vault_chain(), calls={(ADMIN, "getMinDelay()"): DOWN}))
    assert node(d, ADMIN)["type"] == "unknown" and any("could not be asked" in n for n in node(d, ADMIN)["notes"])
    d = graph(_with(vault_chain(), codes={TOKEN: DOWN}))
    assert node(d, TOKEN)["type"] == "unknown" and node(d, TOKEN)["not_read"] == "the node did not answer"
    d = graph(_with(vault_chain(), codes={IMPL: DOWN}))
    assert node(d, VAULT)["not_read"] and len(d["nodes"]) == 1 and d["unknown_total"] == 0 and any("1 address(es)" in n for n in d["notes"])


def _with(chain, calls=None, codes=None):
    chain.calls.update({(a, function_selector(s)): v for (a, s), v in (calls or {}).items()})
    chain.codes.update(codes or {})
    return chain


def test_asset_lists_of_aave_and_compound_forms_are_read_and_cut(monkeypatch):
    monkeypatch.setattr(dep, "MAX_LIST", 1)
    chain = _with(vault_chain(), calls={(VAULT, "getReservesList()"): "0x" + w(32) + w(2) + adr(TOKEN) + adr(OTHER), (VAULT, "numAssets()"): "0x" + w(3),
                                        (VAULT, "getAssetInfo(uint8)"): "0x" + w(0) + adr(TOKEN) + adr(FEED) + w(0) * 5})
    chain.codes[IMPL] = code_of("getReservesList()", "numAssets()", "owner()", "oracle()")
    d = graph(chain, depth=1)
    assert "getReservesList()" in edge(d, VAULT, TOKEN)["how"] and "getAssetInfo(0)" in edge(d, VAULT, FEED)["how"]
    assert any("1 of 2 assets" in n for n in node(d, VAULT)["notes"]) and any("2 of 3 assets" in n for n in node(d, VAULT)["notes"])


def test_only_addresses_come_out_of_bytecode():
    assert dep.code_addresses("0x73" + "ff" * 20 + "73" + "00" * 19 + "01" + "73" + VAULT[2:] + "7f" + "00" * 12 + TOKEN[2:] + "7f" + "11" * 32) == [VAULT, TOKEN]
    assert dep.code_addresses("nonsense") == [] and dep.code_addresses("0x73" + "ab" * 5) == []


# ---------------------------------------------------------------- routes
def test_routes_need_a_sign_in_and_count_as_searches(monkeypatch):
    client = TestClient(app)
    paths = [f"/api/v1/intel/defi/ethereum/{kind}/{POOL}" for kind in ("oracle", "liquidity", "dependencies")]
    app.dependency_overrides.clear()
    assert all(client.get(p).status_code in (401, 403) for p in paths)
    as_user(INV)
    for module, name in ((orc, "compare"), (liq, "removals"), (dep, "graph")):
        async def answer(network, address, *args, _name=name):
            if network == "fuse":
                raise SourceUnavailable("TEST FIXTURE down")
            return {"asked": [network, address, _name]}
        monkeypatch.setattr(module, name, answer)
    assert [client.get(p).json()["asked"][2] for p in paths] == ["compare", "removals", "graph"]
    assert all(client.get(p.replace("ethereum", "fuse")).status_code == 503 for p in paths)
    assert all(client.get(p[:-3]).status_code == 422 for p in paths)
    assert client.get(paths[0] + "?pool=x").status_code == 422 and client.get(paths[2] + "?depth=9").status_code == 422 and client.get(paths[1] + "?before=-1").status_code == 422
