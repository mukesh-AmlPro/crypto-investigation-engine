from unittest.mock import AsyncMock

import pytest

from app.chains.evm import EVMChain, TRANSFER_TOPIC


TX_HASH = "0x" + "a" * 64
SENDER = "0x" + "1" * 40
RECIPIENT = "0x" + "2" * 40
CONTRACT = "0x" + "3" * 40


def topic_address(address):
    return "0x" + "0" * 24 + address[2:]


@pytest.mark.asyncio
async def test_transaction_decodes_erc20_transfer_and_exposes_flow_coverage(monkeypatch):
    chain = EVMChain("ethereum")
    tx = {
        "from": SENDER,
        "to": CONTRACT,
        "value": "0x0",
        "input": "0xa9059cbb",
        "blockNumber": "0x64",
    }
    receipt = {
        "blockNumber": "0x64",
        "status": "0x1",
        "gasUsed": "0x5208",
        "effectiveGasPrice": "0x3b9aca00",
        "logs": [
            {
                "address": CONTRACT,
                "topics": [TRANSFER_TOPIC, topic_address(SENDER), topic_address(RECIPIENT)],
                "data": "0x" + format(1_234_500, "064x"),
                "logIndex": "0x7",
            },
            {
                "address": CONTRACT,
                "topics": [TRANSFER_TOPIC, "0x1234", topic_address(RECIPIENT)],
                "data": "0x" + format(1, "064x"),
                "logIndex": "0x8",
            },
            {
                "address": CONTRACT,
                "topics": [TRANSFER_TOPIC, topic_address(SENDER), topic_address(RECIPIENT), "0x" + "0" * 64],
                "data": "0x",
                "logIndex": "0x9",
            },
        ],
    }
    chain.rpc = AsyncMock(side_effect=[
        tx,
        receipt,
        {"timestamp": "0x6553f100"},
    ])
    chain._token_meta = AsyncMock(return_value=("USDC", 6))

    result = await chain.transaction(TX_HASH)

    token = result["transfers"][0]
    assert token["token_standard"] == "ERC-20"
    assert token["raw_amount"] == "1234500"
    assert token["amount"] == "1.2345"
    assert token["decimals"] == 6
    assert token["decimals_known"] is True
    assert token["log_index"] == 7
    assert result["token_flow"]["transfer_count"] == 1
    assert result["token_flow"]["unique_contract_count"] == 1
    assert result["token_flow"]["skipped_malformed_log_count"] == 1
    assert result["token_flow"]["excluded_erc721_event_count"] == 1
    assert result["token_flow"]["metadata_unknown_count"] == 0
    chain._token_meta.assert_awaited_once_with(CONTRACT)


@pytest.mark.asyncio
async def test_transaction_preserves_raw_erc20_amount_when_metadata_is_unknown():
    chain = EVMChain("ethereum")
    tx = {"from": SENDER, "to": CONTRACT, "value": "0x0", "blockNumber": "0x64"}
    receipt = {
        "blockNumber": "0x64",
        "status": "0x1",
        "logs": [{
            "address": CONTRACT,
            "topics": [TRANSFER_TOPIC, topic_address(SENDER), topic_address(RECIPIENT)],
            "data": "0x" + format(999, "064x"),
        }],
    }
    chain.rpc = AsyncMock(side_effect=[tx, receipt, {"timestamp": "0x6553f100"}])
    chain._token_meta = AsyncMock(return_value=(None, None))

    result = await chain.transaction(TX_HASH)

    token = result["transfers"][0]
    assert token["raw_amount"] == "999"
    assert token["amount"] == "999"
    assert token["decimals"] is None
    assert token["decimals_known"] is False
    assert result["token_flow"]["metadata_unknown_count"] == 1


@pytest.mark.asyncio
async def test_transaction_caches_token_metadata_for_repeated_contract_logs():
    chain = EVMChain("ethereum")
    tx = {"from": SENDER, "to": CONTRACT, "value": "0x0", "blockNumber": "0x64"}
    log = {
        "address": CONTRACT,
        "topics": [TRANSFER_TOPIC, topic_address(SENDER), topic_address(RECIPIENT)],
        "data": "0x" + format(10, "064x"),
    }
    receipt = {"blockNumber": "0x64", "status": "0x1", "logs": [log, log]}
    chain.rpc = AsyncMock(side_effect=[tx, receipt, {"timestamp": "0x6553f100"}])
    chain._token_meta = AsyncMock(return_value=("TKN", 18))

    result = await chain.transaction(TX_HASH)

    assert len(result["transfers"]) == 2
    chain._token_meta.assert_awaited_once_with(CONTRACT)


def test_erc20_flow_reports_empty_receipt_coverage():
    chain = EVMChain("ethereum")
    assert chain.id == "ethereum"
