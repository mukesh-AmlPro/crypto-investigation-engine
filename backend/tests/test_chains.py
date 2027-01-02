"""Adapter tests with recorded-format fixtures (TEST DATA, not real investigation results).

Each fixture mirrors the documented response shape of the public source. Live
behaviour is verified separately with `python -m app.chains.health`.
"""
import asyncio
import base64
import json

import httpx
import pytest

from app.chains import base
from app.chains.account import decode_account_info, polkadot_storage_key
from app.chains.registry import ORDER, get_adapter
from app.chains.vectors import VALID

ETH = "0xd8da6bf26964af9d7eed9e03e53415d37aa96045"
CP = "0x00000000000000000000000000000000000000aa"


class Status:
    def __init__(self, code):
        self.code = code


class Router:
    def __init__(self, routes):
        self.routes = routes  # list of (method, substring, body_match or None, payload or callable)
        self.calls = []

    def __call__(self, request: httpx.Request):
        url = str(request.url)
        body = request.content.decode() if request.content else ""
        self.calls.append((request.method, url, body))
        for method, part, needle, payload in self.routes:
            if request.method == method and part in url and (needle is None or needle in body):
                if isinstance(payload, Status):
                    return httpx.Response(payload.code, json={})
                return httpx.Response(200, json=payload(request) if callable(payload) else payload)
        return httpx.Response(404, json={"error": "no fixture", "url": url})


@pytest.fixture()
def mock(monkeypatch):
    def install(routes):
        router = Router(routes)
        monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(router))
        base.CACHE.items.clear()
        return router
    yield install
    base.CACHE.items.clear()


def run(coro):
    return asyncio.run(coro)


@pytest.mark.parametrize("network,method,path,needle,payload", [
    ("bitcoin", "GET", "/blocks/8", None,
     [{"height": 8, "id": "ab" * 32, "previousblockhash": "cd" * 32, "timestamp": 1700000000, "tx_count": 1}]),
    ("ethereum", "POST", "/", "eth_getBlockByNumber",
     {"result": {"number": "0x8", "hash": "0x" + "ab" * 32, "parentHash": "0x" + "cd" * 32,
                 "timestamp": hex(1700000000), "transactions": ["0x" + "aa" * 32]}}),
    ("tron", "POST", "/wallet/getblockbynum", '"num":8',
     {"blockID": "ab" * 32, "block_header": {"raw_data": {"number": 8, "parentHash": "cd" * 32,
                                                           "timestamp": 1700000000000}}, "transactions": [{}]}),
])
def test_priority_chains_return_normalized_block_evidence(mock, network, method, path, needle, payload):
    from fastapi.testclient import TestClient
    from app.main import app

    provider = mock([(method, path, needle, payload)])
    adapter = get_adapter(network)
    response = TestClient(app).get(f"/api/v1/chains/{network}/block/8")
    assert response.status_code == 200
    block = response.json()
    assert block["network"] == network and block["height"] == 8
    assert block["block_hash"].removeprefix("0x") == "ab" * 32
    assert block["previous_hash"].removeprefix("0x") == "cd" * 32
    assert block["timestamp"] == "2023-11-14T22:13:20+00:00" and block["transaction_count"] == 1
    assert block["source"] and block["retrieved_at"] and "source_url" not in block
    assert "block" in adapter.capabilities and "Finality" in block["coverage_note"]
    assert len(provider.calls) <= 6 and block["chain_state"]["state"] in ("UNKNOWN", "FINAL"), "the newest block and the one before are asked too"
    if network == "ethereum":
        assert json.loads(provider.calls[0][2])["params"] == ["0x8", False]
        assert block["transaction_hashes"] == ["0x" + "aa" * 32]
    else:
        assert block["transaction_hashes"] == []


def test_block_transaction_sample_is_bounded_and_validated():
    adapter = get_adapter("ethereum")
    hashes = ["malformed", "0x" + "AB" * 32, "ab" * 32] + [f"{i:064x}" for i in range(30)]
    block = adapter.block_result(8, height=8, block_hash="ab" * 32, timestamp=1700000000,
                                 previous_hash=None, transaction_count=len(hashes), transaction_hashes=hashes)
    assert len(block["transaction_hashes"]) == 23
    assert block["transaction_hashes"][0] == "0x" + "ab" * 32
    assert block["transaction_count"] == 33


def test_tron_genesis_preserves_omitted_zero_fields(mock):
    mock([("POST", "/wallet/getblockbynum", '"num":0',
           {"blockID": "00" * 8 + "ab" * 24, "block_header": {"raw_data": {"timestamp": 1700000000000}}})])
    block = run(get_adapter("tron").block(0))
    assert block["height"] == 0 and block["transaction_count"] == 0


def test_block_route_reports_missing_invalid_and_unsupported_data(mock):
    from fastapi.testclient import TestClient
    from app.main import app

    mock([("GET", "/blocks/9", None, []),
          ("GET", "/blocks/8", None, [{"id": "ab" * 32, "height": 7}])])
    client = TestClient(app)
    assert client.get("/api/v1/chains/bitcoin/block/-1").status_code == 422
    assert client.get("/api/v1/chains/bitcoin/block/9").json()["detail"]["code"] == "not_found"
    wrong = client.get("/api/v1/chains/bitcoin/block/8")
    assert wrong.status_code == 502 and "different" in wrong.json()["detail"]["message"]
    unsupported = client.get("/api/v1/chains/solana/block/8")
    assert unsupported.status_code == 501 and unsupported.json()["detail"]["code"] == "not_supported"
    assert client.get("/api/v1/chains/base/block/8").status_code == 404


# ------------------------------------------------------------------ Bitcoin / Litecoin (Esplora)
BTC_ADDR = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
ESPLORA_TX = {"txid": "aa" * 32, "fee": 1000, "status": {"confirmed": True, "block_height": 800000, "block_time": 1700000000},
              "vin": [{"is_coinbase": False, "prevout": {"scriptpubkey_address": "1SenderXX", "value": 300000}}],
              "vout": [{"scriptpubkey_address": BTC_ADDR, "value": 250000}, {"scriptpubkey_address": "1SenderXX", "value": 49000}]}


def test_esplora_balance_history_and_tx(mock):
    mock([("GET", "/address/" + BTC_ADDR + "/txs", None, [ESPLORA_TX]),
          ("GET", "/address/" + BTC_ADDR, None, {"chain_stats": {"funded_txo_sum": 500000, "spent_txo_sum": 100000, "tx_count": 3},
                                                  "mempool_stats": {"funded_txo_sum": 0, "spent_txo_sum": 0, "tx_count": 0}}),
          ("GET", "/tx/" + "aa" * 32, None, ESPLORA_TX),
          ("GET", "/blocks/tip/height", None, 870000)])
    btc = get_adapter("bitcoin")
    bal = run(btc.balance(BTC_ADDR))
    assert bal["balance"] == "0.004" and bal["transaction_count"] == 3 and bal["source"] == "Blockstream Esplora"
    hist = run(btc.history(BTC_ADDR))
    item = hist["items"][0]
    assert item["direction"] == "in" and item["amount"] == "0.0025" and item["from_address"] == "1SenderXX"
    assert item["timestamp"].startswith("2023-11-14") and hist["complete_history"] is True
    tx = run(btc.transaction("aa" * 32))
    assert tx["fee"] == "0.00001" and len(tx["outputs"]) == 2
    assert run(btc.status())["latest_block"] == 870000


def test_esplora_cursor_uses_last_confirmed_anchor_on_full_mempool_mixed_page(mock):
    rows = []
    for i in range(25):
        rows.append({**ESPLORA_TX, "txid": f"{i:064x}",
                     "status": {"confirmed": i == 0, "block_height": 800000 if i == 0 else None,
                                "block_time": 1700000000 if i == 0 else None}})
    anchor = rows[0]["txid"]
    # Match the more-specific chain endpoint before the /txs prefix; the
    # mock router uses substring matching, just like an ordered route table.
    mock([("GET", f"/address/{BTC_ADDR}/txs/chain/{anchor}", None, []),
          ("GET", f"/address/{BTC_ADDR}/txs", None, rows)])
    adapter = get_adapter("bitcoin")
    first = run(adapter.history(BTC_ADDR))
    assert first["next_cursor"] == anchor
    assert first["complete_history"] is False
    assert first["provider_cap"]["page_size"] == 25
    second = run(adapter.history(BTC_ADDR, cursor=first["next_cursor"]))
    assert second["complete_history"] is True


def test_litecoin_history_uses_esplora_schema_and_reports_provider_page_coverage(mock):
    address = VALID["litecoin"][0]
    txid = "ef" * 32
    tx = {
        "txid": txid,
        "fee": 1000,
        "status": {"confirmed": True, "block_height": 2500000, "block_time": 1700000000},
        "vin": [{"prevout": {"scriptpubkey_address": "ltc1qsource", "value": 250000}}],
        "vout": [{"scriptpubkey_address": address, "value": 249000}],
    }
    provider = mock([("GET", "/address/" + address + "/txs", None, [tx])])

    result = run(get_adapter("litecoin").history(address, limit=25))

    assert len(provider.calls) == 1
    assert provider.calls[0][1].startswith("https://litecoinspace.org/api/")
    assert result["network"] == "litecoin"
    assert result["complete_history"] is True
    assert result["coverage_confidence"]["status"] == "PROVIDER_REPORTED_COMPLETE"
    assert result["items"][0]["tx_hash"] == txid
    assert result["items"][0]["direction"] == "in"
    assert result["items"][0]["amount"] == "0.00249"


def test_utxo_outgoing_excludes_change(mock):
    tx = {**ESPLORA_TX, "vin": [{"prevout": {"scriptpubkey_address": BTC_ADDR, "value": 300000}}],
          "vout": [{"scriptpubkey_address": "1Payee", "value": 200000}, {"scriptpubkey_address": BTC_ADDR, "value": 99000}]}
    mock([("GET", "/txs", None, [tx])])
    items = run(get_adapter("bitcoin").history(BTC_ADDR))["items"]
    assert len(items) == 1 and items[0]["direction"] == "out" and items[0]["to_address"] == "1Payee" and items[0]["amount"] == "0.002"


