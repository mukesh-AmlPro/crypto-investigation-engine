"""S11.9.02: support requests. TEST FIXTURE users and texts."""
import sqlite3

import pytest

from app import support_desk
from app.db import connect
from test_case_bundle import OWNER
from test_case_management import client  # noqa: F401
from test_team_playbooks import ADMIN, OUTSIDER, STRANGER, be

URL, ADMIN_URL = "/api/v1/support", "/api/v1/admin/support"
BODY = {"topic": "problem", "subject": "Trace stops", "body": "The trace stops after one hop."}


def send(api, user=OWNER, **change):
    be(user)
    return api.post(URL, json={**BODY, **change})


def test_question_answer_and_close(client):  # noqa: F811
    rid = send(client).json()["id"]
    be(ADMIN)
    waiting = client.get(ADMIN_URL).json()["items"]
    assert [i["id"] for i in waiting] == [rid] and waiting[0]["from"] == OWNER["email"]
    assert client.post(f"{ADMIN_URL}/{rid}/answer", json={"body": "Choose more hops."}).json()["status"] == "answered"
    be(OWNER)
    mine = client.get(URL).json()["items"][0]
    assert mine["status"] == "answered" and [m["by"] for m in mine["messages"]] == ["you", "support"] and ADMIN["email"] not in str(mine)
    assert client.post(f"{URL}/{rid}/messages", json={"body": "Thank you, one more thing"}).json()["status"] == "waiting"
    be(ADMIN)
    assert client.post(f"{ADMIN_URL}/{rid}/close").json()["status"] == "closed" and client.post(f"{ADMIN_URL}/{rid}/close").status_code == 409
    assert client.get(ADMIN_URL).json()["items"] == [] and len(client.get(ADMIN_URL, params={"status": "closed"}).json()["items"]) == 1
    assert client.post(f"{ADMIN_URL}/{rid}/answer", json={"body": "late answer"}).status_code == 409
    be(OWNER)
    assert client.post(f"{URL}/{rid}/messages", json={"body": "again please"}).status_code == 409
    with connect() as db:
        text = str([tuple(r) for r in db.execute("SELECT details_json FROM audit_log WHERE action LIKE 'support.%'")])
        assert "hops" not in text and "Trace stops" not in text
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("UPDATE support_messages SET body='x'")


def test_nobody_else_sees_or_changes_it(client):  # noqa: F811
    rid = send(client).json()["id"]
    be(STRANGER)
    assert client.get(URL).json()["items"] == [] and client.post(f"{URL}/{rid}/messages", json={"body": "hello there"}).status_code == 404
    for call in (lambda: client.get(ADMIN_URL), lambda: client.post(f"{ADMIN_URL}/{rid}/answer", json={"body": "hello"}), lambda: client.post(f"{ADMIN_URL}/{rid}/close")):
        assert call().status_code == 403
    be(OUTSIDER)
    assert client.get(ADMIN_URL).json()["items"] == []
    assert client.post(f"{ADMIN_URL}/{rid}/answer", json={"body": "hello"}).status_code == client.post(f"{ADMIN_URL}/{rid}/close").status_code == 404


@pytest.mark.parametrize("field", ["subject", "body"])
def test_secrets_are_refused_and_not_stored(client, field):  # noqa: F811
    secret = "password: hunter2secret"
    r = send(client, **{field: secret})
    assert r.status_code == 422 and "hunter2" not in r.text
    rid = send(client).json()["id"]
    assert client.post(f"{URL}/{rid}/messages", json={"body": secret}).status_code == 422
    be(ADMIN)
    assert client.post(f"{ADMIN_URL}/{rid}/answer", json={"body": secret}).status_code == 422
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM support_messages").fetchone()[0] == 1


def test_limits(client, monkeypatch):  # noqa: F811
    ids = [send(client).json()["id"] for _ in range(support_desk.NEW_PER_HOUR)]
    assert send(client).status_code == 429 and send(client, STRANGER).status_code == 201
    be(OWNER)
    codes = [client.post(f"{URL}/{ids[0]}/messages", json={"body": "more text"}).status_code for _ in range(support_desk.MESSAGES_PER_HOUR - support_desk.NEW_PER_HOUR + 1)]
    assert codes[-1] == 429 and set(codes[:-1]) == {201}
    be(ADMIN)
    assert client.post(f"{ADMIN_URL}/{ids[0]}/answer", json={"body": "answers are not limited by this"}).status_code == 201
    monkeypatch.setattr(support_desk, "NEW_PER_HOUR", 99)
    monkeypatch.setattr(support_desk, "MAX_OPEN", 5)
    assert send(client).status_code == 409


@pytest.mark.parametrize("change", [{"topic": "x"}, {"subject": "  a  "}, {"body": " \n "}, {"body": "x" * 4001}, {"status": "closed"}])
def test_bad_requests(client, change):  # noqa: F811
    assert send(client, **change).status_code == 422
