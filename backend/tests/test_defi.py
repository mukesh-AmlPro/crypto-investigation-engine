import asyncio
import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import defi
from app.intel.labels import PACK_DIR, load_official_packs
from app.main import app

TX = "0x" + "ab" * 32
USER = "0x" + "11" * 20
POOL = "0x" + "22" * 20
TOKEN0 = "0x" + "33" * 20
TOKEN1 = "0x" + "44" * 20
UNI_V3_FACTORY = "0x1f98431c8ad98523631ae4a59f267346ea31f984"   # from the bundled pack (Uniswap docs)
AAVE_V3_POOL = "0x87870bca3f3fd6335c3f4ce8392d69350b4fa4e2"     # from the bundled pack (Aave address book)


def word(n: int) -> str:
    return format(n % (1 << 256), "064x")


def addr_topic(a: str) -> str:
    return "0x" + a[2:].rjust(64, "0")


def v3_swap_log(contract=POOL, amount0=-5 * 10**6, amount1=2 * 10**18):
    return {"address": contract, "logIndex": "0x3",
            "topics": [defi.topic("Swap(address,address,int256,int256,uint160,uint128,int24)"), addr_topic(USER), addr_topic(USER)],
            "data": "0x" + word(amount0) + word(amount1) + word(1 << 96) + word(10**12) + word(-200)}


def receipt(*logs, status="0x1"):
    return {"transactionHash": TX, "status": status, "from": USER, "to": POOL, "logs": list(logs)}


class FakeAdapter:
    """eth_call answers for a pool whose factory is the official Uniswap V3 factory."""
    def __init__(self, factory=UNI_V3_FACTORY, listed=POOL):
        self.factory, self.listed = factory, listed

    async def rpc(self, method, params, cache=True):
        to, data = params[0]["to"], params[0]["data"]
        if to == POOL and data == defi.FACTORY_SELECTOR:
            return "0x" + self.factory[2:].rjust(64, "0")
        if to == POOL and data == defi.TOKEN0_SELECTOR:
            return addr_topic(TOKEN0)
        if to == POOL and data == defi.TOKEN1_SELECTOR:
            return addr_topic(TOKEN1)
        if to == POOL and data == defi.POOL_FEE_SELECTOR:
            return "0x" + word(500)
        # The factory's own answer for exactly these two tokens and this fee.
        if self.listed and to.lower() == UNI_V3_FACTORY.lower() and data == defi.GET_POOL_SELECTOR + addr_topic(TOKEN0)[2:] + addr_topic(TOKEN1)[2:] + word(500):
            return addr_topic(self.listed)
        return "0x"

    async def _token_meta(self, token):
        return {TOKEN0: ("USDC", 6), TOKEN1: ("WETH", 18)}.get(token, (None, None))

    def source_name(self):
        return "test RPC"


@pytest.fixture
def packs():
    with connect() as db:
        load_official_packs(db)


def test_keccak_matches_known_ethereum_hashes():
    assert defi.keccak256(b"").hex() == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
    assert defi.topic("Transfer(address,address,uint256)") == "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
    assert defi.topic("Swap(address,uint256,uint256,uint256,uint256,address)") == \
        "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"
    assert defi.topic("Swap(address,address,int256,int256,uint160,uint128,int24)") == \
        "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
    assert defi.topic("Deposit(address,uint256)") == "0xe1fffcc4923d04b559f4d29a8bfc6cda04eb5b0d3c460751c2402c5c5cc9109c"
    # the same permutation with FIPS padding must equal hashlib's SHA3-256, including multi-block input
    import hashlib
    for n in (0, 135, 136, 137, 500):
        assert defi.keccak256(b"x" * n, pad=0x06) == hashlib.sha3_256(b"x" * n).digest()


def test_signed_amounts_and_addresses_decode():
    e = defi.decode_log(v3_swap_log())
    assert e["action"] == "swap" and e["family"].startswith("Uniswap V3")
    assert e["fields"]["amount0"] == str(-5 * 10**6) and e["fields"]["amount1"] == str(2 * 10**18)
    assert e["fields"]["tick"] == "-200" and e["fields"]["sender"] == USER
    assert e["log_index"] == 3


def test_lookalike_with_wrong_topic_count_or_short_data_is_not_decoded():
    log = v3_swap_log()
    assert defi.decode_log({**log, "topics": log["topics"][:2]}) is None
    assert defi.decode_log({**log, "data": log["data"][:100]}) is None
    assert defi.decode_log({"address": POOL, "topics": ["0x" + "ff" * 32], "data": "0x"}) is None


def test_erc4626_and_aave_withdraw_are_told_apart_by_signature():
    aave = {"address": AAVE_V3_POOL, "topics": [defi.topic("Withdraw(address,address,address,uint256)"),
            addr_topic(TOKEN0), addr_topic(USER), addr_topic(USER)], "data": "0x" + word(7)}
    vault = {"address": POOL, "topics": [defi.topic("Withdraw(address,address,address,uint256,uint256)"),
             addr_topic(USER), addr_topic(USER), addr_topic(USER)], "data": "0x" + word(7) + word(6)}
    assert defi.decode_log(aave)["action"] == "withdraw"
    assert defi.decode_log(vault)["action"] == "vault_withdraw"


