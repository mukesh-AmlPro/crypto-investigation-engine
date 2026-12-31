"""S2.15.03 second, on-chain price for a transaction's coin. TEST FIXTURE chain reads and prices only."""
import asyncio
from decimal import Decimal

from fastapi.testclient import TestClient

from app.chains.base import SourceUnavailable
from app.intel import onchain_price as op
from app.main import app
from test_governance import w
from test_monitoring import INV, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from test_protocol_checks import POOL, USDC, WETH, Chain, feed_chain, now

TX_BLOCK = 5_000
HASH = "0x" + "ab" * 32
TICK = 200311  # about 2,000 USDC per WETH with token0 USDC (6 decimals) and token1 WETH (18)


def swap(block, tick=TICK, index=0, root=None):
    root = int(Decimal("1.0001") ** (Decimal(tick) / 2) * 2 ** 96) if root is None else root
    return {"address": POOL, "topics": [op.SWAP, "0x" + w(1), "0x" + w(2)], "blockNumber": hex(block), "logIndex": hex(index),
            "transactionHash": "0x" + w(block), "data": "0x" + w(1) + w(2) + w(root) + w(5) + w(TICK)}


class TxChain(Chain):
    """The protocol-check fixture node, which also answers the transaction."""
    def __init__(self, logs=(), block=TX_BLOCK, **kw):
        base = feed_chain(**kw)
        super().__init__({}, base.codes, base.meta, logs)
        self.calls, self.block = base.calls, block

    async def transaction(self, tx_hash):
        stamp = now(self.block)
        from datetime import datetime, timezone
        return {"tx_hash": tx_hash, "block": self.block, "timestamp": datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def prices(price=2010, stamp=None):
    async def fetch(keys, when):
        assert len(keys) == 1 and keys[0].startswith("coingecko:")
        return {} if price is None else {keys[0]: {"price": price, "timestamp": stamp or when, "confidence": 0.99}}
    return fetch


run = lambda chain, fetch=None, network="ethereum": asyncio.run(op.compare(network, HASH, chain, fetch or prices()))


def test_the_market_price_is_compared_with_the_pools_last_trade_before_the_block():
    d = run(TxChain([swap(TX_BLOCK - 10), swap(TX_BLOCK - 40, tick=TICK + 500)]))
    assert d["state"] == "COMPARED" and d["asset"] == "ETH" and d["market"]["price"] == "2010"
    assert abs(float(d["onchain"]["price"]) - 2000) < 1 and d["onchain"]["trade_block"] == TX_BLOCK - 10
    assert d["onchain"]["seconds_before_transaction"] == 120 and d["onchain"]["pool"] == POOL
    assert 0.45 < float(d["difference_percent"]) < 0.55
    assert "1 USDC is counted as 1 US dollar." in d["onchain"]["assumptions"] and "today" in d["onchain"]["how_chosen"]
    assert d["sources"]["onchain"]["kind"] == "on-chain" and any("not proof" in n for n in d["notes"])


def test_a_trade_in_the_transactions_own_block_or_later_is_not_used():
    d = run(TxChain([swap(TX_BLOCK), swap(TX_BLOCK + 3, tick=TICK + 900), swap(TX_BLOCK - 2, tick=TICK + 100, index=7), swap(TX_BLOCK - 2, index=3)]))
    assert d["onchain"]["trade_block"] == TX_BLOCK - 2 and abs(float(d["onchain"]["price"]) - 1980.1) < 1   # the later log in that block


def test_older_windows_are_read_until_a_trade_is_found_and_then_reading_stops():
    d = run(TxChain([swap(TX_BLOCK - 250)]))
    assert d["state"] == "COMPARED" and d["onchain"]["trade_block"] == TX_BLOCK - 250
    d = run(TxChain([swap(TX_BLOCK - op.WINDOW * op.MAX_WINDOWS - 1)]))
    assert d["state"] == "NOT_COMPARED" and "no trade in the 600 blocks" in d["reason"] and d["difference_percent"] is None


def test_a_trade_more_than_an_hour_away_is_not_compared():
    d = run(TxChain([swap(TX_BLOCK - 400)]))   # 4,800 seconds at 12 s a block
    assert d["state"] == "NOT_COMPARED" and "more than an hour" in d["reason"] and d["onchain"]["seconds_before_transaction"] == 4800


def test_the_pool_order_does_not_change_the_price():
    d = run(TxChain([swap(TX_BLOCK - 1, tick=-TICK)], pool_tokens=(WETH, USDC)))
    assert d["state"] == "COMPARED" and abs(float(d["onchain"]["price"]) - 2000) < 1


def test_a_missing_market_price_still_shows_the_onchain_price():
    d = run(TxChain([swap(TX_BLOCK - 1)]), prices(None))
    assert d["state"] == "NOT_COMPARED" and "only the on-chain price" in d["reason"] and d["onchain"]["state"] == "FOUND"

    async def down(keys, when):
        from app.chains.base import ChainError
        raise ChainError("TEST FIXTURE prices down")
    assert run(TxChain([swap(TX_BLOCK - 1)]), down)["market"]["price"] is None


def test_unusable_trades_pools_and_networks_are_named():
    assert "usable price" in run(TxChain([swap(TX_BLOCK - 1, root=0)]))["reason"]
    assert "decimals" in run(TxChain([swap(TX_BLOCK - 1)], meta={USDC: ("USDC", None), WETH: ("WETH", 18)}))["reason"]
    d = run(TxChain([swap(TX_BLOCK - 1)]), network="bitcoin")
    assert d["state"] == "NOT_COMPARED" and "no official Uniswap V3 factory" in d["reason"]
    assert "No market-data price" in run(TxChain(), network="fixture-net")["reason"]


def test_a_failing_log_read_is_an_error_not_a_missing_price():
    chain = TxChain([swap(TX_BLOCK - 1)])
    chain.refuse = TX_BLOCK + 1
    try:
        run(chain)
    except SourceUnavailable:
        pass
    else:
        raise AssertionError("a refused log read must not look like 'no trade'")


def test_swap_price_and_difference():
    root = int(Decimal("1.0001") ** (Decimal(TICK) / 2) * 2 ** 96)
    data = w(1) + w(2) + w(root) + w(5) + w(TICK)
    assert abs(op.swap_price(data, (6, 18), False) - 2000) < 1
    assert op.swap_price(data[:200], (6, 18), False) is None
    assert op.difference(Decimal(2200), Decimal(2000)) == "+10.000" and op.difference(None, Decimal(1)) is None


def test_the_route_needs_a_sign_in_an_evm_network_and_a_full_hash(monkeypatch):
    client = TestClient(app)
    path = f"/api/v1/intel/usd/compare/ethereum/{HASH}"
    app.dependency_overrides.clear()
    assert client.get(path).status_code in (401, 403)
    as_user(INV)

    async def answer(network, tx_hash, adapter):
        return {"asked": [network, tx_hash]}
    monkeypatch.setattr(op, "compare", answer)
    assert client.get(path).json()["asked"] == ["ethereum", HASH]
    assert client.get(path[:-2]).status_code == 422
    assert client.get(f"/api/v1/intel/usd/compare/bitcoin/{HASH}").status_code == 422
    assert client.get(f"/api/v1/intel/usd/compare/not-a-net/{HASH}").status_code == 404
