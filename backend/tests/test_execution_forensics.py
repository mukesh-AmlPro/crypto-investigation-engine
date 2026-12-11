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


def test_state_diff_reports_native_balance_and_storage_slot_values():
    slot1, slot2, slot3 = ("0x" + f"{n:064x}" for n in (1, 2, 3))
    diff = {"pre": {A: {"balance": hex(5 * 10 ** 18), "storage": {slot1: "0x2", slot2: "0x3"}},
                    B: {"balance": hex(10 ** 18)}},
            "post": {A: {"balance": hex(4 * 10 ** 18), "storage": {slot1: "0xfeedfacecafe", slot3: "0x4"}},
                     C: {"balance": hex(10 ** 18), "code": "0x60"}}}
    r = normalize_state_diff(diff, "ethereum", TX, "TEST FIXTURE")
    by = {x["address"]: x for x in r["accounts"]}
    assert by[A]["native_delta"] == "-1" and by[A]["storage_slots_changed"] == 3
    changes = {x["slot"]: x for x in by[A]["storage_changes"]}
    assert changes[slot1]["change"] == "updated"
    assert changes[slot1]["before"] == "0x" + f"{2:064x}"
    assert changes[slot1]["after"] == "0x" + f"{0xfeedfacecafe:064x}"
    assert changes[slot2]["change"] == "cleared" and changes[slot2]["after"] == "0x" + "0" * 64
    assert changes[slot3]["change"] == "inserted" and changes[slot3]["before"] == "0x" + "0" * 64
    assert by[B]["native_delta"] == "-1" and by[B]["destroyed"] is True
    assert by[C]["created"] is True and by[C]["balance_before"] is None and by[C]["code_changed"] is True
    assert "not simulated" in r["state"] and r["source"] == "TEST FIXTURE"
    with pytest.raises(SourceUnavailable):
        normalize_state_diff({"pre": []}, "ethereum", TX, "TEST FIXTURE")
    capped = normalize_state_diff(diff, "ethereum", TX, "TEST FIXTURE", max_accounts=1)
    assert capped["truncated"] and capped["account_count"] == 1
    slot_capped = normalize_state_diff(diff, "ethereum", TX, "TEST FIXTURE", max_storage_slots=2)
    assert slot_capped["truncated"] and slot_capped["storage_changes_truncated"]
    assert slot_capped["storage_changes_count"] == 2


def test_state_diff_skips_malformed_storage_keys_and_values():
    slot = "0x" + "ab" * 32
    diff = {"pre": {A: {"storage": {"0x1": "0x2", slot: "0x" + "f" * 65}}},
            "post": {A: {"storage": {}}}}
    result = normalize_state_diff(diff, "ethereum", TX, "TEST FIXTURE")
    assert result["accounts"][0]["storage_changes"] == []
    assert result["malformed_accounts"] == 2


