"""Safe multisig monitoring (issue #142). All provider responses below are TEST FIXTURES, not real Safe data."""
import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains import base
from app.chains.abi import function_selector
from app.db import connect
from app.intel import safe_monitor as sm
from app.main import app

SAFE = sm.to_checksum("0x" + "5a" * 20)
OWNER_A = sm.to_checksum("0x" + "a1" * 20)
OWNER_B = sm.to_checksum("0x" + "b2" * 20)
NEW_OWNER = sm.to_checksum("0x" + "c3" * 20)
TOKEN = sm.to_checksum("0x" + "70" * 20)
SPENDER = sm.to_checksum("0x" + "e5" * 20)
RECIPIENT = sm.to_checksum("0x" + "d4" * 20)
MULTISEND = sm.to_checksum("0x" + "4d" * 20)


def word(v) -> str:
    if isinstance(v, str):
        return v.lower().replace("0x", "").rjust(64, "0")
    return format(v, "064x")


def calldata(signature: str, *args) -> str:
    return function_selector(signature) + "".join(word(a) for a in args)


def pack(operation: int, to: str, value: int, data: str) -> str:
    raw = bytes.fromhex(data[2:]) if data and data != "0x" else b""
    return f"{operation:02x}" + to.lower()[2:] + format(value, "064x") + format(len(raw), "064x") + raw.hex()


def multisend(*entries: str) -> str:
    payload = "".join(entries)
    length = len(payload) // 2
    padded = payload + "0" * ((64 - len(payload) % 64) % 64)
    return function_selector("multiSend(bytes)") + word(32) + word(length) + padded


INFO = {"address": SAFE, "nonce": 7, "threshold": 2, "owners": [OWNER_A, OWNER_B],
        "masterCopy": "0x" + "11" * 20, "modules": [], "fallbackHandler": "0x" + "22" * 20,
        "guard": "0x" + "00" * 20, "version": "1.4.1"}


def tx(nonce, *, to=TOKEN, data="0x", value="0", operation=0, executed=False, successful=None, confirmations=1, h=None):
    return {"safe": SAFE, "to": to, "value": value, "data": data, "operation": operation, "nonce": nonce,
            "safeTxHash": h or "0x" + format(nonce, "064x"), "isExecuted": executed, "isSuccessful": successful,
            "transactionHash": ("0x" + "ee" * 32) if executed else None, "submissionDate": "2026-12-01T00:00:00Z",
            "executionDate": "2026-12-02T00:00:00Z" if executed else None, "confirmationsRequired": 2,
            "confirmations": [{"owner": OWNER_A, "submissionDate": "2026-12-01T00:00:00Z"}] * confirmations,
            "dataDecoded": None, "proposer": OWNER_A}


@pytest.fixture()
def service(monkeypatch):
    """Serve fixture Safe Transaction Service responses; the state dict can be changed between polls."""
    monkeypatch.delenv("AMLPRO_SAFE_API_KEY", raising=False)
    from app.case_management import initialize_case_store
    initialize_case_store()     # made at startup; the alert list looks up each alert's case
    state = {"info": dict(INFO), "txs": [], "calls": [], "status": 200}

    def handler(request: httpx.Request):
        state["calls"].append((request.method, str(request.url), dict(request.headers)))
        if state["status"] != 200:
            return httpx.Response(state["status"], json={})
        path = request.url.path
        if path.endswith("/multisig-transactions/"):
            return httpx.Response(200, json={"count": len(state["txs"]), "next": None, "results": state["txs"]})
        if path.endswith(f"/safes/{SAFE}/"):
            return httpx.Response(200, json=state["info"])
        return httpx.Response(404, json={})
    monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(handler))
    base.CACHE.items.clear()
    yield state
    base.CACHE.items.clear()


# ------------------------------------------------------------------ decoding

