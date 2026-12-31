"""One wallet history, with case-sensitive issuers, NFTs and mixed settlement states."""
import asyncio
from types import SimpleNamespace

import pytest

from app.chains.base import transfer
from app.intel.profile import summarise
from app.intel.wallet_snapshot import volume

OWNER = "TA" + "b" * 32
PEER = "TS" + "x" * 32
TOKEN = "TH" + "k" * 32
EVM = "0x" + "aB" * 20


def row(i, amount="1", **fields):
    t = transfer("tron", str(i), from_address=PEER, to_address=OWNER, amount=amount, asset="XYZ",
                 contract=TOKEN, kind="token", status="success", address=OWNER)
    return {**t, **fields}


def test_case_sensitive_direction_is_not_a_payment_by_a_similar_address():
    for chain in ("tron", "solana", "bitcoin"):
        for sender, receiver, direction in [(OWNER.swapcase(), PEER, "related"),
                                            (PEER, OWNER.swapcase(), "related"),
                                            (OWNER.swapcase(), OWNER, "in")]:
            item = transfer(chain, "h", from_address=sender, to_address=receiver, address=OWNER,
                            amount="1", asset="X")
            assert item["direction"] == direction
    assert transfer("ethereum", "h", from_address=EVM, to_address=PEER, address=EVM.lower(),
                    amount="1", asset="ETH")["direction"] == "out"


def test_balance_backfill_preserves_case_sensitive_contracts_and_rejects_unsettled_rows(monkeypatch):
    from app.intel import profile

    asked = []

    async def history(*args):
        return [row(1, contract=EVM), row(2, contract=TOKEN), row(3, contract=TOKEN.swapcase()),
                row(4, status="pending"), row(5, contract="  "), row(6, contract=["invalid"])], {}

    async def balance(address):
        return {"token_balances_note": "Incomplete"}

    async def backfill(address, result, seen):
        asked.extend(seen)
        return result

    monkeypatch.setattr(profile, "collect_history", history)
    adapter = SimpleNamespace(balance=balance, add_tokens_seen=backfill)
    _, items, _ = asyncio.run(profile.balance_and_history(adapter, OWNER, 1))
    assert len(items) == 6
    assert asked == [(EVM.lower(), "XYZ"), (TOKEN, "XYZ"), (TOKEN.swapcase(), "XYZ")]


def test_symbol_does_not_join_different_contracts_or_the_native_asset():
    rows = [row(1, "2"), row(2, "4", contract=TOKEN.swapcase()), row(3, "8", contract=None, kind="native")]
    out = summarise(rows, OWNER)
    assert {(r["contract"], r["incoming"]) for r in out["volumes"]} == {
        (TOKEN, "2"), (TOKEN.swapcase(), "4"), (None, "8")}
    assets = out["counterparties"][0]["assets"]
    assert len(assets) == 3 and sorted(a["in"] for a in assets.values()) == ["2", "4", "8"]
    assert any(TOKEN in key for key in assets) and any(TOKEN.swapcase() in key for key in assets)


def test_hex_checksum_case_is_one_instrument_and_totals_keep_exact_units():
    big = "123456789012345678901234567890.01"
    out = summarise([row(1, big, contract=EVM), row(2, "0.09", contract=EVM.lower())], OWNER)
    asset, = out["volumes"]
    assert asset["incoming"] == big[:-2] + "10"
    assert out["counterparties"][0]["assets"]["XYZ"]["in"] == asset["incoming"]


def test_nft_zero_and_large_ids_survive_profile_and_snapshot():
    large = str(2**255 + 37)
    rows = [row(1, token_id=0, kind="nft"), row(2, token_id=large, kind="nft"),
            row(3, token_id="0", kind="nft")]
    out = summarise(rows, OWNER)
    assert {(r["token_id"], r["incoming"]) for r in out["volumes"]} == {("0", "2"), (large, "1")}
    assert len(out["counterparties"][0]["assets"]) == 2
    snapshot = volume(SimpleNamespace(id="tron", symbol="TRX"), rows, {"pages_fetched": 1}, OWNER)
    assert {r["token_id"] for r in snapshot["rows"]} == {"0", large}


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-1", "0", None, "", "garbage", "1e999999999"])
def test_invalid_or_unsettled_rows_stay_in_evidence_but_never_become_payments(bad):
    items = [row(1, bad), row(2, status="pending"), row(3, status="dropped"), row(4, status="reverted"),
             row(5, "4", status=None, from_address="known"), row(6, flags=["zero_value"])]
    out = summarise(items, OWNER)
    assert out["transfers_in_sample"] == 6 and out["transaction_count_in_sample"] == 6
    assert out["suspected_spam_in_sample"] == 1
    assert out["volumes"][0]["incoming"] == "4" and out["volumes"][0]["in_count"] == 1
    assert [c["address"] for c in out["counterparties"]] == ["known"]
    assert out["volume_exclusions"] == {"unsettled": 3, "invalid_amount": 1, "missing_identity": 0}


def test_incomplete_token_identity_cannot_inflate_native_totals_or_erase_a_counterparty():
    rows = [row(1, "2", kind="native", contract=None), row(2, "40", contract=None, from_address="unknown"),
            row(3, "5", kind="multi_token", token_id=None)]
    out = summarise(rows, OWNER)
    assert [r["incoming"] for r in out["volumes"]] == ["2"]
    assert out["volume_exclusions"]["missing_identity"] == 2
    assert {c["address"] for c in out["counterparties"]} == {PEER, "unknown"}
    assert next(c for c in out["counterparties"] if c["address"] == "unknown")["assets"] == {}


def test_case_distinct_base58_peer_is_still_visible_in_downstream_panels():
    from app.intel import exposure_breakdown, funding
    peer = OWNER.swapcase()
    tx = row(1, from_address=peer, timestamp="2026-01-01T00:00:00Z")
    out = row(2, direction="out", from_address=OWNER, to_address=peer, timestamp="2026-01-01T00:05:00Z")
    labels = {peer: [{"category": "exchange", "label": "Test service"}]}
    assert funding.first_funder([tx], OWNER, True, {}, {})["address"] == peer
    assert funding.destination_priority([out], OWNER, {}, {})["destinations"][0]["address"] == peer
    assert funding.exchange_endpoints([out], OWNER, labels)[0]["address"] == peer
    assert exposure_breakdown.breakdown([tx], OWNER, {}, {}, {})["source_of_funds"]["XYZ"]["total"] == 1
