"""ChainGate hosted RPC: configuration, key handling, failover, timeouts and provenance.

All HTTP traffic goes through an httpx MockTransport; no request leaves the test process.
The key below is a TEST FIXTURE, not a real credential.
"""
import asyncio
import json
import logging

import httpx
import pytest

from app.chains import base as chain_base
from app.chains import chaingate
from app.chains.base import RateLimited, SourceUnavailable
from app.chains.evm import EVMChain
from app.chains.registry import describe

KEY = "cg-test-fixture-key-123"
ADDR = "0x" + "11" * 20
CHAIN_IDS = {"bnb-smart-chain": 56, "polygon": 137, "arbitrum-one": 42161, "base": 8453, "sonic": 146}


@pytest.fixture
def no_cache(monkeypatch):
    monkeypatch.setattr(chain_base.CACHE, "get", lambda key: None)
    monkeypatch.setattr(chain_base.CACHE, "put", lambda key, value: None)


@pytest.fixture
def with_key(monkeypatch):
    monkeypatch.setenv(chaingate.ENV_KEY, KEY)
    for p in ("BNB_SMART_CHAIN", "POLYGON", "ARBITRUM_ONE", "BASE", "SONIC"):
        monkeypatch.delenv(f"{p}_RPC_URL", raising=False)
        monkeypatch.delenv(f"AMLPRO_SOURCE_{p}_RPC_URL", raising=False)


def transport(monkeypatch, handler):
    seen = []

    def wrapped(request: httpx.Request):
        seen.append(request)
        return handler(request)

    monkeypatch.setattr(chain_base, "TRANSPORT", httpx.MockTransport(wrapped))
    return seen


def rpc_answer(request, result):
    body = json.loads(request.content)
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result})


def everything(adapter) -> str:
    return json.dumps({"sources": adapter.sources, "endpoints": [{k: v for k, v in e.items() if k != "params"}
                                                                  for e in adapter.rpc_endpoints if e["kind"] != "public-fallback"],
                       "rpc_url": adapter.rpc_url, "base_url": adapter.base_url})


# ------------------------------------------------------------------ configuration

def test_without_key_chaingate_is_not_used(monkeypatch):
    monkeypatch.delenv(chaingate.ENV_KEY, raising=False)
    a = EVMChain("bnb-smart-chain")
    assert [e["kind"] for e in a.rpc_endpoints if e["kind"] != "public-fallback"] == ["public"]
    assert "chaingate" not in everything(a).lower()
    assert describe("bnb-smart-chain")["chaingate"]["key_state"] == "missing"


@pytest.mark.parametrize("network,slug", [("bnb-smart-chain", "bnb"), ("polygon", "polygon"), ("arbitrum-one", "arbitrum"),
                                          ("base", "base"), ("sonic", "sonic")])
def test_key_enables_documented_chaingate_endpoint_first_with_public_fallback(with_key, network, slug):
    a = EVMChain(network)
    assert [e["kind"] for e in a.rpc_endpoints if e["kind"] != "public-fallback"] == ["chaingate", "public"]
    assert a.rpc_endpoints[0]["url"] == f"https://api.chaingate.dev/rpc/{slug}"
    assert a.sources[0]["name"] == "ChainGate RPC" and "no indexed address history" in a.sources[0]["notes"]
    assert KEY not in everything(a)


@pytest.mark.parametrize("network", ["ethereum", "optimism", "avalanche-c"])
def test_networks_outside_scope_are_unchanged(with_key, network):
    a = EVMChain(network)
    assert [e["kind"] for e in a.rpc_endpoints if e["kind"] != "public-fallback"] == ["public"]
    assert chaingate.capabilities(network)["rpc"] == "not_offered"


def test_operator_rpc_override_keeps_priority_and_chaingate_is_second(with_key, monkeypatch):
    monkeypatch.setenv("POLYGON_RPC_URL", "https://rpc.operator.example/polygon")
    a = EVMChain("polygon")
    assert [(e["kind"], e["url"]) for e in a.rpc_endpoints if e["kind"] != "public-fallback"] == [
        ("configured", "https://rpc.operator.example/polygon"), ("chaingate", "https://api.chaingate.dev/rpc/polygon")]


def test_invalid_key_format_disables_chaingate_without_echoing_it(monkeypatch):
    monkeypatch.setenv(chaingate.ENV_KEY, "bad key with spaces")
    a = EVMChain("base")
    assert [e["kind"] for e in a.rpc_endpoints if e["kind"] != "public-fallback"] == ["public"]
    caps = describe("base")["chaingate"]
    assert caps["key_state"] == "invalid" and "bad key" not in json.dumps(caps)


def test_capability_statement_separates_rpc_from_indexed_history(with_key):
    for network in CHAIN_IDS:
        caps = describe(network)["chaingate"]
        assert caps["rpc"] == "supported" and caps["indexed_history"] == "not_offered"
        assert caps["auth"] == "api_key query parameter" and caps["key_state"] == "configured"
        assert KEY not in json.dumps(caps)
    # History still depends on an explorer key: ChainGate does not remove the requirement.
    assert describe("bnb-smart-chain")["requires_key"]["env"] == "AMLPRO_ETHERSCAN_API_KEY"


