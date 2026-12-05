from app.intel.evm_approvals import (
    APPROVAL_FOR_ALL_TOPIC,
    APPROVAL_TOPIC,
    decode_approval_logs,
)

CONTRACT = "0x" + "aa" * 20
OWNER = "0x" + "11" * 20
OPERATOR = "0x" + "22" * 20


def topic_address(address):
    return "0x" + "0" * 24 + address[2:]


def word(value):
    return format(value, "064x")


def test_decodes_approval_without_guessing_erc20_or_erc721():
    result = decode_approval_logs([{
        "address": CONTRACT,
        "topics": [APPROVAL_TOPIC, topic_address(OWNER), topic_address(OPERATOR)],
        "data": "0x" + word(2**256 - 1),
        "logIndex": "0x10",
    }])

    row = result["approvals"][0]
    assert row["standard"] == "ERC-20/ERC-721 (ambiguous)"
    assert row["approved_value_raw"] == str(2**256 - 1)
    assert row["state"] == "set"
    assert row["log_index"] == 16
    assert "does not distinguish" in row["interpretation"]


def test_decodes_approval_for_all_enable_and_revoke():
    result = decode_approval_logs([
        {"address": CONTRACT, "topics": [APPROVAL_FOR_ALL_TOPIC, topic_address(OWNER), topic_address(OPERATOR)],
         "data": "0x" + word(1)},
        {"address": CONTRACT, "topics": [APPROVAL_FOR_ALL_TOPIC, topic_address(OWNER), topic_address(OPERATOR)],
         "data": "0x" + word(0)},
    ])

    assert [x["state"] for x in result["approvals"]] == ["enabled", "revoked"]
    assert all(x["standard"] == "ERC-721/ERC-1155 (ambiguous)" for x in result["approvals"])


def test_approval_decoder_skips_malformed_matching_events():
    result = decode_approval_logs([
        {"address": CONTRACT, "topics": [APPROVAL_TOPIC, "0x1234", topic_address(OPERATOR)], "data": "0x" + word(1)},
        {"address": CONTRACT, "topics": [APPROVAL_FOR_ALL_TOPIC, topic_address(OWNER), topic_address(OPERATOR)], "data": "0x" + word(2)},
    ])

    assert result["approvals"] == []
    assert result["summary"]["malformed_event_count"] == 2


def test_approval_decoder_ignores_non_approval_events():
    result = decode_approval_logs([{
        "address": CONTRACT, "topics": ["0x" + "ff" * 32], "data": "0x"
    }])

    assert result["approvals"] == []
    assert result["summary"]["malformed_event_count"] == 0


def test_approval_decoder_bounds_logs_and_output():
    logs = [{
        "address": CONTRACT,
        "topics": [APPROVAL_TOPIC, topic_address(OWNER), topic_address(OPERATOR)],
        "data": "0x" + word(i),
    } for i in range(3)]
    result = decode_approval_logs(logs, max_logs=2, max_items=1)

    assert len(result["approvals"]) == 1
    assert result["summary"]["scanned_log_count"] == 2
    assert result["summary"]["truncated"] is True


def test_approval_operator_can_be_screened_as_transaction_counterparty():
    from app.intel.risk import transaction_risk

    approval = {"owner": OWNER, "operator": OPERATOR}
    result = transaction_risk(
        [{"from_address": approval["owner"], "to_address": approval["operator"]}],
        {OWNER: {"classification": "No match found"},
         OPERATOR: {"classification": "Confirmed sanctions address match", "confirmed": [{"entity_name": "TEST"}]}},
    )

    assert result["band"] == "Critical"
    assert result["parties_screened"] == 2
