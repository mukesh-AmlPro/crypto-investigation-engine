"""Explorer utilities (#141): offline calldata decoding and validated explorer links."""
from fastapi.testclient import TestClient

from app.intel.utilities import STANDARD_BY_SELECTOR, decode_calldata
from app.main import app

client = TestClient(app)
API = "/api/v1/intel/utilities"
SPENDER = "11" * 20


def word(value) -> str:
    if isinstance(value, str):
        return value.rjust(64, "0")
    return format(value, "064x")


def test_standard_selectors_are_computed_from_published_signatures():
    expected = {"0xa9059cbb": "transfer(address,uint256)", "0x095ea7b3": "approve(address,uint256)",
                "0x23b872dd": "transferFrom(address,address,uint256)", "0xa22cb465": "setApprovalForAll(address,bool)",
                "0xd505accf": "permit(address,address,uint256,uint256,uint8,bytes32,bytes32)",
                "0xac9650d8": "multicall(bytes[])"}
    for selector, signature in expected.items():
        assert STANDARD_BY_SELECTOR[selector] == signature


def test_unlimited_approve_is_decoded_with_risk_note():
    out = decode_calldata("0x095ea7b3" + word(SPENDER) + "f" * 64)
    assert out["status"] == "decoded" and out["standard"].startswith("ERC-20")
    assert out["arguments"][0] == {"name": "spender", "type": "address", "value": "0x" + SPENDER}
    assert any("unlimited" in n for n in out["notes"])
    revoke = decode_calldata("0x095ea7b3" + word(SPENDER) + word(0))
    assert any("revokes" in n for n in revoke["notes"])


def test_dynamic_types_multicall_and_erc1155_batch():
    inner = "a9059cbb" + word(SPENDER) + word(5)
    inner_len = len(inner) // 2
    padded = inner + "0" * ((64 - len(inner) % 64) % 64)
    data = "0xac9650d8" + word(0x20) + word(1) + word(0x20) + word(inner_len) + padded
    out = decode_calldata(data)
    assert out["status"] == "decoded" and out["arguments"][0]["value"] == ["0x" + inner]
    assert decode_calldata(out["arguments"][0]["value"][0])["arguments"][1]["value"] == "5"
    batch = ("0x2eb2c2d6" + word(SPENDER) + word("22" * 20) + word(0xa0) + word(0x100) + word(0x160)
             + word(2) + word(7) + word(8) + word(2) + word(1) + word(3) + word(0))
    decoded = decode_calldata(batch)
    assert decoded["arguments"][2]["value"] == ["7", "8"] and decoded["arguments"][3]["value"] == ["1", "3"]
    assert decoded["arguments"][4]["value"] == "0x"


def test_unknown_selector_is_not_guessed_and_supplied_abi_decodes_it():
    data = "0x12345678" + word(1)
    assert decode_calldata(data)["status"] == "unknown_selector"
    abi = [{"type": "function", "name": "sweep", "inputs": [{"name": "amount", "type": "uint256"}]}]
    from app.chains.abi import function_selector
    selector = function_selector("sweep(uint256)")
    out = decode_calldata(selector + word(9), abi)
    assert out["source"] == "supplied ABI" and out["arguments"] == [{"name": "arg0", "type": "uint256", "value": "9"}]


def test_malformed_unsupported_and_plain_transfers():
    assert decode_calldata("0x")["status"] == "no_selector"
    assert decode_calldata("0xa9059cbb" + word(SPENDER))["status"] == "malformed"
    assert decode_calldata("0xa9059cbb" + "ff" * 12 + "11" * 20 + word(1))["status"] == "malformed"
    abi = [{"type": "function", "name": "f", "inputs": [{"type": "tuple", "components": [{"type": "uint256"}]}]}]
    from app.chains.abi import function_selector
    assert decode_calldata(function_selector("f((uint256))") + word(1), abi)["status"] == "unsupported"


def test_decode_route_validation():
    r = client.post(f"{API}/decode-calldata", json={"calldata": "0xa9059cbb" + word(SPENDER) + word(10 ** 6)})
    assert r.status_code == 200 and r.json()["function"] == "transfer"
    assert client.post(f"{API}/decode-calldata", json={"calldata": "0xzz"}).status_code == 422
    assert client.post(f"{API}/decode-calldata", json={"calldata": "0x", "extra": 1}).status_code == 422
    assert client.get(f"{API}/selectors").json()["functions"]


def test_explorer_links_only_for_validated_input():
    eth = "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed"
    r = client.get(f"{API}/explorer-links/ethereum/address/{eth}").json()
    assert r["links"][0]["url"] == f"https://etherscan.io/address/{eth}"
    assert client.get(f"{API}/explorer-links/ethereum/address/0xnot-an-address").status_code == 422
    assert client.get(f"{API}/explorer-links/unknown-net/address/{eth}").status_code == 404
    tx = "ab" * 32
    assert client.get(f"{API}/explorer-links/bitcoin/tx/{tx}").json()["links"][0]["url"] == f"https://mempool.space/tx/{tx}"
    assert client.get(f"{API}/explorer-links/bitcoin/tx/javascript:alert(1)").status_code == 422
    from app.chains.vectors import VALID
    xmr = client.get(f"{API}/explorer-links/monero/address/{VALID['monero'][0]}")
    from app.chains.registry import DISABLED
    if "monero" in DISABLED:  # disabled by default (AMLPRO_DISABLED_NETWORKS): not served at all
        assert xmr.status_code == 404
    else:
        assert xmr.status_code == 200 and xmr.json()["links"] == []
