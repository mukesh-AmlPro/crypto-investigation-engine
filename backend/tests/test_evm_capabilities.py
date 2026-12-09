"""Phase B A09: advanced EVM capability probes against a scripted RPC (TEST FIXTURES, not provider observations)."""
import asyncio

import pytest

from app.chains.base import NotConfigured, RateLimited, SourceUnavailable
from app.chains.evm_capabilities import ARCHIVE_DEPTH, CAPABILITIES, MAX_RESULT_BYTES, evm_capabilities

SAMPLE = "0xd8da6bf26964af9d7eed9e03e53415d37aa96045"
TX = "0x" + "ab" * 32
TIP = 20_000_000


class ScriptedRPC:
    """Answers each method from a table; a callable or exception in the table is applied per call."""
    id = "ethereum"

    def __init__(self, **overrides):
        frame = {"type": "CALL", "from": SAMPLE, "to": SAMPLE, "gasUsed": "0x0"}
        self.answers = {
            "eth_blockNumber": hex(TIP), "eth_getCode": "0x6080", "eth_getStorageAt": "0x" + "00" * 32,
            "eth_getLogs": [], "eth_call": "0x", "eth_estimateGas": "0x5208", "eth_getBalance": "0x1",
            "debug_traceCall": frame, "eth_getBlockByNumber": {"transactions": [TX]},
            "debug_traceTransaction": frame, **overrides}
        self.calls = []

    async def rpc(self, method, params, cache=True):
        self.calls.append((method, params))
        answer = self.answers[method]
        if isinstance(answer, Exception):
            raise answer
        return answer(params) if callable(answer) else answer

    def rpc_provenance(self):
        return {"rpc_endpoints": ["Primary", "Fallback"], "rpc_fallbacks": []}


def run(adapter):
    return asyncio.run(evm_capabilities(adapter, SAMPLE))


def test_full_node_with_archive_and_tracers_reports_every_capability_ok():
    adapter = ScriptedRPC()
    out = run(adapter)
    assert out["checks"] == {name: "ok" for name in CAPABILITIES}
    assert out["latest_block"] == TIP and out["rpc_endpoints"] == ["Primary", "Fallback"]
    balance_call = next(p for m, p in adapter.calls if m == "eth_getBalance")
    assert balance_call[1] == hex(TIP - ARCHIVE_DEPTH)
    assert all(m != "eth_sendRawTransaction" for m, _ in adapter.calls)


def test_pruned_node_without_debug_namespace_is_reported_not_hidden():
    out = run(ScriptedRPC(
        eth_getBalance=SourceUnavailable("Ethereum RPC error: missing trie node abc (path )"),
        debug_traceCall=SourceUnavailable("Ethereum RPC error: the method debug_traceCall does not exist/is not available"),
        debug_traceTransaction=SourceUnavailable("Ethereum RPC error: Method not found")))
    assert out["checks"]["archive_state"] == "no archive state"
    assert out["checks"]["debug_trace_call"] == "not supported"
    assert out["checks"]["debug_trace_transaction"] == "not supported"
    assert out["checks"]["eth_call"] == "ok"


def test_malformed_and_oversized_answers_are_distinguished():
    out = run(ScriptedRPC(eth_getStorageAt="0x01", eth_estimateGas={"gas": 21000},
                          debug_traceCall={"result": "no frame"},
                          debug_traceTransaction={"type": "CALL", "from": SAMPLE, "output": "0x" + "00" * MAX_RESULT_BYTES}))
    assert out["checks"]["storage_read"] == "malformed response"
    assert out["checks"]["gas_estimate"] == "malformed response"
    assert out["checks"]["debug_trace_call"] == "malformed response"
    assert out["checks"]["debug_trace_transaction"] == "oversized response"


@pytest.mark.parametrize("error,expected", [
    (RateLimited("too many requests"), "rate limited"),
    (NotConfigured("API key missing"), "needs key"),
    (SourceUnavailable("Ethereum is unreachable (ConnectTimeout)"), "unavailable"),
    (ValueError("unexpected"), "unavailable"),
])
def test_provider_failures_are_classified_without_claiming_support(error, expected):
    assert run(ScriptedRPC(eth_getCode=error))["checks"]["contract_code"] == expected


def test_missing_block_reference_or_sample_transaction_is_not_tested():
    out = run(ScriptedRPC(eth_blockNumber="latest"))
    assert set(out["checks"].values()) == {"not tested (no block reference)"}
    empty_block = run(ScriptedRPC(eth_getBlockByNumber={"transactions": []}))
    assert empty_block["checks"]["debug_trace_transaction"].startswith("not tested")
    assert empty_block["checks"]["debug_trace_call"] == "ok"
