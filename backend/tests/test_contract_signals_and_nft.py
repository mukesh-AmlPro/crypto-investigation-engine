"""Source confidence, restriction indicators, NFT owner timeline, transaction preview. All provider data is a fixture."""
import asyncio
import json

import httpx
import pytest

from app.chains import base
from app.chains.registry import get_adapter
from app.intel.contract_forensics import forensics
from app.intel.contract_signals import restriction_indicators, source_confidence
from app.intel.nft_timeline import ERC1155, ERC721, OWNER_OF, TRANSFER, timeline

A, B, C = ("0x" + c * 40 for c in "abc")
ZERO, DEAD = "0x" + "0" * 40, "0x" + "0" * 36 + "dead"
USDT = "0xdac17f958d2ee523a2206206994597c13d831ec7"
TX = "0x" + "e" * 64
word = lambda address: "0x" + address[2:].rjust(64, "0")
ID = "0x" + format(7, "064x")


def fn(name, mutability="nonpayable"):
    return {"type": "function", "name": name, "inputs": [], "stateMutability": mutability}


def move(sender, to, block, **extra):
    return {"address": A, "topics": [TRANSFER, word(sender), word(to), ID], "blockNumber": hex(block),
            "logIndex": "0x", "transactionHash": "0x" + format(block, "064x"), "timeStamp": "0x65000000", **extra}


@pytest.fixture()
def chain(monkeypatch):
    state = {"code": {}, "abi": {}, "flags": {}, "logs": [], "owner": None, "interfaces": {ERC721}, "queries": [],
             "explorer_down": False}

    def handler(request):
        url = request.url
        if request.method == "POST":
            call = json.loads(request.content)
            method, params = call["method"], call["params"]
            if method == "eth_getCode":
                result = state["code"].get(params[0], "0x")
            elif method == "eth_getStorageAt":
                result = "0x" + "0" * 64
            elif method == "eth_call":
                data = params[0]["data"]
                if data.startswith("0x01ffc9a7"):
                    result = "0x" + str(int(data[10:18] in state["interfaces"])).rjust(64, "0")
                elif data.startswith(OWNER_OF) and state["owner"]:
                    result = word(state["owner"])
                else:
                    return httpx.Response(200, json={"error": {"code": 3, "message": "execution reverted"}})
            elif method == "eth_blockNumber":
                result = "0x100000"
            elif method == "eth_getLogs":
                state["queries"].append(params[0])
                result = state["logs"]
            else:
                result = None
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})
        path, query = url.path, dict(url.params)
        if "/smart-contracts/" in path:
            address = path.rsplit("/", 1)[1]
            if address not in state["abi"]:
                return httpx.Response(404, json={})
            return httpx.Response(200, json={"is_verified": True, "abi": state["abi"][address], **state["flags"]})
        if query.get("action") == "getLogs":
            state["queries"].append(query)
            if state["explorer_down"]:
                return httpx.Response(200, json={"status": "0", "message": "NOTOK", "result": "query timeout"})
            return httpx.Response(200, json={"result": state["logs"] if query["topic0"] == TRANSFER else []})
        if "/addresses/" in path:
            return httpx.Response(200, json={"is_contract": True})
        return httpx.Response(404, json={})

    monkeypatch.delenv("AMLPRO_ETHERSCAN_API_KEY", raising=False)
    monkeypatch.delenv("AMLPRO_BLOCKSCOUT_API_KEY", raising=False)
    monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(handler))
    base.CACHE.items.clear()
    yield state
    base.CACHE.items.clear()


def check(address=A):
    base.CACHE.items.clear()
    return asyncio.run(forensics("ethereum", address, get_adapter("ethereum")))


def nft(token="7"):
    base.CACHE.items.clear()
    return asyncio.run(timeline("ethereum", A, token, get_adapter("ethereum")))


def rows(result):
    return {r["indicator"]: r["status"] for r in result["restrictions"]["rows"]}


@pytest.mark.parametrize("flags,level", [
    ({"is_fully_verified": True}, "verified_full"), ({"is_partially_verified": False}, "verified_full"),
    ({"is_partially_verified": True, "is_fully_verified": False}, "verified_partial"), ({}, "verified_unspecified"),
    ({"is_partially_verified": "no"}, "verified_unspecified"), ({"is_changed_bytecode": True}, "bytecode_only")])
def test_source_confidence_follows_the_explorer_flags(chain, flags, level):
    chain["code"][A], chain["abi"][A], chain["flags"] = "0x6001", [fn("name", "view")], flags
    result = check()["source_confidence"]
    assert result["level"] == level and "not an audit" in result["limits"] and A in result["reasons"][0]


def test_source_confidence_is_the_weakest_part_and_unknown_without_the_implementation():
    full = {"role": "proxy", "address": A, "basis": "verified ABI", "match_flags": {"is_fully_verified": True}}
    plain = {"role": "implementation", "address": B, "basis": None, "code_read": True, "note": None}
    assert source_confidence([full, plain], True)["level"] == "bytecode_only"
    assert source_confidence([full], False)["level"] == "unknown"
    assert source_confidence([{**plain, "code_read": False}], True)["level"] == "unknown"
    assert source_confidence([], True)["level"] == "unknown"