@pytest.mark.asyncio
async def test_pool_is_attributed_only_after_its_factory_is_verified_on_chain(packs):
    out = await defi.decode_receipt("ethereum", receipt(v3_swap_log()), FakeAdapter())
    ev = out["events"][0]
    assert ev["attribution"]["level"] == "FACTORY VERIFIED"
    assert ev["attribution"]["protocol"] == "Uniswap"
    assert ev["attribution"]["source_url"].startswith("https://github.com/Uniswap/docs/")
    assert ev["fields"]["token0"] == TOKEN0
    assert ev["scaled"]["amount0"] == {"value": "-5", "symbol": "USDC"}
    assert ev["scaled"]["amount1"] == {"value": "2", "symbol": "WETH"}
    assert out["protocols"] == ["Uniswap"] and out["actions"] == {"swap": 1}


@pytest.mark.asyncio
@pytest.mark.parametrize("listed,words", [("0x" + "00" * 20, "does not list it"), ("0x" + "77" * 20, "does not list it"), (None, "could not be asked")])
async def test_a_pool_that_only_claims_the_official_factory_gets_no_protocol_name(packs, listed, words):
    """S5.9.01: any contract can answer factory() with Uniswap's address; only the factory can say that the pool is its own."""
    out = await defi.decode_receipt("ethereum", receipt(v3_swap_log()), FakeAdapter(listed=listed))
    found = out["events"][0]["attribution"]
    assert found["level"] == "SIGNATURE ONLY" and found["protocol"] is None and words in found["note"]
    assert out["protocols"] == []


def test_the_selectors_of_the_factory_questions():
    for text, selector in (("fee()", defi.POOL_FEE_SELECTOR), ("getPair(address,address)", defi.GET_PAIR_SELECTOR), ("getPool(address,address,uint24)", defi.GET_POOL_SELECTOR)):
        assert defi.topic(text)[:10] == selector


@pytest.mark.asyncio
async def test_fork_pool_with_unknown_factory_stays_signature_only(packs):
    out = await defi.decode_receipt("ethereum", receipt(v3_swap_log()), FakeAdapter(factory="0x" + "99" * 20))
    ev = out["events"][0]
    assert ev["attribution"]["level"] == "SIGNATURE ONLY" and ev["attribution"]["protocol"] is None
    assert out["protocols"] == []


@pytest.mark.asyncio
async def test_official_contract_event_is_attributed_from_the_pack(packs):
    supply = {"address": AAVE_V3_POOL, "logIndex": "0x1",
              "topics": [defi.topic("Supply(address,address,address,uint256,uint16)"), addr_topic(TOKEN0),
                         addr_topic(USER), "0x" + word(0)],
              "data": "0x" + word(int(USER, 16)) + word(25 * 10**6)}
    out = await defi.decode_receipt("ethereum", receipt(supply), FakeAdapter())
    ev = out["events"][0]
    assert ev["attribution"]["level"] == "OFFICIAL CONTRACT"
    assert ev["attribution"]["contract_label"] == "Aave V3 Pool"
    assert ev["fields"]["user"] == USER and "referral_code" not in ev["fields"]
    assert ev["scaled"]["amount"] == {"value": "25", "symbol": "USDC"}


@pytest.mark.asyncio
async def test_without_packs_nothing_is_attributed():
    out = await defi.decode_receipt("ethereum", receipt(v3_swap_log()), FakeAdapter())
    assert out["events"][0]["attribution"]["level"] == "SIGNATURE ONLY"


def test_pack_entries_are_sourced_valid_and_unique():
    pack = json.loads((PACK_DIR / "official_defi.json").read_text())
    seen = set()
    assert len(pack["entries"]) > 100
    for e in pack["entries"]:
        assert e["category"] == "defi" and e["entity"] in {"Uniswap", "Aave", "Balancer", "Compound"}
        assert e["source_url"].startswith(("https://github.com/Uniswap/docs/", "https://github.com/bgd-labs/aave-address-book/",
                                           "https://github.com/balancer/balancer-deployments/",
                                           "https://github.com/compound-finance/comet/blob/f766f51583c23acc33b2a7824654ef2029a96804/deployments/"))
        assert len(e["address"]) == 42 and int(e["address"], 16) >= 0
        key = (e["network"], e["address"].lower())
        assert key not in seen
        seen.add(key)
    assert ("ethereum", UNI_V3_FACTORY) in seen and ("ethereum", AAVE_V3_POOL) in seen


