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
    items = [row("out", REAL, "1", "0x1"), row("in", FAKE, "1", "0x2")]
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
