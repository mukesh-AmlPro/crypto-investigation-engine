"""S13.3 hypothesis board: facts, alternatives and open questions kept apart; append-only history."""
import sqlite3

import pytest

from app.db import connect
from test_case_management import client  # noqa: F401  (fixture)


def test_board_validation_versions_and_history(client):
    case_id = client.post("/api/v1/cases", json={"title": "Hypothesis case"}).json()["id"]
    other = client.post("/api/v1/cases", json={"title": "Other case"}).json()["id"]
    note = client.post(f"/api/v1/cases/{case_id}/notes", json={"body": "Funds reached exchange X on 2026-01-02"}).json()
    foreign = client.post(f"/api/v1/cases/{other}/notes", json={"body": "unrelated"}).json()
    url = f"/api/v1/cases/{case_id}/hypotheses"
    h = client.post(url, json={"statement": "The victim's funds were cashed out at exchange X",
                               "alternatives": ["Funds passed through X to a third party"], "open_questions": ["KYC holder?"]})
    assert h.status_code == 201 and h.json()["status"] == "open" and h.json()["version"] == 1
    hid = h.json()["hypothesis_id"]
    bad = {"statement": "The victim's funds were cashed out at exchange X", "status": "supported", "status_reason": "seen on chain"}
    assert client.put(f"{url}/{hid}", json=bad).status_code == 422                      # supported needs a fact
    assert client.put(f"{url}/{hid}", json={**bad, "supporting": [{"kind": "note", "id": foreign["id"]}]}).status_code == 422
    both = [{"kind": "note", "id": note["id"]}]
    assert client.put(f"{url}/{hid}", json={**bad, "supporting": both, "contradicting": both}).status_code == 422
    ok = client.put(f"{url}/{hid}", json={**bad, "supporting": both})
    assert ok.status_code == 200 and ok.json()["version"] == 2
    items = client.get(url).json()["items"]
    assert len(items) == 1 and items[0]["status"] == "supported" and items[0]["supporting"] == both
    assert [v["status"] for v in client.get(f"{url}/{hid}/history").json()["items"]] == ["open", "supported"]
    with connect() as db, pytest.raises(sqlite3.DatabaseError):
        db.execute("UPDATE case_hypothesis_versions SET status='refuted'")