def test_endpoint_rejects_non_evm_and_bad_hash_and_maps_missing_receipt():
    client = TestClient(app)
    assert client.get(f"/api/v1/intel/defi/bitcoin/tx/{TX}").status_code == 422
    assert client.get(f"/api/v1/intel/defi/base/tx/{TX}").status_code == 422  # disabled network
    assert client.get("/api/v1/intel/defi/ethereum/tx/0x" + "zz" * 32).status_code == 422

    async def no_receipt(self, method, params, cache=True):
        return None
    with patch("app.chains.evm.EVMChain.rpc", no_receipt), patch("app.chains.evm.EVMChain.history_candidates", lambda self: []):
        assert client.get(f"/api/v1/intel/defi/ethereum/tx/{TX}").status_code == 404


def test_missing_rpc_receipt_is_decoded_from_the_explorer():
    async def no_receipt(self, method, params, cache=True):
        return None

    async def from_explorer(adapter, h):
        return {}, {"transactionHash": h, "blockNumber": "0x10", "from": "0x" + "11" * 20, "status": "0x1", "logs": []}
    with patch("app.chains.evm.EVMChain.rpc", no_receipt), patch("app.intel.balance_changes.blockscout_receipt", from_explorer):
        body = TestClient(app).get(f"/api/v1/intel/defi/ethereum/tx/{TX}").json()
    assert "Blockscout" in body["receipt_source"]


def test_catalogue_lists_events_and_pack_coverage():
    body = TestClient(app).get("/api/v1/intel/defi/catalogue").json()
    assert any(e["action"] == "liquidation" for e in body["events"])
    assert "ethereum" in body["label_pack"]["protocols"]["Aave"]


TORNADO_ETH_01 = "0x12d66f87a04a9e220743712ce6d9bb1b5616b8fc"  # tornado-cli config.js, netId1 eth 0.1


def tornado_withdrawal(contract=TORNADO_ETH_01):
    relayer = "0x" + "55" * 20
    return {"address": contract, "logIndex": "0x9",
            "topics": [defi.topic("Withdrawal(address,bytes32,address,uint256)"), addr_topic(relayer)],
            "data": "0x" + word(int(USER, 16)) + "cd" * 32 + word(10**15)}


@pytest.mark.asyncio
async def test_mixer_withdrawal_is_attributed_from_the_official_pack_with_caveats(packs):
    out = await defi.decode_receipt("ethereum", receipt(tornado_withdrawal()), FakeAdapter())
    ev = out["events"][0]
    assert ev["action"] == "mixer_withdrawal"
    assert ev["fields"]["to"] == USER and ev["fields"]["nullifier_hash"] == "0x" + "cd" * 32
    assert ev["attribution"]["level"] == "OFFICIAL CONTRACT" and ev["attribution"]["category"] == "mixer"
    assert ev["attribution"]["protocol"] == "Tornado Cash"
    assert out["mixer_interaction"]["detected"] and out["mixer_interaction"]["attributed"]
    assert "not a sanctions designation" in out["mixer_interaction"]["note"]


@pytest.mark.asyncio
async def test_mixer_lookalike_contract_is_detected_but_not_attributed(packs):
    out = await defi.decode_receipt("ethereum", receipt(tornado_withdrawal("0x" + "77" * 20)), FakeAdapter())
    assert out["mixer_interaction"] == {**out["mixer_interaction"], "detected": True, "attributed": False}
    assert out["events"][0]["attribution"]["level"] == "SIGNATURE ONLY"


def test_mixer_pack_is_sourced_pinned_and_labels_carry_the_sanctions_caveat(packs):
    pack = json.loads((PACK_DIR / "official_mixers.json").read_text())
    assert len(pack["entries"]) >= 40
    for e in pack["entries"]:
        assert e["category"] == "mixer" and e["entity"] == "Tornado Cash"
        assert e["source_url"].startswith("https://github.com/tornadocash/tornado-cli/blob/")
    from app.intel.labels import labels_for
    with connect() as db:
        row = labels_for(db, "ethereum", [TORNADO_ETH_01])[TORNADO_ETH_01][0]
    assert row["category"] == "mixer" and "not a sanctions designation" in row["analyst_notes"]


# ---------------------------------------------------------------- Compound V3 (Comet)
COMET_USDC = "0xc3d688b66703497daa19211eedff47f25384cdc3"   # comet deployments/mainnet/usdc/roots.json
USDC = "0x" + "a0" * 20
WETH = "0x" + "c0" * 20
BLOCK = "0x1234"


class CometAdapter:
    """baseToken() answers at the transaction block unless historical state is unavailable."""
    def __init__(self, historical=True):
        self.historical, self.calls = historical, []

    async def rpc(self, method, params, cache=True):
        to, data, block = params[0]["to"], params[0]["data"], params[1]
        self.calls.append((to, data, block))
        if data == defi.BASE_TOKEN_SELECTOR and (block == "latest" or self.historical):
            return addr_topic(USDC)
        return "0x"

    async def _token_meta(self, token):
        return {USDC: ("USDC", 6), WETH: ("WETH", 18)}.get(token, (None, None))

    def source_name(self):
        return "test RPC"


