"""S7.23 Travel Rule regulatory references beside transfer screenings and in the workspace policy.

Screening data is TEST FIXTURE data; the reference file is the real reviewed file shipped with the app."""
import json

import pytest

from app import travel_rule
from app.intel import transfer_screenings
from tests.test_screening import CLEAN, PEER
from tests.test_transfer_screenings import DEPOSIT, Chain, deposit, fake, withdrawal  # noqa: F401
from test_case_management import client  # noqa: F401


def test_every_policy_jurisdiction_has_a_sourced_reference_and_generic_has_none():
    from app.policy_templates import TEMPLATES
    refs = travel_rule.all_references()
    assert set(refs) == set(TEMPLATES) - {"generic"}
    assert travel_rule.reference("generic") is None and travel_rule.reference(None) is None
    for code, ref in refs.items():
        assert ref["jurisdiction"] == code and ref["reviewed"] == "2027-01-01"
        assert ref["sources"] and all(s["url"].startswith("https://") for s in ref["sources"])
        assert "does not collect, verify, store or transmit" in ref["note"]


def test_only_officially_read_thresholds_are_stated():
    assert travel_rule.reference("us")["threshold"] == {"amount": 3000, "currency": "USD", "verified": True}
    eu = travel_rule.reference("eu")
    assert eu["threshold"] is None and "EUR 1,000" in eu["self_hosted"] and "30 December 2024" in eu["rule"]
    assert travel_rule.reference("uk")["threshold"] is None and "1 September 2023" in travel_rule.reference("uk")["rule"]
    india = travel_rule.reference("in")
    assert india["threshold"] is None and india["self_hosted"] is None
    assert india["sources"][0]["checked"] is None  # the official text was not read, and the entry says so
    assert any("could not read the official guidelines" in n for n in india["status_notes"])


def test_reference_is_a_copy_callers_cannot_change():
    ref = travel_rule.reference("us")
    ref["threshold"]["amount"] = 1
    ref["sources"].clear()
    assert travel_rule.reference("us")["threshold"]["amount"] == 3000 and travel_rule.reference("us")["sources"]


@pytest.mark.parametrize("change, message", [
    (lambda j: j["us"]["sources"].clear(), "https source"),
    (lambda j: j["us"]["sources"][0].update(url="http://example.test"), "https source"),
    (lambda j: j["us"]["threshold"].update(verified=False), "verified amount"),
    (lambda j: j["eu"].update(threshold={"amount": 1000}), "verified amount"),
    (lambda j: j["uk"].pop("rule"), "missing rule"),
])
def test_malformed_or_unsourced_reference_file_is_refused(change, message):
    data = json.loads(travel_rule.PATH.read_text(encoding="utf-8"))
    change(data["jurisdictions"])
    with pytest.raises(ValueError, match=message):
        travel_rule._check(data)


def test_screenings_carry_the_reference_of_the_policy_jurisdiction_without_changing_the_result(monkeypatch):
    d = withdrawal(CLEAN)  # generic policy: no reference
    assert d["travel_rule"] is None and d["overall"]["policy_jurisdiction"] == "generic"
    baseline = {k: d["overall"][k] for k in ("status", "review_required", "review_reasons", "action")}
    us = {"jurisdiction": "us", "review_score": 60, "always_review": [], "version": 9}
    monkeypatch.setattr(transfer_screenings, "_policy", lambda user: us)
    d = withdrawal(CLEAN)
    assert d["travel_rule"]["jurisdiction"] == "us" and d["travel_rule"]["threshold"]["amount"] == 3000
    assert {k: d["overall"][k] for k in baseline} == baseline  # reference only: the decision is unchanged
    assert withdrawal(PEER)["overall"]["review_required"] is True
    Chain.rows = [(CLEAN, DEPOSIT, "0.5", "BTC")]
    monkeypatch.setattr(transfer_screenings, "_policy", lambda user: {**us, "jurisdiction": "eu"})
    dep = deposit()
    assert dep["travel_rule"]["jurisdiction"] == "eu" and dep["overall"]["status"] == "No Direct Match Found"


def test_workspace_policy_lists_the_references_for_every_template(client):
    g = client.get("/api/v1/workspace/policy").json()
    assert set(g["travel_rule"]) == {"in", "us", "uk", "eu"}
    assert g["travel_rule"]["us"]["threshold"]["currency"] == "USD"
