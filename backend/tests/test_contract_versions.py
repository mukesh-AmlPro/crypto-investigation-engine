"""S4.9: which contract code a transaction ran against, and whether it is the same now. TEST FIXTURE data only."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains.abi import keccak256
from app.chains.base import NotFound, SourceUnavailable
from app.db import connect
from app.intel import contract_versions as cv
from app.intel.mev_proxy import SLOTS
from app.main import app

run = asyncio.run
H = "0x" + "77" * 32
SENDER, PROXY, IMPL_OLD, IMPL_NEW, TOKEN, CLONE, BEACON, EOA, MADE = ("0x" + c * 20 for c in ("a1", "b2", "c3", "c4", "d5", "e6", "f7", "08", "09"))
BLOCK = 1_000
CODE_A, CODE_B, CODE_C = "0x6001600055", "0x6002600055", "0x6003600055"
CLONE_CODE = "0x363d3d373d3d3d363d73" + IMPL_OLD[2:] + "5af43d82803e903d91602b57fd5bf3"
word = lambda a: "0x" + a[2:].rjust(64, "0")


class Node:
    """Code and storage per address as functions of the block (``latest`` is block 2,000)."""

    def __init__(self, codes, slots=None, logs=(), refuse_before=None, status="0x1", calls=None):
        self.codes, self.slots, self.logs, self.refuse_before, self.status, self.calls = codes, slots or {}, list(logs), refuse_before, status, calls or {}
        self.asked = []

    def source_name(self):
        return "TEST FIXTURE node"

    def _at(self, tag):
        number = 2_000 if tag == "latest" else int(tag, 16)
        if self.refuse_before is not None and number < self.refuse_before:
            raise SourceUnavailable("TEST FIXTURE: missing trie node abc (path )")
        return number

    async def rpc(self, method, params, cache=True):
        self.asked.append(method)
        if method == "eth_getTransactionByHash":
            return {"hash": H, "from": SENDER, "to": PROXY, "blockNumber": hex(BLOCK)}
        if method == "eth_getTransactionReceipt":
            return {"transactionHash": H, "blockNumber": hex(BLOCK), "status": self.status, "contractAddress": None, "logs": self.logs}
        if method == "eth_getCode":
            got = self.codes.get(params[0].lower(), "0x")
            return got(self._at(params[1])) if callable(got) else (self._at(params[1]) and got)
        if method == "eth_getStorageAt":
            got = self.slots.get((params[0].lower(), params[1]))
            value = got(self._at(params[2])) if callable(got) else got
            return word(value) if value else "0x" + "0" * 64
        if method == "eth_call":
            got = self.calls.get((params[0]["to"].lower(), params[0]["data"]))
            return word(got(self._at(params[1]))) if got else "0x"
        raise AssertionError(method)


def proxy_node(**k):
    """A proxy upgraded at block 1,500 from IMPL_OLD to IMPL_NEW; a token whose code never changed."""
    impl = lambda b: IMPL_OLD if b < 1_500 else IMPL_NEW
    log = lambda address, topic: {"address": address, "topics": [topic], "data": "0x"}
    transfer = "0x" + keccak256(b"Transfer(address,address,uint256)").hex()
    return Node({PROXY: CODE_A, IMPL_OLD: CODE_B, IMPL_NEW: CODE_C, TOKEN: CODE_C}, {(PROXY, SLOTS["eip1967_implementation"]): impl},
                logs=k.pop("logs", [log(TOKEN, transfer), log(PROXY, transfer)]), **k)


def versions(node):
    return run(cv.contract_versions("ethereum", H, adapter=node))


def test_an_upgrade_after_the_transaction_is_shown_with_both_implementations():
    d = versions(proxy_node())
    rows = {r["address"]: r for r in d["contracts"]}
    p = rows[PROXY]
    assert d["block"] == BLOCK and d["read_at_block"] == BLOCK - 1 and d["status"] == "succeeded"
    assert p["roles"] == ["called", "emitted events"] and p["before_block"]["kind"] == "EIP-1967 proxy"
    assert (p["before_block"]["implementation"], p["latest"]["implementation"]) == (IMPL_OLD, IMPL_NEW)
    assert p["before_block"]["implementation_code_hash"] == "0x" + keccak256(bytes.fromhex(CODE_B[2:])).hex() != p["latest"]["implementation_code_hash"]
    assert p["same_now"] is False and f"to {IMPL_OLD} then and to {IMPL_NEW} now" in p["changes"][0]
    t = rows[TOKEN]
    assert t["same_now"] is True and t["changes"] == [] and t["before_block"]["kind"] == "contract" and t["roles"] == ["emitted events"]
    assert d["summary"] == {"same": 1, "changed": 1, "unknown": 0, "changed_in_transaction": []}


def test_an_upgrade_inside_the_transaction_is_named():
    upgraded = {"address": PROXY, "topics": [cv.UPGRADED, word(IMPL_NEW)], "data": "0x"}
    d = versions(proxy_node(logs=[upgraded]))
    assert d["summary"]["changed_in_transaction"] == [PROXY] and "changed while it ran" in d["contracts"][0]["changes"][0]


def test_a_node_without_old_state_gives_not_read_and_never_same():
    d = versions(proxy_node(refuse_before=1_500))
    for r in d["contracts"]:
        assert r["before_block"] == {"state": "not read", "reason": "the node keeps no state for that block (it is not an archive node)"}
        assert r["latest"]["state"] == "read" and r["same_now"] is None and "Not compared" in r["changes"][-1]
    assert d["summary"]["unknown"] == 2 and d["summary"]["same"] == 0


def test_clones_beacons_delegations_new_and_removed_code():
    delegated = "0xef0100" + IMPL_OLD[2:]
    node = Node({PROXY: CLONE_CODE, IMPL_OLD: CODE_B, CLONE: lambda b: CODE_A if b < 1_500 else "0x", BEACON: CODE_C, TOKEN: CODE_A,
                 EOA: lambda b: delegated if b >= 1_200 else "0x", MADE: lambda b: CODE_A if b >= BLOCK else "0x"},
                {(TOKEN, SLOTS["eip1967_beacon"]): BEACON}, calls={(BEACON, cv.SEL_IMPLEMENTATION): lambda b: IMPL_OLD},
                logs=[{"address": a, "topics": ["0x" + "00" * 32]} for a in (CLONE, TOKEN, EOA, MADE)])
    rows = {r["address"]: r for r in versions(node)["contracts"]}
    assert rows[PROXY]["before_block"]["kind"] == "EIP-1167 clone" and rows[PROXY]["before_block"]["implementation"] == IMPL_OLD and rows[PROXY]["same_now"] is True
    assert rows[TOKEN]["before_block"]["kind"] == "EIP-1967 beacon proxy" and rows[TOKEN]["before_block"]["beacon"] == BEACON and rows[TOKEN]["latest"]["implementation"] == IMPL_OLD
    assert rows[CLONE]["same_now"] is False and "removed since" in rows[CLONE]["changes"][0] and rows[CLONE]["latest"]["kind"] == "no code"
    assert rows[EOA]["before_block"]["kind"] == "no code" and rows[EOA]["latest"]["kind"] == "EIP-7702 delegated account" and "no code here before this block" in rows[EOA]["changes"][0]
    assert rows[MADE]["same_now"] is False and rows[MADE]["latest"]["code_hash"]


def test_the_list_is_bounded_and_unknown_or_pending_transactions_stop():
    many = ["0x" + f"{i:040x}" for i in range(1, 15)]
    d = versions(Node({a: CODE_A for a in many}, logs=[{"address": a, "topics": []} for a in many]))
    assert len(d["contracts"]) == cv.MAX_CONTRACTS and d["contracts_found"] == 15 and len(d["not_checked"]) == 15 - cv.MAX_CONTRACTS

    class Unknown(Node):
        async def rpc(self, method, params, cache=True):
            return None if method.startswith("eth_getTransaction") else await super().rpc(method, params, cache)
    with pytest.raises(NotFound):
        versions(Unknown({}))

    class Pending(Node):
        async def rpc(self, method, params, cache=True):
            return {"hash": H, "blockNumber": None} if method == "eth_getTransactionByHash" else None if method == "eth_getTransactionReceipt" else await super().rpc(method, params, cache)
    with pytest.raises(NotFound, match="not in a block"):
        versions(Pending({}))

    class Other(Node):
        async def rpc(self, method, params, cache=True):
            got = await super().rpc(method, params, cache)
            return {**got, "hash": "0x" + "11" * 32} if method == "eth_getTransactionByHash" else got
    with pytest.raises(SourceUnavailable):
        versions(Other({}))


def test_malformed_code_is_not_read_and_failed_transactions_are_named():
    d = versions(Node({PROXY: "0xzz"}, status="0x0"))
    assert d["status"] == "failed" and d["contracts"][0]["before_block"]["state"] == "not read" and d["contracts"][0]["same_now"] is None


def test_route_needs_sign_in_counts_a_search_and_is_audited(monkeypatch):
    client = TestClient(app)
    url = f"/api/v1/intel/execution/ethereum/{H}/contract-versions"
    app.dependency_overrides.clear()
    assert client.get(url).status_code == 401
    app.dependency_overrides[get_current_user] = lambda: {"id": "inv-cv", "role": "investigator", "tenant_id": "default", "username": "inv-cv"}
    seen = []

    async def metered(user, work):
        seen.append(user["id"])
        return await work()
    monkeypatch.setattr("app.intel.governance._metered", metered)
    monkeypatch.setattr(cv.smart_account, "_adapter", lambda network: proxy_node())
    try:
        assert client.get(f"/api/v1/intel/execution/ethereum/0x12/contract-versions").status_code == 422
        r = client.get(url)
        assert r.status_code == 200 and r.json()["summary"]["changed"] == 1 and seen == ["inv-cv"]
        with connect() as db:
            assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='transaction.contract_versions'").fetchone()[0] >= 1
    finally:
        app.dependency_overrides.clear()
