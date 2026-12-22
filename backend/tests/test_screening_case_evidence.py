"""Saved screenings attached to cases as evidence (S7.21.06). All data is TEST FIXTURE data."""
import pytest
from fastapi.testclient import TestClient

from app.case_management import initialize_case_store
from app.db import connect
from app.intel import screening, screening_case_evidence
from app.main import app
from tests.test_screening import BROKEN, CLEAN, SANCTIONED, load_dataset
from tests.test_screening_queue import become, queue
from tests.test_transaction_screenings import TX, Chain, screen_tx

client = TestClient(app)
URL = "/api/v1/intel/screen/case-evidence"


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    monkeypatch.setattr(Chain, "participants", None)
    monkeypatch.setattr(screening, "get_adapter", lambda n: Chain())
    monkeypatch.setattr("app.chains.registry.get_adapter", lambda n, include_disabled=False: Chain())
    load_dataset()


def new_case(title="Screening evidence case"):
    initialize_case_store()
    r = client.post("/api/v1/cases", json={"title": title})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def screen(*addresses, **kw):
    r = client.post("/api/v1/intel/screen", json={"network": "bitcoin", "addresses": list(addresses), **kw})
    assert r.status_code == 200, r.text


def result_id(address, state="all"):
    return next(i["result_id"] for i in queue(state)["items"] if i["address"] == address)


def attach(kind, screening_id, case_id):
    return client.post(URL, json={"kind": kind, "screening_id": screening_id, "case_id": case_id})


def evidence(case_id):
    r = client.get(f"/api/v1/cases/{case_id}")
    assert r.status_code == 200, r.text
    return r.json()["evidence"]


def test_address_screening_becomes_case_evidence_with_source_time_and_limits():
    screen(SANCTIONED)
    case_id, rid = new_case(), result_id(SANCTIONED)
    r = attach("address", rid, case_id)
    assert r.status_code == 201, r.text
    item = r.json()
    assert item["evidence_type"] == "address_screening"
    assert item["label"] == "Address screening: Official Sanctions Match"
    assert item["reference"] == f"bitcoin:{SANCTIONED} · screening {rid}"
    assert "Result: Official Sanctions Match." in item["description"]
    assert item["source"].startswith("AMLPro screening (methodology screening-0.1; OFAC list snapshot ")
    assert "not proof" in item["limitations"] and item["verification_status"] == "unverified"
    with connect() as db:
        screened_at = db.execute("SELECT created_at FROM screening_results WHERE id=?", (rid,)).fetchone()[0]
    assert item["captured_at"] == screened_at
    assert [e["id"] for e in evidence(case_id)] == [item["id"]]
    events = client.get(f"/api/v1/cases/{case_id}/events").json()
    attached = [e for e in events if e["event_type"] == "screening_attached"]
    assert attached[0]["details"]["screening_id"] == rid and attached[0]["details"]["result"] == "Official Sanctions Match"


def test_incomplete_or_gapped_screening_says_so_and_never_reads_clean():
    screen(BROKEN, CLEAN, check_exposure=False)
    case_id = new_case()
    for address in (BROKEN, CLEAN):
        item = attach("address", result_id(address), case_id).json()
        assert "transactions were not read" in item["limitations"]
        assert "no direct match does not mean low risk" in item["limitations"]
    labels = sorted(e["label"] for e in evidence(case_id))
    assert all("Low" not in label for label in labels)


def test_transaction_screening_becomes_case_evidence_with_participants_and_scope():
    saved = screen_tx()["saved"]["id"]
    case_id = new_case()
    r = attach("transaction", saved, case_id)
    assert r.status_code == 201, r.text
    item = r.json()
    assert item["evidence_type"] == "transaction_screening"
    assert item["reference"] == f"bitcoin:{TX} · screening {saved}"
    assert item["label"].startswith("Transaction screening: ")
    assert "Participants: " in item["description"]
    assert "own transactions were not read" in item["limitations"] and "not proof" in item["limitations"]


def test_the_same_screening_is_attached_once_per_case_but_can_go_to_another_case():
    screen(SANCTIONED)
    rid, first, second = result_id(SANCTIONED), new_case(), new_case("Second case")
    assert attach("address", rid, first).status_code == 201
    duplicate = attach("address", rid, first)
    assert duplicate.status_code == 409 and "already" in duplicate.json()["detail"]
    assert attach("address", rid, second).status_code == 201
    assert len(evidence(first)) == 1


