"""S4.13 smart accounts: EIP-7702 delegation and authorizations, ERC-4337 roles, delegation alerts.
TEST FIXTURE chain reads; the test keys are throwaway numbers and nothing is broadcast."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.chains import secp256k1 as ec
from app.chains.abi import function_selector
from app.chains.base import ChainError
from app.intel import smart_account as sa
from app.intel import watch_targets as wt
from app.main import app
from test_monitoring import INV, alerts, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401

WALLET = "0x742d35cc6634c0532925a3b844bc454e4438f44e"
TARGET = "0x" + "ab" * 20
OTHER = "0x" + "cd" * 20
HASH = "0x" + "12" * 32
ENTRY7 = "0x0000000071727de22e5e9d8baf0edac6f37da032"


def code_of(delegate):
    return "0xef0100" + delegate[2:]


def sign(key, chain_id, delegate, nonce, k=123456789):
    digest = sa.authorization_digest(chain_id, delegate, nonce)
    x, y = ec.multiply(k, ec.G)
    r = x % ec.N
    s = pow(k, -1, ec.N) * (int.from_bytes(digest, "big") + r * key) % ec.N
    parity = y & 1
    if s > ec.N // 2:
        s, parity = ec.N - s, parity ^ 1
    return {"chainId": hex(chain_id), "address": delegate, "nonce": hex(nonce), "yParity": hex(parity),
            "r": hex(r), "s": hex(s)}


SIGNER = ec.address_of(ec.multiply(1, ec.G))


class Node:
    chain_id = 1
    blockscout_key = ""

    def __init__(self, tx=None, receipt=None, codes=None, counts=None, block_txs=(), explorer=None):
        self.tx, self.receipt, self.codes, self.counts = tx, receipt, codes or {}, counts or {}
        self.block_txs, self.explorer = list(block_txs), explorer

    async def rpc(self, method, params, cache=True):
        if method == "eth_getTransactionByHash":
            return self.tx
        if method == "eth_getTransactionReceipt":
            return self.receipt
        if method == "eth_getBlockByNumber":
            return {"transactions": [self.tx, *self.block_txs]}
        if method == "eth_getCode":
            value = self.codes.get((params[0], params[1]), self.codes.get(params[0], "0x"))
        else:
            value = self.counts.get(params[1], "0x0")
        if isinstance(value, Exception):
            raise value
        return value

    def source_name(self):
        return "TEST FIXTURE node"

    def history_candidates(self):
        return [("blockscout", "https://explorer.invalid/api/v2")] if self.explorer is not None else []

    async def request(self, *args, **kwargs):
        return self.explorer


def test_recovery_matches_the_eip155_example_and_the_address_of_key_one():
    digest = bytes.fromhex("daf5a779ae972f972197303d7b574746c7ef83eadac0f2791ad23db92e4c8e53")
    r = 18515461264373351373200002665853028612451056578545711640558177340181847433846
    s = 46948507304638947509940763649030358759909902576025900602547168820602576006531
    assert ec.recover_address(digest, 0, r, s) == "0x9d8a62f656a8d1615c1294fd71e9cfb3e4855a4f"
    assert ec.recover_address(digest, 1, r, s) != "0x9d8a62f656a8d1615c1294fd71e9cfb3e4855a4f"
    assert ec.recover_address(digest, 0, 0, s) is None
    assert ec.recover_address(digest, 0, 5, s) is None  # 5 is not the x of a point on the curve
    assert SIGNER == "0x7e5f4552091a69125d5dfcb7b8c2659029395bdf"


def test_authorizations_valid_wrong_chain_malformed_and_high_s():
    good = sign(1, 1, TARGET, 7)
    assert sa.read_authorization(good)["authority"] == SIGNER
    high = {**good, "s": hex(ec.N - int(good["s"], 16)), "yParity": hex(int(good["yParity"], 16) ^ 1)}
    assert sa.read_authorization(high)["problem"] == "invalid signature"
    for bad in (None, {}, {**good, "address": "<script>"}, {**good, "nonce": "0x" + "f" * 17}, {**good, "r": 5}):
        assert sa.read_authorization(bad)["problem"] == "malformed authorization"
    wrong = sign(1, 10, TARGET, 0)
    tx = {"type": "0x4", "hash": HASH, "blockNumber": "0x10", "authorizationList": [wrong, high, {}]}
    got = asyncio.run(sa.authorizations(Node(tx=tx), tx))["items"]
    assert [a["effect"] for a in got] == ["skipped"] * 3
    assert "chain 10" in got[0]["basis"] and got[0]["authority"] == SIGNER


def test_took_effect_only_when_the_chain_shows_it():
    auth = sign(1, 1, TARGET, 0)
    tx = {"type": "0x4", "hash": HASH, "blockNumber": "0x10", "from": OTHER, "authorizationList": [auth]}
    counts = {"0xf": "0x0", "0x10": "0x1"}
    changed = {(SIGNER, "0xf"): "0x", (SIGNER, "0x10"): code_of(TARGET)}

    def effect(**kw):
        node = Node(tx=tx, **{"codes": changed, "counts": counts, **kw})
        return asyncio.run(sa.authorizations(node, tx))["items"][0]["effect"]

    assert effect() == "took effect"
    assert effect(counts={"0xf": "0x1", "0x10": "0x1"}) == "skipped"       # nonce already used
    assert effect(counts={"0xf": "0x0", "0x10": "0x0"}) == "skipped"       # nonce never reached
    assert effect(codes={SIGNER: code_of(TARGET)}) == "not confirmed"      # no change to see
    assert effect(codes={SIGNER: ChainError("old state")}) == "not confirmed"
    twin = {"hash": "0x" + "34" * 32, "authorizationList": [sign(1, 1, TARGET, 1)]}
    assert effect(block_txs=[twin]) == "not confirmed"                     # another transaction could have done it


def test_delegated_cleared_not_delegated_unreadable_and_hostile_label():
    def read(code):
        return asyncio.run(sa.delegation("ethereum", WALLET, adapter=Node(codes={WALLET: code})))
    assert read("0x")["state"] == "none"
    assert read(ChainError("down"))["state"] == "unknown"
    assert read("<b>")["state"] == "unknown" and read(None)["state"] == "unknown"
    assert read("0x6001600101")["state"] == "contract"
    got = read(code_of(TARGET))
    assert got["state"] == "delegated" and got["delegate"] == TARGET and got["warning"] == []
    from app.db import connect
    from app.intel.labels import add_label
    with connect() as db:
        add_label(db, network="ethereum", address=TARGET, label="<img src=x> drainer", category="drainer",
                  classification="PUBLICLY REPORTED", source="TEST FIXTURE")
    assert "drainer" in read(code_of(TARGET))["warning"][0]


def userop_log(emitter, paymaster):
    word = lambda v: "0x" + v[2:].rjust(64, "0")
    return {"address": emitter, "logIndex": "0x0", "topics": [sa.USER_OP_TOPIC, HASH, word(WALLET), word(paymaster)],
            "data": "0x" + "".join(f"{v:064x}" for v in (1, 1, 21000, 21000))}


def test_user_operation_roles_with_and_without_paymaster_and_unknown_entry_point():
    selector = function_selector("handleOps((address,uint256,bytes,bytes,bytes32,uint256,bytes32,bytes,bytes)[],address)")
    assert selector == "0x765e827f"
    data = selector + f"{64:064x}" + OTHER[2:].rjust(64, "0")
    tx = {"from": TARGET, "to": ENTRY7, "input": data}

    def ops(emitter=ENTRY7, paymaster="0x" + "0" * 40, code="0x6001", tx=tx):
        node = Node(codes={emitter: code})
        return asyncio.run(sa.user_operations(node, tx, {"logs": [userop_log(emitter, paymaster)]}))[0]

    plain = ops()
    assert (plain["account"], plain["bundler"], plain["paymaster"], plain["beneficiary"]) == (WALLET, TARGET, None, OTHER)
    assert plain["verified"] and plain["entry_point_version"] == "v0.7"
    assert ops(paymaster=OTHER)["paymaster"] == OTHER
    unknown = ops(emitter=TARGET, tx={**tx, "to": TARGET})
    assert not unknown["verified"] and unknown["beneficiary"] is None
    assert not ops(code="0x")["verified"] and not ops(code=ChainError("down"))["verified"]
    assert ops(tx={**tx, "to": OTHER})["beneficiary"] is None  # handleOps reached through another contract


def test_history_lists_only_what_was_read_and_says_when_it_is_not_available():
    tx = {"hash": HASH, "blockNumber": "0x10", "authorizationList": [sign(1, 1, TARGET, 0), sign(2, 1, OTHER, 0)]}
    node = Node(tx=tx, explorer={"items": [{"hash": HASH, "type": 4}, {"hash": "0x" + "9" * 64, "type": 2}]})
    got = asyncio.run(sa.history("ethereum", SIGNER, adapter=node))
    assert got["available"] and [i["delegate"] for i in got["items"]] == [TARGET] and "Not a complete" in got["note"]
    assert not asyncio.run(sa.history("ethereum", SIGNER, adapter=Node()))["available"]
    assert not asyncio.run(sa.history("ethereum", SIGNER, adapter=Node(explorer={"items": [{"hash": HASH}]})))["available"]


def test_routes_need_a_session_and_reject_bad_input():
    client = TestClient(app)
    app.dependency_overrides.clear()
    assert client.get(f"/api/v1/intel/smart-account/ethereum/address/{WALLET}/delegation").status_code == 401
    as_user(INV)
    assert client.get(f"/api/v1/intel/smart-account/bitcoin/address/{WALLET}/delegation").status_code == 422
    assert client.get(f"/api/v1/intel/smart-account/ethereum/tx/{'z' * 66}").status_code == 422


def test_delegation_alerts_once_per_change_after_a_silent_baseline(monkeypatch):
    as_user(INV)
    client = TestClient(app)
    r = client.post("/api/v1/workspace/watchlist", json={"network": "ethereum", "address": WALLET, "kind": "watch"})
    wid = r.json()["id"]
    assert client.put(f"/api/v1/monitoring/watches/{wid}/targets", json={"delegation": True}).status_code == 200
    reads = iter(["0x", "0x", code_of(TARGET), code_of(TARGET), ChainError("down"), code_of(OTHER), "0x"])

    async def fake(self, method, params, cache=True):
        assert method == "eth_getCode"
        value = next(reads)
        if isinstance(value, Exception):
            raise value
        return value
    monkeypatch.setattr(sa.EVMChain, "rpc", fake)
    raised = [asyncio.run(wt.check_targets(wid, force=True)) for _ in range(7)]
    assert raised == [0, 0, 1, 0, 0, 1, 1]
    got = [a for a in alerts(client) if a["alert_type"] == "delegation_changed"]
    assert sorted(a["title"] for a in got) == ["Delegation changed", "Delegation cleared", "Wallet delegated to a contract"]