def test_indicators_from_a_verified_abi(chain):
    chain["code"][A] = "0x6001"
    chain["abi"][A] = [fn("enableTrading"), fn("setBuyFee"), fn("removeLimits"), fn("setBots"), fn("addBlackList")]
    result = check()
    assert rows(result) == {"blacklist": "found", "pause": "not_found", "fees_limits": "found",
                            "trading_switch": "found", "transfer_rules": "found"}
    signals = result["restrictions"]
    assert signals["state"] == "found" and signals["issuer_note"] is None
    assert "not proof of a honeypot" in signals["note"] and "simulated" in signals["simulation"]
    chain["abi"][A] = [fn("transfer"), fn("feeRate", "view")]
    signals = check()["restrictions"]
    assert signals["state"] == "none_found" and "not a clearance" in signals["note"]


def test_missing_abi_is_unknown_and_selectors_still_show(chain):
    from app.chains.abi import function_selector
    chain["code"][A] = "0x6001"
    result = check()
    assert set(rows(result).values()) == {"unknown"} and result["restrictions"]["state"] == "unknown"
    chain["code"][A] = "0x" + "".join("63" + function_selector(s)[2:] for s in ("pause()", "enableTrading()"))
    result = check()
    assert rows(result) == {"blacklist": "unknown", "pause": "found", "fees_limits": "unknown",
                            "trading_switch": "found", "transfer_rules": "unknown"}


def test_issuer_listed_token_says_the_controls_are_expected(chain):
    chain["code"][USDT] = "0x6001"
    chain["abi"][USDT] = [fn("addBlackList"), fn("pause"), fn("setParams")]
    result = check(USDT)
    assert rows(result)["fees_limits"] == "found"
    assert "Tether" in result["restrictions"]["issuer_note"] and "expected" in result["restrictions"]["issuer_note"]
    other = restriction_indicators("polygon", USDT, [], [], True)
    assert other["issuer_note"] is None and other["state"] == "unknown"


def test_timeline_complete_with_mint_and_burn_named(chain):
    chain["code"][A] = "0x6001"
    chain["logs"] = [move(B, DEAD, 30), move(ZERO, C, 10), move(C, B, 20)]
    chain["owner"] = DEAD
    result = nft()
    assert result["state"] == "complete" and result["standard"] == "ERC-721"
    assert [(e["kind"], e["to"]) for e in result["events"]] == [("mint", C), ("transfer", B), ("burn", DEAD)]
    assert result["owner"]["burn"] is True
    sent = chain["queries"][-1]
    assert sent["topic3"] == ID and sent["topic0_3_opr"] == "and" and sent["address"] == A


@pytest.mark.parametrize("logs,owner,reason", [
    ([move(B, C, 20)], C, "not the mint"),
    ([move(ZERO, B, 10), move(C, A, 20)], A, "gap"),
    ([move(ZERO, B, 10)], C, "does not match"),
    ([move(ZERO, B, 10)], None, "could not be confirmed"),
    ([], B, "The token has an owner"),
    ([move(ZERO, B, 10), {**move(B, C, 20), "topics": [TRANSFER, "<img src=x>", word(C), ID]}], B, "malformed"),
    ([move(ZERO, B, 10), "junk", move(B, C, 11, address=B)], B, "malformed"),
    ([move(ZERO, B, 10, timeStamp="0x" + "f" * 40)] * 1000, B, "maximum number")])
def test_timeline_says_when_it_is_incomplete(chain, logs, owner, reason):
    chain["code"][A], chain["logs"], chain["owner"] = "0x6001", logs, owner
    result = nft()
    assert result["state"] == "incomplete" and any(reason in n for n in result["notes"])
    assert "<img" not in json.dumps(result)


def test_timeline_without_full_log_history_is_incomplete_or_unavailable(chain):
    chain["code"][A], chain["explorer_down"], chain["owner"] = "0x6001", True, B
    chain["logs"] = [move(ZERO, B, 10)]
    result = nft()
    assert result["state"] == "incomplete" and any("Only blocks" in n for n in result["notes"])
    assert chain["queries"][-1]["topics"] == [TRANSFER, None, None, ID]


def test_erc1155_has_no_single_owner_and_bad_ids_are_refused(chain):
    chain["code"][A], chain["interfaces"] = "0x6001", {ERC1155}
    result = nft()
    assert result["state"] == "not_applicable" and "no single owner" in result["notes"][0] and not result["events"]
    for bad in ("", "-1", "0x7", str(2 ** 256)):
        with pytest.raises(ValueError):
            nft(bad)


def test_routes_for_timeline_and_preview(chain, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.chains.evm import EVMChain
    from app.intel import routes
    client = TestClient(app)  # conftest signs the request in
    chain["code"][A], chain["owner"], chain["logs"] = "0x6001", B, [move(ZERO, B, 10)]
    path = f"/api/v1/intel/contract/ethereum/{A}"
    assert client.get(path + "?section=nft&token_id=7").json()["state"] == "complete"
    assert client.get(path + "?section=nft").status_code == 422
    assert client.get(path + "?section=nft&token_id=abc").status_code == 422

    async def transaction(self, tx_hash):
        return {"tx_hash": tx_hash, "from": B, "to": C, "status": "success", "source": "fixture",
                "transfers": [{"from_address": B, "to_address": C, "asset": "ETH", "amount": "1"}]}

    def screened(*args, **kwargs):
        raise AssertionError("a preview must not screen")

    monkeypatch.setattr(EVMChain, "transaction", transaction)
    monkeypatch.setattr(routes.sanctions, "screen_address", screened)
    body = client.get(f"/api/v1/intel/tx/ethereum/{TX}?preview=true").json()
    assert body["screened"] is False and body["transfer_count"] == 1
    assert "risk" not in body and "parties" not in body and "Nothing was screened" in body["note"]
