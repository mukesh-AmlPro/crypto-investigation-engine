"""Approval investigation (section 19). All logs and transactions are TEST FIXTURE data in the
documented Etherscan/Blockscout `getLogs` and JSON-RPC formats."""
import pytest
from fastapi.testclient import TestClient

from app.chains.base import SourceUnavailable, transfer
from app.chains.evm import EVMChain
from app.intel import approvals
from app.main import app
from app.db import connect

VICTIM = "0x1111111111111111111111111111111111111111"
SPENDER = "0x2222222222222222222222222222222222222222"
SPENDER2 = "0x3333333333333333333333333333333333333333"
TOKEN = "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
TOKEN2 = "0xbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
NFT = "0xcccccccccccccccccccccccccccccccccccccccc"
THIEF = "0x9999999999999999999999999999999999999999"
T = approvals._topic_addr
MAX = "0x" + "f" * 64


def word(n):
    return hex(n)[2:].rjust(64, "0")


def log(emitter, topics, data="0x", block=100, tx="0xa1"):
    return {"address": emitter, "topics": topics, "data": data, "blockNumber": hex(block), "timeStamp": hex(1767225600 + block),
            "transactionHash": tx, "logIndex": "0x0"}


LOGS = {
    approvals.TOPIC_APPROVAL: [
        log(TOKEN, [approvals.TOPIC_APPROVAL, T(VICTIM), T(SPENDER)], MAX, 100, "0xapprove"),
        log(TOKEN2, [approvals.TOPIC_APPROVAL, T(VICTIM), T(SPENDER2)], "0x" + word(1000 * 10 ** 6), 110, "0xapprove2"),
        log(TOKEN2, [approvals.TOPIC_APPROVAL, T(VICTIM), T(SPENDER2)], "0x" + word(0), 120, "0xrevoke2"),
        log(NFT, [approvals.TOPIC_APPROVAL, T(VICTIM), T(SPENDER), "0x" + word(7)], "0x", 130, "0xnft1"),
    ],
    approvals.TOPIC_APPROVAL_FOR_ALL: [log(NFT, [approvals.TOPIC_APPROVAL_FOR_ALL, T(VICTIM), T(SPENDER2)], "0x" + word(1), 140, "0xall")],
    approvals.TOPIC_PERMIT2_APPROVAL: [
        log(approvals.PERMIT2, [approvals.TOPIC_PERMIT2_APPROVAL, T(VICTIM), T(TOKEN2), T(SPENDER)], "0x" + word(2 ** 160 - 1) + word(1800000000), 150, "0xp2"),
        log("0x" + "d" * 40, [approvals.TOPIC_PERMIT2_APPROVAL, T(VICTIM), T(TOKEN2), T(SPENDER)], "0x" + word(5) + word(0), 151, "0xfake-p2"),
    ],
    approvals.TOPIC_PERMIT2_PERMIT: [],
}


class Fake(EVMChain):
    explorer_up = True

    def __init__(self, network_id="ethereum"):
        super().__init__(network_id)

    async def request(self, method, url, params=None, json=None, headers=None, cache=True, not_found_ok=False, source=None):
        if not Fake.explorer_up:
            raise SourceUnavailable("TEST FIXTURE explorer down")
        assert params["topic1"] == T(VICTIM) and params["topic0_1_opr"] == "and"
        return {"status": "1", "message": "OK", "result": LOGS[params["topic0"]]}

    async def rpc(self, method, params, cache=True):
        if method == "eth_blockNumber":
            return hex(1_000_000)
        if method == "eth_getLogs":
            return LOGS[params[0]["topics"][0]][:1] if params[0]["topics"][0] == approvals.TOPIC_APPROVAL else []
        if method == "eth_call" and params[0]["data"].startswith("0xdd62ed3e"):
            return MAX if params[0]["to"] == TOKEN else "0x" + word(0)
        raise AssertionError(method)

    async def _token_meta(self, contract):
        return ("USDT", 6) if contract in (TOKEN, TOKEN2) else (None, None)

    async def history(self, address, limit=50, cursor=None):
        items = [transfer("ethereum", "0xdrain", from_address=VICTIM, to_address=THIEF, amount="500", asset="USDT", kind="token",
                          contract=TOKEN, block=200, timestamp="2026-01-02T00:00:00+00:00", source="TEST FIXTURE", address=VICTIM),
                 transfer("ethereum", "0xown", from_address=VICTIM, to_address=THIEF, amount="1", asset="USDT", kind="token",
                          contract=TOKEN, block=210, timestamp="2026-01-03T00:00:00+00:00", source="TEST FIXTURE", address=VICTIM)]
        return self.history_result(address, items, complete=True)

    async def transaction(self, tx_hash):
        sender = SPENDER if tx_hash == "0xdrain" else VICTIM
        return self.tx_result(tx_hash, extra={"from": sender, "to": TOKEN})


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    Fake.explorer_up = True
    monkeypatch.setattr(approvals, "EVMChain", Fake)


