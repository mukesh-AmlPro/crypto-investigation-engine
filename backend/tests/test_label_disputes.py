"""Attribution correction intake is isolated from source labels and risk data."""
import hashlib
import json
import sqlite3

from fastapi.testclient import TestClient

from app import audit
from app.auth import get_current_user
from app.db import connect
from app.intel.labels import add_label
from app.main import app

client = TestClient(app)


def _label(address="0x0000000000000000000000000000000000000010", tenant_id="default"):
    with connect() as db:
        row = add_label(db, network="ethereum", address=address, label="Fixture exchange label",
                        category="exchange", classification="USER-ADDED NOTE",
                        source="test fixture", source_url="", evidence_reference="synthetic fixture",
                        created_by="admin@example.test", tenant_id=tenant_id, origin="manual")
        return row["id"]


def test_dispute_is_audited_and_reviewer_state_keeps_label_unchanged():
    label_id = _label()
    submitted = client.post(f"/api/v1/labels/records/{label_id}/disputes", json={
        "report_type": "incorrect_attribution",
        "rationale": "The cited evidence does not connect this address to the named entity.",
        "evidence_url": "https://example.test/correction-evidence"
    })
    assert submitted.status_code == 201, submitted.text
    dispute_id = submitted.json()["id"]
    assert submitted.json()["status"] == "new"
    queue = client.get("/api/v1/labels/disputes")
    assert queue.status_code == 200
    assert any(item["id"] == dispute_id for item in queue.json()["items"])

    started = client.post(f"/api/v1/labels/disputes/{dispute_id}/review", json={
        "decision": "start_review", "rationale": "Reviewer is checking the supplied primary source."
    })
    assert started.status_code == 200, started.text
    closed = client.post(f"/api/v1/labels/disputes/{dispute_id}/review", json={
        "decision": "correction_required", "rationale": "The evidence review indicates that a correction is required."
    })
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "correction_required"
    assert closed.json()["label_changed"] is False

    history = client.get(f"/api/v1/labels/disputes/{dispute_id}/events")
    assert history.status_code == 200
    assert [event["action"] for event in history.json()["events"]] == [
        "submitted", "start_review", "correction_required"
    ]
    with connect() as db:
        current_label = db.execute("SELECT * FROM address_labels WHERE id=?", (label_id,)).fetchone()
        assert audit.verify_chain(db)["valid"] is True
        assert current_label["classification"] == "USER-ADDED NOTE"
        assert current_label["active"] == 1
        assert current_label["review_status"] == "approved"
        try:
            db.execute("UPDATE label_dispute_events SET action='tampered' WHERE dispute_id=?", (dispute_id,))
        except sqlite3.IntegrityError as exc:
            assert "append-only" in str(exc)
        else:
            raise AssertionError("dispute event update was not rejected")
        try:
            db.execute("DELETE FROM label_dispute_events WHERE dispute_id=?", (dispute_id,))
        except sqlite3.IntegrityError as exc:
            assert "append-only" in str(exc)
        else:
            raise AssertionError("dispute event deletion was not rejected")


def test_investigator_can_report_and_see_only_their_disputes(make_user):
    label_id = _label()
    analyst = make_user("analyst-dispute", "analyst-dispute@example.test",
                        "A-Strong-Password-2026", tenant_id="default")
    app.dependency_overrides[get_current_user] = lambda: analyst
    try:
        one = client.post(f"/api/v1/labels/records/{label_id}/disputes", json={
            "report_type": "outdated", "rationale": "The source publication has a newer version."
        })
        two = client.post(f"/api/v1/labels/records/{label_id}/disputes", json={
            "report_type": "other", "rationale": "Please independently verify the source reference."
        })
        assert one.status_code == 201, one.text
        assert two.status_code == 201, two.text
        listed = client.get("/api/v1/labels/disputes")
        assert [item["id"] for item in listed.json()["items"]] == [two.json()["id"], one.json()["id"]]
        denied = client.post(f"/api/v1/labels/disputes/{one.json()['id']}/review", json={
            "decision": "dismiss", "rationale": "Investigators cannot review their own report."
        })
        assert denied.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_cross_tenant_label_is_not_discloseable_and_bad_urls_are_rejected():
    foreign_id = _label("0x0000000000000000000000000000000000000011", tenant_id="tenant-other")
    response = client.post(f"/api/v1/labels/records/{foreign_id}/disputes", json={
        "report_type": "other", "rationale": "The report should not disclose another tenant label."
    })
    assert response.status_code == 404

    own_id = _label("0x0000000000000000000000000000000000000012")
    bad_url = client.post(f"/api/v1/labels/records/{own_id}/disputes", json={
        "report_type": "other", "rationale": "Malformed URL should fail safely.",
        "evidence_url": "javascript:alert(1)"
    })
    assert bad_url.status_code == 422


