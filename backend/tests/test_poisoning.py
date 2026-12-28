from app.intel import poisoning
from app.intel import account_clustering as ac

ME = "0x" + "1" * 40
REAL = "0xabcd" + "5" * 32 + "9f9f"
FAKE = "0xabcd" + "7" * 32 + "9f9f"
OTHER = "0x" + "3" * 40


def row(direction, cp, amount, h):
    return {"direction": direction, "from_address": cp if direction == "in" else ME,
            "to_address": ME if direction == "in" else cp, "amount": amount, "status": "success", "tx_hash": h}


def test_lookalike_and_zero_value_rows_are_flagged_not_removed():
    items = [row("out", REAL, "500", "0x1"), row("out", REAL, "300", "0x2"), row("in", FAKE, "0.00001", "0x3"),
             row("in", OTHER, "0", "0x4"), row("in", OTHER, "2", "0x5")]
    assert poisoning.annotate(ME, items) == 2
    assert items[2]["flags"] == ["lookalike_address"] and items[3]["flags"] == ["zero_value"]
    assert "flags" not in items[0] and "flags" not in items[4] and len(items) == 5


def test_tie_flags_nobody_and_short_or_case_variants_are_safe():
    items = [row("in", REAL, "1", "0x1"), row("in", FAKE, "1", "0x2")]  # nothing tells the two apart
    assert poisoning.annotate(ME, items) == 0
    same = [row("out", REAL, "1", "0x1"), row("out", REAL.upper().replace("0X", "0x"), "1", "0x2")]
    assert poisoning.annotate(ME, same) == 0  # one address in two letter cases is not a look-alike


def test_clustering_ignores_flagged_rows():
    assert not ac._confirmed({"status": "success", "flags": ["zero_value"]})
    assert ac._confirmed({"status": "success"})


def test_fake_token_symbols_are_flagged():
    fake = "U\u200c\u200d\u0420\u200b\u13de\u200d\u13a2"  # zero-width + Cyrillic/Cherokee look-alikes of "USDT"
    items = [dict(row("out", OTHER, "0.00555", "0x1"), asset=fake), dict(row("in", OTHER, "5", "0x2"), asset="USDT"),
             dict(row("in", OTHER, "5", "0x3"), asset="\u5e01"), dict(row("in", OTHER, "5", "0x4"), asset="US\u0420T")]
    poisoning.annotate(ME, items)
    assert items[0]["flags"] == ["lookalike_token"] and items[3]["flags"] == ["lookalike_token"]
    assert "flags" not in items[1] and "flags" not in items[2]  # plain ASCII and plain non-Latin symbols are fine


def test_risk_rules_skip_flagged_rows():
    from app.intel import risk_rules
    rule = {"id": "r", "name": "Sent to exchange", "categories": ["exchange"], "direction": "out", "severity": "low"}
    spam = dict(row("out", OTHER, "1", "0x1"), asset="USDT", flags=["lookalike_token"])
    real = dict(row("out", OTHER, "1", "0x2"), asset="USDT")
    cps = {OTHER: {"exchange"}}
    assert risk_rules.evaluate([rule], [spam], cps) == []
    assert len(risk_rules.evaluate([rule], [real], cps)) == 1