# ------------------------------------------------------------------ Dogecoin (BlockCypher)
def test_dogecoin(mock):
    addr = VALID["dogecoin"][0]
    tx = {"hash": "bb" * 32, "block_height": 5000000, "confirmed": "2024-01-01T00:00:00Z", "fees": 100000000, "confirmations": 5,
          "inputs": [{"prev_hash": "cc" * 32, "addresses": ["DSender"], "output_value": 1000000000}],
          "outputs": [{"addresses": [addr], "value": 900000000}]}
    mock([("GET", f"/addrs/{addr}/balance", None, {"final_balance": 900000000, "final_n_tx": 1, "total_received": 900000000, "total_sent": 0}),
          ("GET", f"/addrs/{addr}/full", None, {"txs": [tx], "hasMore": False}),
          ("GET", "/txs/" + "bb" * 32, None, tx)])
    doge = get_adapter("dogecoin")
    assert run(doge.balance(addr))["balance"] == "9"
    item = run(doge.history(addr))["items"][0]
    assert item["direction"] == "in" and item["amount"] == "9" and item["from_address"] == "DSender"
    assert run(doge.transaction("bb" * 32))["fee"] == "1"


# ------------------------------------------------------------------ Bitcoin Cash (Blockchair)
def test_bitcoin_cash(mock):
    addr = "bitcoincash:qpm2qsznhks23z7629mms6s4cwef74vcwvy22gdx6a"
    h = "dd" * 32
    mock([("GET", "/dashboards/address/", None, {"data": {addr: {"address": {"balance": 150000000, "transaction_count": 1,
                                                                             "received": 150000000, "spent": 0},
                                                                 "transactions": [h]}}}),
          ("GET", f"/dashboards/transactions/{h}", None, {"data": {h: {
              "transaction": {"hash": h, "block_id": 850000, "time": "2024-05-01 10:00:00", "fee": 500},
              "inputs": [{"recipient": "qsender000", "value": 150000500}],
              "outputs": [{"recipient": "qpm2qsznhks23z7629mms6s4cwef74vcwvy22gdx6a", "value": 150000000}]}}})])
    bch = get_adapter("bitcoin-cash")
    assert run(bch.balance(addr))["balance"] == "1.5"
    item = run(bch.history(addr))["items"][0]
    assert item["direction"] == "in" and item["from_address"] == "bitcoincash:qsender000" and item["timestamp"].startswith("2024-05-01T10:00")


def test_bitcoin_cash_falls_back_to_blockbook_when_blockchair_blocks(mock, monkeypatch):
    addr = "bitcoincash:qpm2qsznhks23z7629mms6s4cwef74vcwvy22gdx6a"
    monkeypatch.delenv("AMLPRO_SOURCE_BITCOIN_CASH_BLOCKBOOK_URL", raising=False)
    tx = {"txid": "ab" * 32, "blockHeight": 900000, "blockTime": 1730000000, "fees": "300", "confirmations": 9,
          "vin": [{"addresses": ["qsender111"], "value": "200000300"}], "vout": [{"addresses": [addr], "value": "200000000"}]}
    mock([("GET", "blockchair", None, Status(430)),
          ("GET", "blockbook.bch.zelcore.io/api/v2/address/", None, {"balance": "200000000", "txs": 1, "totalReceived": "200000000",
                                                            "totalSent": "0", "transactions": [tx], "page": 1, "totalPages": 1})])
    bch = get_adapter("bitcoin-cash")
    bal = run(bch.balance(addr))
    assert bch.blockbook == "https://blockbook.bch.zelcore.io"
    assert bal["balance"] == "2" and bal["source"] == "Blockbook"
    item = run(bch.history(addr))["items"][0]
    assert item["direction"] == "in" and item["amount"] == "2" and item["from_address"] == "bitcoincash:qsender111"


def test_bitcoin_cash_rate_limit_surfaces_when_fallback_is_disabled(mock):
    addr = "bitcoincash:qpm2qsznhks23z7629mms6s4cwef74vcwvy22gdx6a"
    mock([("GET", "blockchair", None, Status(430))])
    bch = get_adapter("bitcoin-cash")
    bch.blockbook = ""
    with pytest.raises(base.RateLimited, match="430"):
        run(bch.balance(addr))


# ------------------------------------------------------------------ Cardano (Koios)
def test_cardano(mock):
    addr = VALID["cardano"][0]
    tx = {"tx_hash": "ee" * 32, "block_height": 10000000, "tx_timestamp": 1710000000, "fee": "170000",
          "inputs": [{"payment_addr": {"bech32": "addr1sender"}, "value": "10000000"}],
          "outputs": [{"payment_addr": {"bech32": addr}, "value": "9830000"}]}
    mock([("POST", "/address_info", None, [{"balance": "9830000", "stake_address": "stake1x",
                                            "utxo_set": [{"asset_list": [{"policy_id": "ab" * 28, "asset_name": "4d494e", "quantity": "5", "decimals": 0}]}]}]),
          ("POST", "/address_txs", None, [{"tx_hash": "ee" * 32, "block_height": 10000000}]),
          ("POST", "/tx_info", None, [tx])])
    ada = get_adapter("cardano")
    bal = run(ada.balance(addr))
    assert bal["balance"] == "9.83" and bal["tokens"][0]["asset"] == "MIN"
    item = run(ada.history(addr))["items"][0]
    assert item["direction"] == "in" and item["amount"] == "9.83"


# ------------------------------------------------------------------ EVM (RPC + Blockscout / Etherscan)
def _rpc(request):
    body = json.loads(request.content)
    m = body["method"]
    erc1155_single_data = "0x" + f"{7:064x}" + f"{3:064x}"
    erc1155_batch_data = "0x" + "".join(f"{v:064x}" for v in (64, 160, 2, 7, 8, 2, 3, 4))
    results = {
        "eth_getBalance": hex(2 * 10 ** 18), "eth_blockNumber": hex(21000000), "eth_chainId": "0x1",
        "eth_getTransactionByHash": {"hash": "0x" + "11" * 32, "from": ETH, "to": "0x" + "cc" * 20, "value": hex(10 ** 17),
                                     "blockNumber": hex(21000000), "gasPrice": hex(10 ** 9), "input": "0xa9059cbb"},
        "eth_getTransactionReceipt": {"status": "0x1", "gasUsed": hex(21000), "effectiveGasPrice": hex(10 ** 9),
                                      "logs": [{"address": "0x" + "cc" * 20, "data": hex(2500000),
                                                "topics": ["0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef",
                                                           "0x" + "0" * 24 + ETH[2:], "0x" + "0" * 24 + CP[2:]]},
                                               {"address": "0x" + "dd" * 20, "data": "0x",
                                                "topics": ["0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef",
                                                           "0x" + "0" * 24 + ETH[2:], "0x" + "0" * 24 + CP[2:],
                                                           "0x" + "0" * 63 + "2a"]},
                                               {"address": "0x" + "ee" * 20, "data": erc1155_single_data,
                                                "topics": ["0xc3d58168c5ae7397731d063d5bbf3d657854427343f4c083240f7aacaa2d0f62",
                                                           "0x" + "0" * 24 + ETH[2:], "0x" + "0" * 24 + ETH[2:],
                                                           "0x" + "0" * 24 + CP[2:]]},
                                               {"address": "0x" + "ee" * 20, "data": erc1155_batch_data,
                                                "topics": ["0x4a39dc06d4c0dbc64b70af90fd698a233a518aa5d07e595d983b8c0526c8f7fb",
                                                           "0x" + "0" * 24 + ETH[2:], "0x" + "0" * 24 + ETH[2:],
                                                           "0x" + "0" * 24 + CP[2:]]}]},
        "eth_getBlockByNumber": {"timestamp": hex(1730000000)},
    }
    if m == "eth_call":
        data = body["params"][0]["data"]
        if data == "0x313ce567":
            return {"jsonrpc": "2.0", "id": 1, "result": hex(6)}
        sym = b"USDT".ljust(32, b"\0")
        return {"jsonrpc": "2.0", "id": 1, "result": "0x" + (32).to_bytes(32, "big").hex() + (4).to_bytes(32, "big").hex() + sym.hex()}
    return {"jsonrpc": "2.0", "id": 1, "result": results[m]}


def test_evm_rpc_balance_tx_and_blockscout_history(mock):
    mock([("POST", "publicnode", None, _rpc),
          ("GET", "/token-balances", None, [{"token": {"type": "ERC-20", "symbol": "USDC", "decimals": "6", "address": "0xUSDC"}, "value": "1500000"}]),
          ("GET", "/transactions", None, {"items": [{"hash": "0x" + "22" * 32, "block_number": 1, "timestamp": "2024-01-02T00:00:00Z",
                                                      "from": {"hash": CP}, "to": {"hash": ETH}, "value": str(3 * 10 ** 18),
                                                      "fee": {"value": "21000"}, "status": "ok"}], "next_page_params": None}),
          ("GET", "/token-transfers", None, {"items": [{"transaction_hash": "0x" + "33" * 32, "timestamp": "2024-01-03T00:00:00Z",
                                                         "from": {"hash": ETH}, "to": {"hash": CP},
                                                         "token": {"symbol": "USDT", "decimals": "6", "address": "0xdAC1"},
                                                         "total": {"value": "1000000", "decimals": "6"}, "block_number": 2}],
                                              "next_page_params": {"block_number": 1, "index": 0}})])
    eth = get_adapter("ethereum")
    bal = run(eth.balance(ETH))
    assert bal["balance"] == "2" and bal["tokens"][0] == {"asset": "USDC", "contract": "0xusdc", "balance": "1.5"}
    hist = run(eth.history(ETH))
    assert [i["direction"] for i in hist["items"]] == ["out", "in"] and hist["items"][0]["asset"] == "USDT"
    assert hist["next_cursor"] and hist["complete_history"] is False
    tx = run(eth.transaction("0x" + "11" * 32))
    assert tx["status"] == "success" and tx["fee"] == "0.000021" and tx["contract_interaction"] is True
    token = [t for t in tx["transfers"] if t["kind"] == "token"][0]
    assert token["asset"] == "USDT" and token["amount"] == "2.5" and token["to_address"] == CP
    nft = [t for t in tx["transfers"] if t["kind"] == "nft"][0]
    assert nft["token_standard"] == "ERC-721" and nft["token_id"] == "42"
    assert nft["amount"] == "1" and nft["contract"] == "0x" + "dd" * 20
    multi = [t for t in tx["transfers"] if t["kind"] == "multi_token"]
    assert [(t["token_id"], t["amount"]) for t in multi] == [("7", "3"), ("7", "3"), ("8", "4")]
    assert all(t["token_standard"] == "ERC-1155" for t in multi)
    assert run(eth.status())["chain_id"] == 1


