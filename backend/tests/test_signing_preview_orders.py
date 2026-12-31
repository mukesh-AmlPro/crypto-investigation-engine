"""S4.13.04: marketplace orders (Seaport OrderComponents) in the pre-signing preview. Invented addresses (TEST FIXTURE)."""
from test_signing_preview import CONTRACT, ME, NOW, SPENDER, TOKEN, codes, one, preview, typed  # noqa: F401

NFT = "0x" + "4e" * 20
ITEM = "uint8 itemType,address token,uint256 identifierOrCriteria,uint256 startAmount,uint256 endAmount"
TYPES = {"OrderComponents": "address offerer,address zone,OfferItem[] offer,ConsiderationItem[] consideration,uint8 orderType,"
                            "uint256 startTime,uint256 endTime,bytes32 zoneHash,uint256 salt,bytes32 conduitKey,uint256 counter",
         "OfferItem": ITEM, "ConsiderationItem": ITEM + ",address recipient"}
ZERO = "0x" + "0" * 40


def item(kind, token, ident, start, end=None, recipient=None):
    out = {"itemType": kind, "token": token, "identifierOrCriteria": str(ident), "startAmount": str(start), "endAmount": str(end if end is not None else start)}
    return {**out, "recipient": recipient} if recipient else out


def order(offer, consideration, end=NOW + 3600, offerer=ME):
    message = {"offerer": offerer, "zone": ZERO, "offer": offer, "consideration": consideration, "orderType": 0, "startTime": NOW - 60,
               "endTime": end, "zoneHash": "0x" + "0" * 64, "salt": "1", "conduitKey": "0x" + "0" * 64, "counter": "0"}
    return typed("OrderComponents", message, CONTRACT, **TYPES)


def texts(out):
    return " ".join(e["text"] for e in out["effects"])


def test_an_ordinary_listing_is_decoded_with_price_and_fee():
    out = preview(typed=order([item(2, NFT, 7, 1)], [item(0, ZERO, 0, 10 ** 18, recipient=ME), item(0, ZERO, 0, 25 * 10 ** 15, recipient=SPENDER)]),
                  sender=ME)
    assert "unknown_message" not in codes(out) and "order_pays_maker_nothing" not in codes(out)
    assert one(out, "signed_order")["severity"] == "high"
    words = texts(out)
    assert f"offers nft number 7 of collection {NFT.lower()}" in words.lower()
    assert "(the order maker)" in words and SPENDER.lower() in words.lower()


def test_an_order_that_pays_the_maker_nothing_is_critical():
    out = preview(typed=order([item(2, NFT, 7, 1), item(1, TOKEN, 0, 5000)], [item(0, ZERO, 0, 1, recipient=SPENDER)]), sender=ME)
    assert one(out, "order_pays_maker_nothing")["severity"] == "critical"
    assert SPENDER.lower() in {a["address"].lower() for a in out["addresses"]}


def test_collection_wide_offer_other_wallet_and_long_validity():
    out = preview(typed=order([item(4, NFT, 0, 1)], [item(1, TOKEN, 0, 9, recipient=SPENDER)], end=NOW + 400 * 86400), sender=TOKEN)
    assert {"collection_wide_offer", "other_owner", "long_validity", "order_pays_maker_nothing"} <= codes(out)
    assert "any NFT of collection" in texts(out)


def test_a_dutch_auction_amount_is_shown_as_a_range():
    out = preview(typed=order([item(2, NFT, 1, 1)], [item(1, TOKEN, 0, 100, 50, recipient=ME)]))
    assert "100 falling or rising to 50 smallest units" in texts(out)


def test_an_undefined_item_type_is_not_read_as_understood():
    out = preview(typed=order([item(9, NFT, 1, 1)], [item(0, ZERO, 0, 1, recipient=ME)]))
    assert "batch_not_fully_read" in codes(out) and out["decoding"] == "partial"


def test_an_unknown_conduit_is_named_and_opensea_or_none_is_not():
    from app.intel.signing_preview import OPENSEA_CONDUIT_KEY
    listing = ([item(2, NFT, 7, 1)], [item(0, ZERO, 0, 10 ** 18, recipient=ME)])
    for key, flagged in (("0x" + "0" * 64, False), (OPENSEA_CONDUIT_KEY, False), ("0x" + "ab" * 32, True)):
        t = order(*listing)
        t["message"]["conduitKey"] = key
        out = preview(typed=t, sender=ME)
        assert ("unknown_conduit" in codes(out)) is flagged, key
    assert one(out, "unknown_conduit")["evidence"]["conduit_key"] == "0x" + "ab" * 32