@pytest.mark.asyncio
async def test_state_diff_unsupported_provider_is_a_typed_not_supported():
    with patch("app.intel.evm_execution.EVMChain.rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = SourceUnavailable("Ethereum RPC error: the method debug_traceTransaction does not exist")
        with pytest.raises(NotSupported, match="prestateTracer"):
            await state_diff("ethereum", TX)
    with pytest.raises(NotSupported):
        await state_diff("bitcoin", TX)


def test_capability_matrix_covers_all_networks_and_marks_simulation_provider_dependent():
    from app.chains.registry import ORDER
    r = client.get("/api/v1/intel/execution/capabilities").json()["networks"]
    assert [n["network"] for n in r] == ORDER
    for n in r:
        assert set(n["capabilities"]) == {"call_trace", "logs", "balance_changes", "state_diff", "simulation",
                                          "verified_source", "storage_reads", "gas_detail"}
        assert n["capabilities"]["simulation"]["status"] in ("provider_dependent", "not_supported")
    eth = capabilities("ethereum")["capabilities"]
    assert eth["call_trace"]["status"] == "provider_dependent" and eth["logs"]["status"] == "supported"
    assert eth["simulation"]["status"] == "provider_dependent" and "nothing is signed or sent" in eth["simulation"]["basis"]
    assert all(v["status"] == "not_supported" for v in capabilities("bitcoin")["capabilities"].values())
    assert client.get("/api/v1/intel/execution/capabilities/nope-net").status_code == 404


def test_simulation_and_api_errors_are_typed():
    r = client.post("/api/v1/intel/execution/bitcoin/simulate", json={"from": A, "to": B})
    assert r.status_code == 501 and r.json()["detail"]["code"] == "not_supported"
    bad = client.get(f"/api/v1/intel/execution/ethereum/{'0x1234'}5678/state-diff")
    assert bad.status_code == 422
    non_evm = client.get(f"/api/v1/intel/execution/bitcoin/{TX}/state-diff")
    assert non_evm.status_code == 501 and non_evm.json()["detail"]["code"] == "not_supported"



# ------------------------------------------------------------------ read-only simulation (Phase B A10)
from app.intel import evm_execution as ex  # noqa: E402


class SimRPC:
    def __init__(self, call=None, estimate="0x5208", trace=None):
        self.answers = {"eth_call": call if call is not None else "0x" + "00" * 32, "eth_estimateGas": estimate,
                        "debug_traceCall": trace}
        self.calls = []
        self.name = "Ethereum"

    async def rpc(self, method, params, cache=True):
        self.calls.append((method, params))
        answer = self.answers[method]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def source_name(self):
        return "test RPC"


def sim(**overrides):
    return ex.SimulationIn.model_validate({"from": A, "to": TOKEN, "value": "0x0",
                                          "data": "0xa9059cbb" + "00" * 64, **overrides})


@pytest.mark.asyncio
async def test_simulation_predicts_success_gas_and_token_movement_without_echoing_calldata():
    trace = {"type": "CALL", "from": A, "to": TOKEN, "value": "0x0", "logs": [transfer_log(A, B, 1000)]}
    rpc = SimRPC(trace=trace)
    r = await ex.simulate_call("ethereum", sim(), rpc)
    assert r["state"].startswith("simulated") and r["outcome"] == "success" and r["gas_estimate"] == 21000
    assert r["trace_available"] is True and r["trace"]["token_transfers"][0]["raw_amount"] == "1000"
    assert r["call"]["method_id"] == "0xa9059cbb" and r["call"]["data_bytes"] == 68 and "data" not in r["call"]
    assert [m for m, _ in rpc.calls] == ["eth_call", "eth_estimateGas", "debug_traceCall"]
    assert all(m != "eth_sendRawTransaction" and m != "eth_sendTransaction" for m, _ in rpc.calls)
    assert any("not executed history" in x for x in r["limitations"])


@pytest.mark.asyncio
async def test_simulation_reports_reverts_and_missing_tracer_honestly():
    rpc = SimRPC(call=SourceUnavailable("Ethereum RPC error: execution reverted: " + err_string("Paused")),
                 estimate=SourceUnavailable("Ethereum RPC error: execution reverted"),
                 trace=SourceUnavailable("Ethereum RPC error: the method debug_traceCall does not exist/is not available"))
    r = await ex.simulate_call("ethereum", sim(), rpc)
    assert r["outcome"] == "reverted" and r["revert_reason"] == "Paused"
    assert r["gas_estimate"] is None and "reverted" in r["gas_estimate_error"]
    assert r["trace_available"] is False and "does not expose debug_traceCall" in r["trace_note"]


@pytest.mark.asyncio
async def test_simulation_passes_block_and_gas_and_refuses_bad_input():
    rpc = SimRPC(trace={"type": "CALL", "from": A, "to": TOKEN})
    await ex.simulate_call("ethereum", sim(block="0x10", gas="0x7a120"), rpc)
    method, params = rpc.calls[0]
    assert params[1] == "0x10" and params[0]["gas"] == hex(500_000)
    for bad in ({"to": "0x123"}, {"data": "0xabc"}, {"value": "100"}, {"block": "pending; drop"}, {"gas": "0x10"}):
        with pytest.raises(ValueError):
            await ex.simulate_call("ethereum", sim(**bad), SimRPC())
    with pytest.raises(NotSupported):
        await ex.simulate_call("bitcoin", sim(), SimRPC())


@pytest.mark.asyncio
async def test_provider_outage_is_not_reported_as_a_revert():
    with pytest.raises(SourceUnavailable):
        await ex.simulate_call("ethereum", sim(), SimRPC(call=SourceUnavailable("Ethereum is unreachable (ConnectTimeout)")))


def test_simulate_route_meters_audits_and_validates(monkeypatch):
    from app.auth import get_current_user
    from app.db import connect
    async def fake(network, body, adapter=None):
        return {"network": network, "outcome": "success", "call": {"to": body.to.lower(), "method_id": None},
                "trace_available": False}
    monkeypatch.setattr(ex, "simulate_call", fake)
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: {"id": "admin-1", "email": "admin@example.test",
                                                          "role": "super_admin", "tenant_id": "default", "is_active": True}
    try:
        ok = client.post("/api/v1/intel/execution/ethereum/simulate", json={"from": A, "to": B})
        assert ok.status_code == 200 and ok.json()["outcome"] == "success"
        assert client.post("/api/v1/intel/execution/ethereum/simulate", json={"from": A}).status_code == 422
        assert client.post("/api/v1/intel/execution/ethereum/simulate",
                           json={"from": A, "to": B, "extra": 1}).status_code == 422
        with connect() as db:
            assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='transaction.simulated'").fetchone()[0] >= 1
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous
