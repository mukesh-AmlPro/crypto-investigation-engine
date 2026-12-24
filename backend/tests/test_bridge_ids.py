"""Bridge message identifiers (S3.17). All receipts below are TEST FIXTURES."""
import asyncio

import pytest

from app.chains.base import ChainError, transfer
from app.intel import bridge_ids as b
from app.intel import crosschain
from app.intel.asset_registry import asset_identity
from app.intel.crosschain import assess

USER = "0x" + "11" * 20
FAKE = "0x" + "99" * 20
USDC_ARB = "0xaf88d065e77c8cC2239327C5EDb3A432268e5831"
USDC_BASE = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
HASH = "0x" + "ab" * 32


def word(value) -> str:
    return (f"{value:064x}" if isinstance(value, int) else value.removeprefix("0x").rjust(64, "0"))


def log(address, topic0, topics=(), data=()):
    return {"address": address, "topics": [topic0, *("0x" + word(t) for t in topics)],
            "data": "0x" + "".join(word(d) for d in data)}


def receipt(*logs, status="0x1"):
    return {"status": status, "logs": list(logs)}


def across(deposit_id=7, amount=100, origin=42161, emitter_src=None, emitter_dst=None):
    fields = [USDC_ARB, USDC_BASE, amount, 99]
    sent = log(emitter_src or b.ACROSS_SPOKE["arbitrum-one"], b.T_DEPOSITED, [8453, deposit_id, USER],
               fields + [0, 0, 0, USER, 0, 320, 0])
    done = log(emitter_dst or b.ACROSS_SPOKE["base"], b.T_FILLED, [origin, deposit_id, FAKE],
               fields + [1, 0, 0, 0, USER, USER, 0, 0, 0, 0, 0])
    return receipt(sent), receipt(done)


