"""Contract controls, ownership and upgrade history, deployer funding (S4.15). All provider data is a fixture."""
import asyncio
import json

import httpx
import pytest

from app.chains import base
from app.chains.abi import function_selector
from app.chains.registry import get_adapter
from app.intel.contract_forensics import CATEGORIES, decode_event, forensics, scan_bytecode, summarise_controls, EVENTS

A, IMPL, OWNER, FUNDER = ("0x" + c * 40 for c in "abcd")
TX = "0x" + "e" * 64
TOPIC = {name: topic for topic, name in EVENTS.items()}
word = lambda address: "0x" + address[2:].rjust(64, "0")


def push4(*signatures):
    return "".join("63" + function_selector(s)[2:] for s in signatures)


def fn(name, mutability="nonpayable", *types):
    return {"type": "function", "name": name, "inputs": [{"type": t} for t in types], "stateMutability": mutability}


@pytest.fixture()
def chain(monkeypatch):
    """A fake Ethereum: RPC, Blockscout ABI/address API and explorer logs/txlist."""
    state = {"code": {}, "abi": {}, "slots": {}, "logs": {}, "txs": [], "logs_fail": False, "creator": None}

    def handler(request):
        url = request.url
        if request.method == "POST":
            call = json.loads(request.content)
            method, params = call["method"], call["params"]
            if method == "eth_getCode":
                result = state["code"].get(params[0], "0x")
            elif method == "eth_getStorageAt":
                result = state["slots"].get((params[0], params[1]), "0x" + "0" * 64)
            elif method == "eth_call":
                result = word(OWNER)
            elif method == "eth_getTransactionByHash":
                result = {"blockNumber": "0x64"}
            elif method == "eth_blockNumber":
                result = "0x100000"
            else:  # eth_getLogs
                return httpx.Response(200, json={"error": {"code": -32000, "message": "range too large"}})
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})
        path, query = url.path, dict(url.params)
        if "/smart-contracts/" in path:
            address = path.rsplit("/", 1)[1]
            if address not in state["abi"]:
                return httpx.Response(404, json={})
            return httpx.Response(200, json={"is_verified": True, "abi": state["abi"][address], "name": "Fixture"})
        if "/addresses/" in path:
            return httpx.Response(200, json={"is_contract": True, "creator_address_hash": state["creator"]})
        if query.get("action") == "getLogs":
            if state["logs_fail"]:
                return httpx.Response(200, json={"status": "0", "message": "NOTOK", "result": "query timeout"})
            return httpx.Response(200, json={"result": state["logs"].get((query["address"], query["topic0"]), [])})
        if query.get("action") == "txlist":
            return httpx.Response(200, json={"result": state["txs"]})
        return httpx.Response(404, json={})

    monkeypatch.delenv("AMLPRO_ETHERSCAN_API_KEY", raising=False)
    monkeypatch.delenv("AMLPRO_BLOCKSCOUT_API_KEY", raising=False)
    monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(handler))
    base.CACHE.items.clear()
    yield state
    base.CACHE.items.clear()


def check(address=A):
    return asyncio.run(forensics("ethereum", address, get_adapter("ethereum")))


def statuses(result):
    return {row["control"]: row["status"] for row in result["controls"]}


def test_verified_abi_reports_controls_and_keeps_read_only_views_unknown(chain):
    chain["code"][A] = "0x6001"
    chain["abi"][A] = [fn("mint", "nonpayable", "address", "uint256"), fn("paused", "view"), fn("transferOwnership")]
    result = check()
    assert statuses(result) == {"mint": "found", "pause": "unknown", "blacklist": "not_found",
                                "upgrade": "not_found", "roles": "found"}
    mint = result["controls"][0]["functions"][0]
    assert mint["basis"] == "verified ABI" and mint["selector"] == "0x40c10f19" and mint["contract"] == A
    assert "does not rule" in result["controls"][2]["note"]
    assert result["owner"]["address"] == OWNER


