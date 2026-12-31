"""S4.13.04: Blur-style marketplace orders in the pre-signing preview. Invented addresses (TEST FIXTURE)."""
from test_signing_preview import CONTRACT, ME, NOW, SPENDER, TOKEN, codes, one, preview, typed  # noqa: F401

NFT, ZERO = "0x" + "4e" * 20, "0x" + "0" * 40
TYPES = {"Order": "address trader,uint8 side,address matchingPolicy,address collection,uint256 tokenId,uint256 amount,address paymentToken,"
                  "uint256 price,uint256 listingTime,uint256 expirationTime,Fee[] fees,uint256 salt,bytes extraParams,uint256 nonce",
         "Fee": "uint16 rate,address recipient"}


def order(side=1, price=10 ** 18, fees=((250, SPENDER),), end=NOW + 3600, trader=ME, payment=ZERO):
    message = {"trader": trader, "side": side, "matchingPolicy": CONTRACT, "collection": NFT, "tokenId": "7", "amount": "1",
               "paymentToken": payment, "price": str(price), "listingTime": NOW - 60, "expirationTime": end,
               "fees": [{"rate": r, "recipient": who} for r, who in fees], "salt": "1", "extraParams": "0x", "nonce": "0"}
    return typed("Order", message, CONTRACT, **TYPES)


def texts(out):
    return " ".join(e["text"] for e in out["effects"]).lower()


def test_an_ordinary_listing_is_decoded_with_price_and_fee():
    out = preview(typed=order(), sender=ME)
    assert "unknown_message" not in codes(out) and "order_pays_maker_nothing" not in codes(out)
    assert one(out, "signed_order")["severity"] == "high"
    words = texts(out)
    assert f"offers nft number 7 of collection {NFT}" in words and "1 eth" in words and "2.5% of the price as a fee" in words


def test_a_free_or_all_fee_listing_is_critical():
    for out in (preview(typed=order(price=0), sender=ME), preview(typed=order(fees=((9000, SPENDER), (1000, TOKEN))), sender=ME)):
        assert one(out, "order_pays_maker_nothing")["severity"] == "critical"
    assert SPENDER.lower() in {a["address"].lower() for a in preview(typed=order(price=0))["addresses"]}


def test_a_bid_is_not_called_a_give_away_and_other_wallet_and_validity_are_said():
    out = preview(typed=order(side=0, price=5, payment=TOKEN, end=NOW + 400 * 86400), sender=SPENDER)
    assert "order_pays_maker_nothing" not in codes(out) and {"other_owner", "long_validity"} <= codes(out)
    assert "offers to pay 5 smallest units" in texts(out)


def test_an_undefined_side_is_partly_read_not_understood():
    out = preview(typed=order(side=3))
    assert "batch_not_fully_read" in codes(out) and out["decoding"] == "partial"
