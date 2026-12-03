from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest

from app.blockchain.esplora_history import EsploraHistoryClient


@pytest.fixture
def client():
    with patch.dict(
        "os.environ",
        {"BITCOIN_ESPLORA_BASE_URL": "https://esplora.example/api"},
        clear=True,
    ):
        return EsploraHistoryClient()


def test_remote_http_esplora_endpoint_is_rejected():
    with patch.dict(
        "os.environ",
        {"BITCOIN_ESPLORA_BASE_URL": "http://esplora.example/api"},
        clear=True,
    ):
        with pytest.raises(ValueError, match="HTTPS"):
            EsploraHistoryClient()


def test_esplora_url_with_credentials_is_rejected():
    with patch.dict(
        "os.environ",
        {"BITCOIN_ESPLORA_BASE_URL": "https://user:pass@esplora.example/api"},
        clear=True,
    ):
        with pytest.raises(ValueError):
            EsploraHistoryClient()


def test_esplora_normalizes_transaction_values_from_satoshis(client):
    raw = {
        "txid": "A" * 64,
        "version": 2,
        "locktime": 0,
        "size": 220,
        "weight": 560,
        "fee": 1000,
        "status": {
            "confirmed": True,
            "block_height": 900000,
            "block_hash": "b" * 64,
            "block_time": 1760000000,
        },
        "vin": [{
            "txid": "c" * 64,
            "vout": 1,
            "prevout": {
                "scriptpubkey_address": "bc1qsource",
                "value": 150000000,
            },
        }],
        "vout": [{
            "scriptpubkey_address": "bc1qdestination",
            "scriptpubkey_type": "v0_p2wpkh",
            "value": 149999000,
        }],
    }

    tx = client.normalize_transaction(raw)

    assert tx.tx_hash == "a" * 64
    assert tx.status == "confirmed"
    assert tx.block_height == 900000
    assert tx.timestamp == datetime.fromtimestamp(1760000000, tz=timezone.utc)
    assert tx.fee == Decimal("0.00001")
    assert tx.inputs[0].amount == Decimal("1.5")
    assert tx.inputs[0].address == "bc1qsource"
    assert tx.outputs[0].amount == Decimal("1.49999")
    assert tx.outputs[0].address == "bc1qdestination"
    assert tx.virtual_size == 140


@pytest.mark.asyncio
async def test_address_history_paginates_and_obeys_limit(client):
    def make_tx(i):
        return {
            "txid": f"{i:064x}",
            "status": {"confirmed": False},
            "vin": [],
            "vout": [],
        }

    first_page = [make_tx(i) for i in range(25)]
    second_page = [make_tx(i) for i in range(25, 50)]
    client._get_json = AsyncMock(side_effect=[first_page, second_page])

    result = await client.get_address_transactions("bc1qexample", limit=30)

    assert len(result) == 30
    assert client._get_json.await_count == 2
    client._get_json.assert_any_await("/address/bc1qexample/txs")
    client._get_json.assert_any_await(
        f"/address/bc1qexample/txs/chain/{first_page[-1]['txid']}"
    )


@pytest.mark.asyncio
async def test_address_history_rejects_invalid_limit(client):
    with pytest.raises(ValueError, match="between 1 and 500"):
        await client.get_address_transactions("bc1qexample", limit=501)