def comet_supply(contract=COMET_USDC, amount=2500 * 10**6):
    return {"address": contract, "logIndex": "0x1",
            "topics": [defi.topic("Supply(address,address,uint256)"), addr_topic(USER), addr_topic(USER)],
            "data": "0x" + word(amount)}


def comet_absorb_collateral(contract=COMET_USDC):
    absorber = "0x" + "66" * 20
    return {"address": contract, "logIndex": "0x2",
            "topics": [defi.topic("AbsorbCollateral(address,address,address,uint256,uint256)"),
                       addr_topic(absorber), addr_topic(USER), addr_topic(WETH)],
            "data": "0x" + word(3 * 10**18) + word(9_000 * 10**8)}


def comet_receipt(*logs):
    return {**receipt(*logs), "blockNumber": BLOCK}


def test_comet_events_decode_with_their_own_fields_and_differ_from_aave():
    supply = defi.decode_log(comet_supply())
    assert (supply["family"], supply["action"]) == (defi.COMET_FAMILY, "supply")
    assert supply["fields"] == {"from": USER, "dst": USER, "amount": str(2500 * 10**6)}
    absorb = defi.decode_log(comet_absorb_collateral())
    assert absorb["action"] == "liquidation" and absorb["fields"]["borrower"] == USER and absorb["fields"]["asset"] == WETH
    aave = {"address": AAVE_V3_POOL, "topics": [defi.topic("Supply(address,address,address,uint256,uint16)"),
            addr_topic(TOKEN0), addr_topic(USER), addr_topic(USER)], "data": "0x" + word(int(USER, 16)) + word(5)}
    assert defi.decode_log(aave)["family"].startswith("Aave")
    short = {**comet_absorb_collateral(), "data": "0x" + word(1)}
    assert defi.decode_log(short) is None


@pytest.mark.asyncio
async def test_official_comet_market_is_attributed_and_base_amounts_use_its_base_token(packs):
    adapter = CometAdapter()
    out = await defi.decode_receipt("ethereum", comet_receipt(comet_supply(), comet_absorb_collateral()), adapter)
    supply, absorb = out["events"]
    assert supply["attribution"]["level"] == "OFFICIAL CONTRACT" and supply["attribution"]["protocol"] == "Compound"
    assert supply["fields"]["base_token"] == USDC and supply["fields"]["base_token_read_at"] == "transaction block"
    assert supply["scaled"]["amount"] == {"value": "2500", "symbol": "USDC"}
    assert absorb["scaled"]["collateral_absorbed"] == {"value": "3", "symbol": "WETH"}
    assert absorb["scaled"]["value_price_feed_units"] == {"value": "9000", "symbol": "price-feed unit"}
    assert "USD" not in json.dumps(absorb["scaled"])
    assert (COMET_USDC, defi.BASE_TOKEN_SELECTOR, BLOCK) in adapter.calls
    assert out["protocols"] == ["Compound"] and out["actions"] == {"supply": 1, "liquidation": 1}


@pytest.mark.asyncio
async def test_comet_base_token_falls_back_to_latest_block_and_says_so(packs):
    out = await defi.decode_receipt("ethereum", comet_receipt(comet_supply()), CometAdapter(historical=False))
    assert out["events"][0]["fields"]["base_token_read_at"] == "latest block"
    assert out["events"][0]["scaled"]["amount"]["symbol"] == "USDC"


@pytest.mark.asyncio
async def test_comet_lookalike_is_decoded_but_not_attributed(packs):
    lookalike = "0x" + "77" * 20
    out = await defi.decode_receipt("ethereum", comet_receipt(comet_supply(lookalike)), CometAdapter())
    event = out["events"][0]
    assert event["attribution"]["level"] == "SIGNATURE ONLY" and event["attribution"]["protocol"] is None
    assert out["protocols"] == []


# ---------------------------------------------------------------- token metadata at the transaction block (A11)
def test_token_metadata_is_read_at_the_transaction_block_with_latest_fallback(monkeypatch):
    from app.chains.base import SourceUnavailable
    from app.chains.evm import EVMChain
    symbol_word = "0x" + word(32) + word(4) + "55534443".ljust(64, "0")   # ABI string "USDC"
    calls = []

    async def rpc(self, method, params, cache=True):
        to, data, block = params[0]["to"], params[0]["data"], params[1]
        calls.append(block)
        if block == "0x10":
            raise SourceUnavailable("Ethereum RPC error: missing trie node")
        return "0x" + word(6) if data == "0x313ce567" else symbol_word

    monkeypatch.setattr(EVMChain, "rpc", rpc)
    chain = EVMChain("ethereum")
    assert asyncio.run(chain._token_meta_at(USDC, "0x1234")) == ("USDC", 6, "transaction block")
    assert calls[:2] == ["0x1234", "0x1234"]
    assert asyncio.run(chain._token_meta_at(USDC, "0x10")) == ("USDC", 6, "latest block")
    assert asyncio.run(chain._token_meta_at(USDC, None))[2] == "latest block"


