"""Missing evidence must never be shown as low transaction risk."""
from app.intel.risk import transaction_risk, transfers_unknown

NO = {"classification": "No match found"}
HIT = {"classification": "Confirmed sanctions address match", "confirmed": [{"source": "TEST FIXTURE"}]}
MOVE = [{"from_address": "a", "to_address": "b"}]


def test_complete_transaction_with_screened_parties_is_still_low():
    r = transaction_risk(MOVE, {"a": NO, "b": NO})
    assert (r["band"], r["score"], r["parties_screened"]) == ("Low", 0, 2)


def test_unread_transfers_give_insufficient_data_not_low():
    r = transaction_risk([], {"a": NO, "b": NO}, participants=["a", "b"], incomplete=True)
    assert r["band"] == "Insufficient data" and r["score"] is None
    assert "could not be read" in r["explanation"]


def test_party_without_a_usable_screening_gives_insufficient_data():
    for screens in ({"a": NO, "b": {"classification": "Insufficient data"}}, {"a": NO}):
        r = transaction_risk(MOVE, screens)
        assert r["band"] == "Insufficient data" and r["score"] is None and r["parties_screened"] == 1
        assert "1 of 2 parties" in r["explanation"]


def test_a_sanctions_match_is_reported_even_when_evidence_is_incomplete():
    r = transaction_risk(MOVE, {"a": HIT}, incomplete=True)
    assert r["band"] == "Critical" and r["score"] == 95 and [p["address"] for p in r["flagged_parties"]] == ["a"]


def test_which_transactions_have_unknown_transfers():
    assert transfers_unknown({"block": 5, "status": None, "receipt_unavailable": True})
    assert transfers_unknown({"block": None, "status": None, "contract_interaction": True})
    assert not transfers_unknown({"block": None, "status": None, "contract_interaction": False})
    assert not transfers_unknown({"block": 5, "status": "success", "contract_interaction": True})
