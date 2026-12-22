"""Offline S10.6.02 case register regressions."""
import pytest
from fastapi.testclient import TestClient

from app import licence_register
from app.auth import get_current_user
from app.case_management import initialize_case_store
from app.db import connect
from app.main import app

ENTRY = dict(legal_name="Example Exchange", jurisdiction="Example territory",
             regulator="Example Authority", licence_number="EX-001", activity="Custody",
             reported_status="active", observed_on="2025-01-01",
             source_url="https://example.test/register/001", reviewed_permitted_source=True)


def new_url(client):
    case = client.post("/api/v1/cases", json={"title": "Licence review"}).json()
    return f"/api/v1/cases/{case['id']}/licences"


@pytest.fixture
def register():
    initialize_case_store()
    client = TestClient(app)
    return client, new_url(client)


def test_correction_history_and_case_boundary(register):
    client, url = register
    first = client.post(url, json=ENTRY)
    assert first.status_code == 201
    original = first.json()
    assert original["author"] == "admin@example.test"
    correction = dict(ENTRY, correction_of=original["id"], correction_reason="Register updated",
                      reported_status="suspended")
    other = new_url(client)
    assert client.post(other, json=correction).status_code == 404
    assert client.get(other).json()["history"] == []
    revised = client.post(url, json=correction)
    assert revised.status_code == 201
    assert client.post(url, json=correction).status_code == 409
    result = client.get(url).json()
    assert result["items"] == [revised.json()]
    assert result["history"] == [original, revised.json()]


def test_validation_and_quota(register, monkeypatch):
    client, url = register
    for invalid in (dict(legal_name="  "), dict(source_url="file:///private"),
                    dict(source_url="https://user@example.test/"), dict(observed_on="2999-01-01"),
                    dict(reviewed_permitted_source=False), dict(reported_status="verified"),
                    dict(author="another"), dict(correction_of="x" * 36), dict(correction_reason="alone")):
        assert client.post(url, json={**ENTRY, **invalid}).status_code == 422
    assert client.get(url).json()["items"] == []
    monkeypatch.setattr(licence_register, "MAX_RECORDS", 1)
    assert client.post(url, json=ENTRY).status_code == 201
    assert client.post(url, json=ENTRY).status_code == 429
    assert len(client.get(url).json()["history"]) == 1


def test_reviewer_and_tenant_boundary(register, monkeypatch):
    client, url = register
    with connect() as db:
        db.execute("UPDATE cases SET reviewer_user_id=? WHERE id=?", ("reviewer", url.split("/")[-2]))
    actor = dict(id="reviewer", email="reviewer@example.test", tenant_id="default", role="investigator")
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: actor)
    assert client.get(url).status_code == 200
    assert client.post(url, json=ENTRY).status_code == 404
    actor.update(tenant_id="other", role="super_admin")
    assert client.get(url).status_code == 404
    assert client.post(url, json=ENTRY).status_code == 404