def test_flow_canvas_hides_spam_rows_and_says_how_many(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.chains.base import ChainAdapter, transfer

    class Fake(ChainAdapter):
        id, name, symbol, decimals, family = "ethereum", "Ethereum", "ETH", 18, "EVM"
        sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": ""}]
        def validate(self, a): return a.lower()
        async def history(self, address, limit=50, cursor=None):
            rows = [transfer("ethereum", "0x1", from_address=address, to_address=OTHER, amount="2", asset="ETH", address=address, status="success"),
                    transfer("ethereum", "0x2", from_address=OTHER, to_address=address, amount="0", asset="USDT", address=address, kind="token")]
            return self.history_result(address, rows)
    monkeypatch.setattr("app.intel.routes.get_adapter", lambda n: Fake())
    body = TestClient(app).get(f"/api/v1/intel/flow/ethereum/{ME}").json()
    assert [t["tx_hash"] for t in body["transfers"]] == ["0x1"] and body["spam_hidden"] == 1
    assert "1 suspected spam transfer(s)" in body["coverage_note"]


def test_incoming_token_dust_is_flagged_but_real_small_amounts_are_not():
    items = [dict(row("in", OTHER, "0.000000001", "0x1"), kind="token", asset="FAM"),
             dict(row("in", OTHER, "0.000001", "0x2"), kind="token", asset="USDT"),
             dict(row("out", OTHER, "0.000000001", "0x3"), kind="token", asset="FAM"),
             dict(row("in", OTHER, "0.000000001", "0x4"), asset="ETH")]
    poisoning.annotate(ME, items)
    assert items[0]["flags"] == ["dust_token"]
    assert all("flags" not in t for t in items[1:])


def test_the_address_that_was_paid_is_not_the_imitation():
    """S13.8.03: counting rows alone flagged the real address when the imitator wrote more of them."""
    for bait in ("0", "0.01"):
        items = [row("out", REAL, "900", "0x1"), *[row("in", FAKE, bait, f"0x{i}") for i in range(2, 7)]]
        poisoning.annotate(ME, items)
        assert "flags" not in items[0] and all("lookalike_address" in t["flags"] for t in items[1:])
    stolen = [row("out", REAL, "10", "0x1"), row("in", FAKE, "0", "0x2"), row("out", FAKE, "9000", "0x3")]
    poisoning.annotate(ME, stolen)
    assert "flags" not in stolen[0] and stolen[2]["flags"] == ["lookalike_address"] and not poisoning.is_noise(stolen[2])


def test_full_width_letters_are_a_fake_symbol_and_the_dong_sign_is_not():
    assert poisoning._fake_symbol("\uff35\uff33\uff24\uff34") and not poisoning._fake_symbol("USD\u20ae0") and not poisoning._fake_symbol("\u6cf0\u8fbe\u5e01")


def test_case_sensitive_lookalikes_and_combined_hex_payment_history():
    real = "TXYZ" + "A" * 26 + "1234"
    fake = real[:6] + "a" + real[7:]
    items = [row("out", real, "1", "h1"), row("in", fake, "0", "h2")]
    poisoning.annotate(ME, items)
    assert "flags" not in items[0]
    assert set(items[1]["flags"]) == {"lookalike_address", "zero_value"}
    rows = [row("out", REAL, "1", "h1"), row("out", REAL.upper(), "1", "h2"), row("out", FAKE, "1", "h3")]
    poisoning.annotate(ME, rows)
    assert all("flags" not in item for item in rows[:2])
    assert rows[2]["flags"] == ["lookalike_address"]


def test_invalid_or_unsuccessful_amounts_do_not_establish_paid_recipient():
    for amount, status in [("NaN", "success"), ("Infinity", "success"), ("3", "failed"), ("1", "pending"), ("5", " ERROR ")]:
        items = [row("out", REAL, "5", "h1"),
                 dict(row("out", FAKE, amount, "h2"), status=status),
                 dict(row("out", FAKE, amount, "h3"), status=status),
                 dict(row("in", FAKE, "NaN", "h4"), kind="token")]
        poisoning.annotate(ME, items)
        assert "flags" not in items[0]
        assert all(item["flags"] == ["lookalike_address"] for item in items[1:])


def test_registry_comparisons_preserve_case_for_non_evm_contracts():
    for network, symbol, contract in [
        ("tron", "USDT", "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"),
        ("solana", "USDC", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"),
    ]:
        item = {"kind": "token", "network": network, "asset": symbol, "contract": contract}
        assert not poisoning._unlisted_contract(item)
        assert poisoning._unlisted_contract(dict(item, contract=contract[:1] + contract[1].lower() + contract[2:]))
    evm = {"kind": "token", "network": "ethereum", "asset": "USDT",
           "contract": "0xdAC17F958D2ee523a2206206994597C13D831ec7"}
    assert not poisoning._unlisted_contract(evm)
    assert not poisoning._unlisted_contract(dict(evm, contract=evm["contract"].lower()))
