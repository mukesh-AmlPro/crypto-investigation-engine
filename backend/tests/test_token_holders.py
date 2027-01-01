"""Supply, holders, concentration and wash-trading indicators. All provider data is a fixture in Blockscout's shape."""
import asyncio
import json

import httpx
import pytest

from app.chains import base
from app.chains.registry import get_adapter
from app.intel import token_holders
from app.intel.nft_timeline import ERC721, ERC1155, TRANSFER, timeline, wash_indicators
from app.intel.token_holders import holders

A, B, C, D, E = ("0x" + c * 40 for c in "abcde")
ZERO, DEAD = "0x" + "0" * 40, "0x" + "0" * 36 + "dead"
word = lambda n: "0x" + format(n, "064x")
text = lambda s: "0x" + format(32, "064x") + format(len(s.encode()), "064x") + s.encode().hex().ljust(128, "0")


def holder(address, value, is_contract=False):
    return {"address": {"hash": address, "is_contract": is_contract}, "value": str(value)}


@pytest.fixture()
def chain(monkeypatch):
    state = {"supply": 1000, "decimals": 0, "name": "Token", "interfaces": set(), "down": False, "more": None,
             "token": {"type": "ERC-20", "holders_count": "3"}, "items": [holder(B, 500), holder(C, 300), holder(D, 200)]}

    def handler(request):
        if request.method == "POST":
            call = json.loads(request.content)
            method, params = call["method"], call["params"]
            result = None
            if method == "eth_getCode":
                result = "0x6001" if params[0] == A else "0x"
            elif method == "eth_getStorageAt":
                result = word(0)
            elif method == "eth_call":
                data = params[0]["data"]
                if data.startswith("0x01ffc9a7"):
                    result = word(int(data[10:18] in state["interfaces"]))
                elif data == "0x18160ddd" and state["supply"] is not None:
                    result = word(state["supply"])
                elif data == "0x313ce567" and state["decimals"] is not None:
                    result = word(state["decimals"])
                elif data in ("0x06fdde03", "0x95d89b41"):
                    result = text(state["name"])
                else:
                    return httpx.Response(200, json={"error": {"code": 3, "message": "execution reverted"}})
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})
        path = request.url.path
        if "/tokens/" in path:
            if state["down"]:
                return httpx.Response(403, json={"message": "forbidden"})
            if path.endswith("/holders"):
                return httpx.Response(200, json={"items": state["items"], "next_page_params": state["more"]})
            return httpx.Response(200, json=state["token"])
        return httpx.Response(404, json={})

    monkeypatch.delenv("AMLPRO_ETHERSCAN_API_KEY", raising=False)
    monkeypatch.delenv("AMLPRO_BLOCKSCOUT_API_KEY", raising=False)
    monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(handler))
    base.CACHE.items.clear()
    yield state
    base.CACHE.items.clear()


def read():
    base.CACHE.items.clear()
    return asyncio.run(holders("ethereum", A, get_adapter("ethereum")))


def test_supply_holders_and_concentration(chain):
    result = read()
    assert result["standard"] == "ERC-20" and result["state"] == "available" and result["collection"] is None
    assert result["token"]["total_supply"] == "1000" and result["holders"]["count"] == 3
    assert result["concentration"]["all"] == {"status": "available", "note": None, "top1": "50.00", "top5": "100.00",
                                              "top10": "100.00"}
    chain["more"] = {"value": "200"}  # a longer list: top 5 and 10 of three listed holders are not known
    part = read()["concentration"]["all"]
    assert part["top1"] == "50.00" and part["top5"] is None and part["top10"] is None


def test_burn_and_service_holders_are_marked_and_left_out(chain, monkeypatch):
    chain["items"] = [holder(DEAD, 500), holder(B, 250, True), holder(C, 150), holder(D, 100)]
    label = {"label": "Exchange <b>", "category": "exchange", "classification": "PUBLICLY REPORTED", "source": "fixture"}
    monkeypatch.setattr(token_holders, "labels_for", lambda *a, **k: {B: [label]})
    result = read()
    top = result["holders"]["top"]
    assert top[0]["burn"] is True and top[1]["service"] == label and top[1]["is_contract"] is True
    assert result["concentration"]["all"]["top1"] == "50.00"
    assert result["concentration"]["without_burn_and_services"]["top1"] == "60.00"  # 150 of 1000 - 500 - 250
    assert result["concentration"]["excluded_holders"] == 2


def test_unknown_is_never_a_clean_figure(chain):
    chain["supply"] = 0
    result = read()
    assert result["state"] == "unknown" and "zero" in result["concentration"]["all"]["note"]
    assert result["holders"]["top"][0]["share"] is None
    chain["supply"] = 400  # a balance above the supply
    result = read()
    assert result["concentration"]["all"]["top1"] is None and "larger than the total supply" in result["concentration"]["all"]["note"]
    chain["supply"], chain["items"] = 1000, []
    result = read()
    assert result["holders"]["status"] == "unknown" and result["state"] == "unknown"
    chain["down"] = True
    result = read()
    assert result["holders"]["status"] == "unknown" and "403" in result["holders"]["note"]
    assert result["concentration"]["all"]["top1"] is None and result["token"]["total_supply"] == "1000"
    chain["supply"] = None
    assert read()["token"]["total_supply"] is None


