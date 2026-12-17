"""Risk-ranked screening queue (S7.21.13). All data is TEST FIXTURE data."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains.base import ChainError
from app.db import connect
from app.intel import screening, screening_queue
from app.intel.labels import add_label
from app.main import app
from tests.test_screening import BROKEN, CLEAN, PEER, REPORTED, SANCTIONED, SCAMMER, Fake, load_dataset

client = TestClient(app)


class Chain(Fake):
    down = False

    async def history(self, address, limit=50, cursor=None):
        if Chain.down:
            raise ChainError("TEST FIXTURE outage")
        return await super().history(address, limit, cursor)


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    monkeypatch.setattr(Chain, "down", False)
    monkeypatch.setattr(screening, "get_adapter", lambda n: Chain())
    # Dispositions validate with the registry adapter, which would reject the fixture addresses.
    monkeypatch.setattr("app.chains.registry.get_adapter", lambda n, include_disabled=False: Chain())
    load_dataset()


def screen(*addresses, **kw):
    r = client.post("/api/v1/intel/screen", json={"network": "bitcoin", "addresses": list(addresses), **kw})
    assert r.status_code == 200, r.text
    return r.json()


def queue(state="open", **params):
    r = client.get("/api/v1/intel/screen/queue", params={"state": state, **params})
    assert r.status_code == 200, r.text
    return r.json()


def review(address, decision="reject", **extra):
    r = client.post("/api/v1/intel/screen/dispositions", json={
        "network": "bitcoin", "subject_type": "address", "subject_id": address, "decision": decision,
        "rationale": "Reviewed the fixture evidence.", **extra})
    assert r.status_code == 201, r.text


def become(user_id, tenant_id="default", role="investigator"):
    with connect() as db:
        db.execute("INSERT OR IGNORE INTO users (id,email,display_name,password_salt,password_hash,role,is_active,"
                   "created_at,updated_at,tenant_id) VALUES (?,?,?,'x','x',?,1,'2026-01-01','2026-01-01',?)",
                   (user_id, f"{user_id}@example.test", user_id, role, tenant_id))
    app.dependency_overrides[get_current_user] = lambda: {
        "id": user_id, "email": f"{user_id}@example.test", "role": role, "tenant_id": tenant_id, "is_active": True}


def test_order_covers_every_status_and_unfinished_ranks_above_no_match():
    assert set(screening_queue.PRIORITY) == set(screening.STATUSES)
    assert screen(CLEAN, BROKEN, REPORTED, PEER, SCAMMER, SANCTIONED)["queue"] == {"status": "saved"}
    d = queue()
    assert [i["address"] for i in d["items"]] == [SANCTIONED, SCAMMER, PEER, REPORTED, BROKEN]
    assert d["counts"] == {"needs_review": 5, "escalated": 0, "reviewed": 0, "no_finding": 1}
    assert "not a clean result" in d["ordering"] and "not proof" in d["note"]
    assert [i["address"] for i in queue("all")["items"]][-1] == CLEAN
    page = queue(limit=2, offset=2)
    assert [i["address"] for i in page["items"]] == [PEER, REPORTED] and page["total"] == 5


def test_review_closes_the_entry_and_escalation_moves_it_up():
    screen(SANCTIONED, SCAMMER)
    with connect() as db:
        add_label(db, network="bitcoin", address="tb1-second", label="Scam two (test)", category="scam",
                  classification="INDEPENDENTLY VERIFIED", source="TEST FIXTURE", source_url="https://example.test",
                  tenant_id="default")
    screen("tb1-second")
    review("tb1-second", "escalate")
    review(SANCTIONED)
    items = queue()["items"]
    assert [(i["address"], i["state"]) for i in items] == [("tb1-second", "escalated"), (SCAMMER, "needs_review")]
    done = queue("reviewed")["items"]
    assert [i["address"] for i in done] == [SANCTIONED]
    assert done[0]["last_review"]["decision"] == "reject"
    assert done[0]["status"] == "Official Sanctions Match"  # a review never changes the result


def test_new_evidence_reopens_a_reviewed_address_but_the_same_evidence_does_not():
    screen(REPORTED)
    review(REPORTED)
    screen(REPORTED)
    assert queue()["items"] == []
    with connect() as db:
        add_label(db, network="bitcoin", address=REPORTED, label="Second report (test)", category="scam",
                  classification="COMMUNITY LABEL", source="TEST FIXTURE B", source_url="https://example.test/b",
                  tenant_id="default")
    screen(REPORTED)
    item = queue()["items"][0]
    assert item["state"] == "needs_review" and item["new_evidence_since_review"] is True
    assert item["status"] == "Suspicious / Under Review"


def test_incomplete_screening_cannot_clear_an_earlier_finding():
    screen(PEER)
    waiting = queue()["items"][0]["waiting_since"]
    Chain.down = True
    screen(PEER)
    Chain.down = False
    screen(PEER, check_exposure=False)
    item = queue()["items"][0]
    assert item["status"] == "High-Risk Exposure" and item["kept_from_earlier_screening"] is True
    assert item["last_screening_complete"] is False and item["screenings"] == 3
    assert item["waiting_since"] == waiting


def test_complete_rescreening_replaces_the_result_and_still_shows_the_earlier_one(monkeypatch):
    screen(PEER)
    async def empty(self, address, limit=50, cursor=None):
        return self.history_result(address, [], complete=True)
    monkeypatch.setattr(Chain, "history", empty)
    screen(PEER)
    assert queue()["items"] == []
    item = queue("all")["items"][0]
    assert item["state"] == "no_finding" and item["earlier_more_serious_result"]["status"] == "High-Risk Exposure"


def test_a_review_made_before_the_address_was_screened_does_not_close_it():
    review(SCAMMER, "confirm")
    screen(SCAMMER)
    assert queue()["items"][0]["state"] == "needs_review"


def test_queue_is_private_to_the_investigator_and_the_tenant():
    screen(SANCTIONED)
    become("other-1")
    assert queue("all")["items"] == []
    assert client.get("/api/v1/intel/screen/results", params={"network": "bitcoin", "address": SANCTIONED}).json()["items"] == []
    become("admin-1", tenant_id="tenant-other", role="super_admin")
    assert queue("all")["items"] == []


def test_review_linked_to_an_inaccessible_case_is_not_disclosed():
    from app.case_management import initialize_case_store
    initialize_case_store()
    case_id = client.post("/api/v1/cases", json={"title": "Private review"}).json()["id"]
    become("other-1")
    screen(SCAMMER)
    become("admin-1", role="super_admin")
    review(SCAMMER, case_id=case_id)
    become("other-1")
    item = queue()["items"][0]
    assert item["state"] == "needs_review" and item["last_review"] is None


def test_saved_results_are_listed_newest_first_and_append_only():
    screen(SCAMMER)
    screen(SCAMMER, check_exposure=False)
    d = client.get("/api/v1/intel/screen/results", params={"network": "bitcoin", "address": SCAMMER, "limit": 1}).json()
    assert d["truncated"] is True and d["items"][0]["complete"] is False
    assert d["items"][0]["sanctions_snapshot_id"] == "v1"
    for statement in ("UPDATE screening_results SET status='No Direct Match Found'", "DELETE FROM screening_results"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"), connect() as db:
            db.execute(statement)
    assert client.get("/api/v1/intel/screen/results", params={"network": "nope", "address": "x"}).status_code == 404


def test_storage_failure_never_hides_the_screening_result(monkeypatch):
    def broken(*_):
        raise sqlite3.OperationalError("TEST FIXTURE disk full")
    monkeypatch.setattr(screening_queue, "record", broken)
    d = screen(SANCTIONED)
    assert d["results"][0]["status"] == "Official Sanctions Match"
    assert d["queue"]["status"] == "unavailable" and "disk full" not in d["queue"]["warning"]


def test_queue_requires_sign_in():
    saved = app.dependency_overrides.pop(get_current_user)
    try:
        assert client.get("/api/v1/intel/screen/queue").status_code == 401
    finally:
        app.dependency_overrides[get_current_user] = saved
