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


@pytest.mark.parametrize("arrival, matched, level", [("2025-12-31T23:59:58+00:00", True, "High"), ("2025-12-31T23:59:58+00:00", False, "Insufficient evidence"), ("2025-12-31T23:58:30+00:00", True, "Insufficient evidence")])
def test_block_clocks_that_differ_by_seconds_do_not_undo_a_matched_id(arrival, matched, level):
    """Real Across fills on Arbitrum carried an earlier block time than the deposit on Optimism (2026-12-25)."""
    src, dst = leg("arbitrum-one", USDC_ARB, "USDC", "2026-01-01T00:00:00+00:00"), leg("base", USDC_BASE, "USDC", arrival, "99")
    result = assess(src, dst, "arbitrum-one", "base", [], [], {}, rows(across()) if matched else [])
    assert result["correlation_confidence"] == level and any(c["type"] == "time_inverted" for c in result["counter_evidence"]), "the difference is still shown"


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


# Public chain data, not a fixture: the TransactionDeposited log of Ethereum transaction
# 0x796c3877293d2688b9b4674d6cd3e232a0bc81ddaa06522b456ded0df30819dc and the OP Mainnet transaction it became.
DEPOSIT_L2 = "0xec209629e2fcade525eb46bba70feeaf77d40663ec36dc7665e92f661bcdd5aa"
DEPOSIT_LOG = {
    "address": "0xbeb5fc579115071764c7423a4f12edde41f106ed",
    "blockHash": "0x285cb0a25bb3789adafa62cbdad3f3ffd456e42d8cdfcf5c997a214e7c8c043f",
    "logIndex": "0x170",
    "topics": [b.T_L2_DEPOSIT, *("0x" + t for t in (
        "00000000000000000000000036bde71c97b33cc4729cf772ae268934f7ab70b2",
        "0000000000000000000000004200000000000000000000000000000000000007",
        "0000000000000000000000000000000000000000000000000000000000000000"))],
    "data": ("0x"
             "0000000000000000000000000000000000000000000000000000000000000020"
             "00000000000000000000000000000000000000000000000000000000000001ed"
             "000000000000000000000000000000000000000000000000299f5865c53505d7"
             "000000000000000000000000000000000000000000000000299f5865c53505d7"
             "000000000007e93a00d764ad0b00010000000000000000000000000000000000"
             "00000000000000000000044c0900000000000000000000000099c9fc46f92e8a"
             "1c0dec1b1747d010903e884be100000000000000000000000042000000000000"
             "0000000000000000000000001000000000000000000000000000000000000000"
             "0000000000299f5865c53505d700000000000000000000000000000000000000"
             "00000000000000000000030d4000000000000000000000000000000000000000"
             "000000000000000000000000c000000000000000000000000000000000000000"
             "000000000000000000000000a41635f5fd00000000000000000000000008b00c"
             "eee2fb66029b53d76110b19eeaabfd1e650000000000000000000000005b5c62"
             "f6140fdc5fc19105dccd89dfb1b4d66429000000000000000000000000000000"
             "000000000000000000299f5865c53505d7000000000000000000000000000000"
             "0000000000000000000000000000000080000000000000000000000000000000"
             "0000000000000000000000000000000000000000000000000000000000000000"
             "0000000000000000000000000000000000000000000000000000000000000000"),
}


def deposit(log_change=None, l2=DEPOSIT_L2, status="0x1", kind="0x7e"):
    done = {**receipt(status=status), "type": kind, "transactionHash": l2}
    return receipt({**DEPOSIT_LOG, **(log_change or {})}), done


def test_op_deposit_hash_is_derived_from_the_l1_log():
    row, = rows(deposit(), "ethereum", "optimism")
    assert (row["result"], row["id"]) == ("matched", DEPOSIT_L2)
    assert rows(deposit(status="0x0"), "ethereum", "optimism")[0]["result"] == "included, call failed"