def test_malformed_records_hostile_names_and_huge_values(chain):
    chain["name"] = "<img src=x>\u202e" + "n" * 200
    chain["token"] = {"type": None, "holders_count": "lots"}
    chain["items"] = [holder(B, 500), holder(B, 1), {"address": "x", "value": "1"}, holder(C, "-5"), holder(C, "1.5"), None]
    result = read()
    assert len(result["token"]["name"]) == 80 and result["holders"]["count"] is None and result["holders"]["listed"] == 1
    assert "malformed" in result["holders"]["note"] and result["concentration"]["all"]["top1"] is None
    huge = 2 ** 256 - 1
    chain.update(supply=huge, decimals=18, items=[holder(B, huge - 1)], token={"type": "ERC-20"})
    result = read()
    assert result["holders"]["top"][0]["share"] == "99.99"
    assert result["token"]["total_supply"].replace(".", "") == str(huge)


def test_nft_collection_profile_and_other_standards(chain):
    chain.update(interfaces={ERC721}, decimals=None, supply=None,
                 token={"type": "ERC-721", "total_supply": "1000", "holders": "3"})
    result = read()
    assert result["standard"] == "ERC-721" and result["holders"]["top"][0]["amount"] == "500"
    assert result["token"]["supply_source"].startswith("explorer")
    assert result["collection"]["source_confidence"]["level"] == "bytecode_only"
    assert all(row["status"] == "unknown" for row in result["collection"]["controls"])
    assert "score" not in json.dumps(result).lower()
    chain["interfaces"] = {ERC1155}
    assert read()["state"] == "not_applicable"
    wallet = asyncio.run(holders("ethereum", B, get_adapter("ethereum")))
    assert wallet["state"] == "unknown" and wallet["token"] is None


def move(sender, to, block, day=None):
    return {"from": sender, "to": to, "block": block, "tx_hash": word(block),
            "timestamp": None if day is None else f"2026-01-{day:02d}T00:00:00+00:00"}


def status(result):
    return {row["indicator"]: row["status"] for row in result["rows"]}


def test_wash_indicators():
    quiet = [move(ZERO, B, 1, 1), move(B, C, 2, 2), move(C, D, 3, 3)]
    assert set(status(wash_indicators("ethereum", quiet, True)).values()) == {"not_found"}
    assert set(status(wash_indicators("ethereum", quiet, False)).values()) == {"unknown"}
    trip = [move(ZERO, B, 1, 1), move(B, C, 2, 2), move(C, B, 3, 3), move(B, C, 4, 4)]
    result = wash_indicators("ethereum", trip, True)
    assert set(status(result).values()) == {"found"} and result["received_more_than_once"] == 2
    assert all(row["ordinary_explanations"] for row in result["rows"]) and "Prices" in result["note"]
    slow = wash_indicators("ethereum", [move(B, C, 2, 1), move(C, B, 3, 20)], True)
    assert status(slow) == {"returns": "found", "repeated_pair": "not_found", "short_round_trip": "not_found"}
    untimed = wash_indicators("ethereum", [move(B, C, 2), move(C, B, 3)], True)
    assert status(untimed)["short_round_trip"] == "unknown"
    burned = [move(ZERO, B, 1, 1), move(B, DEAD, 2, 2)]
    assert set(status(wash_indicators("ethereum", burned, True)).values()) == {"not_found"}


def test_timeline_carries_indicators_and_incomplete_history_is_unknown(monkeypatch, chain):
    ID = word(7)
    log = lambda s, t, b: {"address": A, "topics": [TRANSFER, "0x" + s[2:].rjust(64, "0"), "0x" + t[2:].rjust(64, "0"), ID],
                           "blockNumber": hex(b), "logIndex": "0x", "transactionHash": word(b)}
    logs = [log(B, C, 2), log(C, D, 3)]  # no mint: earlier owners are missing

    async def fake(*args, **kwargs):
        return logs, {"source": "fixture", "window": "full history", "complete": True}

    monkeypatch.setattr("app.intel.nft_timeline.fetch_logs", fake)
    result = asyncio.run(timeline("ethereum", A, "7", get_adapter("ethereum")))
    assert result["state"] == "incomplete" and set(status(result["patterns"]).values()) == {"unknown"}
    logs.append(log(D, B, 4))
    result = asyncio.run(timeline("ethereum", A, "7", get_adapter("ethereum")))
    assert status(result["patterns"])["returns"] == "found" and result["patterns"]["contracts"] == {D: False, B: False}


def test_route(chain):
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)  # conftest signs the request in
    body = client.get(f"/api/v1/intel/contract/ethereum/{A}?section=holders")
    assert body.status_code == 200 and body.json()["concentration"]["all"]["top1"] == "50.00"
    assert client.get(f"/api/v1/intel/contract/ethereum/{A}?section=owners").status_code == 422


def test_each_refusing_source_is_named_when_no_holder_list_comes(chain, monkeypatch):
    """Production 2026-12-31: the public Blockscout server refused the server with 403, and only its reason was shown."""
    monkeypatch.setenv("AMLPRO_BLOCKSCOUT_API_KEY", "test-only-key")
    inner = base.TRANSPORT

    def handler(request):
        if "/tokens/" in request.url.path:
            if request.url.host == "api.blockscout.com":
                return httpx.Response(402, json={"error": "payment required"})
            return httpx.Response(403, json={"message": "forbidden"})
        return inner.handle_request(request)
    monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(handler))
    note = read()["holders"]["note"]
    assert "Blockscout PRO API:" in note and "Blockscout:" in note and "403" in note
    assert "test-only-key" not in note
