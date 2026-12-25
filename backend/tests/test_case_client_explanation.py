"""S9.14.04: the plain summary for a client. TEST FIXTURE cases and addresses."""
import sqlite3

import pytest

from app import case_client_explanation as cx
from app.db import connect
from test_case_bundle import ADDR, MATE, OWNER, TX
from test_case_management import client  # noqa: F401
from test_team_playbooks import OUTSIDER, STRANGER, be


@pytest.fixture()
def case(client):  # noqa: F811
    be(OWNER)
    return client.post("/api/v1/cases", json={"title": "Client case", "network": "bitcoin", "subject_address": ADDR}).json()["id"]


def get(api, cid):
    r = api.get(f"/api/v1/cases/{cid}/client-explanation")
    assert r.status_code == 200, r.text
    return r.json()


def finding(api, cid, kind, body):
    assert api.post(f"/api/v1/cases/{cid}/findings", json={"kind": kind, "body": body}).status_code == 201


def loss(api, cid, **body):
    r = api.post(f"/api/v1/cases/{cid}/losses", json={"occurred_on": "2026-01-01", "asset": "BTC", "network": "bitcoin", **body})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_an_empty_case_says_unknown_and_never_safe(client, case):  # noqa: F811
    d = get(client, case)
    assert "Nothing is confirmed yet." in d["draft"] and d["draft"].startswith(cx.MARK) and d["parts"]["confirmed"] == []
    assert any(ADDR in x and "could not be checked" in x for x in d["parts"]["unknown"])      # no sanctions list is loaded here
    assert any("No payment trail" in x for x in d["parts"]["unknown"]) and "low risk" not in d["draft"].lower() and "clean" not in d["draft"].lower()


def test_each_record_goes_to_its_own_list_and_private_things_stay_out(client, case):  # noqa: F811
    for kind, body in (("fact", "The client sent 1.5 BTC"), ("automated", "Funds moved fast"), ("unverified", "A forum names the site"), ("conclusion", "It looks like a fake shop"),
                       ("hypothesis", "HIDDEN-GUESS"), ("note", "HIDDEN-NOTE")):
        finding(client, case, kind, body)
    loss(client, case, basis="confirmed", amount="1.5", tx_hash=TX)
    loss(client, case, basis="estimated", amount="0.5", basis_note="client says")
    loss(client, case, basis="unknown", basis_note="not known")
    client.post(f"/api/v1/cases/{case}/decision", json={"decision": "File regulatory report", "rationale": "HIDDEN-REASON"})
    d = get(client, case)
    p = d["parts"]
    assert p["confirmed"][0] == "The client sent 1.5 BTC." and "Loss of 1.5 BTC on bitcoin" in p["confirmed"][1] and len(p["confirmed"]) == 2
    text = "\n".join(p["not_confirmed"])
    assert "Estimated loss of 0.5 BTC" in text and "automatic check, not confirmed by a person: Funds moved fast." in text and "opinion: It looks" in text and "not confirmed by us: A forum" in text
    assert any("amount of 1 reported loss in BTC" in x for x in p["unknown"])
    assert "HIDDEN" not in d["draft"] and "regulatory" not in d["draft"].lower() and len(d["left_out"]) == 3


def test_a_loss_that_the_blockchain_contradicts_is_not_confirmed():
    entry = {"id": "a", "basis": "confirmed", "asset": "BTC", "network": "bitcoin", "amount": "2", "tx_hash": TX}
    report = {"findings": {}, "wallets": [], "investigations": []}
    for outcome, confirmed in (("consistent", 1), ("unavailable", 1), ("inconsistent", 0), ("not_found", 0)):
        p = cx.sections(report, [entry], {"a": {"outcome": outcome}})
        assert len(p["confirmed"]) == confirmed and any("does not match" in x for x in p["unknown"]) is (confirmed == 0)


def test_wallet_results_and_trails_are_worded_with_their_limits():
    wallet = lambda r: {"address": "A", "network": "n", "sanctions": r}  # noqa: E731
    report = {"findings": {}, "wallets": [wallet("Confirmed sanctions address match"), wallet("Potential match"), wallet("Historical exposure"), wallet("No match found")],
              "sanctions_list": {"warning": "old"},
              "investigations": [{"trace_summary": {"coverage_status": "PARTIAL"}, "destinations": [{"category": "exchange", "entity": "SECRET-NAME"}]}, {"trace_summary": {"coverage_status": "COMPLETE"}},
                                 {"trace_summary": None}, {"missing": True}]}
    p = cx.sections(report, [], {})
    assert len(p["confirmed"]) == 1 and len(p["not_confirmed"]) == 3
    unknown = "\n".join(p["unknown"])
    assert "does not show that an address is safe" in unknown and "out of date" in unknown and "2 saved payment trails may not cover" in unknown
    assert "SECRET-NAME" not in str(p) and "exchange" in p["not_confirmed"][2]


def test_a_person_must_edit_before_saving_and_versions_stay(client, case):  # noqa: F811
    d, url = get(client, case), f"/api/v1/cases/{case}/client-explanation"
    save = lambda text, basis=d["basis_sha256"]: client.post(url, json={"text": text, "basis_sha256": basis})  # noqa: E731
    assert save(d["draft"]).status_code == save("  [ draft ] " + "x" * 60).status_code == 422
    good = d["draft"].replace(cx.MARK, "").strip()
    assert save(" " * 50).status_code == 422 and save(good, "0" * 64).status_code == 409
    r = save(good + "\nWe filed an STR. Write to me@example.test")
    assert r.status_code == 201 and r.json()["version"] == 1 and len(r.json()["warnings"]) == 2
    assert save(good).json()["version"] == 2
    finding(client, case, "fact", "Something new")
    assert save(good).status_code == 409
    assert [s["findings_changed_since"] for s in get(client, case)["saved"]] == [True, True]
    with connect() as db, pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("UPDATE case_client_explanations SET text='x'")
    client.patch(f"/api/v1/cases/{case}", json={"status": "closed"})
    assert save(good, get(client, case)["basis_sha256"]).status_code == 409


def test_access(client, case):  # noqa: F811
    d, url = get(client, case), f"/api/v1/cases/{case}/client-explanation"
    body = {"text": "A text that is long enough to be saved here.", "basis_sha256": d["basis_sha256"]}
    client.post(f"/api/v1/cases/{case}/members", json={"email": MATE["email"], "access": "viewer"})
    client.post(f"/api/v1/cases/{case}/clients", json={"email": "admin@example.test"})
    be(MATE)
    assert client.get(url).status_code == 200 and client.post(url, json=body).status_code == 404
    for user in (STRANGER, OUTSIDER, {**OWNER, "id": "client-9"}):
        be(user)
        assert client.get(url).status_code == client.post(url, json=body).status_code == 404


def test_long_lists_are_cut_openly():
    text = cx.compose({"id": "X", "title": "t", "created_at": "2026-01-01"}, {"confirmed": ["a."] * 30, "not_confirmed": [], "unknown": ["u."]})
    assert text.count("- a.") == cx.MAX_LINES and "- 5 more in the case file." in text