def test_evm_chain_id_mismatch_is_reported(mock):
    mock([("POST", "bsc-rpc", None, lambda r: {"jsonrpc": "2.0", "id": 1, "result": "0x1"})])
    with pytest.raises(base.SourceUnavailable, match="chain id"):
        run(get_adapter("bnb-smart-chain").status())


def test_etherscan_history_requires_key(mock, monkeypatch):
    monkeypatch.delenv("AMLPRO_ETHERSCAN_API_KEY", raising=False)
    monkeypatch.setenv("AMLPRO_EVM_RPC_HISTORY", "off")  # without the RPC fallback a key is required
    with pytest.raises(base.NotConfigured):
        run(get_adapter("bnb-smart-chain").history(ETH))
    monkeypatch.setenv("AMLPRO_ETHERSCAN_API_KEY", "k")
    mock([("GET", "action=txlist", None, {"status": "1", "result": [{"hash": "0xabc", "from": CP, "to": ETH, "value": str(10 ** 18),
                                                                     "timeStamp": "1700000000", "blockNumber": "5", "gasUsed": "21000",
                                                                     "gasPrice": "1000000000", "isError": "0"}]}),
          ("GET", "action=tokentx", None, {"status": "0", "message": "No transactions found", "result": []})])
    hist = run(get_adapter("bnb-smart-chain").history(ETH))
    assert hist["items"][0]["asset"] == "BNB" and hist["items"][0]["direction"] == "in"


@pytest.mark.parametrize("message", ["Please specify an address in your request", "limit exceeded"])
def test_evm_rpc_fails_over_when_provider_refuses_broad_log_query(mock, message):
    from app.chains.evm import EVMChain

    router = mock([
        ("POST", "bsc-rpc.publicnode.com", 'eth_getLogs',
         {"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": message}}),
        ("POST", "bsc-dataseed.bnbchain.org", 'eth_getLogs',
         {"jsonrpc": "2.0", "id": 1, "result": [{"blockNumber": "0x10"}]}),
    ])
    adapter = EVMChain("bnb-smart-chain")

    result = run(adapter.rpc(
        "eth_getLogs", [{"fromBlock": "0x1", "toBlock": "0x10", "topics": ["0x" + "1" * 64]}],
        cache=False,
    ))

    assert result == [{"blockNumber": "0x10"}]
    assert len(router.calls) == 2
    assert adapter.rpc_fallbacks[0]["method"] == "eth_getLogs"
    assert adapter.rpc_fallbacks[0]["error"] == "ProviderRefusal"


def test_evm_rpc_does_not_fail_over_for_chain_execution_error(mock):
    router = mock([
        ("POST", "bsc-rpc.publicnode.com", 'eth_getLogs',
         {"jsonrpc": "2.0", "id": 1, "error": {"code": 3, "message": "execution reverted"}}),
    ])

    with pytest.raises(base.SourceUnavailable, match="execution reverted"):
        run(get_adapter("bnb-smart-chain").rpc(
            "eth_getLogs", [{"fromBlock": "0x1", "toBlock": "0x10"}], cache=False,
        ))
    assert len(router.calls) == 1


def test_evm_rpc_fails_over_from_malformed_error_object(mock):
    from app.chains.evm import EVMChain

    router = mock([
        ("POST", "bsc-rpc.publicnode.com", 'eth_blockNumber',
         {"jsonrpc": "2.0", "id": 1, "error": "upstream gateway response"}),
        ("POST", "bsc-dataseed.bnbchain.org", 'eth_blockNumber',
         {"jsonrpc": "2.0", "id": 1, "result": "0x123"}),
    ])
    adapter = EVMChain("bnb-smart-chain")
    assert run(adapter.rpc("eth_blockNumber", [], cache=False)) == "0x123"
    assert len(router.calls) == 2
    assert adapter.rpc_fallbacks[0]["error"] == "MalformedResponse"


# ------------------------------------------------------------------ TRON
def test_tron(mock):
    addr = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
    hexaddr = "41a614f803b6fd780986a42c78ec9c7f77e6ded13c"
    mock([("GET", f"/v1/accounts/{addr}/transactions/trc20", None, {"data": [{"transaction_id": "t1", "from": addr, "to": "TXYZ",
                                                                              "value": "5000000", "block_timestamp": 1700000001000,
                                                                              "token_info": {"symbol": "USDT", "decimals": 6, "address": addr}}], "meta": {}}),
          ("GET", f"/v1/accounts/{addr}/transactions", None, {"data": [{"txID": "t0", "block_timestamp": 1700000000000, "blockNumber": 9,
                                                                         "ret": [{"contractRet": "SUCCESS", "fee": 0}],
                                                                         "raw_data": {"contract": [{"type": "TransferContract", "parameter": {"value": {
                                                                             "owner_address": "410000000000000000000000000000000000000001",
                                                                             "to_address": hexaddr, "amount": 1500000}}}]}}], "meta": {}}),
          ("GET", f"/v1/accounts/{addr}", None, {"data": [{"balance": 2500000, "trc20": [{addr: "7000000"}]}]})])
    trx = get_adapter("tron")
    bal = run(trx.balance(addr))
    assert bal["balance"] == "2.5" and bal["tokens"][0]["asset"] == "USDT" and bal["tokens"][0]["balance"] == "7"
    items = run(trx.history(addr))["items"]
    assert {i["asset"] for i in items} == {"USDT", "TRX"}
    trx_in = [i for i in items if i["asset"] == "TRX"][0]
    assert trx_in["direction"] == "in" and trx_in["amount"] == "1.5" and trx_in["to_address"] == addr


def test_tron_spending_permission_is_not_a_transfer(mock):
    """TronGrid lists Approval events between the TRC-20 transfers. An unlimited permission once read as a payment of 1.15e71 USDT."""
    addr = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
    row = {"from": addr, "to": "TXYZ", "block_timestamp": 1700000001000, "token_info": {"symbol": "USDT", "decimals": 6, "address": addr}}
    mock([("GET", f"/v1/accounts/{addr}/transactions/trc20", None, {"data": [{**row, "transaction_id": "a1", "type": "Approval", "value": str(2 ** 256 - 1)},
                                                                              {**row, "transaction_id": "t1", "type": "Transfer", "value": "5000000"}], "meta": {}}),
          ("GET", f"/v1/accounts/{addr}/transactions", None, {"data": [], "meta": {}})])
    page = run(get_adapter("tron").history(addr))
    assert [(i["tx_hash"], i["amount"]) for i in page["items"]] == [("t1", "5")] and page["approvals_left_out"] == 1


def test_history_cursor_decoders_reject_malformed_or_wrong_shape():
    from app.chains.base import InvalidCursor
    from app.chains.evm import _cursor_decode
    from app.chains.account import _dec

    for decoder in (_cursor_decode, _dec):
        with pytest.raises(InvalidCursor):
            decoder("not-base64!")
        with pytest.raises(InvalidCursor):
            decoder("W10=")

    with pytest.raises(InvalidCursor):
        _cursor_decode(base64.urlsafe_b64encode(json.dumps({"rpc": "latest"}).encode()).decode())
    with pytest.raises(InvalidCursor):
        _cursor_decode(base64.urlsafe_b64encode(json.dumps({"src": -1}).encode()).decode())


def test_esplora_rejects_malformed_transaction_cursor(mock):
    from app.chains.base import InvalidCursor
    with pytest.raises(InvalidCursor):
        run(get_adapter("bitcoin").history(BTC_ADDR, cursor="../not-a-txid"))


def test_tron_history_exposes_independent_cursor_page_coverage(mock):
    import base64

    addr = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
    def native(request):
        fingerprint = request.url.params.get("fingerprint")
        return {"data": [], "meta": {"fingerprint": "native-next" if not fingerprint else None}}
    def token(request):
        fingerprint = request.url.params.get("fingerprint")
        return {"data": [], "meta": {"fingerprint": "token-next" if not fingerprint else None}}

    router = mock([
        ("GET", f"/v1/accounts/{addr}/transactions/trc20", None, token),
        ("GET", f"/v1/accounts/{addr}/transactions", None, native),
    ])
    adapter = get_adapter("tron")
    first = run(adapter.history(addr, limit=40))
    assert first["provider_requests"] == 2
    assert first["provider_endpoints"] == ["native_trx", "trc20"]
    assert first["provider_cap"] == {
        "limit_per_endpoint": 40, "max_endpoints_per_page": 2,
        "pagination_mode": "independent_fingerprints", "confirmed_only": True,
    }
    state = json.loads(base64.urlsafe_b64decode(first["next_cursor"].encode()))
    assert state == {"n": "native-next", "t": "token-next"}

    second = run(adapter.history(addr, limit=40, cursor=first["next_cursor"]))
    assert second["provider_requests"] == 2
    assert "fingerprint=native-next" in router.calls[-2][1]
    assert "fingerprint=token-next" in router.calls[-1][1]
    assert second["complete_history"] is True