def test_unverified_bytecode_is_weaker_and_never_reports_absent(chain):
    chain["code"][A] = "0x" + push4("pause()", "addBlackList(address)")
    result = check()
    assert statuses(result) == {"mint": "unknown", "pause": "found", "blacklist": "found",
                                "upgrade": "unknown", "roles": "unknown"}
    assert result["controls"][1]["functions"][0]["basis"] == "bytecode selector (weaker evidence)"
    assert result["implementation_abi"] is None


def test_bytecode_scan_ignores_push_data_and_bad_input():
    selector = function_selector("pause()")[2:]
    assert "0x" + selector not in scan_bytecode("0x7f63" + selector + "00" * 27)[0]
    assert scan_bytecode("0xzz") == (set(), set()) == scan_bytecode(None)


def test_proxy_uses_implementation_and_unverified_implementation_stays_unknown(chain):
    from app.intel.mev_proxy import SLOTS
    chain["code"] = {A: "0x6001f4", IMPL: "0x" + push4("mint(address,uint256)")}
    chain["slots"][(A, SLOTS["eip1967_implementation"])] = word(IMPL)
    chain["abi"][A] = [fn("upgradeTo", "nonpayable", "address")]
    result = check()
    assert statuses(result)["mint"] == "found" and statuses(result)["upgrade"] == "found"
    assert statuses(result)["pause"] == "unknown"
    assert result["proxy"]["implementation"] == IMPL
    chain["abi"][IMPL] = [fn("pause")]
    base.CACHE.items.clear()
    result = check()
    assert statuses(result)["pause"] == "found" and statuses(result)["mint"] == "not_found"
    assert result["implementation_abi"]["address"] == IMPL


def test_forwarding_fallback_and_truncated_abi_are_not_exhaustive(chain):
    chain["code"][A] = "0x6001f4"
    chain["abi"][A] = [fn("name", "view"), {"type": "fallback"}]
    assert set(statuses(check()).values()) == {"unknown"}
    chain["abi"][A] = [fn(f"f{i}") for i in range(501)]
    base.CACHE.items.clear()
    assert set(statuses(check()).values()) == {"unknown"}
    assert set(r["status"] for r in summarise_controls([], True)) == {"unknown"}
    assert len(CATEGORIES) == 5


def test_no_code_is_unknown(chain):
    result = check()
    assert result["is_contract"] is False and "unknown" in result["note"] and "controls" not in result


def test_history_decodes_events_in_order(chain):
    chain["code"][A] = "0x6001"
    log = lambda name, topics, block, data="0x": {"address": A, "topics": [TOPIC[name], *topics], "data": data,
                                                  "blockNumber": hex(block), "logIndex": "0x", "transactionHash": TX,
                                                  "timeStamp": "0x65000000"}
    chain["logs"] = {(A, TOPIC["Upgraded"]): [log("Upgraded", [word(IMPL)], 20)],
                     (A, TOPIC["OwnershipTransferred"]): [log("OwnershipTransferred", [word(OWNER), word(FUNDER)], 10)],
                     (A, TOPIC["AdminChanged"]): [log("AdminChanged", [], 30, word(OWNER) + word(FUNDER)[2:])]}
    history = check()["history"]
    assert history["state"] == "complete"
    assert [(e["event"], e["block"], e["to"]) for e in history["events"]] == [
        ("OwnershipTransferred", 10, FUNDER), ("Upgraded", 20, IMPL), ("AdminChanged", 30, FUNDER)]
    assert history["events"][0]["timestamp"].startswith("2023-")


def test_history_is_incomplete_or_unavailable_when_logs_are(chain):
    chain["code"][A] = "0x6001"
    chain["logs"][(A, TOPIC["Upgraded"])] = [{"address": A, "topics": [TOPIC["Upgraded"], "<script>"],
                                              "blockNumber": "0x1", "transactionHash": TX}]
    history = check()["history"]
    assert history["state"] == "incomplete" and history["events"] == [] and "<script>" not in json.dumps(history)
    assert "does not mean nothing changed" in history["note"]
    chain["logs_fail"] = True
    base.CACHE.items.clear()
    assert check()["history"]["state"] == "unavailable"