def get(network="ethereum", address=VICTIM):
    return TestClient(app).get(f"/api/v1/intel/approvals/{network}/{address}")


def test_approval_states_types_and_current_allowance():
    r = get()
    assert r.status_code == 200, r.text
    d = r.json()
    a = {(x["type"], x["token"], x["spender"]): x for x in d["approvals"]}
    main = a[("ERC-20 allowance", TOKEN, SPENDER)]
    assert main["unlimited"] and main["approved_amount"] == "unlimited" and main["state_from_events"] == "active"
    assert main["current_allowance"] == "unlimited" and main["current_allowance_checked"]
    revoked = a[("ERC-20 allowance", TOKEN2, SPENDER2)]
    assert revoked["state_from_events"] == "revoked" and revoked["history"] == ["0xapprove2", "0xrevoke2"]
    assert a[("NFT collection operator (ApprovalForAll)", NFT, SPENDER2)]["state_from_events"] == "active"
    assert ("NFT single-token approval", NFT, SPENDER) in a
    p2 = a[("Permit2 allowance", TOKEN2, SPENDER)]
    assert p2["unlimited"] and p2["permit2_expiration"] == 1800000000
    assert all(x["last_change_tx"] != "0xfake-p2" for x in d["approvals"])  # Permit2 events from other contracts ignored
    assert d["summary"]["unlimited_active"] == 3 and d["summary"]["revoked"] == 1
    assert "does not prove" in d["statement"]
    with connect() as db:
        usage = db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1'"
        ).fetchone()
    assert (usage["metric"], usage["status"]) == ("wallet_searches", "consumed")


def test_transfer_by_spender_is_linked_to_approval_but_own_transfer_is_not():
    flows = get().json()["spent_via_approval"]
    assert len(flows) == 1
    f = flows[0]
    assert (f["approval_tx"], f["spender"], f["transfer_tx"], f["destination"]) == ("0xapprove", SPENDER, "0xdrain", THIEF)


def test_rpc_fallback_is_disclosed_as_partial():
    Fake.explorer_up = False
    d = get().json()
    erc20 = next(c for c in d["coverage"]["events"] if c["event"] == "erc20")
    assert erc20["complete"] is False and "last 50,000 blocks" in erc20["note"] and "AMLPRO_ETHERSCAN_API_KEY" in erc20["note"]
    assert len(d["approvals"]) == 1


def test_non_evm_and_invalid_address():
    assert get("bitcoin", "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq").status_code == 422
    assert get("ethereum", "0x123").status_code == 422
    from app.entitlements import ensure_schema
    with connect() as db:
        ensure_schema(db)
        assert db.execute("SELECT COUNT(*) FROM search_usage WHERE user_id='admin-1'").fetchone()[0] == 0


def test_approval_provider_failure_releases_wallet_quota(monkeypatch):
    from app.chains.base import ChainError

    async def fail_investigation(*args, **kwargs):
        raise ChainError("TEST FIXTURE provider outage")

    monkeypatch.setattr(approvals, "investigate", fail_investigation)
    response = get()
    assert response.status_code == 502
    with connect() as db:
        usage = db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1'"
        ).fetchone()
    assert (usage["metric"], usage["status"]) == ("wallet_searches", "released")


def test_permit2_on_zksync_has_its_own_address_and_only_there():
    native = "0x0000000000225e31d15943971f47ad3022f714fa"
    assert native in approvals.permit2_contracts("zksync-era") and approvals.PERMIT2 in approvals.permit2_contracts("zksync-era")
    assert approvals.permit2_contracts("ethereum") == {approvals.PERMIT2}


def test_a_node_that_refuses_a_wide_block_range_is_asked_again_for_a_narrow_one(monkeypatch):
    import asyncio
    ranges = []

    class Narrow(Fake):
        async def rpc(self, method, params, cache=True):
            if method == "eth_getLogs":
                width = int(params[0]["toBlock"], 16) - int(params[0]["fromBlock"], 16)
                ranges.append(width)
                if width > 10_000:
                    raise SourceUnavailable("TEST FIXTURE block range too large")
            return await super().rpc(method, params, cache)
    monkeypatch.setattr(Fake, "explorer_up", False)
    logs, coverage = asyncio.run(approvals.fetch_logs(Narrow(), approvals.TOPIC_APPROVAL, VICTIM))
    assert len(logs) == 1 and ranges == [50_000, 9_999] and coverage["complete"] is False and "9,999" in coverage["note"]