# ------------------------------------------------------------------ Solana
def test_solana(mock):
    addr = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
    tx = {"slot": 300, "blockTime": 1700000000, "meta": {"err": None, "fee": 5000,
                                                         "preTokenBalances": [{"mint": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "owner": "Sender1", "uiTokenAmount": {"uiAmountString": "10", "decimals": 6}},
                                                                              {"mint": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "owner": addr, "uiTokenAmount": {"uiAmountString": "0", "decimals": 6}}],
                                                         "postTokenBalances": [{"mint": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "owner": "Sender1", "uiTokenAmount": {"uiAmountString": "4", "decimals": 6}},
                                                                               {"mint": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "owner": addr, "uiTokenAmount": {"uiAmountString": "6", "decimals": 6}}]},
          "transaction": {"message": {"accountKeys": [{"pubkey": "Sender1"}, {"pubkey": addr}],
                                      "instructions": [{"program": "system", "parsed": {"type": "transfer", "info": {"source": "Sender1", "destination": addr, "lamports": 2000000000}}}]}}}

    def rpc(request):
        m = json.loads(request.content)["method"]
        result = {"getBalance": {"value": 3000000000}, "getTokenAccountsByOwner": {"value": []},
                  "getSignaturesForAddress": [{"signature": "sig1"}], "getTransaction": tx, "getSlot": 300}[m]
        return {"jsonrpc": "2.0", "id": 1, "result": result}
    mock([("POST", "solana", None, rpc)])
    sol = get_adapter("solana")
    assert run(sol.balance(addr))["balance"] == "3"
    items = run(sol.history(addr))["items"]
    assert {(i["asset"], i["amount"], i["direction"]) for i in items} == {("SOL", "2", "in"), ("USDC", "6", "in")}


def test_solana_first_page_is_short_cached_and_partial_on_failure(mock):
    from app.chains import account
    account.SOLANA_TX_CACHE.items.clear()
    addr = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
    calls = []

    def tx(sig):
        return {"slot": 1, "blockTime": 1700000000, "meta": {"err": None, "fee": 5000},
                "transaction": {"message": {"accountKeys": [], "instructions": [{"program": "system", "parsed": {
                    "type": "transfer", "info": {"source": "S", "destination": addr, "lamports": 1000000000}}}]}}}

    def rpc(request):
        body = json.loads(request.content)
        calls.append(body)
        if body["method"] == "getSignaturesForAddress":
            n = body["params"][1]["limit"]
            return {"jsonrpc": "2.0", "id": 1, "result": [{"signature": f"sig{i}"} for i in range(n)]}
        sig = body["params"][0]
        if sig == "sig3" and not body.get("retry_ok"):
            return {"jsonrpc": "2.0", "id": 1, "error": {"message": "rate limited"}}
        return {"jsonrpc": "2.0", "id": 1, "result": tx(sig)}
    mock([("POST", "solana", None, rpc)])
    sol = get_adapter("solana")
    first = run(sol.history(addr, limit=50))
    sig_call = next(c for c in calls if c["method"] == "getSignaturesForAddress")
    assert sig_call["params"][1]["limit"] == account.SOLANA_FIRST_PAGE == 10
    assert len(first["items"]) == 9 and first["missing_transactions"] == ["sig3"] and "1 of 10" in first["partial_note"]
    assert first["complete_history"] is False and first["next_cursor"] == "sig9"
    before = len([c for c in calls if c["method"] == "getTransaction"])
    base.CACHE.items.clear()  # the short request cache is gone; confirmed transactions still come from the day cache
    run(sol.history(addr, limit=50))
    fetched = [c["params"][0] for c in calls if c["method"] == "getTransaction"][before:]
    assert fetched == ["sig3"]
    more = run(sol.history(addr, limit=50, cursor="sig9"))
    assert [c for c in calls if c["method"] == "getSignaturesForAddress"][-1]["params"][1] == {"limit": 25, "before": "sig9"}
    assert more["next_cursor"] == "sig24"
    account.SOLANA_TX_CACHE.items.clear()


# ------------------------------------------------------------------ XRP Ledger
def test_xrp(mock):
    addr = "rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTh"

    def rpc(request):
        m = json.loads(request.content)["method"]
        if m == "account_info":
            return {"result": {"status": "success", "account_data": {"Balance": "25000000"}}}
        if m == "account_lines":
            return {"result": {"status": "success", "lines": [{"account": "rIssuer", "currency": "USD", "balance": "12.5"}]}}
        if m == "account_tx":
            return {"result": {"status": "success", "transactions": [
                {"tx": {"TransactionType": "Payment", "Account": "rSender", "Destination": addr, "Amount": "1000000", "Fee": "12",
                        "hash": "ABC", "date": 750000000, "ledger_index": 90000000}, "meta": {"TransactionResult": "tesSUCCESS", "delivered_amount": "1000000"}},
                {"tx": {"TransactionType": "OfferCreate", "Account": addr, "hash": "DEF"}, "meta": {}}]}}
        return {"result": {"status": "error", "error": "txnNotFound"}}
    mock([("POST", "xrplcluster", None, rpc)])
    xrp = get_adapter("xrp-ledger")
    bal = run(xrp.balance(addr))
    assert bal["balance"] == "25" and bal["tokens"][0]["asset"] == "USD"
    items = run(xrp.history(addr))["items"]
    assert len(items) == 1 and items[0]["amount"] == "1" and items[0]["direction"] == "in" and items[0]["timestamp"].startswith("2023-10-07")
    with pytest.raises(base.NotFound):
        run(xrp.transaction("FFFF0000"))


# ------------------------------------------------------------------ TON
def test_ton(mock):
    addr = "0:" + bytes(range(32)).hex()
    mock([("GET", "/account", None, {"balance": "2500000000", "status": "active"}),
          ("GET", "/jetton/wallets", None, {"jetton_wallets": [{"jetton": "0:B113A994B5024A16719F69139328EB759596C38A25F59028B146FECDC3621DFE", "balance": "3000000"}]}),
          ("GET", "/transactions", None, {"transactions": [{"hash": "h1", "now": 1700000000, "account": addr, "total_fees": "1000",
                                                              "in_msg": {"source": "0:SENDER", "destination": addr, "value": "1000000000"}, "out_msgs": []}],
                                          "address_book": {"0:SENDER": {"user_friendly": "EQSender"}}})])
    ton = get_adapter("ton")
    bal = run(ton.balance(addr))
    assert bal["balance"] == "2.5" and bal["tokens"][0]["asset"] == "USDT" and bal["tokens"][0]["balance"] == "3"
    item = run(ton.history(addr))["items"][0]
    assert item["from_address"] == "EQSender" and item["amount"] == "1" and item["direction"] == "in"


# ------------------------------------------------------------------ Stellar
def test_stellar(mock):
    addr = VALID["stellar"][0]
    mock([("GET", f"/accounts/{addr}/payments", None, {"_embedded": {"records": [
              {"type": "payment", "transaction_hash": "th", "created_at": "2024-02-01T00:00:00Z", "from": "GSENDER", "to": addr,
               "amount": "100.0000000", "asset_type": "native", "transaction_successful": True, "paging_token": "1"},
              {"type": "create_account", "transaction_hash": "th0", "created_at": "2024-01-01T00:00:00Z", "funder": "GFUNDER",
               "account": addr, "starting_balance": "5.0000000", "paging_token": "0"}]}}),
          ("GET", f"/accounts/{addr}", None, {"balances": [{"asset_type": "native", "balance": "105.0000000"},
                                                          {"asset_type": "credit_alphanum4", "asset_code": "USDC", "asset_issuer": "GISSUER", "balance": "7.5"}]})])
    xlm = get_adapter("stellar")
    bal = run(xlm.balance(addr))
    assert (bal["balance"], bal["raw_balance"]) == ("105", "1050000000") and bal["tokens"][0]["asset"] == "USDC"
    items = run(xlm.history(addr))["items"]
    assert [i["from_address"] for i in items] == ["GSENDER", "GFUNDER"] and all(i["direction"] == "in" for i in items)


def test_stellar_unfunded_account(mock):
    mock([])
    assert run(get_adapter("stellar").balance(VALID["stellar"][0]))["balance"] == "0"


# ------------------------------------------------------------------ Algorand
def test_algorand(mock):
    addr = VALID["algorand"][0]
    mock([("GET", f"/v2/accounts/{addr}/transactions", None, {"transactions": [
              {"id": "TX1", "tx-type": "pay", "sender": "SENDER", "fee": 1000, "round-time": 1700000000, "confirmed-round": 1,
               "payment-transaction": {"receiver": addr, "amount": 5000000}},
              {"id": "TX2", "tx-type": "axfer", "sender": addr, "fee": 1000, "round-time": 1700000100, "confirmed-round": 2,
               "asset-transfer-transaction": {"receiver": "BOB", "amount": 2500000, "asset-id": 31566704}}]}),
          ("GET", f"/v2/accounts/{addr}", None, {"amount": 7000000, "assets": [{"asset-id": 31566704, "amount": 1000000}]}),
          ("GET", "/v2/assets/31566704", None, {"asset": {"params": {"unit-name": "USDC", "decimals": 6}}})])
    algo = get_adapter("algorand")
    bal = run(algo.balance(addr))
    assert bal["balance"] == "7" and bal["tokens"][0] == {"asset": "USDC", "contract": "31566704", "balance": "1"}
    items = run(algo.history(addr))["items"]
    assert [(i["asset"], i["amount"], i["direction"]) for i in items] == [("ALGO", "5", "in"), ("USDC", "2.5", "out")]


# ------------------------------------------------------------------ Cosmos
def test_cosmos(mock):
    addr = VALID["cosmos"][0]
    resp = {"txhash": "CT1", "height": "100", "timestamp": "2024-03-01T00:00:00Z", "code": 0,
            "tx": {"body": {"messages": [{"@type": "/cosmos.bank.v1beta1.MsgSend", "from_address": "cosmos1sender", "to_address": addr,
                                          "amount": [{"denom": "uatom", "amount": "2500000"}]}]}}}
    mock([("GET", "/balances/", None, {"balances": [{"denom": "uatom", "amount": "1000000"}, {"denom": "ibc/ABC", "amount": "5"}]}),
          ("GET", "/cosmos/tx/v1beta1/txs", None, {"tx_responses": [resp]})])
    atom = get_adapter("cosmos")
    bal = run(atom.balance(addr))
    assert bal["balance"] == "1" and bal["tokens"][0]["contract"] == "ibc/ABC"
    items = run(atom.history(addr))["items"]
    assert len(items) == 1 and items[0]["amount"] == "2.5" and items[0]["direction"] == "in"


