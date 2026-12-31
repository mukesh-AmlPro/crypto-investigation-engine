"""S4.7 / S4.15.03: EIP-2535 diamonds. Facets are analysed as part of the contract. All provider data is a fixture."""
import json

import pytest

from app.chains.evm import EVMChain
from app.intel import contract_forensics as cf
from test_contract_forensics import A, IMPL, OWNER, TOPIC, chain, check, fn, push4, statuses  # noqa: F401

F1, F2 = "0x" + "1" * 40, "0x" + "2" * 40


def address_array(*addresses, offset=32, count=None):
    words = [offset, len(addresses) if count is None else count] + [int(a, 16) for a in addresses]
    return "0x" + "".join(format(w, "064x") for w in words)


@pytest.fixture()
def loupe(monkeypatch):
    answer = {"value": None}
    original = EVMChain.rpc

    async def rpc(self, method, params, *args, **kwargs):
        if method == "eth_call" and params[0].get("data") == cf.FACET_ADDRESSES:
            value = answer["value"]
            if isinstance(value, Exception):
                raise value
            return value if value is not None else "0x"
        return await original(self, method, params, *args, **kwargs)
    monkeypatch.setattr(EVMChain, "rpc", rpc)
    return answer


def test_facets_are_analysed_and_diamond_cut_is_an_upgrade_control(chain, loupe):  # noqa: F811
    chain["code"].update({A: "0x60f4", F1: "0x6001", F2: "0x6001"})
    chain["abi"][A] = [fn("diamondCut", "nonpayable", "tuple[]", "address", "bytes"), {"type": "fallback"}]
    chain["abi"][F1] = [fn("mint", "nonpayable", "address", "uint256"), fn("balanceOf", "view", "address")]
    chain["abi"][F2] = [fn("transferOwnership", "nonpayable", "address")]
    loupe["value"] = address_array(F1, F2, F1, A, "0x" + "0" * 40)  # repeats, itself and zero are dropped
    result = check()
    assert result["proxy"]["status"] == "diamond" and result["proxy"]["type"] == "EIP-2535 diamond"
    assert result["proxy"]["facets"] == [F1, F2] and result["proxy"]["facet_count"] == 2
    assert [(t["role"], t["address"]) for t in result["analysed"]] == [("diamond", A), ("facet", F1), ("facet", F2)]
    found = statuses(result)
    assert found["upgrade"] == found["mint"] == found["roles"] == "found"
    assert found["pause"] == found["blacklist"] == "not_found"  # every facet has a complete verified ABI
    assert {f["role"] for row in result["controls"] for f in row["functions"]} == {"diamond", "facet"}


def test_more_facets_than_analysed_leave_missing_controls_unknown(chain, loupe, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cf, "MAX_FACETS", 1)
    chain["code"].update({A: "0x6001", F1: "0x6001"})
    chain["abi"][A] = [fn("diamondCut", "nonpayable", "tuple[]", "address", "bytes")]
    chain["abi"][F1] = [fn("mint", "nonpayable", "address", "uint256")]
    loupe["value"] = address_array(F1, F2)
    result = check()
    assert result["proxy"]["facets"] == [F1] and result["proxy"]["facet_count"] == 2
    assert "Only the first 1 of 2 facets" in result["proxy"]["facets_note"]
    assert statuses(result)["pause"] == "unknown" and statuses(result)["mint"] == "found"


@pytest.mark.parametrize("value", [
    "0x", None, "0x" + "0" * 64, "0x" + OWNER[2:].rjust(64, "0"),  # plain words, as an ordinary contract answers
    address_array(F1, offset=64), address_array(F1, count=3), address_array(),
    "0x" + format(32, "064x") + format(1, "064x") + "f" * 64,  # not an address
    "<script>", RuntimeError("never raised as ChainError"),
])
def test_contracts_that_are_not_diamonds_are_unchanged(chain, loupe, value):  # noqa: F811
    chain["code"][A] = "0x6001"
    chain["abi"][A] = [fn("mint", "nonpayable", "address", "uint256")]
    if isinstance(value, Exception):
        from app.chains.base import SourceUnavailable
        value = SourceUnavailable("TEST FIXTURE node down")
    loupe["value"] = value
    result = check()
    assert result["proxy"]["status"] == "no standard pattern" and result["proxy"]["facets"] is None
    assert [t["role"] for t in result["analysed"]] == ["contract"]
    assert "<script>" not in json.dumps(result)


def test_a_standard_proxy_is_not_asked_for_facets(chain, loupe):  # noqa: F811
    chain["code"].update({A: "0x6001", IMPL: "0x6001"})
    chain["slots"][(A, "0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc")] = "0x" + IMPL[2:].rjust(64, "0")
    loupe["value"] = address_array(F1)
    result = check()
    assert result["proxy"]["status"] == "standard proxy" and result["proxy"]["facets"] is None


def test_diamond_cut_event_is_decoded_in_history():
    assert "DiamondCut" in TOPIC
    assert cf.decode_address_array(address_array(F1, F2)) == [F1, F2]
