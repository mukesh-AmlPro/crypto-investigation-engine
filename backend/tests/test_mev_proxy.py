import asyncio

import pytest

from app.intel import mev_proxy as m

IMPL = "0x" + "11" * 20
ADMIN = "0x" + "22" * 20
PROXY = "0x" + "aa" * 20


def word(addr):
    return "0x" + "0" * 24 + addr[2:]


class FakeRPC:
    def __init__(self, code="0x6080", storage=None, calls=None, receipts=None, block=None):
        self.code, self.storage, self.calls = code, storage or {}, calls or {}
        self.receipts, self.block = receipts or {}, block

    async def rpc(self, method, params, cache=True):
        if method == "eth_getCode":
            return self.code
        if method == "eth_getStorageAt":
            return self.storage.get(params[1], "0x" + "0" * 64)
        if method == "eth_call":
            return self.calls.get((params[0]["to"], params[0]["data"]), "0x")
        if method == "eth_getTransactionReceipt":
            return self.receipts.get(params[0])
        if method == "eth_getBlockByNumber":
            return self.block

    def source_name(self):
        return "fake rpc"


def run(coro):
    return asyncio.run(coro)


def test_eip1967_transparent_proxy_with_admin():
    rpc = FakeRPC(storage={m.SLOTS["eip1967_implementation"]: word(IMPL), m.SLOTS["eip1967_admin"]: word(ADMIN)})
    r = run(m.detect_proxy("ethereum", PROXY, rpc))
    assert r["is_proxy"] and r["proxy_type"] == "EIP-1967 transparent proxy"
    assert r["implementation"] == IMPL and r["admin"] == ADMIN


def test_beacon_proxy_reads_implementation_from_beacon():
    beacon = "0x" + "33" * 20
    rpc = FakeRPC(storage={m.SLOTS["eip1967_beacon"]: word(beacon)}, calls={(beacon, m.SEL_IMPLEMENTATION): word(IMPL)})
    r = run(m.detect_proxy("ethereum", PROXY, rpc))
    assert r["proxy_type"] == "EIP-1967 beacon proxy" and r["beacon"] == beacon and r["implementation"] == IMPL


def test_minimal_proxy_clone_and_plain_contract_and_eoa():
    clone = "0x" + m.EIP1167_PREFIX + IMPL[2:] + m.EIP1167_SUFFIX
    assert run(m.detect_proxy("ethereum", PROXY, FakeRPC(code=clone)))["implementation"] == IMPL
    plain = run(m.detect_proxy("ethereum", PROXY, FakeRPC(code="0x6080" + "00" * 2000)))
    assert plain["is_contract"] and not plain["is_proxy"]
    eoa = run(m.detect_proxy("ethereum", PROXY, FakeRPC(code="0x")))
    assert not eoa["is_contract"] and not eoa["is_proxy"]


def test_safe_proxy_needs_mastercopy_confirmation():
    rpc = FakeRPC(storage={"0x0": word(IMPL)}, calls={(PROXY, m.SEL_MASTER_COPY): word(IMPL)})
    assert run(m.detect_proxy("ethereum", PROXY, rpc))["proxy_type"] == "Safe (Gnosis Safe) proxy"
    unconfirmed = FakeRPC(storage={"0x0": word(IMPL)})
    assert not run(m.detect_proxy("ethereum", PROXY, unconfirmed))["is_proxy"]


def test_rejects_non_evm_and_bad_input():
    with pytest.raises(m.NotSupported):
        run(m.detect_proxy("bitcoin", PROXY, FakeRPC()))
    with pytest.raises(ValueError):
        run(m.detect_proxy("ethereum", "0x12", FakeRPC()))


POOL = "0x" + "bb" * 20
BOT, VICTIM = "0x" + "cc" * 20, "0x" + "dd" * 20


def v2_swap(pool, zero_to_one, recipient):
    a0in, a1in = (5, 0) if zero_to_one else (0, 5)
    data = "0x" + "".join(format(v, "064x") for v in (a0in, a1in, 0 if zero_to_one else 4, 4 if zero_to_one else 0))
    return {"address": pool, "topics": [m.SWAP_V2, "0x" + "0" * 64, "0x" + "0" * 24 + recipient[2:]], "data": data}


def h(n):
    return "0x" + format(n, "064x")


def sandwich_chain(back_direction_zero_to_one=False, back_sender=BOT):
    receipts = {
        h(1): {"from": BOT, "logs": [v2_swap(POOL, True, BOT)]},
        h(2): {"from": VICTIM, "logs": [v2_swap(POOL, True, VICTIM)], "blockNumber": "0x10", "transactionIndex": "0x1"},
        h(3): {"from": back_sender, "logs": [v2_swap(POOL, back_direction_zero_to_one, BOT if back_sender == BOT else back_sender)]},
    }
    return FakeRPC(receipts=receipts, block={"transactions": [h(1), h(2), h(3)]})


def test_sandwich_pattern_found():
    r = run(m.detect_sandwich("ethereum", h(2), sandwich_chain()))
    assert r["verdict"] == "SANDWICH PATTERN"
    c = r["candidates"][0]
    assert c["front_run"] == h(1) and c["back_run"] == h(3) and c["pool"] == POOL and c["attacker_sender"] == BOT


def test_no_pattern_when_back_run_goes_same_way_or_other_party():
    assert run(m.detect_sandwich("ethereum", h(2), sandwich_chain(back_direction_zero_to_one=True)))["verdict"] == "NO PATTERN FOUND"
    other = "0x" + "ee" * 20
    assert run(m.detect_sandwich("ethereum", h(2), sandwich_chain(back_sender=other)))["verdict"] == "NO PATTERN FOUND"


def test_no_swap_transaction():
    rpc = FakeRPC(receipts={h(2): {"from": VICTIM, "logs": [], "blockNumber": "0x10", "transactionIndex": "0x0"}})
    assert run(m.detect_sandwich("ethereum", h(2), rpc))["verdict"] == "NO SWAP"


def test_v3_direction_from_signed_amount():
    neg = format((1 << 256) - 7, "064x")
    log = {"address": POOL, "topics": [m.SWAP_V3, "0x" + "0" * 64, "0x" + "0" * 24 + BOT[2:]], "data": "0x" + neg + format(9, "064x")}
    assert m.swaps_in({"logs": [log]})[0]["direction"] == "token1->token0"


def test_routes_are_registered_and_reject_non_evm():
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    assert c.get(f"/api/v1/intel/proxy/bitcoin/{PROXY}").status_code == 422
    assert c.get(f"/api/v1/intel/sandwich/bitcoin/{h(2)}").status_code == 422


def test_legacy_openzeppelin_proxy_reports_its_admin():
    rpc = FakeRPC(storage={m.SLOTS["oz_legacy_implementation"]: word(IMPL), m.SLOTS["oz_legacy_admin"]: word(ADMIN)})
    r = run(m.detect_proxy("ethereum", PROXY, rpc))
    assert r["proxy_type"] == "OpenZeppelin legacy (zos) proxy" and r["admin"] == ADMIN