def test_without_an_explorer_a_narrow_node_search_is_incomplete(chain, monkeypatch):
    from app.intel import contract_forensics

    async def node_only(adapter, topic0, address=None, window=None):
        assert window < 10_000
        return [], {"source": "node", "complete": False, "window": "blocks 1\u20132", "note": None}

    monkeypatch.setattr(contract_forensics, "fetch_logs", node_only)
    chain["code"][A] = "0x6001"
    history = check()["history"]
    assert history["state"] == "incomplete" and "Only blocks 1" in history["coverage"][0]["note"]


def test_empty_log_answer_with_an_error_status_is_not_a_complete_history(chain, monkeypatch):
    original = base.TRANSPORT.handler

    def handler(request):
        if request.url.params.get("action") == "getLogs":
            return httpx.Response(200, json={"status": "0", "message": "Query timeout", "result": []})
        return original(request)

    monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(handler))
    chain["code"][A] = "0x6001"
    assert check()["history"]["state"] == "unavailable"


def test_event_from_another_contract_is_dropped():
    log = {"address": IMPL, "topics": [TOPIC["Upgraded"], word(IMPL)], "blockNumber": "0x1", "transactionHash": TX}
    assert decode_event(log, A) is None
    assert decode_event("junk", A) is None


def test_deployer_funding_found_and_unknown(chain):
    chain["code"][A] = "0x6001"
    assert check()["deployer_funding"]["status"] == "unknown"
    chain["creator"] = OWNER
    base.CACHE.items.clear()
    row = {"from": FUNDER, "to": OWNER, "value": "5", "blockNumber": "7", "hash": TX, "isError": "0"}
    chain["txs"] = [{**row, "from": "<img>"}, {**row, "isError": "1"}, {**row, "value": "0"}]
    funding = check()["deployer_funding"]
    assert funding["status"] == "unknown" and "unknown" in funding["note"] and funding["transfers"] == []
    chain["txs"] = [row]
    base.CACHE.items.clear()
    funding = check()["deployer_funding"]
    assert funding["status"] == "found" and funding["transfers"][0]["from"] == FUNDER


def test_route_serves_the_forensics_section(chain):
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)  # conftest signs the request in
    path = f"/api/v1/intel/contract/ethereum/{A}"
    chain["code"][A] = "0x6001"
    response = client.get(path + "?section=forensics")
    assert response.status_code == 200 and response.json()["controls"][0]["status"] == "unknown"
    assert client.get(path + "?section=other").status_code == 422


def test_creation_falls_back_to_etherscan_and_ignores_an_answer_about_another_contract(monkeypatch):
    import asyncio
    from app.chains.base import SourceUnavailable
    from app.chains.evm import EVMChain
    contract, other, creator, tx = "0x" + "a" * 40, "0x" + "b" * 40, "0x" + "c" * 40, "0x" + "d" * 64
    adapter, answer = EVMChain("ethereum"), {}

    async def request(method, url, params=None, **kw):
        if "etherscan" not in url:
            raise SourceUnavailable("TEST FIXTURE refused")
        assert params["action"] == "getcontractcreation"
        return answer
    monkeypatch.setattr(adapter, "request", request)
    adapter.etherscan_key = ""
    assert asyncio.run(adapter.creation_evidence(contract))["status"] == "unavailable"
    adapter.etherscan_key = "TEST-KEY"
    answer.update(result=[{"contractAddress": contract, "contractCreator": creator, "txHash": tx}])
    good = asyncio.run(adapter.creation_evidence(contract))
    assert (good["creator_address"], good["creation_transaction_hash"]) == (creator, tx) and "TEST-KEY" not in str(good)
    for bad in ([{"contractAddress": other, "contractCreator": creator, "txHash": tx}], [{"contractAddress": contract, "contractCreator": "<b>", "txHash": tx}], "Max rate limit reached", None):
        answer.update(result=bad)
        assert asyncio.run(adapter.creation_evidence(contract))["creator_address"] is None
