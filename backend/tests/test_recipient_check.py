"""S7.20.02 recipient address-poisoning check (TEST FIXTURE history, no network)."""
from app.intel import routes
from app.intel.recipient_check import assess
from test_case_management import client  # noqa: F401

ME = "0x" + "1" * 40
REAL = "0xabcd" + "2" * 32 + "9876"
FAKE = "0xabcd" + "3" * 32 + "9876"
NEW = "0x" + "4" * 40


def _profile():
    return {"address": ME, "transfers": [
        {"direction": "out", "to_address": REAL, "from_address": ME, "amount": "100"},
        {"direction": "in", "from_address": FAKE, "to_address": ME, "amount": "0", "flags": ["zero_value", "lookalike_address"]}]}


def test_assess_flags_poisoning_and_unknowns():
    r = assess(_profile(), FAKE, [], None)
    codes = {w["code"] for w in r["warnings"]}
    assert codes == {"lookalike_of_past_recipient", "only_zero_or_dust_contact"} and r["verdict"] == "warning"
    assert r["warnings"][0]["resembles"] == [REAL.lower()]
    ok = assess(_profile(), REAL, [], None)
    assert ok["verdict"] == "no known risk" and not ok["notes"] and "does not mean safe" in ok["note"]
    n = assess(_profile(), NEW, [{"category": "scam"}], "Potential match")
    assert {w["code"] for w in n["warnings"]} == {"sanctions", "high_risk_label"} and n["notes"]


def test_route_validates_and_uses_history(client, monkeypatch):
    async def fake(network, address, pages, tenant):
        return _profile()
    monkeypatch.setattr(routes, "build_profile", fake)
    r = client.get(f"/api/v1/intel/recipient-check/ethereum/{ME}", params={"recipient": FAKE})
    assert r.status_code == 200 and r.json()["verdict"] == "warning"
    assert client.get(f"/api/v1/intel/recipient-check/ethereum/{ME}", params={"recipient": "nope"}).status_code == 422


def test_token_safety_flags_fake_symbols_and_unlisted_contracts():
    from app.intel.recipient_check import token_safety
    real = {"kind": "token", "asset": "USDT", "contract": "0xdAC17F958D2ee523a2206206994597C13D831ec7"}
    fake = {"kind": "token", "asset": "USDT", "contract": "0x" + "5" * 40}
    cyr = {"kind": "token", "asset": "USD\u0422", "contract": "0x" + "6" * 40}
    r = token_safety("ethereum", [real, fake, cyr, {"kind": "native", "asset": "ETH"}])
    assert r["token_transfers_checked"] == 3
    assert [w["code"] for w in r["warnings"]] == ["unlisted_contract_for_known_symbol", "lookalike_symbol"]
    assert r["warnings"][0]["issuer_listed"] == ["0xdac17f958d2ee523a2206206994597c13d831ec7"]
    assert token_safety("ethereum", [real])["warnings"] == []


def test_noisy_or_unsuccessful_outgoing_rows_do_not_establish_payment():
    for change in ({"amount": "0"}, {"amount": None}, {"amount": "NaN"}, {"amount": "Infinity"},
                   {"amount": "-2"}, {"status": " Error "}, {"status": "failed"}, {"status": " FAILED "}, {"status": "rejected"}, {"status": "pending"}, {"status": "reverted"},
                   {"flags": ["lookalike_token"]}):
        profile = _profile()
        profile["transfers"].append(dict(profile["transfers"][0], to_address=FAKE, **change))
        assert assess(profile, FAKE, [], None)["notes"], change
        assert not assess(profile, REAL, [], None)["warnings"], change


def test_base58_identity_and_lookalike_preserve_case():
    original = "TAbC" + "D" * 26 + "xYzQ"
    other = "TAbC" + "d" * 26 + "xYzQ"
    profile = {"transfers": [{"direction": "out", "to_address": original, "amount": "1"},
                             {"direction": "in", "from_address": other, "amount": "0"}]}
    result = assess(profile, other, [], None)
    assert result["notes"]
    assert result["warnings"][0]["resembles"] == [original]
    assert result["warnings"][1]["code"] == "only_zero_or_dust_contact"
    assert not assess(profile, original, [], None)["warnings"]


def test_real_payment_with_dust_is_not_dust_only_and_evm_case_is_ignored():
    profile = _profile()
    profile["transfers"].append({"direction": "in", "from_address": REAL.upper(), "amount": "0"})
    result = assess(profile, REAL.upper(), [], None)
    assert not result["notes"] and not result["warnings"]


def test_failed_receipts_neither_plant_an_address_nor_hide_real_dust():
    profile = _profile()
    dust = profile["transfers"][1]
    dust["status"] = "error"
    warning = "only_zero_or_dust_contact"
    assert warning not in {w["code"] for w in assess(profile, FAKE, [], None)["warnings"]}
    dust["status"] = "success"
    profile["transfers"].append(dict(dust, status="pending", amount="1000", flags=[]))
    assert warning in {w["code"] for w in assess(profile, FAKE, [], None)["warnings"]}


def test_token_safety_gives_one_warning_per_token_with_a_count():
    """A spam airdrop repeats one fake token in hundreds of transfers (seen on production 2027-01-01). TEST FIXTURE data."""
    from app.intel.recipient_check import token_safety
    fake = {"kind": "token", "asset": "USD\u0422", "contract": "0x" + "6a" * 20}
    other = {"kind": "token", "asset": "U\u0405DC", "contract": "0x" + "7b" * 20}
    r = token_safety("ethereum", [fake] * 200 + [other, {**fake, "contract": fake["contract"].upper().replace("0X", "0x")}])
    assert r["token_transfers_checked"] == 202
    assert [(w["contract"], w["transfers"]) for w in r["warnings"]] == [(fake["contract"], 201), (other["contract"], 1)]
