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