# ------------------------------------------------------------------ NEAR
def test_near(mock):
    def rpc(request):
        return {"jsonrpc": "2.0", "id": "amlpro", "result": {"amount": str(5 * 10 ** 24), "locked": "0", "storage_usage": 100}}
    mock([("POST", "fastnear", None, rpc),
          ("GET", "/v3/accounts/wrap.near/txns", None, {"data": [{"transaction_hash": "N1", "block_timestamp": "1700000000000000000",
                                                                    "signer_account_id": "alice.near", "receiver_account_id": "wrap.near",
                                                                    "actions": [{"action": "TRANSFER"}], "actions_agg": {"deposit": "1500000000000000000000000"},
                                                                    "outcomes": {"status": True}, "block": {"block_height": "1"}}]})])
    near = get_adapter("near")
    assert run(near.balance("wrap.near"))["balance"] == "5"
    item = run(near.history("wrap.near"))["items"][0]
    assert item["amount"] == "1.5" and item["direction"] == "in" and item["timestamp"].startswith("2023-11-14")


# ------------------------------------------------------------------ Polkadot
def test_polkadot_storage_key_and_decoding(mock, monkeypatch):
    addr = VALID["polkadot"][0]
    key = polkadot_storage_key(addr)
    assert key.startswith("0x26aa394eea5630e07c48ae0c9558cef7b99d880ec681799c0cf30e8886371da9") and key.endswith(bytes(range(32)).hex())
    info = (7).to_bytes(4, "little") + b"\0" * 12 + (25 * 10 ** 10).to_bytes(16, "little") + (5 * 10 ** 10).to_bytes(16, "little") + b"\0" * 32
    assert decode_account_info(info.hex())["free"] == 25 * 10 ** 10
    mock([("POST", "rpc.polkadot.io", None, {"jsonrpc": "2.0", "id": 1, "result": "0x" + info.hex()})])
    bal = run(get_adapter("polkadot", include_disabled=True).balance(addr))
    assert bal["balance"] == "30" and bal["free"] == "25" and bal["nonce"] == 7
    monkeypatch.delenv("AMLPRO_SUBSCAN_API_KEY", raising=False)
    with pytest.raises(base.NotConfigured):
        run(get_adapter("polkadot", include_disabled=True).history(addr))


# ------------------------------------------------------------------ Monero
def test_monero_is_honest_about_privacy(mock):
    xmr = get_adapter("monero", include_disabled=True)
    with pytest.raises(base.NotSupported, match="hides senders"):
        run(xmr.balance(VALID["monero"][0]))
    mock([("GET", "/transaction/", None, {"status": "success", "data": {"tx_hash": "x" * 64, "block_height": 3000000,
                                                                        "timestamp": 1700000000, "tx_fee": 30000000, "confirmations": 10}})])
    tx = run(xmr.transaction("x" * 64))
    assert tx["fee"] == "0.00003" and tx["transfers"] == [] and "privacy_note" in tx


# ------------------------------------------------------------------ failure handling
def test_rate_limit_and_outage_are_reported_not_invented(mock):
    mock([("GET", "/address/", None, Status(429))])
    with pytest.raises(base.RateLimited):
        run(get_adapter("bitcoin").balance(BTC_ADDR))
    mock([("GET", "/address/", None, Status(503))])
    with pytest.raises(base.SourceUnavailable):
        run(get_adapter("bitcoin").balance(BTC_ADDR))


def test_every_network_has_adapter_sources_and_valid_sample():
    from app.chains.health import _sample
    from app.chains.validation import validate
    from app.chains.registry import ALL_NETWORKS
    assert len(ALL_NETWORKS) == 40 and len(ORDER) == 37  # 3 kept in code, disabled by default
    for network in ALL_NETWORKS:
        adapter = get_adapter(network, include_disabled=True)
        assert adapter.sources and adapter.history_note
        sample = _sample(network)
        if sample:
            validate(network, sample)


def test_health_check_marks_statuses(mock):
    from app.chains import health
    mock([("GET", "/blocks/tip/height", None, 870000), ("GET", "/address/", None, lambda r: [] if r.url.path.endswith("/txs") else
                                                         {"chain_stats": {}, "mempool_stats": {}})])
    results = run(health.check_all(["bitcoin", "litecoin"]))
    by = {r["network"]: r for r in results}
    assert by["bitcoin"]["status"] == "LIVE" and by["bitcoin"]["latest_block"] == 870000
    assert health.load()["bitcoin"]["status"] == "LIVE"


def test_chains_api(mock):
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    listing = client.get("/api/v1/chains").json()
    assert listing["count"] == 37 and listing["networks"][0]["runtime_status"] in ("UNVERIFIED", "LIVE", "PARTIAL", "DEGRADED", "OFFLINE")
    assert client.get("/api/v1/chains/detect/rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTh").json()["candidates"][0]["id"] == "xrp-ledger"
    assert client.get("/api/v1/chains/unknown-net").status_code == 404
    assert client.get("/api/v1/chains/bitcoin/address/notvalid/balance").status_code == 422
    mock([("GET", "/address/", None, Status(429))])
    r = client.get(f"/api/v1/chains/bitcoin/address/{BTC_ADDR}/balance")
    assert r.status_code == 429 and r.json()["detail"]["code"] == "rate_limited"


def test_evm_history_uses_blockscout_pro_key_and_explains_bot_protection(mock, monkeypatch):
    monkeypatch.delenv("AMLPRO_BLOCKSCOUT_API_KEY", raising=False)
    monkeypatch.delenv("AMLPRO_ETHERSCAN_API_KEY", raising=False)
    monkeypatch.setenv("AMLPRO_EVM_RPC_HISTORY", "off")
    mock([("GET", "polygon.blockscout.com", None, Status(403))])
    with pytest.raises(base.NotConfigured, match="AMLPRO_BLOCKSCOUT_API_KEY"):
        run(get_adapter("polygon").history(ETH))
    monkeypatch.setenv("AMLPRO_BLOCKSCOUT_API_KEY", "proapi_test")
    router = mock([("GET", "api.blockscout.com/137/api/v2/addresses/", None,
                    lambda r: {"items": [{"hash": "0x" + "44" * 32, "timestamp": "2026-01-01T00:00:00Z", "from": {"hash": CP},
                                          "to": {"hash": ETH}, "value": str(10 ** 18), "status": "ok", "block_number": 7}]}
                    if r.url.path.endswith("/transactions") else {"items": []})])
    hist = run(get_adapter("polygon").history(ETH))
    assert hist["items"][0]["asset"] == "POL" and hist["items"][0]["source"] == "Blockscout PRO API"
    assert all("apikey=proapi_test" in url for _, url, _ in router.calls)


def test_solana_requests_support_transaction_v1(mock):
    calls = []

    def rpc(request):
        body = json.loads(request.content)
        calls.append(body)
        result = {"getSignaturesForAddress": [{"signature": "s1"}], "getTransaction": None}[body["method"]]
        return {"jsonrpc": "2.0", "id": 1, "result": result}
    mock([("POST", "solana", None, rpc)])
    run(get_adapter("solana").history("Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"))
    tx_call = next(c for c in calls if c["method"] == "getTransaction")
    assert tx_call["params"][1]["maxSupportedTransactionVersion"] == 1


def test_429_is_retried_before_reporting(mock):
    state = {"n": 0}

    def flaky(request):
        state["n"] += 1
        return {"chain_stats": {"funded_txo_sum": 100000000, "spent_txo_sum": 0, "tx_count": 1}, "mempool_stats": {}}
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(429, headers={"retry-after": "1"}, json={})
        return httpx.Response(200, json=flaky(request))
    import app.chains.base as b
    b.TRANSPORT = httpx.MockTransport(handler)
    b.CACHE.items.clear()
    try:
        assert run(get_adapter("bitcoin").balance(BTC_ADDR))["balance"] == "1"
        assert calls["n"] == 3
    finally:
        b.TRANSPORT = None


def test_health_maps_rate_limits_to_degraded(mock):
    from app.chains import health
    mock([("GET", "/blocks/tip/height", None, 1), ("GET", "/address/", None, Status(429))])
    r = run(health.check("bitcoin"))
    assert r["status"] == "DEGRADED"


def test_health_maps_unreachable_status_source_to_offline(mock):
    from app.chains import health
    mock([("GET", "/blocks/tip/height", None, Status(503))])
    r = run(health.check("bitcoin"))
    assert r["status"] == "OFFLINE"


def test_health_maps_rate_limit_on_status_endpoint_to_degraded(mock):
    from app.chains import health
    mock([("GET", "/blocks/tip/height", None, Status(429))])
    r = run(health.check("bitcoin", deep=False))
    assert r["status"] == "DEGRADED"


