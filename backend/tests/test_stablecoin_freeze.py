import asyncio

import pytest

from app.chains.base import SourceUnavailable
from app.chains.validation import b58encode
from app.intel import stablecoin_freeze as sf

TRUE_WORD = "0x" + "0" * 63 + "1"
FALSE_WORD = "0x" + "0" * 64


def tron_address(body20: bytes) -> str:
    import hashlib
    raw = b"\x41" + body20
    check = hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    return b58encode(raw + check)


class FakeEvm:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def source_name(self):
        return "test-rpc"

    async def rpc(self, method, params, cache=True):
        self.calls.append((method, params))
        call = params[0]
        answer = self.answers[call["to"]]
        if isinstance(answer, Exception):
            raise answer
        return answer


class FakeTron:
    base_url = "https://tron.test"

    def __init__(self, word):
        self.word, self.bodies = word, []

    def source_name(self):
        return "test-tron"

    async def request(self, method, url, json=None, **kw):
        self.bodies.append((url, json))
        return {"result": {"result": True}, "constant_result": [self.word]}


def _client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def run(coro):
    return asyncio.run(coro)


def test_selectors_match_the_token_contracts():
    assert sf.selector("isBlackListed(address)") == "e47d6060"
    assert sf.selector("isBlacklisted(address)") == "fe575a87"


def test_parse_bool_only_accepts_zero_or_one():
    assert sf.parse_bool(TRUE_WORD) is True
    assert sf.parse_bool(FALSE_WORD) is False
    assert sf.parse_bool("0x" + "0" * 62 + "02") is None
    assert sf.parse_bool("0x") is None
    assert sf.parse_bool(None) is None


def test_ethereum_reports_frozen_usdt_and_clean_usdc():
    usdt, usdc = (c["contract"] for c in sf.CONTRACTS["ethereum"])
    fake = FakeEvm({usdt: TRUE_WORD, usdc: FALSE_WORD})
    addr = "0x" + "Ab" * 20
    out = run(sf.freeze_status("ethereum", addr, adapter=fake))
    assert out["frozen"] is True and out["frozen_tokens"] == ["USDT"]
    assert out["address"] == addr.lower()
    method, params = fake.calls[0]
    assert method == "eth_call"
    assert params[0]["data"] == "0xe47d6060" + addr.lower()[2:].rjust(64, "0")


def test_failed_read_is_unknown_not_clean():
    usdt, usdc = (c["contract"] for c in sf.CONTRACTS["ethereum"])
    fake = FakeEvm({usdt: SourceUnavailable("rpc down"), usdc: FALSE_WORD})
    out = run(sf.freeze_status("ethereum", "0x" + "1" * 40, adapter=fake))
    assert out["frozen"] is False
    assert out["unknown_tokens"] == ["USDT"]
    assert out["summary"].startswith("Could not read")


def test_tron_uses_constant_call_with_hex_parameter():
    body = bytes(range(1, 21))
    addr = tron_address(body)
    fake = FakeTron(TRUE_WORD[2:])
    out = run(sf.freeze_status("tron", addr, adapter=fake))
    assert out["frozen_tokens"] == ["USDT"]
    url, sent = fake.bodies[0]
    assert url.endswith("/wallet/triggerconstantcontract")
    assert sent["parameter"] == body.hex().rjust(64, "0")
    assert sent["contract_address"] == "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"


@pytest.mark.parametrize("network,address", [("ethereum", "0x123"), ("tron", "0x" + "1" * 40), ("bitcoin", "bc1q")])
def test_bad_input_is_rejected(network, address):
    with pytest.raises(ValueError):
        run(sf.freeze_status(network, address, adapter=object()))


def test_route_rejects_unsupported_network():
    client = _client()
    r = client.get("/api/v1/intel/stablecoin-freeze/bitcoin/bc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh")
    assert r.status_code == 501


def test_route_rejects_malformed_address():
    client = _client()
    r = client.get("/api/v1/intel/stablecoin-freeze/ethereum/0x1234")
    assert r.status_code == 422