def test_dispute_requires_specific_reason_and_resolution_events_are_final():
    label_id = _label("0x0000000000000000000000000000000000000013")
    blank = client.post(f"/api/v1/labels/records/{label_id}/disputes", json={
        "report_type": "other", "rationale": " too short "
    })
    assert blank.status_code == 422

    submitted = client.post(f"/api/v1/labels/records/{label_id}/disputes", json={
        "report_type": "wrong_category", "rationale": "The label category appears inconsistent with its source."
    })
    assert submitted.status_code == 201, submitted.text
    dispute_id = submitted.json()["id"]
    dismissed = client.post(f"/api/v1/labels/disputes/{dispute_id}/review", json={
        "decision": "dismiss", "rationale": "Evidence reviewed; no source correction is justified."
    })
    assert dismissed.status_code == 200, dismissed.text
    blocked = client.post(f"/api/v1/labels/disputes/{dispute_id}/review", json={
        "decision": "start_review", "rationale": "Closed reports cannot be reopened through this endpoint."
    })
    assert blocked.status_code == 409


def test_duplicate_start_preserves_first_review_and_tied_event_order(monkeypatch):
    from types import SimpleNamespace
    from app.intel import labels

    label_id = _label()
    monkeypatch.setattr(labels, "now", lambda: "2026-12-13T00:00:00+00:00")
    ids = iter(["report", "z-submitted", "m-review", "a-dismiss"])
    monkeypatch.setattr(labels, "uuid", SimpleNamespace(uuid4=lambda: next(ids)))
    opened = client.post(f"/api/v1/labels/records/{label_id}/disputes", json={
        "report_type": "outdated", "rationale": "Synthetic correction request."
    })
    assert opened.status_code == 201
    url = "/api/v1/labels/disputes/" + opened.json()["id"]
    start = {"decision": "start_review", "rationale": "First review rationale."}
    assert client.post(url + "/review", json=start).status_code == 200
    before = client.get(url + "/events").json()
    duplicate = client.post(url + "/review", json={**start, "rationale": "Another review rationale."})
    assert duplicate.status_code == 409
    assert client.get(url + "/events").json() == before
    closed = client.post(url + "/review", json={
        "decision": "dismiss", "rationale": "The supplied source is current."
    })
    assert closed.status_code == 200
    events = client.get(url + "/events").json()["events"]
    assert [event["action"] for event in events] == ["submitted", "start_review", "dismiss"]


def test_label_review_appends_reproducible_immutable_versions():
    label_id = _label("0x0000000000000000000000000000000000000014")
    result = client.post(f"/api/v1/labels/records/{label_id}/review", json={
        "decision": "reject", "comment": "The supporting attribution was withdrawn by its source."
    })
    assert result.status_code == 200, result.text

    history = client.get(f"/api/v1/labels/records/{label_id}/history")
    assert history.status_code == 200, history.text
    versions = history.json()["versions"]
    assert [version["version"] for version in versions] == [1, 2]
    assert [version["snapshot"]["review_status"] for version in versions] == ["approved", "rejected"]
    assert versions[1]["previous_hash"] == versions[0]["content_hash"]

    for version in versions:
        envelope = {
            "label_id": label_id,
            "version": version["version"],
            "action": version["action"],
            "actor": version["actor"],
            "recorded_at": version["recorded_at"],
            "previous_hash": version["previous_hash"],
            "snapshot": version["snapshot"],
        }
        canonical = json.dumps(envelope, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        assert hashlib.sha256(canonical.encode("utf-8")).hexdigest() == version["content_hash"]

    with connect() as db:
        for statement in (
            "UPDATE address_label_versions SET action='tampered' WHERE label_id=?",
            "DELETE FROM address_label_versions WHERE label_id=?",
        ):
            try:
                db.execute(statement, (label_id,))
            except sqlite3.IntegrityError as exc:
                assert "append-only" in str(exc)
            else:
                raise AssertionError("label versions must be append-only")