def test_decodes_governance_approval_and_multisend_batch():
    call = sm.decode_call(SAFE, 0, calldata("addOwnerWithThreshold(address,uint256)", NEW_OWNER, 3))
    assert call["kind"] == "owner_added" and call["args"] == {"owner": NEW_OWNER, "threshold": "3"}

    approve = sm.decode_call(TOKEN, 0, calldata("approve(address,uint256)", SPENDER, 2 ** 256 - 1))
    found = sm.findings_for(SAFE, approve)
    assert [f["code"] for f in found] == ["token_approval_unlimited"] and found[0]["severity"] == "high"

    batch = multisend(pack(0, TOKEN, 0, calldata("transfer(address,uint256)", RECIPIENT, 5)),
                      pack(0, SAFE, 0, calldata("changeThreshold(uint256)", 1)),
                      pack(0, RECIPIENT, 10 ** 18, "0x"))
    decoded = sm.decode_call(MULTISEND, 0, batch, operation=1)
    assert decoded["kind"] == "multisend" and decoded["operation"] == "delegatecall"
    assert [c["kind"] for c in decoded["calls"]] == ["token_transfer", "threshold_changed", "native_transfer"]
    assert decoded["calls"][2]["value_wei"] == str(10 ** 18)
    codes = {f["code"]: f["severity"] for f in sm.findings_for(SAFE, decoded)}
    assert codes == {"delegatecall_multisend": "medium", "governance_threshold_changed": "high"}


def test_plain_delegatecall_and_unknown_selector_are_reported_not_guessed():
    call = sm.decode_call(SPENDER, 0, "0xdeadbeef" + "00" * 32, operation=1)
    assert call["kind"] == "unknown_function" and call["method"] is None and call["selector"] == "0xdeadbeef"
    assert [f["code"] for f in sm.findings_for(SAFE, call)] == ["delegatecall"]


@pytest.mark.parametrize("data", [
    "0x12",                                                             # shorter than a selector
    "zz",                                                               # not hex
    "0x0" ,                                                             # odd length
    function_selector("approve(address,uint256)") + word(SPENDER),      # missing amount word
    function_selector("transfer(address,uint256)") + "ff" * 12 + "00" * 20 + word(1),  # dirty address bytes
    function_selector("setApprovalForAll(address,bool)") + word(SPENDER) + word(2),     # bool out of range
    function_selector("multiSend(bytes)") + word(32) + word(500),                         # length past end
])
def test_malformed_payloads_are_flagged_and_never_raise(data):
    call = sm.decode_call(TOKEN, 0, data)
    assert call["kind"] == "malformed" and call["error"]
    assert any(f["code"] == "malformed_calldata" for f in sm.findings_for(SAFE, call))


def test_truncated_and_oversized_multisend_batches_are_malformed():
    entry = pack(0, RECIPIENT, 1, "0x")
    truncated = multisend(entry[:-20])
    assert sm.decode_call(MULTISEND, 0, truncated, 1)["kind"] == "malformed"
    too_many = multisend(*[entry] * (sm.MAX_MULTISEND_CALLS + 1))
    result = sm.decode_call(MULTISEND, 0, too_many, 1)
    assert result["kind"] == "malformed" and "more than" in result["error"]


def test_lifecycle_states():
    assert sm.lifecycle(tx(8, confirmations=1), 7) == "proposed"
    assert sm.lifecycle(tx(8, confirmations=2), 7) == "awaiting_execution"
    assert sm.lifecycle(tx(6, executed=True, successful=True), 7) == "executed_success"
    assert sm.lifecycle(tx(6, executed=True, successful=False), 7) == "executed_failed"
    assert sm.lifecycle(tx(6, executed=True), 7) == "execution_outcome_unknown"
    assert sm.lifecycle({**tx(6), "isExecuted": "false"}, 7) == "status_unknown"
    assert sm.lifecycle(tx(5, confirmations=1), 7) == "replaced"