@pytest.mark.parametrize("value,expected", [("5", 5.0), ("0", chaingate.DEFAULT_TIMEOUT), ("500", chaingate.DEFAULT_TIMEOUT),
                                            ("abc", chaingate.DEFAULT_TIMEOUT)])
def test_timeout_setting_is_bounded(monkeypatch, value, expected):
    monkeypatch.setenv(chaingate.ENV_TIMEOUT, value)
    assert chaingate.timeout() == expected


# ------------------------------------------------------------------ requests

def test_key_is_sent_as_api_key_query_parameter_and_status_records_provider(with_key, no_cache, monkeypatch):
    seen = transport(monkeypatch, lambda r: rpc_answer(r, "0x38" if json.loads(r.content)["method"] == "eth_chainId" else "0x10"))
    status = asyncio.run(EVMChain("bnb-smart-chain").status())
    assert status["chain_id"] == 56 and status["latest_block"] == 16
    assert status["rpc_provider"] == "ChainGate RPC" and status["rpc_fallbacks"] == []
    assert all(r.url.host == "api.chaingate.dev" and r.url.path == "/rpc/bnb" for r in seen)
    assert all(r.url.params["api_key"] == KEY for r in seen)


def test_chain_id_mismatch_from_chaingate_is_reported_not_trusted(with_key, no_cache, monkeypatch):
    transport(monkeypatch, lambda r: rpc_answer(r, "0x1" if json.loads(r.content)["method"] == "eth_chainId" else "0x10"))
    with pytest.raises(SourceUnavailable, match="does not match"):
        asyncio.run(EVMChain("polygon").status())


@pytest.mark.parametrize("failure", ["timeout", "http500", "http401", "http429", "http404"])
def test_chaingate_failure_falls_back_to_public_rpc_with_redacted_reason(with_key, no_cache, monkeypatch, failure):
    def handler(request):
        if request.url.host == "api.chaingate.dev":
            if failure == "timeout":
                raise httpx.ReadTimeout("timed out", request=request)
            return httpx.Response({"http500": 500, "http401": 401, "http429": 429, "http404": 404}[failure],
                                  text=f"echo {request.url}")
        return rpc_answer(request, "0x2105" if json.loads(request.content)["method"] == "eth_chainId" else "0x99")

    seen = transport(monkeypatch, handler)
    a = EVMChain("base")
    status = asyncio.run(a.status())
    assert status["chain_id"] == 8453 and status["rpc_provider"] == "Base JSON-RPC"
    assert status["rpc_fallbacks"] and status["rpc_fallbacks"][0]["from"] == "ChainGate RPC"
    assert a.rpc_url == "https://base-rpc.publicnode.com" and a.source_name() == "Base JSON-RPC"
    assert KEY not in json.dumps(status)
    assert all("api_key" not in str(r.url) for r in seen if r.url.host != "api.chaingate.dev")  # key only goes to ChainGate


def test_chaingate_request_uses_its_own_timeout(with_key, no_cache, monkeypatch):
    monkeypatch.setenv(chaingate.ENV_TIMEOUT, "3")
    timeouts = []

    async def fake_request(self, method, url, **kw):
        timeouts.append((url, kw.get("timeout"), kw.get("attempts"), kw.get("params")))
        return {"jsonrpc": "2.0", "id": 1, "result": "0x1"}

    monkeypatch.setattr(EVMChain, "request", fake_request)
    asyncio.run(EVMChain("sonic").rpc("eth_blockNumber", []))
    assert timeouts == [("https://api.chaingate.dev/rpc/sonic", 3.0, 2, {"api_key": KEY})]


def test_all_endpoints_failing_raises_typed_error_without_key(with_key, no_cache, monkeypatch):
    transport(monkeypatch, lambda r: httpx.Response(429 if r.url.host == "api.chaingate.dev" else 503))
    with pytest.raises(SourceUnavailable) as exc:
        asyncio.run(EVMChain("arbitrum-one").rpc("eth_blockNumber", []))
    assert KEY not in str(exc.value)


def test_rate_limited_only_endpoint_surfaces_rate_limit(no_cache, monkeypatch):
    monkeypatch.delenv(chaingate.ENV_KEY, raising=False)
    monkeypatch.setenv("SONIC_RPC_URL", "https://rpc.operator.example/sonic")
    transport(monkeypatch, lambda r: httpx.Response(429))
    with pytest.raises(RateLimited):
        asyncio.run(EVMChain("sonic").rpc("eth_blockNumber", []))


def test_json_rpc_error_is_an_answer_and_is_not_retried_elsewhere(with_key, no_cache, monkeypatch):
    def handler(request):
        if request.url.host == "api.chaingate.dev":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "method not found"}})
        raise AssertionError("must not fall back on a JSON-RPC error")

    transport(monkeypatch, handler)
    monkeypatch.setenv("AMLPRO_EVM_TRACE_RPC", "off")  # the dedicated debug endpoint is tested in test_chains.py
    with pytest.raises(SourceUnavailable, match="method not found"):
        asyncio.run(EVMChain("polygon").rpc("debug_traceTransaction", ["0x" + "a" * 64]))


