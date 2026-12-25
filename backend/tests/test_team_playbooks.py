"""S9.14.05: approved checklists and their steps on a case. TEST FIXTURE users and cases."""
import sqlite3

import pytest

from app import team_playbooks
from app.auth import get_current_user
from app.db import connect
from app.main import app
from test_case_bundle import MATE, OWNER
from test_case_management import client  # noqa: F401

ADMIN = {**OWNER, "id": "admin-0", "email": "super@example.test", "role": "super_admin"}
STRANGER = {**OWNER, "id": "stranger-1", "email": "stranger@example.test"}
OUTSIDER = {**ADMIN, "id": "out-1", "email": "out@example.test", "tenant_id": "other"}
BASE = "/api/v1/team-playbooks"
BODY = {"title": "First hours", "objective": "Keep the evidence", "steps": ["Save the messages", "Ask for the transaction hash"]}


def be(user):
    app.dependency_overrides[get_current_user] = lambda: user


def write(api, author=OWNER, **extra):
    be(author)
    r = api.post(BASE, json={**BODY, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def review(api, who, version, outcome="approved", note=""):
    be(who)
    return api.post(f"{BASE}/versions/{version['id']}/review", json={"outcome": outcome, "note": note})


def new_case(api, user=OWNER):
    be(user)
    return api.post("/api/v1/cases", json={"title": "Checklist case"}).json()["id"]


def ids(api, user):
    be(user)
    return [v["id"] for v in api.get(BASE).json()["items"]]


def test_a_draft_is_hidden_and_the_author_cannot_approve_it(client):  # noqa: F811
    v = write(client, reviewer_email=MATE["email"])
    assert v["status"] == "pending" and not v["can_review"]
    assert ids(client, OWNER) == ids(client, MATE) == ids(client, ADMIN) == [v["id"]] and ids(client, STRANGER) == ids(client, OUTSIDER) == []
    assert review(client, OWNER, v).status_code == 403
    assert review(client, STRANGER, v).status_code == review(client, OUTSIDER, v).status_code == 404
    cid = new_case(client)
    assert client.post(f"/api/v1/cases/{cid}/playbooks", json={"version_id": v["id"]}).status_code == 409
    be(OWNER)
    assert client.post(BASE, json={**BODY, "reviewer_email": OWNER["email"]}).status_code == 422
    assert client.post(BASE, json={**BODY, "reviewer_email": "nobody@example.test"}).status_code == 400


def test_a_colleague_approves_for_two_and_the_super_admin_for_all(client):  # noqa: F811
    v = write(client, reviewer_email=MATE["email"])
    done = review(client, MATE, v).json()
    assert done["usable_by"] == "author and reviewer" and done["review"]["by"] == MATE["email"]
    assert review(client, MATE, v, "returned", "changed my mind").status_code == 409
    assert ids(client, STRANGER) == []
    cid = new_case(client, STRANGER)
    assert client.post(f"/api/v1/cases/{cid}/playbooks", json={"version_id": v["id"]}).status_code == 404
    assert review(client, ADMIN, v).json()["usable_by"] == "organisation"
    assert ids(client, STRANGER) == [v["id"]] and ids(client, OUTSIDER) == []
    be(STRANGER)
    assert client.post(f"/api/v1/cases/{cid}/playbooks", json={"version_id": v["id"]}).status_code == 201
    assert client.post(f"/api/v1/cases/{cid}/playbooks", json={"version_id": v["id"]}).status_code == 409


def test_the_super_admin_can_take_a_colleagues_approval_back(client):  # noqa: F811
    v = write(client, reviewer_email=MATE["email"])
    review(client, MATE, v)
    assert review(client, ADMIN, v, "returned", "no").status_code == 422
    assert review(client, ADMIN, v, "returned", "Step 2 is missing a source").json()["status"] == "returned"
    cid = new_case(client)
    assert client.post(f"/api/v1/cases/{cid}/playbooks", json={"version_id": v["id"]}).status_code == 409
    own = write(client, ADMIN)
    assert review(client, ADMIN, own).json()["review"]["by_author"] is True


def test_a_new_version_leaves_the_old_one_and_the_case_unchanged(client):  # noqa: F811
    v1 = write(client)
    assert v1["reviewer_email"] is None
    review(client, ADMIN, v1)
    cid = new_case(client)
    client.post(f"/api/v1/cases/{cid}/playbooks", json={"version_id": v1["id"]})
    url = f"{BASE}/{v1['playbook_id']}/versions"
    be(STRANGER)
    assert client.post(url, json=BODY).status_code == 403
    be(OUTSIDER)
    assert client.post(url, json=BODY).status_code == 404
    be(OWNER)
    v2 = client.post(url, json={**BODY, "steps": ["Only one step"]}).json()
    assert v2["version"] == 2 and v2["status"] == "pending"
    assert ids(client, STRANGER) == [v1["id"]]                     # a pending version 2 is not mentioned
    be(OWNER)
    assert [s["text"] for s in client.get(f"/api/v1/cases/{cid}/playbooks").json()["items"][0]["steps"]] == BODY["steps"]
    with connect() as db:
        for table in team_playbooks.TABLES[:3]:
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(f"DELETE FROM {table}")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("UPDATE playbook_versions SET title='x'")


def test_steps_keep_who_and_when_and_every_change(client):  # noqa: F811
    v = write(client, reviewer_email=MATE["email"])
    review(client, MATE, v)
    cid = new_case(client)
    run = client.post(f"/api/v1/cases/{cid}/playbooks", json={"version_id": v["id"]}).json()["items"][0]["id"]
    step = lambda n, **body: client.post(f"/api/v1/cases/{cid}/playbooks/{run}/steps/{n}", json=body)  # noqa: E731
    first = step(1, done=True, note="saved").json()["items"][0]
    assert first["done"] == 1 and first["steps"][0]["by"] == OWNER["email"] and first["steps"][0]["at"] and first["steps"][1]["by"] is None
    assert step(1, done=True).status_code == 409 and step(3, done=True).status_code == step(0, done=True).status_code == 404
    assert step(1, done=False).status_code == 422
    again = step(1, done=False, note="wrong file").json()["items"][0]["steps"][0]
    assert not again["done"] and again["changes"] == 2 and again["note"] == "wrong file"
    client.post(f"/api/v1/cases/{cid}/members", json={"email": MATE["email"], "access": "viewer"})
    be(MATE)
    assert client.get(f"/api/v1/cases/{cid}/playbooks").json()["items"][0]["total"] == 2
    assert step(1, done=True).status_code == 404                    # a viewer reads only
    for user in (STRANGER, OUTSIDER):
        be(user)
        assert client.get(f"/api/v1/cases/{cid}/playbooks").status_code == step(1, done=True).status_code == 404
    be(OWNER)
    other = client.post("/api/v1/cases", json={"title": "Other case"}).json()["id"]
    assert client.post(f"/api/v1/cases/{other}/playbooks/{run}/steps/1", json={"done": True}).status_code == 404
    assert client.patch(f"/api/v1/cases/{cid}", json={"status": "closed"}).status_code == 200
    assert step(1, done=True).status_code == 409
    kinds = [e["event_type"] for e in client.get(f"/api/v1/cases/{cid}/events").json()]
    assert kinds.count("playbook_applied") == 1 and kinds.count("playbook_step_changed") == 2


@pytest.mark.parametrize("change", [{"steps": []}, {"steps": ["ab"]}, {"steps": ["Same step", "same  STEP"]}, {"steps": ["x" * 501]}, {"steps": ["abc"] * 41}, {"title": "    "}, {"owner": "x"}])
def test_bad_checklists_are_refused(client, change):  # noqa: F811
    be(OWNER)
    assert client.post(BASE, json={**BODY, **change}).status_code == 422