@pytest.mark.parametrize(("pair", "network", "result"), [
    (deposit(l2=HASH), "optimism", "different"),
    (deposit({"logIndex": "0x171"}), "optimism", "different"),           # another log position, another hash
    (deposit(kind="0x2"), "optimism", "not matched"),                     # not a deposit transaction
    (deposit(), "base", "not matched"),                                   # that portal serves OP Mainnet only
    (deposit({"address": FAKE}), "optimism", "not matched"),
    (deposit({"blockHash": None}), "optimism", "not matched"),
    (deposit({"logIndex": "<img>"}), "optimism", "not matched"),
    (deposit({"data": "0x" + word(32) + word(4) + word(0)}), "optimism", "not matched"),
])
def test_op_deposit_negatives(pair, network, result):
    found = rows(pair, "ethereum", network)
    assert found[0]["result"] == result and "<img" not in str(found)


def test_op_deposit_failed_or_missing_receipt():
    source, done = deposit()
    assert rows(({**source, "status": "0x0"}, done), "ethereum", "optimism")[0]["result"] == "not matched"
    assert rows((source, None), "ethereum", "optimism")[0]["result"] == "unknown"


V2 = b.CCTP_V2_TRANSMITTER


def burn(amount=100, fee=0, hook="", expiry=0):
    body = "00000001" + "".join(word(v) for v in (USDC_ARB, USER, amount, USER, 5, fee, expiry)) + hook
    return body