@pytest.mark.asyncio
async def test_decoded_tokens_record_where_their_metadata_was_read(packs):
    class BlockAware(CometAdapter):
        async def _token_meta_at(self, token, block):
            symbol, decimals = await self._token_meta(token)
            return symbol, decimals, "transaction block" if block == BLOCK else "latest block"

    out = await defi.decode_receipt("ethereum", comet_receipt(comet_supply()), BlockAware())
    assert out["tokens"][USDC] == {"symbol": "USDC", "decimals": 6, "read_at": "transaction block"}
    legacy = await defi.decode_receipt("ethereum", comet_receipt(comet_supply()), CometAdapter())
    assert legacy["tokens"][USDC]["read_at"] == "latest block"


# ---------------------------------------------------------------- Uniswap V4 pool lifecycle events (A11)
V4_POOL_MANAGER = "0x000000000004444c5dc75cb358380d2e3de08a90"   # bundled pack (Uniswap docs)
POOL_ID = "0x" + "9a" * 32
HOOKS = "0x" + "c0de" * 10


def v4_initialize(hooks="0x" + "00" * 20):
    return {"address": V4_POOL_MANAGER, "logIndex": "0x4",
            "topics": [defi.topic("Initialize(bytes32,address,address,uint24,int24,address,uint160,int24)"),
                       POOL_ID, addr_topic("0x" + "00" * 20), addr_topic(TOKEN0)],
            "data": "0x" + word(3000) + word(60) + word(int(hooks, 16)) + word(1 << 96) + word(-887220)}


def v4_modify(delta=-5 * 10**15):
    return {"address": V4_POOL_MANAGER, "logIndex": "0x5",
            "topics": [defi.topic("ModifyLiquidity(bytes32,address,int24,int24,int256,bytes32)"), POOL_ID, addr_topic(USER)],
            "data": "0x" + word(-600) + word(600) + word(delta) + "00" * 32}


def test_v4_initialize_and_modify_liquidity_decode_with_signed_fields():
    init = defi.decode_log(v4_initialize())
    assert init["action"] == "pool_initialize" and init["family"].startswith("Uniswap V4")
    assert init["fields"]["pool_id"] == POOL_ID and init["fields"]["currency0"] == "0x" + "00" * 20
    assert init["fields"]["currency1"] == TOKEN0 and init["fields"]["tick"] == "-887220"
    modify = defi.decode_log(v4_modify())
    assert modify["action"] == "liquidity_change"
    assert (modify["fields"]["tick_lower"], modify["fields"]["liquidity_delta"]) == ("-600", str(-5 * 10**15))
    assert modify["fields"]["salt"] == "0x" + "00" * 32


@pytest.mark.asyncio
async def test_v4_events_are_attributed_to_the_official_pool_manager_and_hooks_are_flagged(packs):
    out = await defi.decode_receipt("ethereum", receipt(v4_initialize(HOOKS), v4_modify()), FakeAdapter())
    init, modify = out["events"]
    assert init["attribution"]["level"] == modify["attribution"]["level"] == "OFFICIAL CONTRACT"
    assert init["fields"]["hooks"] == HOOKS and "hooks contract" in init["fields"]["hooks_note"]
    plain = await defi.decode_receipt("ethereum", receipt(v4_initialize()), FakeAdapter())
    assert "hooks_note" not in plain["events"][0]["fields"]
    assert out["actions"] == {"pool_initialize": 1, "liquidity_change": 1}


# ---------------------------------------------------------------- bounded V4 pool history (A11)
class PoolHistoryRPC:
    def __init__(self, logs_by_window=None, fail_after=None, head=50_000):
        self.head, self.ranges, self.fail_after = head, [], fail_after
        self.logs_by_window = logs_by_window or {}

    async def rpc(self, method, params, cache=True):
        if method == "eth_blockNumber":
            return hex(self.head)
        query = params[0]
        start, end = int(query["fromBlock"], 16), int(query["toBlock"], 16)
        self.ranges.append((start, end, query["address"], query["topics"][1]))
        if self.fail_after is not None and len(self.ranges) > self.fail_after:
            from app.chains.base import SourceUnavailable
            raise SourceUnavailable("Ethereum RPC error: block range is too wide")
        return [l for (s, e), logs in self.logs_by_window.items() if start <= s and e <= end for l in logs]

    def source_name(self):
        return "test RPC"


def at_block(log, block, tx="0x" + "77" * 32):
    return {**log, "blockNumber": hex(block), "transactionHash": tx}


