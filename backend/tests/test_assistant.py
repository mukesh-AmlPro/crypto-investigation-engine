"""Investigation assistant rules (sections 20, 21, 23). All transfers here are TEST FIXTURE data."""
from app.chains.base import transfer
from app.intel import assistant

ME = "0x1111aaaa000000000000000000000000000bbbb"
FRIEND = "0x2222cccc00000000000000000000000000dddd"
LOOKALIKE = "0x2222cccc99999999999999999999999999dddd"
USDT = "0xdac17f958d2ee523a2206206994597c13d831ec7"
FAKE_USDT = "0x9999999999999999999999999999999999999999"


def tx(h, frm, to, amount, asset="ETH", kind="native", contract=None, ts="2026-01-01T00:00:00+00:00"):
    return transfer("ethereum", h, from_address=frm, to_address=to, amount=amount, asset=asset, kind=kind,
                    contract=contract, timestamp=ts, source="TEST FIXTURE", address=ME)


def ids(result):
    return {f["id"] for f in result["findings"]}


def test_clean_wallet_has_no_findings_but_lists_checks():
    rows = [tx("a", FRIEND, ME, "1.0"), tx("b", ME, FRIEND, "0.5")]
    r = assistant.analyse(rows, ME, "ethereum", {}, {"complete_history": True})
    assert r["findings"] == []
    assert {"zero_value_transfers", "address_poisoning", "token_spoofing", "repeated_payout_ratio"} <= set(r["checked"])
    assert "not findings of fact" in r["notice"]


def test_zero_value_poisoning_pattern():
    rows = [tx("pay", ME, FRIEND, "500", "USDT", "token", USDT),
            tx("poison", ME, LOOKALIKE, "0", "USDT", "token", USDT)]  # zero-value transferFrom planted by an attacker
    r = assistant.analyse(rows, ME, "ethereum")
    assert {"zero_value_transfers", "address_poisoning"} <= ids(r)
    poison = next(f for f in r["findings"] if f["id"] == "address_poisoning")
    assert poison["confidence"] == "High"
    assert poison["evidence"][0]["resembles"] == FRIEND and poison["supporting_transactions"] == ["poison", "pay"]
    assert poison["alternative_explanations"] and poison["data_gaps"]  # small sample is reported


def test_lookalike_requires_a_real_previous_payment():
    rows = [tx("x", LOOKALIKE, ME, "0.1")]  # nobody was paid, so nothing to imitate
    assert "address_poisoning" not in ids(assistant.analyse(rows, ME, "ethereum"))


def test_dust_needs_three_and_known_asset():
    rows = [tx(f"d{i}", f"0x{i:040x}", ME, "0.000001") for i in range(3)]
    assert "dust_transfers" in ids(assistant.analyse(rows, ME, "ethereum"))
    unknown = [tx(f"u{i}", f"0x{i:040x}", ME, "0.000001", "XYZ", "token", f"0x{i + 50:040x}") for i in range(3)]
    assert "dust_transfers" not in ids(assistant.analyse(unknown, ME, "ethereum"))


def test_token_spoofing_compares_with_issuer_contract():
    rows = [tx("real", FRIEND, ME, "10", "USDT", "token", USDT), tx("fake", FRIEND, ME, "10", "USDT", "token", FAKE_USDT)]
    r = assistant.analyse(rows, ME, "ethereum")
    spoof = next(f for f in r["findings"] if f["id"] == "token_spoofing")
    assert spoof["supporting_transactions"] == ["fake"]
    # No issuer list for this network -> nothing is claimed.
    assert "token_spoofing" not in ids(assistant.analyse(rows, ME, "cardano"))


def test_unknown_tokens_are_informational_only():
    rows = [tx(f"t{i}", f"0x{i:040x}", ME, "100", f"TKN{i}", "token", f"0x{i + 9:040x}") for i in range(3)]
    f = next(f for f in assistant.analyse(rows, ME, "ethereum")["findings"] if f["id"] == "unsolicited_tokens")
    assert f["confidence"] == "Low" and "not mean malicious" in f["confidence_basis"]


def test_labelled_exchange_and_mixer_and_laundering_combination():
    labels = {FRIEND: [{"label": "Exchange X deposit", "category": "exchange"}],
              LOOKALIKE: [{"label": "Mixer Y", "category": "mixer"}]}
    rows = [tx("e", ME, FRIEND, "1"), tx("m", ME, LOOKALIKE, "1")]
    r = assistant.analyse(rows, ME, "ethereum", labels, {}, {"triggered": ["possible_layering"]})
    assert {"exchange_deposits", "mixer_interaction", "possible_laundering_path"} <= ids(r)
    assert "possible_laundering_path" not in ids(assistant.analyse(rows, ME, "ethereum", labels, {}, {"triggered": []}))