def cctp2(sent_bodies=None, done_bodies=None, emitter_src=V2, emitter_dst=V2, source_domain=3):
    sent_bodies = sent_bodies or [burn()]
    done_bodies = done_bodies or [burn(fee=4, expiry=9)]
    messenger = word(b.CCTP_V2_MESSENGER)

    def dynamic(raw):
        return word(len(raw) // 2) + raw + "0" * (-len(raw) % 64)

    def sent(body):
        message = "".join(f"{v:08x}" for v in (1, source_domain, 6)) + word(0) + messenger * 2 + word(0) + "0" * 16 + body
        return {"address": emitter_src, "topics": [b.T_CCTP_SENT], "data": "0x" + word(32) + dynamic(message)}

    def done(body, nonce):
        return {"address": emitter_dst, "topics": [b.T_CCTP2_RECEIVED, "0x" + word(USER), "0x" + word(nonce), "0x" + word(2000)],
                "data": "0x" + word(source_domain) + messenger + word(96) + dynamic(body)}

    return receipt(*map(sent, sent_bodies)), receipt(*(done(body, i + 1) for i, body in enumerate(done_bodies)))


def test_cctp_v2_same_contents_reports_the_fee_and_is_not_called_an_id_match():
    row, = rows(cctp2())
    assert row["result"] == "same message contents"
    assert "Fee taken on the destination: 4 " in row["detail"] and "cannot be told apart" in row["detail"]
    two = rows(cctp2([burn(), burn(amount=7)], [burn(amount=7, fee=1)]))
    assert two[0]["result"] == "same message contents"


@pytest.mark.parametrize(("pair", "result"), [
    (cctp2(done_bodies=[burn(amount=101)]), "different"),
    (cctp2(done_bodies=[burn(hook="ab")]), "different"),
    (cctp2([burn()] * 2, [burn()] * 2), "ambiguous"),   # identical twin messages
    (cctp2([burn()] * 2, [burn()]), "ambiguous"),
    (cctp2(done_bodies=[burn()] * 2), "ambiguous"),
    (cctp2(emitter_src=FAKE), "not matched"),
    (cctp2(emitter_dst=FAKE), "not matched"),
    (cctp2(source_domain=2), "not matched"),                  # message claims another domain
    (cctp2(sent_bodies=["00000001"]), "not matched"),         # malformed burn body
    ((receipt(*cctp2()[0]["logs"], status="0x0"), cctp2()[1]), "not matched"),
    ((cctp2()[0], None), "unknown"),
    ((cctp2()[0], receipt(*cctp2()[1]["logs"], *[{}] * 500)), "unknown"),
])
def test_cctp_v2_negatives(pair, result):
    assert [r["result"] for r in rows(pair)] == [result]


def test_cctp_v2_is_never_above_medium():
    src = leg("arbitrum-one", USDC_ARB, "USDC", "2026-01-01T00:00:00+00:00")
    dst = leg("base", USDC_BASE, "USDC", "2026-01-01T00:20:00+00:00", "99")
    ids = rows(cctp2())
    labels = [{"address": FAKE, "labels": ["CCTP"], "entities": ["Circle"], "classifications": [], "sources": ["x"],
               "verified_hyperlane_mailbox": False}]
    for bridges in ([], labels):
        result = assess(src, dst, "arbitrum-one", "base", bridges, bridges, {}, ids)
        assert (result["correlation_confidence"], result["basis"]) == ("Medium", "correlation")
        assert "cannot be told apart" in result["rationale"]
    assert any(c["check"] == "Circle CCTP v2 message contents" for c in result["checks"])
    early = {**dst, "timestamp": "2025-12-31T00:00:00+00:00"}
    assert assess(src, early, "arbitrum-one", "base", labels, labels, {}, ids)["correlation_confidence"] == "Low"


# Public chain data, not a fixture: PacketSent of OP Mainnet transaction
# 0xfefbc088304f27b7b60fab35949acd24edd3bc5b34e0606459303fe95339a671 and PacketDelivered of Ethereum transaction
# 0x725372d4e6f9e5452722d3cd770f3845257310be60f398b6fe193de88ce785df.
LZ_GUID = "guid 0xd81310ce1f5053a963469cb46b356c86d08de99c165c2ffc546f4d98345888fc"
LZ_SENT_DATA = ("0x" + "".join(word(v) for v in (96, 288, "0x1322871e4ab09bc7f5717189434f97bbd9546e95", 153))
                + "0100000000000015430000759f000000000000000000000000e0080d2f853ecddbd81a643dc10da075df26fd3f"
                  "00007595000000000000000000000000e0080d2f853ecddbd81a643dc10da075df26fd3f"
                  "d81310ce1f5053a963469cb46b356c86d08de99c165c2ffc546f4d98345888fc"
                  "00000000000000000000000043c2307180af953b16273e0507c51ca26b8de358000000067ed7f92f"
                + "0" * 14 + word(22) + "0003010011010000000000000000000000000002981000000000000000000000")
LZ_DONE_WORDS = [30111, "0xe0080d2f853ecddbd81a643dc10da075df26fd3f", 0x1543, "0xe0080d2f853ecddbd81a643dc10da075df26fd3f"]


def lz(nonce=0x1543, src_emitter=b.LZ_ENDPOINT, dst_emitter=b.LZ_ENDPOINT, data=LZ_SENT_DATA):
    words = [*LZ_DONE_WORDS[:2], nonce, LZ_DONE_WORDS[3]]
    sent = {"address": src_emitter, "topics": [b.T_LZ_SENT], "data": data}
    return receipt(sent), receipt(log(dst_emitter, b.T_LZ_DELIVERED, data=words))


def test_layerzero_guid_is_worked_out_again_from_a_real_delivery():
    row, = rows(lz(), "optimism", "ethereum")
    assert (row["result"], row["id"]) == ("matched", LZ_GUID)
    source, done = lz()
    other = {**source["logs"][0], "data": LZ_SENT_DATA.replace("0000000000001543", "0000000000001544")}
    assert rows((receipt(other), done), "optimism", "ethereum")[0]["result"] == "not matched"  # GUID not its packet's
    second = lz(nonce=0x1544)[1]["logs"][0]
    two = rows((source, receipt(second, done["logs"][0])), "optimism", "ethereum")
    assert (two[0]["result"], two[0]["id"]) == ("matched", LZ_GUID)  # two packets: only the same one pairs
    assert rows((source, receipt(done["logs"][0], done["logs"][0])), "optimism", "ethereum")[0]["result"] == "ambiguous"


@pytest.mark.parametrize(("pair", "src", "dst", "result"), [
    (lz(nonce=0x1544), "optimism", "ethereum", "different"),
    (lz(), "optimism", "base", "different"),                        # delivered elsewhere: another GUID there
    (lz(), "base", "ethereum", "not matched"),                      # packet claims another source endpoint
    (lz(src_emitter=FAKE), "optimism", "ethereum", "not matched"),
    (lz(dst_emitter=FAKE), "optimism", "ethereum", "not matched"),
    (lz(), "sonic", "ethereum", "not matched"),                     # no endpoint recorded for this network
    (lz(data=LZ_SENT_DATA[:300]), "optimism", "ethereum", "not matched"),
    (lz(data="0x" + word(96) + word(0) * 2 + word(4) + word(1)), "optimism", "ethereum", "not matched"),
    ((receipt(*lz()[0]["logs"], status="0x0"), lz()[1]), "optimism", "ethereum", "not matched"),
    ((lz()[0], receipt(*lz()[1]["logs"], status="0x0")), "optimism", "ethereum", "not matched"),
    ((lz()[0], None), "optimism", "ethereum", "unknown"),
])
def test_layerzero_negatives(pair, src, dst, result):
    assert [r["result"] for r in rows(pair, src, dst)] == [result]


ARB_CORE, ARB_BRIDGE, ARB_WH = b.WORMHOLE_NETWORKS["arbitrum-one"]
BASE_BRIDGE = b.WORMHOLE_NETWORKS["base"][1]


def wh(sequences=(9,), redeemed=9, to_chain=30, sender=ARB_BRIDGE, chain=ARB_WH, emitter=ARB_BRIDGE, core=ARB_CORE,
       bridge=BASE_BRIDGE, kind=1):
    payload = f"{kind:02x}" + word(100) + word(USDC_ARB) + "0017" + word(USER) + f"{to_chain:04x}" + word(0)
    padded = payload + "0" * (-len(payload) % 64)
    published = [{"address": core, "topics": [b.T_WH_PUBLISHED, "0x" + word(sender)],
                  "data": "0x" + word(n) + word(0) + word(128) + word(1) + word(len(payload) // 2) + padded}
                 for n in sequences]
    return receipt(*published), receipt(log(bridge, b.T_WH_REDEEMED, [chain, emitter, redeemed]))


@pytest.mark.parametrize("kind", [1, 3])
def test_wormhole_redemption_of_the_same_message_matches(kind):
    row, = rows(wh(kind=kind))
    assert row["result"] == "matched" and row["id"] == f"chain 23 emitter 0x{word(ARB_BRIDGE)} sequence 9"
    two = rows(wh(sequences=(8, 9)))
    assert (two[0]["result"], two[0]["id"].split()[-1]) == ("matched", "9")


@pytest.mark.parametrize(("pair", "result"), [
    (wh(redeemed=10), "different"),
    (wh(chain=2), "different"),                  # another emitter chain
    (wh(emitter=FAKE), "different"),             # another emitter address
    (wh(sender=FAKE), "different"),              # not published by the Token Bridge
    (wh(to_chain=2), "different"),               # the transfer names another destination chain
    (wh(kind=2), "different"),                   # not a transfer payload
    (wh(core=FAKE), "not matched"),
    (wh(bridge=FAKE), "not matched"),
    ((wh()[0], receipt()), "not matched"),       # no TransferRedeemed, so no match
    ((wh()[0], receipt(*wh()[1]["logs"], status="0x0")), "not matched"),
    ((receipt(*wh()[0]["logs"], status="0x0"), wh()[1]), "not matched"),
    ((wh()[0], None), "unknown"),
    (wh(sequences=(9, 9)), "ambiguous"),
])
def test_wormhole_negatives(pair, result):
    assert [r["result"] for r in rows(pair)] == [result]


@pytest.mark.parametrize("data", ["0x12", "0x" + word(9) + word(0) + word(9999) + word(1),
                                  "0x" + word(9) + word(0) + word(128) + word(1) + word(1) + "01" + "0" * 62])
def test_wormhole_malformed_publication_is_ignored(data):
    source, done = wh()
    source["logs"][0]["data"] = data
    assert b.decode_receipt("arbitrum-one", source)["malformed"] == 1
    assert rows((source, done))[0]["result"] == "not matched"


# Public chain data, not fixtures. ETH deposit: Ethereum transaction
# 0x4083a79bf0fd44d87869d7ea93ecf437690ebed7d40b026ff5c699995bcb5fe6 became ARB_ETH_L2. Retryable: Ethereum transaction
# 0x5ed69f3cd7bdfbe67f93df9908a2256d0d002902e8ddb0a9363ea343d8af7669 created ticket ARB_TICKET, executed by ARB_EXECUTION.
# Withdrawal: Arbitrum transaction 0x8edd7c17624dc042c38cecc9d563ac54a0b9c6b3425dc16795cd8b6b7b81d4b9, executed by
# Ethereum transaction 0xe34b066c837440a4c50425cd21f19f0949dd22170085199eab798c4c85dd9b87.
ARB_ETH_L2 = "0x79106b20f2a68aebe9d4bf20a2a74cb3ab15ce9496838094d86c427834874aae"
ARB_TICKET = "0xa5ea58a8320c9f3a0d9401265b693d10bde5a67a549d53582a4f5d3262d1c797"
ARB_EXECUTION = "0x69f3d318b12ef6a644186df03323447c94dd4160105fbc9c4a55e6dea5fbd115"
ARB_ETH_NUMBER = 2658619
ARB_ETH_BRIDGE_DATA = ("0x0000000000000000000000004dbd4fc535ac27206064b68ffcf827b0a60bab3f"
    "000000000000000000000000000000000000000000000000000000000000000c"
    "000000000000000000000000f349fae9b5870147ff813ba141d1ba2e10c76bc2"
    "4d77b5861944782f457e0b5a237d88f19c76a28ec42b0cc629e6927f71470770"
    "0000000000000000000000000000000000000000000000000000000008c445d5"
    "000000000000000000000000000000000000000000000000000000006b2cecef")
ARB_ETH_INBOX_DATA = ("0x0000000000000000000000000000000000000000000000000000000000000020"
    "0000000000000000000000000000000000000000000000000000000000000034"
    "e238fae9b5870147ff813ba141d1ba2e10c75ab1000000000000000000000000"
    "000000000000000000000000002b54bfd9ef5aef000000000000000000000000")
ARB_RETRY_NUMBER = 2658622
ARB_RETRY_BRIDGE_DATA = ("0x0000000000000000000000004dbd4fc535ac27206064b68ffcf827b0a60bab3f"
    "0000000000000000000000000000000000000000000000000000000000000009"
    "000000000000000000000000d297fa914353c44b2e33ebe05f21846f1048cfeb"
    "2027f1cd84c42ed79ecda11e800e99ab1d5f5296baace9d98973914deeea5e88"
    "0000000000000000000000000000000000000000000000000000000007b9e939"
    "000000000000000000000000000000000000000000000000000000006b2cee1b")
ARB_RETRY_INBOX_DATA = ("0x0000000000000000000000000000000000000000000000000000000000000020"
    "0000000000000000000000000000000000000000000000000000000000000164"
    "000000000000000000000000e35e9842fceaca96570b734083f4a58e8f7c5f2a"
    "0000000000000000000000000000000000000000000000000000000000000000"
    "00000000000000000000000000000000000000000000000000470de4df820000"
    "000000000000000000000000000000000000000000000000002386f26fc10000"
    "00000000000000000000000007ae8551be970cb1cca11dd7a11f47ae82e70e67"
    "00000000000000000000000007ae8551be970cb1cca11dd7a11f47ae82e70e67"
    "00000000000000000000000000000000000000000000000000000000001e8480"
    "000000000000000000000000000000000000000000000000000000012a05f200"
    "0000000000000000000000000000000000000000000000000000000000000044"
    "493a4f84fd87440d48a4b7a603cae3605bced55f2ac742442f784f1318db6136"
    "f87c95f900000000000000000000000000000000000000000000000000000000"
    "0000000000000000000000000000000000000000000000000000000000000000")
ARB_L1_GATEWAY, ARB_L2_GATEWAY = "0xa3a7b6f88361f48403514059f1f16c8e78d60eec", "0x09e9222e96e7b4ae2a407b98d48e330053351eee"
ARB_MESSAGE_HASH, ARB_POSITION = "0x2a27005dfa6d99e9b21e4ed8219d51662053af041a1c49367cf447c8c1c55a1d", 168943
ARB_SENT_DATA = ("0x00000000000000000000000009e9222e96e7b4ae2a407b98d48e330053351eee"
    "000000000000000000000000000000000000000000000000000000001fd49baa"
    "0000000000000000000000000000000000000000000000000000000001969a69"
    "000000000000000000000000000000000000000000000000000000006b234c62"
    "0000000000000000000000000000000000000000000000000000000000000000"
    "00000000000000000000000000000000000000000000000000000000000000c0"
    "0000000000000000000000000000000000000000000000000000000000000124"
    "2e567b36000000000000000000000000514910771af9ca656af840dff83e8264"
    "ecf986ca000000000000000000000000823de6b63f9cb010cbb58951c90eea30"
    "bf02bd36000000000000000000000000823de6b63f9cb010cbb58951c90eea30"
    "bf02bd3600000000000000000000000000000000000000000000001b27dba5c0"
    "cf1994e700000000000000000000000000000000000000000000000000000000"
    "000000a000000000000000000000000000000000000000000000000000000000"
    "0000006000000000000000000000000000000000000000000000000000000000"
    "0000b9b200000000000000000000000000000000000000000000000000000000"
    "0000004000000000000000000000000000000000000000000000000000000000"
    "0000000000000000000000000000000000000000000000000000000000000000")


def arb_deposit(l2=ARB_ETH_L2, kind="0x64", status="0x1", retryable=False, bridge=b.ARB_BRIDGE, inbox=b.ARB_INBOX, number=None,
                data=None, bridge_data=None, done_logs=()):
    n, bridge_default, inbox_default = ((ARB_RETRY_NUMBER, ARB_RETRY_BRIDGE_DATA, ARB_RETRY_INBOX_DATA) if retryable
                                        else (ARB_ETH_NUMBER, ARB_ETH_BRIDGE_DATA, ARB_ETH_INBOX_DATA))
    sent = receipt({**log(bridge, b.T_ARB_MESSAGE, [n, 0]), "data": bridge_data or bridge_default},
                   {**log(inbox, b.T_ARB_INBOX, [number or n]), "data": data or inbox_default})
    return sent, {**receipt(*done_logs, status=status), "type": kind, "transactionHash": l2}


def arb_rows(pair, ticket=None):
    return b.match_ids(b.decode_receipt("ethereum", pair[0]), b.decode_receipt("arbitrum-one", pair[1], ticket=ticket),
                       "ethereum", "arbitrum-one")


REDEEM = log(b.ARB_RETRYABLE, b.T_ARB_REDEEM, [ARB_TICKET, ARB_EXECUTION, 0], [0, USER, 0, 0])


def test_arbitrum_deposit_hashes_are_worked_out_from_real_ethereum_logs():
    row, = arb_rows(arb_deposit())
    assert (row["result"], row["id"]) == ("matched", ARB_ETH_L2)
    row, = arb_rows(arb_deposit(ARB_TICKET, "0x69", retryable=True, done_logs=[REDEEM]))
    assert (row["result"], row["id"]) == ("matched", ARB_TICKET)
    assert "does not execute it" in row["detail"] and ARB_EXECUTION in row["detail"]
    row, = arb_rows(arb_deposit(ARB_TICKET, "0x69", retryable=True))
    assert "No execution was scheduled" in row["detail"]


def test_arbitrum_retryable_execution_is_named_apart_from_its_creation():
    pair = arb_deposit(ARB_EXECUTION, "0x68", retryable=True)
    row, = arb_rows(pair, ARB_TICKET)
    assert row["result"] == "matched" and "executed the retryable ticket" in row["detail"]
    failed, = arb_rows(arb_deposit(ARB_EXECUTION, "0x68", "0x0", retryable=True), ARB_TICKET)
    assert failed["result"] == "included, call failed" and "A later one may succeed" in failed["detail"]
    assert arb_rows(pair)[0]["result"] == "unknown"                    # ticket number not read
    assert arb_rows(pair, HASH)[0]["result"] == "different"            # another ticket
    request, = arb_rows(arb_deposit(HASH, "0x2", retryable=True, done_logs=[REDEEM]))  # a user's call that only asks for it
    assert request["result"] == "not matched" and ARB_EXECUTION in request["detail"]


@pytest.mark.parametrize(("pair", "result"), [
    (arb_deposit(HASH), "different"),
    (arb_deposit(kind="0x2"), "not matched"),
    (arb_deposit(status="0x0"), "included, call failed"),
    (arb_deposit(ARB_TICKET, "0x69", "0x0", retryable=True), "included, call failed"),
    (arb_deposit(bridge=FAKE), "not matched"),
    (arb_deposit(inbox=FAKE), "not matched"),
    (arb_deposit(number=5), "not matched"),                                            # no Bridge log with that number
    (arb_deposit(data=ARB_ETH_INBOX_DATA.replace("e238fae9", "e238fae8")), "not matched"),  # not what the Bridge hashed
    (arb_deposit(data="0x12"), "not matched"),
    (arb_deposit(bridge_data=ARB_ETH_BRIDGE_DATA.replace(word(12), word(3))), "not matched"),  # another message type
    ((receipt(*arb_deposit()[0]["logs"], status="0x0"), arb_deposit()[1]), "not matched"),
    ((arb_deposit()[0], None), "unknown"),
    ((arb_deposit()[0], {**arb_deposit(HASH, "0x2")[1], "logs": [{}] * 501}), "unknown"),
])
def test_arbitrum_deposit_negatives(pair, result):
    assert [r["result"] for r in arb_rows(pair)] == [result]


def arb_withdrawal(position=ARB_POSITION, outbox=b.ARB_OUTBOX, sender=ARB_L2_GATEWAY, to=ARB_L1_GATEWAY, arb_sys=b.ARB_SYS, times=1):
    sent = {**log(arb_sys, b.T_ARB_SENT, [ARB_L1_GATEWAY, ARB_MESSAGE_HASH, ARB_POSITION]), "data": ARB_SENT_DATA}
    return receipt(sent), receipt(*[log(outbox, b.T_ARB_EXECUTED, [to, sender, 0], [position])] * times)


def test_arbitrum_withdrawal_matches_by_its_real_position():
    row, = rows(arb_withdrawal(), "arbitrum-one", "ethereum")
    assert (row["result"], row["id"]) == ("matched", f"position {ARB_POSITION}")
    assert "not which tokens it moved" in row["detail"]


@pytest.mark.parametrize(("pair", "result"), [
    (arb_withdrawal(position=ARB_POSITION + 1), "started, not finalised"),
    ((arb_withdrawal()[0], receipt()), "started, not finalised"),
    (arb_withdrawal(outbox=FAKE), "started, not finalised"),
    (arb_withdrawal(sender=FAKE), "different"),
    (arb_withdrawal(to=FAKE), "different"),
    (arb_withdrawal(arb_sys=FAKE), "not matched"),
    (arb_withdrawal(times=2), "ambiguous"),
    ((receipt(*arb_withdrawal()[0]["logs"] * 2), arb_withdrawal()[1]), "ambiguous"),
    ((receipt(*arb_withdrawal()[0]["logs"], status="0x0"), arb_withdrawal()[1]), "not matched"),
    ((arb_withdrawal()[0], None), "unknown"),
    ((arb_withdrawal()[0], receipt(*[{}] * 501)), "unknown"),
    ((receipt(log(b.ARB_SYS, b.T_ARB_OLD_SENT, [USER, 1, 2], [USER, 0, 0, 0, 0, 0, 0])), arb_withdrawal()[1]), "unknown"),  # before Nitro
])
def test_arbitrum_withdrawal_negatives(pair, result):
    assert [r["result"] for r in rows(pair, "arbitrum-one", "ethereum")] == [result]


def test_two_withdrawals_finalised_together_still_match():
    other = "0x" + "cd" * 32
    sent, done = withdrawal("final")
    for logs, topic in ((sent["logs"], b.T_PASSED), (done["logs"], b.T_FINALIZED)):
        logs.append({k: ([t.replace(HASH, other) for t in v] if k == "topics" else v.replace(HASH[2:], other[2:]))
                     for k, v in logs[0].items()})
        assert logs[1]["topics"][0] == topic
    assert rows((sent, done), "base", "ethereum")[0]["result"] == "matched"


@pytest.mark.parametrize("fails", [False, True])
def test_receipt_reader_asks_for_the_ticket_of_an_execution_only(fails):
    asked = []

    class Adapter:
        async def rpc(self, method, params):
            asked.append(method)
            if method == "eth_getTransactionReceipt":
                return arb_deposit(ARB_EXECUTION, "0x68")[1]
            if fails:
                raise ChainError("down")
            return {"ticketId": ARB_TICKET}

    event, = asyncio.run(crosschain._receipt_ids(Adapter(), "arbitrum-one", ARB_EXECUTION))["events"]
    assert event["id"] == (None if fails else ARB_TICKET)
    asyncio.run(crosschain._receipt_ids(Adapter(), "ethereum", ARB_EXECUTION))
    assert asked == ["eth_getTransactionReceipt", "eth_getTransactionByHash", "eth_getTransactionReceipt"]