def test_pool_history_scans_newest_windows_from_the_official_manager_only():
    other_pool = {**v4_modify(), "topics": [v4_modify()["topics"][0], "0x" + "11" * 32, addr_topic(USER)]}
    lookalike = {**v4_modify(), "address": "0x" + "66" * 20}
    rpc = PoolHistoryRPC({(49_500, 49_500): [at_block(v4_modify(), 49_500)],
                          (48_200, 48_200): [at_block(v4_initialize(HOOKS), 48_200), at_block(other_pool, 48_200),
                                             at_block(lookalike, 48_200)]})
    out = asyncio.run(defi.v4_pool_history("ethereum", POOL_ID, 2_000, rpc))
    assert rpc.ranges[0][:2] == (49_001, 50_000) and rpc.ranges[1][:2] == (48_001, 49_000)
    assert all(r[2] == V4_POOL_MANAGER and r[3] == POOL_ID for r in rpc.ranges)
    assert [e["action"] for e in out["events"]] == ["liquidity_change", "pool_initialize"]
    assert out["events"][0]["block"] == 49_500 and out["complete_for_range"] is True
    assert (out["scanned_from_block"], out["scanned_to_block"]) == (48_001, 50_000)
    assert out["attribution"] == "OFFICIAL CONTRACT" and "hooks_note" not in out["events"][1]["fields"]


def test_pool_history_marks_a_failed_window_incomplete_and_keeps_earlier_events():
    rpc = PoolHistoryRPC({(49_900, 49_900): [at_block(v4_modify(), 49_900)]}, fail_after=1)
    out = asyncio.run(defi.v4_pool_history("ethereum", POOL_ID, 5_000, rpc))
    assert out["complete_for_range"] is False and "range is too wide" in out["error"]
    assert len(out["events"]) == 1 and out["scanned_from_block"] == 49_001


def test_pool_history_is_bounded_and_validates_input():
    many = [at_block({**v4_modify(), "logIndex": hex(i)}, 49_999) for i in range(defi.POOL_HISTORY_MAX_EVENTS + 5)]
    out = asyncio.run(defi.v4_pool_history("ethereum", POOL_ID, 99_999, PoolHistoryRPC({(49_999, 49_999): many})))
    assert out["truncated"] is True and len(out["events"]) == defi.POOL_HISTORY_MAX_EVENTS
    assert out["requested_blocks"] == defi.POOL_HISTORY_MAX_BLOCKS and out["complete_for_range"] is False
    with pytest.raises(ValueError):
        asyncio.run(defi.v4_pool_history("ethereum", "0x1234", 1_000, PoolHistoryRPC()))
    with pytest.raises(defi.NotSupported):
        asyncio.run(defi.v4_pool_history("fuse", POOL_ID, 1_000, PoolHistoryRPC()))


def test_pool_history_route_meters_and_rejects_bad_requests(monkeypatch):
    from app.auth import get_current_user
    async def fake_history(network, pool_id, blocks):
        return {"network": network, "pool_id": pool_id, "events": [], "blocks": blocks}
    monkeypatch.setattr(defi, "v4_pool_history", fake_history)
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: {"id": "admin-1", "email": "admin@example.test",
                                                          "role": "super_admin", "tenant_id": "default", "is_active": True}
    try:
        client = TestClient(app)
        ok = client.get(f"/api/v1/intel/defi/ethereum/v4-pool/{POOL_ID}", params={"blocks": 2000})
        assert ok.status_code == 200 and ok.json()["blocks"] == 2000
        assert client.get(f"/api/v1/intel/defi/ethereum/v4-pool/{POOL_ID}", params={"blocks": 50}).status_code == 422
        with connect() as db:
            statuses = [r[0] for r in db.execute("SELECT status FROM search_usage WHERE user_id='admin-1'")]
        assert "consumed" in statuses
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous


BALANCER_VAULT = "0xba12222222228d8ba445958a75a0704d566bf2c8"   # bundled pack (Balancer deployments)


def balancer_swap(pool=POOL_ID, contract=BALANCER_VAULT):
    return {"address": contract, "logIndex": "0x2",
            "topics": [defi.topic("Swap(bytes32,address,address,uint256,uint256)"), pool, addr_topic(TOKEN0), addr_topic(TOKEN1)],
            "data": "0x" + word(10**6) + word(4 * 10**14)}


def test_balancer_pool_history_reads_vault_swaps_for_the_pool_only():
    rpc = PoolHistoryRPC({(49_800, 49_800): [at_block(balancer_swap(), 49_800),
                                             at_block(balancer_swap("0x" + "11" * 32), 49_800),
                                             at_block(balancer_swap(contract="0x" + "66" * 20), 49_800)]})
    out = asyncio.run(defi.pool_history("ethereum", "balancer-v2", POOL_ID, 1_000, rpc))
    assert rpc.ranges[0][2] == BALANCER_VAULT and rpc.ranges[0][3] == POOL_ID
    assert out["protocol"] == "balancer-v2" and out["pool_manager"]["label"] == "Balancer V2 Vault"
    assert [e["fields"]["token_in"] for e in out["events"]] == [TOKEN0] and out["actions"] == {"swap": 1}
    assert any("Balancer V2 Vault" in x for x in out["limitations"])
    with pytest.raises(defi.NotSupported):
        asyncio.run(defi.pool_history("celo", "balancer-v2", POOL_ID, 1_000, PoolHistoryRPC()))
    with pytest.raises(defi.NotSupported):
        asyncio.run(defi.pool_history("ethereum", "curve", POOL_ID, 1_000, PoolHistoryRPC()))