def test_evm_history_falls_back_to_rpc_token_logs_and_says_it_is_partial(mock, monkeypatch):
    """TEST FIXTURE JSON-RPC responses in the documented eth_getLogs / eth_getBlockByNumber formats."""
    monkeypatch.delenv("AMLPRO_BLOCKSCOUT_API_KEY", raising=False)
    monkeypatch.delenv("AMLPRO_ETHERSCAN_API_KEY", raising=False)
    token = "0x" + "c" * 40
    me = "0x" + ETH.lower()[2:].rjust(64, "0")
    other = "0x" + CP.lower()[2:].rjust(64, "0")
    transfer_topic = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
    erc1155_single_topic = "0xc3d58168c5ae7397731d063d5bbf3d657854427343f4c083240f7aacaa2d0f62"
    erc1155_single_data = "0x" + f"{7:064x}" + f"{3:064x}"

    def rpc(request):
        body = json.loads(request.content)
        m, params = body["method"], body.get("params") or []
        if m == "eth_blockNumber":
            return {"jsonrpc": "2.0", "id": 1, "result": hex(20_000)}
        if m == "eth_getLogs":
            f = params[0]
            if f["topics"][0] == erc1155_single_topic:
                if f["topics"][3] == me and int(f["fromBlock"], 16) <= 19_000 <= int(f["toBlock"], 16):
                    return {"jsonrpc": "2.0", "id": 1, "result": [{"address": "0x" + "e" * 40,
                        "topics": [erc1155_single_topic, other, other, me], "data": erc1155_single_data,
                        "blockNumber": hex(19_000), "transactionHash": "0x" + "d4" * 32, "logIndex": "0x2"}]}
                return {"jsonrpc": "2.0", "id": 1, "result": []}
            if f["topics"][0] == "0x4a39dc06d4c0dbc64b70af90fd698a233a518aa5d07e595d983b8c0526c8f7fb":
                return {"jsonrpc": "2.0", "id": 1, "result": []}
            if f["topics"][1] == me:  # outgoing
                return {"jsonrpc": "2.0", "id": 1, "result": [{"address": token, "topics": [transfer_topic, me, other],
                        "data": hex(2_500_000), "blockNumber": hex(19_990), "transactionHash": "0x" + "a1" * 32, "logIndex": "0x1"}]}
            if int(f["fromBlock"], 16) <= 19_000 <= int(f["toBlock"], 16):  # incoming in an older window
                return {"jsonrpc": "2.0", "id": 1, "result": [{"address": token, "topics": [transfer_topic, other, me],
                        "data": hex(1_000_000), "blockNumber": hex(19_000), "transactionHash": "0x" + "b2" * 32, "logIndex": "0x0"},
                        {"address": token, "topics": [transfer_topic, other, me, "0x" + "0" * 63 + "7"],  # ERC-721: indexed token ID
                         "data": "0x", "blockNumber": hex(19_000), "transactionHash": "0x" + "c3" * 32, "logIndex": "0x1"}]}
            return {"jsonrpc": "2.0", "id": 1, "result": []}
        if m == "eth_call":
            data = params[0]["data"]
            return {"jsonrpc": "2.0", "id": 1, "result": "0x" + "6".rjust(64, "0") if data == "0x313ce567" else
                    "0x" + "20".rjust(64, "0") + "4".rjust(64, "0") + "55534454".ljust(64, "0")}
        if m == "eth_getBlockByNumber":
            return {"jsonrpc": "2.0", "id": 1, "result": {"timestamp": hex(1_767_225_600)}}
        raise AssertionError(m)

    mock([("GET", "polygon.blockscout.com", None, Status(403)), ("POST", "publicnode", None, rpc)])
    hist = run(get_adapter("polygon").history(ETH, 2))
    assert hist["complete_history"] is False and hist["partial_source"] == "rpc_logs"
    assert "Native coin transfers are NOT included" in hist["coverage_note"]
    assert [(t["direction"], t["amount"], t["asset"], t["kind"]) for t in hist["items"]] == [
        ("out", "2.5", "USDT", "token"), ("in", "3", "ERC-1155", "multi_token"),
        ("in", "1", "USDT", "nft"), ("in", "1", "USDT", "token")]
    nft = next(t for t in hist["items"] if t["kind"] == "nft")
    assert nft["token_standard"] == "ERC-721" and nft["token_id"] == "7"
    multi = next(t for t in hist["items"] if t["kind"] == "multi_token")
    assert multi["token_standard"] == "ERC-1155" and multi["token_id"] == "7"
    assert hist["next_cursor"]  # older blocks can be loaded


def test_health_marks_unsupported_history_as_partial(monkeypatch):
    from unittest.mock import AsyncMock
    from app.chains import health
    from app.chains.base import NotSupported

    adapter = AsyncMock()
    adapter.status.return_value = {"latest_block": 100}
    adapter.balance.return_value = {"balance": "0"}
    adapter.history.side_effect = NotSupported("history unavailable")
    monkeypatch.setattr(health, "get_adapter", lambda network: adapter)
    result = run(health.check("polygon"))
    assert result["status"] == "PARTIAL"
    assert result["checks"] == {"status": "ok", "balance": "ok", "history": "not supported"}


def test_health_reports_monero_privacy_limits_without_querying_address_data(monkeypatch):
    from unittest.mock import AsyncMock
    from app.chains import health

    adapter = AsyncMock()
    adapter.status.return_value = {"latest_block": 100}
    monkeypatch.setattr(health, "get_adapter", lambda network: adapter)
    result = run(health.check("monero"))
    assert result["status"] == "PARTIAL"
    assert result["checks"] == {"status": "ok", "balance": "not supported", "history": "not supported"}
    adapter.balance.assert_not_awaited()
    adapter.history.assert_not_awaited()


def test_health_marks_rpc_fallback_history_as_partial(monkeypatch):
    from app.chains import health

    class Fake:
        async def status(self):
            return {"latest_block": 1}

        async def balance(self, a):
            return {}

        async def history(self, a, limit=50, cursor=None):
            return {"items": [], "partial_source": "rpc_logs", "coverage_note": "Partial history: test"}

    monkeypatch.setattr(health, "get_adapter", lambda n: Fake())
    monkeypatch.setattr(health, "_sample", lambda n: "0xabc")
    r = run(health.check("polygon"))
    assert r["status"] == "PARTIAL" and r["checks"]["history"].startswith("partial:")


@pytest.mark.parametrize(("method", "params", "message", "fails_over"), [
    ("eth_getLogs", [{"topics": []}], "Please specify an address in your request", True),
    ("eth_getLogs", [{"address": ETH}], "Please specify an address in your request", False),
    ("eth_getLogs", [{"topics": []}], "limit exceeded", True),
    ("eth_call", [{"to": ETH}, "latest"], "limit exceeded", False),
    ("eth_call", [{"to": ETH}, "latest"], "execution reverted", False),
    ("eth_call", [{"to": ETH}, "latest"], "execution reverted: quota exceeded", False),
])
def test_evm_rpc_only_retries_broad_log_policy_refusal(monkeypatch, method, params, message, fails_over):
    adapter = get_adapter("bnb-smart-chain")
    adapter.rpc_endpoints = [
        {"url": "https://node-one.test", "params": None, "name": "First", "timeout": None},
        {"url": "https://node-two.test", "params": None, "name": "Second", "timeout": None},
    ]
    calls = []

    async def request(_method, url, **_kwargs):
        calls.append(url)
        if len(calls) == 1:
            return {"error": {"message": message}}
        return {"result": []}

    monkeypatch.setattr(adapter, "request", request)
    if fails_over:
        assert run(adapter.rpc(method, params)) == []
        assert len(calls) == 2
        assert adapter.rpc_provenance()["rpc_fallbacks"][0]["error"] == "ProviderRefusal"
    else:
        with pytest.raises(base.SourceUnavailable, match=message):
            run(adapter.rpc(method, params))
        assert len(calls) == 1


def test_evm_rpc_preserves_rate_limit_after_all_configured_endpoints(monkeypatch):
    from unittest.mock import AsyncMock

    adapter = get_adapter("bnb-smart-chain")
    adapter.rpc_endpoints = [
        {"url": "https://node-one.test", "params": None, "name": "First", "timeout": None},
        {"url": "https://node-two.test", "params": None, "name": "Second", "timeout": None},
    ]
    request = AsyncMock(side_effect=[
        {"error": {"code": -32005, "message": "too many requests"}},
        {"error": {"code": 429, "message": "retry later"}},
    ])
    monkeypatch.setattr(adapter, "request", request)
    with pytest.raises(base.RateLimited, match="retry later"):
        run(adapter.rpc("eth_getLogs", [{"topics": []}]))
    assert request.await_count == 2
    assert adapter.rpc_provenance()["rpc_fallbacks"][0]["error"] == "ProviderRefusal"


def test_evm_rpc_log_provider_restriction_is_reported_as_missing_history_configuration(monkeypatch):
    adapter = get_adapter("bnb-smart-chain")

    async def restricted_rpc(method, params, cache=True):
        if method == "eth_blockNumber":
            return "0x100"
        raise base.SourceUnavailable(
            "BNB Smart Chain RPC error: Please specify an address in your request or, "
            "to remove restrictions, order a dedicated full node."
        )

    monkeypatch.setattr(adapter, "rpc", restricted_rpc)
    with pytest.raises(base.NotConfigured, match="restricts broad ERC-20/NFT eth_getLogs queries"):
        run(adapter._rpc_history(ETH, 5, {}, ["no explorer API configured"]))


def test_evm_rpc_history_preserves_unrelated_provider_errors(monkeypatch):
    adapter = get_adapter("bnb-smart-chain")

    async def unavailable_rpc(method, params, cache=True):
        if method == "eth_blockNumber":
            return "0x100"
        raise base.SourceUnavailable("temporary upstream timeout")

    monkeypatch.setattr(adapter, "rpc", unavailable_rpc)
    with pytest.raises(base.SourceUnavailable, match="temporary upstream timeout"):
        run(adapter._rpc_history(ETH, 5, {}, ["no explorer API configured"]))

def test_erc1155_batch_decoder_validates_offsets_lengths_and_cap():
    from app.chains.evm import _decode_erc1155_batch

    word = lambda value: f"{value:064x}"
    payload = "0x" + "".join([
        word(64), word(160),
        word(2), word(7), word(8),
        word(2), word(3), word(4),
    ])
    assert _decode_erc1155_batch(payload) == [(7, 3), (8, 4)]
    assert _decode_erc1155_batch(payload, max_items=1) == []
    assert _decode_erc1155_batch("0x" + word(64) + word(160)) == []


def test_ethereum_keccak_selector_and_tuple_canonicalization():
    from app.chains.abi import keccak256, function_signature, function_selector
    assert keccak256(b"").hex() == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
    assert function_selector("transfer(address,uint256)") == "0xa9059cbb"
    entry = {"name": "route", "inputs": [
        {"type": "tuple", "components": [{"type": "address"}, {"type": "uint256"}]},
        {"type": "uint256[]"},
    ]}
    assert function_signature(entry) == "route((address,uint256),uint256[])"


def test_evm_contract_inspection_returns_verified_abi_with_provenance(mock):
    abi = [
        {"type": "function", "name": "transfer", "inputs": [{"name": "to", "type": "address"}, {"name": "amount", "type": "uint256"}], "outputs": [{"type": "bool"}], "stateMutability": "nonpayable"},
        {"type": "event", "name": "Transfer", "inputs": [{"name": "from", "type": "address", "indexed": True}]},
    ]
    mock([("GET", "/smart-contracts/" + CP, None, {
        "address_hash": CP, "is_verified": True, "name": "FixtureToken",
        "compiler_version": "0.8.24", "optimization_enabled": True,
        "proxy_type": "eip1967", "implementations": [{"address_hash": ETH}], "abi": abi,
    }), ("GET", "/addresses/" + CP, None, {
        "hash": CP, "is_contract": True, "creator_address_hash": ETH,
        "creation_transaction_hash": "0x" + "d" * 64,
    })])
    result = run(get_adapter("ethereum").inspect_contract(CP))
    assert result["provider_verified"] is True and result["contract_name"] == "FixtureToken"
    assert result["abi_entries"] == 2 and result["abi"][0]["name"] == "transfer"
    assert result["abi"][0]["signature"] == "transfer(address,uint256)"
    assert result["abi"][0]["selector"] == "0xa9059cbb"
    assert result["proxy_type"] == "eip1967" and result["source"] == "Blockscout"
    assert result["source_url"].endswith("/smart-contracts/" + CP)
    assert "not independently audited" in result["verification_note"]
    creation = result["creation_evidence"]
    assert creation["status"] == "available"
    assert creation["creator_address"] == ETH
    assert creation["creation_transaction_hash"] == "0x" + "d" * 64
    assert creation["source"] == "Blockscout public address API"
    assert "does not establish beneficial ownership" in creation["note"]