def test_sanctioned_counterparty_is_critical_with_evidence():
    call = sm.decode_call(TOKEN, 0, calldata("transfer(address,uint256)", RECIPIENT, 1))

    def screen(address):
        return {"classification": "Confirmed sanctions address match", "confirmed": [{"source": "TEST FIXTURE"}]} \
            if address == RECIPIENT else {"classification": "No match found", "confirmed": []}
    found = [f for f in sm.findings_for(SAFE, call, screen) if f["code"] == "sanctions_counterparty"]
    assert len(found) == 1 and found[0]["severity"] == "critical" and found[0]["evidence"]["role"] == "to"


# ------------------------------------------------------------------ provider + API

def test_service_url_selection(monkeypatch):
    monkeypatch.delenv("AMLPRO_SAFE_API_KEY", raising=False)
    assert sm.SafeService("ethereum").base_url == "https://safe-transaction-mainnet.safe.global"
    monkeypatch.setenv("AMLPRO_SAFE_API_KEY", "test-key")
    svc = sm.SafeService("base")
    assert svc.base_url == "https://api.safe.global/tx-service/base" and svc.headers()["Authorization"] == "Bearer test-key"
    monkeypatch.setenv("AMLPRO_SAFE_TX_SERVICE_URL_ARBITRUM_ONE", "https://safe.example.test/")
    assert sm.SafeService("arbitrum-one").base_url == "https://safe.example.test"