def cctp(nonce=5, done_nonce=5, source_domain=3, body="hi"):
    padded = body.encode().hex().ljust(64, "0")
    message = "".join(f"{v:08x}" for v in (0, source_domain, 6)) + f"{nonce:016x}" + word(USER) * 3 + body.encode().hex()
    size = len(message) // 2
    sent = log(b.CCTP_V1["arbitrum-one"][0], b.T_CCTP_SENT, data=[32, size, message.ljust((size + 31) // 32 * 64, "0")[:64]])
    sent["data"] = "0x" + word(32) + word(size) + message.ljust((size + 31) // 32 * 64, "0")
    done = log(b.CCTP_V1["base"][0], b.T_CCTP_RECEIVED, [USER, done_nonce], [source_domain, USER, 96, len(body)])
    done["data"] += padded
    return receipt(sent), receipt(done)


def rows(pair, src="arbitrum-one", dst="base"):
    return b.match_ids(b.decode_receipt(src, pair[0]), b.decode_receipt(dst, pair[1]), src, dst)


@pytest.mark.parametrize("pair", [across(), cctp()], ids=["across", "cctp"])
def test_same_identifier_from_documented_contracts_matches(pair):
    row, = rows(pair)
    assert row["result"] == "matched"


@pytest.mark.parametrize("pair", [
    (across(deposit_id=7)[0], across(deposit_id=8)[1]),   # different deposit
    (across()[0], across(amount=101)[1]),                 # same ID, different contents
    cctp(done_nonce=6),
    (cctp()[0], cctp(body="no")[1]),
], ids=["across-id", "across-contents", "cctp-nonce", "cctp-body"])
def test_different_identifier_or_contents_does_not_match(pair):
    row, = rows(pair)
    assert row["result"] == "different"


def test_wrong_emitter_failed_missing_and_wrong_network_never_match():
    for pair in (across(emitter_src=FAKE), across(emitter_dst=FAKE)):
        assert [r["result"] for r in rows(pair)] == ["not matched"]
    assert [r["result"] for r in rows(across(emitter_src=FAKE, emitter_dst=FAKE))] == ["not verified"]
    source, done = across()
    assert [r["result"] for r in rows(({**source, "status": "0x0"}, done))] == ["not matched"]
    assert [r["result"] for r in rows((None, done))] == ["unknown"]
    assert [r["result"] for r in rows(({"status": "0x1"}, done))] == ["unknown"]
    assert rows((receipt(), receipt())) == []
    assert rows(across(), "arbitrum-one", "polygon")[0]["result"] == "not matched"  # that SpokePool is not Polygon's
    assert [r["result"] for r in rows(cctp(source_domain=2))] == ["not matched"]     # message claims another domain


def test_repeated_identifier_is_ambiguous_and_partial_receipt_is_unknown():
    source, done = across()
    assert rows((source, receipt(*done["logs"] * 2)))[0]["result"] == "ambiguous"
    assert rows((source, receipt(*done["logs"], *[{}] * 500)))[0]["result"] == "unknown"


@pytest.mark.parametrize("change", [
    {"data": "0x12"}, {"data": "0xzz"}, {"data": None}, {"topics": [b.T_DEPOSITED]},
    {"topics": [b.T_DEPOSITED, "<img src=x onerror=alert(1)>", "0x1", "0x2"]}, {"data": "0x" + "ff" * 400_000},
])
def test_malformed_and_hostile_logs_are_ignored_and_not_echoed(change):
    source, done = across()
    source["logs"][0].update(change)
    result = rows((source, done))
    assert result[0]["result"] == "not matched" and "<img" not in str(result)


def withdrawal(*kinds, ok=1, portal=None):
    portal = portal or b.OP_PORTAL["base"]
    sent = receipt(log(b.L2_MESSAGE_PASSER, b.T_PASSED, [1, USER, USER], [0, 0, 128, HASH, 0]))
    made = {"proven": log(portal, b.T_PROVEN, [HASH, USER, USER]), "final": log(portal, b.T_FINALIZED, [HASH], [ok])}
    return sent, receipt(*(made[k] for k in kinds))


@pytest.mark.parametrize(("pair", "result"), [
    (withdrawal("final"), "matched"),
    (withdrawal(), "started, not finalised"),
    (withdrawal("proven"), "started, not finalised"),
    (withdrawal("final", portal=b.OP_PORTAL["optimism"]), "started, not finalised"),  # another chain's portal
    (withdrawal("final", portal=FAKE), "started, not finalised"),
    (withdrawal("final", ok=0), "finalised, call failed"),
])
def test_op_withdrawal_states(pair, result):
    assert rows(pair, "base", "ethereum")[0]["result"] == result


def leg(network, contract, symbol, when, amount="100"):
    return {"tx_hash": "h", "timestamp": when, "from": USER, "to": FAKE,
            "transfers": [transfer(network, "h", from_address=USER, to_address=USER, amount=amount, asset=symbol,
                                   contract=contract.lower())]}


def test_match_is_high_without_labels_but_not_over_a_failed_or_earlier_transaction():
    src = leg("arbitrum-one", USDC_ARB, "USDC", "2026-01-01T00:00:00+00:00")
    dst = leg("base", USDC_BASE, "USDC", "2026-01-09T00:00:00+00:00", "99")
    ids = rows(across())
    result = assess(src, dst, "arbitrum-one", "base", [], [], {}, ids)
    assert (result["correlation_confidence"], result["basis"]) == ("High", "message ID")
    order = next(c for c in result["checks"] if c["check"] == "timestamp order")  # eight days later: normal for a withdrawal
    assert order["result"] == "consistent" and not any(c["type"] == "delay_exceeds_window" for c in result["counter_evidence"])
    for bad in ({**dst, "status": "failed"}, {**dst, "timestamp": "2025-12-31T00:00:00+00:00"}):
        result = assess(src, bad, "arbitrum-one", "base", [], [], {}, ids)
        assert result["correlation_confidence"] != "High" and result["basis"] == "correlation"
    none = assess(src, dst, "arbitrum-one", "base", [], [], {}, [])
    assert (none["correlation_confidence"], none["basis"]) == ("Insufficient evidence", "correlation")


def test_symbol_alone_never_makes_two_tokens_the_same_asset():
    assert asset_identity("base", USDC_BASE, "USDC")["key"] == asset_identity("arbitrum-one", USDC_ARB.lower(), "x")["key"]
    bridged = asset_identity("arbitrum-one", FAKE, "USDC.e")
    assert bridged["key"] is None and "different asset" in bridged["identity"]
    assert "different asset" in asset_identity("base", FAKE, "USDC")["identity"]
    assert "unknown" in asset_identity("base", FAKE, "PEPE")["identity"]
    src = leg("arbitrum-one", USDC_ARB, "USDC", "2026-01-01T00:00:00+00:00")
    result = assess(src, leg("base", FAKE, "USDC", "2026-01-01T00:01:00+00:00"), "arbitrum-one", "base", [], [])
    kinds = {c["type"] for c in result["counter_evidence"]}
    assert "asset_identity_unproven" in kinds and "amount" not in {e["type"] for e in result["evidence"]}


@pytest.mark.parametrize("fails", [False, True])
def test_correlate_reads_receipts_and_reports_unreadable_ones(monkeypatch, fails):
    source, done = across()

    class Adapter:
        def __init__(self, network, tx, data):
            self.tx, self.data = leg(network, FAKE, "T", "2026-01-01T00:00:00+00:00"), data

        async def transaction(self, _):
            return self.tx

        async def rpc(self, method, params):
            assert method == "eth_getTransactionReceipt"
            if fails:
                raise ChainError("down")
            return self.data

    adapters = {"arbitrum-one": Adapter("arbitrum-one", "h", source), "base": Adapter("base", "h", done)}
    monkeypatch.setattr(crosschain, "get_adapter", adapters.__getitem__)
    result = asyncio.run(crosschain.correlate("arbitrum-one", "h", "base", "h"))
    check = next(c for c in result["checks"] if c["check"].endswith("message ID"))
    assert check["result"] == ("unknown" if fails else "matched")
    assert result["basis"] == ("correlation" if fails else "message ID")
    assert {a["side"] for a in result["assets"]} == {"source", "destination"}
