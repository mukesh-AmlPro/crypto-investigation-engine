"""Transaction risk: every strong finding counts, names its source and is never averaged away."""
import json
import re
from pathlib import Path

from app.intel import documented_incidents, transaction_screenings
from app.intel.risk import transaction_risk

ROOT = Path(__file__).parents[2]
NO = {"classification": "No match found"}
MOVE = [{"from_address": "a", "to_address": "b"}]
CLEAN = {"a": NO, "b": NO}
EULER = "0xc310a0affe2169d1f6feec1c63dbc7f7c62a887fa48795d327d4d2da2d6b111d"


def label(category, classification, text="TEST FIXTURE"):
    return {"category": category, "classification": classification, "label": text, "source": "TEST FIXTURE", "source_url": "https://example.test/"}


def test_no_finding_lists_the_checks_and_does_not_claim_low_risk_in_words():
    r = transaction_risk(MOVE, CLEAN)
    assert r["band"] == "Low" and r["headline"] == "No risk finding" and r["findings"] == []
    assert [c["result"] for c in r["checks"]] == ["No finding"] * 4
    assert "does not mean that the transaction is safe" in r["not_checked"]


def test_documented_attack_is_high_and_names_its_source():
    item = documented_incidents.find("ethereum", EULER.upper().replace("0X", "0x"))
    r = transaction_risk(MOVE, CLEAN, documented=item)
    assert r["band"] == "High" and r["findings"][0]["source_url"].startswith("https://euler.finance/")
    assert "Euler Finance" in r["explanation"]
    assert documented_incidents.find("polygon", EULER) is None


def test_label_strength_follows_category_and_reliability():
    bands = {("mixer", "OFFICIALLY CONFIRMED"): "High", ("hack", "OFFICIALLY CONFIRMED"): "High", ("scam", "COMMUNITY LABEL"): "Medium",
             ("exchange", "OFFICIALLY CONFIRMED"): "Low", ("scam", "USER-ADDED NOTE"): "Low"}
    for (category, classification), expected in bands.items():
        assert transaction_risk(MOVE, CLEAN, labels={"b": [label(category, classification)]})["band"] == expected, category
    # A label on an address that is not part of the transaction is not a finding.
    assert transaction_risk(MOVE, CLEAN, labels={"z": [label("hack", "OFFICIALLY CONFIRMED")]})["findings"] == []


def test_strongest_finding_decides_and_the_others_stay_listed():
    r = transaction_risk(MOVE, {"a": {"classification": "Confirmed sanctions address match"}, "b": NO},
                         labels={"b": [label("scam", "COMMUNITY LABEL")]}, incidents=[{"match_type": "transaction", "scam_type": "fake_exchange"}])
    assert r["score"] == 95 and [f["score"] for f in r["findings"]] == [95, 60, 30]
    assert "2 more findings" in r["explanation"] and "fake exchange" in r["findings"][1]["text"]


def test_incomplete_evidence_keeps_findings_and_marks_checks_incomplete():
    r = transaction_risk([], CLEAN, participants=["a", "b"], incomplete=True, labels={"b": [label("hack", "OFFICIALLY CONFIRMED")]})
    assert r["band"] == "High" and "could not be read" in r["explanation"]
    assert {c["check"]: c["result"] for c in r["checks"]} == {"sanctions": "Incomplete", "documented_incident": "No finding",
                                                             "incident_reports": "Incomplete", "party_labels": "1 finding"}


def test_screening_raises_a_clean_result_for_a_documented_attack_only():
    item = documented_incidents.find("ethereum", EULER)
    clean = [{"status": "No Direct Match Found"}]
    raised = transaction_screenings.overall(clean, False, False, item)
    assert raised["status"] == "High-Risk Exposure" and "Euler" in raised["reasons"][0]
    assert transaction_screenings.overall([{"status": "Official Sanctions Match"}], False, False, item)["status"] == "Official Sanctions Match"
    assert transaction_screenings.overall(clean, False)["status"] == "No Direct Match Found"


def test_documented_list_matches_the_examples_on_the_transaction_page():
    items = json.loads((ROOT / "backend/app/intel/documented_incidents.json").read_text(encoding="utf-8"))["items"]
    shown = set()
    for name in ("incident-examples.js", "examples.js"):
        shown |= set(re.findall(r"(?:txHash|hash): '(0x[0-9a-f]{64})'", (ROOT / "frontend" / name).read_text(encoding="utf-8")))
    assert {i["tx_hash"] for i in items} == shown and len(items) == len(shown)
    assert all(i["source_url"].startswith("https://") and re.fullmatch(r"\d{4}-\d\d-\d\d", i["date"]) for i in items)
