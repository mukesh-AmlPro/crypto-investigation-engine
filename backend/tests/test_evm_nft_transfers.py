from app.intel.evm_nft import (
    ERC1155_BATCH_TOPIC,
    ERC1155_SINGLE_TOPIC,
    TRANSFER_TOPIC,
    decode_nft_logs,
)

CONTRACT = "0x" + "aa" * 20
OPERATOR = "0x" + "11" * 20
SENDER = "0x" + "22" * 20
RECIPIENT = "0x" + "33" * 20


def topic_address(address):
    return "0x" + "0" * 24 + address[2:]


def word(value):
    return format(value, "064x")


def batch_data(ids, values):
    ids_offset = 64
    values_offset = ids_offset + 32 + 32 * len(ids)
    parts = [word(ids_offset), word(values_offset), word(len(ids))]
    parts.extend(word(value) for value in ids)
    parts.append(word(len(values)))
    parts.extend(word(value) for value in values)
    return "0x" + "".join(parts)


def test_decodes_erc721_transfer_and_preserves_token_id():
    result = decode_nft_logs([{
        "address": CONTRACT,
        "topics": [TRANSFER_TOPIC, topic_address(SENDER), topic_address(RECIPIENT), "0x" + word(987654)],
        "data": "0x",
        "logIndex": "0x2a",
    }])

    assert result["summary"]["erc721_transfer_count"] == 1
    assert result["transfers"] == [{
        "token_standard": "ERC-721",
        "event_type": "Transfer",
        "from_address": SENDER,
        "to_address": RECIPIENT,
        "token_id": "987654",
        "quantity_raw": "1",
        "operator": None,
        "contract": CONTRACT,
        "log_index": 42,
        "tx_hash": None,
        "block_number": None,
        "asset_type": "NFT",
    }]


def test_decodes_erc1155_transfer_single():
    result = decode_nft_logs([{
        "address": CONTRACT,
        "topics": [ERC1155_SINGLE_TOPIC, topic_address(OPERATOR), topic_address(SENDER), topic_address(RECIPIENT)],
        "data": "0x" + word(123) + word(7),
        "logIndex": "0x1",
    }])

    row = result["transfers"][0]
    assert row["token_standard"] == "ERC-1155"
    assert row["token_id"] == "123"
    assert row["quantity_raw"] == "7"
    assert row["operator"] == OPERATOR
    assert row["asset_type"] == "MULTI_TOKEN"


def test_decodes_erc1155_transfer_batch_in_event_order():
    result = decode_nft_logs([{
        "address": CONTRACT,
        "topics": [ERC1155_BATCH_TOPIC, topic_address(OPERATOR), topic_address(SENDER), topic_address(RECIPIENT)],
        "data": batch_data([8, 9], [2, 5]),
        "logIndex": "0x3",
    }])

    assert [(x["token_id"], x["quantity_raw"], x["batch_index"]) for x in result["transfers"]] == [
        ("8", "2", 0), ("9", "5", 1)
    ]
    assert result["summary"]["erc1155_transfer_count"] == 2


def test_erc1155_batch_respects_item_cap_and_marks_truncation():
    result = decode_nft_logs([{
        "address": CONTRACT,
        "topics": [ERC1155_BATCH_TOPIC, topic_address(OPERATOR), topic_address(SENDER), topic_address(RECIPIENT)],
        "data": batch_data([1, 2, 3], [4, 5, 6]),
    }], max_batch_items=2)

    assert len(result["transfers"]) == 2
    assert result["summary"]["truncated"] is True


def test_rejects_malformed_erc721_and_erc1155_logs_without_crashing():
    result = decode_nft_logs([
        {"address": CONTRACT, "topics": [TRANSFER_TOPIC, "0x1234"], "data": "0x"},
        {"address": CONTRACT, "topics": [ERC1155_SINGLE_TOPIC], "data": "0x"},
        {"address": CONTRACT, "topics": [ERC1155_BATCH_TOPIC, topic_address(OPERATOR), topic_address(SENDER), topic_address(RECIPIENT)],
         "data": "0x" + word(64) + word(128) + word(1) + word(7) + word(0)},
    ])

    assert result["transfers"] == []
    assert result["summary"]["malformed_event_count"] == 3


def test_log_and_output_caps_are_explicit():
    logs = [{
        "address": CONTRACT,
        "topics": [TRANSFER_TOPIC, topic_address(SENDER), topic_address(RECIPIENT), "0x" + word(i)],
        "data": "0x",
    } for i in range(3)]
    result = decode_nft_logs(logs, max_logs=2, max_items=1)

    assert len(result["transfers"]) == 1
    assert result["summary"]["scanned_log_count"] == 2
    assert result["summary"]["truncated"] is True


def test_erc20_transfer_shape_is_not_misclassified_as_erc721():
    result = decode_nft_logs([{
        "address": CONTRACT,
        "topics": [TRANSFER_TOPIC, topic_address(SENDER), topic_address(RECIPIENT)],
        "data": "0x" + word(10),
    }])

    assert result["transfers"] == []
    assert result["summary"]["erc721_transfer_count"] == 0



def test_erc1155_batch_rejects_mismatched_lengths_above_item_cap():
    result = decode_nft_logs([{
        "address": CONTRACT,
        "topics": [ERC1155_BATCH_TOPIC, topic_address(OPERATOR), topic_address(SENDER), topic_address(RECIPIENT)],
        "data": batch_data(list(range(101)), list(range(102))),
    }], max_batch_items=100)

    assert result["transfers"] == []
    assert result["summary"]["malformed_event_count"] == 1



def test_nft_transfer_counterparties_can_drive_transaction_sanctions_risk():
    from app.intel.risk import transaction_risk

    nft_transfer = {
        "token_standard": "ERC-721",
        "from_address": SENDER,
        "to_address": RECIPIENT,
        "token_id": "77",
    }
    screening = {
        SENDER: {"classification": "No match found"},
        RECIPIENT: {"classification": "Confirmed sanctions address match", "confirmed": [{"entity_name": "TEST"}]},
    }

    result = transaction_risk([nft_transfer], screening)

    assert result["band"] == "Critical"
    assert result["parties_screened"] == 2
    assert result["flagged_parties"][0]["address"] == RECIPIENT