def balance_changed(deltas=(10**6, 5 * 10**17), fees=(0, 0), tokens=(TOKEN0, TOKEN1), pool=POOL_ID, raw=None):
    def array(values):
        return word(len(values)) + "".join(word(v) for v in values)
    head = 3 * 32
    a = array([int(t, 16) for t in tokens])
    b = array(list(deltas))
    c = array(list(fees))
    data = word(head) + word(head + len(a) // 2) + word(head + (len(a) + len(b)) // 2) + a + b + c
    return {"address": BALANCER_VAULT, "logIndex": "0x3",
            "topics": [defi.topic(defi.BALANCER_BALANCE_CHANGED), pool, addr_topic(USER)], "data": "0x" + (raw or data)}


def test_balancer_pool_balance_changes_decode_dynamic_arrays_with_direction():
    join = defi.decode_log(balance_changed())
    assert join["action"] == "liquidity_change" and join["fields"]["direction"] == "join"
    assert join["fields"]["tokens"] == [TOKEN0, TOKEN1] and join["fields"]["liquidity_provider"] == USER
    assert join["fields"]["deltas"] == [str(10**6), str(5 * 10**17)]
    exit_ = defi.decode_log(balance_changed(deltas=(-(10**6), -1), fees=(3, 0)))
    assert exit_["fields"]["direction"] == "exit" and exit_["fields"]["deltas"][0] == str(-(10**6))
    assert exit_["fields"]["protocol_fee_amounts"] == ["3", "0"]
    assert defi.decode_log(balance_changed(deltas=(5, -5)))["fields"]["direction"] == "mixed"


@pytest.mark.parametrize("raw", [
    word(32 * 99) + word(0) + word(0),                                  # offset outside the data
    word(96) + word(160) + word(224) + word(1) + word(1) + word(2),     # array runs past the data
    word(96) + word(96) + word(96) + word(17) + "00" * 32 * 17,         # more items than the bound
    "ab" * 31,                                                          # not whole words
])
def test_malformed_balance_change_data_is_not_decoded(raw):
    assert defi.decode_log(balance_changed(raw=raw)) is None


def test_mismatched_array_lengths_are_not_decoded():
    assert defi.decode_log(balance_changed(deltas=(1,), fees=(0, 0))) is None


def test_balancer_pool_history_includes_balance_changes():
    rpc = PoolHistoryRPC({(49_700, 49_700): [at_block(balancer_swap(), 49_700), at_block(balance_changed(), 49_700)]})
    out = asyncio.run(defi.pool_history("ethereum", "balancer-v2", POOL_ID, 1_000, rpc))
    assert len(rpc.ranges[0]) == 4 and out["actions"] == {"swap": 1, "liquidity_change": 1}
    assert any(e["event"] == "PoolBalanceChanged" for e in out["events"])


# ---------------------------------------------------------------- ERC-4337 receipt normalization (S2.14)
ENTRY_POINT_LOOKALIKE = "0x" + "ee" * 20


def aa_log(signature, indexed, data=()):
    return {"address": ENTRY_POINT_LOOKALIKE, "logIndex": "0x7",
            "topics": [defi.topic(signature), *indexed],
            "data": "0x" + "".join(word(v) for v in data)}


def test_erc4337_user_operation_event_has_normalized_receipt_evidence_without_sponsorship_claim():
    signature = "UserOperationEvent(bytes32,address,address,uint256,bool,uint256,uint256)"
    user_hash = "0x" + "ab" * 32
    paymaster = "0x" + "55" * 20
    event = defi.decode_log(aa_log(signature, [user_hash, addr_topic(USER), addr_topic(paymaster)],
                                   [42, 1, 120000, 80000]))
    assert event["action"] == "user_operation"
    assert event["fields"] == {"user_op_hash": user_hash, "sender": USER, "paymaster": paymaster,
                               "nonce": "42", "success": True, "actual_gas_cost": "120000",
                               "actual_gas_used": "80000"}
    assert event["normalized"]["paymaster_indicated"] is True
    assert event["normalized"]["contract_attribution_verified"] is False
    assert "not necessarily free" in event["normalized"]["gas_payment_note"]
    false_result = defi.decode_log(aa_log(signature, [user_hash, addr_topic(USER), addr_topic("0x" + "00" * 20)],
                                          [43, 0, 900, 600]))
    assert false_result["fields"]["success"] is False
    assert false_result["normalized"]["paymaster_indicated"] is False


def test_erc4337_deployment_and_eip7702_events_normalize_only_reported_fields():
    deployed = defi.decode_log(aa_log("AccountDeployed(bytes32,address,address,address)",
        ["0x" + "ab" * 32, addr_topic(USER)], [int(TOKEN0, 16), 0]))
    assert deployed["normalized"]["observation"] == "account_deployed"
    assert deployed["normalized"]["factory"] == TOKEN0
    ignored = defi.decode_log(aa_log("IgnoredInitCode(bytes32,address,address)",
        ["0x" + "ab" * 32, addr_topic(USER)], [int(TOKEN1, 16)]))
    assert ignored["normalized"]["unused_factory"] == TOKEN1
    initialized = defi.decode_log(aa_log("EIP7702AccountInitialized(bytes32,address,address)",
        ["0x" + "ab" * 32, addr_topic(USER), addr_topic(TOKEN1)]))
    assert initialized["normalized"]["delegate"] == TOKEN1
    prefund_log = aa_log("UserOperationPrefundTooLow(bytes32,address,uint256)",
        ["0x" + "ab" * 32, addr_topic(USER)], [8])
    prefund = defi.decode_log(prefund_log)
    assert prefund["normalized"]["nonce"] == "8"
    assert defi.decode_log({**prefund_log, "topics": prefund_log["topics"][:-1]}) is None


@pytest.mark.parametrize("invalid", [2, 255, 1 << 255])
def test_erc4337_noncanonical_abi_bool_is_not_decoded(invalid):
    signature = "UserOperationEvent(bytes32,address,address,uint256,bool,uint256,uint256)"
    log = aa_log(signature, ["0x" + "ab" * 32, addr_topic(USER), addr_topic("0x" + "00" * 20)],
                 [1, invalid, 2, 3])
    assert defi.decode_log(log) is None


@pytest.mark.asyncio
async def test_erc4337_signature_never_attributes_emitter_as_protocol(packs):
    signature = "UserOperationEvent(bytes32,address,address,uint256,bool,uint256,uint256)"
    log = aa_log(signature, ["0x" + "ab" * 32, addr_topic(USER), addr_topic("0x" + "00" * 20)],
                 [1, 1, 2, 3])
    out = await defi.decode_receipt("ethereum", receipt(log), FakeAdapter())
    event = out["events"][0]
    assert event["attribution"]["level"] == "SIGNATURE ONLY"
    assert event["attribution"]["protocol"] is None
    assert out["protocols"] == []
    assert any("No generic ERC-7683 settlement" in limit for limit in out["limitations"])



def test_uniswapx_fill_signature_normalizes_as_unattributed_intent_observation():
    signature = "Fill(bytes32,address,address,uint256)"
    order_hash = "0x" + "cd" * 32
    log = aa_log(signature, [order_hash, addr_topic(USER), addr_topic(TOKEN0)], [17])
    event = defi.decode_log(log)
    assert event["action"] == "intent_fill"
    assert event["fields"] == {"order_hash": order_hash, "filler": USER, "swapper": TOKEN0, "nonce": "17"}
    assert event["normalized"]["observation"] == "protocol_specific_intent_fill_signature"
    assert event["normalized"]["contract_attribution_verified"] is False
    assert event["normalized"]["cross_chain_settlement_verified"] is False
    assert "Signature-only" in event["normalized"]["note"]
    assert defi.decode_log({**log, "topics": log["topics"][:-1]}) is None
    assert defi.decode_log({**log, "data": "0x"}) is None


@pytest.mark.parametrize("bad_topic", ["0x1234", "0x" + "gg" * 32, "0x" + "11" * 33])
def test_uniswapx_fill_rejects_malformed_indexed_topic_values(bad_topic):
    log = aa_log("Fill(bytes32,address,address,uint256)",
                 ["0x" + "cd" * 32, addr_topic(USER), addr_topic(TOKEN0)], [17])
    malformed = list(log["topics"])
    malformed[2] = bad_topic
    assert defi.decode_log({**log, "topics": malformed}) is None


@pytest.mark.parametrize("bad_data", ["0x" + "00" * 31, "0x" + "zz" * 32, "0x" + "00" * 33])
def test_uniswapx_fill_rejects_malformed_uint256_data(bad_data):
    log = aa_log("Fill(bytes32,address,address,uint256)",
                 ["0x" + "cd" * 32, addr_topic(USER), addr_topic(TOKEN0)], [17])
    assert defi.decode_log({**log, "data": bad_data}) is None


@pytest.mark.asyncio
async def test_uniswapx_fill_lookalike_remains_signature_only(packs):
    log = aa_log("Fill(bytes32,address,address,uint256)",
                 ["0x" + "cd" * 32, addr_topic(USER), addr_topic(TOKEN0)], [17])
    out = await defi.decode_receipt("ethereum", receipt(log), FakeAdapter())
    event = out["events"][0]
    assert event["attribution"]["level"] == "SIGNATURE ONLY"
    assert event["attribution"]["protocol"] is None
    assert out["protocols"] == []
    assert out["actions"] == {"intent_fill": 1}