def test_only_the_investigator_who_screened_can_attach_and_only_to_cases_they_may_edit():
    screen(SANCTIONED)
    rid, admin_case = result_id(SANCTIONED), new_case()
    become("analyst-1")
    assert attach("address", rid, admin_case).status_code == 404  # someone else's saved screening
    screen(SANCTIONED)
    mine = result_id(SANCTIONED)
    r = attach("address", mine, admin_case)  # a case this analyst may not edit
    assert r.status_code == 404 and r.json()["detail"] == "Investigation case not found"
    own_case = new_case("Analyst case")
    assert attach("address", mine, own_case).status_code == 201
    become("admin-2", tenant_id="tenant-other", role="super_admin")
    assert attach("address", mine, own_case).status_code == 404


def test_wrong_kind_unknown_ids_and_bad_input_are_rejected_without_writing():
    screen(SANCTIONED)
    rid, case_id = result_id(SANCTIONED), new_case()
    assert attach("transaction", rid, case_id).status_code == 404  # an address record is not a transaction record
    assert attach("address", "0" * 8 + "-0000-0000-0000-" + "0" * 12, case_id).status_code == 404
    assert attach("address", rid, "no-such-case").status_code == 404
    assert attach("wallet", rid, case_id).status_code == 422
    assert attach("address", "../../etc", case_id).status_code == 422
    assert evidence(case_id) == []


def test_evidence_fields_bound_every_text_field():
    row = {"id": "x" * 36, "network": "bitcoin", "address": "a" * 200, "status": "Insufficient Data",
           "complete": 0, "reasons_json": '["' + "r" * 6000 + '"]', "gaps_json": '["' + "g" * 4000 + '"]',
           "methodology_version": "screening-0.1", "sanctions_snapshot_id": None}
    fields = screening_case_evidence.evidence_fields("address", row)
    assert len(fields["description"]) <= 5000 and len(fields["limitations"]) <= 3000 and len(fields["label"]) <= 180
    assert "none synced at screening time" in fields["source"]


def test_queue_entries_name_the_saved_result_they_show():
    screen(SANCTIONED)
    screen(SANCTIONED, check_exposure=False)  # incomplete screening keeps the earlier complete result
    entry = next(i for i in queue("all")["items"] if i["address"] == SANCTIONED)
    with connect() as db:
        ids = [r[0] for r in db.execute("SELECT id FROM screening_results WHERE address=? ORDER BY created_at", (SANCTIONED,))]
    assert entry["result_id"] in ids


def test_saved_match_versions_survive_a_later_list_change():
    with connect() as db:
        db.execute("UPDATE sanctions_addresses SET source='UK Sanctions List', last_version='uk-fixture'")
    screen(SANCTIONED)
    address_id = result_id(SANCTIONED)
    tx_id = screen_tx()["saved"]["id"]
    with connect() as db:
        db.execute("UPDATE sanctions_addresses SET last_version='newer-version'")
    case = new_case()
    for kind, rid in (("address", address_id), ("transaction", tx_id)):
        saved = attach(kind, rid, case).json()
        assert "OFAC list snapshot v1" in saved["source"]
        assert "confirmed: UK Sanctions List (last listed in uk-fixture)" in saved["description"]
        assert "newer-version" not in saved["description"]


def test_long_participant_evidence_discloses_description_limit():
    import json
    row = {"id": "fixture", "network": "bitcoin", "tx_hash": TX, "status": "Official Sanctions Match",
           "methodology_version": "screening-0.1", "sanctions_snapshot_id": None, "reasons_json": "[]",
           "counts_json": "{}", "participants_truncated": False, "invalid_count": 0, "transaction_source": None,
           "participants_json": json.dumps([{"address": SANCTIONED, "status": "Official Sanctions Match",
                                             "match_sources": ["source-" + "x" * 250]}] * 20)}
    fields = screening_case_evidence.evidence_fields("transaction", row)
    assert len(fields["description"]) == 5000
    assert "case description is truncated" in fields["limitations"]
