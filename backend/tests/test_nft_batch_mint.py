"""S4.11.04: batch-minted tokens (EIP-2309 ConsecutiveTransfer) get their mint in the owner timeline. All provider data is a fixture."""
import json

import pytest

from app.chains.base import SourceUnavailable
from app.intel import nft_timeline
from app.intel.nft_timeline import CONSECUTIVE, TRANSFER, decode_consecutive
from test_contract_signals_and_nft import A, B, C, ZERO, chain, move, nft, word  # noqa: F401

FULL = {"source": "TEST FIXTURE explorer", "complete": True, "window": "full history", "note": None}


def batch(first, last, to, block, sender=ZERO, **extra):
    return {"address": A, "topics": [CONSECUTIVE, "0x" + format(first, "064x"), word(sender), word(to)],
            "data": "0x" + format(last, "064x"), "blockNumber": hex(block), "logIndex": "0x1",
            "transactionHash": "0x" + format(block, "064x"), "timeStamp": "0x65000000", **extra}


@pytest.fixture()
def logs(monkeypatch):
    by_topic = {TRANSFER: ([], FULL), CONSECUTIVE: ([], FULL)}
    asked = []

    async def fetch(adapter, topic0, **kw):
        asked.append(topic0)
        value = by_topic[topic0]
        if isinstance(value, Exception):
            raise value
        return value
    monkeypatch.setattr(nft_timeline, "fetch_logs", fetch)
    return by_topic, asked


def test_batch_mint_becomes_the_first_event_and_the_timeline_is_complete(chain, logs):  # noqa: F811
    by_topic, asked = logs
    chain["code"][A], chain["owner"] = "0x6001", C
    by_topic[TRANSFER] = ([move(B, C, 20)], FULL)
    by_topic[CONSECUTIVE] = ([batch(0, 4, C, 5), batch(5, 9, B, 6), batch(10, 19, C, 7)], FULL)  # token 7 is in 5–9
    result = nft()
    assert result["state"] == "complete", result["notes"]
    assert [(e["kind"], e["from"], e["to"]) for e in result["events"]] == [("mint", ZERO, B), ("transfer", B, C)]
    assert result["events"][0]["batch"] == {"event": "ConsecutiveTransfer (EIP-2309)", "first_token_id": "5", "last_token_id": "9"}
    assert asked == [TRANSFER, CONSECUTIVE]


def test_batch_events_are_not_read_when_the_mint_is_already_there(chain, logs):  # noqa: F811
    by_topic, asked = logs
    chain["code"][A], chain["owner"] = "0x6001", B
    by_topic[TRANSFER] = ([move(ZERO, B, 10)], FULL)
    assert nft()["state"] == "complete" and asked == [TRANSFER]


@pytest.mark.parametrize("batch_answer,reason", [
    (SourceUnavailable("TEST FIXTURE down"), "could not be read"),
    (([], {"source": "rpc", "complete": False, "window": "blocks 1-2", "note": None}), "Batch mint events: only blocks 1-2"),
    (([batch(0, 3, B, 5), batch(8, 9, B, 6)], FULL), "not the mint"),            # no range holds token 7
    (([{**batch(5, 9, B, 5), "data": "<script>"}], FULL), "malformed"),
    (([batch(9, 5, B, 5)], FULL), "malformed"),                                  # reversed range
])
def test_missing_unreadable_or_bad_batch_events_keep_the_timeline_incomplete(chain, logs, batch_answer, reason):  # noqa: F811
    by_topic, _ = logs
    chain["code"][A], chain["owner"] = "0x6001", C
    by_topic[TRANSFER] = ([move(B, C, 20)], FULL)
    by_topic[CONSECUTIVE] = batch_answer
    result = nft()
    assert result["state"] == "incomplete" and any(reason in n for n in result["notes"]), result["notes"]
    assert "<script>" not in json.dumps(result)
    assert all("batch" not in e for e in result["events"])


def test_token_without_any_transfer_is_found_through_its_batch(chain, logs):  # noqa: F811
    by_topic, _ = logs
    chain["code"][A], chain["owner"] = "0x6001", B
    by_topic[CONSECUTIVE] = ([batch(0, 2 ** 64, B, 3)], FULL)
    result = nft()
    assert result["state"] == "complete" and [e["kind"] for e in result["events"]] == ["mint"]


def test_decoder_checks_contract_range_and_fields():
    log = batch(5, 9, B, 5)
    assert decode_consecutive(log, A, 7)["to"] == B and decode_consecutive(log, A, 10) == "other"
    assert decode_consecutive({**log, "address": B}, A, 7) is None
    assert decode_consecutive({**log, "topics": log["topics"][:3]}, A, 7) is None
    assert decode_consecutive({**log, "transactionHash": "0x1"}, A, 7) is None
    assert decode_consecutive("junk", A, 7) is None