def test_inspect_api_reports_config_states_findings_and_provenance(service):
    service["txs"] = [tx(8, to=SAFE, data=calldata("swapOwner(address,address,address)", OWNER_A, OWNER_B, NEW_OWNER)),
                      tx(6, executed=True, successful=True)]
    client = TestClient(app)
    r = client.get(f"/api/v1/intel/safe/ethereum/{SAFE.lower()}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["safe"] == SAFE and body["config"]["threshold"] == 2 and body["config"]["owners"] == [OWNER_A, OWNER_B]
    assert [t["state"] for t in body["transactions"]] == ["proposed", "executed_success"]
    assert body["pending_count"] == 1
    assert body["transactions"][0]["findings"][0]["code"] == "governance_owner_swapped"
    assert body["source"] == "Safe Transaction Service" and body["retrieved_at"] and "never signs" in body["coverage"]
    assert all(method == "GET" for method, _, _ in service["calls"])


def test_inspect_api_errors(service):
    client = TestClient(app)
    assert client.get(f"/api/v1/intel/safe/solana/{SAFE}").status_code == 404
    assert client.get("/api/v1/intel/safe/ethereum/0x" + "zz" * 20).status_code == 422
    assert client.get(f"/api/v1/intel/safe/ethereum/{SAFE}", params={"limit": 51}).status_code == 422
    other = sm.to_checksum("0x" + "99" * 20)
    assert client.get(f"/api/v1/intel/safe/ethereum/{other}").status_code == 404
    service["status"] = 429
    r = client.get(f"/api/v1/intel/safe/ethereum/{SAFE}")
    assert r.status_code == 429 and r.json()["detail"]["code"] == "rate_limited"
    service["status"] = 401
    assert client.get(f"/api/v1/intel/safe/ethereum/{SAFE}").json()["detail"]["code"] == "not_configured"


def test_decode_endpoint_is_offline_review_only(service):
    client = TestClient(app)
    r = client.post("/api/v1/intel/safe/ethereum/decode",
                    json={"safe": SAFE, "to": TOKEN, "data": calldata("approve(address,uint256)", SPENDER, 2 ** 256 - 1)})
    assert r.status_code == 200
    assert r.json()["findings"][0]["code"] == "token_approval_unlimited"
    assert service["calls"] == []   # decoding contacts no provider
    assert client.post("/api/v1/intel/safe/ethereum/decode", json={"safe": SAFE, "to": TOKEN, "extra": 1}).status_code == 422


# ------------------------------------------------------------------ watches, polling, alert dedup

def _alerts(watch_id):
    with connect() as db:
        return [dict(r) for r in db.execute("SELECT alert_type, tx_hash, severity FROM monitor_alerts WHERE watch_id=? "
                                            "ORDER BY created_at", (watch_id,)).fetchall()]


def test_watch_lifecycle_alerts_with_baseline_and_dedup(service):
    client = TestClient(app)
    service["txs"] = [tx(6, executed=True, successful=True)]
    watch = client.post("/api/v1/intel/safe/watches", json={"network": "ethereum", "address": SAFE.lower()}).json()
    assert client.post("/api/v1/intel/safe/watches", json={"network": "ethereum", "address": SAFE}).status_code == 409

    first = client.post(f"/api/v1/intel/safe/watches/{watch['id']}/check").json()
    assert first["baseline"] is True and first["alerts"] == 0 and _alerts(watch["id"]) == []

    approve = calldata("approve(address,uint256)", SPENDER, 2 ** 256 - 1)
    service["txs"] = [tx(7, data=approve), tx(6, executed=True, successful=True)]
    second = client.post(f"/api/v1/intel/safe/watches/{watch['id']}/check").json()
    assert second["alerts"] == 1
    assert _alerts(watch["id"])[0]["alert_type"] == "safe_pending_high_risk"

    # Same state again: no duplicate alert.
    assert client.post(f"/api/v1/intel/safe/watches/{watch['id']}/check").json()["alerts"] == 0

    # Execution and an owner change on the next poll.
    service["txs"] = [tx(7, data=approve, executed=True, successful=True), tx(6, executed=True, successful=True)]
    service["info"] = {**INFO, "nonce": 8, "owners": [OWNER_A, NEW_OWNER]}
    third = client.post(f"/api/v1/intel/safe/watches/{watch['id']}/check").json()
    assert third["alerts"] == 2
    types = [a["alert_type"] for a in _alerts(watch["id"])]
    assert sorted(types) == ["safe_config_changed", "safe_executed", "safe_pending_high_risk"]

    # Safe alerts flow into the existing alert lifecycle API.
    listed = client.get("/api/v1/monitoring/alerts").json()["items"]
    assert {a["alert_type"] for a in listed} >= {"safe_executed", "safe_config_changed"}

    assert client.delete(f"/api/v1/intel/safe/watches/{watch['id']}").status_code == 204
    assert client.get("/api/v1/intel/safe/watches").json()["items"] == []


def test_watch_retains_pending_state_through_unverified_execution_and_provider_failure(service):
    client = TestClient(app)
    service["txs"] = [tx(7)]
    watch = client.post("/api/v1/intel/safe/watches", json={"network": "ethereum", "address": SAFE}).json()
    url = f"/api/v1/intel/safe/watches/{watch['id']}/check"
    assert client.post(url).json()["baseline"] is True

    service["txs"] = [tx(7, executed=True)]
    report = client.get(f"/api/v1/intel/safe/ethereum/{SAFE}").json()
    assert report["unknown_count"] == 1
    assert report["transactions"][0]["state"] == "execution_outcome_unknown"
    assert client.post(url).json()["alerts"] == 0
    service["status"] = 503
    assert client.post(url).json()["status"] == "error"
    with connect() as db:
        row = db.execute("SELECT state FROM safe_tx_state WHERE watch_id=?", (watch["id"],)).fetchone()
    assert row["state"] == "proposed"

    service["status"] = 200
    service["txs"] = [tx(7, executed=True, successful=True)]
    assert client.post(url).json()["alerts"] == 1
    assert client.post(url).json()["alerts"] == 0
    assert [alert["alert_type"] for alert in _alerts(watch["id"])] == ["safe_executed"]


def test_watch_check_records_provider_error_without_alerts(service):
    client = TestClient(app)
    watch = client.post("/api/v1/intel/safe/watches", json={"network": "ethereum", "address": SAFE}).json()
    service["status"] = 503
    result = client.post(f"/api/v1/intel/safe/watches/{watch['id']}/check").json()
    assert result["status"] == "error" and result["alerts"] == 0
    item = client.get("/api/v1/intel/safe/watches").json()["items"][0]
    assert item["last_error"] and item["baseline_done"] == 0


def test_investigators_cannot_see_or_check_each_others_safe_watches(service):
    client = TestClient(app)
    inv1 = {"id": "inv-1", "email": "inv1@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
    inv2 = {"id": "inv-2", "email": "inv2@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
    app.dependency_overrides[get_current_user] = lambda: inv1
    watch = client.post("/api/v1/intel/safe/watches", json={"network": "ethereum", "address": SAFE}).json()
    app.dependency_overrides[get_current_user] = lambda: inv2
    assert client.get("/api/v1/intel/safe/watches").json()["items"] == []
    assert client.post(f"/api/v1/intel/safe/watches/{watch['id']}/check").status_code == 404
    assert client.delete(f"/api/v1/intel/safe/watches/{watch['id']}").status_code == 404


def test_background_run_includes_safe_watches(service):
    from app.intel import monitoring
    client = TestClient(app)
    client.post("/api/v1/intel/safe/watches", json={"network": "ethereum", "address": SAFE})
    summary = asyncio.run(monitoring.run_monitoring())
    assert summary["checked"] == 1 and summary["errors"] == 0


def test_no_write_methods_exist_on_the_safe_client():
    """Read-only guarantee: the client exposes only GET helpers."""
    public = {n for n in dir(sm.SafeService) if not n.startswith("_")} - set(dir(base.ChainAdapter))
    assert public == {"about", "creation", "safe_info", "transactions"}


# ------------------------------------------------------------------ current threshold and owners (Phase B A16)
def signed_by(nonce, *owners, recorded=2):
    return {**tx(nonce), "confirmationsRequired": recorded,
            "confirmations": [{"owner": o, "submissionDate": "2026-12-01T00:00:00Z"} for o in owners]}


def test_lifecycle_uses_the_current_threshold_not_the_recorded_one():
    proposal = signed_by(8, OWNER_A, OWNER_B, recorded=2)
    assert sm.lifecycle(proposal, 7) == "awaiting_execution"
    assert sm.lifecycle(proposal, 7, safe_threshold=3, owners=[OWNER_A, OWNER_B, NEW_OWNER]) == "proposed"
    lowered = signed_by(8, OWNER_A, recorded=2)
    assert sm.lifecycle(lowered, 7, safe_threshold=1, owners=[OWNER_A, OWNER_B]) == "awaiting_execution"


def test_confirmations_from_removed_or_repeated_owners_do_not_count():
    proposal = signed_by(8, OWNER_A, OWNER_B, OWNER_A)
    assert sm.valid_confirmations(proposal, [OWNER_A, OWNER_B]) == 2
    assert sm.valid_confirmations(proposal, [OWNER_A, NEW_OWNER]) == 1
    assert sm.lifecycle(proposal, 7, safe_threshold=2, owners=[OWNER_A, NEW_OWNER]) == "proposed"


def test_inspect_explains_threshold_change_and_stale_signers(service):
    service["info"] = {**INFO, "threshold": 3, "owners": [OWNER_A, NEW_OWNER, RECIPIENT]}
    service["txs"] = [signed_by(8, OWNER_A, OWNER_B, recorded=2), tx(6, executed=True, successful=True)]
    body = TestClient(app).get(f"/api/v1/intel/safe/ethereum/{SAFE.lower()}").json()
    pending, executed = body["transactions"]
    assert pending["state"] == "proposed" and pending["confirmations_required"] == 2
    assert "threshold is now 3; this proposal recorded 2" in pending["threshold_note"]
    assert "1 confirmation(s) came from addresses that are no longer owners" in pending["threshold_note"]
    assert executed["state"] == "executed_success" and executed["threshold_note"] is None
