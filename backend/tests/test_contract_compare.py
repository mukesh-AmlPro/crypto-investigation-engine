"""S4.14.02: code comparison. Small invented programs, labelled as fixtures."""
import asyncio

import pytest

from app.chains.base import SourceUnavailable
from app.intel import contract_compare as cc

META = b"\xa1dsolcC\x00\x08\x14\x00\x0a"
DISPATCH = bytes.fromhex("80" "63a9059cbb" "14" "610010" "57" "80" "6370a08231" "14" "610020" "57")
A = bytes.fromhex("6080604052") + DISPATCH + b"\x73" + b"\x11" * 20 + bytes.fromhex("31500000") + META


def test_same_program_and_metadata():
    assert cc.compare_code(A, A)["result"] == "identical"
    other = A[:-3] + b"\x15" + A[-2:]
    r = cc.compare_code(A, other)
    assert r["result"] == "same_program" and r["compilers"] == {"first": "0.8.20", "second": "0.8.21"}


def test_a_built_in_address_is_named_and_other_changes_are_different():
    r = cc.compare_code(A, A.replace(b"\x11" * 20, b"\x22" * 20))
    assert r["result"] == "same_except_constants" and r["changed_constants"] == [{"first": "0x" + "11" * 20, "second": "0x" + "22" * 20}]
    r = cc.compare_code(A, A.replace(bytes.fromhex("610020"), bytes.fromhex("610021")))  # a jump target is part of the program
    assert r["result"] == "different" and r["changed_constants"] == [] and r["functions"]["percent"] == 100.0


def test_function_identifiers_come_from_the_dispatcher_only():
    raw = DISPATCH + bytes.fromhex("634e487b71" "6000" "52")  # a panic code that is stored, not compared
    assert cc.read_program(raw)["selectors"] == {"0xa9059cbb", "0x70a08231"}
    assert cc.read_program(bytes.fromhex("8062fdd58e14"))["selectors"] == {"0x00fdd58e"}
    r = cc.compare_code(b"\x00", b"\x01")
    assert r["functions"]["percent"] is None and r["code_sequences"]["percent"] is None


@pytest.mark.parametrize("raw", [b"", b"\x00", b"\x00\x00", b"\xff\xff\xff", b"\x60" * 40 + b"\x00\x20", b"\x7f"])
def test_code_without_metadata_or_cut_short(raw):
    assert cc.split_metadata(raw) == (raw, None)
    assert len(cc._masked(raw)) == len(raw)


class Node:
    def __init__(self, code):
        self.code = code

    def validate(self, a):
        return a

    def source_name(self):
        return "TEST FIXTURE"

    async def rpc(self, method, params, cache=True):
        if self.code is None:
            raise SourceUnavailable("TEST FIXTURE down")
        return self.code.get(params[0].lower(), "0x")


def run(monkeypatch, code, proxies, first, second):
    async def detect(network, address, adapter):
        raw = await adapter.rpc("eth_getCode", [address])
        return {"is_contract": raw != "0x", "is_proxy": address in proxies, "proxy_type": "TEST proxy" if address in proxies else None,
                "implementation": proxies.get(address)}
    monkeypatch.setattr(cc, "detect_proxy", detect)
    node = Node(code)
    return asyncio.run(cc.compare(("ethereum", first, node), ("ethereum", second, node)))


def test_proxies_are_followed_and_gaps_are_unknown(monkeypatch):
    a, b, p, broken, wallet = ("0x" + c * 40 for c in "abcde")
    code = {a: "0x" + A.hex(), b: "0x" + A.hex(), p: "0x6001", broken: "0x6001", wallet: "0xef0100" + "11" * 20}
    proxies = {p: a, broken: None}
    r = run(monkeypatch, code, proxies, p, a)
    assert r["result"] == "identical" and r["same_contract"] and r["first"]["compared_address"] == a
    assert run(monkeypatch, code, proxies, a, b)["same_contract"] is None
    for other, words in ((broken, "implementation could not be read"), (wallet, "delegation"), ("0x" + "9" * 40, "no contract code")):
        r = run(monkeypatch, code, proxies, a, other)
        assert r["result"] == "unknown" and words in r["second"]["error"] and "functions" not in r
    assert run(monkeypatch, None, {}, a, b)["result"] == "unknown"


def test_route_needs_a_second_evm_contract():
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)  # conftest signs the request in
    base = "/api/v1/intel/contract/ethereum/0x" + "a" * 40 + "?section=compare"
    assert client.get(base).status_code == 422
    assert client.get(base + "&other=0x12").status_code == 422
    assert client.get(base + "&other=0x" + "b" * 40 + "&other_network=bitcoin").status_code == 422


def test_shared_code_and_function_names():
    body = bytes(range(1, 90))
    s = cc.shared_segments(b"\x01\x02" + body + b"\x00" * 60, b"\xff" * 5 + body)
    assert (s["total"], s["bytes"], s["longest"][0]["first_at"], s["longest"][0]["second_at"]) == (1, 89, 2, 5) and s["percent_of_first"] == round(100 * 89 / 151, 1)
    assert cc.shared_segments(b"\x00" * 100, b"\x00" * 100)["total"] == 0 and cc.shared_segments(b"", b"\x01")["percent_of_first"] is None
    r = cc.compare_code(A, A.replace(bytes.fromhex("610020"), bytes.fromhex("610021")))
    assert {f["function"] for f in r["shared_functions"]} == {"transfer(address,uint256)", "balanceOf(address)"}
    assert cc._names({"0x12345678"}) == [{"selector": "0x12345678", "function": None}]
