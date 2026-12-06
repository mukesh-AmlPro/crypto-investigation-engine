"""Execution forensics (#137): reverts, log correlation, malformed payloads, state diff, capabilities.
All traces here are TEST FIXTURE data shaped like Geth callTracer / prestateTracer output."""
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.chains.base import NotSupported, SourceUnavailable
from app.intel.evm_execution import (TRANSFER_TOPIC, capabilities, decode_revert, normalize_call_trace,
                                     normalize_state_diff, state_diff)
from app.main import app

TX = "0x" + "a" * 64
A, B, C, TOKEN = ("0x" + c * 40 for c in "123f")
client = TestClient(app)


def err_string(message: str) -> str:
    data = message.encode().hex()
    return ("0x08c379a0" + format(32, "064x") + format(len(message), "064x") + data.ljust(((len(data) + 63) // 64) * 64, "0"))


def transfer_log(frm, to, raw):
    return {"address": TOKEN, "topics": [TRANSFER_TOPIC, "0x" + frm[2:].rjust(64, "0"), "0x" + to[2:].rjust(64, "0")],
            "data": hex(raw)}


def test_revert_reasons_decode_standard_payloads_only():
    assert decode_revert(err_string("Not enough balance")) == "Not enough balance"
    assert decode_revert("0x4e487b71" + format(0x11, "064x")) == "Panic 0x11: arithmetic overflow or underflow"
    assert decode_revert("0xdeadbeef" + "00" * 32) is None  # custom error: not guessed
    assert decode_revert("0x08c379a0" + "zz") is None and decode_revert(None) is None


def test_value_and_logs_inside_reverted_frames_are_never_effective():
    trace = {"type": "CALL", "from": A, "to": B, "value": "0x0", "calls": [
        {"type": "CALL", "from": B, "to": C, "value": hex(10 ** 18), "logs": [transfer_log(B, C, 5)]},
        {"type": "CALL", "from": B, "to": C, "value": hex(2 * 10 ** 18), "error": "execution reverted",
         "output": err_string("Paused"), "calls": [{"type": "CALL", "from": C, "to": A, "value": hex(3 * 10 ** 18),
                                                     "logs": [transfer_log(C, A, 7)]}]}]}
    r = normalize_call_trace(trace, "ethereum", TX, "TEST FIXTURE")
    assert r["status"] == "success" and r["reverted_call_count"] == 2
    assert [t["amount"] for t in r["internal_transfers"]] == ["1"]
    assert sorted(t["amount"] for t in r["reverted_internal_transfers"]) == ["2", "3"]
    assert [t["raw_amount"] for t in r["token_transfers"]] == ["5"]
    assert {(l["call_index"], l["reverted"]) for l in r["logs"]} == {(1, False), (3, True)}
    assert r["calls"][2]["revert_reason"] == "Paused" and r["calls"][3]["reverted"] is True
    assert r["log_correlation"].startswith("per-call logs")


def test_failed_root_call_marks_the_transaction_reverted():
    r = normalize_call_trace({"type": "CALL", "from": A, "to": B, "error": "execution reverted",
                              "output": err_string("Nope")}, "ethereum", TX, "TEST FIXTURE")
    assert r["status"] == "reverted" and r["revert_reason"] == "Nope"
    assert "receipt" in r["log_correlation"]  # provider sent no per-call logs


def test_malformed_provider_payloads_are_counted_not_guessed():
    trace = {"type": "CALL", "from": A, "to": B, "calls": ["not-a-frame", {"type": "CALL", "from": B, "to": C,
             "calls": "bad", "logs": [{"topics": "bad"}, transfer_log(B, C, 1) | {"data": "0xzz"}]}]}
    r = normalize_call_trace(trace, "ethereum", TX, "TEST FIXTURE")
    assert r["malformed_nodes"] == 4 and r["call_count"] == 2 and r["token_transfers"] == []
    with pytest.raises(SourceUnavailable):
        normalize_call_trace(["not", "a", "trace"], "ethereum", TX, "TEST FIXTURE")


def test_log_cap_marks_truncation():
    trace = {"type": "CALL", "from": A, "to": B, "logs": [transfer_log(A, B, i) for i in range(10)]}
    r = normalize_call_trace(trace, "ethereum", TX, "TEST FIXTURE", max_logs=3)
    assert len(r["logs"]) == 3 and r["truncated"] is True


def test_state_diff_reports_balance_deltas_without_storage_values():
    diff = {"pre": {A: {"balance": hex(5 * 10 ** 18), "storage": {"0x1": "0x2"}}, B: {"balance": hex(10 ** 18)}},
            "post": {A: {"balance": hex(4 * 10 ** 18), "storage": {"0x1": "0xfeedfacecafe"}}, C: {"balance": hex(10 ** 18), "code": "0x60"}}}
    r = normalize_state_diff(diff, "ethereum", TX, "TEST FIXTURE")
    by = {x["address"]: x for x in r["accounts"]}
    assert by[A]["native_delta"] == "-1" and by[A]["storage_slots_changed"] == 1
    assert by[B]["native_delta"] == "-1" and by[B]["destroyed"] is True  # absent in post: deleted in diffMode
    assert by[C]["created"] is True and by[C]["balance_before"] is None and by[C]["code_changed"] is True
    assert "feedface" not in str(r) and "not simulated" in r["state"]
    with pytest.raises(SourceUnavailable):
        normalize_state_diff({"pre": []}, "ethereum", TX, "TEST FIXTURE")
    capped = normalize_state_diff(diff, "ethereum", TX, "TEST FIXTURE", max_accounts=1)
    assert capped["truncated"] and capped["account_count"] == 1


@pytest.mark.asyncio
async def test_state_diff_unsupported_provider_is_a_typed_not_supported():
    with patch("app.intel.evm_execution.EVMChain.rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = SourceUnavailable("Ethereum RPC error: the method debug_traceTransaction does not exist")
        with pytest.raises(NotSupported, match="prestateTracer"):
            await state_diff("ethereum", TX)
    with pytest.raises(NotSupported):
        await state_diff("bitcoin", TX)


def test_capability_matrix_covers_all_23_networks_and_never_claims_simulation():
    from app.chains.registry import ORDER
    r = client.get("/api/v1/intel/execution/capabilities").json()["networks"]
    assert [n["network"] for n in r] == ORDER
    for n in r:
        assert set(n["capabilities"]) == {"call_trace", "logs", "balance_changes", "state_diff", "simulation",
                                          "verified_source", "storage_reads", "gas_detail"}
        assert n["capabilities"]["simulation"]["status"] == "not_supported"
    eth = capabilities("ethereum")["capabilities"]
    assert eth["call_trace"]["status"] == "provider_dependent" and eth["logs"]["status"] == "supported"
    assert all(v["status"] == "not_supported" for v in capabilities("bitcoin")["capabilities"].values())
    assert client.get("/api/v1/intel/execution/capabilities/nope-net").status_code == 404


def test_simulation_and_api_errors_are_typed():
    r = client.post("/api/v1/intel/execution/ethereum/simulate")
    assert r.status_code == 501 and r.json()["detail"]["code"] == "not_supported"
    bad = client.get(f"/api/v1/intel/execution/ethereum/{'0x1234'}5678/state-diff")
    assert bad.status_code == 422
    non_evm = client.get(f"/api/v1/intel/execution/bitcoin/{TX}/state-diff")
    assert non_evm.status_code == 501 and non_evm.json()["detail"]["code"] == "not_supported"