def test_repeated_identical_transfers():
    rows = [tx(f"r{i}", ME, FRIEND, "0.25", ts=f"2026-01-0{i + 1}T00:00:00+00:00") for i in range(3)]
    assert "repeated_transfers" in ids(assistant.analyse(rows, ME, "ethereum"))


def test_repeated_payout_ratio_detects_profit_sharing():
    rows = []
    for i, total in enumerate(["10", "4", "25"]):
        t = f"2026-01-0{i + 1}T00:00:00+00:00"
        t2 = f"2026-01-0{i + 1}T00:05:00+00:00"
        amt = __import__("decimal").Decimal(total)
        rows += [tx(f"op{i}", ME, "0xoperator000000000000000000000000000000", str(amt * 8 / 10), ts=t),
                 tx(f"co{i}", ME, "0xcollab0000000000000000000000000000000", str(amt * 2 / 10), ts=t2)]
    r = assistant.analyse(rows, ME, "ethereum")
    payout = next(f for f in r["findings"] if f["id"] == "repeated_payout_ratio")
    assert "80/20" in payout["why"] and len(payout["evidence"]) == 3


def test_partial_history_is_reported_as_a_data_gap():
    rows = [tx("pay", ME, FRIEND, "500", "USDT", "token", USDT), tx("poison", ME, LOOKALIKE, "0", "USDT", "token", USDT)]
    r = assistant.analyse(rows, ME, "ethereum", {}, {"more_available": True})
    assert any("Only part" in g for g in r["findings"][0]["data_gaps"])


def test_lookalike_links_both_tron_transfers_and_respects_contract_case():
    real, other = ("TAbC" + c * 26 + "xYzQ" for c in ("D", "d"))
    contract = next(iter(assistant.OFFICIAL_TOKENS["tron"]["USDT"]))
    rows = [dict(tx("pay", ME, real, "50", "USDT", "token", contract), network="tron"),
            dict(tx("bait", other, ME, "0", "USDT", "token", contract.swapcase()), network="tron")]
    result = assistant.analyse(rows, ME, "tron")
    assert {"address_poisoning", "token_spoofing"} <= ids(result)
    finding = next(f for f in result["findings"] if f["id"] == "address_poisoning")
    assert finding["evidence"][0]["resembles"] == real
    register = {e["id"]: e["tx_hash"] for e in result["evidence"]}
    assert {register[k] for k in finding["evidence_ids"]} == {"pay", "bait"}


def test_invalid_payments_cannot_support_lookalike_or_exchange_claims():
    labels = {FRIEND: [{"label": "Fixture", "category": "exchange"}]}
    for changes in ({"status": " pending "}, {"status": "error"}, {"amount": "NaN"},
                    {"amount": "-1"}, {"amount": "Infinity"}, {"amount": "0"}, {"flags": ["lookalike_token"]}):
        rows = [dict(tx("pay", ME, FRIEND, "100"), **changes), tx("bait", LOOKALIKE, ME, "0")]
        assert not {"address_poisoning", "exchange_deposits"} & ids(assistant.analyse(rows, ME, "ethereum", labels))


def test_evm_case_aliases_and_repeated_records_are_not_independent_payments():
    rows = [tx("pay", ME, FRIEND, "20")] * 3
    rows += [dict(tx("other", ME, FRIEND, "1"), to_address=FRIEND.upper())]
    assert not {"address_poisoning", "repeated_transfers"} & ids(assistant.analyse(rows, ME, "ethereum"))


def test_mixer_receipt_alone_does_not_show_outbound_layering():
    labels = {FRIEND: [{"label": "Mixer", "category": "mixer"}]}
    result = assistant.analyse([tx("in", FRIEND, ME, "1")], ME, "ethereum", labels, {}, {"triggered": ["possible_layering"]})
    assert "mixer_interaction" in ids(result)
    assert "possible_laundering_path" not in ids(result)


def test_repeated_amounts_and_split_pairs_must_reference_the_same_instrument():
    rows = []
    for i in range(3):
        stamp = f"2026-01-0{i + 1}T00:00:00+00:00"
        rows.extend([tx(str(i), ME, FRIEND, "8", "ABC", "token", f"one{i}", stamp),
                     tx(str(i), ME, LOOKALIKE, "2", "ABC", "token", f"two{i}", stamp)])
    assert not {"repeated_transfers", "repeated_payout_ratio"} & ids(assistant.analyse(rows, ME, "ethereum"))


def test_repeated_dust_needs_distinct_transactions():
    assert "dust_transfers" not in ids(assistant.analyse([tx("tiny", FRIEND, ME, "0.000001")] * 3, ME, "ethereum"))