def test_evm_contract_creation_metadata_is_validated_and_optional(mock):
    mock([("GET", "/smart-contracts/" + CP, None, {
        "address_hash": CP, "is_verified": True, "abi": [{"type": "function", "name": "f", "inputs": []}],
    }), ("GET", "/addresses/" + CP, None, {
        "hash": CP, "is_contract": True, "creator_address_hash": "not-an-address",
        "creation_transaction_hash": "not-a-hash",
    })])
    result = run(get_adapter("ethereum").inspect_contract(CP))
    assert result["creation_evidence"]["status"] == "unavailable"
    assert result["creation_evidence"]["creator_address"] is None
    assert result["creation_evidence"]["creation_transaction_hash"] is None


def test_evm_contract_inspection_does_not_invent_unverified_abi(mock):
    mock([("GET", "/smart-contracts/" + CP, None, {
        "address_hash": CP, "is_verified": False,
        "abi": [{"type": "function", "name": "unverifiedGuess", "inputs": [], "outputs": []}],
    })])
    with pytest.raises(base.NotFound, match="No verified contract ABI"):
        run(get_adapter("ethereum").inspect_contract(CP))


def test_evm_contract_inspection_without_blockscout_asks_sourcify_only(monkeypatch, mock):
    monkeypatch.delenv("AMLPRO_BLOCKSCOUT_API_KEY", raising=False)
    monkeypatch.delenv("AMLPRO_ETHERSCAN_API_KEY", raising=False)
    router = mock([])
    with pytest.raises(base.NotFound, match="Blockscout or Sourcify"):
        run(get_adapter("bnb-smart-chain").inspect_contract(CP))
    assert [c[1].split("?")[0] for c in router.calls] == [f"https://sourcify.dev/server/v2/contract/56/{CP}"]


SOURCIFY_ABI = [{"type": "function", "name": "transfer", "inputs": [{"name": "to", "type": "address"}, {"name": "amount", "type": "uint256"}],
                 "outputs": [{"type": "bool"}], "stateMutability": "nonpayable"}]


def sourcify_answer(runtime="match", creation=None, proxy=None):
    return {"abi": SOURCIFY_ABI, "runtimeMatch": runtime, "creationMatch": creation,
            "compilation": {"name": "FixtureProxy", "compilerVersion": "0.4.24+commit.e67f0147", "compilerSettings": {"optimizer": {"enabled": True, "runs": 200}}},
            "proxyResolution": proxy or {"isProxy": False, "implementations": []}}


def test_a_refused_explorer_falls_back_to_sourcify_and_says_so(mock):
    router = mock([("GET", "/smart-contracts/" + CP, None, Status(403)),
                   ("GET", "sourcify.dev/server/v2/contract/1/" + CP, None,
                    sourcify_answer("exact_match", "match", {"isProxy": True, "proxyType": "ZeppelinOSProxy", "implementations": [{"address": ETH, "name": "Impl"}, "bad"]})),
                   ("GET", "/addresses/" + CP, None, {"hash": CP, "is_contract": True, "creator_address_hash": ETH, "creation_transaction_hash": "0x" + "d" * 64})])
    result = run(get_adapter("ethereum").inspect_contract(CP))
    assert result["source"] == result["verification_source"] == "Sourcify" and result["provider_verified"] is True
    assert result["source_url"] == f"https://sourcify.dev/server/v2/contract/1/{CP}"
    assert result["abi"][0]["selector"] == "0xa9059cbb" and result["abi_entries"] == 1
    assert result["match_flags"] == {"is_partially_verified": False, "is_fully_verified": True}
    assert result["contract_name"] == "FixtureProxy" and result["compiler_version"].startswith("0.4.24") and result["optimization_enabled"] is True
    assert result["proxy_type"] == "ZeppelinOSProxy" and result["implementations"] == [{"address_hash": ETH, "name": "Impl"}]
    assert "explorer could not be read" in result["verification_note"] and "runtime match: exact_match" in result["verification_note"]
    assert result["creation_evidence"]["creator_address"] == ETH
    sourcify = [c for c in router.calls if "sourcify" in c[1]]
    assert len(sourcify) == 1 and "fields=abi" in sourcify[0][1]


def test_sourcify_without_a_bytecode_match_or_abi_is_not_used(mock):
    for answer in (sourcify_answer(None, None), {**sourcify_answer(), "abi": []}, {"runtimeMatch": "match"}):
        mock([("GET", "/smart-contracts/" + CP, None, {"address_hash": CP, "is_verified": False}),
              ("GET", "sourcify.dev/server/v2/contract/1/" + CP, None, answer)])
        with pytest.raises(base.NotFound, match="Blockscout or Sourcify"):
            run(get_adapter("ethereum").inspect_contract(CP))
    mock([("GET", "/smart-contracts/" + CP, None, Status(403)), ("GET", "sourcify.dev/server/v2/contract/1/" + CP, None, Status(500))])
    with pytest.raises(base.SourceUnavailable, match="contract ABI provider unavailable"):
        run(get_adapter("ethereum").inspect_contract(CP))


def test_a_verified_explorer_answer_does_not_ask_sourcify(mock):
    router = mock([("GET", "/smart-contracts/" + CP, None, {"address_hash": CP, "is_verified": True, "abi": SOURCIFY_ABI}),
                   ("GET", "/addresses/" + CP, None, {"hash": CP, "is_contract": True})])
    assert run(get_adapter("ethereum").inspect_contract(CP))["source"] == "Blockscout"
    assert not [c for c in router.calls if "sourcify" in c[1]]


def test_evm_rpc_history_exposes_scanned_block_range_and_provider_cap(monkeypatch):
    adapter = get_adapter("bnb-smart-chain")
    calls = []

    async def empty_rpc(method, params, cache=True):
        calls.append((method, params))
        if method == "eth_blockNumber":
            return "0x100"
        if method == "eth_getLogs":
            return []
        if method == "eth_getBlockByNumber" and params[0] == "0x0":
            return {"number": "0x0", "timestamp": hex(1_767_225_600)}
        raise AssertionError(f"unexpected RPC method: {method}")

    monkeypatch.setattr(adapter, "rpc", empty_rpc)
    result = run(adapter._rpc_history(ETH, 5, {}, ["explorer unavailable"]))
    assert result["scanned_range"] == {"from_block": 0, "to_block": 256 - adapter.HEAD_MARGIN, "from_time": "2026-01-01T00:00:00+00:00"}
    assert result["provider_cap"] == {
        "max_windows_per_page": adapter.RPC_MAX_WINDOWS,
        "window_size_blocks": adapter.RPC_WINDOW,
    }
    assert result["complete_history"] is False
    assert result["next_cursor"] is None
    assert len([call for call in calls if call[0] == "eth_getLogs"]) == 6  # six event/topic filters in one bounded block window


def test_history_api_continuation_invalid_cursor_and_rate_limit(mock):
    """API-level pagination contract for GET /chains/{network}/address/{address}/history."""
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    rows = [{**ESPLORA_TX, "txid": f"{i + 1:064x}"} for i in range(25)]
    anchor = rows[-1]["txid"]
    older = {**ESPLORA_TX, "txid": "bb" * 32}
    mock([("GET", f"/address/{BTC_ADDR}/txs/chain/{anchor}", None, [older]),
          ("GET", f"/address/{BTC_ADDR}/txs", None, rows)])
    url = f"/api/v1/chains/bitcoin/address/{BTC_ADDR}/history"

    first = client.get(url)
    assert first.status_code == 200
    body = first.json()
    assert len(body["items"]) == 25 and body["next_cursor"] == anchor and body["complete_history"] is False

    second = client.get(url, params={"cursor": body["next_cursor"]})
    assert second.status_code == 200
    page2 = second.json()
    assert [i["tx_hash"] for i in page2["items"]] == ["bb" * 32]
    assert page2["complete_history"] is True and not page2.get("next_cursor")

    bad = client.get(url, params={"cursor": "../not-a-txid"})
    assert bad.status_code == 400 and bad.json()["detail"]["code"] == "invalid_cursor"
    assert client.get(url, params={"cursor": "a" * 2001}).status_code == 422
    assert client.get(url, params={"limit": 0}).status_code == 422
    assert client.get(url, params={"limit": 201}).status_code == 422

    mock([("GET", f"/address/{BTC_ADDR}/txs", None, Status(429))])
    limited = client.get(url)
    assert limited.status_code == 429 and limited.json()["detail"]["code"] == "rate_limited"


def test_disabled_networks_are_hidden_but_code_is_kept(monkeypatch):
    from app.chains import registry
    assert {"base", "polkadot", "monero"} == registry.DISABLED
    assert not {"base", "polkadot", "monero"} & set(registry.ORDER)
    with pytest.raises(registry.UnknownNetwork):
        registry.get_adapter("base")
    assert registry.get_adapter("base", include_disabled=True).chain_id == 8453
    monkeypatch.setenv("AMLPRO_DISABLED_NETWORKS", "")
    assert registry.disabled_networks() == set()
    monkeypatch.setenv("AMLPRO_DISABLED_NETWORKS", "base, not-a-network")
    assert registry.disabled_networks() == {"base"}