def test_malformed_chaingate_response_falls_back(with_key, no_cache, monkeypatch):
    def handler(request):
        if request.url.host == "api.chaingate.dev":
            return httpx.Response(200, json=["not", "an", "object"])
        return rpc_answer(request, "0x5")

    transport(monkeypatch, handler)
    a = EVMChain("polygon")
    assert asyncio.run(a.rpc("eth_blockNumber", [])) == "0x5"
    assert a.served_rpc == "Polygon JSON-RPC"


# ------------------------------------------------------------------ history basis

def test_history_without_explorer_key_is_rpc_log_scan_via_chaingate_and_partial(with_key, no_cache, monkeypatch):
    monkeypatch.delenv("AMLPRO_ETHERSCAN_API_KEY", raising=False)
    monkeypatch.delenv("AMLPRO_BLOCKSCOUT_API_KEY", raising=False)

    def handler(request):
        method = json.loads(request.content)["method"]
        return rpc_answer(request, "0x100000" if method == "eth_blockNumber" else [])

    seen = transport(monkeypatch, handler)
    result = asyncio.run(EVMChain("bnb-smart-chain").history(ADDR, limit=10))
    assert result["data_basis"] == "rpc_log_scan" and result["complete_history"] is False
    assert result["rpc_provider"] == "ChainGate RPC" and result["source_url"] == "https://api.chaingate.dev/rpc/bnb"
    assert "Native coin transfers are NOT included" in result["coverage_note"]
    assert {r.url.host for r in seen} == {"api.chaingate.dev"}
    assert KEY not in json.dumps(result)


def test_history_with_explorer_key_stays_indexed_and_is_not_chaingate(with_key, no_cache, monkeypatch):
    monkeypatch.setenv("AMLPRO_ETHERSCAN_API_KEY", "etherscan-test-fixture")

    def handler(request):
        assert request.url.host == "api.etherscan.io", "history must come from the explorer, not ChainGate"
        return httpx.Response(200, json={"status": "1", "message": "OK", "result": []})

    transport(monkeypatch, handler)
    result = asyncio.run(EVMChain("bnb-smart-chain").history(ADDR, limit=10))
    assert result["data_basis"] == "indexed_explorer_api"
    assert "rpc_provider" not in result


# ------------------------------------------------------------------ logging

def test_httpx_log_lines_are_redacted():
    record = logging.LogRecord("httpx", logging.INFO, __file__, 1, 'HTTP Request: %s %s "%s"',
                               ("POST", f"https://api.chaingate.dev/rpc/bnb?api_key={KEY}", "HTTP/1.1 200 OK"), None)
    for f in logging.getLogger("httpx").filters:
        f.filter(record)
    assert KEY not in record.getMessage() and "api_key=REDACTED" in record.getMessage()


def test_redact_helper():
    assert chaingate.redact(f"x?api_key={KEY}&y=1") == "x?api_key=REDACTED&y=1"


@pytest.mark.parametrize("message", [
    "Unauthorized: You must authenticate your request with an API key.",
    "rate limit exceeded", "eth_getLogs block range is too large, max is 1000",
    "this method is not available on the free plan",
])
def test_provider_refusal_in_json_rpc_error_fails_over_to_next_endpoint(with_key, no_cache, monkeypatch, message):
    def handler(request):
        if request.url.host == "api.chaingate.dev":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": message}})
        return rpc_answer(request, [])

    transport(monkeypatch, handler)
    adapter = EVMChain("polygon")
    assert asyncio.run(adapter.rpc("eth_getLogs", [{"fromBlock": "0x1", "toBlock": "0x2"}])) == []
    assert adapter.served_rpc != adapter.rpc_endpoints[0]["name"]
    assert adapter.rpc_fallbacks[-1]["error"] == "ProviderRefusal"


@pytest.mark.parametrize("message", ["execution reverted", "invalid argument 0: hex string has odd length", "method not found"])
def test_chain_answers_in_json_rpc_error_are_not_retried(with_key, no_cache, monkeypatch, message):
    def handler(request):
        if request.url.host == "api.chaingate.dev":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": message}})
        raise AssertionError("must not fall back on a chain answer")

    transport(monkeypatch, handler)
    with pytest.raises(SourceUnavailable, match=message.split(":")[0]):
        asyncio.run(EVMChain("polygon").rpc("eth_call", [{"to": ADDR}, "latest"]))


def test_refusal_from_every_endpoint_still_raises(no_cache, monkeypatch):
    transport(monkeypatch, lambda request: httpx.Response(
        200, json={"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": "Unauthorized: API key required"}}))
    with pytest.raises(SourceUnavailable, match="Unauthorized"):
        asyncio.run(EVMChain("ethereum").rpc("eth_getLogs", [{}]))
