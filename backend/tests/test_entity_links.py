"""S10.7 entity resolution workbench: analyst-recorded possible links, reviewed by people, append-only."""
import sqlite3

import pytest

from app.db import connect
from test_case_management import client  # noqa: F401  (fixture)


def test_link_lifecycle(client):
    cid = client.post("/api/v1/cases", json={"title": "Entity case"}).json()["id"]
    url = f"/api/v1/cases/{cid}/entity-links"
    body = {"a": {"type": "wallet", "value": "TJqUC56SDZ373JYRurzXtMcor2HQvN9BaU"}, "b": {"type": "domain", "value": "scam-example.test"},
            "basis": "https://example.test/report shows the address on the site", "confidence": "medium"}
    assert client.post(url, json={**body, "b": body["a"]}).status_code == 422
    link = client.post(url, json=body).json()
    assert link["status"] == "possible"
    r = client.post(f"{url}/{link['link_id']}/review", json={"status": "supported", "reason": "Archived page confirms", "confidence": "high"}).json()
    assert r["current"]["status"] == "supported" and [h["version"] for h in r["history"]] == [1, 2]
    assert client.get(url).json()["items"][0]["confidence"] == "high"
    with connect() as db, pytest.raises(sqlite3.DatabaseError):
        db.execute("DELETE FROM case_entity_link_versions")
