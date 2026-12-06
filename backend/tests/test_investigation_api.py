import hashlib
from fastapi.testclient import TestClient

from app.main import app
from app.blockchain.models import TransactionDetails, TransactionInput, TransactionOutput
from app.blockchain.adapters.tron import _base58_encode


client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_system_status_endpoint():
    response = client.get("/api/v1/status")
    assert response.status_code == 200
    assert response.json()["project"] == "AMLPro Crypto Investigator"


def test_initial_networks_endpoint():
    response = client.get("/api/v1/networks/initial")
    assert response.status_code == 200
    assert {"bitcoin", "ethereum", "tron"} <= set(response.json()["networks"])


def test_invalid_bitcoin_transaction_hash_is_rejected_without_rpc():
    response = client.get("/api/v1/bitcoin/transaction/not-a-valid-txid")
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid Bitcoin transaction hash"


def test_bitcoin_fund_flow_api_traces_exact_outpoint():
    seed = "a" * 64
    child = "b" * 64
    response = client.post(
        "/api/v1/investigations/bitcoin/fund-flow",
        json={
            "seed_tx_hash": seed,
            "max_hops": 2,
            "transactions": [
                {
                    "network": "bitcoin",
                    "tx_hash": seed,
                    "status": "confirmed",
                    "outputs": [
                        {"output_index": 0, "amount": "1.0", "asset": "BTC"}
                    ],
                },
                {
                    "network": "bitcoin",
                    "tx_hash": child,
                    "status": "confirmed",
                    "inputs": [
                        {
                            "prev_tx_hash": seed,
                            "output_index": 0,
                            "amount": "1.0",
                            "asset": "BTC",
                        }
                    ],
                    "outputs": [
                        {"output_index": 0, "amount": "0.9", "asset": "BTC"}
                    ],
                },
            ],
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert {node["tx_hash"] for node in payload["nodes"]} == {seed, child}
    assert payload["edges"][0]["amount"] == "1.0"
    assert payload["truncated"] is False


def test_bitcoin_fund_flow_api_rejects_missing_seed():
    response = client.post(
        "/api/v1/investigations/bitcoin/fund-flow",
        json={
            "seed_tx_hash": "f" * 64,
            "transactions": [
                {"network": "bitcoin", "tx_hash": "a" * 64}
            ],
        },
    )
    assert response.status_code == 400


def test_bitcoin_address_history_requires_explicit_provider_configuration(monkeypatch):
    monkeypatch.delenv("BITCOIN_ESPLORA_BASE_URL", raising=False)
    response = client.get("/api/v1/bitcoin/address/bc1qexample/transactions")
    assert response.status_code == 503


def test_bitcoin_address_history_limit_is_bounded():
    response = client.get(
        "/api/v1/bitcoin/address/bc1qexample/transactions?limit=501"
    )
    assert response.status_code == 422


def test_bitcoin_address_profile_requires_history_provider(monkeypatch):
    monkeypatch.delenv("BITCOIN_ESPLORA_BASE_URL", raising=False)
    response = client.get("/api/v1/bitcoin/address/bc1qexample/profile")
    assert response.status_code == 503


def test_bitcoin_address_profile_limit_is_bounded():
    response = client.get(
        "/api/v1/bitcoin/address/bc1qexample/profile?limit=501"
    )
    assert response.status_code == 422


def test_bitcoin_address_history_returns_normalized_provider_data(monkeypatch):
    class FakeHistoryClient:
        async def get_address_transactions(self, address, *, limit):
            return [{
                "network": "bitcoin",
                "tx_hash": "a" * 64,
                "status": "confirmed",
                "inputs": [],
                "outputs": [],
            }]

    monkeypatch.setattr(
        "app.blockchain.bitcoin_routes.EsploraHistoryClient",
        FakeHistoryClient,
    )
    response = client.get("/api/v1/bitcoin/address/bc1qexample/transactions?limit=10")
    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert response.json()["source"] == "configured_esplora_provider"


def test_bitcoin_address_profile_returns_observed_flow(monkeypatch):
    class FakeHistoryClient:
        async def get_address_transactions(self, address, *, limit):
            return [
                TransactionDetails(
                    network="bitcoin",
                    tx_hash="a" * 64,
                    status="confirmed",
                    inputs=[
                        TransactionInput(
                            address="bc1qsender",
                            amount="1.2",
                            asset="BTC",
                        )
                    ],
                    outputs=[
                        TransactionOutput(
                            address=address,
                            amount="1.0",
                            asset="BTC",
                            output_index=0,
                        )
                    ],
                )
            ]

    monkeypatch.setattr(
        "app.blockchain.bitcoin_routes.EsploraHistoryClient",
        FakeHistoryClient,
    )
    response = client.get("/api/v1/bitcoin/address/bc1qtarget/profile?limit=10")
    assert response.status_code == 200
    payload = response.json()
    assert payload["incoming_total"] == "1.0"
    assert payload["outgoing_total"] == "0"
    assert payload["counterparties"] == ["bc1qsender"]


def test_token_fund_flow_api_traces_erc20_transfer():
    sender = "0x" + "a" * 40
    receiver = "0x" + "b" * 40
    contract = "0x" + "d" * 40
    response = client.post(
        "/api/v1/investigations/token/fund-flow",
        json={
            "network": "ethereum",
            "seed_address": sender,
            "contract_address": contract,
            "transactions": [
                {
                    "network": "ethereum",
                    "tx_hash": "0x" + "1" * 64,
                    "token_transfers": [{
                        "contract_address": contract,
                        "from_address": sender,
                        "to_address": receiver,
                        "raw_amount": "1000000",
                        "decimals": 6,
                        "amount": "1.0",
                        "symbol": "USDC",
                        "event_index": 0,
                    }],
                }
            ],
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert len(payload["nodes"]) == 2
    assert payload["edges"][0]["amount"] == "1.0"
    assert payload["edges"][0]["symbol"] == "USDC"


def test_token_fund_flow_api_rejects_unknown_seed():
    response = client.post(
        "/api/v1/investigations/token/fund-flow",
        json={
            "network": "tron",
            "seed_address": "TUnknown",
            "contract_address": "TToken",
            "transactions": [{
                "network": "tron",
                "tx_hash": "a" * 64,
                "token_transfers": [{
                    "contract_address": "TToken",
                    "from_address": "TFrom",
                    "to_address": "TTo",
                    "raw_amount": "100",
                }],
            }],
        },
    )
    assert response.status_code == 400


def test_network_readiness_reports_only_configured_adapters(monkeypatch):
    for key in [
        "BITCOIN_RPC_URL",
        "BITCOIN_RPC_USER",
        "BITCOIN_RPC_PASSWORD",
        "ETHEREUM_RPC_URL",
        "TRON_API_BASE_URL",
    ]:
        monkeypatch.delenv(key, raising=False)

    response = client.get("/api/v1/networks/available")
    assert response.status_code == 200
    assert response.json() == {
        "count": 0,
        "networks": [],
        "status": "no_providers_configured",
        "note": "Provider configuration is checked; live RPC reachability is not probed.",
    }


def test_network_readiness_reports_configured_adapters(monkeypatch):
    monkeypatch.setenv("BITCOIN_RPC_URL", "http://127.0.0.1:8332")
    monkeypatch.setenv("BITCOIN_RPC_USER", "test-user")
    monkeypatch.setenv("BITCOIN_RPC_PASSWORD", "test-password")
    monkeypatch.setenv("ETHEREUM_RPC_URL", "http://127.0.0.1:8545")
    monkeypatch.setenv("TRON_API_BASE_URL", "http://127.0.0.1:8090")

    response = client.get("/api/v1/networks/available")
    assert response.status_code == 200
    assert response.json()["networks"] == ["bitcoin", "ethereum", "tron"]
    assert response.json()["status"] == "configured"
    assert "live RPC reachability is not probed" in response.json()["note"]


def test_network_readiness_rejects_invalid_provider_configuration(monkeypatch):
    monkeypatch.setenv("ETHEREUM_RPC_URL", "http://public-rpc.example")
    response = client.get("/api/v1/networks/available")
    assert response.status_code == 503



def test_evm_indexed_wallet_activity_endpoint_uses_combined_index(monkeypatch):
    class FakeStore:
        def wallet_activity(self, network, address, limit, offset):
            return {
                "network": network,
                "address": address,
                "total": 1,
                "limit": limit,
                "offset": offset,
                "activities": [
                    {"activity_type": "erc20", "tx_hash": "0x" + "1" * 64, "asset": "USDC"},
                    {"activity_type": "native", "tx_hash": "0x" + "2" * 64, "asset": "native"},
                ],
            }

    monkeypatch.setattr("app.blockchain.evm_routes._index_store", FakeStore)
    response = client.get(
        "/api/v1/evm/bnb-smart-chain/address/0x" + "a" * 40 + "/indexed-activity?limit=25"
    )
    assert response.status_code == 200
    assert response.json()["activities"][0]["activity_type"] == "erc20"
    assert response.json()["activities"][1]["asset"] == "BNB"
    assert response.json()["limit"] == 25


def test_evm_indexed_transaction_endpoint_returns_stored_receipt(monkeypatch):
    class FakeStore:
        def transaction_details(self, network, tx_hash):
            return {
                "network_id": network,
                "tx_hash": tx_hash,
                "receipt_status": 1,
                "gas_used": "0x5208",
            }

    monkeypatch.setattr("app.blockchain.evm_routes._index_store", FakeStore)
    tx_hash = "0x" + "2" * 64
    response = client.get(f"/api/v1/evm/ethereum/index/transaction/{tx_hash}")
    assert response.status_code == 200
    assert response.json()["receipt_status"] == 1


def test_evm_indexed_transaction_endpoint_returns_404_when_not_indexed(monkeypatch):
    class FakeStore:
        def transaction_details(self, network, tx_hash):
            return None

    monkeypatch.setattr("app.blockchain.evm_routes._index_store", FakeStore)
    tx_hash = "0x" + "3" * 64
    response = client.get(f"/api/v1/evm/ethereum/index/transaction/{tx_hash}")
    assert response.status_code == 404



def test_evm_index_next_endpoint_passes_resumable_batch_options(monkeypatch):
    class FakeIndexer:
        async def index_next(self, start_block=None, batch_size=25, confirmations=12):
            return {
                "start_block": start_block,
                "batch_size": batch_size,
                "confirmations": confirmations,
            }

    monkeypatch.setattr("app.blockchain.evm_routes._adapter", lambda network_id: object())
    monkeypatch.setattr("app.blockchain.evm_routes._index_store", lambda: object())
    monkeypatch.setattr("app.blockchain.evm_routes.EVMIndexer", lambda adapter, store: FakeIndexer())

    response = client.post(
        "/api/v1/evm/ethereum/index/next?start_block=100&batch_size=10&confirmations=6"
    )
    assert response.status_code == 200
    assert response.json() == {
        "start_block": 100,
        "batch_size": 10,
        "confirmations": 6,
    }


def _tron_test_address(byte):
    payload = bytes.fromhex("41" + byte * 20)
    checksum = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    return _base58_encode(payload + checksum)


def test_indexed_tron_token_fund_flow_uses_local_index(monkeypatch):
    sender, middle, recipient, contract = [
        _tron_test_address(value) for value in ("11", "22", "33", "44")
    ]

    class FakeStore:
        def token_flow_dataset(self, contract_address, limit):
            assert contract_address == contract
            assert limit == 5000
            return {
                "total_transactions": 2,
                "scanned_transactions": 2,
                "truncated": False,
                "transactions": [
                    {
                        "network": "tron", "tx_hash": "a" * 64,
                        "block_height": 100, "block_hash": "block100",
                        "timestamp": 1760000000000, "status": "confirmed",
                        "token_transfers": [{
                            "contract_address": contract, "from_address": sender,
                            "to_address": middle, "raw_amount": "1000000",
                            "event_index": 0, "decimals": None,
                            "amount": None, "symbol": None,
                        }],
                    },
                    {
                        "network": "tron", "tx_hash": "b" * 64,
                        "block_height": 101, "block_hash": "block101",
                        "timestamp": 1760000001000, "status": "confirmed",
                        "token_transfers": [{
                            "contract_address": contract, "from_address": middle,
                            "to_address": recipient, "raw_amount": "500000",
                            "event_index": 1, "decimals": None,
                            "amount": None, "symbol": None,
                        }],
                    },
                ],
            }

    monkeypatch.setattr(
        "app.blockchain.investigation_routes.TronIndexStore", FakeStore
    )
    response = client.post(
        "/api/v1/investigations/tron/indexed-fund-flow",
        json={
            "seed_address": sender,
            "contract_address": contract,
            "direction": "forward",
            "max_hops": 2,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert len(payload["trace"]["nodes"]) == 3
    assert len(payload["trace"]["edges"]) == 2
    assert payload["trace"]["edges"][0]["raw_amount"] == "1000000"
    assert payload["trace"]["edges"][0]["amount"] is None
    assert payload["dataset"]["source"] == "local_tron_index"
    assert payload["dataset"]["scanned_transactions"] == 2
    assert payload["dataset"]["truncated"] is False


def test_indexed_tron_token_fund_flow_rejects_invalid_address():
    response = client.post(
        "/api/v1/investigations/tron/indexed-fund-flow",
        json={
            "seed_address": "not-a-tron-address",
            "contract_address": "not-a-contract",
        },
    )
    assert response.status_code == 400


def test_utxo_cluster_endpoint_expands_bounded_transitive_history(monkeypatch):
    from app.chains.base import SourceUnavailable

    seed, peer_a, peer_b = "bc1qseed", "bc1qpeer-a", "bc1qpeer-b"

    class FakeUTXOAdapter:
        family = "UTXO"
        history_note = "fixture provider history"

        def validate(self, address):
            if address not in {seed, peer_a, peer_b}:
                from app.chains.validation import InvalidAddress
                raise InvalidAddress("invalid fixture address")
            return address

        def source_name(self):
            return "fixture"

        async def history(self, address, limit):
            assert limit == 20
            pages = {
                seed: {"items": [{"tx_hash": "a" * 64, "status": "confirmed",
                                  "input_addresses": [seed, peer_a]}],
                       "source": "fixture", "complete_history": True, "next_cursor": None},
                peer_a: {"items": [{"tx_hash": "b" * 64, "status": "confirmed",
                                    "input_addresses": [peer_a, peer_b]}],
                         "source": "fixture", "complete_history": True, "next_cursor": None},
                peer_b: {"items": [], "source": "fixture", "complete_history": True,
                         "next_cursor": None},
            }
            return pages[address]

    monkeypatch.setattr("app.intel.routes.get_adapter", lambda network: FakeUTXOAdapter())
    response = client.get(
        f"/api/v1/intel/clusters/bitcoin/{seed}?limit=20&hops=2&max_addresses=10"
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    candidates = {item["address"]: item for item in payload["candidates"]}
    assert candidates[peer_a]["hop"] == 1
    assert candidates[peer_b]["hop"] == 2
    assert payload["coverage_status"] == "COMPLETE"
    assert payload["truncated"] is False
    assert payload["invalid_peer_addresses"] == 0


def test_utxo_cluster_endpoint_reports_partial_provider_coverage(monkeypatch):
    from app.chains.base import SourceUnavailable

    seed, peer_a = "bc1qseed", "bc1qpeer-a"

    class FakeUTXOAdapter:
        family = "UTXO"
        history_note = "fixture provider history"

        def validate(self, address):
            return address

        def source_name(self):
            return "fixture"

        async def history(self, address, limit):
            if address == peer_a:
                raise SourceUnavailable("fixture provider unavailable")
            return {"items": [{"tx_hash": "a" * 64, "status": "confirmed",
                               "input_addresses": [seed, peer_a]}],
                    "source": "fixture", "complete_history": True, "next_cursor": None}

    monkeypatch.setattr("app.intel.routes.get_adapter", lambda network: FakeUTXOAdapter())
    response = client.get(f"/api/v1/intel/clusters/bitcoin/{seed}?hops=2")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["coverage_status"] == "PARTIAL"
    assert payload["errors"][0]["code"] == "source_unavailable"
    assert payload["coverage"][1]["error"] == "fixture provider unavailable"



def test_execution_trace_endpoint_consumes_quota_and_audits_success(monkeypatch):
    from app.db import connect
    from app.intel import routes

    tx_hash = "0x" + "a" * 64
    result = {
        "network": "ethereum", "tx_hash": tx_hash, "available": True,
        "call_count": 2, "truncated": False, "calls": [], "internal_transfers": [],
    }
    audit_events = []
    async def fake_trace(network, requested_hash):
        assert network == "ethereum"
        assert requested_hash == tx_hash
        return result

    monkeypatch.setattr(routes, "trace_evm_execution", fake_trace)
    monkeypatch.setattr(routes.audit, "record_standalone", lambda *args, **kwargs: audit_events.append((args, kwargs)))
    response = client.get(f"/api/v1/intel/tx/ethereum/{tx_hash}/execution")

    assert response.status_code == 200, response.text
    assert response.json()["call_count"] == 2
    execution_events = [event for event in audit_events if event[0][0] == "transaction.execution_trace"]
    assert len(execution_events) == 1
    assert execution_events[0][1]["target_id"] == f"ethereum:{tx_hash}"
    assert execution_events[0][1]["details"] == {"call_count": 2, "truncated": False}
    with connect() as db:
        row = db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1'"
        ).fetchone()
    assert (row["metric"], row["status"]) == ("transaction_searches", "consumed")


def test_execution_trace_endpoint_releases_quota_for_unsupported_provider(monkeypatch):
    from app.chains.base import NotSupported
    from app.db import connect
    from app.intel import routes

    async def unsupported(network, tx_hash):
        raise NotSupported("fixture provider does not expose callTracer")

    monkeypatch.setattr(routes, "trace_evm_execution", unsupported)
    response = client.get(f"/api/v1/intel/tx/ethereum/0x{'b' * 64}/execution")

    assert response.status_code == 501
    with connect() as db:
        row = db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1'"
        ).fetchone()
    assert (row["metric"], row["status"]) == ("transaction_searches", "released")


def test_execution_trace_endpoint_releases_quota_for_provider_outage(monkeypatch):
    from app.chains.base import SourceUnavailable
    from app.db import connect
    from app.intel import routes

    async def unavailable(network, tx_hash):
        raise SourceUnavailable("fixture RPC unavailable")

    monkeypatch.setattr(routes, "trace_evm_execution", unavailable)
    response = client.get(f"/api/v1/intel/tx/ethereum/0x{'c' * 64}/execution")

    assert response.status_code == 502
    with connect() as db:
        row = db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1'"
        ).fetchone()
    assert (row["metric"], row["status"]) == ("transaction_searches", "released")


def test_execution_trace_endpoint_releases_quota_for_invalid_hash(monkeypatch):
    from app.db import connect
    from app.intel import routes

    called = []
    async def invalid(network, tx_hash):
        called.append((network, tx_hash))
        raise ValueError("Transaction hash must be a 32-byte 0x-prefixed EVM hash")

    monkeypatch.setattr(routes, "trace_evm_execution", invalid)
    response = client.get("/api/v1/intel/tx/ethereum/not-a-valid-hash/execution")

    assert response.status_code == 422
    assert called == [("ethereum", "not-a-valid-hash")]
    with connect() as db:
        row = db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1'"
        ).fetchone()
    assert (row["metric"], row["status"]) == ("transaction_searches", "released")
