"""Provider refusals are reported with the provider's own stated reason, with token-like strings masked."""
import asyncio

import httpx
import pytest

from app.chains import base
from app.chains.base import NotConfigured, SourceUnavailable, provider_message
from app.chains.evm import EVMChain


def resp(status, body):
    return httpx.Response(status, json=body)


def test_provider_message_shapes():
    assert provider_message(resp(403, {"jsonrpc": "2.0", "error": {"code": -32602, "message": "A maximum of 10 addresses is allowed."}})) \
        == "A maximum of 10 addresses is allowed."
    assert provider_message(resp(400, {"message": "ranges over 100 blocks are not supported on free plan"})).startswith("ranges over 100")
    assert provider_message(resp(401, {"error": "invalid api key"})) == "invalid api key"
    assert provider_message(httpx.Response(403, text="<html>blocked</html>")) is None
    assert provider_message(resp(403, ["x"])) is None


def test_provider_message_masks_tokens_and_is_bounded():
    msg = provider_message(resp(401, {"error": {"message": "Invalid key abcdefghijklmnopqrstuvwxyz0123456789 " + "x " * 200}}))
    assert "abcdefghijklmnopqrstuvwxyz0123456789" not in msg and "[redacted]" in msg and len(msg) <= 160


@pytest.fixture()
def transport(monkeypatch):
    def install(handler):
        monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(handler))
        base.CACHE.items.clear()
    yield install
    base.CACHE.items.clear()


def test_http_403_reports_the_provider_reason(transport):
    transport(lambda request: resp(403, {"error": {"message": "A maximum of 10 addresses is allowed."}}))
    with pytest.raises((NotConfigured, SourceUnavailable)) as exc:
        asyncio.run(EVMChain("ethereum").rpc("eth_getLogs", [{}], cache=False))
    assert "A maximum of 10 addresses is allowed" in str(exc.value)


def test_http_403_without_a_body_keeps_the_generic_reason(transport):
    transport(lambda request: httpx.Response(403, text="Forbidden"))
    with pytest.raises((NotConfigured, SourceUnavailable)) as exc:
        asyncio.run(EVMChain("ethereum").rpc("eth_blockNumber", [], cache=False))
    assert "API key missing/invalid or bot protection" in str(exc.value)