def test_blockscout_pro_is_not_used_for_chains_it_does_not_index(monkeypatch):
    from app.chains.evm import EVMChain
    monkeypatch.setenv("AMLPRO_BLOCKSCOUT_API_KEY", "bs-test-key-123")
    monkeypatch.setenv("AMLPRO_ETHERSCAN_API_KEY", "es-test-key-123")
    for network in ("bnb-smart-chain", "sonic"):
        hosts = [url for _, url in EVMChain(network).history_candidates()]
        assert not any("api.blockscout.com" in h for h in hosts), (network, hosts)
        assert hosts[0] == "https://api.etherscan.io/v2/api"
    assert EVMChain("polygon").history_candidates()[0][1] == "https://api.blockscout.com/137/api/v2"


def test_disabled_networks_are_not_offered_publicly():
    from fastapi.testclient import TestClient
    from app.main import app
    body = TestClient(app).get("/api/v1/public/networks").json()
    assert not {"base", "monero", "polkadot"} & {n["id"] for n in body["items"]}


def test_keyless_evm_networks_need_no_api_key(monkeypatch):
    from app.chains.evm import EVMChain
    from app.chains.evm_config import EVM_CONFIG
    monkeypatch.delenv("AMLPRO_BLOCKSCOUT_API_KEY", raising=False)
    monkeypatch.delenv("AMLPRO_ETHERSCAN_API_KEY", raising=False)
    added = ["scroll", "celo", "mantle", "zksync-era", "unichain", "ink", "soneium", "worldchain", "rootstock",
             "fuse", "metis", "flare", "manta-pacific", "boba", "shape"]
    for network in added:
        assert network in EVM_CONFIG and network in ORDER
        hosts = EVMChain(network).history_candidates()
        assert hosts, network  # a keyless history source exists
        assert all("etherscan.io" not in url and "api.blockscout.com" not in url for _, url in hosts), network


def test_evm_rpc_fails_over_to_next_free_endpoint(transport):
    calls = []

    def handler(request):
        calls.append(request.url.host)
        if request.url.host == "scroll-rpc.publicnode.com":
            return httpx.Response(503, json={})
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": "0x10"})
    transport(handler)
    adapter = get_adapter("scroll")
    assert run(adapter.rpc("eth_blockNumber", [], cache=False)) == "0x10"
    assert adapter.rpc_url == "https://rpc.scroll.io" and "rpc.scroll.io" in calls


def test_circuit_breaker_skips_a_failing_host(transport, monkeypatch):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(503, json={})
    transport(handler)
    monkeypatch.setattr(base, "BREAKER_THRESHOLD", 2)
    adapter = get_adapter("bitcoin")
    for _ in range(2):
        with pytest.raises(base.SourceUnavailable):
            run(adapter.request("GET", "https://example.invalid/x", cache=False))
    before = len(calls)
    with pytest.raises(base.SourceUnavailable, match="circuit open"):
        run(adapter.request("GET", "https://example.invalid/x", cache=False))
    assert len(calls) == before  # no request was sent while open
    assert base.breaker_state()["example.invalid"]["open"] is True


@pytest.fixture()
def transport(monkeypatch):
    def install(handler):
        monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(handler))
        base.CACHE.items.clear()
    yield install
    base.CACHE.items.clear()


def test_pruned_rpc_transaction_falls_back_to_keyless_explorer(transport):
    h = "0x" + "cd" * 32

    def handler(request):
        url = str(request.url)
        if request.method == "POST":  # every public RPC answers "unknown transaction" (pruned index)
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": None})
        if url.endswith(f"/api/v2/transactions/{h}") and "scroll.blockscout.com" in url:
            return httpx.Response(200, json={"hash": h, "block_number": 7, "timestamp": "2026-01-01T00:00:00Z",
                                             "status": "ok", "value": "1000000000000000000", "fee": {"value": "0"},
                                             "from": {"hash": "0x" + "11" * 20}, "to": {"hash": "0x" + "22" * 20}})
        return httpx.Response(404, json={})
    transport(handler)
    tx = run(get_adapter("scroll").transaction(h))
    assert tx["source"] == "Blockscout" and tx["block"] == 7


def test_pruned_rpc_transaction_uses_routescan_proxy(transport):
    h = "0x" + "ef" * 32
    seen = []

    def handler(request):
        if request.method == "POST":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": None})
        action = request.url.params.get("action")
        seen.append(action)
        if action == "eth_getTransactionByHash":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {
                "hash": h, "blockNumber": "0x10", "from": "0x" + "11" * 20, "to": "0x" + "22" * 20,
                "value": "0x0", "input": "0x"}})
        if action == "eth_getTransactionReceipt":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {"status": "0x1", "gasUsed": "0x5208",
                                                                                 "effectiveGasPrice": "0x1", "logs": []}})
        if action == "eth_getBlockByNumber":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {"timestamp": "0x6553f100"}})
        return httpx.Response(404, json={})
    transport(handler)
    tx = run(get_adapter("mantle").transaction(h))
    assert tx["block"] == 16 and "Routescan" in tx["fallback_reason"] and "eth_getTransactionByHash" in seen
    with pytest.raises(base.NotFound):
        transport(lambda request: httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": None}))
        run(get_adapter("mantle").transaction("0x" + "aa" * 32))


def test_mined_transaction_without_receipt_reads_the_explorer(transport):
    """A pruned node can return an old transaction but not its receipt; the result must not look complete."""
    h = "0x" + "c3" * 32

    def handler(request):
        url = str(request.url)
        if request.method == "POST":
            method = json.loads(request.content)["method"]
            result = {"eth_getTransactionByHash": {"hash": h, "blockNumber": "0x100", "from": "0x" + "11" * 20,
                                                   "to": "0x" + "22" * 20, "value": "0x0", "input": "0x12345678"},
                      "eth_getTransactionReceipt": None,
                      "eth_getBlockByNumber": {"timestamp": "0x6553f100"}}.get(method)
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})
        if url.endswith(f"/api/v2/transactions/{h}"):
            return httpx.Response(200, json={"hash": h, "block_number": 256, "timestamp": "2023-03-13T08:50:59Z", "status": "ok",
                                             "value": "0", "fee": {"value": "0"}, "raw_input": "0x12345678",
                                             "from": {"hash": "0x" + "11" * 20}, "to": {"hash": "0x" + "22" * 20},
                                             "token_transfers": [{"token": {"type": "ERC-20", "symbol": "DAI", "address_hash": "0x" + "da" * 20, "decimals": "18"},
                                                                  "total": {"value": "8877507000000000000000000", "decimals": "18"},
                                                                  "from": {"hash": "0x" + "33" * 20}, "to": {"hash": "0x" + "22" * 20}}]})
        return httpx.Response(404, json={})
    transport(handler)
    tx = run(get_adapter("ethereum").transaction(h))
    assert tx["source"] == "Blockscout" and tx["status"] == "success" and "receipt" in tx["fallback_reason"]
    assert [t["asset"] for t in tx["transfers"]] == ["DAI"]

    def no_explorer(request):
        if request.method == "POST":
            return handler(request)
        return httpx.Response(503, json={})
    transport(no_explorer)
    base.CACHE.items.clear()
    tx = run(get_adapter("ethereum").transaction(h))
    assert tx["status"] is None and tx["receipt_unavailable"] is True and "unknown" in tx["fallback_reason"]


def test_etherscan_calls_are_paced_for_the_shared_free_quota():
    assert base.HOST_MIN_INTERVAL["api.etherscan.io"] >= 1 / 3


def test_etherscan_token_transfers_count_as_confirmed(mock, monkeypatch):
    """A token Transfer row only exists for a successful transaction. Marking it "success" lets exchange-deposit
    clustering (S3.6) use USDT and other token deposits, not just native coin."""
    from app.intel import account_clustering as ac

    monkeypatch.setenv("AMLPRO_ETHERSCAN_API_KEY", "k")
    monkeypatch.setenv("AMLPRO_EVM_RPC_HISTORY", "off")
    mock([("GET", "action=txlist", None, {"status": "0", "message": "No transactions found", "result": []}),
          ("GET", "action=tokentx", None, {"status": "1", "result": [
              {"hash": "0xt1", "from": ETH, "to": CP, "value": "5000000", "tokenSymbol": "USDT", "tokenDecimal": "6",
               "contractAddress": "0x" + "d" * 40, "timeStamp": "1700000000", "blockNumber": "5"}]})])
    hist = run(get_adapter("bnb-smart-chain").history(ETH))
    assert hist["items"][0]["status"] == "success" and hist["items"][0]["kind"] == "token"
    assert ac._confirmed(hist["items"][0])


def test_debug_calls_try_the_trace_endpoint_first(mock):
    """S4.4: debug_traceTransaction goes to the free dRPC endpoint first; ordinary calls keep the usual nodes."""
    from app.chains.evm import EVMChain

    router = mock([("POST", "eth.drpc.org", "debug_traceTransaction", {"jsonrpc": "2.0", "id": 1, "result": {"pre": {}, "post": {}}})])
    adapter = EVMChain("ethereum")
    assert adapter.trace_endpoints and adapter.trace_endpoints[0]["url"] == "https://eth.drpc.org"
    assert run(adapter.rpc("debug_traceTransaction", ["0x" + "a" * 64, {"tracer": "prestateTracer"}], cache=False)) == {"pre": {}, "post": {}}
    assert "eth.drpc.org" in str(router.calls[0]) and adapter.served_rpc.endswith("debug)")
    assert all(e["url"] != "https://eth.drpc.org" for e in adapter.rpc_endpoints)  # never used for ordinary calls


def test_trace_endpoint_can_be_turned_off(monkeypatch):
    from app.chains.evm import EVMChain
    monkeypatch.setenv("AMLPRO_EVM_TRACE_RPC", "off")
    assert EVMChain("ethereum").trace_endpoints == []


def test_evm_rpc_history_without_the_oldest_block_time_says_none(monkeypatch):
    """A failed block read leaves the time unknown; the page itself is still returned."""
    adapter = get_adapter("bnb-smart-chain")

    async def rpc(method, params, cache=True):
        if method == "eth_blockNumber":
            return "0x100"
        if method == "eth_getLogs":
            return []
        raise base.SourceUnavailable("block not served")

    monkeypatch.setattr(adapter, "rpc", rpc)
    result = run(adapter._rpc_history(ETH, 5, {}, ["explorer unavailable"]))
    assert result["scanned_range"]["from_time"] is None and result["items"] == []
