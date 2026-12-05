from app.intel.evm_bridge import (
    DISPATCH_ID_TOPIC,
    PROCESS_ID_TOPIC,
    decode_hyperlane_message_logs,
)

MAILBOX = "0x" + "aa" * 20
MESSAGE_ID = "0x" + "bb" * 32


def log(topic, message_id=MESSAGE_ID, data="0x", index=1, address=MAILBOX):
    return {
        "address": address,
        "topics": [topic, message_id],
        "data": data,
        "logIndex": hex(index),
    }


def test_decodes_hyperlane_dispatch_and_process_message_ids():
    result = decode_hyperlane_message_logs([
        log(DISPATCH_ID_TOPIC, index=10),
        log(PROCESS_ID_TOPIC, index=11),
    ])

    dispatch, process = result["events"]
    assert dispatch["protocol"] == "Hyperlane"
    assert dispatch["event_type"] == "DispatchId"
    assert dispatch["message_id"] == MESSAGE_ID
    assert process["event_type"] == "ProcessId"
    assert process["mailbox_contract"] == MAILBOX
    assert result["summary"]["dispatch_id_count"] == 1
    assert result["summary"]["process_id_count"] == 1


def test_hyperlane_decoder_rejects_malformed_matching_events():
    result = decode_hyperlane_message_logs([
        {"address": MAILBOX, "topics": [DISPATCH_ID_TOPIC], "data": "0x"},
        {"address": MAILBOX, "topics": [PROCESS_ID_TOPIC, "0x1234"], "data": "0x"},
        log(DISPATCH_ID_TOPIC, data="0x01"),
        log(PROCESS_ID_TOPIC, address="not-an-address"),
    ])

    assert result["events"] == []
    assert result["summary"]["malformed_event_count"] == 4


def test_hyperlane_decoder_ignores_unrelated_events_and_bounds_logs():
    unrelated = {"address": MAILBOX, "topics": ["0x" + "ff" * 32], "data": "0x"}
    result = decode_hyperlane_message_logs(
        [log(DISPATCH_ID_TOPIC, index=1), unrelated, log(PROCESS_ID_TOPIC, index=2)],
        max_logs=2,
        max_items=1,
    )

    assert len(result["events"]) == 1
    assert result["events"][0]["event_type"] == "DispatchId"
    assert result["summary"]["scanned_log_count"] == 2
    assert result["summary"]["truncated"] is True
